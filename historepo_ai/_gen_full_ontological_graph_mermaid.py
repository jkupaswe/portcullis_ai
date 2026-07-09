#!/usr/bin/env python3
"""Generate a Mermaid diagram of the full-directory ontological relationship graph.

Mirrors _gen_full_ontological_graph.py but outputs Mermaid syntax instead of
Graphviz SVG. Uses the same SCIP-primary architecture for symbol definitions
and references, with SymbolTableExtractor for per-file import bindings and
tree-sitter for edge type classification.

Resolution pipeline (same as _gen_full_ontological_graph.py):
  Phase 1: SCIP index -> definitions (ROLE_DEFINITION occurrences)
  Phase 2: SymbolTableExtractor -> per-file import binding tables
  Phase 3: Module symbol index (source-root-normalized, barrel-aware)
  Phase 4: Reference resolution (SCIP ID -> binding table -> skip)
  Phase 5: Mermaid rendering (replaces SVG rendering)

Usage:
    python _gen_full_ontological_graph_mermaid.py [--dry-run] [--force-reindex]
"""
import sys, os, re, time, argparse
from collections import defaultdict
from typing import Dict, List, Tuple, Set, Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_SCRIPT_DIR)
sys.path.insert(0, os.path.join(_SCRIPT_DIR, 'src'))

from models.edge_types import EdgeType

# Import shared data-gathering infrastructure from the SVG generator
from _gen_full_ontological_graph import (
    SRC_ROOT,
    ResolutionStats,
    generate_scip_index,
    extract_definitions_from_scip,
    build_binding_tables,
    detect_source_roots,
    build_module_symbol_index,
    build_edges,
    extract_import_edges_from_bindings,
    discover_files,
    discover_package_hierarchy,
    get_package_for_file,
    extract_display_definitions,
    resolve_binding_to_definition,
)
from services.graph.package_discovery import PackageInfo


def sanitize_id(s: str) -> str:
    """Convert arbitrary string to a valid Mermaid node ID."""
    return re.sub(r'[^a-zA-Z0-9_]', '_', s)


def escape_label(s: str) -> str:
    """Escape label text for Mermaid (inside quotes)."""
    return s.replace('"', '#quot;').replace('<', '&lt;').replace('>', '&gt;')


# ── Edge type abbreviations ──────────────────────────────────────
EDGE_ABBREV = {
    'call': 'C', 'instantiation': 'I', 'inheritance': 'Inh',
    'import': 'Imp', 'type_reference': 'TR', 'parameter_type': 'PT',
    'return_type': 'RT', 'attribute_access': 'AA', 'assignment': 'As',
    'argument': 'Ar', 'reference': 'Ref', 'implementation': 'Im',
    'unknown': '?',
}

# ── Edge type colors (for linkStyle) ─────────────────────────────
EDGE_COLORS = {
    EdgeType.CALL:             '#2563eb',
    EdgeType.INSTANTIATION:    '#7c3aed',
    EdgeType.INHERITANCE:      '#dc2626',
    EdgeType.IMPORT:           '#6b7280',
    EdgeType.TYPE_REFERENCE:   '#059669',
    EdgeType.PARAMETER_TYPE:   '#0891b2',
    EdgeType.RETURN_TYPE:      '#0d9488',
    EdgeType.ATTRIBUTE_ACCESS: '#d97706',
    EdgeType.ASSIGNMENT:       '#9333ea',
    EdgeType.ARGUMENT:         '#ea580c',
    EdgeType.REFERENCE:        '#94a3b8',
    EdgeType.IMPLEMENTATION:   '#e11d48',
    EdgeType.UNKNOWN:          '#cbd5e1',
}

# ── Package cluster colour palette ───────────────────────────────
PACKAGE_COLORS = [
    ('#dbeafe', '#2563eb', '#1e3a8a'),
    ('#fef9c3', '#eab308', '#854d0e'),
    ('#ede9fe', '#8b5cf6', '#5b21b6'),
    ('#ccfbf1', '#14b8a6', '#115e59'),
    ('#fce7f3', '#db2777', '#831843'),
    ('#f3e8ff', '#a855f7', '#7e22ce'),
    ('#dcfce7', '#22c55e', '#166534'),
    ('#fef3c7', '#d97706', '#92400e'),
    ('#e0e7ff', '#6366f1', '#3730a3'),
    ('#fff7ed', '#ea580c', '#9a3412'),
    ('#f0fdf4', '#16a34a', '#14532d'),
    ('#fdf2f8', '#ec4899', '#9d174d'),
    ('#f0f9ff', '#0284c7', '#075985'),
    ('#fafaf9', '#78716c', '#44403c'),
    ('#f5f3ff', '#7c3aed', '#4c1d95'),
    ('#ecfdf5', '#059669', '#064e3b'),
    ('#cffafe', '#06b6d4', '#0e7490'),
    ('#fee2e2', '#ef4444', '#991b1b'),
]


# ── Mermaid rendering ────────────────────────────────────────────
def _render_mermaid(
    all_files: List[str],
    all_display_defs: Dict[str, List[Dict[str, Any]]],
    all_content: Dict[str, str],
    cross_file_edges: Dict[Tuple[str, str], Dict[str, int]],
    edge_type_counts: Dict[str, int],
    pkg_info: Dict[str, PackageInfo],
    file_to_pkg: Dict[str, str],
    total_refs: int,
    total_defs: int,
):
    total_cross = sum(
        sum(v for v in et.values())
        for et in cross_file_edges.values()
    )

    lines = []
    lines.append('flowchart LR')
    lines.append('')

    # Title as comment
    lines.append(f'    %% Portcullis AI - Full Ontological Relationship Graph (historepo_ai/src)')
    lines.append(f'    %% {len(all_files)} files | {total_defs} SCIP definitions | {total_refs} references | {total_cross} cross-file edges | {len(edge_type_counts)} edge types | {len(pkg_info)} packages')
    lines.append('')

    # ── Group files by package ────────────────────────────────────
    files_by_pkg: Dict[str, List[str]] = defaultdict(list)
    for fp in all_files:
        pkg = get_package_for_file(fp, file_to_pkg)
        files_by_pkg[pkg].append(fp)

    # Build package hierarchy
    children_of: Dict[str, List[str]] = defaultdict(list)
    for pkg_id, info in pkg_info.items():
        if info.parent_package_id is not None:
            children_of[info.parent_package_id].append(pkg_id)
    for k in children_of:
        children_of[k].sort()

    top_pkgs = sorted(
        [pid for pid, info in pkg_info.items() if info.parent_package_id is None]
    )

    # Assign colors
    pkg_color_map: Dict[str, Tuple[str, str, str]] = {}
    for i, pkg in enumerate(top_pkgs):
        color = PACKAGE_COLORS[i % len(PACKAGE_COLORS)]
        pkg_color_map[pkg] = color
        for child in children_of.get(pkg, []):
            pkg_color_map[child] = color
            for grandchild in children_of.get(child, []):
                pkg_color_map[grandchild] = color

    def file_node_id(fp: str) -> str:
        return sanitize_id(fp)

    def _build_file_node_label(fp: str) -> str:
        fname = os.path.basename(fp)
        defs = all_display_defs.get(fp, [])
        lines_count = len(all_content.get(fp, '').split('\n'))
        classes = [d for d in defs if d['kind'] == 'class']
        standalone_funcs = [d for d in defs if d['kind'] == 'function' and not d.get('parent')]

        label_parts = [fname, f'{len(defs)} defs | {lines_count} LOC']

        if classes:
            shown = [d['name'] for d in classes[:4]]
            cls_str = ', '.join(shown)
            if len(classes) > 4:
                cls_str += f', +{len(classes) - 4}'
            label_parts.append(f'C: {cls_str}')

        if standalone_funcs:
            shown = [f['name'] for f in standalone_funcs[:3]]
            fn_str = ', '.join(f'{n}()' for n in shown)
            if len(standalone_funcs) > 3:
                fn_str += f', +{len(standalone_funcs) - 3}'
            label_parts.append(f'F: {fn_str}')

        for d in classes:
            if d.get('bases'):
                label_parts.append(f'{d["name"]} extends {", ".join(d["bases"])}')

        return '<br/>'.join(label_parts)

    def _pkg_stats(pkg_id: str) -> Tuple[int, int]:
        files = files_by_pkg.get(pkg_id, [])
        n_files = len(files)
        n_defs = sum(len(all_display_defs.get(fp, [])) for fp in files)
        for child in children_of.get(pkg_id, []):
            cf, cd = _pkg_stats(child)
            n_files += cf
            n_defs += cd
        return n_files, n_defs

    rendered_pkgs: Set[str] = set()

    def _render_package(indent: int, pkg_id: str, depth: int = 0):
        if pkg_id in rendered_pkgs:
            return
        rendered_pkgs.add(pkg_id)

        nf, nd = _pkg_stats(pkg_id)
        child_pkgs = children_of.get(pkg_id, [])
        prefix = ' ' * indent

        sg_id = sanitize_id(pkg_id)
        lines.append(f'{prefix}subgraph sg_{sg_id} ["{escape_label(pkg_id)} ({nf} files, {nd} defs)"]')

        # Render file nodes in this package
        for fp in files_by_pkg.get(pkg_id, []):
            nid = file_node_id(fp)
            label = _build_file_node_label(fp)
            lines.append(f'{prefix}    {nid}["{escape_label(label)}"]')

        # Recurse into child packages
        for child_id in child_pkgs:
            _render_package(indent + 4, child_id, depth + 1)

        lines.append(f'{prefix}end')
        lines.append('')

    for pkg_id in top_pkgs:
        _render_package(4, pkg_id)

    # Handle orphan files
    orphan_files = []
    for fp in all_files:
        pkg = get_package_for_file(fp, file_to_pkg)
        if pkg not in rendered_pkgs and pkg not in pkg_info:
            orphan_files.append(fp)

    if orphan_files:
        lines.append(f'    subgraph sg_root ["root ({len(orphan_files)} files)"]')
        for fp in orphan_files:
            nid = file_node_id(fp)
            label = _build_file_node_label(fp)
            lines.append(f'        {nid}["{escape_label(label)}"]')
        lines.append('    end')
        lines.append('')

    # ── Render cross-file edges ───────────────────────────────────
    edge_idx = 0
    edge_styles = []

    rendered_edges: Set[Tuple[str, str]] = set()

    for (src, tgt), et_counts in sorted(
        cross_file_edges.items(),
        key=lambda x: -sum(x[1].values())
    ):
        total_weight = sum(et_counts.values())
        if total_weight < 2:
            continue

        src_nid = file_node_id(src)
        tgt_nid = file_node_id(tgt)
        if src_nid == tgt_nid:
            continue

        edge_key = (src_nid, tgt_nid)
        if edge_key in rendered_edges:
            continue
        rendered_edges.add(edge_key)

        dominant_et = max(et_counts, key=et_counts.get)
        color = EDGE_COLORS.get(dominant_et, '#94a3b8')

        # Build edge label with type breakdown
        type_parts = []
        for et, count in sorted(et_counts.items(), key=lambda x: -x[1]):
            abbrev = EDGE_ABBREV.get(et, et[:3])
            type_parts.append(f'{abbrev}:{count}')
        label = f'{total_weight} [{", ".join(type_parts)}]'

        # Choose edge style based on weight and cross-package status
        src_pkg = get_package_for_file(src, file_to_pkg)
        tgt_pkg = get_package_for_file(tgt, file_to_pkg)
        is_cross_pkg = src_pkg != tgt_pkg

        if total_weight >= 10:
            lines.append(f'    {src_nid} ==>|"{escape_label(label)}"| {tgt_nid}')
            pw = 3
        elif total_weight >= 5:
            lines.append(f'    {src_nid} -->|"{escape_label(label)}"| {tgt_nid}')
            pw = 2
        else:
            lines.append(f'    {src_nid} -->|"{escape_label(label)}"| {tgt_nid}')
            pw = 1

        edge_styles.append(f'    linkStyle {edge_idx} stroke:{color},stroke-width:{pw}px')
        edge_idx += 1

    lines.append('')

    # ── Node styles ────────────────────────────────────────────────
    for fp in all_files:
        nid = file_node_id(fp)
        defs = all_display_defs.get(fp, [])
        classes = [d for d in defs if d['kind'] == 'class']

        pkg = get_package_for_file(fp, file_to_pkg)
        color = pkg_color_map.get(pkg, PACKAGE_COLORS[0])

        if classes:
            fill, border, text = '#dbeafe', '#2563eb', '#1e3a8a'
        else:
            fill, border, text = '#dcfce7', '#22c55e', '#166534'

        lines.append(f'    style {nid} fill:{fill},stroke:{border},color:{text}')

    lines.append('')

    # ── Edge styles ────────────────────────────────────────────────
    for style_line in edge_styles:
        lines.append(style_line)

    mermaid_content = '\n'.join(lines)

    output_path = os.path.join(_REPO_ROOT, 'full_ontological_graph.mmd')
    with open(output_path, 'w') as f:
        f.write(mermaid_content)

    print(f'\n{"=" * 120}')
    print(f' Mermaid diagram written to: {output_path}')
    size = os.path.getsize(output_path)
    print(f' Size: {size / 1024:.1f} KB')
    print(f'{"=" * 120}')


# ── Main ─────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description='Generate SCIP-primary ontological graph as Mermaid')
    parser.add_argument('--dry-run', action='store_true',
                        help='Stop after Phase 3 (binding tables + module index)')
    parser.add_argument('--force-reindex', action='store_true',
                        help='Ignore cached SCIP index and regenerate')
    args = parser.parse_args()

    print('=' * 120)
    print(' FULL ONTOLOGICAL GRAPH GENERATOR (MERMAID) - SCIP-Primary Architecture')
    print('=' * 120)
    print()

    # ── Phase 0: Discover files and packages ──────────────────────
    t0 = time.time()
    all_files = discover_files(SRC_ROOT)
    print(f'  Discovered {len(all_files)} Python files in {time.time()-t0:.2f}s')

    t1 = time.time()
    pkg_info, file_to_pkg = discover_package_hierarchy(all_files)
    print(f'  Discovered {len(pkg_info)} packages in {time.time()-t1:.2f}s')

    # Print package tree
    children_of: Dict[str, List[str]] = defaultdict(list)
    for pid, info in pkg_info.items():
        if info.parent_package_id is not None:
            children_of[info.parent_package_id].append(pid)
    top_pkgs = sorted(
        [pid for pid, info in pkg_info.items() if info.parent_package_id is None]
    )

    def _print_tree(pkg_id, indent=4):
        info = pkg_info.get(pkg_id)
        domain = info.domain if info else '?'
        print(f'{" " * indent}{pkg_id} [{domain}]')
        for child in sorted(children_of.get(pkg_id, [])):
            _print_tree(child, indent + 2)

    for pkg in top_pkgs:
        _print_tree(pkg)
    print()

    # ── Phase 1: SCIP Index + Definitions ─────────────────────────
    print('=' * 120)
    print(' PHASE 1: SCIP INDEX + DEFINITIONS')
    print('=' * 120)

    t2 = time.time()
    scip_index = generate_scip_index(_REPO_ROOT, force=args.force_reindex)
    docs = scip_index.get('documents', [])
    total_occs = sum(len(d.get('occurrences', [])) for d in docs)
    print(f'  SCIP index: {len(docs)} documents, {total_occs} occurrences in {time.time()-t2:.2f}s')

    project_root = os.path.join(_REPO_ROOT, 'historepo_ai')

    t3 = time.time()
    definitions, definitions_by_file = extract_definitions_from_scip(
        scip_index, project_root,
    )
    print(f'  Extracted {len(definitions)} definitions from SCIP in {time.time()-t3:.2f}s')

    kind_counts: Dict[str, int] = defaultdict(int)
    for defn in definitions.values():
        kind_counts[defn.kind] += 1
    print(f'  Definition kinds: {dict(sorted(kind_counts.items(), key=lambda x: -x[1]))}')

    # ── Phase 2: Binding Tables + Module Index ────────────────────
    print()
    print('=' * 120)
    print(' PHASE 2: BINDING TABLES + MODULE SYMBOL INDEX')
    print('=' * 120)

    scip_file_paths = [d.get("relative_path", "") for d in docs if d.get("relative_path")]

    t4 = time.time()
    binding_tables = build_binding_tables(scip_file_paths, project_root)
    total_bindings = sum(len(b) for b in binding_tables.values())
    print(f'  SymbolTableExtractor: {total_bindings} bindings from '
          f'{len(binding_tables)} files in {time.time()-t4:.2f}s')

    t5 = time.time()
    source_roots = detect_source_roots(scip_index)
    print(f'  Source roots detected: {source_roots}')

    module_symbol_index = build_module_symbol_index(definitions, source_roots)
    total_index_entries = sum(len(v) for v in module_symbol_index.values())
    print(f'  Module symbol index: {len(module_symbol_index)} modules, '
          f'{total_index_entries} entries in {time.time()-t5:.2f}s')

    if args.dry_run:
        print()
        print('  --dry-run: Stopping after Phase 2')
        return

    # ── Phase 3: Reference Resolution ─────────────────────────────
    print()
    print('=' * 120)
    print(' PHASE 3: SCIP REFERENCE RESOLUTION')
    print('=' * 120)

    stats = ResolutionStats()
    t6 = time.time()
    edges = build_edges(
        scip_index, definitions, definitions_by_file,
        binding_tables, module_symbol_index,
        source_roots, project_root, stats,
    )

    import_edges = extract_import_edges_from_bindings(
        binding_tables, definitions, module_symbol_index, source_roots,
    )
    edges.extend(import_edges)
    stats.edges_created += len(import_edges)

    print(f'  Resolution complete in {time.time()-t6:.2f}s')

    # ── Resolution Summary ────────────────────────────────────────
    total_processed = (stats.scip_direct_resolved + stats.binding_resolved +
                       stats.unresolved)
    print(f'  Total edges created: {stats.edges_created}')

    # ── Phase 4: Classify and Aggregate ───────────────────────────
    all_content: Dict[str, str] = {}
    all_display_defs: Dict[str, List[Dict[str, Any]]] = {}
    for fp in all_files:
        abs_path = os.path.join(_REPO_ROOT, fp)
        try:
            with open(abs_path, 'r') as f:
                content = f.read()
        except (FileNotFoundError, PermissionError):
            continue
        all_content[fp] = content
        all_display_defs[fp] = extract_display_definitions(fp, content)

    # Aggregate edges by file pair and edge type
    edge_type_counts: Dict[str, int] = defaultdict(int)
    cross_file_edges: Dict[Tuple[str, str], Dict[str, int]] = \
        defaultdict(lambda: defaultdict(int))

    scip_to_repo: Dict[str, str] = {}
    for fp in all_files:
        if 'src/' in fp:
            idx = fp.index('src/')
            scip_path = fp[idx:]
            scip_to_repo[scip_path] = fp
        scip_to_repo[fp] = fp

    for edge in edges:
        edge_type_counts[edge.edge_type] += 1
        src_repo = scip_to_repo.get(edge.source_file, edge.source_file)
        tgt_repo = scip_to_repo.get(edge.target_file, edge.target_file)
        if src_repo != tgt_repo:
            cross_file_edges[(src_repo, tgt_repo)][edge.edge_type] += 1

    # ── Phase 5: Render Mermaid ───────────────────────────────────
    print()
    print('Rendering Mermaid diagram...')
    _render_mermaid(
        all_files, all_display_defs, all_content,
        cross_file_edges, edge_type_counts,
        pkg_info, file_to_pkg,
        total_refs=stats.edges_created,
        total_defs=len(definitions),
    )


if __name__ == '__main__':
    main()
