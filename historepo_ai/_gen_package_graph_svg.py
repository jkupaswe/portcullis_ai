#!/usr/bin/env python3
"""Generate an SVG visualization of the package-level dependency graph."""
import sys, os, re

# Resolve paths relative to this script so it works from any working directory
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_SCRIPT_DIR, 'src'))

from services.graph.dependency_graph import create_dependency_graph
from services.graph.package_discovery import discover_packages_and_build_graph_data
import graphviz

source_root = os.path.join(_SCRIPT_DIR, 'src')
BT = chr(96)

# ── Collect all .py files ──────────────────────────────────────────
all_py_files = []
for root, dirs, files in os.walk(source_root):
    for f in files:
        if f.endswith('.py'):
            rel = os.path.relpath(os.path.join(root, f), source_root)
            all_py_files.append(rel)
all_py_files.sort()

# ── Build graph ────────────────────────────────────────────────────
graph = create_dependency_graph('HEAD')
for fp in all_py_files:
    mod_path = fp.replace('/', '.').replace('.py', '')
    sym_id = f'scip-python python . 1.0.0 {BT}{mod_path}{BT}/'
    graph.add_symbol(
        symbol_id=sym_id, name=mod_path.split('.')[-1],
        kind='module', file_path=fp, module_path=mod_path, category='module',
    )

# Representative cross-package imports
import_pairs = [
    ('services.temporal.dependency_tracker', 'services.graph.dependency_graph'),
    ('services.temporal.dependency_tracker', 'services.graph.syntactic_context_classifier'),
    ('services.temporal.dependency_tracker', 'services.graph.enrichment_telemetry'),
    ('services.graph.dependency_graph', 'models.edge_types'),
    ('services.graph.package_discovery', 'models.package_schema'),
    ('services.graph.syntactic_context_classifier', 'models.edge_types'),
    ('services.graph.syntactic_context_classifier', 'models.node_types'),
    ('server.mcp_server', 'services.git_service'),
    ('server.mcp_server', 'services.scip_service'),
    ('server.temporal_tools', 'services.temporal.dependency_tracker'),
    ('server.temporal_tools', 'services.temporal.temporal_scip_service'),
    ('server.scip_tools', 'services.scip_service'),
    ('server.sentinel_tools', 'services.sentinel.sentinel_service'),
    ('server.agentic_tools', 'services.analysis_service'),
    ('server.agentic_router', 'services.llm_service'),
    ('server.risk_reporting', 'services.sentinel.sentinel_service'),
    ('services.scip_service', 'models.scip_schemas'),
    ('services.git_service', 'models.schemas'),
    ('services.analysis_service', 'models.schemas'),
    ('services.scip_service', 'storage.scip_store'),
    ('services.sentinel.sentinel_service', 'storage.sentinel_store'),
    ('services.temporal.incremental_indexer', 'services.scip.base_scip_extractor'),
    ('services.temporal.worktree_indexer', 'services.scip.scip_factory'),
    ('services.extractors.tree_sitter_extractor', 'services.scip.base_scip_extractor'),
    ('services.sentinel.risk_assessor', 'services.graph.dependency_graph'),
    ('adapters.copilot_adapter', 'services.analysis_service'),
    ('main', 'config.settings'),
    ('main', 'server.mcp_server'),
    ('services.breaking_change.zombie_detector', 'models.temporal_schemas'),
    ('services.breaking_change.schemas', 'models.temporal_schemas'),
    ('telemetry.collector', 'config.settings'),
    ('services.coupling_service', 'services.graph.dependency_graph'),
    ('services.temporal.temporal_scip_service', 'services.graph.commit_graph_manager'),
    ('services.temporal.breaking_change_detector', 'services.breaking_change.schemas'),
    ('services.temporal.symbol_timeline', 'models.temporal_schemas'),
    ('services.temporal.semantic_query_service', 'models.cross_file_search'),
]

for src_mod, tgt_mod in import_pairs:
    src_sym = f'scip-python python . 1.0.0 {BT}{src_mod}{BT}/'
    tgt_sym = f'scip-python python . 1.0.0 {BT}{tgt_mod}{BT}/'
    if graph.has_symbol(src_sym) and graph.has_symbol(tgt_sym):
        graph.add_dependency(src_sym, tgt_sym, 'import', src_mod.replace('.', '/') + '.py', 1)

# ── Run package discovery ──────────────────────────────────────────
pkg_data = discover_packages_and_build_graph_data(graph, source_root)
graph.build_package_graph(pkg_data)

# ── Collect graph data ─────────────────────────────────────────────
packages = {}
for pkg_id, data in graph.iter_packages():
    packages[pkg_id] = data

edges = []
for src, tgt, data in graph.iter_package_dependencies():
    edges.append((src, tgt, data))

# Build parent/child relationships
children_of = {}
top_level = []
for pkg_id, data in sorted(packages.items()):
    parent = data.get('parent_package_id')
    if parent:
        children_of.setdefault(parent, []).append(pkg_id)
    else:
        top_level.append(pkg_id)

# ── Color scheme ───────────────────────────────────────────────────
PALETTE = {
    'server':                    ('#fef3c7', '#d97706', '#92400e'),  # amber
    'services':                  ('#dbeafe', '#3b82f6', '#1e40af'),  # blue
    'services.graph':            ('#ede9fe', '#8b5cf6', '#5b21b6'),  # violet
    'services.temporal':         ('#e0e7ff', '#6366f1', '#3730a3'),  # indigo
    'services.scip':             ('#cffafe', '#06b6d4', '#0e7490'),  # cyan
    'services.sentinel':         ('#fce7f3', '#ec4899', '#9d174d'),  # pink
    'services.breaking_change':  ('#fee2e2', '#ef4444', '#991b1b'),  # red
    'services.extractors':       ('#ccfbf1', '#14b8a6', '#115e59'),  # teal
    'services.extractors.languages': ('#f0fdfa', '#2dd4bf', '#134e4a'),  # teal-light
    'models':                    ('#dcfce7', '#22c55e', '#166534'),  # green
    'storage':                   ('#fef9c3', '#eab308', '#854d0e'),  # yellow
    'config':                    ('#f3f4f6', '#6b7280', '#374151'),  # gray
    'adapters':                  ('#fff7ed', '#f97316', '#9a3412'),  # orange
    'telemetry':                 ('#f5f3ff', '#a78bfa', '#6d28d9'),  # purple-light
    'prompts':                   ('#faf5ff', '#c084fc', '#7e22ce'),  # purple
    'tools':                     ('#f0f9ff', '#38bdf8', '#0369a1'),  # sky
    'utils':                     ('#f8fafc', '#94a3b8', '#475569'),  # slate
}

DEFAULT_COLOR = ('#f1f5f9', '#64748b', '#334155')

def get_colors(pkg_id):
    return PALETTE.get(pkg_id, DEFAULT_COLOR)

# ── Build Graphviz ─────────────────────────────────────────────────
dot = graphviz.Digraph(
    'package_graph',
    format='svg',
    engine='dot',
    graph_attr={
        'rankdir': 'TB',
        'bgcolor': '#fafafa',
        'fontname': 'Helvetica,sans-Serif',
        'fontsize': '11',
        'label': (
            f'Package Dependency Graph (Python): historepo_ai/src @ HEAD\n'
            f'Packages: {graph.package_count}  |  DEPENDS_ON edges: {graph.package_edge_count}  |  Files: {len(pkg_data.file_to_package)}/{len(all_py_files)}'
        ),
        'labelloc': 't',
        'labeljust': 'c',
        'pad': '0.5',
        'nodesep': '0.6',
        'ranksep': '0.9',
        'splines': 'true',
        'concentrate': 'false',
    },
)

# ── Cluster by parent package ──────────────────────────────────────
# Top-level packages with children get subgraph clusters
clustered = set()

for parent_id in sorted(children_of.keys()):
    if parent_id not in packages:
        continue
    fill, border, text_color = get_colors(parent_id)
    with dot.subgraph(name=f'cluster_{parent_id}') as c:
        c.attr(
            label=parent_id,
            style='rounded,filled',
            fillcolor=fill,
            color=border,
            fontcolor=text_color,
            fontname='Helvetica,sans-Serif',
            fontsize='10',
            penwidth='1.5',
        )
        # Parent node
        pdata = packages[parent_id]
        sym_count = pdata['symbol_count']
        c.node(
            parent_id,
            label=f'{parent_id}\n{sym_count} files',
            shape='box',
            style='rounded,filled',
            fillcolor=fill,
            color=border,
            fontcolor=text_color,
            fontname='Helvetica,sans-Serif',
            fontsize='10',
            penwidth='2',
        )
        clustered.add(parent_id)

        for child_id in sorted(children_of[parent_id]):
            cfill, cborder, ctext = get_colors(child_id)
            cdata = packages[child_id]
            c_count = cdata['symbol_count']
            c.node(
                child_id,
                label=f'{child_id}\n{c_count} files',
                shape='box',
                style='rounded,filled',
                fillcolor=cfill,
                color=cborder,
                fontcolor=ctext,
                fontname='Helvetica,sans-Serif',
                fontsize='9',
                penwidth='1.5',
            )
            clustered.add(child_id)

            # Grandchildren
            for gc_id in sorted(children_of.get(child_id, [])):
                gcfill, gcborder, gctext = get_colors(gc_id)
                gcdata = packages[gc_id]
                gc_count = gcdata['symbol_count']
                c.node(
                    gc_id,
                    label=f'{gc_id}\n{gc_count} files',
                    shape='box',
                    style='rounded,filled',
                    fillcolor=gcfill,
                    color=gcborder,
                    fontcolor=gctext,
                    fontname='Helvetica,sans-Serif',
                    fontsize='8',
                    penwidth='1',
                )
                clustered.add(gc_id)

# Standalone top-level packages (no children)
for pkg_id in top_level:
    if pkg_id in clustered:
        continue
    fill, border, text_color = get_colors(pkg_id)
    pdata = packages[pkg_id]
    sym_count = pdata['symbol_count']
    dot.node(
        pkg_id,
        label=f'{pkg_id}\n{sym_count} files',
        shape='box',
        style='rounded,filled',
        fillcolor=fill,
        color=border,
        fontcolor=text_color,
        fontname='Helvetica,sans-Serif',
        fontsize='10',
        penwidth='2',
    )

# ── Edges ──────────────────────────────────────────────────────────
for src, tgt, data in edges:
    count = data.get('cross_boundary_edge_count', 0)
    coupling = data.get('coupling_strength', 0.0)
    types = data.get('edge_types_aggregated', {})
    has_inh = data.get('has_inheritance', False)

    # Scale pen width by coupling
    penwidth = str(max(1.0, coupling * 4))

    # Color: red for inheritance, dark gray otherwise, opacity by coupling
    if has_inh:
        color = '#dc2626'
    elif coupling >= 0.4:
        color = '#1e40af'
    elif coupling >= 0.2:
        color = '#3b82f6'
    else:
        color = '#94a3b8'

    types_str = ', '.join(f'{k}:{v}' for k, v in types.items())
    label = f' {count} ({types_str}) '

    dot.edge(
        src, tgt,
        label=label,
        color=color,
        fontcolor=color,
        fontname='Helvetica,sans-Serif',
        fontsize='8',
        penwidth=penwidth,
        arrowsize='0.7',
    )

# ── Render ─────────────────────────────────────────────────────────
output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scripts', 'package_graph')
dot.render(output_path, cleanup=True)
svg_file = output_path + '.svg'
print(f'SVG written to: {svg_file}')
print(f'  Packages: {graph.package_count}')
print(f'  Edges:    {graph.package_edge_count}')
