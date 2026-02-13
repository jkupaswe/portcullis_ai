#!/usr/bin/env python3
"""Generate an SVG visualization of the full-repo package dependency graph.

Scans all projects in the portcullis_ai monorepo:
  - historepo_ai/src  (Python)
  - historepo-vscode/src  (TypeScript)
  - portcullis-codex/src  (TypeScript)
  - portcullis_ui/src  (TypeScript)
"""
import sys, os, re, json

# Resolve paths relative to this script so it works from any working directory
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_SCRIPT_DIR)
sys.path.insert(0, os.path.join(_SCRIPT_DIR, 'src'))

from services.graph.dependency_graph import create_dependency_graph
from services.graph.package_discovery import discover_packages_and_build_graph_data
import graphviz

BT = chr(96)

# ── Project definitions ───────────────────────────────────────────
PROJECTS = [
    {
        'name': 'historepo_ai',
        'src_dir': os.path.join(_SCRIPT_DIR, 'src'),
        'language': 'python',
        'extensions': ('.py',),
    },
    {
        'name': 'historepo-vscode',
        'src_dir': os.path.join(_REPO_ROOT, 'historepo-vscode', 'src'),
        'language': 'typescript',
        'extensions': ('.ts', '.tsx'),
    },
    {
        'name': 'portcullis-codex',
        'src_dir': os.path.join(_REPO_ROOT, 'portcullis-codex', 'src'),
        'language': 'typescript',
        'extensions': ('.ts', '.tsx'),
    },
    {
        'name': 'portcullis_ui',
        'src_dir': os.path.join(_REPO_ROOT, 'portcullis_ui', 'src'),
        'language': 'typescript',
        'extensions': ('.ts', '.tsx'),
    },
]

# ── Build unified graph ───────────────────────────────────────────
graph = create_dependency_graph('HEAD')
total_files = 0

for proj in PROJECTS:
    src_dir = proj['src_dir']
    proj_name = proj['name']
    if not os.path.isdir(src_dir):
        print(f'  SKIP {proj_name}: {src_dir} not found')
        continue

    files = []
    for root, dirs, fnames in os.walk(src_dir):
        # Skip node_modules and build artifacts
        dirs[:] = [d for d in dirs if d not in ('node_modules', 'dist', '__pycache__', '.git')]
        for f in fnames:
            if any(f.endswith(ext) for ext in proj['extensions']):
                rel = os.path.relpath(os.path.join(root, f), src_dir)
                files.append(rel)
    files.sort()
    total_files += len(files)

    for fp in files:
        if proj['language'] == 'python':
            mod_path = fp.replace('/', '.').replace('.py', '')
            sym_id = f'scip-python python . 1.0.0 {BT}{mod_path}{BT}/'
            # file_path is relative to the Python source root
            graph.add_symbol(
                symbol_id=sym_id, name=mod_path.split('.')[-1],
                kind='module', file_path=fp, module_path=mod_path, category='module',
            )
        else:
            # TS: prefix with project name to create unique module paths
            mod_path = fp.replace('/', '.').replace('.ts', '').replace('.tsx', '')
            prefixed = f'{proj_name}.{mod_path}'
            sym_id = f'scip-typescript npm {proj_name} 1.0.0 {BT}{prefixed}{BT}/'
            # file_path prefixed with project dir for TS package discovery
            file_path = f'{proj_name}/{fp}'
            graph.add_symbol(
                symbol_id=sym_id, name=mod_path.split('.')[-1],
                kind='module', file_path=file_path, module_path=prefixed, category='module',
            )

    print(f'  {proj_name}: {len(files)} files')

# ── Python cross-package imports (historepo_ai) ──────────────────
py_import_pairs = [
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

for src_mod, tgt_mod in py_import_pairs:
    src_sym = f'scip-python python . 1.0.0 {BT}{src_mod}{BT}/'
    tgt_sym = f'scip-python python . 1.0.0 {BT}{tgt_mod}{BT}/'
    if graph.has_symbol(src_sym) and graph.has_symbol(tgt_sym):
        graph.add_dependency(src_sym, tgt_sym, 'import', src_mod.replace('.', '/') + '.py', 1)


# ── TypeScript cross-module imports ──────────────────────────────
def _ts_sym(proj, mod):
    prefixed = f'{proj}.{mod}'
    return f'scip-typescript npm {proj} 1.0.0 {BT}{prefixed}{BT}/'

def _ts_file(proj, mod):
    return f'{proj}/{mod.replace(".", "/")}.ts'

# historepo-vscode imports (from codebase analysis)
vscode_imports = [
    ('extension', 'mcp.client'), ('extension', 'mcp.lifecycle'), ('extension', 'mcp.serverProvider'),
    ('extension', 'jobs.jobManager'), ('extension', 'chat.participant'), ('extension', 'commands.index'),
    ('extension', 'utils.logger'), ('extension', 'utils.config'), ('extension', 'utils.context'),
    ('extension', 'utils.agentSetup'), ('extension', 'statusBar.mcpStatus'),
    ('extension', 'statusBar.jobProgress'), ('extension', 'views.jobStatusProvider'),
    ('extension', 'tracking.index'), ('extension', 'telemetry.index'),
    ('commands.index', 'mcp.client'), ('commands.index', 'mcp.lifecycle'),
    ('commands.index', 'mcp.serverProvider'), ('commands.index', 'jobs.jobManager'),
    ('commands.index', 'utils.logger'), ('commands.index', 'utils.config'),
    ('commands.index', 'utils.context'), ('commands.index', 'utils.agentSetup'),
    ('commands.index', 'utils.cursorSetup'), ('commands.index', 'telemetry.index'),
    ('chat.participant', 'mcp.client'), ('chat.participant', 'mcp.lifecycle'),
    ('chat.participant', 'jobs.jobManager'), ('chat.participant', 'utils.logger'),
    ('chat.participant', 'telemetry.index'),
    ('mcp.client', 'utils.logger'), ('mcp.client', 'utils.config'),
    ('mcp.client', 'telemetry.index'), ('mcp.client', 'telemetry.config'),
    ('mcp.client', 'mcp.protocol'),
    ('mcp.lifecycle', 'mcp.client'), ('mcp.lifecycle', 'utils.logger'),
    ('mcp.lifecycle', 'utils.config'), ('mcp.lifecycle', 'python.runtimeInstaller'),
    ('mcp.lifecycle', 'telemetry.index'),
    ('mcp.serverProvider', 'utils.logger'), ('mcp.serverProvider', 'telemetry.index'),
    ('jobs.jobManager', 'mcp.client'), ('jobs.jobManager', 'mcp.protocol'),
    ('jobs.jobManager', 'utils.logger'), ('jobs.jobManager', 'utils.config'),
    ('jobs.jobManager', 'telemetry.index'),
    ('jobs.pollingService', 'mcp.client'), ('jobs.pollingService', 'mcp.protocol'),
    ('jobs.pollingService', 'utils.logger'),
    ('statusBar.mcpStatus', 'mcp.protocol'),
    ('statusBar.jobProgress', 'jobs.jobManager'),
    ('views.jobStatusProvider', 'jobs.jobManager'), ('views.jobStatusProvider', 'mcp.protocol'),
    ('python.runtimeInstaller', 'utils.logger'), ('python.runtimeInstaller', 'telemetry.index'),
    ('telemetry.telemetry', 'utils.cursorSetup'), ('telemetry.telemetry', 'telemetry.config'),
    ('telemetry.index', 'telemetry.telemetry'), ('telemetry.index', 'telemetry.config'),
    ('tracking.workspaceEditTracker', 'telemetry.index'),
    ('tracking.index', 'tracking.workspaceEditTracker'),
    ('utils.logger', 'utils.config'), ('utils.agentSetup', 'utils.cursorSetup'),
    ('utils.cursorSetup', 'utils.logger'),
]

for src_mod, tgt_mod in vscode_imports:
    src_sym = _ts_sym('historepo-vscode', src_mod)
    tgt_sym = _ts_sym('historepo-vscode', tgt_mod)
    if graph.has_symbol(src_sym) and graph.has_symbol(tgt_sym):
        graph.add_dependency(src_sym, tgt_sym, 'import', _ts_file('historepo-vscode', src_mod), 1)

# portcullis-codex imports
codex_imports = [
    ('cli', 'server.launcher'), ('cli', 'python.installer'),
    ('cli', 'config.codexSetup'), ('cli', 'commands.doctor'),
    ('commands.doctor', 'config.codexSetup'), ('commands.doctor', 'config.agentSetup'),
    ('commands.doctor', 'python.detector'), ('commands.doctor', 'python.installer'),
    ('commands.doctor', 'python.scipInstaller'), ('commands.doctor', 'types.index'),
    ('config.codexSetup', 'python.detector'), ('config.codexSetup', 'python.scipInstaller'),
    ('server.launcher', 'python.detector'), ('server.launcher', 'python.installer'),
    ('server.launcher', 'python.scipInstaller'), ('server.launcher', 'telemetry.context'),
    ('server.launcher', 'types.index'),
    ('python.installer', 'python.detector'), ('python.installer', 'types.index'),
    ('python.detector', 'types.index'),
    ('telemetry.context', 'types.index'),
    ('index', 'cli'), ('index', 'config.codexSetup'), ('index', 'config.agentSetup'),
    ('index', 'server.launcher'), ('index', 'python.detector'),
    ('index', 'python.scipInstaller'), ('index', 'telemetry.context'), ('index', 'types.index'),
]

for src_mod, tgt_mod in codex_imports:
    src_sym = _ts_sym('portcullis-codex', src_mod)
    tgt_sym = _ts_sym('portcullis-codex', tgt_mod)
    if graph.has_symbol(src_sym) and graph.has_symbol(tgt_sym):
        graph.add_dependency(src_sym, tgt_sym, 'import', _ts_file('portcullis-codex', src_mod), 1)

# portcullis_ui imports (representative cross-module)
ui_imports = [
    ('routes.index', 'components.dashboard.dashboard-layout'),
    ('components.dashboard.dashboard-layout', 'routes.index'),
    ('components.dashboard.dashboard-layout', 'types.dashboard'),
    ('components.dashboard.audit-log-table', 'components.ui.badge'),
    ('components.dashboard.audit-log-table', 'components.ui.button'),
    ('components.dashboard.audit-log-table', 'components.ui.table'),
    ('components.dashboard.audit-log-table', 'types.dashboard'),
    ('components.dashboard.audit-log-table', 'components.dashboard.risk-badge'),
    ('components.dashboard.audit-log-table', 'components.dashboard.action-badge'),
    ('components.dashboard.audit-log-filters', 'components.ui.button'),
    ('components.dashboard.audit-log-filters', 'components.ui.dropdown-menu'),
    ('components.dashboard.audit-log-filters', 'types.dashboard'),
    ('components.dashboard.risk-badge', 'components.ui.badge'),
    ('components.dashboard.risk-badge', 'types.dashboard'),
    ('components.dashboard.action-badge', 'components.ui.badge'),
    ('components.dashboard.action-badge', 'types.dashboard'),
    ('components.dashboard.risk-distribution-bar', 'components.ui.card'),
    ('components.dashboard.risk-distribution-bar', 'components.ui.chart'),
    ('components.dashboard.risk-distribution-bar', 'types.dashboard'),
    ('components.dashboard.hotspots-panel', 'components.ui.card'),
    ('components.dashboard.hotspots-panel', 'types.dashboard'),
    ('components.dashboard.overrides-panel', 'components.ui.card'),
    ('components.dashboard.overrides-panel', 'types.dashboard'),
    ('components.dashboard.stat-card', 'components.ui.card'),
    ('components.dashboard.stats-row', 'types.dashboard'),
    ('components.dashboard.dashboard-header', 'components.ui.select'),
    ('components.dashboard.dashboard-header', 'components.theme-toggle'),
    ('components.theme-toggle', 'components.ui.button'),
    ('components.theme-toggle', 'components.ui.dropdown-menu'),
    ('components.theme-toggle', 'contexts.theme-context'),
    ('data.mock-events', 'types.dashboard'),
]

for src_mod, tgt_mod in ui_imports:
    src_sym = _ts_sym('portcullis_ui', src_mod)
    tgt_sym = _ts_sym('portcullis_ui', tgt_mod)
    if graph.has_symbol(src_sym) and graph.has_symbol(tgt_sym):
        graph.add_dependency(src_sym, tgt_sym, 'import', _ts_file('portcullis_ui', src_mod), 1)


# ── Run package discovery per project ─────────────────────────────
# Python: discover from historepo_ai/src
py_src = os.path.join(_SCRIPT_DIR, 'src')
py_data = discover_packages_and_build_graph_data(graph, py_src, languages=['python'])

# TS projects: discover directory-based modules as sub-packages
# Since TS package discovery uses package.json (which is above src/),
# we manually create module-level packages from directory structure.
from services.graph.package_discovery import PackageInfo, PackageGraphData, classify_domain, derive_cross_package_edges
from collections import defaultdict

ts_packages = {}
ts_file_to_pkg = {}

for proj in PROJECTS:
    if proj['language'] != 'typescript':
        continue
    proj_name = proj['name']
    src_dir = proj['src_dir']
    if not os.path.isdir(src_dir):
        continue

    # The project itself is a top-level package
    ts_packages[proj_name] = PackageInfo(
        package_id=proj_name,
        package_path=proj_name,
        language='typescript',
        domain='source',
        parent_package_id=None,
    )

    # Discover sub-directories as sub-packages
    for entry in sorted(os.listdir(src_dir)):
        entry_path = os.path.join(src_dir, entry)
        if os.path.isdir(entry_path) and entry not in ('node_modules', 'dist', '__pycache__'):
            sub_pkg_id = f'{proj_name}/{entry}'
            domain = classify_domain(f'{entry}/')
            ts_packages[sub_pkg_id] = PackageInfo(
                package_id=sub_pkg_id,
                package_path=f'{proj_name}/{entry}',
                language='typescript',
                domain=domain,
                parent_package_id=proj_name,
            )
            # Map files in this subdirectory
            for root, dirs, fnames in os.walk(entry_path):
                dirs[:] = [d for d in dirs if d not in ('node_modules', 'dist')]
                for f in fnames:
                    if any(f.endswith(ext) for ext in proj['extensions']):
                        rel = os.path.relpath(os.path.join(root, f), src_dir)
                        file_key = f'{proj_name}/{rel}'
                        ts_file_to_pkg[file_key] = sub_pkg_id

    # Map root-level files to the project package
    for f in sorted(os.listdir(src_dir)):
        if os.path.isfile(os.path.join(src_dir, f)):
            if any(f.endswith(ext) for ext in proj['extensions']):
                file_key = f'{proj_name}/{f}'
                ts_file_to_pkg[file_key] = proj_name

# Merge Python + TS package data
all_packages = {}
all_packages.update(py_data.packages)
all_packages.update(ts_packages)

all_file_to_pkg = {}
all_file_to_pkg.update(py_data.file_to_package)
all_file_to_pkg.update(ts_file_to_pkg)

# Derive cross-package edges across ALL projects
all_cross_edges = derive_cross_package_edges(graph, all_file_to_pkg)

# Build containment
all_containment = defaultdict(set)
for symbol_id, data in graph.iter_symbols():
    fp = data.get('file_path', '')
    pkg_id = all_file_to_pkg.get(fp)
    if pkg_id:
        all_containment[pkg_id].add(symbol_id)

# Build merged PackageGraphData and package graph
merged_data = PackageGraphData(
    packages=all_packages,
    file_to_package=all_file_to_pkg,
    cross_package_edges=all_cross_edges,
    containment=dict(all_containment),
)
graph.build_package_graph(merged_data)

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
    # Python (historepo_ai)
    'server':                    ('#fef3c7', '#d97706', '#92400e'),  # amber
    'services':                  ('#dbeafe', '#3b82f6', '#1e40af'),  # blue
    'services.graph':            ('#ede9fe', '#8b5cf6', '#5b21b6'),  # violet
    'services.temporal':         ('#e0e7ff', '#6366f1', '#3730a3'),  # indigo
    'services.scip':             ('#cffafe', '#06b6d4', '#0e7490'),  # cyan
    'services.sentinel':         ('#fce7f3', '#ec4899', '#9d174d'),  # pink
    'services.breaking_change':  ('#fee2e2', '#ef4444', '#991b1b'),  # red
    'services.extractors':       ('#ccfbf1', '#14b8a6', '#115e59'),  # teal
    'services.extractors.languages': ('#f0fdfa', '#2dd4bf', '#134e4a'),
    'models':                    ('#dcfce7', '#22c55e', '#166534'),  # green
    'storage':                   ('#fef9c3', '#eab308', '#854d0e'),  # yellow
    'config':                    ('#f3f4f6', '#6b7280', '#374151'),  # gray
    'adapters':                  ('#fff7ed', '#f97316', '#9a3412'),  # orange
    'telemetry':                 ('#f5f3ff', '#a78bfa', '#6d28d9'),  # purple-light
    'prompts':                   ('#faf5ff', '#c084fc', '#7e22ce'),  # purple
    'tools':                     ('#f0f9ff', '#38bdf8', '#0369a1'),  # sky
    'utils':                     ('#f8fafc', '#94a3b8', '#475569'),  # slate
    # TypeScript projects
    'historepo-vscode':          ('#dbeafe', '#2563eb', '#1e3a8a'),  # blue-dark
    'historepo-vscode/mcp':      ('#bfdbfe', '#3b82f6', '#1e40af'),
    'historepo-vscode/commands': ('#93c5fd', '#2563eb', '#1e3a8a'),
    'historepo-vscode/jobs':     ('#60a5fa', '#1d4ed8', '#1e3a8a'),
    'historepo-vscode/chat':     ('#a5b4fc', '#4f46e5', '#312e81'),
    'historepo-vscode/utils':    ('#c7d2fe', '#6366f1', '#3730a3'),
    'historepo-vscode/views':    ('#e0e7ff', '#6366f1', '#3730a3'),
    'historepo-vscode/statusBar': ('#ddd6fe', '#7c3aed', '#4c1d95'),
    'historepo-vscode/telemetry': ('#ede9fe', '#8b5cf6', '#5b21b6'),
    'historepo-vscode/tracking': ('#f5f3ff', '#a78bfa', '#6d28d9'),
    'historepo-vscode/python':   ('#c4b5fd', '#7c3aed', '#4c1d95'),
    'portcullis-codex':          ('#d1fae5', '#059669', '#064e3b'),  # emerald
    'portcullis-codex/commands': ('#a7f3d0', '#10b981', '#065f46'),
    'portcullis-codex/config':   ('#6ee7b7', '#059669', '#064e3b'),
    'portcullis-codex/python':   ('#34d399', '#047857', '#064e3b'),
    'portcullis-codex/server':   ('#a7f3d0', '#10b981', '#065f46'),
    'portcullis-codex/telemetry': ('#d1fae5', '#059669', '#064e3b'),
    'portcullis-codex/types':    ('#ecfdf5', '#34d399', '#065f46'),
    'portcullis_ui':             ('#fce7f3', '#db2777', '#831843'),  # pink
    'portcullis_ui/components':  ('#fbcfe8', '#ec4899', '#9d174d'),
    'portcullis_ui/routes':      ('#f9a8d4', '#db2777', '#831843'),
    'portcullis_ui/contexts':    ('#f472b6', '#be185d', '#831843'),
    'portcullis_ui/data':        ('#fda4af', '#f43f5e', '#881337'),
    'portcullis_ui/types':       ('#fecdd3', '#fb7185', '#9f1239'),
    'portcullis_ui/db':          ('#ffe4e6', '#f43f5e', '#881337'),
    'portcullis_ui/integrations': ('#fce7f3', '#ec4899', '#9d174d'),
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
            f'Package Dependency Graph: portcullis_ai monorepo @ HEAD\n'
            f'Packages: {graph.package_count}  |  DEPENDS_ON edges: {graph.package_edge_count}  |  Files: {len(all_file_to_pkg)}/{total_files}'
        ),
        'labelloc': 't',
        'labeljust': 'c',
        'pad': '0.5',
        'nodesep': '0.5',
        'ranksep': '0.8',
        'splines': 'true',
        'concentrate': 'false',
    },
)

# ── Cluster by parent package ──────────────────────────────────────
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

        for child_id in sorted(children_of.get(parent_id, [])):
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

    penwidth = str(max(1.0, coupling * 4))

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
output_path = os.path.join(_REPO_ROOT, 'package_graph')
dot.render(output_path, cleanup=True)
svg_file = output_path + '.svg'
print(f'\nSVG written to: {svg_file}')
print(f'  Packages: {graph.package_count}')
print(f'  Edges:    {graph.package_edge_count}')
print(f'  Files:    {len(all_file_to_pkg)}/{total_files}')
