"""
MRI HTML Report Engine.

Generates a self-contained HTML report with inline CSS, Chart.js
visualizations, and interactive elements. The HTML file can be opened
in any browser and printed to PDF via browser print.

Wraps the same MRIReport data as the markdown engine, adding:
- Sidebar navigation with section anchors
- Chart.js visualizations (stability histogram, coupling heatmap, etc.)
- Collapsible evidence accordions
- DSM tooltip/explainer for bucket architectures
- Chesterton's Fence timeline visualization
- Print-to-PDF styling via @media print
"""
import json
from datetime import datetime
from typing import List, Dict, Any

from services.mri.models import (
    MRIReport,
    MRIFinding,
    DomainResult,
    ChestertonFenceSummary,
    ArchitectureType,
    DomainTopologyAnalysis,
    format_fence_title,
)


class HTMLReportEngine:
    """Generates self-contained HTML MRI reports."""

    def __init__(self, report: MRIReport):
        self._report = report

    def render(self) -> str:
        """Render the full HTML report."""
        r = self._report
        return HTML_TEMPLATE.format(
            repo_name=_esc(r.repo_name),
            analysis_date=r.analysis_date.strftime("%B %d, %Y"),
            repo_path=_esc(r.repo_path),
            languages=", ".join(r.languages) if r.languages else "N/A",
            commit_count=r.metadata.commit_count_analyzed,
            commit_range_start=r.commit_range[0][:8],
            commit_range_end=r.commit_range[1][:8],
            duration=f"{r.metadata.analysis_duration_seconds:.1f}",
            executive_summary=self._render_executive_summary(),
            vital_signs=self._render_vital_signs(),
            architecture_map=self._render_architecture_map(),
            top_findings=self._render_top_findings(),
            dependency_risk=self._render_dependency_risk(),
            temporal_health=self._render_temporal_health(),
            chestertons_fences=self._render_chestertons_fences(),
            metadata_section=self._render_metadata(),
            # Chart data
            stability_chart_data=self._get_stability_chart_data(),
            coupling_matrix_data=self._get_coupling_matrix_data(),
            fence_chart_data=self._get_fence_chart_data(),
            hotspot_chart_data=self._get_hotspot_chart_data(),
        )

    # ─── Section Renderers ───────────────────────────────────────────

    def _render_executive_summary(self) -> str:
        s = self._report.summary
        risk_class = s.overall_risk_level.lower()
        top_finding = self._report.findings[0].title if self._report.findings else "No findings"
        return f"""
        <div class="summary-grid">
            <div class="summary-card">
                <div class="card-label">Overall Health</div>
                <div class="risk-badge risk-{risk_class}">{_esc(s.overall_risk_level)}</div>
            </div>
            <div class="summary-card">
                <div class="card-label">Files</div>
                <div class="card-value">{s.total_files:,}</div>
            </div>
            <div class="summary-card">
                <div class="card-label">Symbols</div>
                <div class="card-value">{s.total_symbols:,}</div>
            </div>
            <div class="summary-card">
                <div class="card-label">Dependencies</div>
                <div class="card-value">{s.total_dependencies:,}</div>
            </div>
            <div class="summary-card">
                <div class="card-label">Stability Score</div>
                <div class="card-value">{s.repo_stability_score:.2f}</div>
            </div>
            <div class="summary-card">
                <div class="card-label">Instability</div>
                <div class="card-value">{s.instability_percentage:.1f}%</div>
            </div>
        </div>
        <p class="headline">{_esc(s.headline_finding)}</p>
        <p class="top-finding"><strong>Top Finding:</strong> {_esc(top_finding)}</p>
        """

    def _render_vital_signs(self) -> str:
        s = self._report.summary
        t = self._report.temporal_overview
        return f"""
        <table class="data-table">
            <thead><tr><th>Metric</th><th>Value</th><th>Status</th></tr></thead>
            <tbody>
                <tr><td>Repo Stability Score</td><td>{s.repo_stability_score:.2f}</td>
                    <td>{_status_badge(s.repo_stability_score, 0.7)}</td></tr>
                <tr><td>Instability Percentage</td><td>{s.instability_percentage:.1f}%</td>
                    <td>{_status_badge(1.0 - s.instability_percentage / 100, 0.8)}</td></tr>
                <tr><td>Revert Density (per 30d)</td><td>{s.revert_density:.2f}</td>
                    <td>{_status_badge(1.0 - min(s.revert_density / 5, 1.0), 0.8)}</td></tr>
                <tr><td>Zombie Patterns</td><td>{s.zombie_count}</td>
                    <td>{"<span class='status-ok'>OK</span>" if s.zombie_count == 0 else "<span class='status-warn'>WARN</span>"}</td></tr>
                <tr><td>Oscillation Hotspots</td><td>{s.oscillation_hotspot_count}</td>
                    <td>{"<span class='status-ok'>OK</span>" if s.oscillation_hotspot_count < 3 else "<span class='status-warn'>WARN</span>"}</td></tr>
                <tr><td>Change Velocity</td><td>{s.change_velocity:.1f} / week</td><td>—</td></tr>
                <tr><td>Authors</td><td>{t.author_count}</td><td>—</td></tr>
                <tr><td>Author Concentration (Gini)</td><td>{t.author_concentration:.2f}</td>
                    <td>{_status_badge(1.0 - t.author_concentration, 0.5)}</td></tr>
                {self._render_bus_factor_vital_signs_rows()}
            </tbody>
        </table>
        <div class="chart-container">
            <canvas id="stabilityChart" height="200"></canvas>
        </div>
        """

    def _render_architecture_map(self) -> str:
        r = self._report
        arch_desc = {
            ArchitectureType.WELL_ARCHITECTED: "Well-Architected Monolith (strong domain boundaries)",
            ArchitectureType.PARTIAL_STRUCTURE: "Partial Domain Structure (weak boundaries, some coupling)",
            ArchitectureType.LAYERED_BUCKET: "Layered / Bucket Architecture (weak or absent boundaries)",
        }
        html = f"""
        <p><strong>Modularity Score:</strong> {r.modularity_score:.3f}</p>
        <p><strong>Architecture Type:</strong> {arch_desc.get(r.architecture_type, "Unknown")}</p>
        """

        # Domain table
        if r.domains:
            html += """
            <h3>Detected Domains</h3>
            <table class="data-table">
                <thead><tr><th>Domain</th><th>Files</th><th>Symbols</th>
                <th>Internal</th><th>External</th><th>Cohesion</th></tr></thead>
                <tbody>
            """
            for d in sorted(r.domains, key=lambda x: -x.symbol_count):
                html += f"""
                <tr><td><code>{_esc(d.name)}</code></td><td>{d.file_count}</td>
                <td>{d.symbol_count}</td><td>{d.internal_edge_count}</td>
                <td>{d.external_edge_count}</td><td>{d.cohesion:.2f}</td></tr>
                """
            html += "</tbody></table>"

        # Coupling heatmap
        if r.cross_domain_matrix:
            if r.architecture_type == ArchitectureType.LAYERED_BUCKET:
                html += """
                <div class="dsm-tooltip">
                    <details>
                        <summary>How to read this matrix</summary>
                        <p>Each row and column represents a top-level directory. The number
                        in cell (row, column) is the count of dependency edges from the row
                        directory to the column directory. Dense clusters along the diagonal
                        indicate cohesive modules. Scattered numbers off the diagonal indicate
                        architectural coupling where changes in one area can unexpectedly
                        affect another.</p>
                    </details>
                </div>
                """
            html += '<div class="chart-container"><canvas id="couplingChart" height="300"></canvas></div>'

        # Domain topology
        topo = r.domain_topology
        if topo:
            html += self._render_domain_topology_html(topo)

        # Boundary health — two-tier
        all_violations = []
        for d in r.domains:
            all_violations.extend(d.boundary_violations)

        tier1 = [v for v in all_violations if v.violation_tier.startswith("tier1")]
        tier2 = [v for v in all_violations if v.violation_tier.startswith("tier2")]

        if tier1 or tier2:
            html += "<h3>Boundary Health</h3>"

            if tier1:
                html += (
                    f"<h4>Encapsulation Violations: {len(tier1)}</h4>"
                    "<p>Cross-domain imports accessing private internals or violating layer hierarchy.</p>"
                    '<table class="data-table"><thead><tr><th>Source</th><th>Target</th>'
                    "<th>File</th><th>Symbol</th><th>Type</th></tr></thead><tbody>"
                )
                for v in tier1[:15]:
                    import os as _os
                    vtype = ("Private symbol" if v.violation_tier == "tier1_encapsulation"
                             else "Layer inversion")
                    html += (
                        f"<tr><td><code>{_esc(v.source_domain)}</code></td>"
                        f"<td><code>{_esc(v.target_domain)}</code></td>"
                        f"<td><code>{_esc(_os.path.basename(v.source_file))}</code></td>"
                        f"<td><code>{_esc(v.target_symbol_name)}</code></td>"
                        f"<td>{vtype}</td></tr>"
                    )
                html += "</tbody></table>"
                if len(tier1) > 15:
                    html += f"<p><em>... and {len(tier1) - 15} more</em></p>"

            if tier2:
                html += (
                    f"<h4>Missing Re-exports: {len(tier2)}</h4>"
                    "<p>Cross-domain imports of public symbols that bypass the target's "
                    "<code>__init__.py</code>. API hygiene issues — consider adding re-exports.</p>"
                )
                # Aggregate by pair
                pair_counts: dict = {}
                for v in tier2:
                    key = (v.source_domain, v.target_domain)
                    pair_counts[key] = pair_counts.get(key, 0) + 1
                html += "<ul>"
                for (src, tgt), count in sorted(pair_counts.items(), key=lambda x: -x[1])[:10]:
                    html += (
                        f"<li><code>{_esc(src)}</code> → <code>{_esc(tgt)}</code>: "
                        f"{count} missing re-exports</li>"
                    )
                html += "</ul>"

        return html

    def _render_bus_factor_vital_signs_rows(self) -> str:
        t = self._report.temporal_overview
        if t.bus_factor <= 0:
            return ""
        bf_status = ("CRITICAL" if t.bus_factor == 1 else
                     ("HIGH" if t.bus_factor == 2 else
                      ("MEDIUM" if t.bus_factor == 3 else "OK")))
        bf_badge = _status_badge(t.bus_factor / 4.0, 0.5)
        top_badge = _status_badge(1.0 - t.top_author_percentage / 100.0, 0.5)
        return (
            f'<tr><td>Bus Factor</td><td>{t.bus_factor} (over {t.bus_factor_window} commits)</td>'
            f'<td>{bf_badge}</td></tr>'
            f'<tr><td>Top Author</td><td>{_esc(t.top_author_name)} ({t.top_author_percentage:.1f}%)</td>'
            f'<td>{top_badge}</td></tr>'
        )

    def _render_domain_topology_html(self, topo: DomainTopologyAnalysis) -> str:
        html = "<h3>Domain Topology</h3>"

        if topo.is_fully_cyclic:
            n = len(topo.cycles[0].domains) if topo.cycles else 0
            cycle_str = " ↔ ".join(topo.cycles[0].domains) if topo.cycles else "all domains"
            return html + f"""
            <div class="finding-card" style="border-left: 4px solid var(--red);">
                <h4>⚠ CRITICAL: No Architectural Layering Detected</h4>
                <p>All {n} domains are mutually dependent. No clean dependency hierarchy exists.
                Every change in any domain can propagate to every other domain.</p>
                <p><strong>Circular dependency:</strong> {_esc(cycle_str)}</p>
                <p>This is the highest-severity architectural finding. Before any other
                remediation, break the circular dependencies to establish clean layers.</p>
            </div>
            """

        # Architectural layers
        html += "<h4>Architectural Layers (graph-derived)</h4>"
        html += (
            f"<p>Layer 0 = foundation (depends on nothing). Higher layers depend on lower layers. "
            f"Layer {topo.max_depth} = entry points (closest to user).</p>"
        )

        layers_by_level: dict = {}
        for dl in topo.domain_layers:
            layers_by_level.setdefault(dl.layer, []).append(dl)

        # Layer visualization as styled boxes
        html += '<div style="text-align:center; margin: 1rem 0;">'
        for layer in range(topo.max_depth, -1, -1):
            dls = layers_by_level.get(layer, [])
            stability = dls[0].stability_class if dls else "FREE"
            names = ", ".join(dl.domain_name for dl in dls)
            color = {"FROZEN": "var(--red)", "STABLE": "var(--yellow)", "FLEXIBLE": "var(--green)", "FREE": "var(--accent)"}.get(stability, "var(--text-muted)")
            html += (
                f'<div style="padding: 0.5rem; margin: 0.25rem auto; '
                f'border: 1px solid {color}; border-radius: 4px; '
                f'max-width: 600px; font-size: 0.9rem;">'
                f'<strong>Layer {layer}</strong> ({stability}): {_esc(names)}</div>'
            )
            if layer > 0:
                html += '<div style="text-align:center; color: var(--text-muted);">↑</div>'
        html += '</div>'

        # Domain table
        html += """<table class="data-table">
            <thead><tr><th>Domain</th><th>Layer</th><th>Layers Above</th><th>Stability</th></tr></thead><tbody>"""
        for dl in sorted(topo.domain_layers, key=lambda x: x.layer):
            html += f"<tr><td><code>{_esc(dl.domain_name)}</code></td><td>{dl.layer}</td><td>{dl.chain_above}</td><td>{dl.stability_class}</td></tr>"
        html += "</tbody></table>"

        # Critical chain
        if topo.critical_chain and topo.critical_chain_depth > 0:
            chain_str = " → ".join(topo.critical_chain)
            html += f"""<h4>Critical Dependency Chain</h4>
            <p>Critical chain (depth {topo.critical_chain_depth}): <code>{_esc(chain_str)}</code></p>
            <p>A breaking change to {_esc(topo.critical_chain[0])} must propagate through
            {topo.critical_chain_depth} layers before reaching the surface.</p>"""

        # Parallel capacity
        html += f"<h4>Parallel Development Capacity: {topo.parallel_capacity} independent workstreams</h4>"
        html += """<table class="data-table">
            <thead><tr><th>Layer</th><th>Domains</th><th>Width</th></tr></thead><tbody>"""
        for layer in range(topo.max_depth + 1):
            dls = layers_by_level.get(layer, [])
            width = len(dls)
            names = ", ".join(dl.domain_name for dl in dls)
            max_marker = " (max)" if width == topo.parallel_capacity else ""
            html += f"<tr><td>{layer}</td><td>{_esc(names)}</td><td>{width}{max_marker}</td></tr>"
        html += "</tbody></table>"

        # Bottlenecks
        if topo.bottlenecks:
            html += f"<h4>Bottleneck Domains: {len(topo.bottlenecks)} detected</h4>"
            html += """<table class="data-table">
                <thead><tr><th>Domain</th><th>Paths Through</th><th>Total Paths</th>
                <th>Percentage</th><th>Strong Cut Vertex</th></tr></thead><tbody>"""
            for b in topo.bottlenecks:
                cut_str = "Yes" if b.is_strong_cut_vertex else "No"
                html += (
                    f"<tr><td><code>{_esc(b.domain_name)}</code></td><td>{b.paths_through}</td>"
                    f"<td>{b.total_paths}</td><td>{b.percentage:.0%}</td><td>{cut_str}</td></tr>"
                )
            html += "</tbody></table>"
            html += '<p class="recommendation">Stabilize interface, increase review scrutiny, minimize churn.</p>'

        # Layer inversions
        if topo.inversions:
            html += f"<h4>Layer Inversions: {len(topo.inversions)} detected</h4>"
            html += """<table class="data-table">
                <thead><tr><th>Source Domain</th><th>Source Layer</th>
                <th>Target Domain</th><th>Target Layer</th><th>Gap</th><th>Edges</th></tr></thead><tbody>"""
            for inv in topo.inversions[:10]:
                html += (
                    f"<tr><td><code>{_esc(inv.source_domain)}</code></td><td>{inv.source_layer}</td>"
                    f"<td><code>{_esc(inv.target_domain)}</code></td><td>{inv.target_layer}</td>"
                    f"<td>{inv.layer_gap}</td><td>{inv.edge_count}</td></tr>"
                )
            html += "</tbody></table>"
            if len(topo.inversions) > 10:
                html += f"<p><em>... and {len(topo.inversions) - 10} more inversions</em></p>"

        # Circular dependencies
        if topo.cycles:
            html += f"<h4>Circular Dependencies: {len(topo.cycles)} detected</h4><ul>"
            for cycle in topo.cycles:
                cycle_str = ", ".join(cycle.domains)
                html += f"<li>[{_esc(cycle_str)}] — {cycle.total_edges} internal edges (mutually dependent)</li>"
            html += "</ul>"

        return html

    def _render_top_findings(self) -> str:
        html = f"<p>{len(self._report.findings)} findings ranked by composite risk score.</p>"
        for f in self._report.findings:
            html += self._render_finding_card(f)
        return html

    def _render_finding_card(self, f: MRIFinding) -> str:
        risk_class = f.risk_level.lower()
        evidence_html = ""
        if f.evidence:
            evidence_items = ""
            for e in f.evidence:
                commit_ref = f" (<code>{e.commit_hash[:8]}</code>)" if e.commit_hash else ""
                evidence_items += f"<li>{_esc(e.description)}{commit_ref}</li>"
            evidence_html = f"""
            <details class="evidence-accordion">
                <summary>Evidence ({len(f.evidence)} items)</summary>
                <ul>{evidence_items}</ul>
            </details>
            """

        chain_html = ""
        if f.blast_radius.dependency_chain:
            chain_items = ""
            for i, node in enumerate(f.blast_radius.dependency_chain):
                indent = "&nbsp;&nbsp;" * i
                arrow = "→ " if i > 0 else ""
                chain_items += f"<div>{indent}{arrow}<code>{_esc(node)}</code></div>"
            chain_html = f'<div class="chain">{chain_items}</div>'

        b = f.blast_radius
        t = f.temporal_context

        also_html = ""
        if f.also_affects:
            items = []
            for aa in f.also_affects:
                if not aa.risk_category:  # sentinel
                    items.append(f"<span>{_esc(aa.symbol_name)}</span>")
                    continue
                fname = f.file_path.rsplit("/", 1)[-1] if "/" in f.file_path else f.file_path
                line_ref = f" at line {aa.line_number}" if aa.line_number else ""
                anchor_id = f"{fname}-L{aa.line_number}" if aa.line_number else ""
                rev_note = f", {aa.reverts} revert" if aa.reverts else ""
                link = (
                    f'<a href="#{anchor_id}"><code>{_esc(aa.symbol_name)}</code></a>'
                    if anchor_id else f"<code>{_esc(aa.symbol_name)}</code>"
                )
                items.append(
                    f"{link}{line_ref} ({aa.risk_category}, "
                    f"{aa.transitive_dependents} transitive dependents{rev_note})"
                )
            also_html = f'<em class="also-affects">Also in this file: {"; ".join(items)}</em>'

        return f"""
        <div class="finding-card">
            <div class="finding-header">
                <span class="finding-id">{f.finding_id}</span>
                <span class="risk-badge risk-{risk_class}">{f.risk_level}</span>
                <span class="finding-score">{f.risk_score:.3f}</span>
            </div>
            <h4>{_esc(f.title)}</h4>
            {also_html}
            <div class="finding-meta">
                <span>Category: <code>{f.category.value}</code></span>
                <span>File: <code>{_esc(f.file_path)}</code></span>
                <span>Domain: <code>{_esc(f.domain)}</code></span>
            </div>
            {evidence_html}
            <div class="blast-radius">
                <strong>Blast Radius:</strong> {b.direct_dependents} direct /
                {b.transitive_dependents} transitive, {len(b.affected_files)} files,
                {len(b.affected_domains)} domains
            </div>
            {chain_html}
            <div class="temporal">
                <strong>Temporal:</strong> stability={t.stability_score:.2f},
                reverts={t.revert_count}, oscillation={t.oscillation_index:.2f}
                {"<span class='zombie-badge'>ZOMBIE</span>" if t.is_zombie else ""}
            </div>
            <blockquote class="recommendation">{_esc(f.recommendation)}</blockquote>
        </div>
        """

    def _render_dependency_risk(self) -> str:
        d = self._report.dependency_overview
        html = f"""
        <table class="data-table">
            <thead><tr><th>Metric</th><th>Value</th></tr></thead>
            <tbody>
                <tr><td>Total Symbols</td><td>{d.total_symbols:,}</td></tr>
                <tr><td>Total Dependencies</td><td>{d.total_dependencies:,}</td></tr>
                <tr><td>Avg In-Degree</td><td>{d.average_in_degree:.2f}</td></tr>
                <tr><td>Max In-Degree</td><td>{d.max_in_degree}</td></tr>
                <tr><td>Hotspots</td><td>{d.hotspot_count}</td></tr>
                <tr><td>Circular Dependencies</td><td>{d.circular_dependency_count}</td></tr>
                <tr><td>Deepest Chain</td><td>{d.deepest_chain_depth}</td></tr>
            </tbody>
        </table>
        <div class="chart-container"><canvas id="hotspotChart" height="250"></canvas></div>
        """
        return html

    def _render_temporal_health(self) -> str:
        t = self._report.temporal_overview
        author_risk = ""
        if t.bus_factor > 0:
            author_risk = f"""
            <h3>Author Risk</h3>
            <table class="data-table">
                <thead><tr><th>Metric</th><th>Value</th></tr></thead>
                <tbody>
                    <tr><td>Bus Factor</td><td>{t.bus_factor} (over last {t.bus_factor_window} commits)</td></tr>
                    <tr><td>Top Author</td><td>{_esc(t.top_author_name)} ({t.top_author_percentage:.1f}%)</td></tr>
                    <tr><td>Top 3 Authors</td><td>{t.top_3_author_percentage:.1f}% of all commits</td></tr>
                </tbody>
            </table>
            """
        return f"""
        <table class="data-table">
            <thead><tr><th>Metric</th><th>Value</th></tr></thead>
            <tbody>
                <tr><td>Stability Score</td><td>{t.repo_stability_score:.2f}</td></tr>
                <tr><td>Instability</td><td>{t.instability_percentage:.1f}%</td></tr>
                <tr><td>Revert Density</td><td>{t.revert_density:.2f} / 30d</td></tr>
                <tr><td>Oscillation Hotspots</td><td>{t.oscillation_hotspot_count}</td></tr>
                <tr><td>Zombies</td><td>{t.zombie_count}</td></tr>
                <tr><td>Change Velocity</td><td>{t.change_velocity:.1f} / week</td></tr>
            </tbody>
        </table>
        {author_risk}
        """

    def _render_chestertons_fences(self) -> str:
        fences = self._report.fences
        if not fences:
            return "<p>No load-bearing legacy code detected with current thresholds.</p>"

        html = """<p>These files exist for historical reasons and should not be modified
        without understanding their context.</p>
        <div class="chart-container"><canvas id="fenceChart" height="200"></canvas></div>
        """

        for i, fence in enumerate(fences, 1):
            title = format_fence_title(fence)
            html += f"""
            <div class="fence-card">
                <h4>Fence {i}: {_esc(title)}</h4>
                <div class="fence-meta">
                    <span><strong>File:</strong> <code>{_esc(fence.file_path)}</code></span>
                    <span><strong>Age:</strong> {fence.age_years:.1f} years</span>
                    <span><strong>Dependents:</strong> {fence.dependent_count}</span>
                    <span><strong>Signal:</strong> {fence.signal_type.value}</span>
                    <span><strong>Score:</strong> {fence.fence_score:.2f}</span>
                </div>
            """
            if fence.deletion_reverted and fence.deletion_commit:
                html += f"""<div class="fence-alert">Deletion attempted in
                <code>{fence.deletion_commit[:8]}</code> and reverted</div>"""
            if fence.keyword_match:
                html += f'<div class="fence-keyword">Keyword: "{_esc(fence.keyword_match)}"</div>'
            html += "</div>"

        return html

    def _render_metadata(self) -> str:
        m = self._report.metadata
        html = f"""
        <ul>
            <li>Duration: {m.analysis_duration_seconds:.1f}s</li>
            <li>Commits: {m.commit_count_analyzed}</li>
            <li>Languages: {', '.join(m.languages_indexed)}</li>
            <li>Top-N: {m.top_n}</li>
        </ul>
        """
        if m.phase_timings:
            total = sum(m.phase_timings.values())
            html += """<table class="data-table">
            <thead><tr><th>Phase</th><th>Duration (s)</th><th>%</th></tr></thead><tbody>"""
            for phase, dur in m.phase_timings.items():
                pct = (dur / total * 100) if total > 0 else 0
                html += f"<tr><td>{_esc(phase)}</td><td>{dur:.2f}</td><td>{pct:.1f}%</td></tr>"
            html += "</tbody></table>"
        return html

    # ─── Chart Data ──────────────────────────────────────────────────

    def _get_stability_chart_data(self) -> str:
        # Placeholder for stability distribution
        return json.dumps({"labels": ["0-0.2", "0.2-0.4", "0.4-0.6", "0.6-0.8", "0.8-1.0"],
                           "values": [0, 0, 0, 0, 0]})

    def _get_coupling_matrix_data(self) -> str:
        m = self._report.cross_domain_matrix
        if not m:
            return json.dumps({"labels": [], "data": []})
        labels = sorted(m.keys())
        data = []
        for src in labels:
            row = []
            for tgt in labels:
                row.append(m.get(src, {}).get(tgt, 0))
            data.append(row)
        return json.dumps({"labels": labels, "data": data})

    def _get_fence_chart_data(self) -> str:
        fences = self._report.fences
        if not fences:
            return json.dumps({"labels": [], "ages": [], "deps": [], "scores": []})
        labels = [f.file_path.split("/")[-1] for f in fences]
        ages = [f.age_years for f in fences]
        deps = [f.dependent_count for f in fences]
        scores = [f.fence_score for f in fences]
        return json.dumps({"labels": labels, "ages": ages, "deps": deps, "scores": scores})

    def _get_hotspot_chart_data(self) -> str:
        d = self._report.dependency_overview
        if not d.hotspots:
            return json.dumps({"labels": [], "values": []})
        labels = [h.get("display_name", "?")[:30] for h in d.hotspots[:10]]
        values = [h.get("count", 0) for h in d.hotspots[:10]]
        return json.dumps({"labels": labels, "values": values})


# ─── Helpers ─────────────────────────────────────────────────────────

def _esc(text: str) -> str:
    """Escape HTML special characters."""
    return (text
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;"))


def _status_badge(value: float, threshold: float) -> str:
    if value >= threshold:
        return '<span class="status-ok">OK</span>'
    elif value >= threshold * 0.6:
        return '<span class="status-warn">WARN</span>'
    else:
        return '<span class="status-critical">CRITICAL</span>'


# ─── HTML Template ───────────────────────────────────────────────────

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Codebase MRI: {repo_name}</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
:root {{
    --bg: #0d1117; --surface: #161b22; --border: #30363d;
    --text: #e6edf3; --text-muted: #8b949e; --accent: #58a6ff;
    --green: #3fb950; --yellow: #d29922; --red: #f85149;
    --orange: #db6d28;
}}
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
       background: var(--bg); color: var(--text); line-height: 1.6; }}
.container {{ max-width: 1100px; margin: 0 auto; padding: 2rem; }}
h1 {{ color: var(--accent); margin-bottom: 0.5rem; font-size: 1.8rem; }}
h2 {{ color: var(--text); border-bottom: 1px solid var(--border); padding-bottom: 0.5rem;
      margin: 2rem 0 1rem; font-size: 1.4rem; }}
h3 {{ color: var(--text-muted); margin: 1.5rem 0 0.5rem; font-size: 1.1rem; }}
h4 {{ margin: 0.5rem 0; }}
code {{ background: var(--surface); padding: 0.15rem 0.4rem; border-radius: 3px;
        font-size: 0.9em; color: var(--accent); }}
p {{ margin-bottom: 0.8rem; }}
.meta {{ color: var(--text-muted); margin-bottom: 2rem; }}
.meta span {{ margin-right: 1.5rem; }}
.summary-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
                 gap: 1rem; margin: 1rem 0; }}
.summary-card {{ background: var(--surface); border: 1px solid var(--border);
                 border-radius: 8px; padding: 1rem; text-align: center; }}
.card-label {{ color: var(--text-muted); font-size: 0.85rem; margin-bottom: 0.3rem; }}
.card-value {{ font-size: 1.5rem; font-weight: 600; }}
.headline {{ font-size: 1.1rem; margin: 1rem 0; }}
.top-finding {{ color: var(--text-muted); }}
.risk-badge {{ display: inline-block; padding: 0.2rem 0.8rem; border-radius: 12px;
               font-weight: 600; font-size: 0.85rem; text-transform: uppercase; }}
.risk-critical {{ background: var(--red); color: #fff; }}
.risk-high {{ background: var(--red); color: #fff; }}
.risk-medium-high {{ background: var(--orange); color: #fff; }}
.risk-medium {{ background: var(--yellow); color: #000; }}
.risk-low-medium {{ background: var(--green); color: #fff; }}
.risk-low {{ background: var(--accent); color: #fff; }}
.status-ok {{ color: var(--green); font-weight: 600; }}
.status-warn {{ color: var(--yellow); font-weight: 600; }}
.status-critical {{ color: var(--red); font-weight: 600; }}
.data-table {{ width: 100%; border-collapse: collapse; margin: 1rem 0; }}
.data-table th, .data-table td {{ padding: 0.5rem 0.75rem; text-align: left;
                                   border-bottom: 1px solid var(--border); }}
.data-table th {{ color: var(--text-muted); font-weight: 600; font-size: 0.85rem;
                  text-transform: uppercase; background: var(--surface); }}
.data-table tr:hover {{ background: rgba(88, 166, 255, 0.05); }}
.chart-container {{ margin: 1.5rem 0; background: var(--surface); border: 1px solid var(--border);
                    border-radius: 8px; padding: 1rem; }}
.finding-card {{ background: var(--surface); border: 1px solid var(--border);
                 border-radius: 8px; padding: 1.2rem; margin: 1rem 0; }}
.finding-header {{ display: flex; align-items: center; gap: 0.75rem; margin-bottom: 0.5rem; }}
.finding-id {{ font-weight: 700; color: var(--text-muted); }}
.finding-score {{ color: var(--text-muted); font-size: 0.85rem; }}
.finding-meta {{ display: flex; flex-wrap: wrap; gap: 1rem; color: var(--text-muted);
                 font-size: 0.85rem; margin: 0.5rem 0; }}
.evidence-accordion {{ margin: 0.5rem 0; }}
.evidence-accordion summary {{ cursor: pointer; color: var(--accent); font-weight: 500; }}
.evidence-accordion ul {{ margin: 0.5rem 0 0 1.5rem; }}
.evidence-accordion li {{ margin: 0.3rem 0; color: var(--text-muted); font-size: 0.9rem; }}
.blast-radius, .temporal {{ color: var(--text-muted); margin: 0.5rem 0; font-size: 0.9rem; }}
.chain {{ background: var(--bg); border: 1px solid var(--border); border-radius: 4px;
          padding: 0.75rem; margin: 0.5rem 0; font-family: monospace; font-size: 0.85rem;
          overflow-x: auto; }}
.recommendation {{ background: rgba(88, 166, 255, 0.08); border-left: 3px solid var(--accent);
                   padding: 0.75rem 1rem; margin-top: 0.75rem; font-size: 0.9rem; border-radius: 0 4px 4px 0; }}
.zombie-badge {{ background: var(--red); color: #fff; padding: 0.1rem 0.5rem; border-radius: 8px;
                 font-size: 0.75rem; font-weight: 600; }}
.fence-card {{ background: var(--surface); border: 1px solid var(--border); border-left: 4px solid var(--yellow);
               border-radius: 8px; padding: 1rem; margin: 1rem 0; }}
.fence-meta {{ display: flex; flex-wrap: wrap; gap: 1rem; color: var(--text-muted); font-size: 0.85rem; margin: 0.5rem 0; }}
.fence-alert {{ color: var(--red); font-weight: 600; margin: 0.5rem 0; }}
.fence-keyword {{ color: var(--yellow); font-style: italic; }}
.dsm-tooltip {{ background: rgba(210, 153, 34, 0.1); border: 1px solid var(--yellow);
                border-radius: 8px; padding: 0.75rem 1rem; margin: 1rem 0; }}
.dsm-tooltip summary {{ cursor: pointer; color: var(--yellow); font-weight: 600; }}
.dsm-tooltip p {{ margin-top: 0.5rem; color: var(--text-muted); font-size: 0.9rem; }}
nav.sidebar {{ position: fixed; top: 0; left: 0; width: 220px; height: 100vh;
               background: var(--surface); border-right: 1px solid var(--border);
               padding: 1.5rem 1rem; overflow-y: auto; z-index: 100; }}
nav.sidebar a {{ display: block; color: var(--text-muted); text-decoration: none;
                 padding: 0.4rem 0.5rem; border-radius: 4px; font-size: 0.85rem; margin: 0.15rem 0; }}
nav.sidebar a:hover {{ color: var(--text); background: rgba(255,255,255,0.05); }}
nav.sidebar .brand {{ color: var(--accent); font-weight: 700; font-size: 1rem; margin-bottom: 1rem; }}
.main {{ margin-left: 240px; }}
footer {{ margin-top: 3rem; padding-top: 1rem; border-top: 1px solid var(--border);
          color: var(--text-muted); font-size: 0.85rem; text-align: center; }}
@media print {{
    nav.sidebar {{ display: none; }}
    .main {{ margin-left: 0; }}
    body {{ background: #fff; color: #000; }}
    .data-table th {{ background: #f0f0f0; }}
    .finding-card, .fence-card, .summary-card {{ border: 1px solid #ccc; }}
    .risk-badge {{ border: 1px solid #666; }}
    .chart-container {{ page-break-inside: avoid; }}
}}
@media (max-width: 768px) {{
    nav.sidebar {{ display: none; }}
    .main {{ margin-left: 0; }}
}}
</style>
</head>
<body>
<nav class="sidebar">
    <div class="brand">Portcullis MRI</div>
    <a href="#summary">1. Executive Summary</a>
    <a href="#vital-signs">2. Vital Signs</a>
    <a href="#architecture">3. Architecture Map</a>
    <a href="#findings">4. Top Findings</a>
    <a href="#dependency">5. Dependency Risk</a>
    <a href="#temporal">6. Temporal Health</a>
    <a href="#fences">7. Chesterton's Fences</a>
    <a href="#metadata">Metadata</a>
</nav>
<div class="main">
<div class="container">
    <h1>Codebase MRI: {repo_name}</h1>
    <div class="meta">
        <span>Analyzed: {analysis_date}</span>
        <span>Path: <code>{repo_path}</code></span>
        <span>Languages: {languages}</span>
        <span>Commits: {commit_count}</span>
        <span>Range: <code>{commit_range_start}..{commit_range_end}</code></span>
        <span>Duration: {duration}s</span>
    </div>

    <section id="summary">
        <h2>1. Executive Summary</h2>
        {executive_summary}
    </section>

    <section id="vital-signs">
        <h2>2. Codebase Vital Signs</h2>
        {vital_signs}
    </section>

    <section id="architecture">
        <h2>3. Architecture Map</h2>
        {architecture_map}
    </section>

    <section id="findings">
        <h2>4. Top Findings</h2>
        {top_findings}
    </section>

    <section id="dependency">
        <h2>5. Dependency Risk</h2>
        {dependency_risk}
    </section>

    <section id="temporal">
        <h2>6. Temporal Health</h2>
        {temporal_health}
    </section>

    <section id="fences">
        <h2>7. Chesterton's Fences</h2>
        {chestertons_fences}
    </section>

    <section id="metadata">
        <h2>Analysis Metadata</h2>
        {metadata_section}
    </section>

    <footer>
        <p>Portcullis AI &mdash; Every finding references specific commits, graph edges, and risk scores.</p>
        <p>To get this analysis on every pull request, install the Portcullis GitHub Action.</p>
    </footer>
</div>
</div>

<script>
// Chart.js visualizations
document.addEventListener('DOMContentLoaded', function() {{
    // Stability histogram
    try {{
        const stabData = {stability_chart_data};
        if (stabData.labels && stabData.labels.length > 0) {{
            new Chart(document.getElementById('stabilityChart'), {{
                type: 'bar',
                data: {{
                    labels: stabData.labels,
                    datasets: [{{ label: 'Symbol Count', data: stabData.values,
                                  backgroundColor: 'rgba(88, 166, 255, 0.6)',
                                  borderColor: 'rgba(88, 166, 255, 1)', borderWidth: 1 }}]
                }},
                options: {{
                    responsive: true,
                    plugins: {{ title: {{ display: true, text: 'Stability Score Distribution', color: '#e6edf3' }},
                               legend: {{ display: false }} }},
                    scales: {{ y: {{ ticks: {{ color: '#8b949e' }}, grid: {{ color: '#30363d' }} }},
                              x: {{ ticks: {{ color: '#8b949e' }}, grid: {{ color: '#30363d' }} }} }}
                }}
            }});
        }}
    }} catch(e) {{ console.log('Stability chart error:', e); }}

    // Coupling heatmap (rendered as bar chart per domain pair)
    try {{
        const couplingData = {coupling_matrix_data};
        if (couplingData.labels && couplingData.labels.length > 0) {{
            const datasets = couplingData.labels.map((label, i) => ({{
                label: label,
                data: couplingData.data[i],
                backgroundColor: `hsl(${{i * 360 / couplingData.labels.length}}, 60%, 50%)`,
            }}));
            new Chart(document.getElementById('couplingChart'), {{
                type: 'bar',
                data: {{ labels: couplingData.labels, datasets: datasets }},
                options: {{
                    responsive: true,
                    plugins: {{ title: {{ display: true, text: 'Cross-Domain Coupling', color: '#e6edf3' }} }},
                    scales: {{
                        x: {{ stacked: true, ticks: {{ color: '#8b949e' }}, grid: {{ color: '#30363d' }} }},
                        y: {{ stacked: true, ticks: {{ color: '#8b949e' }}, grid: {{ color: '#30363d' }} }}
                    }}
                }}
            }});
        }}
    }} catch(e) {{ console.log('Coupling chart error:', e); }}

    // Hotspot bubble chart
    try {{
        const hotspotData = {hotspot_chart_data};
        if (hotspotData.labels && hotspotData.labels.length > 0) {{
            new Chart(document.getElementById('hotspotChart'), {{
                type: 'bar',
                data: {{
                    labels: hotspotData.labels,
                    datasets: [{{ label: 'Dependents', data: hotspotData.values,
                                  backgroundColor: 'rgba(248, 81, 73, 0.6)',
                                  borderColor: 'rgba(248, 81, 73, 1)', borderWidth: 1 }}]
                }},
                options: {{
                    indexAxis: 'y', responsive: true,
                    plugins: {{ title: {{ display: true, text: 'Dependency Hotspots', color: '#e6edf3' }},
                               legend: {{ display: false }} }},
                    scales: {{ x: {{ ticks: {{ color: '#8b949e' }}, grid: {{ color: '#30363d' }} }},
                              y: {{ ticks: {{ color: '#8b949e' }}, grid: {{ color: '#30363d' }} }} }}
                }}
            }});
        }}
    }} catch(e) {{ console.log('Hotspot chart error:', e); }}

    // Fence timeline
    try {{
        const fenceData = {fence_chart_data};
        if (fenceData.labels && fenceData.labels.length > 0) {{
            new Chart(document.getElementById('fenceChart'), {{
                type: 'bar',
                data: {{
                    labels: fenceData.labels,
                    datasets: [
                        {{ label: 'Age (years)', data: fenceData.ages,
                           backgroundColor: 'rgba(210, 153, 34, 0.6)', borderColor: 'rgba(210, 153, 34, 1)', borderWidth: 1 }},
                        {{ label: 'Dependents (scaled)', data: fenceData.deps.map(d => Math.log(d+1) * 5),
                           backgroundColor: 'rgba(63, 185, 80, 0.6)', borderColor: 'rgba(63, 185, 80, 1)', borderWidth: 1 }}
                    ]
                }},
                options: {{
                    indexAxis: 'y', responsive: true,
                    plugins: {{ title: {{ display: true, text: "Chesterton's Fences", color: '#e6edf3' }} }},
                    scales: {{ x: {{ ticks: {{ color: '#8b949e' }}, grid: {{ color: '#30363d' }} }},
                              y: {{ ticks: {{ color: '#8b949e' }}, grid: {{ color: '#30363d' }} }} }}
                }}
            }});
        }}
    }} catch(e) {{ console.log('Fence chart error:', e); }}
}});
</script>
</body>
</html>"""
