#!/usr/bin/env python3
"""Generate an ontological relationship graph for curated Portcullis files.

Uses tree-sitter AST parsing + the real syntactic context classifier to
extract every symbol-level relationship (call, instantiation, inheritance,
type_reference, parameter_type, return_type, attribute_access, etc.) within
and across a set of architecturally interesting source files.

Outputs to console and renders an SVG showing the full ontological richness
of the Portcullis dependency graph.
"""
import sys, os, re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional, Set

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT  = os.path.dirname(_SCRIPT_DIR)
sys.path.insert(0, os.path.join(_SCRIPT_DIR, 'src'))

from tree_sitter import Parser, Node
from services.graph.syntactic_context_classifier import (
    SyntacticContext,
    FileASTCache,
    LANGUAGE_REGISTRY,
    classify_syntactic_context,
    resolve_edge_type,
    ParsedFile,
)
from models.edge_types import EdgeType

import graphviz

# ── Curated files ─────────────────────────────────────────────────
# 8 files chosen for ontological richness: class hierarchies, calls,
# instantiations, type annotations, inheritance, imports, decorators.

CURATED_FILES = [
    # Orchestrator with dense cross-file calls & instantiations
    'historepo_ai/src/services/temporal/temporal_scip_service.py',
    # Tracker with inheritance, type refs, attribute access
    'historepo_ai/src/services/temporal/dependency_tracker.py',
    # Rich model schemas: dataclasses, enums, type annotations
    'historepo_ai/src/models/temporal_schemas.py',
    # Graph core: class hierarchy, complex method calls
    'historepo_ai/src/services/graph/dependency_graph.py',
    # Sentinel: risk assessment with cross-service calls
    'historepo_ai/src/services/sentinel/sentinel_service.py',
    # Base extractor: abstract class, inheritance target
    'historepo_ai/src/services/scip/base_scip_extractor.py',
    # Breaking change: cross-package instantiation + type refs
    'historepo_ai/src/services/breaking_change/risk_engine.py',
    # Incremental graph: inheritance from dependency_graph
    'historepo_ai/src/services/graph/incremental_dependency_graph.py',
]


# ── Data structures ───────────────────────────────────────────────
@dataclass
class SymbolDef:
    """A symbol defined in a file."""
    name: str
    kind: str         # class, function, method, variable, enum
    file: str         # repo-relative path
    line: int
    end_line: int
    parent: Optional[str] = None  # enclosing class/function name
    bases: List[str] = field(default_factory=list)   # base classes


@dataclass
class SymbolRef:
    """A reference to a symbol from a specific location."""
    name: str                # referenced name
    file: str                # file where reference occurs
    line: int
    column: int
    context: str             # SyntacticContext value
    edge_type: str           # resolved EdgeType
    enclosing_symbol: Optional[str] = None  # enclosing def name
    target_file: Optional[str] = None       # resolved target file


# ── Extract definitions from a file ───────────────────────────────
def _lang_key(filepath: str) -> str:
    ext = filepath.rsplit('.', 1)[-1]
    return ext


def extract_definitions(filepath: str, content: str) -> List[SymbolDef]:
    """Extract all class/function/method definitions from a Python file."""
    defs = []
    lines = content.split('\n')
    current_class = None
    current_class_indent = -1

    for i, line in enumerate(lines):
        stripped = line.lstrip()
        indent = len(line) - len(stripped)

        # Track class scope
        if stripped.startswith('class '):
            match = re.match(r'class\s+(\w+)\s*(?:\(([^)]*)\))?', stripped)
            if match:
                name = match.group(1)
                bases_str = match.group(2) or ''
                bases = [b.strip() for b in bases_str.split(',') if b.strip() and b.strip() != 'object']
                # Find end of class
                end = i + 1
                for j in range(i + 1, len(lines)):
                    if lines[j].strip() and not lines[j].startswith(' ' * (indent + 1)) and not lines[j].startswith('\t' * (indent // 4 + 1)):
                        if lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) <= indent:
                            break
                    end = j + 1
                defs.append(SymbolDef(
                    name=name, kind='class', file=filepath,
                    line=i, end_line=end, bases=bases,
                ))
                current_class = name
                current_class_indent = indent

        elif stripped.startswith('def ') or stripped.startswith('async def '):
            match = re.match(r'(?:async\s+)?def\s+(\w+)', stripped)
            if match:
                name = match.group(1)
                parent = current_class if indent > current_class_indent and current_class else None
                kind = 'method' if parent else 'function'
                end = i + 1
                for j in range(i + 1, len(lines)):
                    if lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) <= indent:
                        break
                    end = j + 1
                defs.append(SymbolDef(
                    name=name, kind=kind, file=filepath,
                    line=i, end_line=end, parent=parent,
                ))

        # Reset class scope if dedented
        if indent <= current_class_indent and stripped and not stripped.startswith('class ') and not stripped.startswith('#'):
            if not stripped.startswith('def ') and not stripped.startswith('async def ') and not stripped.startswith('@'):
                current_class = None
                current_class_indent = -1

    return defs


def extract_references(filepath: str, content: str, all_defs: Dict[str, List[SymbolDef]]) -> List[SymbolRef]:
    """Use tree-sitter to find and classify all references in a file."""
    ext = _lang_key(filepath)
    lang = LANGUAGE_REGISTRY.get(ext)
    if not lang:
        return []

    parser = Parser()
    parser.language = lang
    source_bytes = content.encode('utf-8')
    tree = parser.parse(source_bytes)

    parsed = ParsedFile(tree=tree, source_bytes=source_bytes, language_key=ext)

    # Build lookup of all known symbol names -> their definitions
    known_names = {}  # name -> list of SymbolDef
    for file_defs in all_defs.values():
        for d in file_defs:
            known_names.setdefault(d.name, []).append(d)

    refs = []

    def _walk(node: Node, depth: int = 0):
        # Look for identifier nodes that reference known symbols
        if node.type == 'identifier' and node.text:
            name = node.text.decode('utf-8')
            if name in known_names and len(name) > 1:
                line = node.start_point[0]
                col = node.start_point[1]

                # Skip if this IS a definition site (not a reference)
                parent = node.parent
                if parent and parent.type in (
                    'function_definition', 'class_definition',
                    'function_declaration', 'class_declaration',
                ):
                    if parent.child_by_field_name('name') == node:
                        for child in node.children:
                            _walk(child, depth + 1)
                        return

                # Classify the syntactic context
                ctx = classify_syntactic_context(parsed, line, col)

                # Resolve edge type — build a pseudo SCIP symbol id
                target_defs = known_names[name]
                target = target_defs[0]  # take first match
                if target.kind == 'class':
                    pseudo_scip = f'scip-python python . 1.0.0 `{name}`#'
                elif target.kind in ('function', 'method'):
                    pseudo_scip = f'scip-python python . 1.0.0 `{name}`().'
                else:
                    pseudo_scip = f'scip-python python . 1.0.0 `{name}`.'

                edge_type = resolve_edge_type(ctx, pseudo_scip, 0)

                # Find enclosing definition
                enclosing = None
                my_defs = all_defs.get(filepath, [])
                for d in my_defs:
                    if d.line <= line < d.end_line:
                        enclosing = f'{d.parent}.{d.name}' if d.parent else d.name

                # Resolve target file
                target_file = target.file if target.file != filepath else None

                refs.append(SymbolRef(
                    name=name, file=filepath, line=line, column=col,
                    context=ctx.value, edge_type=edge_type,
                    enclosing_symbol=enclosing,
                    target_file=target_file,
                ))

        for child in node.children:
            _walk(child, depth + 1)

    _walk(tree.root_node)
    return refs


# ── Main ──────────────────────────────────────────────────────────
def main():
    # Phase 1: Extract all definitions
    all_defs = {}
    all_content = {}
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

    # Phase 2: Extract all references
    all_refs = {}
    for fp in CURATED_FILES:
        if fp not in all_content:
            continue
        refs = extract_references(fp, all_content[fp], all_defs)
        all_refs[fp] = refs

    # ── Console output ────────────────────────────────────────────
    print('=' * 120)
    print(' ONTOLOGICAL RELATIONSHIP GRAPH — Symbol-Level Cross-File & Intra-File References')
    print('=' * 120)
    print()

    # Summary per file
    total_defs = 0
    total_refs = 0
    edge_type_counts = defaultdict(int)
    cross_file_edges = defaultdict(lambda: defaultdict(list))  # (src_file, tgt_file) -> edge_type -> [ref]
    intra_file_edges = defaultdict(lambda: defaultdict(list))  # src_file -> edge_type -> [ref]

    for fp in CURATED_FILES:
        defs = all_defs.get(fp, [])
        refs = all_refs.get(fp, [])
        total_defs += len(defs)
        total_refs += len(refs)

        fname = os.path.basename(fp)
        classes = [d for d in defs if d.kind == 'class']
        funcs = [d for d in defs if d.kind in ('function', 'method')]

        print(f'  {fp}')
        print(f'    Definitions: {len(defs)} ({len(classes)}C {len(funcs)}F)')
        print(f'    References:  {len(refs)}')

        # Classify refs
        by_type = defaultdict(int)
        for r in refs:
            by_type[r.edge_type] += 1
            edge_type_counts[r.edge_type] += 1
            if r.target_file:
                cross_file_edges[(fp, r.target_file)][r.edge_type].append(r)
            else:
                intra_file_edges[fp][r.edge_type].append(r)

        if by_type:
            breakdown = '  '.join(f'{t}={c}' for t, c in sorted(by_type.items(), key=lambda x: -x[1]))
            print(f'    Edge types:  {breakdown}')

        # Show inheritance
        for d in classes:
            if d.bases:
                print(f'    INHERITS: {d.name} -> {", ".join(d.bases)}')

        print()

    # Global stats
    print('=' * 120)
    print(' GLOBAL ONTOLOGICAL STATISTICS')
    print('=' * 120)
    print(f'  Total definitions:  {total_defs}')
    print(f'  Total references:   {total_refs}')
    print(f'  Files analyzed:     {len(CURATED_FILES)}')
    print()
    print('  Edge type distribution:')
    for et, count in sorted(edge_type_counts.items(), key=lambda x: -x[1]):
        pct = 100 * count / total_refs if total_refs else 0
        bar = '#' * int(pct / 2)
        print(f'    {et:20s}  {count:5d}  ({pct:5.1f}%)  {bar}')

    # Cross-file ontological edges
    print()
    print('=' * 120)
    print(' CROSS-FILE ONTOLOGICAL EDGES')
    print('=' * 120)
    for (src, tgt) in sorted(cross_file_edges.keys()):
        edge_types = cross_file_edges[(src, tgt)]
        total = sum(len(v) for v in edge_types.values())
        sf = os.path.basename(src)
        tf = os.path.basename(tgt)
        type_summary = '  '.join(f'{t}={len(v)}' for t, v in sorted(edge_types.items(), key=lambda x: -len(x[1])))
        print(f'  {sf:45s} -> {tf:45s}  ({total:3d} refs)  {type_summary}')

        # Show top 3 references per type
        for et, ref_list in sorted(edge_types.items(), key=lambda x: -len(x[1])):
            for r in ref_list[:3]:
                encl = f' in {r.enclosing_symbol}' if r.enclosing_symbol else ''
                print(f'    [{et:18s}] {r.name:30s}  line {r.line:4d}{encl}')
            if len(ref_list) > 3:
                print(f'    [{et:18s}] ... +{len(ref_list)-3} more')

    # Intra-file ontological edges
    print()
    print('=' * 120)
    print(' INTRA-FILE ONTOLOGICAL EDGES (top relationships per file)')
    print('=' * 120)
    for fp in CURATED_FILES:
        etypes = intra_file_edges.get(fp, {})
        if not etypes:
            continue
        total = sum(len(v) for v in etypes.values())
        fname = os.path.basename(fp)
        type_summary = '  '.join(f'{t}={len(v)}' for t, v in sorted(etypes.items(), key=lambda x: -len(x[1])))
        print(f'  {fname:50s}  ({total:3d} internal refs)  {type_summary}')

        for et, ref_list in sorted(etypes.items(), key=lambda x: -len(x[1])):
            for r in ref_list[:2]:
                encl = f' in {r.enclosing_symbol}' if r.enclosing_symbol else ''
                print(f'    [{et:18s}] {r.name:30s}  line {r.line:4d}{encl}')
            if len(ref_list) > 2:
                print(f'    [{et:18s}] ... +{len(ref_list)-2} more')

    # ── Render SVG ────────────────────────────────────────────────
    _render_svg(all_defs, all_refs, cross_file_edges, intra_file_edges, edge_type_counts)


# ── Edge type colour map ──────────────────────────────────────────
EDGE_COLORS = {
    EdgeType.CALL:             '#2563eb',   # blue
    EdgeType.INSTANTIATION:    '#7c3aed',   # violet
    EdgeType.INHERITANCE:      '#dc2626',   # red
    EdgeType.IMPORT:           '#6b7280',   # gray
    EdgeType.TYPE_REFERENCE:   '#059669',   # emerald
    EdgeType.PARAMETER_TYPE:   '#0891b2',   # cyan
    EdgeType.RETURN_TYPE:      '#0d9488',   # teal
    EdgeType.ATTRIBUTE_ACCESS: '#d97706',   # amber
    EdgeType.ASSIGNMENT:       '#9333ea',   # purple
    EdgeType.ARGUMENT:         '#ea580c',   # orange
    EdgeType.REFERENCE:        '#94a3b8',   # slate
    EdgeType.IMPLEMENTATION:   '#e11d48',   # rose
    EdgeType.UNKNOWN:          '#cbd5e1',   # light gray
}

EDGE_STYLES = {
    EdgeType.INHERITANCE:      'bold',
    EdgeType.IMPLEMENTATION:   'bold,dashed',
    EdgeType.CALL:             'solid',
    EdgeType.INSTANTIATION:    'solid',
    EdgeType.TYPE_REFERENCE:   'dashed',
    EdgeType.PARAMETER_TYPE:   'dashed',
    EdgeType.RETURN_TYPE:      'dashed',
    EdgeType.IMPORT:           'dotted',
}

NODE_COLORS = {
    'class':    ('#dbeafe', '#2563eb', '#1e3a8a'),   # blue
    'function': ('#dcfce7', '#22c55e', '#166534'),   # green
    'method':   ('#d1fae5', '#059669', '#064e3b'),   # emerald
}

FILE_COLORS = {
    'temporal_scip_service.py':        ('#dbeafe', '#2563eb'),
    'dependency_tracker.py':           ('#e0e7ff', '#6366f1'),
    'temporal_schemas.py':             ('#fef9c3', '#eab308'),
    'dependency_graph.py':             ('#ede9fe', '#8b5cf6'),
    'sentinel_service.py':             ('#fef3c7', '#d97706'),
    'base_scip_extractor.py':          ('#ccfbf1', '#14b8a6'),
    'risk_engine.py':                  ('#fce7f3', '#db2777'),
    'incremental_dependency_graph.py': ('#f3e8ff', '#a855f7'),
}


def _render_svg(all_defs, all_refs, cross_file_edges, intra_file_edges, edge_type_counts):
    """Render the ontological graph as SVG."""
    dot = graphviz.Digraph(
        'ontological_graph',
        format='svg',
        engine='dot',
        graph_attr={
            'rankdir':  'LR',
            'bgcolor':  '#fafafa',
            'fontname': 'Helvetica,sans-Serif',
            'fontsize': '11',
            'label':    (
                'Ontological Relationship Graph — Symbol-Level References\\n'
                f'{sum(len(d) for d in all_defs.values())} symbols  |  '
                f'{sum(len(r) for r in all_refs.values())} references  |  '
                f'{len(edge_type_counts)} edge types  |  '
                f'{len(CURATED_FILES)} files'
            ),
            'labelloc': 't',
            'labeljust': 'c',
            'pad':      '0.8',
            'nodesep':  '0.15',
            'ranksep':  '1.8',
            'splines':  'true',
            'compound': 'true',
        },
    )

    # Create clusters for each file with symbol nodes inside
    for fp in CURATED_FILES:
        fname = os.path.basename(fp)
        defs = all_defs.get(fp, [])
        refs = all_refs.get(fp, [])
        fc = FILE_COLORS.get(fname, ('#f1f5f9', '#64748b'))

        with dot.subgraph(name=f'cluster_{fname}') as c:
            c.attr(
                label=f'{fname}  ({len(defs)} defs, {len(refs)} refs)',
                style='rounded,filled',
                fillcolor=fc[0] + '60',
                color=fc[1],
                fontname='Helvetica,sans-Serif',
                fontsize='9',
                fontcolor=fc[1],
                penwidth='1.5',
            )

            # Add top-level classes and standalone functions
            for d in defs:
                if d.kind == 'class':
                    nc = NODE_COLORS['class']
                    bases_label = f'\\n  extends {", ".join(d.bases)}' if d.bases else ''
                    methods = [dd.name for dd in defs if dd.parent == d.name and dd.kind == 'method']
                    meth_label = ''
                    if methods:
                        shown = methods[:6]
                        meth_label = '\\n' + '\\n'.join(f'  {m}()' for m in shown)
                        if len(methods) > 6:
                            meth_label += f'\\n  ... +{len(methods)-6}'
                    label = f'{d.name}{bases_label}{meth_label}'
                    node_id = f'{fname}::{d.name}'
                    c.node(
                        node_id, label=label,
                        shape='record', style='rounded,filled',
                        fillcolor=nc[0], color=nc[1], fontcolor=nc[2],
                        fontname='Helvetica,sans-Serif', fontsize='8',
                        penwidth='1.5',
                    )
                elif d.kind == 'function' and not d.parent:
                    nc = NODE_COLORS['function']
                    node_id = f'{fname}::{d.name}'
                    c.node(
                        node_id, label=f'{d.name}()',
                        shape='box', style='rounded,filled',
                        fillcolor=nc[0], color=nc[1], fontcolor=nc[2],
                        fontname='Helvetica,sans-Serif', fontsize='8',
                        penwidth='1.0',
                    )

    # Add cross-file edges aggregated by edge type
    # Group: for each (src_class_or_func, target_class_or_func, edge_type) -> count
    aggregated_edges = defaultdict(int)

    for (src_file, tgt_file), type_refs in cross_file_edges.items():
        sf = os.path.basename(src_file)
        tf = os.path.basename(tgt_file)
        for et, ref_list in type_refs.items():
            for r in ref_list:
                # Find the source node (enclosing symbol)
                if r.enclosing_symbol:
                    parts = r.enclosing_symbol.split('.')
                    src_node = f'{sf}::{parts[0]}'
                else:
                    src_node = f'{sf}::__module__'

                # Find the target node
                target_defs_in_file = all_defs.get(tgt_file, [])
                target_node = None
                for td in target_defs_in_file:
                    if td.name == r.name:
                        if td.kind == 'class':
                            target_node = f'{tf}::{td.name}'
                        elif td.kind == 'method' and td.parent:
                            target_node = f'{tf}::{td.parent}'
                        elif td.kind == 'function':
                            target_node = f'{tf}::{td.name}'
                        break
                if not target_node:
                    # Try matching as a method
                    for td in target_defs_in_file:
                        if td.kind == 'class':
                            for md in target_defs_in_file:
                                if md.parent == td.name and md.name == r.name:
                                    target_node = f'{tf}::{td.name}'
                                    break
                        if target_node:
                            break
                if not target_node:
                    target_node = f'{tf}::__module__'

                aggregated_edges[(src_node, target_node, et)] += 1

    # Render aggregated edges
    rendered_edges = set()
    for (src_node, tgt_node, et), count in sorted(aggregated_edges.items(), key=lambda x: -x[1]):
        if src_node == tgt_node:
            continue
        edge_key = (src_node, tgt_node, et)
        if edge_key in rendered_edges:
            continue
        rendered_edges.add(edge_key)

        color = EDGE_COLORS.get(et, '#94a3b8')
        style = EDGE_STYLES.get(et, 'solid')
        pw = '2.0' if count >= 5 else ('1.5' if count >= 2 else '1.0')
        label = f' {et}({count}) ' if count > 1 else f' {et} '

        dot.edge(
            src_node, tgt_node,
            label=label,
            color=color, fontcolor=color,
            fontname='Helvetica,sans-Serif', fontsize='7',
            penwidth=pw, arrowsize='0.6',
            style=style,
        )

    # Add inheritance edges from base class detection
    for fp in CURATED_FILES:
        fname = os.path.basename(fp)
        for d in all_defs.get(fp, []):
            if d.kind == 'class' and d.bases:
                src_node = f'{fname}::{d.name}'
                for base in d.bases:
                    # Find base class in any file
                    for fp2 in CURATED_FILES:
                        tf = os.path.basename(fp2)
                        for td in all_defs.get(fp2, []):
                            if td.name == base and td.kind == 'class':
                                tgt_node = f'{tf}::{td.name}'
                                ekey = (src_node, tgt_node, EdgeType.INHERITANCE)
                                if ekey not in rendered_edges:
                                    rendered_edges.add(ekey)
                                    dot.edge(
                                        src_node, tgt_node,
                                        label=' inherits ',
                                        color=EDGE_COLORS[EdgeType.INHERITANCE],
                                        fontcolor=EDGE_COLORS[EdgeType.INHERITANCE],
                                        fontname='Helvetica,sans-Serif', fontsize='7',
                                        penwidth='2.5', arrowsize='0.8',
                                        style='bold',
                                    )

    # Legend
    with dot.subgraph(name='cluster_legend') as leg:
        leg.attr(
            label='Edge Type Legend',
            style='rounded,filled', fillcolor='#ffffff',
            color='#94a3b8', fontname='Helvetica,sans-Serif', fontsize='9',
        )
        legend_items = [
            (EdgeType.CALL,             'Call (function/method invocation)'),
            (EdgeType.INSTANTIATION,    'Instantiation (class creation)'),
            (EdgeType.INHERITANCE,      'Inheritance (extends/subclass)'),
            (EdgeType.TYPE_REFERENCE,   'Type Reference (annotation)'),
            (EdgeType.PARAMETER_TYPE,   'Parameter Type (contract surface)'),
            (EdgeType.RETURN_TYPE,      'Return Type (contract surface)'),
            (EdgeType.ATTRIBUTE_ACCESS, 'Attribute Access (member read)'),
            (EdgeType.IMPORT,           'Import'),
            (EdgeType.REFERENCE,        'Reference (generic)'),
        ]
        prev = None
        for et, desc in legend_items:
            nid = f'leg_{et}'
            color = EDGE_COLORS.get(et, '#94a3b8')
            leg.node(nid, label=f'{desc}', shape='plaintext', fontsize='7',
                     fontname='Helvetica,sans-Serif', fontcolor=color)
            if prev:
                leg.edge(prev, nid, style='invis')
            prev = nid

    output_path = os.path.join(_REPO_ROOT, 'ontological_graph')
    dot.render(output_path, cleanup=True)
    print(f'\n{"="*120}')
    print(f' SVG written to: {output_path}.svg')
    print(f'{"="*120}')


if __name__ == '__main__':
    main()
