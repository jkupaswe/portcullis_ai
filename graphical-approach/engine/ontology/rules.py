"""Rule evaluation engine.

Operates on classified nodes + raw edges.  Filters out CONTAINS edges
(structural only) and evaluates dependency edges against three rule types:
deny rules, threshold rules, and role expectation rules.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Dict, List, Set

from ontology.classifier import classify_file_layer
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

        # If the edge was imported via a re-export (__init__.py barrel),
        # use the barrel file's layer instead of the definition file's layer.
        if edge.import_visible_file:
            effective_target_layer = classify_file_layer(
                edge.import_visible_file, config,
            )
        else:
            effective_target_layer = tgt.layer

        key = (src.layer, effective_target_layer)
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
                    target_layer=effective_target_layer,
                    edge_type=edge.edge_type,
                    rule_detail=f"deny: {rule.from_layer} -> {rule.to_layer}",
                    line=edge.line,
                )
            )
    return violations


# ── Threshold rules ─────────────────────────────────────────────────────────

def _check_threshold_rules(
    dep_edges: List[Edge],
    node_lookup: Dict[str, ClassifiedNode],
    config: OntologyConfig,
) -> List[Violation]:
    """Check coupling thresholds per module or per role.

    Cross-layer fan-out is measured by *unique target files*, not raw
    edge count.  This prevents inflated scores from enum member access,
    data-model field reads, and other patterns that produce many edges
    to a single file.

    ``layer_overrides`` on a rule let different source layers have
    different limits (e.g. interface modules naturally fan out more).

    ``exclude_edge_types`` drops specified edge types before counting
    (e.g. IMPORTS / IMPORT stub edges that are not runtime coupling).
    """
    violations: List[Violation] = []

    for rule in config.threshold_rules:
        # Filter edges for this rule
        if rule.exclude_edge_types:
            excluded: frozenset = frozenset(rule.exclude_edge_types)
            rule_edges = [e for e in dep_edges if e.edge_type not in excluded]
        else:
            rule_edges = dep_edges

        # per-module cross-layer fan-out (unique target files)
        if rule.per == "module" and rule.max is not None:
            cross_layer_targets: Dict[str, Set[str]] = defaultdict(set)
            for edge in rule_edges:
                src = node_lookup.get(edge.source_node_id)
                tgt = node_lookup.get(edge.target_node_id)
                if src is None or tgt is None:
                    continue
                if src.layer != tgt.layer:
                    cross_layer_targets[src.node_id].add(tgt.file_path)

            for nid, target_files in cross_layer_targets.items():
                node = node_lookup.get(nid)
                if node is None or node.kind != "MODULE":
                    continue
                fan_out = len(target_files)
                effective_max = rule.layer_overrides.get(node.layer, rule.max)
                if fan_out > effective_max:
                    violations.append(
                        Violation(
                            rule_type="threshold",
                            severity=rule.severity,
                            message=f"{rule.message} ({fan_out} cross-layer fan-out, max {effective_max})",
                            source_node_id=nid,
                            source_name=node.name,
                            source_layer=node.layer,
                            rule_detail=f"threshold: {rule.name}",
                        )
                    )

        # per-role degree threshold
        if rule.role and rule.max_degree is not None:
            total_degree: Counter = Counter()
            for edge in rule_edges:
                src = node_lookup.get(edge.source_node_id)
                tgt = node_lookup.get(edge.target_node_id)
                if src is None or tgt is None:
                    continue
                total_degree[src.node_id] += 1
                total_degree[tgt.node_id] += 1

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
