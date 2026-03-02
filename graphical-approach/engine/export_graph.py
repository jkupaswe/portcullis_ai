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
import sys
from pathlib import Path
from typing import Dict, List, Tuple

logger = logging.getLogger(__name__)

# ── Column schemas ──────────────────────────────────────────────────────────

NODE_COLS = ["node_id", "name", "kind", "file_path"]
EDGE_COLS = ["source_node_id", "target_node_id", "edge_type"]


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
                "n.kind AS kind, n.file_path AS file_path "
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
                        }
                    )
                    node_count += 1

            # ── Edges ───────────────────────────────────────────────────
            result = session.run(
                "MATCH (a)-[r]->(b) "
                "RETURN id(a) AS src, id(b) AS tgt, type(r) AS etype "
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
    from portcullis_engine.scip_parser import SCIPParser

    repo = repo_path.resolve()

    # ── Parse ───────────────────────────────────────────────────────────
    logger.info("Parsing %s with Tree-sitter …", repo)
    ts = TreeSitterParser()
    code_nodes, import_nodes = ts.parse_directory(repo, repo)
    logger.info("Tree-sitter: %d code nodes, %d import records", len(code_nodes), len(import_nodes))

    scip = SCIPParser(repo)
    scip_available = scip.run_indexer()
    scip_rels = []
    if scip_available:
        _symbols, _occs, scip_rels = scip.parse_index()
        logger.info("SCIP: %d relationships", len(scip_rels))

    # ── Assign synthetic node IDs (mirrors the order Memgraph would use) ─
    qname_to_id: Dict[str, int] = {}
    next_id = 0

    for node in code_nodes:
        qname_to_id[node.qualified_name] = next_id
        next_id += 1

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
                }
            )

    # ── Collect edges ───────────────────────────────────────────────────
    edges: List[Tuple[int, int, str]] = []

    # CONTAINS — parent→child based on qualified-name hierarchy
    for node in code_nodes:
        if node.kind == "MODULE":
            continue
        parent_qname = node.qualified_name.rsplit(".", 1)[0]
        parent_id = qname_to_id.get(parent_qname)
        child_id = qname_to_id.get(node.qualified_name)
        if parent_id is not None and child_id is not None:
            edges.append((parent_id, child_id, "CONTAINS"))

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
                    }
                )
        edges.append((src_id, tgt_id, "IMPORTS"))

    # INHERITS — class→base class
    for node in code_nodes:
        if node.kind != "CLASS" or not node.base_classes:
            continue
        child_id = qname_to_id.get(node.qualified_name)
        if child_id is None:
            continue
        for base in node.base_classes:
            base_id = qname_to_id.get(base)
            if base_id is None:
                parent_mod = node.qualified_name.rsplit(".", 2)[0] if "." in node.qualified_name else ""
                base_qname = f"{parent_mod}.{base}" if parent_mod else base
                base_id = qname_to_id.get(base_qname)
            if base_id is not None:
                edges.append((child_id, base_id, "INHERITS"))

    # SCIP relationship edges (CALLS, IMPLEMENTS, TYPE_DEFINES, DEFINES)
    if scip_available:
        # Build scip_symbol→node_id lookup
        scip_to_id: Dict[str, int] = {}
        for node in code_nodes:
            if node.scip_symbol:
                nid = qname_to_id.get(node.qualified_name)
                if nid is not None:
                    scip_to_id[node.scip_symbol] = nid

        for rel in scip_rels:
            src_id = scip_to_id.get(rel.source_symbol)
            tgt_id = scip_to_id.get(rel.target_symbol)
            if src_id is not None and tgt_id is not None:
                edges.append((src_id, tgt_id, rel.kind.upper()))

    # ── Write edges.csv ─────────────────────────────────────────────────
    edges_path = out_dir / "edges.csv"
    with open(edges_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=EDGE_COLS)
        writer.writeheader()
        for src, tgt, etype in edges:
            writer.writerow(
                {
                    "source_node_id": src,
                    "target_node_id": tgt,
                    "edge_type": etype,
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
