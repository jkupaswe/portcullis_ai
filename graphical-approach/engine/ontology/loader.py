"""CSV and YAML loading utilities.

Pure I/O layer — reads files and returns ontology schema objects.
No classification logic lives here.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import List

import yaml

from ontology.schema import (
    DenyRule,
    Edge,
    LayerRule,
    Node,
    OntologyConfig,
    RoleExpectationRule,
    RoleRule,
    ThresholdRule,
)


def load_nodes(path: Path) -> List[Node]:
    """Read nodes.csv and return a list of ``Node`` objects."""
    nodes: List[Node] = []
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            nodes.append(
                Node(
                    node_id=row["node_id"],
                    name=row["name"],
                    kind=row["kind"],
                    file_path=row["file_path"],
                )
            )
    return nodes


def load_edges(path: Path) -> List[Edge]:
    """Read edges.csv and return a list of ``Edge`` objects."""
    edges: List[Edge] = []
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            raw_line = row.get("line", "")
            raw_ivf = row.get("import_visible_file", "")
            edges.append(
                Edge(
                    source_node_id=row["source_node_id"],
                    target_node_id=row["target_node_id"],
                    edge_type=row["edge_type"],
                    line=int(raw_line) if raw_line else None,
                    import_visible_file=raw_ivf if raw_ivf else None,
                )
            )
    return edges


def load_config(path: Path) -> OntologyConfig:
    """Parse a ``.ontology.yaml`` file into an ``OntologyConfig``."""
    with open(path) as f:
        raw = yaml.safe_load(f)

    layer_rules = [
        LayerRule(pattern=r["pattern"], layer=r["layer"])
        for r in raw.get("layer_rules", [])
    ]

    role_rules = [
        RoleRule(
            name_contains=r["name_contains"],
            role=r["role"],
            kind=r.get("kind"),
        )
        for r in raw.get("role_rules", [])
    ]

    deny_rules = [
        DenyRule(
            from_layer=r["from_layer"],
            to_layer=r["to_layer"],
            severity=r.get("severity", "error"),
            message=r["message"],
        )
        for r in raw.get("deny_rules", [])
    ]

    threshold_rules = [
        ThresholdRule(
            name=r["name"],
            severity=r.get("severity", "warning"),
            message=r["message"],
            per=r.get("per"),
            max=r.get("max"),
            role=r.get("role"),
            max_degree=r.get("max_degree"),
            layer_overrides=r.get("layer_overrides", {}),
            exclude_edge_types=r.get("exclude_edge_types", []),
        )
        for r in raw.get("threshold_rules", [])
    ]

    role_expectation_rules = [
        RoleExpectationRule(
            role=r["role"],
            message=r["message"],
            high_betweenness=r.get("high_betweenness"),
            high_degree=r.get("high_degree"),
            high_in_degree=r.get("high_in_degree"),
            max_direct_persistence_edges=r.get("max_direct_persistence_edges"),
            max_out_degree=r.get("max_out_degree"),
            bypass_detection=r.get("bypass_detection"),
        )
        for r in raw.get("role_expectation_rules", [])
    ]

    exclude_patterns = [str(p) for p in raw.get("exclude_patterns", [])]

    return OntologyConfig(
        project=raw.get("project", ""),
        description=raw.get("description", ""),
        layer_rules=layer_rules,
        role_rules=role_rules,
        deny_rules=deny_rules,
        threshold_rules=threshold_rules,
        role_expectation_rules=role_expectation_rules,
        exclude_patterns=exclude_patterns,
    )
