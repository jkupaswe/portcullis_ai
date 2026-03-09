"""Report synthesis — transforms raw ontology output into a readable report.

Takes deterministic analysis output (violations, coupling matrix, metrics)
and asks Claude to produce a governance-focused markdown report. The report
leads with ontology findings; graph metrics are optional supporting context.

The LLM never sees source code — only structured analysis output.
"""

from __future__ import annotations

import json
import sys
from typing import Optional

from portcullis_engine.llm.client import call_claude

_REPORT_SYSTEM_PROMPT = """\
You are a software architecture analyst producing a clear, \
actionable report from deterministic code analysis data.

You will receive structured analysis output including:
- Violation details (source function, target symbol, edge type, \
architectural boundary crossed, line number)
- Coupling matrix (edge counts between architectural layers)
- Summary metrics (nodes, edges, clean rate)
- Zero-cell proofs (layer pairs with provably zero dependencies)

Your task: produce a concise, human-readable analysis report that:

1. Opens with a one-paragraph executive summary stating the overall \
architectural health (clean rate, violation count, key finding)

2. Groups violations by pattern, not by individual occurrence. \
For example, if 5 violations all come from the same root cause \
(e.g., a composition root constructing persistence objects), \
describe the pattern once and note the count.

3. For each violation pattern, explain:
   - What the violation is in plain English (no graph theory jargon)
   - Why it matters architecturally
   - What the suggested fix would be
   - How many individual violations this pattern produces

4. Highlights any zero-cell proofs as positive findings \
("these boundaries are provably clean")

5. Notes coupling hotspots from the matrix (which layer pairs have \
the heaviest dependencies)

6. Closes with a prioritized list of recommended actions

IMPORTANT:
- Write in plain English. No graph theory terminology.
- "CALL edge from interface to persistence" should become \
"An API handler directly calls a database function"
- "INSTANTIATION edge" should become "directly creates an instance of"
- "cross-layer fan-out" should become "depends on too many other modules"
- Keep the report under 800 words
- Use markdown formatting with headers and tables where appropriate
- Do NOT include any caveats about being an AI or limitations
- If graph metrics context is provided, reference it naturally \
(e.g., "This violation involves BaseModel, the highest-centrality \
node in the codebase, amplifying its impact")
"""


def generate_report(
    project_name: str,
    violations: list[dict],
    coupling_matrix: dict,
    metrics: dict,
    zero_cells: Optional[list[tuple[str, str]]] = None,
    layer_distribution: Optional[dict] = None,
    graph_context: Optional[dict] = None,
    output_path: Optional[str] = None,
) -> str:
    """Generate a human-readable analysis report from raw ontology output.

    Args:
        project_name: Name of the analyzed project.
        violations: List of violation dicts with keys: source_name,
            target_name, edge_type, source_layer, target_layer,
            severity, line, message.
        coupling_matrix: Dict of {(from_layer, to_layer): edge_count}.
        metrics: Dict with keys: total_nodes, classified_nodes,
            enriched_edges, clean_rate.
        zero_cells: Optional list of (from_layer, to_layer) pairs
            with zero edges.
        layer_distribution: Optional dict of {layer: node_count}.
        graph_context: Optional dict with supporting graph metrics
            (high_centrality_nodes, community_count, etc.).
        output_path: Optional path to write the report.

    Returns:
        The report as a markdown string.
    """
    print("Synthesizing analysis report...", file=sys.stderr)

    user_prompt = _build_prompt(
        project_name, violations, coupling_matrix, metrics,
        zero_cells, layer_distribution, graph_context,
    )

    report = call_claude(user_prompt, system=_REPORT_SYSTEM_PROMPT, max_tokens=4096)

    word_count = len(report.split())
    print(f"Report generated ({word_count} words)", file=sys.stderr)

    if output_path:
        with open(output_path, "w") as f:
            f.write(report)
        print(f"Report written to {output_path}", file=sys.stderr)

    return report


def _build_prompt(
    project_name: str,
    violations: list[dict],
    coupling_matrix: dict,
    metrics: dict,
    zero_cells: Optional[list[tuple[str, str]]],
    layer_distribution: Optional[dict],
    graph_context: Optional[dict],
) -> str:
    """Construct the user prompt with all analysis data."""
    sections: list[str] = []

    sections.append(f"Produce an architectural analysis report for {project_name}.")

    # Summary metrics
    sections.append(
        f"\nSUMMARY METRICS:\n"
        f"- Total nodes: {metrics.get('total_nodes', 'N/A')}\n"
        f"- Classified nodes: {metrics.get('classified_nodes', 'N/A')}\n"
        f"- Enriched edges: {metrics.get('enriched_edges', 'N/A')}\n"
        f"- Error violations: {_count_by_severity(violations, 'error')}\n"
        f"- Warning violations: {_count_by_severity(violations, 'warning')}\n"
        f"- Clean rate: {metrics.get('clean_rate', 'N/A')}%"
    )

    # Violations (truncate if >100)
    display_violations = violations[:100]
    truncation_note = ""
    if len(violations) > 100:
        truncation_note = f"\n(Showing first 100 of {len(violations)} violations)"
    sections.append(
        f"\nVIOLATIONS:{truncation_note}\n"
        f"{json.dumps(display_violations, indent=2)}"
    )

    # Coupling matrix
    matrix_text = _format_matrix(coupling_matrix)
    sections.append(f"\nCOUPLING MATRIX:\n{matrix_text}")

    # Zero cells
    if zero_cells:
        zero_text = "\n".join(f"  {sl} -> {tl}" for sl, tl in zero_cells)
        sections.append(f"\nZERO CELLS (layer pairs with zero edges):\n{zero_text}")

    # Layer distribution
    if layer_distribution:
        dist_text = "\n".join(
            f"  {layer}: {count}" for layer, count in
            sorted(layer_distribution.items(), key=lambda x: -x[1])
        )
        sections.append(f"\nLAYER DISTRIBUTION:\n{dist_text}")

    # Graph context (optional enrichment)
    if graph_context:
        ctx_lines = []
        if graph_context.get("high_centrality_nodes"):
            nodes = ", ".join(graph_context["high_centrality_nodes"][:10])
            ctx_lines.append(f"  Highest-centrality nodes: {nodes}")
        if graph_context.get("community_count"):
            ctx_lines.append(
                f"  Architectural communities: {graph_context['community_count']}"
            )
        if graph_context.get("cross_community_edges"):
            ctx_lines.append(
                f"  Cross-community edges: {graph_context['cross_community_edges']}"
            )
        if ctx_lines:
            sections.append(
                "\nSUPPORTING GRAPH METRICS:\n" + "\n".join(ctx_lines)
            )

    return "\n\n".join(sections)


def _count_by_severity(violations: list[dict], severity: str) -> int:
    return sum(1 for v in violations if v.get("severity") == severity)


def _format_matrix(matrix: dict) -> str:
    """Format coupling matrix as a readable text table."""
    if not matrix:
        return "  (empty)"

    # Collect all layers
    layers: set[str] = set()
    for key in matrix:
        if isinstance(key, tuple):
            layers.add(key[0])
            layers.add(key[1])
    sorted_layers = sorted(layers)

    if not sorted_layers:
        return "  (empty)"

    # Build table
    col_width = max(len(l) for l in sorted_layers) + 2
    header = f"{'':>{col_width}}" + "".join(f"{l:>{col_width}}" for l in sorted_layers)
    lines = [header]

    for sl in sorted_layers:
        row = f"{sl:>{col_width}}"
        for tl in sorted_layers:
            count = matrix.get((sl, tl), 0)
            row += f"{count:>{col_width}}"
        lines.append(row)

    return "\n".join(lines)
