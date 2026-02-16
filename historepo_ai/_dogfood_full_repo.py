#!/usr/bin/env python3
"""
Full-repo dogfood: Structural edge emission across the entire Portcullis monorepo.

Indexes ALL sub-projects using both SCIP and tree-sitter:
  - historepo_ai/      (Python:     scip-python + tree-sitter-python)
  - historepo-vscode/   (TypeScript: scip-typescript + tree-sitter-typescript)
  - portcullis-codex/   (TypeScript: scip-typescript + tree-sitter-typescript)
  - portcullis_ui/      (TypeScript: scip-typescript + tree-sitter-typescript)

Merges all indices into a single graph with emit_structural_edges=True,
then reports full structural analysis across the entire codebase.

Usage:
    cd historepo_ai && python _dogfood_full_repo.py
"""
import sys
import os
import asyncio
import subprocess
import logging
from datetime import datetime, timezone
from collections import defaultdict
from typing import Dict, List, Any, Optional, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

logging.basicConfig(level=logging.INFO, format='%(name)s: %(message)s')
logger = logging.getLogger("dogfood-full")


# ═══════════════════════════════════════════════════════════════════════
# Index-to-dict conversion (same as _dogfood_structural_edges.py)
# ═══════════════════════════════════════════════════════════════════════

def _index_to_dict(index) -> dict:
    """Convert an Index object to a dictionary."""
    if isinstance(index, dict):
        return index

    documents = []
    for doc in getattr(index, 'documents', []):
        doc_dict = {
            "relative_path": getattr(doc, 'relative_path', ''),
            "language": doc.language.value if hasattr(doc.language, 'value') else str(getattr(doc, 'language', '')),
            "occurrences": [],
            "symbols": [],
        }
        for occ in getattr(doc, 'occurrences', []):
            occ_dict = {
                "symbol": getattr(occ, 'symbol', ''),
                "symbol_roles": int(occ.symbol_roles) if hasattr(occ, 'symbol_roles') else 0,
                "range": [],
            }
            if hasattr(occ, 'range') and occ.range:
                if hasattr(occ.range, 'to_scip_range'):
                    occ_dict["range"] = occ.range.to_scip_range()
                elif hasattr(occ.range, 'start') and hasattr(occ.range, 'end'):
                    occ_dict["range"] = [
                        occ.range.start.line, occ.range.start.character,
                        occ.range.end.line, occ.range.end.character,
                    ]
            if hasattr(occ, 'enclosing_range') and occ.enclosing_range:
                if hasattr(occ.enclosing_range, 'to_scip_range'):
                    occ_dict["enclosing_range"] = occ.enclosing_range.to_scip_range()
            doc_dict["occurrences"].append(occ_dict)

        for sym in getattr(doc, 'symbols', []):
            sym_dict = {
                "symbol": getattr(sym, 'symbol', ''),
                "display_name": getattr(sym, 'display_name', ''),
                "documentation": list(getattr(sym, 'documentation', [])),
                "signature_documentation": getattr(sym, 'signature_documentation', ''),
                "enclosing_symbol": getattr(sym, 'enclosing_symbol', ''),
            }
            doc_dict["symbols"].append(sym_dict)

        documents.append(doc_dict)

    return {
        "documents": documents,
        "external_symbols": [],
        "commit_hash": getattr(index, 'commit_hash', ''),
    }


# ═══════════════════════════════════════════════════════════════════════
# Symbol prefix normalization
# ═══════════════════════════════════════════════════════════════════════

def _detect_and_normalize_python_prefix(index_dict: dict) -> None:
    """Rewrite non-dot Python project prefixes so _is_local_project_symbol accepts them."""
    project_prefix = None
    for doc in index_dict.get("documents", []):
        for occ in doc.get("occurrences", []):
            sym = occ.get("symbol", "")
            if sym.startswith("scip-python python ") and not sym.startswith("scip-python python . "):
                parts = sym.split(" ", 4)
                if len(parts) >= 5:
                    project_prefix = f"scip-python python {parts[2]} {parts[3]} "
                    break
        if project_prefix:
            break

    if not project_prefix:
        logger.info("  Python symbol prefix: already uses '.' (no rewriting needed)")
        return

    canonical = f"scip-python python . {project_prefix.split(' ')[3]} "
    logger.info(f"  Normalizing Python prefix: '{project_prefix.rstrip()}' → '{canonical.rstrip()}'")

    count = 0
    for doc in index_dict.get("documents", []):
        for occ in doc.get("occurrences", []):
            if occ.get("symbol", "").startswith(project_prefix):
                occ["symbol"] = occ["symbol"].replace(project_prefix, canonical, 1)
                count += 1
        for sym in doc.get("symbols", []):
            if sym.get("symbol", "").startswith(project_prefix):
                sym["symbol"] = sym["symbol"].replace(project_prefix, canonical, 1)
                count += 1
            if sym.get("enclosing_symbol", "").startswith(project_prefix):
                sym["enclosing_symbol"] = sym["enclosing_symbol"].replace(project_prefix, canonical, 1)
                count += 1
    logger.info(f"  Rewrote {count} Python symbol references")


# ═══════════════════════════════════════════════════════════════════════
# Path prefixing for multi-project merge
# ═══════════════════════════════════════════════════════════════════════

def _prefix_document_paths(index_dict: dict, prefix: str) -> None:
    """Prefix all document relative_path values with a subdirectory name."""
    for doc in index_dict.get("documents", []):
        old_path = doc.get("relative_path", "")
        if old_path and not old_path.startswith(prefix + "/"):
            doc["relative_path"] = f"{prefix}/{old_path}"


# ═══════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════

async def main():
    from services.git_service import GitService
    from services.temporal.dependency_tracker import DependencyTracker
    from models.edge_types import EdgeType

    historepo_dir = os.path.dirname(os.path.abspath(__file__))
    git_root = subprocess.check_output(
        ['git', 'rev-parse', '--show-toplevel'], cwd=historepo_dir
    ).decode().strip()

    git_service = GitService(git_root)

    head = subprocess.check_output(
        ['git', 'rev-parse', 'HEAD'], cwd=git_root
    ).decode().strip()

    print()
    print("=" * 70)
    print("  FULL-REPO DOGFOOD: Structural Edge Emission")
    print(f"  Repository: {git_root}")
    print(f"  HEAD: {head[:8]}")
    print("=" * 70)
    print()

    # Sub-project definitions
    TS_PROJECTS = [
        ("historepo-vscode", os.path.join(git_root, "historepo-vscode")),
        ("portcullis-codex", os.path.join(git_root, "portcullis-codex")),
        ("portcullis_ui", os.path.join(git_root, "portcullis_ui")),
    ]
    PY_PROJECT = ("historepo_ai", historepo_dir)

    all_documents = []
    indexing_stats = {}

    # ══════════════════════════════════════════════════════════════════
    # Phase 1a: Index Python (historepo_ai) via scip-python
    # ══════════════════════════════════════════════════════════════════
    py_name, py_path = PY_PROJECT
    logger.info(f"Phase 1a: Indexing {py_name}/ via PythonSCIPExtractor...")
    from services.scip.python_scip_extractor import PythonSCIPExtractor
    py_extractor = PythonSCIPExtractor(py_path)
    py_index = await py_extractor.index_repository()

    if py_index and py_index.documents:
        py_dict = _index_to_dict(py_index)
        _detect_and_normalize_python_prefix(py_dict)
        _prefix_document_paths(py_dict, py_name)
        all_documents.extend(py_dict["documents"])
        indexing_stats[py_name] = {
            "documents": len(py_dict["documents"]),
            "method": "scip-python",
            "language": "Python",
        }
        logger.info(f"  ✓ {py_name}: {len(py_dict['documents'])} documents (scip-python)")
    else:
        logger.error(f"  ✗ {py_name}: Failed to index")
        indexing_stats[py_name] = {"documents": 0, "method": "FAILED", "language": "Python"}

    # ══════════════════════════════════════════════════════════════════
    # Phase 1b: Index TypeScript projects via scip-typescript (with fallback)
    # ══════════════════════════════════════════════════════════════════
    from services.scip.typescript_scip_extractor import TypeScriptSCIPExtractorWithFallback

    for ts_name, ts_path in TS_PROJECTS:
        if not os.path.isdir(ts_path):
            logger.warning(f"  ⚠ {ts_name}: Directory not found, skipping")
            continue

        logger.info(f"Phase 1b: Indexing {ts_name}/ via TypeScriptSCIPExtractor...")
        ts_extractor = TypeScriptSCIPExtractorWithFallback(ts_path)
        try:
            ts_index = await ts_extractor.index_repository()
        except Exception as e:
            logger.error(f"  ✗ {ts_name}: Indexing failed: {e}")
            indexing_stats[ts_name] = {"documents": 0, "method": "FAILED", "language": "TypeScript"}
            continue

        if ts_index and ts_index.documents:
            ts_dict = _index_to_dict(ts_index)
            _prefix_document_paths(ts_dict, ts_name)
            method = "tree-sitter" if getattr(ts_extractor, '_using_fallback', False) else "scip-typescript"
            all_documents.extend(ts_dict["documents"])
            indexing_stats[ts_name] = {
                "documents": len(ts_dict["documents"]),
                "method": method,
                "language": "TypeScript",
            }
            logger.info(f"  ✓ {ts_name}: {len(ts_dict['documents'])} documents ({method})")
        else:
            logger.warning(f"  ⚠ {ts_name}: No documents produced")
            indexing_stats[ts_name] = {"documents": 0, "method": "empty", "language": "TypeScript"}

    # ══════════════════════════════════════════════════════════════════
    # Phase 2: Merge into single index
    # ══════════════════════════════════════════════════════════════════
    logger.info(f"Phase 2: Merging {len(all_documents)} documents from {len(indexing_stats)} projects...")

    merged_index = {
        "documents": all_documents,
        "external_symbols": [],
        "commit_hash": head,
    }

    # Count occurrences and symbols
    total_occs = sum(len(doc.get("occurrences", [])) for doc in all_documents)
    total_syms = sum(len(doc.get("symbols", [])) for doc in all_documents)

    # Count enclosing_symbol population
    with_enclosing = 0
    for doc in all_documents:
        for sym in doc.get("symbols", []):
            if sym.get("enclosing_symbol"):
                with_enclosing += 1

    logger.info(f"  Merged: {len(all_documents)} documents, {total_occs} occurrences, {total_syms} symbols")
    logger.info(f"  SymbolInformation: {total_syms} total, {with_enclosing} have enclosing_symbol ({100*with_enclosing/max(total_syms,1):.0f}%)")

    # Language breakdown
    py_docs = sum(1 for d in all_documents if d.get("relative_path", "").endswith('.py'))
    ts_docs = sum(1 for d in all_documents
                  if any(d.get("relative_path", "").endswith(ext)
                         for ext in ('.ts', '.tsx', '.js', '.jsx')))
    logger.info(f"  By language: {py_docs} Python, {ts_docs} TypeScript/JS")

    # ══════════════════════════════════════════════════════════════════
    # Phase 3: Build graph with structural edges
    # ══════════════════════════════════════════════════════════════════
    logger.info("Phase 3: Building graph with emit_structural_edges=True...")

    class _StubSCIP:
        pass

    tracker = DependencyTracker(
        git_service=git_service,
        scip_service=_StubSCIP(),
        emit_structural_edges=True,
    )

    # Source root is the git root, so AST cache resolves
    # "historepo_ai/src/services/foo.py" -> "/path/to/repo/historepo_ai/src/services/foo.py"
    graph = tracker._build_graph_from_index(merged_index, head, source_root=git_root)

    # ══════════════════════════════════════════════════════════════════
    # Phase 4: Report
    # ══════════════════════════════════════════════════════════════════
    edge_counts: Dict[str, int] = {}
    for _, _, data in graph.iter_dependencies():
        etype = data.get("dependency_type", "unknown")
        edge_counts[etype] = edge_counts.get(etype, 0) + 1

    # Per-project node/edge breakdown
    project_nodes: Dict[str, int] = defaultdict(int)
    project_node_kinds: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for sym_id, data in graph.iter_symbols():
        fp = data.get("file_path", "")
        project = fp.split("/")[0] if "/" in fp else "(root)"
        project_nodes[project] += 1
        kind = data.get("kind", "unknown")
        project_node_kinds[project][kind] += 1

    project_edges: Dict[str, int] = defaultdict(int)
    cross_project_edges: Dict[str, int] = defaultdict(int)
    for src_id, tgt_id, data in graph.iter_dependencies():
        src_data = graph.get_symbol(src_id)
        tgt_data = graph.get_symbol(tgt_id)
        src_fp = src_data.get("file_path", "") if src_data else ""
        tgt_fp = tgt_data.get("file_path", "") if tgt_data else ""
        src_proj = src_fp.split("/")[0] if "/" in src_fp else "(root)"
        tgt_proj = tgt_fp.split("/")[0] if "/" in tgt_fp else "(root)"
        if src_proj == tgt_proj:
            project_edges[src_proj] += 1
        else:
            edge_key = f"{src_proj} → {tgt_proj}"
            cross_project_edges[edge_key] += 1

    # ══════════════════════════════════════════════════════════════════
    # Output
    # ══════════════════════════════════════════════════════════════════
    print()
    print("=" * 70)
    print("DOGFOOD: Full-Repo Structural Edge Emission Results")
    print("=" * 70)

    # Indexing summary
    print()
    print("─" * 70)
    print("Indexing Summary:")
    print(f"{'Project':<24s} {'Language':<12s} {'Indexer':<20s} {'Docs':>6s}")
    print("─" * 70)
    for proj, stats in sorted(indexing_stats.items()):
        print(f"  {proj:<22s} {stats['language']:<12s} {stats['method']:<20s} {stats['documents']:>6d}")
    print(f"  {'TOTAL':<22s} {'':12s} {'':20s} {len(all_documents):>6d}")

    # Graph totals
    print()
    print("─" * 70)
    print(f"Total nodes: {graph.total_nodes}")
    print(f"Total edges: {graph.total_edges}")
    print()

    # Edge type distribution
    print("Edge type distribution:")
    for etype, count in sorted(edge_counts.items(), key=lambda x: -x[1]):
        marker = " *** STRUCTURAL" if etype in EdgeType.STRUCTURAL else ""
        print(f"  {etype:25s} {count:5d}{marker}")

    contains_count = edge_counts.get("contains", 0)
    overrides_count = edge_counts.get("overrides", 0)
    print()
    print(f"CONTAINS edges: {contains_count}")
    print(f"OVERRIDES edges: {overrides_count}")

    # Per-project breakdown
    print()
    print("─" * 70)
    print("Per-project breakdown:")
    print(f"  {'Project':<24s} {'Nodes':>8s} {'Intra-Edges':>12s} {'Kinds':>40s}")
    print("─" * 70)
    for proj in sorted(project_nodes.keys()):
        kinds = project_node_kinds[proj]
        kinds_str = ", ".join(f"{k}={v}" for k, v in sorted(kinds.items(), key=lambda x: -x[1]))
        print(f"  {proj:<24s} {project_nodes[proj]:>8d} {project_edges.get(proj, 0):>12d}   {kinds_str}")

    # Cross-project edges
    if cross_project_edges:
        print()
        print("─" * 70)
        print("Cross-project edges:")
        for edge_key, count in sorted(cross_project_edges.items(), key=lambda x: -x[1]):
            print(f"  {edge_key:<50s} {count:>5d}")

    # ── Sample CONTAINS ──
    if contains_count > 0:
        print()
        print("─" * 70)
        print("Sample CONTAINS (classes with 3+ members):")
        shown = 0
        for sym_id, data in graph.iter_symbols():
            if data.get("kind") == "class" and not data.get("is_external"):
                contained = graph.get_contained_symbols(sym_id)
                if len(contained) >= 3:
                    name = data.get("display_name", sym_id)
                    fp = data.get("file_path", "")
                    methods = graph.get_class_methods(sym_id)
                    public = graph.get_public_api_surface(sym_id)
                    project = fp.split("/")[0] if "/" in fp else "(root)"
                    print(f"  [{project}] {name}: {len(contained)} contained "
                          f"({len(methods)} methods, {len(public)} public)")
                    shown += 1
                    if shown >= 20:
                        break

    # ── Sample OVERRIDES ──
    if overrides_count > 0:
        print()
        print("─" * 70)
        print("Sample OVERRIDES:")
        shown = 0
        for sym_id, data in graph.iter_symbols():
            if data.get("kind") == "method" and not data.get("is_external"):
                overrides = graph.get_overrides(sym_id)
                if overrides:
                    name = data.get("display_name", sym_id)
                    fp = data.get("file_path", "")
                    project = fp.split("/")[0] if "/" in fp else "(root)"
                    override_names = [graph.get_display_name(o) for o in overrides]
                    print(f"  [{project}] {name} overridden by: {', '.join(override_names)}")
                    shown += 1
                    if shown >= 15:
                        break

    # ── Inheritance-aware impact ──
    print()
    print("─" * 70)
    print("Inheritance-aware impact validation:")
    found_any = False
    for sym_id, data in graph.iter_symbols():
        if data.get("kind") == "method" and not data.get("is_external"):
            overrides = graph.get_overrides(sym_id)
            if len(overrides) >= 2:
                found_any = True
                name = data.get("display_name", sym_id)
                fp = data.get("file_path", "")
                project = fp.split("/")[0] if "/" in fp else "(root)"
                direct = graph.get_dependents(sym_id)
                all_affected = set(direct)
                for o in overrides:
                    all_affected.update(graph.get_dependents(o))

                direct_only = len(direct)
                with_overrides = len(all_affected)

                print(f"  [{project}] {name}:")
                print(f"    Direct dependents: {direct_only}")
                print(f"    Override methods: {len(overrides)}")
                print(f"    Total impact (with overrides): {with_overrides}")
                if direct_only > 0:
                    print(f"    Multiplier: {with_overrides / direct_only:.1f}x")

    if not found_any:
        print("  (No base methods with 2+ overrides found)")

    # ── Package graph summary ──
    print()
    print("─" * 70)
    print("Package graph:")
    if hasattr(graph, 'package_count'):
        print(f"  Packages: {graph.package_count}")
        print(f"  Cross-package dependency edges: {graph.package_edge_count}")
    else:
        print("  (Package graph not available)")

    print()
    print("=" * 70)
    print("FULL-REPO DOGFOOD COMPLETE")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
