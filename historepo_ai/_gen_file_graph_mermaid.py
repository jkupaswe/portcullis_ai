#!/usr/bin/env python3
"""Render a Mermaid diagram of hand-picked architecturally interesting files.

Mirrors _gen_file_graph_svg.py but outputs Mermaid syntax instead of
Graphviz SVG. Selects ~25 files that showcase the Portcullis graph's
analytical capabilities: orchestration hubs, foundation modules,
cross-boundary hotspots, layered architecture, and architectural violations.

Usage:
    python _gen_file_graph_mermaid.py
"""
import sys, os, re

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_SCRIPT_DIR)
sys.path.insert(0, os.path.join(_SCRIPT_DIR, 'src'))

from _gen_file_dependency_graph import build_file_graph_for_commit


def sanitize_id(s: str) -> str:
    """Convert arbitrary string to a valid Mermaid node ID."""
    return re.sub(r'[^a-zA-Z0-9_]', '_', s)


def escape_label(s: str) -> str:
    """Escape label text for Mermaid (inside quotes)."""
    return s.replace('"', "'").replace('<', '&lt;').replace('>', '&gt;')


# ── Curated file selection ────────────────────────────────────────
SELECTED = {
    # ── Python orchestration hubs ──
    'historepo_ai/src/server/mcp_server.py',
    'historepo_ai/src/server/temporal_tools.py',
    'historepo_ai/src/server/sentinel_tools.py',
    'historepo_ai/src/services/temporal/temporal_scip_service.py',
    'historepo_ai/src/services/temporal/dependency_tracker.py',
    'historepo_ai/src/services/sentinel/sentinel_service.py',
    'historepo_ai/src/services/scip/python_scip_extractor.py',
    'historepo_ai/src/services/scip_service.py',
    # ── Python foundation (high fan-in) ──
    'historepo_ai/src/models/temporal_schemas.py',
    'historepo_ai/src/models/scip_schemas.py',
    'historepo_ai/src/models/sentinel_schemas.py',
    'historepo_ai/src/telemetry/__init__.py',
    'historepo_ai/src/telemetry/collector.py',
    'historepo_ai/src/services/git_service.py',
    'historepo_ai/src/services/scip/scip_symbol_parser.py',
    'historepo_ai/src/services/graph/__init__.py',
    'historepo_ai/src/storage/scip_store.py',
    'historepo_ai/src/services/extractors/base_extractor.py',
    # ── Architectural violations ──
    'historepo_ai/src/services/breaking_change/risk_engine.py',
    # ── VS Code extension (TS orchestration hub) ──
    'historepo-vscode/src/extension.ts',
    'historepo-vscode/src/mcp/client.ts',
    'historepo-vscode/src/jobs/jobManager.ts',
    'historepo-vscode/src/utils/logger.ts',
    'historepo-vscode/src/telemetry/index.ts',
    # ── Codex CLI (TS layered architecture) ──
    'portcullis-codex/src/index.ts',
    'portcullis-codex/src/commands/doctor.ts',
    'portcullis-codex/src/python/detector.ts',
    'portcullis-codex/src/types/index.ts',
}


def main():
    # ── Build graph at HEAD ───────────────────────────────────────
    fg = build_file_graph_for_commit('HEAD', 'latest', _REPO_ROOT)

    # ── Compute metrics for selected files ────────────────────────
    fan_out = {}
    fan_in = {}
    xpkg_out = {}
    xpkg_in = {}

    for e in fg.edges.values():
        fan_out[e.source] = fan_out.get(e.source, 0) + e.weight
        fan_in[e.target] = fan_in.get(e.target, 0) + e.weight

        sn = fg.nodes.get(e.source)
        tn = fg.nodes.get(e.target)
        if sn and tn and sn.package_id != tn.package_id:
            xpkg_out.setdefault(e.source, set()).add(tn.package_id)
            xpkg_in.setdefault(e.target, set()).add(sn.package_id)

    # ── Filter edges to selected subgraph ─────────────────────────
    sel_edges = []
    for e in fg.edges.values():
        if e.source in SELECTED and e.target in SELECTED:
            sel_edges.append(e)

    print(f'Selected {len(SELECTED)} files, {len(sel_edges)} edges between them')

    # ── Group into clusters by top-level package ──────────────────
    pkg_groups = {}
    for fp in SELECTED:
        node = fg.nodes.get(fp)
        if not node:
            continue
        pkg = node.package_id
        if '/' in pkg:
            cluster_key = pkg.split('/')[0]
        elif pkg.startswith('services.'):
            cluster_key = 'services'
        else:
            cluster_key = pkg
        pkg_groups.setdefault(cluster_key, []).append((fp, node))

    # ── Render Mermaid ────────────────────────────────────────────
    _render_mermaid(fg, pkg_groups, sel_edges, fan_out, fan_in, xpkg_out, xpkg_in)


def _render_mermaid(fg, pkg_groups, sel_edges, fan_out, fan_in, xpkg_out, xpkg_in):
    """Render the file dependency graph as a Mermaid flowchart."""
    lines = []
    lines.append('flowchart TD')
    lines.append('')

    # Title as comment
    lines.append(f'    %% File-Level Dependency Graph - Architecturally Interesting Files')
    lines.append(f'    %% {len(SELECTED)} files  |  {len(sel_edges)} edges  |  Full graph: {fg.node_count} files, {fg.edge_count} edges')
    lines.append('')

    # ── Subgraphs for package clusters ────────────────────────────
    for cluster_key in sorted(pkg_groups.keys()):
        members = pkg_groups[cluster_key]
        sg_id = sanitize_id(cluster_key)

        lines.append(f'    subgraph sg_{sg_id} ["{escape_label(cluster_key)}"]')

        for fp, node in sorted(members, key=lambda x: x[0]):
            fname = os.path.basename(fp)
            fo = fan_out.get(fp, 0)
            fi = fan_in.get(fp, 0)
            xo = len(xpkg_out.get(fp, set()))
            xi = len(xpkg_in.get(fp, set()))
            sym_count = node.symbol_count

            nid = sanitize_id(fp)
            label_parts = [fname, f'{sym_count} syms | out={fo} in={fi}']
            if xo > 0 or xi > 0:
                label_parts.append(f'xpkg: out={xo} in={xi}')
            label = '<br/>'.join(label_parts)

            # Use different shapes based on role
            total_connectivity = fo + fi
            if fi > fo and fi >= 6:
                # Foundation file (high fan-in) - stadium shape
                lines.append(f'        {nid}(["{escape_label(label)}"])')
            elif total_connectivity >= 20:
                # Hub file - double border via hexagon
                lines.append(f'        {nid}{{{{{{""{escape_label(label)}""}}}}}}')
            else:
                # Normal file
                lines.append(f'        {nid}["{escape_label(label)}"]')

        lines.append('    end')
        lines.append('')

    # ── Edges ─────────────────────────────────────────────────────
    edge_idx = 0
    edge_styles = []

    for e in sel_edges:
        src_nid = sanitize_id(e.source)
        tgt_nid = sanitize_id(e.target)

        sn = fg.nodes.get(e.source)
        tn = fg.nodes.get(e.target)
        cross_pkg = sn and tn and sn.package_id != tn.package_id

        # Architectural violation detection
        is_violation = (
            (sn and sn.package_id == 'models' and tn and 'services' in tn.package_id) or
            (sn and 'graph' in sn.package_id and tn and 'temporal' in tn.package_id)
        )

        label = f'w={e.weight}' if e.weight > 1 else ''

        if is_violation:
            # Red dashed edge for violations
            lines.append(f'    {src_nid} -.->|"{escape_label(label)}"| {tgt_nid}')
            edge_styles.append(f'    linkStyle {edge_idx} stroke:#dc2626,stroke-width:2.5px,stroke-dasharray:5')
        elif cross_pkg and e.weight >= 3:
            lines.append(f'    {src_nid} ==>|"{escape_label(label)}"| {tgt_nid}')
            edge_styles.append(f'    linkStyle {edge_idx} stroke:#1e40af,stroke-width:2px')
        elif cross_pkg:
            lines.append(f'    {src_nid} -->|"{escape_label(label)}"| {tgt_nid}')
            edge_styles.append(f'    linkStyle {edge_idx} stroke:#3b82f6,stroke-width:1.5px')
        else:
            lines.append(f'    {src_nid} -->|"{escape_label(label)}"| {tgt_nid}')
            edge_styles.append(f'    linkStyle {edge_idx} stroke:#94a3b8,stroke-width:1px')

        edge_idx += 1

    lines.append('')

    # ── Cluster styles ────────────────────────────────────────────
    _PALETTE = {
        'server':    ('#fee2e2', '#dc2626', '#991b1b'),
        'services':  ('#d1fae5', '#059669', '#064e3b'),
        'models':    ('#fef9c3', '#eab308', '#854d0e'),
        'telemetry': ('#dcfce7', '#22c55e', '#166534'),
        'storage':   ('#fff7ed', '#f97316', '#9a3412'),
    }
    _DEFAULT = ('#f1f5f9', '#64748b', '#334155')

    # Apply node styles based on package
    for cluster_key, members in pkg_groups.items():
        fill, border, text = _PALETTE.get(cluster_key, _DEFAULT)
        for fp, node in members:
            nid = sanitize_id(fp)
            lines.append(f'    style {nid} fill:{fill},stroke:{border},color:{text}')

    lines.append('')

    # ── Edge styles ────────────────────────────────────────────────
    for style_line in edge_styles:
        lines.append(style_line)

    mermaid_content = '\n'.join(lines)

    output_path = os.path.join(_REPO_ROOT, 'file_dependency_graph.mmd')
    with open(output_path, 'w') as f:
        f.write(mermaid_content)

    print(f'\nMermaid diagram written to: {output_path}')
    print(f'  Files:  {len(SELECTED)}')
    print(f'  Edges:  {len(sel_edges)}')


if __name__ == '__main__':
    main()
