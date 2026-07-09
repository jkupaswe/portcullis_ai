#!/usr/bin/env python3
"""Generate a Mermaid diagram of ontological relationships for curated files.

Mirrors _gen_ontological_graph.py but outputs Mermaid syntax instead of
Graphviz SVG. Uses tree-sitter AST parsing + the real syntactic context
classifier to extract every symbol-level relationship (call, instantiation,
inheritance, type_reference, parameter_type, return_type, attribute_access,
etc.) within and across a set of architecturally interesting source files.

Usage:
    python _gen_ontological_graph_mermaid.py
"""
import sys, os, re
from collections import defaultdict
from typing import Dict, List, Set, Tuple

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_SCRIPT_DIR)
sys.path.insert(0, os.path.join(_SCRIPT_DIR, 'src'))

from models.edge_types import EdgeType

# Import shared data-gathering functions from the SVG generator
from _gen_ontological_graph import (
    CURATED_FILES,
    SymbolDef,
    SymbolRef,
    extract_definitions,
    extract_references,
)


def sanitize_id(s: str) -> str:
    """Convert arbitrary string to a valid Mermaid node ID."""
    return re.sub(r'[^a-zA-Z0-9_]', '_', s)


def escape_label(s: str) -> str:
    """Escape label text for Mermaid (inside quotes)."""
    return s.replace('"', '#quot;').replace('<', '&lt;').replace('>', '&gt;')


# ── Edge type colors ─────────────────────────────────────────────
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

# ── File cluster colors ──────────────────────────────────────────
FILE_COLORS = {
    'temporal_scip_service.py':        ('#dbeafe', '#2563eb', '#1e3a8a'),
    'dependency_tracker.py':           ('#e0e7ff', '#6366f1', '#3730a3'),
    'temporal_schemas.py':             ('#fef9c3', '#eab308', '#854d0e'),
    'dependency_graph.py':             ('#ede9fe', '#8b5cf6', '#5b21b6'),
    'sentinel_service.py':             ('#fef3c7', '#d97706', '#92400e'),
    'base_scip_extractor.py':          ('#ccfbf1', '#14b8a6', '#115e59'),
    'risk_engine.py':                  ('#fce7f3', '#db2777', '#831843'),
    'incremental_dependency_graph.py': ('#f3e8ff', '#a855f7', '#7e22ce'),
}

_DEFAULT_COLOR = ('#f1f5f9', '#64748b', '#334155')


def main():
    # ── Phase 1: Extract all definitions ──────────────────────────
    all_defs: Dict[str, List[SymbolDef]] = {}
    all_content: Dict[str, str] = {}
    for fp in CURATED_FILES:
        abs_path = os.path.join(_REPO_ROOT, fp)
        try:
            with open(abs_path, 'r') as f:
                content = f.read()
        except FileNotFoundError:
            print(f'  SKIP {fp}: not found')
            continue
        all_content[fp] = content
        defs = extract_definitions(fp, content)
        all_defs[fp] = defs

    # ── Phase 2: Extract all references ───────────────────────────
    all_refs: Dict[str, List[SymbolRef]] = {}
    for fp in CURATED_FILES:
        if fp not in all_content:
            continue
        refs = extract_references(fp, all_content[fp], all_defs)
        all_refs[fp] = refs

    # ── Aggregate statistics ──────────────────────────────────────
    total_defs = 0
    total_refs = 0
    edge_type_counts: Dict[str, int] = defaultdict(int)
    cross_file_edges: Dict[Tuple[str, str], Dict[str, List[SymbolRef]]] = \
        defaultdict(lambda: defaultdict(list))
    intra_file_edges: Dict[str, Dict[str, List[SymbolRef]]] = \
        defaultdict(lambda: defaultdict(list))

    for fp in CURATED_FILES:
        defs = all_defs.get(fp, [])
        refs = all_refs.get(fp, [])
        total_defs += len(defs)
        total_refs += len(refs)

        for r in refs:
            edge_type_counts[r.edge_type] += 1
            if r.target_file:
                cross_file_edges[(fp, r.target_file)][r.edge_type].append(r)
            else:
                intra_file_edges[fp][r.edge_type].append(r)

    # ── Console output ────────────────────────────────────────────
    print('=' * 120)
    print(' ONTOLOGICAL RELATIONSHIP GRAPH (MERMAID) - Symbol-Level References')
    print('=' * 120)
    print()

    for fp in CURATED_FILES:
        defs = all_defs.get(fp, [])
        refs = all_refs.get(fp, [])
        classes = [d for d in defs if d.kind == 'class']
        funcs = [d for d in defs if d.kind in ('function', 'method')]
        print(f'  {fp}')
        print(f'    Definitions: {len(defs)} ({len(classes)}C {len(funcs)}F)')
        print(f'    References:  {len(refs)}')
        by_type = defaultdict(int)
        for r in refs:
            by_type[r.edge_type] += 1
        if by_type:
            breakdown = '  '.join(f'{t}={c}' for t, c in sorted(by_type.items(), key=lambda x: -x[1]))
            print(f'    Edge types:  {breakdown}')
        print()

    print(f'  Total definitions:  {total_defs}')
    print(f'  Total references:   {total_refs}')
    print()

    # ── Render Mermaid ────────────────────────────────────────────
    _render_mermaid(all_defs, all_refs, cross_file_edges, intra_file_edges, edge_type_counts)


def _render_mermaid(all_defs, all_refs, cross_file_edges, intra_file_edges, edge_type_counts):
    """Render the ontological graph as a Mermaid flowchart."""
    lines = []
    lines.append('flowchart LR')
    lines.append('')

    # Title as comment
    total_syms = sum(len(d) for d in all_defs.values())
    total_refs = sum(len(r) for r in all_refs.values())
    lines.append(f'    %% Ontological Relationship Graph - Symbol-Level References')
    lines.append(f'    %% {total_syms} symbols | {total_refs} references | {len(edge_type_counts)} edge types | {len(CURATED_FILES)} files')
    lines.append('')

    # ── File subgraphs with symbol nodes ──────────────────────────
    node_styles = []

    for fp in CURATED_FILES:
        fname = os.path.basename(fp)
        defs = all_defs.get(fp, [])
        refs = all_refs.get(fp, [])
        fc = FILE_COLORS.get(fname, _DEFAULT_COLOR)

        sg_id = sanitize_id(fname)
        lines.append(f'    subgraph sg_{sg_id} ["{escape_label(fname)} ({len(defs)} defs, {len(refs)} refs)"]')

        # Add top-level classes and standalone functions
        for d in defs:
            if d.kind == 'class':
                node_id = sanitize_id(f'{fname}__{d.name}')
                bases_label = ''
                if d.bases:
                    bases_label = f'<br/>extends {escape_label(", ".join(d.bases))}'
                methods = [dd.name for dd in defs if dd.parent == d.name and dd.kind == 'method']
                meth_label = ''
                if methods:
                    shown = methods[:6]
                    meth_label = '<br/>' + '<br/>'.join(f'  {m}()' for m in shown)
                    if len(methods) > 6:
                        meth_label += f'<br/>  ... +{len(methods)-6}'
                label = f'{d.name}{bases_label}{meth_label}'
                # Class nodes use record-like rectangle
                lines.append(f'        {node_id}["{escape_label(label)}"]')
                node_styles.append(f'    style {node_id} fill:#dbeafe,stroke:#2563eb,color:#1e3a8a')

            elif d.kind == 'function' and not d.parent:
                node_id = sanitize_id(f'{fname}__{d.name}')
                lines.append(f'        {node_id}(["{escape_label(d.name)}()"])')
                node_styles.append(f'    style {node_id} fill:#dcfce7,stroke:#22c55e,color:#166534')

        lines.append('    end')
        lines.append('')

    # ── Aggregate cross-file edges by (src_node, tgt_node, edge_type) ──
    aggregated_edges: Dict[Tuple[str, str, str], int] = defaultdict(int)

    for (src_file, tgt_file), type_refs in cross_file_edges.items():
        sf = os.path.basename(src_file)
        tf = os.path.basename(tgt_file)
        for et, ref_list in type_refs.items():
            for r in ref_list:
                # Find the source node (enclosing symbol)
                if r.enclosing_symbol:
                    parts = r.enclosing_symbol.split('.')
                    src_node = sanitize_id(f'{sf}__{parts[0]}')
                else:
                    src_node = sanitize_id(f'{sf}__module')

                # Find the target node
                target_defs_in_file = all_defs.get(tgt_file, [])
                target_node = None
                for td in target_defs_in_file:
                    if td.name == r.name:
                        if td.kind == 'class':
                            target_node = sanitize_id(f'{tf}__{td.name}')
                        elif td.kind == 'method' and td.parent:
                            target_node = sanitize_id(f'{tf}__{td.parent}')
                        elif td.kind == 'function':
                            target_node = sanitize_id(f'{tf}__{td.name}')
                        break
                if not target_node:
                    for td in target_defs_in_file:
                        if td.kind == 'class':
                            for md in target_defs_in_file:
                                if md.parent == td.name and md.name == r.name:
                                    target_node = sanitize_id(f'{tf}__{td.name}')
                                    break
                        if target_node:
                            break
                if not target_node:
                    target_node = sanitize_id(f'{tf}__module')

                aggregated_edges[(src_node, target_node, et)] += 1

    # ── Render aggregated edges ───────────────────────────────────
    edge_idx = 0
    edge_styles_list = []
    rendered_edges: Set[Tuple[str, str, str]] = set()

    for (src_node, tgt_node, et), count in sorted(aggregated_edges.items(), key=lambda x: -x[1]):
        if src_node == tgt_node:
            continue
        edge_key = (src_node, tgt_node, et)
        if edge_key in rendered_edges:
            continue
        rendered_edges.add(edge_key)

        color = EDGE_COLORS.get(et, '#94a3b8')
        label = f'{et}({count})' if count > 1 else et

        # Choose edge style based on type
        if et == EdgeType.INHERITANCE:
            lines.append(f'    {src_node} ==>|"{escape_label(label)}"| {tgt_node}')
            edge_styles_list.append(f'    linkStyle {edge_idx} stroke:{color},stroke-width:2.5px')
        elif et in (EdgeType.TYPE_REFERENCE, EdgeType.PARAMETER_TYPE, EdgeType.RETURN_TYPE):
            lines.append(f'    {src_node} -.->|"{escape_label(label)}"| {tgt_node}')
            edge_styles_list.append(f'    linkStyle {edge_idx} stroke:{color},stroke-width:1.5px')
        elif et == EdgeType.IMPORT:
            lines.append(f'    {src_node} -.->|"{escape_label(label)}"| {tgt_node}')
            edge_styles_list.append(f'    linkStyle {edge_idx} stroke:{color},stroke-width:1px')
        else:
            pw = 2 if count >= 5 else 1
            lines.append(f'    {src_node} -->|"{escape_label(label)}"| {tgt_node}')
            edge_styles_list.append(f'    linkStyle {edge_idx} stroke:{color},stroke-width:{pw}px')

        edge_idx += 1

    # ── Add inheritance edges from base class detection ────────────
    for fp in CURATED_FILES:
        fname = os.path.basename(fp)
        for d in all_defs.get(fp, []):
            if d.kind == 'class' and d.bases:
                src_node = sanitize_id(f'{fname}__{d.name}')
                for base in d.bases:
                    for fp2 in CURATED_FILES:
                        tf = os.path.basename(fp2)
                        for td in all_defs.get(fp2, []):
                            if td.name == base and td.kind == 'class':
                                tgt_node = sanitize_id(f'{tf}__{td.name}')
                                ekey = (src_node, tgt_node, EdgeType.INHERITANCE)
                                if ekey not in rendered_edges:
                                    rendered_edges.add(ekey)
                                    color = EDGE_COLORS[EdgeType.INHERITANCE]
                                    lines.append(f'    {src_node} ==>|"inherits"| {tgt_node}')
                                    edge_styles_list.append(
                                        f'    linkStyle {edge_idx} stroke:{color},stroke-width:2.5px'
                                    )
                                    edge_idx += 1

    lines.append('')

    # ── Node styles ────────────────────────────────────────────────
    for style_line in node_styles:
        lines.append(style_line)
    lines.append('')

    # ── Edge styles ────────────────────────────────────────────────
    for style_line in edge_styles_list:
        lines.append(style_line)

    mermaid_content = '\n'.join(lines)

    output_path = os.path.join(_REPO_ROOT, 'ontological_graph.mmd')
    with open(output_path, 'w') as f:
        f.write(mermaid_content)

    print(f'\n{"=" * 120}')
    print(f' Mermaid diagram written to: {output_path}')
    print(f'{"=" * 120}')


if __name__ == '__main__':
    main()
