"""Dashboard JSON payload export.

Produces a single ``dashboard_payload.json`` containing all governance data
in a render-ready format for the frontend dashboard.  Every field is derived
from structures already computed during the ontology evaluation step.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import portcullis_engine
from ontology.classifier import build_node_lookup
from ontology.schema import (
    ClassifiedNode,
    DenyRule,
    Edge,
    OntologyConfig,
    Violation,
)


def export_dashboard_payload(
    *,
    repo_name: str,
    languages: set[str],
    config: OntologyConfig,
    classified: list[ClassifiedNode],
    dep_edges: list[Edge],
    violations: list[Violation],
    matrix: dict[tuple[str, str], int],
    vs: dict[str, int],
    layer_dist: dict[str, int],
    ontology_source: str,
    output_path: Path,
) -> Path:
    """Build and write the dashboard payload JSON file.

    Returns the path to the written file.
    """
    node_lookup = build_node_lookup(classified)
    edge_type_index = _build_edge_type_index(dep_edges, node_lookup)
    deny_set = {(r.from_layer, r.to_layer) for r in config.deny_rules}

    # Determine language label
    if len(languages) > 1:
        language = "mixed"
    elif languages:
        language = next(iter(languages))
    else:
        language = "unknown"

    payload: dict = {
        "metadata": _build_metadata(repo_name, language, ontology_source),
        "summary": _build_summary(classified, dep_edges, vs, config),
        "boundaries": _build_boundaries(config, matrix),
        "violations": _build_violations(violations, node_lookup),
        "hotspots": _build_hotspots(matrix, edge_type_index, deny_set),
        "violation_breakdown_by_rule": _build_violation_breakdown(
            violations, edge_type_index,
        ),
        "coupling_matrix": _build_coupling_matrix(matrix, edge_type_index),
        "layer_summary": _build_layer_summary(
            classified, dep_edges, layer_dist, node_lookup,
        ),
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2) + "\n")
    return output_path


# ── Internal helpers ────────────────────────────────────────────────────────


def _build_edge_type_index(
    dep_edges: list[Edge],
    node_lookup: dict[str, ClassifiedNode],
) -> dict[tuple[str, str], Counter]:
    """Single pass over dep_edges → dict[(src_layer, tgt_layer), Counter[edge_type]]."""
    index: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for edge in dep_edges:
        src = node_lookup.get(edge.source_node_id)
        tgt = node_lookup.get(edge.target_node_id)
        if src and tgt:
            index[(src.layer, tgt.layer)][edge.edge_type] += 1
    return dict(index)


def _build_metadata(
    repo_name: str,
    language: str,
    ontology_source: str,
) -> dict:
    return {
        "repo_name": repo_name,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "language": language,
        "engine_version": portcullis_engine.__version__,
        "ontology_source": ontology_source,
    }


def _build_summary(
    classified: list[ClassifiedNode],
    dep_edges: list[Edge],
    vs: dict[str, int],
    config: OntologyConfig,
) -> dict:
    deny_count = vs["deny_errors"] + vs["deny_warnings"]
    health_score = (
        round((len(dep_edges) - deny_count) / len(dep_edges) * 100, 2)
        if dep_edges
        else 100.0
    )
    unclassified = sum(1 for n in classified if n.layer == "unclassified")
    return {
        "health_score": health_score,
        "total_nodes": len(classified),
        "classified_nodes": len(classified) - unclassified,
        "unclassified_nodes": unclassified,
        "total_edges": len(dep_edges),
        "errors": vs["deny_errors"],
        "warnings": vs["deny_warnings"] + vs["threshold"] + vs["role_expectation"],
        "layers_defined": len(set(r.layer for r in config.layer_rules)),
        "deny_rules_defined": len(config.deny_rules),
    }


def _build_boundaries(
    config: OntologyConfig,
    matrix: dict[tuple[str, str], int],
) -> list[dict]:
    boundaries = []
    for rule in config.deny_rules:
        edge_count = matrix.get((rule.from_layer, rule.to_layer), 0)
        boundaries.append({
            "from_layer": rule.from_layer,
            "to_layer": rule.to_layer,
            "severity": rule.severity,
            "edge_count": edge_count,
            "status": "breached" if edge_count > 0 else "clean",
        })
    return boundaries


def _build_violations(
    violations: list[Violation],
    node_lookup: dict[str, ClassifiedNode],
) -> list[dict]:
    result = []
    for i, v in enumerate(violations, start=1):
        vid = f"v{i:03d}"
        src_node = node_lookup.get(v.source_node_id) if v.source_node_id else None
        tgt_node = node_lookup.get(v.target_node_id) if v.target_node_id else None
        result.append({
            "id": vid,
            "rule_type": v.rule_type,
            "severity": v.severity,
            "message": v.message,
            "source_file": src_node.file_path if src_node else None,
            "source_function": v.source_name,
            "source_layer": v.source_layer,
            "target_file": tgt_node.file_path if tgt_node else None,
            "target_function": v.target_name,
            "target_layer": v.target_layer,
            "connection_type": v.edge_type,
            "line": v.line,
            "rule_detail": v.rule_detail,
        })
    return result


def _build_hotspots(
    matrix: dict[tuple[str, str], int],
    edge_type_index: dict[tuple[str, str], Counter],
    deny_set: set[tuple[str, str]],
) -> list[dict]:
    # Sort by edge count descending, take top 10
    sorted_pairs = sorted(matrix.items(), key=lambda x: x[1], reverse=True)[:10]

    hotspots = []
    for rank, ((src_layer, tgt_layer), edge_count) in enumerate(sorted_pairs):
        by_type = edge_type_index.get((src_layer, tgt_layer), Counter())
        # Only include non-zero entries
        by_connection_type = {k: v for k, v in by_type.items() if v > 0}

        if (src_layer, tgt_layer) in deny_set and edge_count > 0:
            assessment = "violation"
        elif rank < 3:
            assessment = "monitor"
        else:
            assessment = "expected"

        hotspots.append({
            "from_layer": src_layer,
            "to_layer": tgt_layer,
            "edge_count": edge_count,
            "by_connection_type": by_connection_type,
            "assessment": assessment,
        })
    return hotspots


def _build_violation_breakdown(
    violations: list[Violation],
    edge_type_index: dict[tuple[str, str], Counter],
) -> list[dict]:
    # Group violations by rule_detail
    groups: dict[str, list[Violation]] = defaultdict(list)
    for v in violations:
        groups[v.rule_detail].append(v)

    result = []
    for i, (rule_detail, group) in enumerate(groups.items(), start=1):
        rid = f"r{i:03d}"
        # Build by_connection_type from the violations in this group
        type_counter: Counter = Counter()
        for v in group:
            if v.edge_type:
                type_counter[v.edge_type] += 1
        by_connection_type = {k: v for k, v in type_counter.items() if v > 0}

        # Derive forbidden_direction for deny rules
        first = group[0]
        if first.rule_type == "deny" and first.source_layer and first.target_layer:
            forbidden_direction = f"{first.source_layer} -> {first.target_layer}"
        else:
            forbidden_direction = None

        result.append({
            "id": rid,
            "rule_detail": rule_detail,
            "rule_type": first.rule_type,
            "severity": first.severity,
            "count": len(group),
            "by_connection_type": by_connection_type,
            "forbidden_direction": forbidden_direction,
        })
    return result


def _build_coupling_matrix(
    matrix: dict[tuple[str, str], int],
    edge_type_index: dict[tuple[str, str], Counter],
) -> list[dict]:
    result = []
    for (src_layer, tgt_layer), edge_count in sorted(matrix.items()):
        by_type = edge_type_index.get((src_layer, tgt_layer), Counter())
        by_connection_type = {k: v for k, v in by_type.items() if v > 0}
        result.append({
            "from_layer": src_layer,
            "to_layer": tgt_layer,
            "edge_count": edge_count,
            "by_connection_type": by_connection_type,
        })
    return result


def _build_layer_summary(
    classified: list[ClassifiedNode],
    dep_edges: list[Edge],
    layer_dist: dict[str, int],
    node_lookup: dict[str, ClassifiedNode],
) -> list[dict]:
    # Collect unique roles per layer
    layer_roles: dict[str, set[str]] = defaultdict(set)
    for n in classified:
        if n.role:
            layer_roles[n.layer].add(n.role)

    # Count in/out edges per layer
    in_count: Counter = Counter()
    out_count: Counter = Counter()
    for edge in dep_edges:
        src = node_lookup.get(edge.source_node_id)
        tgt = node_lookup.get(edge.target_node_id)
        if src:
            out_count[src.layer] += 1
        if tgt:
            in_count[tgt.layer] += 1

    result = []
    for layer, node_count in sorted(layer_dist.items()):
        result.append({
            "layer": layer,
            "node_count": node_count,
            "roles": sorted(layer_roles.get(layer, set())),
            "in_edges": in_count.get(layer, 0),
            "out_edges": out_count.get(layer, 0),
        })
    return result
