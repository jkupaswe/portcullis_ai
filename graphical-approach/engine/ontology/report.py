"""Report generation — stdout, Markdown, and JSON output.

Takes classified nodes, edges, and violations and produces a structured
report showing the transformation from raw metrics to architectural insight.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from typing import Dict, List, Optional

from ontology.schema import (
    ClassifiedNode,
    DEPENDENCY_EDGE_TYPES,
    Edge,
    Violation,
)


def generate_report(
    classified: List[ClassifiedNode],
    edges: List[Edge],
    violations: List[Violation],
    *,
    format: str = "text",
) -> str:
    """Produce a full report string in the requested format.

    format: "text" (stdout-friendly), "markdown", or "json".
    """
    node_lookup = {n.node_id: n for n in classified}
    dep_edges = [e for e in edges if e.edge_type in DEPENDENCY_EDGE_TYPES]

    if format == "json":
        return _json_report(classified, dep_edges, violations, node_lookup)
    elif format == "markdown":
        return _markdown_report(classified, dep_edges, violations, node_lookup)
    else:
        return _text_report(classified, dep_edges, violations, node_lookup)


# ── Shared statistics ───────────────────────────────────────────────────────

def _layer_distribution(classified: List[ClassifiedNode]) -> Counter:
    return Counter(n.layer for n in classified)


def _role_distribution(classified: List[ClassifiedNode]) -> Counter:
    return Counter(n.role for n in classified if n.role)


def _coupling_matrix(
    dep_edges: List[Edge],
    node_lookup: Dict[str, ClassifiedNode],
) -> Dict[tuple[str, str], int]:
    """Count dependency edges between each (source_layer, target_layer) pair."""
    matrix: Counter = Counter()
    for edge in dep_edges:
        src = node_lookup.get(edge.source_node_id)
        tgt = node_lookup.get(edge.target_node_id)
        if src and tgt:
            matrix[(src.layer, tgt.layer)] += 1
    return dict(matrix)


def _violation_summary(violations: List[Violation]) -> Dict[str, int]:
    summary: Dict[str, int] = {
        "deny_errors": 0,
        "deny_warnings": 0,
        "threshold": 0,
        "role_expectation": 0,
        "total": len(violations),
    }
    for v in violations:
        if v.rule_type == "deny":
            if v.severity == "error":
                summary["deny_errors"] += 1
            else:
                summary["deny_warnings"] += 1
        elif v.rule_type == "threshold":
            summary["threshold"] += 1
        elif v.rule_type == "role_expectation":
            summary["role_expectation"] += 1
    return summary


# ── Text report (stdout) ────────────────────────────────────────────────────

def _text_report(
    classified: List[ClassifiedNode],
    dep_edges: List[Edge],
    violations: List[Violation],
    node_lookup: Dict[str, ClassifiedNode],
) -> str:
    lines: List[str] = []

    lines.append("=" * 70)
    lines.append("ONTOLOGY ANALYSIS REPORT")
    lines.append("=" * 70)

    # Layer distribution
    lines.append("")
    lines.append("LAYER DISTRIBUTION")
    lines.append("-" * 40)
    for layer, count in _layer_distribution(classified).most_common():
        lines.append(f"  {layer:<25s} {count:>5d}")

    # Role distribution
    lines.append("")
    lines.append("ROLE DISTRIBUTION")
    lines.append("-" * 40)
    for role, count in _role_distribution(classified).most_common():
        lines.append(f"  {role:<25s} {count:>5d}")

    # Dependency edge summary
    lines.append("")
    lines.append("DEPENDENCY EDGES")
    lines.append("-" * 40)
    edge_types = Counter(e.edge_type for e in dep_edges)
    for etype, count in edge_types.most_common():
        lines.append(f"  {etype:<25s} {count:>5d}")
    lines.append(f"  {'TOTAL':<25s} {len(dep_edges):>5d}")

    # Violation summary
    vs = _violation_summary(violations)
    lines.append("")
    lines.append("VIOLATION SUMMARY")
    lines.append("-" * 40)
    lines.append(f"  Deny violations:            {vs['deny_errors']} errors, {vs['deny_warnings']} warnings")
    lines.append(f"  Threshold violations:       {vs['threshold']}")
    lines.append(f"  Role expectation violations:{vs['role_expectation']}")
    clean = len(dep_edges) - vs["total"]
    pct = (clean / len(dep_edges) * 100) if dep_edges else 100
    lines.append(f"  Clean dependency edges:     {clean} / {len(dep_edges)} ({pct:.1f}%)")

    # Violations detail
    if violations:
        lines.append("")
        lines.append("VIOLATIONS")
        lines.append("-" * 40)
        for v in violations:
            sev = "ERROR" if v.severity == "error" else "WARN "
            edge_info = ""
            if v.source_name and v.target_name:
                edge_info = f" [{v.source_name} -> {v.target_name}]"
                if v.edge_type:
                    edge_info += f" ({v.edge_type})"
                if v.line is not None:
                    edge_info += f" line {v.line}"
            elif v.source_name:
                edge_info = f" [{v.source_name}]"
            lines.append(f"  {sev}  {v.message}{edge_info}")
            lines.append(f"         rule: {v.rule_detail}")

    # Coupling matrix
    matrix = _coupling_matrix(dep_edges, node_lookup)
    lines.append("")
    lines.append("LAYER COUPLING MATRIX")
    lines.append("-" * 40)
    layers = sorted(set(l for pair in matrix for l in pair))
    if layers:
        hdr = f"{'':18s}" + "".join(f"{l:>14s}" for l in layers)
        lines.append(hdr)
        for sl in layers:
            row = f"{sl:18s}"
            for tl in layers:
                cnt = matrix.get((sl, tl), 0)
                marker = f"{cnt}" if (sl, tl) not in _deny_set(violations) else f"*{cnt}*"
                row += f"{marker:>14s}"
            lines.append(row)
        lines.append("  (* = deny-rule violation present in this cell)")

    return "\n".join(lines) + "\n"


def _deny_set(violations: List[Violation]) -> set:
    return {
        (v.source_layer, v.target_layer)
        for v in violations
        if v.rule_type == "deny" and v.source_layer and v.target_layer
    }


# ── Markdown report ─────────────────────────────────────────────────────────

def _markdown_report(
    classified: List[ClassifiedNode],
    dep_edges: List[Edge],
    violations: List[Violation],
    node_lookup: Dict[str, ClassifiedNode],
) -> str:
    lines: List[str] = []

    lines.append("# Ontology Analysis Report")
    lines.append("")

    # Layer distribution
    lines.append("## Layer Distribution")
    lines.append("")
    lines.append("| Layer | Count |")
    lines.append("|-------|------:|")
    for layer, count in _layer_distribution(classified).most_common():
        lines.append(f"| {layer} | {count} |")

    # Role distribution
    lines.append("")
    lines.append("## Role Distribution")
    lines.append("")
    lines.append("| Role | Count |")
    lines.append("|------|------:|")
    for role, count in _role_distribution(classified).most_common():
        lines.append(f"| {role} | {count} |")

    # Dependency edges
    lines.append("")
    lines.append("## Dependency Edges")
    lines.append("")
    lines.append("| Type | Count |")
    lines.append("|------|------:|")
    edge_types = Counter(e.edge_type for e in dep_edges)
    for etype, count in edge_types.most_common():
        lines.append(f"| {etype} | {count} |")
    lines.append(f"| **TOTAL** | **{len(dep_edges)}** |")

    # Violation summary
    vs = _violation_summary(violations)
    clean = len(dep_edges) - vs["total"]
    pct = (clean / len(dep_edges) * 100) if dep_edges else 100
    lines.append("")
    lines.append("## Violation Summary")
    lines.append("")
    lines.append(f"- **Deny violations:** {vs['deny_errors']} errors, {vs['deny_warnings']} warnings")
    lines.append(f"- **Threshold violations:** {vs['threshold']}")
    lines.append(f"- **Role expectation violations:** {vs['role_expectation']}")
    lines.append(f"- **Clean dependency edges:** {clean} / {len(dep_edges)} ({pct:.1f}%)")

    # Violations detail
    if violations:
        lines.append("")
        lines.append("## Violations")
        lines.append("")
        for v in violations:
            sev_icon = "X" if v.severity == "error" else "!"
            edge_info = ""
            if v.source_name and v.target_name:
                edge_info = f" `{v.source_name}` -> `{v.target_name}`"
                if v.edge_type:
                    edge_info += f" ({v.edge_type})"
                if v.line is not None:
                    edge_info += f" line {v.line}"
            elif v.source_name:
                edge_info = f" `{v.source_name}`"
            lines.append(f"- **[{sev_icon}]** {v.message}{edge_info}")
            lines.append(f"  - Rule: `{v.rule_detail}`")

    # Coupling matrix
    matrix = _coupling_matrix(dep_edges, node_lookup)
    lines.append("")
    lines.append("## Layer Coupling Matrix")
    lines.append("")
    layers = sorted(set(l for pair in matrix for l in pair))
    if layers:
        deny_pairs = _deny_set(violations)
        hdr = "| | " + " | ".join(layers) + " |"
        sep = "|---|" + "|".join("---:" for _ in layers) + "|"
        lines.append(hdr)
        lines.append(sep)
        for sl in layers:
            row = f"| **{sl}** |"
            for tl in layers:
                cnt = matrix.get((sl, tl), 0)
                if (sl, tl) in deny_pairs and cnt > 0:
                    row += f" **{cnt}** |"
                else:
                    row += f" {cnt} |"
            lines.append(row)
        lines.append("")
        lines.append("*Bold = deny-rule violation present in this cell*")

    return "\n".join(lines) + "\n"


# ── JSON report ─────────────────────────────────────────────────────────────

def _json_report(
    classified: List[ClassifiedNode],
    dep_edges: List[Edge],
    violations: List[Violation],
    node_lookup: Dict[str, ClassifiedNode],
) -> str:
    matrix = _coupling_matrix(dep_edges, node_lookup)

    data = {
        "layer_distribution": dict(_layer_distribution(classified).most_common()),
        "role_distribution": dict(_role_distribution(classified).most_common()),
        "dependency_edge_counts": dict(Counter(e.edge_type for e in dep_edges).most_common()),
        "total_dependency_edges": len(dep_edges),
        "violation_summary": _violation_summary(violations),
        "violations": [
            {
                "rule_type": v.rule_type,
                "severity": v.severity,
                "message": v.message,
                "source_node_id": v.source_node_id,
                "target_node_id": v.target_node_id,
                "source_name": v.source_name,
                "target_name": v.target_name,
                "source_layer": v.source_layer,
                "target_layer": v.target_layer,
                "edge_type": v.edge_type,
                "rule_detail": v.rule_detail,
                "line": v.line,
            }
            for v in violations
        ],
        "coupling_matrix": {
            f"{sl}->{tl}": cnt for (sl, tl), cnt in matrix.items()
        },
    }
    return json.dumps(data, indent=2) + "\n"
