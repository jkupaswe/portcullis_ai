#!/usr/bin/env python3
"""Render an SVG of hand-picked architecturally interesting files.

Selects ~25 files that showcase the Portcullis graph's analytical
capabilities: orchestration hubs, foundation modules, cross-boundary
hotspots, layered architecture, and architectural violations.
"""
import sys, os

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT  = os.path.dirname(_SCRIPT_DIR)
sys.path.insert(0, os.path.join(_SCRIPT_DIR, 'src'))

from _gen_file_dependency_graph import build_file_graph_for_commit
import graphviz

# ── Build graph at HEAD ───────────────────────────────────────────
fg = build_file_graph_for_commit('HEAD', 'latest', _REPO_ROOT)

# ── Curated file selection ────────────────────────────────────────
# 1. Orchestration hubs (highest cross-pkg fan-out)
# 2. Foundation modules  (highest cross-pkg fan-in)
# 3. Architectural violations (reverse-direction edges)
# 4. Cross-project bridge points
# 5. Layered architecture exemplars (server -> services -> models)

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

# ── Compute metrics for selected files ────────────────────────────
fan_out   = {}  # file -> total outgoing weight
fan_in    = {}  # file -> total incoming weight
xpkg_out  = {}  # file -> set of target packages
xpkg_in   = {}  # file -> set of source packages

for e in fg.edges.values():
    fan_out[e.source] = fan_out.get(e.source, 0) + e.weight
    fan_in[e.target]  = fan_in.get(e.target, 0)  + e.weight

    sn = fg.nodes.get(e.source)
    tn = fg.nodes.get(e.target)
    if sn and tn and sn.package_id != tn.package_id:
        xpkg_out.setdefault(e.source, set()).add(tn.package_id)
        xpkg_in.setdefault(e.target, set()).add(sn.package_id)

# ── Filter edges to selected subgraph ─────────────────────────────
sel_edges = []
for e in fg.edges.values():
    if e.source in SELECTED and e.target in SELECTED:
        sel_edges.append(e)

print(f'Selected {len(SELECTED)} files, {len(sel_edges)} edges between them')

# ── Colour palette by package ─────────────────────────────────────
_PALETTE = {
    'server':                   ('#fee2e2', '#dc2626', '#991b1b'),  # red
    'services.temporal':        ('#dbeafe', '#2563eb', '#1e3a8a'),  # blue
    'services.scip':            ('#ede9fe', '#8b5cf6', '#5b21b6'),  # violet
    'services.sentinel':        ('#fef3c7', '#d97706', '#92400e'),  # amber
    'services':                 ('#d1fae5', '#059669', '#064e3b'),  # emerald
    'services.graph':           ('#e0e7ff', '#6366f1', '#3730a3'),  # indigo
    'services.extractors':      ('#ccfbf1', '#14b8a6', '#115e59'),  # teal
    'services.breaking_change': ('#fce7f3', '#db2777', '#831843'),  # pink
    'models':                   ('#fef9c3', '#eab308', '#854d0e'),  # yellow
    'telemetry':                ('#dcfce7', '#22c55e', '#166534'),  # green
    'storage':                  ('#fff7ed', '#f97316', '#9a3412'),  # orange
    'portcullis-vscode':        ('#cffafe', '#06b6d4', '#0e7490'),  # cyan
    'portcullis-vscode/mcp':    ('#cffafe', '#06b6d4', '#0e7490'),
    'portcullis-vscode/jobs':   ('#cffafe', '#06b6d4', '#0e7490'),
    'portcullis-vscode/utils':  ('#cffafe', '#06b6d4', '#0e7490'),
    'portcullis-vscode/telemetry': ('#cffafe', '#06b6d4', '#0e7490'),
    '@portcullis-ai/codex-cli':           ('#f3f4f6', '#6b7280', '#374151'),  # gray
    '@portcullis-ai/codex-cli/commands':  ('#f3f4f6', '#6b7280', '#374151'),
    '@portcullis-ai/codex-cli/python':    ('#f3f4f6', '#6b7280', '#374151'),
    '@portcullis-ai/codex-cli/types':     ('#f3f4f6', '#6b7280', '#374151'),
}
_DEFAULT = ('#f1f5f9', '#64748b', '#334155')

def colors(pkg_id):
    return _PALETTE.get(pkg_id, _DEFAULT)

# ── Build Graphviz ────────────────────────────────────────────────
dot = graphviz.Digraph(
    'file_dependency_graph',
    format='svg',
    engine='dot',
    graph_attr={
        'rankdir':   'TB',
        'bgcolor':   '#fafafa',
        'fontname':  'Helvetica,sans-Serif',
        'fontsize':  '11',
        'label':     (
            'File-Level Dependency Graph — Architecturally Interesting Files\\n'
            f'{len(SELECTED)} files  |  {len(sel_edges)} edges  |  '
            f'Full graph: {fg.node_count} files, {fg.edge_count} edges'
        ),
        'labelloc':  't',
        'labeljust': 'c',
        'pad':       '0.6',
        'nodesep':   '0.4',
        'ranksep':   '1.0',
        'splines':   'true',
        'compound':  'true',
    },
)

# ── Group into clusters by top-level package ──────────────────────
pkg_groups = {}
for fp in SELECTED:
    node = fg.nodes.get(fp)
    if not node:
        continue
    # Cluster key: first segment of package_id
    pkg = node.package_id
    # Group TS sub-packages under their root
    if '/' in pkg:
        cluster_key = pkg.split('/')[0]
    elif pkg.startswith('services.'):
        cluster_key = 'services'
    else:
        cluster_key = pkg
    pkg_groups.setdefault(cluster_key, []).append((fp, node))

# Render clusters
for cluster_key in sorted(pkg_groups.keys()):
    members = pkg_groups[cluster_key]
    fill, border, text = colors(cluster_key)
    if fill == _DEFAULT[0]:
        # Try with full package_id of first member
        fill, border, text = colors(members[0][1].package_id)

    with dot.subgraph(name=f'cluster_{cluster_key}') as c:
        c.attr(
            label=cluster_key,
            style='rounded,filled',
            fillcolor=fill + '80',  # semi-transparent
            color=border,
            fontcolor=text,
            fontname='Helvetica,sans-Serif',
            fontsize='10',
            penwidth='1.5',
        )
        for fp, node in sorted(members, key=lambda x: x[0]):
            fname = os.path.basename(fp)
            fo = fan_out.get(fp, 0)
            fi = fan_in.get(fp, 0)
            xo = len(xpkg_out.get(fp, set()))
            xi = len(xpkg_in.get(fp, set()))
            sym_count = node.symbol_count

            # Size based on connectivity
            total_connectivity = fo + fi
            if total_connectivity >= 20:
                fontsize = '11'
                penwidth = '2.5'
                width = '2.8'
            elif total_connectivity >= 10:
                fontsize = '10'
                penwidth = '2.0'
                width = '2.4'
            else:
                fontsize = '9'
                penwidth = '1.5'
                width = '2.0'

            # Shape: distinguish by role
            # Hub files (high fan-out) = box with double border
            # Foundation files (high fan-in) = rounded box
            # Violation files = diamond
            if fp == 'historepo_ai/src/models/scip_schemas.py':
                shape = 'doubleoctagon'  # architectural violation source
            elif fi > fo and fi >= 6:
                shape = 'box'
                penwidth = str(float(penwidth) + 0.5)
            else:
                shape = 'box'

            nfill, nborder, ntext = colors(node.package_id)

            label_lines = [
                fname,
                f'{sym_count} syms  |  out={fo}  in={fi}',
            ]
            if xo > 0 or xi > 0:
                label_lines.append(f'xpkg: out={xo}  in={xi}')
            label = '\\n'.join(label_lines)

            c.node(
                fp, label=label,
                shape=shape, style='rounded,filled',
                fillcolor=nfill, color=nborder, fontcolor=ntext,
                fontname='Helvetica,sans-Serif', fontsize=fontsize,
                penwidth=penwidth, width=width,
            )

# ── Edges ─────────────────────────────────────────────────────────
for e in sel_edges:
    sn = fg.nodes.get(e.source)
    tn = fg.nodes.get(e.target)
    cross_pkg = sn and tn and sn.package_id != tn.package_id

    # Architectural violation (reverse-layer)
    is_violation = (
        (sn and sn.package_id == 'models' and tn and 'services' in tn.package_id) or
        (sn and 'graph' in sn.package_id and tn and 'temporal' in tn.package_id)
    )

    if is_violation:
        color = '#dc2626'       # red
        style = 'bold,dashed'
        pw = '2.5'
    elif cross_pkg and e.weight >= 3:
        color = '#1e40af'       # dark blue
        style = 'bold'
        pw = '2.0'
    elif cross_pkg:
        color = '#3b82f6'       # blue
        style = 'solid'
        pw = '1.5'
    else:
        color = '#94a3b8'       # gray (intra-pkg)
        style = 'solid'
        pw = '1.0'

    label = f' w={e.weight} ' if e.weight > 1 else ''

    dot.edge(
        e.source, e.target,
        label=label,
        color=color, fontcolor=color,
        fontname='Helvetica,sans-Serif', fontsize='8',
        penwidth=pw, arrowsize='0.7',
        style=style,
    )

# ── Legend ─────────────────────────────────────────────────────────
with dot.subgraph(name='cluster_legend') as leg:
    leg.attr(
        label='Legend',
        style='rounded,filled',
        fillcolor='#ffffff',
        color='#94a3b8',
        fontname='Helvetica,sans-Serif',
        fontsize='10',
        fontcolor='#374151',
    )
    leg.node('leg1', label='Blue edge = cross-package import',
             shape='plaintext', fontsize='8', fontname='Helvetica,sans-Serif',
             fontcolor='#3b82f6')
    leg.node('leg2', label='Red dashed = architectural violation',
             shape='plaintext', fontsize='8', fontname='Helvetica,sans-Serif',
             fontcolor='#dc2626')
    leg.node('leg3', label='Gray edge = intra-package import',
             shape='plaintext', fontsize='8', fontname='Helvetica,sans-Serif',
             fontcolor='#94a3b8')
    leg.node('leg4', label='Node size = total connectivity (fan-in + fan-out)',
             shape='plaintext', fontsize='8', fontname='Helvetica,sans-Serif',
             fontcolor='#374151')
    leg.edge('leg1', 'leg2', style='invis')
    leg.edge('leg2', 'leg3', style='invis')
    leg.edge('leg3', 'leg4', style='invis')

# ── Render ────────────────────────────────────────────────────────
output_path = os.path.join(_REPO_ROOT, 'file_dependency_graph')
dot.render(output_path, cleanup=True)
svg_file = output_path + '.svg'
print(f'\nSVG written to: {svg_file}')
print(f'  Files:  {len(SELECTED)}')
print(f'  Edges:  {len(sel_edges)}')
