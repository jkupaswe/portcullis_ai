#!/usr/bin/env python3
"""Generate a Mermaid diagram of the full-repo package dependency graph.

Mirrors _gen_package_graph_svg.py but outputs Mermaid syntax instead of
Graphviz SVG. Auto-discovers all projects by scanning the repository root
for language markers (package.json for TypeScript, __init__.py / pyproject.toml
for Python). No hardcoded project list -- works on any repo layout.

Usage:
    python _gen_package_graph_mermaid.py
"""
import sys, os, re, json

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_SCRIPT_DIR)
sys.path.insert(0, os.path.join(_SCRIPT_DIR, 'src'))

from services.graph.dependency_graph import create_dependency_graph
from services.graph.package_discovery import (
    discover_packages_and_build_graph_data,
    discover_repo_source_files,
    PackageInfo, PackageGraphData, classify_domain,
    discover_python_packages, discover_typescript_packages,
    build_file_to_package_map, derive_cross_package_edges,
    detect_cross_project_boundaries,
    extract_import_module_paths,
)
from collections import defaultdict

BT = chr(96)


def sanitize_id(s: str) -> str:
    """Convert arbitrary string to a valid Mermaid node ID."""
    return re.sub(r'[^a-zA-Z0-9_]', '_', s)


def escape_label(s: str) -> str:
    """Escape label text for Mermaid (inside quotes)."""
    return s.replace('"', "'").replace('<', '&lt;').replace('>', '&gt;')


def _resolve_ts_import(importing_file: str, import_path: str) -> str:
    """Resolve a relative TS import to a repo-relative file path."""
    base_dir = os.path.dirname(importing_file)
    resolved = os.path.normpath(os.path.join(base_dir, import_path))
    for js_ext in ('.js', '.jsx'):
        if resolved.endswith(js_ext):
            resolved = resolved[:-len(js_ext)]
            break
    for ext in ('.ts', '.tsx', '/index.ts', '/index.tsx'):
        candidate = resolved + ext
        if os.path.isfile(os.path.join(_REPO_ROOT, candidate)):
            return candidate
    return resolved + '.ts'


def _py_module_to_sym(mod: str) -> str:
    return f'scip-python python . 1.0.0 {BT}{mod}{BT}/'


def main():
    # ── Auto-discover all source files from repo root ─────────────
    print(f'Scanning repo root: {_REPO_ROOT}')
    file_entries, total_files = discover_repo_source_files(_REPO_ROOT)

    projects_found = {}
    for rel_path, language, project in file_entries:
        projects_found.setdefault(project, {'language': language, 'count': 0})
        projects_found[project]['count'] += 1

    for proj, info in sorted(projects_found.items()):
        print(f'  {proj}: {info["count"]} {info["language"]} files')

    # ── Build unified graph ───────────────────────────────────────
    graph = create_dependency_graph('HEAD')

    for rel_path, language, project in file_entries:
        if language == 'python':
            parts = rel_path.split('/')
            if 'src' in parts:
                src_idx = parts.index('src')
                mod_parts = parts[src_idx + 1:]
            else:
                mod_parts = parts
            mod_path = '/'.join(mod_parts).replace('/', '.').replace('.py', '')
            sym_id = f'scip-python python . 1.0.0 {BT}{mod_path}{BT}/'
            file_path = '/'.join(mod_parts)
            graph.add_symbol(
                symbol_id=sym_id, name=mod_path.split('.')[-1],
                kind='module', file_path=file_path, module_path=mod_path, category='module',
            )
            if mod_path.endswith('.__init__'):
                pkg_mod = mod_path[:-len('.__init__')]
                pkg_sym = f'scip-python python . 1.0.0 {BT}{pkg_mod}{BT}/'
                graph.add_symbol(
                    symbol_id=pkg_sym, name=pkg_mod.split('.')[-1],
                    kind='module', file_path=file_path, module_path=pkg_mod, category='module',
                )
        else:
            mod_path = rel_path.replace('/', '.').replace('.ts', '').replace('.tsx', '')
            sym_id = f'scip-typescript npm {project} 1.0.0 {BT}{mod_path}{BT}/'
            graph.add_symbol(
                symbol_id=sym_id, name=mod_path.split('.')[-1],
                kind='module', file_path=rel_path, module_path=mod_path, category='module',
            )

    # ── Auto-extract import edges ─────────────────────────────────
    import_edge_count = 0
    for rel_path, language, project in file_entries:
        abs_path = os.path.join(_REPO_ROOT, rel_path)
        try:
            with open(abs_path, 'r', errors='ignore') as f:
                content = f.read()
        except (IOError, OSError):
            continue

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
                    continue
                tgt_sym = _py_module_to_sym(imported)
                if graph.has_symbol(src_sym) and graph.has_symbol(tgt_sym) and src_sym != tgt_sym:
                    graph.add_dependency(src_sym, tgt_sym, 'import', rel_path, 1)
                    import_edge_count += 1
        else:
            src_mod = rel_path.replace('/', '.').replace('.ts', '').replace('.tsx', '')
            src_sym = f'scip-typescript npm {project} 1.0.0 {BT}{src_mod}{BT}/'

            for import_path in module_paths:
                if not import_path or not import_path.startswith('.'):
                    continue
                resolved = _resolve_ts_import(rel_path, import_path)
                tgt_mod = resolved.replace('/', '.').replace('.ts', '').replace('.tsx', '')
                tgt_sym = f'scip-typescript npm {project} 1.0.0 {BT}{tgt_mod}{BT}/'
                if graph.has_symbol(src_sym) and graph.has_symbol(tgt_sym) and src_sym != tgt_sym:
                    graph.add_dependency(src_sym, tgt_sym, 'import', rel_path, 1)
                    import_edge_count += 1

    print(f'  Import edges extracted: {import_edge_count} (tree-sitter)')

    # ── Run package discovery ─────────────────────────────────────
    py_projects = [p for p in projects_found if projects_found[p]['language'] == 'python']
    ts_projects = [p for p in projects_found if projects_found[p]['language'] == 'typescript']

    all_packages = {}
    all_file_to_pkg = {}

    for proj in py_projects:
        src_dir = None
        for sd in ('src', 'lib', 'app'):
            candidate = os.path.join(_REPO_ROOT, proj, sd)
            if os.path.isdir(candidate):
                src_dir = candidate
                break
        if not src_dir:
            src_dir = os.path.join(_REPO_ROOT, proj)

        py_file_paths = set()
        for rel_path, lang, p in file_entries:
            if p == proj and lang == 'python':
                parts = rel_path.split('/')
                if 'src' in parts:
                    src_idx = parts.index('src')
                    py_rel = '/'.join(parts[src_idx + 1:])
                else:
                    py_rel = '/'.join(parts[1:])
                py_file_paths.add(py_rel)

        py_packages = discover_python_packages(py_file_paths, src_dir)
        all_packages.update(py_packages)
        py_mapping = build_file_to_package_map(py_file_paths, py_packages, 'python')
        all_file_to_pkg.update(py_mapping)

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

    all_cross_edges = derive_cross_package_edges(graph, all_file_to_pkg)

    project_names = set(projects_found.keys())
    for proj_name in project_names:
        has_pkg = False
        for pkg_id, pkg_info in all_packages.items():
            top_dir = pkg_info.package_path.split('/')[0] if '/' in pkg_info.package_path else pkg_info.package_path
            if top_dir == proj_name and pkg_info.parent_package_id is None:
                has_pkg = True
                break
        if not has_pkg:
            all_packages[proj_name] = PackageInfo(
                package_id=proj_name,
                package_path=proj_name,
                language=projects_found[proj_name]['language'],
                domain='source',
                parent_package_id=None,
            )
            for pkg_id in list(all_packages.keys()):
                pkg_info = all_packages[pkg_id]
                if pkg_info.parent_package_id is None and pkg_id != proj_name:
                    for fp, mapped_pkg in all_file_to_pkg.items():
                        if mapped_pkg == pkg_id:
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

    cross_project_edges = detect_cross_project_boundaries(
        _REPO_ROOT, file_entries, project_names, all_packages,
    )
    for key, data in cross_project_edges.items():
        if key in all_cross_edges:
            existing = all_cross_edges[key]
            for edge_type, count in data['edge_types_aggregated'].items():
                existing['edge_types_aggregated'][edge_type] = \
                    existing['edge_types_aggregated'].get(edge_type, 0) + count
            existing['cross_boundary_edge_count'] += data['cross_boundary_edge_count']
            existing['coupling_strength'] = min(1.0, existing['cross_boundary_edge_count'] / 10)
        else:
            all_cross_edges[key] = data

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

    # ── Collect graph data ─────────────────────────────────────────
    packages = {}
    for pkg_id, data in graph.iter_packages():
        packages[pkg_id] = data

    edges = []
    for src, tgt, data in graph.iter_package_dependencies():
        edges.append((src, tgt, data))

    children_of = {}
    top_level = []
    for pkg_id, data in sorted(packages.items()):
        parent = data.get('parent_package_id')
        if parent:
            children_of.setdefault(parent, []).append(pkg_id)
        else:
            top_level.append(pkg_id)

    mapped_count = len(all_file_to_pkg)

    # ── Render Mermaid ─────────────────────────────────────────────
    _render_mermaid(
        packages, edges, children_of, top_level,
        total_files, mapped_count, graph,
    )


def _render_mermaid(packages, edges, children_of, top_level,
                    total_files, mapped_count, graph):
    """Render the package dependency graph as a Mermaid flowchart."""
    lines = []
    lines.append('flowchart TD')
    lines.append('')

    # Title as a comment
    lines.append(f'    %% Package Dependency Graph: {os.path.basename(_REPO_ROOT)} @ HEAD')
    lines.append(f'    %% Packages: {graph.package_count}  |  DEPENDS_ON edges: {graph.package_edge_count}  |  Files: {mapped_count}/{total_files}')
    lines.append('')

    # Style definitions for packages
    _COLOR_POOL = [
        ('#dbeafe', '#2563eb', '#1e3a8a'),
        ('#d1fae5', '#059669', '#064e3b'),
        ('#fce7f3', '#db2777', '#831843'),
        ('#fef3c7', '#d97706', '#92400e'),
        ('#ede9fe', '#8b5cf6', '#5b21b6'),
        ('#e0e7ff', '#6366f1', '#3730a3'),
        ('#cffafe', '#06b6d4', '#0e7490'),
        ('#fee2e2', '#ef4444', '#991b1b'),
        ('#dcfce7', '#22c55e', '#166534'),
        ('#fef9c3', '#eab308', '#854d0e'),
        ('#ccfbf1', '#14b8a6', '#115e59'),
        ('#f3f4f6', '#6b7280', '#374151'),
        ('#fff7ed', '#f97316', '#9a3412'),
        ('#f5f3ff', '#a78bfa', '#6d28d9'),
    ]

    # Assign colors to top-level packages
    color_idx = 0
    pkg_styles = {}
    for pkg_id in top_level:
        fill, border, text = _COLOR_POOL[color_idx % len(_COLOR_POOL)]
        style_name = f'style_{sanitize_id(pkg_id)}'
        pkg_styles[pkg_id] = (style_name, fill, border, text)
        # Children inherit parent color
        for child_id in children_of.get(pkg_id, []):
            pkg_styles[child_id] = (f'style_{sanitize_id(child_id)}', fill, border, text)
            for gc_id in children_of.get(child_id, []):
                pkg_styles[gc_id] = (f'style_{sanitize_id(gc_id)}', fill, border, text)
        color_idx += 1

    # Track which packages are rendered in subgraphs
    clustered = set()

    # Render parent packages as subgraphs with children inside
    for parent_id in sorted(children_of.keys()):
        if parent_id not in packages:
            continue

        p_nid = sanitize_id(parent_id)
        pdata = packages[parent_id]
        sym_count = pdata['symbol_count']

        lines.append(f'    subgraph sg_{p_nid} ["{escape_label(parent_id)}"]')

        # Parent node inside its own subgraph
        lines.append(f'        {p_nid}["{escape_label(parent_id)}<br/>{sym_count} files"]')
        clustered.add(parent_id)

        for child_id in sorted(children_of.get(parent_id, [])):
            c_nid = sanitize_id(child_id)
            cdata = packages[child_id]
            c_count = cdata['symbol_count']
            lines.append(f'        {c_nid}["{escape_label(child_id)}<br/>{c_count} files"]')
            clustered.add(child_id)

            for gc_id in sorted(children_of.get(child_id, [])):
                gc_nid = sanitize_id(gc_id)
                gcdata = packages[gc_id]
                gc_count = gcdata['symbol_count']
                lines.append(f'        {gc_nid}["{escape_label(gc_id)}<br/>{gc_count} files"]')
                clustered.add(gc_id)

        lines.append('    end')
        lines.append('')

    # Standalone top-level packages (not parents of anything)
    for pkg_id in top_level:
        if pkg_id in clustered:
            continue
        p_nid = sanitize_id(pkg_id)
        pdata = packages[pkg_id]
        sym_count = pdata['symbol_count']
        lines.append(f'    {p_nid}["{escape_label(pkg_id)}<br/>{sym_count} files"]')

    lines.append('')

    # ── Edges ──────────────────────────────────────────────────────
    edge_idx = 0
    edge_styles = []

    for src, tgt, data in edges:
        src_nid = sanitize_id(src)
        tgt_nid = sanitize_id(tgt)
        count = data.get('cross_boundary_edge_count', 0)
        coupling = data.get('coupling_strength', 0.0)
        types = data.get('edge_types_aggregated', {})
        has_inh = data.get('has_inheritance', False)

        types_str = ', '.join(f'{k}:{v}' for k, v in types.items())
        label = f"{count} ({types_str})"

        # Determine edge style
        if has_inh:
            color = '#dc2626'
        elif coupling >= 0.4:
            color = '#1e40af'
        elif coupling >= 0.2:
            color = '#3b82f6'
        else:
            color = '#94a3b8'

        pw = max(1, int(coupling * 4))

        lines.append(f'    {src_nid} -->|"{escape_label(label)}"| {tgt_nid}')
        edge_styles.append(f'    linkStyle {edge_idx} stroke:{color},stroke-width:{pw}px')
        edge_idx += 1

    lines.append('')

    # ── Node styles ────────────────────────────────────────────────
    for pkg_id, (style_name, fill, border, text) in pkg_styles.items():
        nid = sanitize_id(pkg_id)
        lines.append(f'    style {nid} fill:{fill},stroke:{border},color:{text}')

    lines.append('')

    # ── Edge styles ────────────────────────────────────────────────
    for style_line in edge_styles:
        lines.append(style_line)

    mermaid_content = '\n'.join(lines)

    output_path = os.path.join(_REPO_ROOT, 'package_graph.mmd')
    with open(output_path, 'w') as f:
        f.write(mermaid_content)

    print(f'\nMermaid diagram written to: {output_path}')
    print(f'  Packages: {graph.package_count}')
    print(f'  Edges:    {graph.package_edge_count}')
    print(f'  Files:    {mapped_count}/{total_files}')


if __name__ == '__main__':
    main()
