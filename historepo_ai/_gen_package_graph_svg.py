#!/usr/bin/env python3
"""Generate an SVG visualization of the full-repo package dependency graph.

Auto-discovers all projects by scanning the repository root for language
markers (package.json for TypeScript, __init__.py / pyproject.toml for Python).
No hardcoded project list -- works on any repo layout.
"""
import sys, os, json

# Resolve paths relative to this script so it works from any working directory
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_SCRIPT_DIR)
sys.path.insert(0, os.path.join(_SCRIPT_DIR, 'src'))

from services.graph.dependency_graph import create_dependency_graph
from services.graph.package_discovery import (
    discover_packages_and_build_graph_data,
    discover_repo_source_files,
)
import graphviz

BT = chr(96)

# ── Auto-discover all source files from repo root ─────────────────
print(f'Scanning repo root: {_REPO_ROOT}')
file_entries, total_files = discover_repo_source_files(_REPO_ROOT)

# Group by project for reporting
projects_found = {}
for rel_path, language, project in file_entries:
    projects_found.setdefault(project, {'language': language, 'count': 0})
    projects_found[project]['count'] += 1

for proj, info in sorted(projects_found.items()):
    print(f'  {proj}: {info["count"]} {info["language"]} files')

# ── Build unified graph ───────────────────────────────────────────
graph = create_dependency_graph('HEAD')

for rel_path, language, project in file_entries:
    if language == 'python':
        # For Python, strip the project/src/ prefix to get module path
        # e.g. "historepo_ai/src/services/graph/foo.py" -> "services.graph.foo"
        parts = rel_path.split('/')
        # Find 'src' in path and use everything after it
        if 'src' in parts:
            src_idx = parts.index('src')
            mod_parts = parts[src_idx + 1:]
        else:
            mod_parts = parts
        mod_path = '/'.join(mod_parts).replace('/', '.').replace('.py', '')
        sym_id = f'scip-python python . 1.0.0 {BT}{mod_path}{BT}/'
        # file_path relative to the Python source root (for __init__.py discovery)
        file_path = '/'.join(mod_parts)
        graph.add_symbol(
            symbol_id=sym_id, name=mod_path.split('.')[-1],
            kind='module', file_path=file_path, module_path=mod_path, category='module',
        )
        # For __init__.py, also register the bare package name so that
        # "from services.graph import X" resolves (not just "services.graph.__init__")
        if mod_path.endswith('.__init__'):
            pkg_mod = mod_path[:-len('.__init__')]
            pkg_sym = f'scip-python python . 1.0.0 {BT}{pkg_mod}{BT}/'
            graph.add_symbol(
                symbol_id=pkg_sym, name=pkg_mod.split('.')[-1],
                kind='module', file_path=file_path, module_path=pkg_mod, category='module',
            )
    else:
        # TS: use repo-relative path as file_path for sub-package mapping
        mod_path = rel_path.replace('/', '.').replace('.ts', '').replace('.tsx', '')
        sym_id = f'scip-typescript npm {project} 1.0.0 {BT}{mod_path}{BT}/'
        graph.add_symbol(
            symbol_id=sym_id, name=mod_path.split('.')[-1],
            kind='module', file_path=rel_path, module_path=mod_path, category='module',
        )

# ── Auto-extract import edges from source files (tree-sitter) ─────
from services.graph.package_discovery import extract_import_module_paths


def _resolve_ts_import(importing_file: str, import_path: str) -> str:
    """Resolve a relative TS import to a repo-relative file path."""
    base_dir = os.path.dirname(importing_file)
    resolved = os.path.normpath(os.path.join(base_dir, import_path))
    # Strip .js/.jsx — TypeScript ESM emits .js in import specifiers
    # even though the source file is .ts
    for js_ext in ('.js', '.jsx'):
        if resolved.endswith(js_ext):
            resolved = resolved[:-len(js_ext)]
            break
    # Try common extensions
    for ext in ('.ts', '.tsx', '/index.ts', '/index.tsx'):
        candidate = resolved + ext
        if os.path.isfile(os.path.join(_REPO_ROOT, candidate)):
            return candidate
    return resolved + '.ts'  # Fallback


def _py_module_to_sym(mod: str) -> str:
    return f'scip-python python . 1.0.0 {BT}{mod}{BT}/'


import_edge_count = 0

for rel_path, language, project in file_entries:
    abs_path = os.path.join(_REPO_ROOT, rel_path)
    try:
        with open(abs_path, 'r', errors='ignore') as f:
            content = f.read()
    except (IOError, OSError):
        continue

    # Extract imports via tree-sitter AST parsing
    module_paths = extract_import_module_paths(content, language, rel_path)

    if language == 'python':
        parts = rel_path.split('/')
        if 'src' in parts:
            src_idx = parts.index('src')
            src_mod_parts = parts[src_idx + 1:]
        else:
            src_mod_parts = parts
        src_mod = '/'.join(src_mod_parts).replace('/', '.').replace('.py', '')
        src_sym = _py_module_to_sym(src_mod)

        for imported in module_paths:
            if not imported or imported.startswith('.'):
                continue  # Skip relative imports (intra-package)
            tgt_sym = _py_module_to_sym(imported)
            if graph.has_symbol(src_sym) and graph.has_symbol(tgt_sym) and src_sym != tgt_sym:
                graph.add_dependency(src_sym, tgt_sym, 'import', rel_path, 1)
                import_edge_count += 1
    else:
        src_mod = rel_path.replace('/', '.').replace('.ts', '').replace('.tsx', '')
        src_sym = f'scip-typescript npm {project} 1.0.0 {BT}{src_mod}{BT}/'

        for import_path in module_paths:
            if not import_path or not import_path.startswith('.'):
                continue  # Skip node_modules imports
            resolved = _resolve_ts_import(rel_path, import_path)
            tgt_mod = resolved.replace('/', '.').replace('.ts', '').replace('.tsx', '')
            tgt_sym = f'scip-typescript npm {project} 1.0.0 {BT}{tgt_mod}{BT}/'
            if graph.has_symbol(src_sym) and graph.has_symbol(tgt_sym) and src_sym != tgt_sym:
                graph.add_dependency(src_sym, tgt_sym, 'import', rel_path, 1)
                import_edge_count += 1

print(f'  Import edges extracted: {import_edge_count} (tree-sitter)')

# ── Run package discovery ─────────────────────────────────────────
# Python discovery needs the Python source root for __init__.py checks
py_projects = [p for p in projects_found if projects_found[p]['language'] == 'python']
ts_projects = [p for p in projects_found if projects_found[p]['language'] == 'typescript']

# Discover Python packages (file_paths are relative to the Python src root)
from services.graph.package_discovery import (
    PackageInfo, PackageGraphData, classify_domain,
    discover_python_packages, discover_typescript_packages,
    build_file_to_package_map, derive_cross_package_edges,
    detect_cross_project_boundaries,
)
from collections import defaultdict

all_packages = {}
all_file_to_pkg = {}

# Python projects: discover using __init__.py
for proj in py_projects:
    # Find the src dir for this project
    src_dir = None
    for sd in ('src', 'lib', 'app'):
        candidate = os.path.join(_REPO_ROOT, proj, sd)
        if os.path.isdir(candidate):
            src_dir = candidate
            break
    if not src_dir:
        src_dir = os.path.join(_REPO_ROOT, proj)

    # Get Python file paths relative to src
    py_file_paths = set()
    for rel_path, lang, p in file_entries:
        if p == proj and lang == 'python':
            parts = rel_path.split('/')
            if 'src' in parts:
                src_idx = parts.index('src')
                py_rel = '/'.join(parts[src_idx + 1:])
            else:
                py_rel = '/'.join(parts[1:])  # strip project dir
            py_file_paths.add(py_rel)

    py_packages = discover_python_packages(py_file_paths, src_dir)
    all_packages.update(py_packages)
    py_mapping = build_file_to_package_map(py_file_paths, py_packages, 'python')
    all_file_to_pkg.update(py_mapping)

# TypeScript projects: discover using package.json + directory sub-packages
for proj in ts_projects:
    proj_abs = os.path.join(_REPO_ROOT, proj)
    ts_file_paths = set()
    for rel_path, lang, p in file_entries:
        if p == proj and lang == 'typescript':
            ts_file_paths.add(rel_path)

    ts_packages = discover_typescript_packages(ts_file_paths, _REPO_ROOT)
    all_packages.update(ts_packages)
    ts_mapping = build_file_to_package_map(ts_file_paths, ts_packages, 'typescript')
    all_file_to_pkg.update(ts_mapping)

# Derive cross-package edges (import-level)
all_cross_edges = derive_cross_package_edges(graph, all_file_to_pkg)

# Ensure each project has a top-level package node for cross-project edges
project_names = set(projects_found.keys())
for proj_name in project_names:
    # Check if this project dir already maps to a package
    has_pkg = False
    for pkg_id, pkg_info in all_packages.items():
        top_dir = pkg_info.package_path.split('/')[0] if '/' in pkg_info.package_path else pkg_info.package_path
        if top_dir == proj_name and pkg_info.parent_package_id is None:
            has_pkg = True
            break
    if not has_pkg:
        # Create a synthetic project-level package
        # (e.g., for historepo_ai whose packages are "server", "services", etc.)
        all_packages[proj_name] = PackageInfo(
            package_id=proj_name,
            package_path=proj_name,
            language=projects_found[proj_name]['language'],
            domain='source',
            parent_package_id=None,
        )
        # Set existing top-level packages as children of this project package
        for pkg_id in list(all_packages.keys()):
            pkg_info = all_packages[pkg_id]
            if pkg_info.parent_package_id is None and pkg_id != proj_name:
                # Check if this package belongs to this project by file mapping
                for fp, mapped_pkg in all_file_to_pkg.items():
                    if mapped_pkg == pkg_id:
                        # This file is in this project
                        file_proj = None
                        for rp, lang, p in file_entries:
                            if rp == fp or fp in rp:
                                file_proj = p
                                break
                        if file_proj == proj_name:
                            all_packages[pkg_id] = PackageInfo(
                                package_id=pkg_id,
                                package_path=pkg_info.package_path,
                                language=pkg_info.language,
                                domain=pkg_info.domain,
                                parent_package_id=proj_name,
                            )
                            break

# Detect cross-project runtime boundaries
cross_project_edges = detect_cross_project_boundaries(
    _REPO_ROOT, file_entries, project_names, all_packages,
)
# Merge cross-project edges into cross-package edges
for key, data in cross_project_edges.items():
    if key in all_cross_edges:
        # Merge edge type counts
        existing = all_cross_edges[key]
        for edge_type, count in data['edge_types_aggregated'].items():
            existing['edge_types_aggregated'][edge_type] = \
                existing['edge_types_aggregated'].get(edge_type, 0) + count
        existing['cross_boundary_edge_count'] += data['cross_boundary_edge_count']
        existing['coupling_strength'] = min(1.0, existing['cross_boundary_edge_count'] / 10)
    else:
        all_cross_edges[key] = data

cross_proj_count = len(cross_project_edges)
print(f'  Cross-project boundaries detected: {cross_proj_count}')
for (src, tgt), data in sorted(cross_project_edges.items()):
    print(f'    {src} --> {tgt} ({data["cross_boundary_edge_count"]} refs)')

# Build containment
all_containment = defaultdict(set)
for symbol_id, data in graph.iter_symbols():
    fp = data.get('file_path', '')
    pkg_id = all_file_to_pkg.get(fp)
    if pkg_id:
        all_containment[pkg_id].add(symbol_id)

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

# ── Color scheme (auto-assigned) ──────────────────────────────────
# Pre-defined palette entries; unrecognized packages get auto-assigned
_COLOR_POOL = [
    ('#dbeafe', '#2563eb', '#1e3a8a'),  # blue
    ('#d1fae5', '#059669', '#064e3b'),  # emerald
    ('#fce7f3', '#db2777', '#831843'),  # pink
    ('#fef3c7', '#d97706', '#92400e'),  # amber
    ('#ede9fe', '#8b5cf6', '#5b21b6'),  # violet
    ('#e0e7ff', '#6366f1', '#3730a3'),  # indigo
    ('#cffafe', '#06b6d4', '#0e7490'),  # cyan
    ('#fee2e2', '#ef4444', '#991b1b'),  # red
    ('#dcfce7', '#22c55e', '#166534'),  # green
    ('#fef9c3', '#eab308', '#854d0e'),  # yellow
    ('#ccfbf1', '#14b8a6', '#115e59'),  # teal
    ('#f3f4f6', '#6b7280', '#374151'),  # gray
    ('#fff7ed', '#f97316', '#9a3412'),  # orange
    ('#f5f3ff', '#a78bfa', '#6d28d9'),  # purple
    ('#faf5ff', '#c084fc', '#7e22ce'),  # purple-light
    ('#f0f9ff', '#38bdf8', '#0369a1'),  # sky
    ('#f8fafc', '#94a3b8', '#475569'),  # slate
    ('#fda4af', '#f43f5e', '#881337'),  # rose
]

DEFAULT_COLOR = ('#f1f5f9', '#64748b', '#334155')
_auto_color_idx = 0
_pkg_color_cache = {}


def get_colors(pkg_id):
    global _auto_color_idx
    if pkg_id in _pkg_color_cache:
        return _pkg_color_cache[pkg_id]
    # Assign color: top-level packages get distinct colors,
    # children inherit a lighter variant from parent
    base = pkg_id.split('/')[0].split('.')[0] if '/' in pkg_id or '.' in pkg_id else pkg_id
    if base not in _pkg_color_cache:
        color = _COLOR_POOL[_auto_color_idx % len(_COLOR_POOL)]
        _auto_color_idx += 1
        _pkg_color_cache[base] = color
    _pkg_color_cache[pkg_id] = _pkg_color_cache[base]
    return _pkg_color_cache[pkg_id]


# ── Build Graphviz ─────────────────────────────────────────────────
mapped_count = len(all_file_to_pkg)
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
            f'Package Dependency Graph: {os.path.basename(_REPO_ROOT)} @ HEAD\n'
            f'Packages: {graph.package_count}  |  DEPENDS_ON edges: {graph.package_edge_count}  |  Files: {mapped_count}/{total_files}'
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
        pdata = packages[parent_id]
        sym_count = pdata['symbol_count']
        c.node(
            parent_id,
            label=f'{parent_id}\n{sym_count} files',
            shape='box', style='rounded,filled',
            fillcolor=fill, color=border, fontcolor=text_color,
            fontname='Helvetica,sans-Serif', fontsize='10', penwidth='2',
        )
        clustered.add(parent_id)

        for child_id in sorted(children_of.get(parent_id, [])):
            cfill, cborder, ctext = get_colors(child_id)
            cdata = packages[child_id]
            c_count = cdata['symbol_count']
            c.node(
                child_id,
                label=f'{child_id}\n{c_count} files',
                shape='box', style='rounded,filled',
                fillcolor=cfill, color=cborder, fontcolor=ctext,
                fontname='Helvetica,sans-Serif', fontsize='9', penwidth='1.5',
            )
            clustered.add(child_id)

            for gc_id in sorted(children_of.get(child_id, [])):
                gcfill, gcborder, gctext = get_colors(gc_id)
                gcdata = packages[gc_id]
                gc_count = gcdata['symbol_count']
                c.node(
                    gc_id,
                    label=f'{gc_id}\n{gc_count} files',
                    shape='box', style='rounded,filled',
                    fillcolor=gcfill, color=gcborder, fontcolor=gctext,
                    fontname='Helvetica,sans-Serif', fontsize='8', penwidth='1',
                )
                clustered.add(gc_id)

# Standalone top-level packages
for pkg_id in top_level:
    if pkg_id in clustered:
        continue
    fill, border, text_color = get_colors(pkg_id)
    pdata = packages[pkg_id]
    sym_count = pdata['symbol_count']
    dot.node(
        pkg_id,
        label=f'{pkg_id}\n{sym_count} files',
        shape='box', style='rounded,filled',
        fillcolor=fill, color=border, fontcolor=text_color,
        fontname='Helvetica,sans-Serif', fontsize='10', penwidth='2',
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
        label=label, color=color, fontcolor=color,
        fontname='Helvetica,sans-Serif', fontsize='8',
        penwidth=penwidth, arrowsize='0.7',
    )

# ── Render ─────────────────────────────────────────────────────────
output_path = os.path.join(_REPO_ROOT, 'package_graph')
dot.render(output_path, cleanup=True)
svg_file = output_path + '.svg'
print(f'\nSVG written to: {svg_file}')
print(f'  Packages: {graph.package_count}')
print(f'  Edges:    {graph.package_edge_count}')
print(f'  Files:    {mapped_count}/{total_files}')
