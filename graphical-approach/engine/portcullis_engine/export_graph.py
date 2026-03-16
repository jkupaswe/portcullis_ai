#!/usr/bin/env python3
"""Export Memgraph nodes and edges to CSV files.

Two modes of operation:

  1. **bolt** (default) — connect to a running Memgraph container and query
     the graph via Cypher.  Requires the container to be up (start the engine
     with ``--keep-container`` so it stays alive after analysis).

  2. **parse** — re-parse the repository with the same Tree-sitter + SCIP
     pipeline the engine uses and write node/edge data directly to CSV.
     No Docker or Memgraph needed.

Outputs
-------
  nodes.csv — node_id, name, kind, file_path
  edges.csv — source_node_id, target_node_id, edge_type
"""

from __future__ import annotations

import argparse
import csv
import logging
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)

# ── Column schemas ──────────────────────────────────────────────────────────

NODE_COLS = ["node_id", "name", "kind", "file_path", "language"]
EDGE_COLS = ["source_node_id", "target_node_id", "edge_type", "classification", "line", "import_visible_file"]


# ── Mode 1: Export from a live Memgraph via Bolt ────────────────────────────

def export_from_bolt(bolt_uri: str, out_dir: Path) -> Tuple[int, int]:
    """Query a running Memgraph instance and write CSVs."""
    from neo4j import GraphDatabase  # type: ignore[import-untyped]

    driver = GraphDatabase.driver(bolt_uri, auth=("", ""))

    nodes_path = out_dir / "nodes.csv"
    edges_path = out_dir / "edges.csv"

    node_count = 0
    edge_count = 0

    try:
        with driver.session() as session:
            # ── Nodes ───────────────────────────────────────────────────
            result = session.run(
                "MATCH (n) RETURN id(n) AS nid, n.name AS name, "
                "n.kind AS kind, n.file_path AS file_path, "
                "n.language AS language "
                "ORDER BY id(n)"
            )
            with open(nodes_path, "w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=NODE_COLS)
                writer.writeheader()
                for rec in result:
                    writer.writerow(
                        {
                            "node_id": rec["nid"],
                            "name": rec["name"] or "",
                            "kind": rec["kind"] or "",
                            "file_path": rec["file_path"] or "",
                            "language": rec["language"] or "",
                        }
                    )
                    node_count += 1

            # ── Edges ───────────────────────────────────────────────────
            result = session.run(
                "MATCH (a)-[r]->(b) "
                "RETURN id(a) AS src, id(b) AS tgt, type(r) AS etype, "
                "r.classification AS classification, r.line AS line, "
                "r.import_visible_file AS import_visible_file "
                "ORDER BY id(a), id(b)"
            )
            with open(edges_path, "w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=EDGE_COLS)
                writer.writeheader()
                for rec in result:
                    writer.writerow(
                        {
                            "source_node_id": rec["src"],
                            "target_node_id": rec["tgt"],
                            "edge_type": rec["etype"],
                            "classification": rec["classification"] or "",
                            "line": rec["line"] if rec["line"] is not None else "",
                            "import_visible_file": rec["import_visible_file"] or "",
                        }
                    )
                    edge_count += 1
    finally:
        driver.close()

    return node_count, edge_count


# ── Mode 2: Re-parse the repo and build CSVs without Memgraph ──────────────

def export_from_parse(repo_path: Path, out_dir: Path) -> Tuple[int, int]:
    """Parse the repository and write node/edge CSVs directly."""
    from portcullis_engine.tree_sitter_parser import TreeSitterParser, CodeNode, ImportNode
    from portcullis_engine.scip_parser import SCIPParser, SCIPOccurrence
    from portcullis_engine.enrichment import (
        EdgeType,
        EnrichmentTelemetry,
        FileASTCache,
        classify_syntactic_context,
        resolve_edge_type,
    )
    from portcullis_engine.enrichment.import_visibility import (
        _path_to_module,
        _resolve_relative_import,
        build_file_to_package_map,
        build_import_path_pairs,
        ImportVisibilityFilter,
        resolve_import_visible_file,
    )
    from portcullis_engine.enrichment.scip_symbol_utils import determine_symbol_type, SymbolType

    repo = repo_path.resolve()

    # ── Parse ───────────────────────────────────────────────────────────
    logger.info("Parsing %s with Tree-sitter …", repo)
    ts = TreeSitterParser()
    code_nodes, import_nodes = ts.parse_directory(repo, repo)
    logger.info("Tree-sitter: %d code nodes, %d import records", len(code_nodes), len(import_nodes))

    scip = SCIPParser(repo)
    scip_available = scip.run_indexer()
    scip_symbols = []
    scip_occs: List[SCIPOccurrence] = []
    scip_rels = []
    if scip_available:
        scip_symbols, scip_occs, scip_rels = scip.parse_index()
        logger.info(
            "SCIP: %d symbols, %d occurrences, %d relationships",
            len(scip_symbols), len(scip_occs), len(scip_rels),
        )

    # ── Assign synthetic node IDs (mirrors the order Memgraph would use) ─
    qname_to_id: Dict[str, int] = {}
    next_id = 0

    for node in code_nodes:
        qname_to_id[node.qualified_name] = next_id
        next_id += 1

    # ── Enrich nodes with SCIP symbols ──────────────────────────────────
    # Mirrors graph_ingester.enrich_nodes_with_scip(): match tree-sitter
    # nodes to SCIP definition occurrences by (file_path, start_line).
    if scip_available and scip_occs:
        def_lookup: Dict[Tuple[str, int], List[str]] = {}
        for occ in scip_occs:
            if occ.is_definition:
                key = (occ.file_path, occ.line)
                def_lookup.setdefault(key, []).append(occ.symbol)

        enriched = 0
        for node in code_nodes:
            if node.kind == "MODULE":
                continue
            candidates = def_lookup.get((node.file_path, node.start_line), [])
            if not candidates:
                continue
            best = None
            for sym in candidates:
                if node.name in sym:
                    best = sym
                    break
            if best is None:
                best = candidates[0]
            node.scip_symbol = best
            enriched += 1
        logger.info("Enriched %d nodes with SCIP symbols.", enriched)

    # ── Write nodes.csv ─────────────────────────────────────────────────
    nodes_path = out_dir / "nodes.csv"
    with open(nodes_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=NODE_COLS)
        writer.writeheader()
        for node in code_nodes:
            writer.writerow(
                {
                    "node_id": qname_to_id[node.qualified_name],
                    "name": node.name,
                    "kind": node.kind,
                    "file_path": node.file_path,
                    "language": node.language,
                }
            )

    # ── Collect edges ───────────────────────────────────────────────────
    # Each edge is (source_id, target_id, edge_type, line, classification)
    edges: List[Tuple[int, int, str, int, str]] = []

    # CONTAINS — parent→child based on qualified-name hierarchy
    for node in code_nodes:
        if node.kind == "MODULE":
            continue
        parent_qname = node.qualified_name.rsplit(".", 1)[0]
        parent_id = qname_to_id.get(parent_qname)
        child_id = qname_to_id.get(node.qualified_name)
        if parent_id is not None and child_id is not None:
            edges.append((parent_id, child_id, "CONTAINS", None, "", ""))

    # IMPORTS — module→module (create External stubs as needed)
    for imp in import_nodes:
        src_mod = imp.file_path.replace("/", ".").replace("\\", ".")
        if src_mod.endswith(".py"):
            src_mod = src_mod[:-3]
        if src_mod.endswith(".__init__"):
            src_mod = src_mod[: -len(".__init__")]

        src_id = qname_to_id.get(src_mod)
        if src_id is None:
            continue

        tgt_id = qname_to_id.get(imp.module)
        if tgt_id is None:
            # Create a stub external-module entry
            tgt_id = next_id
            qname_to_id[imp.module] = tgt_id
            next_id += 1
            # Append the stub to nodes.csv
            with open(nodes_path, "a", newline="") as f:
                w = csv.DictWriter(f, fieldnames=NODE_COLS)
                w.writerow(
                    {
                        "node_id": tgt_id,
                        "name": imp.module.rsplit(".", 1)[-1] if imp.module else "",
                        "kind": "MODULE",
                        "file_path": "",
                        "language": imp.language,
                    }
                )
        edges.append((src_id, tgt_id, "IMPORTS", None, "", ""))

    # INHERITS — class→base class
    # Build per-file import binding map for base class resolution
    import_bindings: Dict[str, Dict[str, str]] = {}
    for imp in import_nodes:
        if not imp.module:
            continue
        bindings = import_bindings.setdefault(imp.file_path, {})
        for name in imp.names:
            bindings[name] = imp.module

    all_file_paths: Set[str] = {n.file_path for n in code_nodes}

    for node in code_nodes:
        if node.kind != "CLASS" or not node.base_classes:
            continue
        child_id = qname_to_id.get(node.qualified_name)
        if child_id is None:
            continue
        file_bindings = import_bindings.get(node.file_path, {})
        for base in node.base_classes:
            base_id = qname_to_id.get(base)
            if base_id is None:
                parent_mod = node.qualified_name.rsplit(".", 1)[0] if "." in node.qualified_name else ""
                base_qname = f"{parent_mod}.{base}" if parent_mod else base
                base_id = qname_to_id.get(base_qname)
            if base_id is None and base in file_bindings:
                src_module = file_bindings[base]
                if src_module.startswith("."):
                    resolved_file = _resolve_relative_import(
                        node.file_path, src_module, all_file_paths,
                    )
                    if resolved_file:
                        src_module = _path_to_module(resolved_file)
                base_id = qname_to_id.get(f"{src_module}.{base}")
                if base_id is None:
                    base_id = qname_to_id.get(src_module)
            if base_id is not None:
                edges.append((child_id, base_id, "INHERITS", None, "", ""))

    # ── SCIP-derived edges ──────────────────────────────────────────────
    if scip_available:
        # Build scip_symbol → node_id lookup from enriched nodes
        scip_to_id: Dict[str, int] = {}
        for node in code_nodes:
            if node.scip_symbol:
                nid = qname_to_id.get(node.qualified_name)
                if nid is not None:
                    scip_to_id[node.scip_symbol] = nid

        # SCIP relationship edges (IMPLEMENTS, TYPE_DEFINES, DEFINES, etc.)
        scip_rel_count = 0
        for rel in scip_rels:
            src_id = scip_to_id.get(rel.source_symbol)
            tgt_id = scip_to_id.get(rel.target_symbol)
            if src_id is not None and tgt_id is not None:
                edges.append((src_id, tgt_id, rel.kind.upper(), None, "", ""))
                scip_rel_count += 1
        logger.info("Created %d SCIP relationship edges.", scip_rel_count)

        # Enriched reference edges — mirrors
        # graph_ingester.create_enriched_reference_edges(): for every
        # non-definition occurrence, classify the syntactic context via
        # Tree-sitter and resolve the edge type.

        # Initialize enrichment pipeline
        telemetry = EnrichmentTelemetry()
        ast_cache = FileASTCache(max_size=4, telemetry=telemetry)

        # Build definition lookup: symbol → SCIPOccurrence
        defs: Dict[str, SCIPOccurrence] = {}
        for occ in scip_occs:
            if occ.is_definition and occ.symbol not in defs:
                defs[occ.symbol] = occ

        # Pre-compute: per-file list of container nodes for scope resolution
        file_containers: Dict[str, List[Tuple[int, int, int]]] = {}
        for node in code_nodes:
            if node.kind in ("FUNCTION", "METHOD", "CLASS"):
                nid = qname_to_id.get(node.qualified_name)
                if nid is not None:
                    file_containers.setdefault(node.file_path, []).append(
                        (node.start_line, node.end_line, nid)
                    )
        for fp in file_containers:
            file_containers[fp].sort()

        # Build set of definition symbols that map to enriched nodes
        defs_with_nodes = {sym for sym in scip_to_id}

        # Build cross-file pairs from SCIP symbol resolution.
        # For every reference occurrence, if the symbol resolves to a
        # definition in a different file, record the (source, def) pair.
        scip_cross_file_pairs: set = set()
        for occ in scip_occs:
            if occ.is_definition:
                continue
            def_occ = defs.get(occ.symbol)
            if def_occ is None:
                continue
            if not def_occ.file_path or not occ.file_path:
                continue
            if occ.file_path != def_occ.file_path:
                scip_cross_file_pairs.add((occ.file_path, def_occ.file_path))

        all_files = {occ.file_path for occ in scip_occs}
        file_to_package_map = build_file_to_package_map(all_files, str(repo))
        import_path_pairs = build_import_path_pairs(import_nodes, all_files)
        init_count = sum(1 for _, t in import_path_pairs if t.endswith("__init__.py"))
        logger.info(
            "Import path pairs: %d AST-derived pairs (%d to __init__.py, %d to .py modules)",
            len(import_path_pairs), init_count, len(import_path_pairs) - init_count,
        )
        visibility_filter = ImportVisibilityFilter(scip_cross_file_pairs, file_to_package_map)

        logger.info(
            "Import visibility: %d SCIP cross-file pairs from %d files",
            len(scip_cross_file_pairs), len(all_files),
        )

        ref_count = 0
        previous_file = None

        for occ in scip_occs:
            if occ.is_definition:
                continue
            if occ.symbol not in defs_with_nodes:
                continue

            # Evict previous file from AST cache when moving to next file
            if previous_file and previous_file != occ.file_path:
                ast_cache.evict(previous_file)
            previous_file = occ.file_path

            containers = file_containers.get(occ.file_path)
            if not containers:
                continue

            # Find innermost container whose range covers this occurrence
            best_container_id = None
            best_start = -1
            for start, end, cid in containers:
                if start <= occ.line <= end and start > best_start:
                    best_start = start
                    best_container_id = cid

            if best_container_id is None:
                continue

            target_id = scip_to_id[occ.symbol]
            if best_container_id == target_id:  # skip self-references
                continue

            # Classify edge type using Tree-sitter AST
            classification_source = "heuristic"
            edge_type_val = EdgeType.REFERENCE  # fallback

            parsed_file = ast_cache.get_or_parse(occ.file_path, str(repo))
            if parsed_file is not None:
                syntactic_ctx = classify_syntactic_context(
                    parsed_file, occ.line, occ.start_col,
                    telemetry=telemetry,
                )
                edge_type_val = resolve_edge_type(syntactic_ctx, occ.symbol, 0)
                classification_source = "tree_sitter"
            else:
                # Heuristic fallback based on SCIP symbol ID pattern
                sym_type = determine_symbol_type(occ.symbol)
                if sym_type == SymbolType.CLASS:
                    edge_type_val = EdgeType.INSTANTIATION
                elif sym_type in (SymbolType.FUNCTION, SymbolType.METHOD):
                    edge_type_val = EdgeType.CALL
                else:
                    edge_type_val = EdgeType.REFERENCE

            telemetry.record_classification(edge_type_val, classification_source)

            # Import visibility check for cross-file edges
            import_visible = ""
            if edge_type_val != EdgeType.IMPORT:
                source_file = occ.file_path
                target_occ = defs.get(occ.symbol)
                target_file = target_occ.file_path if target_occ else ""

                if target_file and source_file != target_file:
                    if not visibility_filter.check(
                        source_file, target_file,
                        edge_type_val, symbol_name=occ.symbol,
                    ):
                        continue  # filtered out: no import visibility
                    import_visible = resolve_import_visible_file(
                        source_file, target_file,
                        scip_cross_file_pairs, file_to_package_map,
                        import_path_pairs,
                    ) or ""

            # Convert to uppercase for consistency with Memgraph edge types
            memgraph_edge_type = edge_type_val.upper().replace(" ", "_")
            edges.append((
                best_container_id, target_id, memgraph_edge_type,
                occ.line, classification_source, import_visible,
            ))
            ref_count += 1

        ast_cache.clear()
        telemetry.log_summary(logger, repo_root=str(repo))
        visibility_filter.log_summary(logger)
        logger.info("Created %d enriched reference edges.", ref_count)

    # ── Write edges.csv ─────────────────────────────────────────────────
    edges_path = out_dir / "edges.csv"
    with open(edges_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=EDGE_COLS)
        writer.writeheader()
        for src, tgt, etype, line, classification, ivf in edges:
            writer.writerow(
                {
                    "source_node_id": src,
                    "target_node_id": tgt,
                    "edge_type": etype,
                    "classification": classification,
                    "line": line if line is not None else "",
                    "import_visible_file": ivf,
                }
            )

    node_count = next_id  # includes external stubs
    edge_count = len(edges)
    return node_count, edge_count


# ── CLI ─────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export Memgraph nodes/edges to CSV."
    )
    parser.add_argument(
        "--mode",
        choices=["bolt", "parse"],
        default="bolt",
        help="'bolt' to query a running Memgraph; 'parse' to re-parse the repo (default: bolt)",
    )
    parser.add_argument(
        "--bolt-uri",
        default="bolt://localhost:7687",
        help="Memgraph Bolt URI (default: bolt://localhost:7687)",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=None,
        help="Repository root (required for --mode=parse)",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=Path("."),
        help="Directory to write nodes.csv and edges.csv (default: .)",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Enable debug logging"
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s  %(message)s",
    )

    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)

    if args.mode == "bolt":
        logger.info("Exporting from Memgraph at %s …", args.bolt_uri)
        n, e = export_from_bolt(args.bolt_uri, out)
    else:
        if args.repo is None:
            parser.error("--repo is required when --mode=parse")
        logger.info("Re-parsing repository at %s …", args.repo)
        n, e = export_from_parse(args.repo, out)

    logger.info("Wrote %d nodes → %s", n, out / "nodes.csv")
    logger.info("Wrote %d edges → %s", e, out / "edges.csv")


if __name__ == "__main__":
    main()
