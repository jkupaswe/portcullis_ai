#!/usr/bin/env python3
"""
Dogfood script: Run structural edge emission on the Portcullis codebase.

Follows the same pattern as analyze_repository_temporal:
1. Index HEAD using PythonSCIPExtractor
2. Convert Index object to dict via _index_to_dict
3. Feed to DependencyTracker._build_graph_from_index with emit_structural_edges=True
4. Report CONTAINS/OVERRIDES statistics
"""
import sys
import os
import asyncio
import subprocess
import logging
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

logging.basicConfig(level=logging.INFO, format='%(name)s: %(message)s')
logger = logging.getLogger("dogfood")


def _index_to_dict(index) -> dict:
    """Convert an Index object to a dictionary (from temporal_scip_service pattern)."""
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


def _detect_and_normalize_prefix(index_dict: dict) -> None:
    """Rewrite non-dot project prefixes so _is_local_project_symbol accepts them.

    scip-python reads pyproject.toml and may produce symbols like:
        scip-python python historepository-ai 1.0.0 `module`/Class#method().
    but _is_local_project_symbol() only recognises:
        scip-python python . 1.0.0 ...

    We detect the actual project-name prefix from the first symbol and
    rewrite all occurrences in-place.
    """
    # Detect the project prefix from the first occurrence symbol
    project_prefix = None
    for doc in index_dict.get("documents", []):
        for occ in doc.get("occurrences", []):
            sym = occ.get("symbol", "")
            if sym.startswith("scip-python python ") and not sym.startswith("scip-python python . "):
                # Extract: "scip-python python <name> <version> "
                parts = sym.split(" ", 4)
                if len(parts) >= 5:
                    project_prefix = f"scip-python python {parts[2]} {parts[3]} "
                    break
        if project_prefix:
            break

    if not project_prefix:
        logger.info("  Symbol prefix: already uses '.' (no rewriting needed)")
        return

    canonical = f"scip-python python . {project_prefix.split(' ')[3]} "
    logger.info(f"  Normalizing symbol prefix: '{project_prefix.rstrip()}' → '{canonical.rstrip()}'")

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
    logger.info(f"  Rewrote {count} symbol references")


async def main():
    from services.git_service import GitService
    from services.temporal.dependency_tracker import DependencyTracker
    from models.edge_types import EdgeType

    repo_path = os.path.dirname(os.path.abspath(__file__))
    git_root = subprocess.check_output(
        ['git', 'rev-parse', '--show-toplevel'], cwd=repo_path
    ).decode().strip()

    git_service = GitService(git_root)

    head = subprocess.check_output(
        ['git', 'rev-parse', 'HEAD'], cwd=git_root
    ).decode().strip()

    # Source root for AST parsing must be the historepo_ai directory
    # (where SCIP indexed from), not the parent git root
    source_root = repo_path

    # ── Phase 1: Index HEAD using PythonSCIPExtractor ──
    logger.info(f"Phase 1: Indexing HEAD ({head[:8]}) via PythonSCIPExtractor...")
    from services.scip.python_scip_extractor import PythonSCIPExtractor
    extractor = PythonSCIPExtractor(repo_path)
    index = await extractor.index_repository()
    if not index or not index.documents:
        logger.error("Failed to index HEAD")
        sys.exit(1)
    logger.info(f"  Index: {len(index.documents)} documents")

    # ── Phase 2: Convert to dict ──
    logger.info("Phase 2: Converting Index object to dict...")
    index_dict = _index_to_dict(index)
    index_dict["commit_hash"] = head

    # ── Phase 2b: Normalize symbol prefixes ──
    # scip-python auto-detects project name from pyproject.toml, producing
    # "scip-python python historepository-ai 1.0.0 ..." symbols.
    # _is_local_project_symbol() only accepts "scip-python python . " prefix.
    # Normalize so the tracker recognizes them as local symbols.
    _detect_and_normalize_prefix(index_dict)

    # Count enclosing_symbol population
    total_syms = 0
    with_enclosing = 0
    for doc in index_dict["documents"]:
        for sym in doc.get("symbols", []):
            total_syms += 1
            if sym.get("enclosing_symbol"):
                with_enclosing += 1
    logger.info(f"  SymbolInformation: {total_syms} total, {with_enclosing} have enclosing_symbol ({100*with_enclosing/max(total_syms,1):.0f}%)")

    # ── Phase 3: Build graph with structural edges ──
    logger.info("Phase 3: Building graph with emit_structural_edges=True...")

    # DependencyTracker needs a scip_service but we won't use it for graph building
    class _StubSCIP:
        pass

    tracker = DependencyTracker(
        git_service=git_service,
        scip_service=_StubSCIP(),
        emit_structural_edges=True,
    )

    graph = tracker._build_graph_from_index(index_dict, head, source_root=source_root)

    # ── Phase 4: Report ──
    edge_counts = {}
    for _, _, data in graph.iter_dependencies():
        etype = data.get("dependency_type", "unknown")
        edge_counts[etype] = edge_counts.get(etype, 0) + 1

    print("\n" + "=" * 60)
    print("DOGFOOD: Structural Edge Emission Results")
    print("=" * 60)
    print(f"Total nodes: {graph.total_nodes}")
    print(f"Total edges: {graph.total_edges}")
    print()
    print("Edge type distribution:")
    for etype, count in sorted(edge_counts.items(), key=lambda x: -x[1]):
        marker = " *** NEW" if etype in EdgeType.STRUCTURAL else ""
        print(f"  {etype:25s} {count:5d}{marker}")

    contains_count = edge_counts.get("contains", 0)
    overrides_count = edge_counts.get("overrides", 0)
    print()
    print(f"CONTAINS edges: {contains_count}")
    print(f"OVERRIDES edges: {overrides_count}")

    # ── Sample CONTAINS ──
    if contains_count > 0:
        print()
        print("-" * 60)
        print("Sample CONTAINS (classes with 3+ members):")
        shown = 0
        for sym_id, data in graph.iter_symbols():
            if data.get("kind") == "class" and not data.get("is_external"):
                contained = graph.get_contained_symbols(sym_id)
                if len(contained) >= 3:
                    name = data.get("display_name", sym_id)
                    methods = graph.get_class_methods(sym_id)
                    public = graph.get_public_api_surface(sym_id)
                    print(f"  {name}: {len(contained)} contained ({len(methods)} methods, {len(public)} public)")
                    shown += 1
                    if shown >= 10:
                        break

    # ── Sample OVERRIDES ──
    if overrides_count > 0:
        print()
        print("-" * 60)
        print("Sample OVERRIDES:")
        shown = 0
        for sym_id, data in graph.iter_symbols():
            if data.get("kind") == "method" and not data.get("is_external"):
                overrides = graph.get_overrides(sym_id)
                if overrides:
                    name = data.get("display_name", sym_id)
                    override_names = [graph.get_display_name(o) for o in overrides]
                    print(f"  {name} overridden by: {', '.join(override_names)}")
                    shown += 1
                    if shown >= 10:
                        break

    # ── Inheritance-aware impact ──
    print()
    print("-" * 60)
    print("Inheritance-aware impact validation:")
    found_any = False
    for sym_id, data in graph.iter_symbols():
        if data.get("kind") == "method" and not data.get("is_external"):
            overrides = graph.get_overrides(sym_id)
            if len(overrides) >= 2:
                found_any = True
                name = data.get("display_name", sym_id)
                direct = graph.get_dependents(sym_id)
                all_affected = set(direct)
                for o in overrides:
                    all_affected.update(graph.get_dependents(o))

                direct_only = len(direct)
                with_overrides = len(all_affected)

                print(f"  {name}:")
                print(f"    Direct dependents: {direct_only}")
                print(f"    Override methods: {len(overrides)}")
                print(f"    Total impact (with overrides): {with_overrides}")
                if direct_only > 0:
                    print(f"    Multiplier: {with_overrides / direct_only:.1f}x")

    if not found_any:
        print("  (No base methods with 2+ overrides found)")

    print()
    print("=" * 60)
    print("DOGFOOD COMPLETE")


if __name__ == "__main__":
    asyncio.run(main())
