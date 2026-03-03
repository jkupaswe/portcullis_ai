"""Rule evaluation engine.

Operates on classified nodes + raw edges.  Filters out CONTAINS edges
(structural only) and evaluates dependency edges against three rule types:
deny rules, threshold rules, and role expectation rules.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Dict, List

from ontology.schema import (
    ClassifiedNode,
    DEPENDENCY_EDGE_TYPES,
    Edge,
    OntologyConfig,
    Violation,
)


def evaluate(
    edges: List[Edge],
    node_lookup: Dict[str, ClassifiedNode],
    config: OntologyConfig,
) -> List[Violation]:
    """Run all rules and return a flat list of violations."""
    dep_edges = [e for e in edges if e.edge_type in DEPENDENCY_EDGE_TYPES]

    violations: List[Violation] = []
    violations.extend(_check_deny_rules(dep_edges, node_lookup, config))
    violations.extend(_check_threshold_rules(dep_edges, node_lookup, config))
    violations.extend(_check_role_expectation_rules(dep_edges, node_lookup, config))
    return violations


# ── Deny rules ──────────────────────────────────────────────────────────────

def _check_deny_rules(
    dep_edges: List[Edge],
    node_lookup: Dict[str, ClassifiedNode],
    config: OntologyConfig,
) -> List[Violation]:
    """Check every dependency edge against layer-pair deny rules."""
    violations: List[Violation] = []

    # Pre-index deny rules for fast lookup: (from_layer, to_layer) → rule
    deny_index: Dict[tuple[str, str], list] = defaultdict(list)
    for rule in config.deny_rules:
        deny_index[(rule.from_layer, rule.to_layer)].append(rule)

    for edge in dep_edges:
        src = node_lookup.get(edge.source_node_id)
        tgt = node_lookup.get(edge.target_node_id)
        if src is None or tgt is None:
            continue

        key = (src.layer, tgt.layer)
        for rule in deny_index.get(key, []):
            violations.append(
                Violation(
                    rule_type="deny",
                    severity=rule.severity,
                    message=rule.message,
                    source_node_id=src.node_id,
                    target_node_id=tgt.node_id,
                    source_name=src.name,
                    target_name=tgt.name,
                    source_layer=src.layer,
                    target_layer=tgt.layer,
                    edge_type=edge.edge_type,
                    line=edge.line,
                    rule_detail=f"deny: {rule.from_layer} -> {rule.to_layer}",
                )
            )
    return violations


# ── Threshold rules ─────────────────────────────────────────────────────────

def _check_threshold_rules(
    dep_edges: List[Edge],
    node_lookup: Dict[str, ClassifiedNode],
    config: OntologyConfig,
) -> List[Violation]:
    """Check coupling thresholds per module or per role."""
    violations: List[Violation] = []

    # Pre-compute per-node stats
    cross_layer_out: Counter = Counter()   # node_id → count of cross-layer outbound
    total_degree: Counter = Counter()      # node_id → total dep edges (in + out)

    for edge in dep_edges:
        src = node_lookup.get(edge.source_node_id)
        tgt = node_lookup.get(edge.target_node_id)
        if src is None or tgt is None:
            continue
        total_degree[src.node_id] += 1
        total_degree[tgt.node_id] += 1
        if src.layer != tgt.layer:
            cross_layer_out[src.node_id] += 1

    for rule in config.threshold_rules:
        # per-module cross-layer threshold
        if rule.per == "module" and rule.max is not None:
            for nid, count in cross_layer_out.items():
                node = node_lookup.get(nid)
                if node is None or node.kind != "MODULE":
                    continue
                if count > rule.max:
                    violations.append(
                        Violation(
                            rule_type="threshold",
                            severity=rule.severity,
                            message=f"{rule.message} ({count} cross-layer edges, max {rule.max})",
                            source_node_id=nid,
                            source_name=node.name,
                            source_layer=node.layer,
                            rule_detail=f"threshold: {rule.name}",
                        )
                    )

        # per-role degree threshold
        if rule.role and rule.max_degree is not None:
            for nid, degree in total_degree.items():
                node = node_lookup.get(nid)
                if node is None or node.role != rule.role:
                    continue
                if degree > rule.max_degree:
                    violations.append(
                        Violation(
                            rule_type="threshold",
                            severity=rule.severity,
                            message=f"{rule.message} (degree {degree}, max {rule.max_degree})",
                            source_node_id=nid,
                            source_name=node.name,
                            source_layer=node.layer,
                            rule_detail=f"threshold: {rule.name}",
                        )
                    )

    return violations


# ── Role expectation rules ──────────────────────────────────────────────────

def _check_role_expectation_rules(
    dep_edges: List[Edge],
    node_lookup: Dict[str, ClassifiedNode],
    config: OntologyConfig,
) -> List[Violation]:
    """Check role-specific structural expectations."""
    violations: List[Violation] = []

    # Pre-compute per-node edge stats
    out_to_persistence: Counter = Counter()   # node_id → # edges to persistence layer
    out_degree: Counter = Counter()           # node_id → # outbound dep edges
    persistence_edge_details: Dict[str, List[Edge]] = defaultdict(list)

    for edge in dep_edges:
        src = node_lookup.get(edge.source_node_id)
        tgt = node_lookup.get(edge.target_node_id)
        if src is None or tgt is None:
            continue
        out_degree[src.node_id] += 1
        if tgt.layer == "persistence":
            out_to_persistence[src.node_id] += 1
            persistence_edge_details[src.node_id].append(edge)

    for rule in config.role_expectation_rules:
        for nid, node in node_lookup.items():
            if node.role != rule.role:
                continue

            # max_direct_persistence_edges
            if rule.max_direct_persistence_edges is not None:
                count = out_to_persistence.get(nid, 0)
                if count > rule.max_direct_persistence_edges:
                    edge_list = persistence_edge_details.get(nid, [])
                    edge_desc = ", ".join(
                        f"{node.name} -> {node_lookup[e.target_node_id].name} ({e.edge_type})"
                        for e in edge_list
                        if e.target_node_id in node_lookup
                    )
                    violations.append(
                        Violation(
                            rule_type="role_expectation",
                            severity="warning",
                            message=(
                                f"{rule.message} "
                                f"({count} direct persistence edges: {edge_desc})"
                            ),
                            source_node_id=nid,
                            source_name=node.name,
                            source_layer=node.layer,
                            rule_detail=f"role_expectation: {rule.role}.max_direct_persistence_edges",
                        )
                    )

            # max_out_degree
            if rule.max_out_degree is not None:
                count = out_degree.get(nid, 0)
                if count > rule.max_out_degree:
                    violations.append(
                        Violation(
                            rule_type="role_expectation",
                            severity="warning",
                            message=(
                                f"{rule.message} "
                                f"(out-degree {count}, max {rule.max_out_degree})"
                            ),
                            source_node_id=nid,
                            source_name=node.name,
                            source_layer=node.layer,
                            rule_detail=f"role_expectation: {rule.role}.max_out_degree",
                        )
                    )

    return violations
