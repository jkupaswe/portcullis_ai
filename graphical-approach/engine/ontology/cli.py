"""CLI entry point for the ontology analysis layer.

Usage:
    python -m ontology --nodes data/nodes.csv --edges data/edges.csv \\
                       --config portcullis.ontology.yaml

    python -m ontology --nodes data/nodes.csv --edges data/edges.csv \\
                       --config portcullis.ontology.yaml --format markdown \\
                       --output report.md

    python -m ontology --nodes data/nodes.csv --edges data/edges.csv \\
                       --config portcullis.ontology.yaml --classify-only
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from ontology.classifier import classify_nodes, build_node_lookup
from ontology.loader import load_config, load_edges, load_nodes
from ontology.report import generate_report
from ontology.rules import evaluate


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ontology layer: classify nodes and evaluate architectural rules."
    )
    parser.add_argument("--nodes", type=Path, required=True, help="Path to nodes.csv")
    parser.add_argument("--edges", type=Path, required=True, help="Path to edges.csv")
    parser.add_argument("--config", type=Path, required=True, help="Path to .ontology.yaml config")
    parser.add_argument(
        "--format",
        choices=["text", "markdown", "json"],
        default="text",
        help="Output format (default: text)",
    )
    parser.add_argument(
        "--output", "-o",
        type=Path,
        default=None,
        help="Write report to file (default: stdout)",
    )
    parser.add_argument(
        "--classify-only",
        action="store_true",
        help="Only classify nodes (skip rule evaluation); outputs classified_nodes.csv",
    )
    args = parser.parse_args()

    # Load
    nodes = load_nodes(args.nodes)
    edges = load_edges(args.edges)
    config = load_config(args.config)

    # Classify
    classified = classify_nodes(nodes, config)

    if args.classify_only:
        out_path = args.output or Path("classified_nodes.csv")
        with open(out_path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["node_id", "name", "kind", "file_path", "layer", "role", "layer_rule", "role_rule"])
            for cn in classified:
                writer.writerow([
                    cn.node_id, cn.name, cn.kind, cn.file_path,
                    cn.layer, cn.role or "", cn.layer_rule, cn.role_rule,
                ])
        print(f"Wrote {len(classified)} classified nodes to {out_path}", file=sys.stderr)
        return

    # Evaluate rules
    node_lookup = build_node_lookup(classified)
    violations = evaluate(edges, node_lookup, config)

    # Report
    report = generate_report(classified, edges, violations, format=args.format)

    if args.output:
        args.output.write_text(report)
        print(f"Report written to {args.output}", file=sys.stderr)
    else:
        print(report)
