"""
Portcullis Analyze — CLI entry point and orchestrator.

Usage:
    portcullis analyze                          # uncommitted changes vs HEAD
    portcullis analyze --base main              # branch diff vs main
    portcullis analyze --staged                 # staged changes only
    portcullis analyze --format json            # machine-readable output
    portcullis analyze --fail-on high           # exit 1 if high+ severity findings
    portcullis analyze --rebuild                # force re-index
    portcullis analyze --no-cache               # skip cache read/write
    portcullis analyze --replay HEAD~5          # replay analysis on a historical commit
    portcullis analyze --replay abc1234         # replay by commit hash
    cat diff.patch | portcullis analyze --stdin # piped diff

Exit codes:
    0 = pass (no findings at/above --fail-on level)
    1 = fail (findings at/above --fail-on level)
    2 = error (crash, missing index, bad arguments)
"""
import argparse
import asyncio
import json
import logging
import os
import pickle
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from cli.paths import RepoLayout, detect_layout, normalize

logger = logging.getLogger(__name__)

# ====================== Graceful Cancellation ======================

class GracefulExit(Exception):
    pass


def _handle_signal(sig, frame):
    raise GracefulExit()


# ====================== Cache Management ======================

def _get_cache_dir(repo_path: str) -> Path:
    return Path(repo_path) / ".portcullis"


def _get_head_hash(repo_path: str) -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        capture_output=True, text=True,
        cwd=repo_path, timeout=10,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git rev-parse HEAD failed: {result.stderr.strip()}")
    return result.stdout.strip()


def is_cache_valid(cache_dir: Path, repo_path: str) -> Tuple[bool, str]:
    """
    Returns (valid, reason).
    """
    head_hash_file = cache_dir / "HEAD_HASH"
    graph_file = cache_dir / "graph.json"
    index_file = cache_dir / "index.pkl"

    if not cache_dir.exists():
        return False, "no cache found"

    if not head_hash_file.exists():
        return False, "missing HEAD_HASH"

    try:
        current_head = _get_head_hash(repo_path)
    except Exception as e:
        return False, f"cannot determine HEAD: {e}"

    cached_head = head_hash_file.read_text().strip()
    if current_head != cached_head:
        return False, f"HEAD moved {cached_head[:8]} -> {current_head[:8]}"

    if not graph_file.exists() or graph_file.stat().st_size == 0:
        return False, "missing or empty graph.json"

    if not index_file.exists() or index_file.stat().st_size == 0:
        return False, "missing or empty index.pkl"

    # Check age
    mtime = graph_file.stat().st_mtime
    age_seconds = time.time() - mtime
    age_minutes = int(age_seconds / 60)

    return True, f"{cached_head[:8]}, {age_minutes} min ago"


def _save_cache(cache_dir: Path, repo_path: str, graph, index) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)

    # Save HEAD hash
    head_hash = _get_head_hash(repo_path)
    (cache_dir / "HEAD_HASH").write_text(head_hash)

    # Save graph as JSON
    if graph is not None:
        graph_dict = graph.to_dict()
        with open(cache_dir / "graph.json", 'w') as f:
            json.dump(graph_dict, f)

    # Save index as pickle
    if index is not None:
        with open(cache_dir / "index.pkl", 'wb') as f:
            pickle.dump(index, f)


def _load_cache(cache_dir: Path):
    """Returns (graph, index) or raises."""
    from services.graph.dependency_graph import RustworkxDependencyGraph

    with open(cache_dir / "graph.json", 'r') as f:
        graph_dict = json.load(f)
    graph = RustworkxDependencyGraph.from_dict(graph_dict)

    with open(cache_dir / "index.pkl", 'rb') as f:
        index = pickle.load(f)

    return graph, index


def _delete_cache(cache_dir: Path) -> None:
    import shutil
    if cache_dir.exists():
        shutil.rmtree(cache_dir)


# ====================== Graph Building ======================

def _build_graph_from_index(index) -> 'RustworkxDependencyGraph':
    """
    Build a dependency graph from a SCIP Index object.

    Simplified version of DependencyTracker._build_graph_from_index
    that works directly with the Index dataclass.
    """
    from services.graph.dependency_graph import RustworkxDependencyGraph
    from services.scip.scip_symbol_parser import extract_display_name
    from models.scip_schemas import SymbolRole

    graph = RustworkxDependencyGraph(commit_hash=index.commit_hash)

    # Pass 1: Create nodes from definition occurrences
    symbol_files: Dict[str, str] = {}  # symbol_id -> file_path

    for doc in index.documents:
        for occ in doc.occurrences:
            if not occ.is_definition():
                continue
            if not occ.symbol or occ.symbol.startswith('local'):
                continue
            # Skip symbols without module-qualified paths
            if '`' not in occ.symbol:
                continue

            symbol_files[occ.symbol] = doc.relative_path

            # Always derive display name from the SCIP symbol ID via the
            # type-first parser.  The protobuf's SymbolInformation.display_name
            # field is frequently truncated by scip-python, so we never trust it.
            display_name = extract_display_name(occ.symbol)

            graph.add_symbol(
                symbol_id=occ.symbol,
                name=display_name,
                kind="unknown",
                file_path=doc.relative_path,
                line_number=occ.range.start.line,
            )

    # Pass 2: Create edges from reference occurrences
    for doc in index.documents:
        for occ in doc.occurrences:
            if occ.is_definition():
                continue
            if not occ.symbol or occ.symbol.startswith('local'):
                continue
            if '`' not in occ.symbol:
                continue

            target_symbol = occ.symbol

            # Find enclosing definition (simple heuristic: nearest definition before this line)
            source_symbol = None
            best_line = -1
            for def_occ in doc.get_definitions():
                if (def_occ.range.start.line <= occ.range.start.line
                        and def_occ.range.start.line > best_line
                        and def_occ.symbol != target_symbol
                        and '`' in def_occ.symbol):
                    best_line = def_occ.range.start.line
                    source_symbol = def_occ.symbol

            if source_symbol and target_symbol != source_symbol:
                # Determine edge type from context
                dep_type = "reference"
                if occ.is_import():
                    dep_type = "import"

                graph.add_dependency(
                    source_symbol=source_symbol,
                    target_symbol=target_symbol,
                    dependency_type=dep_type,
                    source_file=doc.relative_path,
                    source_line=occ.range.start.line,
                )

    return graph


# ====================== SCIP Protobuf Parsing ======================

def _load_scip_pb2():
    """Import scip_pb2 module, trying multiple paths."""
    # Try 1: Direct import (if src is in PYTHONPATH)
    try:
        import scip_pb2
        return scip_pb2
    except ImportError:
        pass

    # Try 2: Add src directory to path
    src_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "")
    # src/cli/gate.py -> src/
    src_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)
    try:
        import scip_pb2
        return scip_pb2
    except ImportError:
        pass

    return None


def _parse_scip_file(scip_file: str, is_tty: bool):
    """
    Parse a raw .scip protobuf file directly using scip_pb2.

    Returns an Index dataclass, or None on failure.
    """
    from models.scip_schemas import (
        Index, Document, Occurrence, SymbolInformation, Metadata,
        Range, SymbolRole, SyntaxKind,
    )

    scip_pb2 = _load_scip_pb2()
    if scip_pb2 is None:
        if is_tty:
            print("  scip_pb2 not available — cannot parse .scip file", file=sys.stderr, flush=True)
        return None

    if not os.path.exists(scip_file):
        if is_tty:
            print(f"  .scip file not found: {scip_file}", file=sys.stderr, flush=True)
        return None

    with open(scip_file, 'rb') as f:
        content = f.read()

    if is_tty:
        print(f"  Parsing .scip file ({len(content)} bytes)...", file=sys.stderr, flush=True)

    pb_index = scip_pb2.Index()
    pb_index.ParseFromString(content)

    # Convert protobuf to our Index dataclass
    metadata = Metadata(
        version=pb_index.metadata.version,
        tool_info={
            "name": pb_index.metadata.tool_info.name,
            "version": pb_index.metadata.tool_info.version,
        },
        project_root=pb_index.metadata.project_root,
        text_document_encoding=pb_index.metadata.text_document_encoding or "UTF-8",
    )

    documents = []
    for doc in pb_index.documents:
        occurrences = []
        for occ in doc.occurrences:
            occurrences.append(Occurrence(
                range=Range.from_scip_range(list(occ.range)),
                symbol=occ.symbol,
                symbol_roles=occ.symbol_roles,
                syntax_kind=SyntaxKind(occ.syntax_kind) if occ.syntax_kind else SyntaxKind.IDENTIFIER,
            ))

        symbols = []
        for sym in doc.symbols:
            symbols.append(SymbolInformation(
                symbol=sym.symbol,
                documentation=list(sym.documentation),
                display_name=sym.display_name if hasattr(sym, 'display_name') else "",
                signature_documentation=sym.signature_documentation if hasattr(sym, 'signature_documentation') else "",
            ))

        documents.append(Document(
            relative_path=doc.relative_path,
            language=doc.language or "unknown",
            occurrences=occurrences,
            symbols=symbols,
        ))

    head_hash = "unknown"
    try:
        head_hash = _get_head_hash(os.getcwd())
    except Exception:
        pass

    index = Index(
        metadata=metadata,
        documents=documents,
        external_symbols=[],
        commit_hash=head_hash,
        indexed_at=datetime.utcnow(),
    )

    if is_tty:
        total_occ = sum(len(d.occurrences) for d in documents)
        total_def = sum(
            1 for d in documents for o in d.occurrences
            if o.symbol_roles & SymbolRole.DEFINITION
        )
        print(
            f"  Parsed {len(documents)} documents, "
            f"{total_occ} occurrences ({total_def} definitions)",
            file=sys.stderr, flush=True,
        )

    return index


# ====================== SCIP Indexing ======================

async def _build_scip_index(repo_path: str, is_tty: bool, scip_file: str = None):
    """
    Build SCIP index.

    If scip_file is provided, parse it directly using scip_pb2.
    Otherwise, run scip-python / scip-typescript indexers.
    """
    # Fast path: parse a pre-built .scip file directly via scip_pb2
    if scip_file:
        return _parse_scip_file(scip_file, is_tty)

    index = None

    # Try Python SCIP extractor
    try:
        from services.scip.python_scip_extractor import PythonSCIPExtractor
        if is_tty:
            print("  Indexing Python files...", file=sys.stderr, flush=True)
        extractor = PythonSCIPExtractor(repo_path)
        index = await extractor.index_repository()
        if is_tty:
            print(f"  Python index: {len(index.documents)} documents", file=sys.stderr, flush=True)
    except ImportError:
        if is_tty:
            print("  Python SCIP extractor not available", file=sys.stderr, flush=True)
    except Exception as e:
        if is_tty:
            print(f"  Python indexing failed: {e}", file=sys.stderr, flush=True)

    # Try TypeScript SCIP extractor
    try:
        from services.scip.typescript_scip_extractor import TypeScriptSCIPExtractor
        if is_tty:
            print("  Indexing TypeScript files...", file=sys.stderr, flush=True)
        ts_extractor = TypeScriptSCIPExtractor(repo_path)
        ts_index = await ts_extractor.index_repository()
        if ts_index and ts_index.documents:
            if is_tty:
                print(f"  TypeScript index: {len(ts_index.documents)} documents", file=sys.stderr, flush=True)
            if index is None:
                index = ts_index
            else:
                # Merge TS documents into the main index
                index.documents.extend(ts_index.documents)
                index.external_symbols.extend(ts_index.external_symbols)
    except ImportError:
        if is_tty:
            print("  TypeScript SCIP extractor not available", file=sys.stderr, flush=True)
    except Exception as e:
        if is_tty:
            print(f"  TypeScript indexing failed: {e}", file=sys.stderr, flush=True)

    return index


# ====================== Bootstrap ======================

async def bootstrap(
    repo_path: str,
    rebuild: bool = False,
    no_cache: bool = False,
    is_tty: bool = True,
    scip_file: str = None,
):
    """
    Initialize services for the gate.

    Returns (git_service, scip_index, graph)
    """
    from services.git_service import GitService

    # 1. Cache validation — FIRST operation
    cache_dir = _get_cache_dir(repo_path)

    if rebuild:
        if is_tty:
            print("Rebuilding index (--rebuild)...", file=sys.stderr, flush=True)
        _delete_cache(cache_dir)
    elif not no_cache:
        valid, reason = is_cache_valid(cache_dir, repo_path)
        if valid:
            if is_tty:
                print(f"Using cached index ({reason})", file=sys.stderr, flush=True)
            try:
                graph, index = _load_cache(cache_dir)
                git_service = GitService(repo_path)
                return git_service, index, graph
            except Exception as e:
                if is_tty:
                    print(f"Cache load failed ({e}). Rebuilding...", file=sys.stderr, flush=True)
                _delete_cache(cache_dir)
        else:
            if is_tty:
                print(f"Cache stale ({reason}). Rebuilding index...", file=sys.stderr, flush=True)
            _delete_cache(cache_dir)

    # 2. Initialize GitService
    git_service = GitService(repo_path)

    # 3. Build SCIP index
    if is_tty:
        print("Building codebase model...", file=sys.stderr, flush=True)

    t0 = time.time()
    index = await _build_scip_index(repo_path, is_tty, scip_file=scip_file)
    t1 = time.time()

    # 4. Build graph
    graph = None
    if index and index.documents:
        if is_tty:
            print(f"  Building dependency graph...", file=sys.stderr, flush=True)
        t2 = time.time()
        graph = _build_graph_from_index(index)
        t3 = time.time()
        if is_tty:
            print(
                f"  Graph: {graph.total_nodes} nodes, {graph.total_edges} edges ({t3-t2:.1f}s)",
                file=sys.stderr, flush=True,
            )
    else:
        if is_tty:
            print("  No SCIP index available. Graph-dependent findings will be limited.",
                  file=sys.stderr, flush=True)

    # 5. Cache results (unless --no-cache)
    if not no_cache and (graph is not None or index is not None):
        try:
            _save_cache(cache_dir, repo_path, graph, index)
            if is_tty:
                print(f"  Index cached in .portcullis/", file=sys.stderr, flush=True)
        except Exception as e:
            if is_tty:
                print(f"  Cache save failed: {e}", file=sys.stderr, flush=True)

    return git_service, index, graph


# ====================== Diff Retrieval ======================

def get_diff(git_service, args) -> Tuple[str, str]:
    """
    Get diff text and base_ref based on CLI arguments.
    Returns (diff_text, base_ref).
    """
    if args.stdin:
        diff_text = sys.stdin.read()
        base_ref = args.base or "HEAD~1"
        return diff_text, base_ref

    if args.staged:
        diff_text = git_service.repo.git.diff('--cached')
        base_ref = "HEAD"
        return diff_text, base_ref

    if args.base:
        # Three-dot merge-base diff
        try:
            diff_text = git_service.repo.git.diff(f'{args.base}...HEAD')
        except Exception:
            # Fallback to two-dot diff
            diff_text = git_service.repo.git.diff(args.base, 'HEAD')
        base_ref = args.base
        return diff_text, base_ref

    # Default: uncommitted changes vs HEAD
    diff_text = git_service.repo.git.diff('HEAD')
    base_ref = "HEAD"
    return diff_text, base_ref


# ====================== Analysis Pipeline ======================

async def run_analysis(
    git_service, scip_index, graph, diff_text: str, base_ref: str, args,
    repo_path: str, layout: Optional[RepoLayout] = None,
) -> 'GateReport':
    """Main analysis pipeline."""
    from cli.diff_parser import parse_unified_diff
    from cli.symbol_mapper import map_diff_to_symbols
    from cli.analyzers import (
        detect_circular_deps,
        detect_hotspot_mods,
        detect_reverted_patterns,
        detect_chesterton_fences,
        detect_breaking_changes,
        calculate_drift,
        detect_boundary_violations,
        extract_ignore_directives,
        apply_suppressions,
    )
    from cli.enrichment import enrich_finding
    from cli.formatters import Finding, GateReport

    is_tty = sys.stdout.isatty() and args.format != 'json'

    # 1. Parse diff
    file_diffs = parse_unified_diff(diff_text)
    if is_tty:
        file_count = len(file_diffs)
        print(
            f"\nAnalyzing diff ({base_ref}...HEAD, {file_count} file(s) changed)...",
            file=sys.stderr, flush=True,
        )

    if not file_diffs:
        return GateReport(
            findings=[], suppressed_findings=[], drift={},
            metadata={"repo_path": repo_path, "base_ref": base_ref,
                      "timestamp": datetime.utcnow().isoformat()},
        )

    # 2. Map to symbols
    (symbol_mapping, file_spans) = map_diff_to_symbols(
        file_diffs, scip_index, git_service, graph, base_ref, repo_path,
    )

    # 3. Run all 7 analyzers
    all_findings: List[Finding] = []

    analyzers = [
        ("Circular dependencies", lambda: detect_circular_deps(graph, symbol_mapping)),
        ("Hotspot modifications", lambda: detect_hotspot_mods(graph, symbol_mapping)),
        ("Reverted patterns", lambda: detect_reverted_patterns(
            git_service, symbol_mapping, file_diffs)),
        ("Chesterton's fence", lambda: detect_chesterton_fences(
            graph, symbol_mapping, file_diffs)),
    ]

    chesterton_ids = set()

    for label, analyzer_fn in analyzers:
        t0 = time.time()
        try:
            results = analyzer_fn()
        except Exception as e:
            logger.warning("Analyzer '%s' failed: %s", label, e)
            results = []
        elapsed = time.time() - t0

        if label == "Chesterton's fence":
            chesterton_ids = {f.symbol_id for f in results if f.symbol_id}

        if is_tty:
            count = len(results)
            mark = "!" if count > 0 else " "
            print(f"  {mark} {label:<25} {count} finding(s)  ({elapsed:.1f}s)",
                  file=sys.stderr, flush=True)
        all_findings.extend(results)

    # Breaking changes (needs chesterton_ids for de-dup)
    t0 = time.time()
    try:
        breaking = detect_breaking_changes(graph, symbol_mapping, scip_index, chesterton_ids)
    except Exception as e:
        logger.warning("Breaking change detection failed: %s", e)
        breaking = []
    elapsed = time.time() - t0
    if is_tty:
        print(f"  {'!' if breaking else ' '} Breaking changes        {len(breaking)} finding(s)  ({elapsed:.1f}s)",
              file=sys.stderr, flush=True)
    all_findings.extend(breaking)

    # Boundary violations
    t0 = time.time()
    try:
        boundary = detect_boundary_violations(graph, symbol_mapping, file_diffs, scip_index)
    except Exception as e:
        logger.warning("Boundary detection failed: %s", e)
        boundary = []
    elapsed = time.time() - t0
    if is_tty:
        print(f"  {'!' if boundary else ' '} Boundary violations     {len(boundary)} finding(s)  ({elapsed:.1f}s)",
              file=sys.stderr, flush=True)
    all_findings.extend(boundary)

    # Drift metric
    t0 = time.time()
    drift = calculate_drift(graph, symbol_mapping, file_diffs)
    elapsed = time.time() - t0
    if is_tty:
        print(f"    Drift metric            info        ({elapsed:.1f}s)",
              file=sys.stderr, flush=True)

    # 4. Enrich findings with temporal context
    t0 = time.time()
    enriched_count = 0
    for f in all_findings:
        if f.file_path and f.file_path in file_spans:
            span_dict = {s.qualified_name: s for s in file_spans[f.file_path]}
            try:
                enrich_finding(f, git_service, span_dict, base_ref)
                enriched_count += 1
            except Exception as e:
                logger.debug("Enrichment failed for %s: %s", f.title, e)
    elapsed = time.time() - t0
    if is_tty:
        print(f"    Temporal enrichment     {enriched_count} enriched  ({elapsed:.1f}s)",
              file=sys.stderr, flush=True)

    # 4b. Stability enrichment for hotspot + breaking change findings
    from cli.stability import compute_stability
    _STABILITY_SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    _STABILITY_REVERSE = {0: "critical", 1: "high", 2: "medium", 3: "low", 4: "info"}
    t0 = time.time()
    stability_count = 0
    for f in all_findings:
        if f.finding_type not in ("hotspot", "breaking"):
            continue
        if not f.file_path:
            continue
        try:
            metric = compute_stability(
                repo_path=repo_path,
                file_path=f.file_path,
                parent_hash=base_ref,
                symbol_name=f.symbol_name or "",
            )
        except Exception as e:
            logger.debug("Stability failed for %s: %s", f.file_path, e)
            metric = None

        if metric:
            f.evidence["stability"] = metric.to_dict()
            f.evidence["stability_line"] = metric.format_line()
            stability_count += 1

            # Severity escalation: breaking changes to long-stable symbols
            # with revert history are escalated by one level.
            if (f.finding_type == "breaking"
                    and metric.days_since_last_modified > 180
                    and metric.revert_count > 0):
                old_sev = f.severity
                sev_idx = _STABILITY_SEVERITY_ORDER.get(old_sev, 3)
                new_idx = max(0, sev_idx - 1)
                new_sev = _STABILITY_REVERSE[new_idx]
                if new_sev != old_sev:
                    f.severity = new_sev
                    f.evidence["severity_escalation"] = (
                        f"escalated: symbol stable {metric.days_since_last_modified}+ days "
                        f"with revert history"
                    )

    elapsed = time.time() - t0
    if is_tty:
        print(f"    Stability enrichment   {stability_count} enriched  ({elapsed:.1f}s)",
              file=sys.stderr, flush=True)

    # 5. Extract ignore directives and apply suppressions
    directives = extract_ignore_directives(file_diffs, repo_path)
    active_findings, suppressed_findings = apply_suppressions(all_findings, directives)

    if is_tty and suppressed_findings:
        print(f"    Suppressions applied    {len(suppressed_findings)} suppressed",
              file=sys.stderr, flush=True)

    # 6. Resolution stats
    if is_tty:
        stats = symbol_mapping.resolution_stats
        total = stats.get("lines_total", 0)
        resolved = stats.get("lines_resolved", 0)
        if total > 0:
            pct = 100.0 * resolved / total
            print(f"\n  Resolution: {resolved}/{total} lines mapped ({pct:.1f}%)",
                  file=sys.stderr, flush=True)

    # 7. Assemble report
    return GateReport(
        findings=active_findings,
        suppressed_findings=suppressed_findings,
        drift=drift,
        metadata={
            "repo_path": repo_path,
            "base_ref": base_ref,
            "head_ref": "HEAD",
            "timestamp": datetime.utcnow().isoformat(),
            "resolution_stats": symbol_mapping.resolution_stats,
            "warnings": symbol_mapping.warnings[:20],
        },
    )


# ====================== CLI ======================

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="portcullis analyze",
        description="Architectural analysis for code changes",
    )
    parser.add_argument("--base", type=str, default=None,
                        help="Base ref for diff (e.g., main, HEAD~3)")
    parser.add_argument("--staged", action="store_true",
                        help="Analyze staged changes only")
    parser.add_argument("--stdin", action="store_true",
                        help="Read diff from stdin")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--fail-on", choices=["critical", "high", "medium", "low", "info"],
                        default="high",
                        help="Severity threshold for non-zero exit (default: high)")
    parser.add_argument("--rebuild", action="store_true",
                        help="Force rebuild of SCIP index and graph")
    parser.add_argument("--no-cache", action="store_true",
                        help="Skip cache read/write, build in memory")
    parser.add_argument("--repo", type=str, default=None,
                        help="Repository path (default: auto-detect)")
    parser.add_argument("--scip-file", type=str, default=None,
                        help="Path to a pre-built .scip protobuf file (skip indexing)")
    parser.add_argument("--replay", type=str, default=None, metavar="COMMIT",
                        help="Replay analysis on a historical commit (creates a worktree)")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Enable verbose logging")
    # Deep history flags (Step 1: temporal snapshot pipeline)
    parser.add_argument("--deep-history", action="store_true",
                        help="Run deep history analysis: build graph snapshots across commit history")
    parser.add_argument("--max-snapshots", type=int, default=50,
                        help="Maximum number of historical snapshots to build (default: 50)")
    parser.add_argument("--min-interval-days", type=int, default=7,
                        help="Minimum days between sampled commits (default: 7)")
    parser.add_argument("--last-n-commits", type=int, default=None,
                        help="Only consider the last N commits (limits deep history scope)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Sample commits and report plan without indexing")
    # Deep history Step 2: temporal analysis layer
    parser.add_argument("--lightweight", action="store_true",
                        help="Skip P2 analyses that require graph loads (faster)")
    parser.add_argument("--analysis", type=str, default=None, metavar="NAME",
                        help="Run a single named analysis (e.g. hotspot_velocity, coupling_drift)")
    return parser


def _find_repo_root(start_path: str) -> Optional[str]:
    """Find the git repository root."""
    current = os.path.abspath(start_path)
    for _ in range(15):
        if os.path.isdir(os.path.join(current, '.git')):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return None


def _resolve_commit(repo_path: str, ref: str) -> str:
    """Resolve a ref (hash, branch, tag, HEAD~n) to a full SHA."""
    result = subprocess.run(
        ["git", "rev-parse", "--verify", ref],
        capture_output=True, text=True,
        cwd=repo_path, timeout=10,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Cannot resolve commit '{ref}': {result.stderr.strip()}")
    return result.stdout.strip()


def _get_commit_summary(repo_path: str, commit_hash: str) -> str:
    """Get one-line commit summary for display."""
    result = subprocess.run(
        ["git", "log", "--format=%h %s", "-1", commit_hash],
        capture_output=True, text=True,
        cwd=repo_path, timeout=10,
    )
    return result.stdout.strip() if result.returncode == 0 else commit_hash[:8]


async def replay_commit(repo_path: str, commit_ref: str, args, layout: Optional[RepoLayout] = None) -> 'GateReport':
    """
    Replay analysis on a historical commit by:
    1. Creating a git worktree checked out at `commit_ref`
    2. Building SCIP index + graph from the worktree (state AT that commit)
    3. Computing diff as `git diff <commit>~1 <commit>`
    4. Running the full analysis pipeline
    5. Cleaning up the worktree
    """
    is_tty = sys.stdout.isatty() and args.format != 'json'

    # Resolve to full SHA
    commit_hash = _resolve_commit(repo_path, commit_ref)
    parent_hash = _resolve_commit(repo_path, f"{commit_hash}~1")

    if is_tty:
        summary = _get_commit_summary(repo_path, commit_hash)
        parent_summary = _get_commit_summary(repo_path, parent_hash)
        print(f"Replaying: {summary}", file=sys.stderr, flush=True)
        print(f"  Parent: {parent_summary}", file=sys.stderr, flush=True)

    # Create worktree in a temp directory
    worktree_dir = tempfile.mkdtemp(prefix="portcullis-replay-")

    try:
        # 1. Create detached worktree at the target commit
        if is_tty:
            print(f"  Creating worktree at {commit_hash[:8]}...", file=sys.stderr, flush=True)

        result = subprocess.run(
            ["git", "worktree", "add", "--detach", worktree_dir, commit_hash],
            capture_output=True, text=True,
            cwd=repo_path, timeout=60,
        )
        if result.returncode != 0:
            raise RuntimeError(f"git worktree add failed: {result.stderr.strip()}")

        # 2. Symlink node_modules if present (for TS indexing)
        node_modules = os.path.join(repo_path, "node_modules")
        wt_node_modules = os.path.join(worktree_dir, "node_modules")
        if os.path.isdir(node_modules) and not os.path.exists(wt_node_modules):
            os.symlink(node_modules, wt_node_modules)

        # 3. Build SCIP index from the worktree
        if is_tty:
            print(f"  Indexing worktree...", file=sys.stderr, flush=True)

        # Ensure src is on path for the worktree too
        wt_src = os.path.join(worktree_dir, "src")
        if os.path.isdir(wt_src) and wt_src not in sys.path:
            sys.path.insert(0, wt_src)

        t0 = time.time()
        index = await _build_scip_index(worktree_dir, is_tty)
        t1 = time.time()

        if is_tty:
            elapsed = t1 - t0
            ndocs = len(index.documents) if index else 0
            print(f"  Index: {ndocs} documents ({elapsed:.1f}s)", file=sys.stderr, flush=True)

        # Patch index commit_hash to match the replayed commit
        if index:
            index.commit_hash = commit_hash

        # 4. Build graph from the worktree index
        graph = None
        if index and index.documents:
            if is_tty:
                print(f"  Building dependency graph...", file=sys.stderr, flush=True)
            graph = _build_graph_from_index(index)
            if is_tty:
                print(
                    f"  Graph: {graph.total_nodes} nodes, {graph.total_edges} edges",
                    file=sys.stderr, flush=True,
                )
        else:
            if is_tty:
                print("  No SCIP index available. Graph-dependent findings will be limited.",
                      file=sys.stderr, flush=True)

        # 5. Compute the single-commit diff: parent -> commit
        diff_result = subprocess.run(
            ["git", "diff", parent_hash, commit_hash],
            capture_output=True, text=True,
            cwd=repo_path, timeout=60,
        )
        if diff_result.returncode != 0:
            raise RuntimeError(f"git diff failed: {diff_result.stderr.strip()}")

        diff_text = diff_result.stdout
        if not diff_text.strip():
            from cli.formatters import GateReport
            if is_tty:
                print("  No changes in this commit.", file=sys.stderr, flush=True)
            return GateReport(
                findings=[], suppressed_findings=[], drift={},
                metadata={"repo_path": repo_path, "base_ref": parent_hash[:8],
                          "head_ref": commit_hash[:8],
                          "replay_commit": commit_hash,
                          "timestamp": datetime.utcnow().isoformat()},
            )

        if is_tty:
            line_count = diff_text.count('\n')
            print(f"  Diff: {line_count} lines", file=sys.stderr, flush=True)

        # 6. Initialize GitService pointing at the WORKTREE
        #    so enrichment (git log/blame) resolves against that checkout
        from services.git_service import GitService
        wt_git_service = GitService(worktree_dir)

        # 7. Run the analysis pipeline
        #    The pipeline sees the graph built FROM that commit's code,
        #    and the diff is parent→commit — exactly right.
        report = await run_analysis(
            wt_git_service, index, graph, diff_text,
            parent_hash[:8], args, worktree_dir, layout=layout,
        )

        # Patch metadata to show this was a replay
        report.metadata["replay_commit"] = commit_hash
        report.metadata["replay_summary"] = _get_commit_summary(repo_path, commit_hash)
        report.metadata["head_ref"] = commit_hash[:8]
        report.metadata["repo_path"] = repo_path  # Report original repo, not worktree

        return report

    finally:
        # 8. Clean up worktree
        if is_tty:
            print(f"  Cleaning up worktree...", file=sys.stderr, flush=True)

        # Remove node_modules symlink first (don't let git worktree remove follow it)
        wt_nm = os.path.join(worktree_dir, "node_modules")
        if os.path.islink(wt_nm):
            os.unlink(wt_nm)

        # git worktree remove
        subprocess.run(
            ["git", "worktree", "remove", "--force", worktree_dir],
            capture_output=True, text=True,
            cwd=repo_path, timeout=30,
        )

        # Fallback: if directory still exists, nuke it
        if os.path.exists(worktree_dir):
            shutil.rmtree(worktree_dir, ignore_errors=True)

        # Prune stale worktree refs
        subprocess.run(
            ["git", "worktree", "prune"],
            capture_output=True, text=True,
            cwd=repo_path, timeout=10,
        )


async def main():
    """CLI entry point."""
    # Install signal handlers
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    parser = build_parser()
    args = parser.parse_args()

    if args.verbose:
        logging.basicConfig(level=logging.DEBUG)
    else:
        logging.basicConfig(level=logging.WARNING)

    is_tty = sys.stdout.isatty() and args.format != 'json'

    try:
        # Determine repo path
        repo_path = args.repo
        if repo_path is None:
            repo_path = _find_repo_root(os.getcwd())
            if repo_path is None:
                print("Error: Not inside a git repository.", file=sys.stderr)
                sys.exit(2)

        # Ensure src is on the path for imports
        src_path = os.path.join(repo_path, "src")
        if os.path.isdir(src_path) and src_path not in sys.path:
            sys.path.insert(0, src_path)

        # Detect repo layout (monorepo vs standard) — once, reused everywhere
        layout = detect_layout(repo_path)

        # ---- Deep history mode: temporal snapshot pipeline ----
        if getattr(args, 'deep_history', False):
            from cli.deep_history.runner import (
                run_snapshot_pipeline, DeepHistoryConfig, auto_detect_projects,
                print_snapshot_summary,
            )
            from cli.deep_history.sampler import SamplingConfig

            dh_config = DeepHistoryConfig(
                sampling=SamplingConfig(
                    max_snapshots=args.max_snapshots,
                    min_interval_days=args.min_interval_days,
                ),
                projects=auto_detect_projects(repo_path),
                dry_run=getattr(args, 'dry_run', False),
                last_n_commits=getattr(args, 'last_n_commits', None),
            )

            snapshots = await run_snapshot_pipeline(repo_path, dh_config)
            print_snapshot_summary(snapshots)

            # Step 2: Temporal Analysis Layer
            if not getattr(args, 'dry_run', False):
                from cli.deep_history.snapshot import compute_edge_provenance, get_snapshot_cache_dir
                from cli.deep_history.analyses.report import generate_report, format_report_text

                # Build edge provenance
                edge_provenance = compute_edge_provenance(snapshots)

                # Graph loader for P2 analyses
                import gzip, json
                cache_dir = get_snapshot_cache_dir(repo_path, dh_config.cache_dir)
                def _load_graph(commit_prefix):
                    graphs_dir = cache_dir / "graphs"
                    for f in graphs_dir.glob(f"{commit_prefix}*.graph.json.gz"):
                        with gzip.open(f, "rt") as fh:
                            return json.load(fh)
                    return None

                lightweight = getattr(args, 'lightweight', False)
                single_analysis = getattr(args, 'analysis', None)

                report = generate_report(
                    snapshots, edge_provenance,
                    graph_loader=None if lightweight else _load_graph,
                    lightweight=lightweight,
                    single_analysis=single_analysis,
                )
                print(format_report_text(report))

            sys.exit(0)

        # ---- Replay mode: historical commit analysis via worktree ----
        if args.replay:
            if args.format == 'json':
                saved_stdout = sys.stdout
                sys.stdout = sys.stderr
            try:
                report = await replay_commit(repo_path, args.replay, args, layout=layout)
            finally:
                if args.format == 'json':
                    sys.stdout = saved_stdout
        else:
            # ---- Normal mode ----
            # Bootstrap — redirect stdout to stderr during indexing to protect
            # JSON output from upstream print() calls that lack file=sys.stderr
            if args.format == 'json':
                saved_stdout = sys.stdout
                sys.stdout = sys.stderr
            try:
                git_service, scip_index, graph = await bootstrap(
                    repo_path,
                    rebuild=args.rebuild,
                    no_cache=args.no_cache,
                    is_tty=is_tty,
                    scip_file=getattr(args, 'scip_file', None),
                )
            finally:
                if args.format == 'json':
                    sys.stdout = saved_stdout

            # Get diff
            diff_text, base_ref = get_diff(git_service, args)
            if not diff_text or not diff_text.strip():
                if is_tty:
                    print("No changes detected.", file=sys.stderr)
                sys.exit(0)

            # Run analysis
            report = await run_analysis(
                git_service, scip_index, graph, diff_text, base_ref, args, repo_path,
                layout=layout,
            )

        # Format and print
        from cli.formatters import format_json, format_text

        if args.format == 'json':
            print(format_json(report))
        else:
            print(format_text(report))

        # Exit code
        if report.should_fail(args.fail_on):
            sys.exit(1)
        else:
            sys.exit(0)

    except GracefulExit:
        print("\nCancelled.", file=sys.stderr)
        sys.exit(2)
    except SystemExit:
        raise
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        if args.verbose:
            import traceback
            traceback.print_exc()
        sys.exit(2)
