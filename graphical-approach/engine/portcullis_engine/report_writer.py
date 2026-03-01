"""Markdown report writer.

Converts ``AnalysisResults`` into a structured, human-readable Markdown
document with analysis, tables, and actionable recommendations.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import List

from portcullis_engine.graph_analyzer import (
    AnalysisResults,
    ArchitecturalDriftInfo,
    CentralityResult,
    CommunityResult,
    CycleInfo,
)

logger = logging.getLogger(__name__)


def write_report(
    results: AnalysisResults,
    output_path: Path,
    repo_name: str,
    branch: str,
) -> Path:
    """Render the analysis report and write it to *output_path*."""
    md = _render(results, repo_name, branch)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(md, encoding="utf-8")
    logger.info("Report written to %s (%d chars)", output_path, len(md))
    return output_path


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _render(r: AnalysisResults, repo_name: str, branch: str) -> str:
    sections: list[str] = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # Header ------------------------------------------------------------------
    sections.append(f"# Portcullis Code Analysis Report\n")
    sections.append(f"**Repository:** `{repo_name}`  ")
    sections.append(f"**Branch:** `{branch}`  ")
    sections.append(f"**Generated:** {now}\n")

    # Executive summary -------------------------------------------------------
    sections.append("---\n## Executive Summary\n")
    sections.append(
        f"The knowledge graph contains **{r.node_count}** nodes and "
        f"**{r.edge_count}** edges.  "
        f"The codebase is composed of **{r.module_count}** modules, "
        f"**{r.class_count}** classes, **{r.function_count}** top-level functions, "
        f"and **{r.method_count}** methods.\n"
    )
    if r.test_node_count > 0:
        sections.append(
            f"Of these, **{r.test_node_count}** nodes are test-related and are "
            f"excluded from centrality / community analysis summaries below.\n"
        )
    if r.community_count > 0:
        sections.append(
            f"Community detection identified **{r.community_count}** architectural "
            f"communities (module clusters), suggesting "
            + (
                "a well-modularised codebase."
                if r.community_count >= 3
                else "a tightly coupled codebase that could benefit from decomposition."
            )
            + "\n"
        )
    if r.cycles:
        sections.append(
            f"**{len(r.cycles)}** dependency cycle(s) were detected – these should "
            f"be eliminated to reduce brittleness.\n"
        )
    if r.architectural_drift:
        sections.append(
            f"**{len(r.architectural_drift)}** cross-community edge(s) were found "
            f"that may indicate architectural drift.\n"
        )

    # Graph properties --------------------------------------------------------
    if r.graph_properties:
        sections.append("---\n## Graph Properties\n")
        sections.append("| Property | Value |")
        sections.append("|----------|-------|")
        for k, v in sorted(r.graph_properties.items()):
            sections.append(f"| {k} | {v} |")
        sections.append("")

    # Betweenness centrality --------------------------------------------------
    if r.betweenness_centrality:
        sections.append("---\n## Betweenness Centrality (Top 15)\n")
        sections.append(
            "Nodes that sit on many shortest paths between other nodes.  "
            "Modifications to these nodes carry the highest **blast radius** – "
            "a failure here can disconnect major subsystems.\n"
        )
        sections.append(_centrality_table(r.betweenness_centrality[:15]))

        # Recommendations
        top = r.betweenness_centrality[0]
        sections.append(
            f"\n> **Recommendation:** `{top.name}` ({top.kind.lower()} in "
            f"`{top.file_path}`) is the most critical bridge in the codebase.  "
            f"Any change should require senior review and comprehensive test coverage.\n"
        )

    # PageRank ----------------------------------------------------------------
    if r.pagerank:
        sections.append("---\n## PageRank (Top 15)\n")
        sections.append(
            "PageRank measures recursive influence – nodes that are depended on "
            "by other influential nodes score higher.\n"
        )
        sections.append(_centrality_table(r.pagerank[:15]))

    # Degree centrality -------------------------------------------------------
    if r.degree_centrality:
        sections.append("---\n## Degree Centrality (Top 15)\n")
        sections.append(
            "The total number of incoming and outgoing dependency edges for each node.\n"
        )
        sections.append(_centrality_table(r.degree_centrality[:15]))

    # Hub nodes ---------------------------------------------------------------
    if r.hub_nodes:
        sections.append("---\n## Hub Nodes (High In-Degree)\n")
        sections.append(
            "Nodes with an exceptionally high number of dependents.  These are "
            "core utilities or base classes that many other components rely on.\n"
        )
        sections.append(_centrality_table(r.hub_nodes))
        sections.append(
            "\n> **Recommendation:** Hub nodes are prime candidates for "
            "extensive unit testing and interface stability contracts.  "
            "Breaking changes to these nodes will cascade through the system.\n"
        )

    # Communities -------------------------------------------------------------
    if r.communities:
        sections.append("---\n## Architectural Communities\n")
        sections.append(
            "Community detection (Louvain modularity) groups nodes that are "
            "densely interconnected.  Each community roughly corresponds to an "
            "architectural module or bounded context.\n"
        )
        sections.append("| Community | Size | Sample Members |")
        sections.append("|-----------|------|----------------|")
        for cid in sorted(r.community_sizes.keys()):
            members = [c for c in r.communities if c.community_id == cid]
            sample = ", ".join(
                f"`{m.name}` ({m.kind.lower()})" for m in members[:5]
            )
            if len(members) > 5:
                sample += f", … (+{len(members) - 5} more)"
            sections.append(f"| {cid} | {r.community_sizes[cid]} | {sample} |")
        sections.append("")

    # Architectural drift -----------------------------------------------------
    if r.architectural_drift:
        sections.append("---\n## Architectural Drift Warnings\n")
        sections.append(
            "The following edges cross community boundaries.  While some cross-"
            "community communication is expected (e.g. via well-defined APIs), "
            "unexpected edges may indicate **layer violations** or **tight coupling**.\n"
        )
        sections.append("| Source | Community | → | Target | Community | Edge Type |")
        sections.append("|--------|-----------|---|--------|-----------|-----------|")
        for d in r.architectural_drift[:30]:
            sections.append(
                f"| `{_short(d.source_name)}` ({d.source_kind}) | {d.source_community} "
                f"| → | `{_short(d.target_name)}` ({d.target_kind}) | "
                f"{d.target_community} | {d.edge_type} |"
            )
        if len(r.architectural_drift) > 30:
            sections.append(
                f"\n*… and {len(r.architectural_drift) - 30} more cross-community edges.*\n"
            )
        sections.append(
            "\n> **Recommendation:** Review cross-community IMPORTS and REFERENCES edges.  "
            "Consider introducing facade modules or dependency-injection to enforce "
            "architectural boundaries.\n"
        )

    # Dependency cycles -------------------------------------------------------
    if r.cycles:
        sections.append("---\n## Dependency Cycles\n")
        sections.append(
            "Circular dependencies make the codebase harder to test, deploy, "
            "and reason about.  Each cycle should be broken by introducing an "
            "abstraction layer or inverting a dependency.\n"
        )
        for i, cycle in enumerate(r.cycles[:10], 1):
            chain = " → ".join(f"`{_short(n)}`" for n in cycle.nodes)
            sections.append(f"{i}. {chain}")
        sections.append("")
        if len(r.cycles) > 10:
            sections.append(f"*… and {len(r.cycles) - 10} more cycles.*\n")

    # Overall recommendations -------------------------------------------------
    sections.append("---\n## Recommendations Summary\n")
    recs: list[str] = []
    if r.hub_nodes:
        recs.append(
            f"1. **Protect hub nodes** – The top hub (`{r.hub_nodes[0].name}`) has "
            f"{int(r.hub_nodes[0].score)} dependents.  Mandate tests + senior review."
        )
    if r.cycles:
        recs.append(
            f"2. **Break {len(r.cycles)} dependency cycle(s)** – Circular imports "
            f"increase fragility and block independent deployability."
        )
    if r.architectural_drift:
        recs.append(
            f"3. **Address architectural drift** – {len(r.architectural_drift)} "
            f"cross-community edges suggest layer violations."
        )
    if r.community_count <= 2 and r.node_count > 20:
        recs.append(
            "4. **Improve modularity** – The codebase has very few distinct "
            "architectural communities; consider splitting monolithic modules."
        )
    if r.betweenness_centrality:
        top = r.betweenness_centrality[0]
        recs.append(
            f"5. **Monitor chokepoint `{top.name}`** – This node has the highest "
            f"betweenness centrality ({top.score:.4f}); failures cascade widely."
        )
    if not recs:
        recs.append("No critical structural issues detected. The codebase is well-structured.")

    sections.append("\n".join(recs))
    sections.append("")

    # Footer ------------------------------------------------------------------
    sections.append("---\n*Report generated by Portcullis Code Analysis Engine.*\n")
    return "\n".join(sections)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _centrality_table(items: List[CentralityResult]) -> str:
    lines = ["| Rank | Name | Kind | File | Score |", "|------|------|------|------|-------|"]
    for i, c in enumerate(items, 1):
        lines.append(
            f"| {i} | `{c.name}` | {c.kind} | `{c.file_path}` | {c.score:.6f} |"
        )
    return "\n".join(lines)


def _short(qname: str, max_len: int = 50) -> str:
    """Shorten a qualified name for table display."""
    if len(qname) <= max_len:
        return qname
    return "…" + qname[-(max_len - 1) :]
