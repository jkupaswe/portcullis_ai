#!/usr/bin/env python3
"""
Generate comparison.csv from all four pass results.
Uses fuzzy matching since different passes use different naming conventions.
"""
import json
import csv
import os
from collections import defaultdict

BASE = '/home/user/portcullis_ai/validation'

with open(os.path.join(BASE, 'pass1_scip_only.json')) as f:
    pass1 = json.load(f)
with open(os.path.join(BASE, 'pass2_treesitter_only.json')) as f:
    pass2 = json.load(f)
with open(os.path.join(BASE, 'pass3_combined_pipeline.json')) as f:
    pass3 = json.load(f)
with open(os.path.join(BASE, 'pass4_llm_analysis.json')) as f:
    pass4 = json.load(f)


def clean_path(p):
    for prefix in ['src/', 'historepo_ai/src/']:
        if p.startswith(prefix):
            p = p[len(prefix):]
    return p


def clean_sym(s):
    """Extract the base symbol name."""
    s = s.split('.')[-1]
    s = s.split(':')[0]
    s = s.strip('()#/')
    # Remove prefixes like "self.", "graph.", "ast_cache."
    parts = s.split('.')
    return parts[-1] if parts else s


def best_relationship_type(rel):
    """Map SCIP's generic 'reference' to what it actually represents based on context."""
    return rel


# ─── Build the unified relationship set ────────────────────────────────────
# Use (source_file, target_file, target_symbol, relationship_type) as key
# Since source_symbol naming varies wildly between passes

all_relationships = {}


def add_edge(source_file, source_symbol, source_line, target_file, target_symbol,
             rel_type, pass_name, edge_type='', classification_source='', notes=''):
    sf = clean_path(source_file)
    tf = clean_path(target_file)
    ts = clean_sym(target_symbol)
    ss = clean_sym(source_symbol) if source_symbol else ''
    rt = rel_type

    # The primary key: source file -> target file + target symbol + relationship type
    # For SCIP "reference" edges, we keep them as "reference" and note they map to specific types
    key = (sf, tf, ts, rt)

    if key not in all_relationships:
        all_relationships[key] = {
            'source_file': sf,
            'source_symbol': ss,
            'source_line': source_line,
            'target_file': tf,
            'target_symbol': ts,
            'relationship_type': rt,
            'scip_only': False,
            'treesitter_only': False,
            'combined_pipeline': False,
            'llm_claude': False,
            'combined_edge_type': '',
            'classification_source': '',
            'notes': '',
        }
    all_relationships[key][pass_name] = True
    if edge_type and not all_relationships[key]['combined_edge_type']:
        all_relationships[key]['combined_edge_type'] = edge_type
    if classification_source and not all_relationships[key]['classification_source']:
        all_relationships[key]['classification_source'] = classification_source
    if notes:
        all_relationships[key]['notes'] = notes
    # Update source_symbol if better
    if ss and (not all_relationships[key]['source_symbol'] or
               len(ss) > len(all_relationships[key]['source_symbol'])):
        all_relationships[key]['source_symbol'] = ss


# Pass 1: SCIP
for edge in pass1['cross_file_edges']:
    add_edge(edge['source_file'], edge['source_symbol'], edge.get('source_line', 0),
             edge['target_file'], edge['target_symbol'],
             edge['relationship'], 'scip_only')

# Pass 2: Tree-sitter
for edge in pass2['cross_file_edges']:
    add_edge(edge['source_file'], edge['source_symbol'], edge.get('source_line', 0),
             edge['target_file'], edge['target_symbol'],
             edge['relationship'], 'treesitter_only')

# Pass 3: Combined Pipeline
for edge in pass3['cross_file_edges']:
    add_edge(edge['source_file'], edge['source_symbol'], edge.get('source_line', 0),
             edge['target_file'], edge['target_symbol'],
             edge.get('edge_type', edge.get('relationship', '')),
             'combined_pipeline',
             edge_type=edge.get('edge_type', ''),
             classification_source=edge.get('classification_source', ''))

# Pass 4: LLM
for edge in pass4['cross_file_edges']:
    notes = edge.get('notes', '')
    if 'INTRA-FILE' in notes or 'Excluded' in notes or 'NOT a target file' in notes:
        continue
    add_edge(edge['source_file'], edge['source_symbol'], edge.get('source_line', 0),
             edge['target_file'], edge['target_symbol'],
             edge['relationship'], 'llm_claude',
             notes=notes)

# ─── Cross-reference SCIP "reference" with specific types ──────────────────
# If SCIP found a "reference" edge A->B, and LLM/combined found a "call" or
# "import" edge A->B to the same target symbol, mark SCIP as also finding it.
scip_ref_keys = {k for k, v in all_relationships.items() if v['scip_only'] and k[3] == 'reference'}
for ref_key in scip_ref_keys:
    sf, tf, ts, _ = ref_key
    # Check if there's a more specific edge with same source/target files and symbol
    for specific_type in ['call', 'import', 'instantiation', 'inheritance',
                          'type_reference', 'parameter_type', 'return_type']:
        specific_key = (sf, tf, ts, specific_type)
        if specific_key in all_relationships:
            all_relationships[specific_key]['scip_only'] = True
            # Add note about SCIP's generic classification
            existing_notes = all_relationships[specific_key].get('notes', '')
            if 'SCIP found as reference' not in existing_notes:
                all_relationships[specific_key]['notes'] = (
                    existing_notes + ' SCIP found as generic "reference".'
                ).strip()

# ─── Manual Verification ───────────────────────────────────────────────────
# Spot-check 20+ relationships, prioritizing disagreements

VERIFIED = {
    # Import edges - verified by reading source
    ('services/temporal/dependency_tracker.py', 'services/graph/syntactic_context_classifier.py',
     'FileASTCache', 'import'):
        ('TRUE', 'Line 36: from services.graph.syntactic_context_classifier import ... FileASTCache'),
    ('services/temporal/dependency_tracker.py', 'services/graph/syntactic_context_classifier.py',
     'classify_syntactic_context', 'import'):
        ('TRUE', 'Line 38: explicitly imported'),
    ('services/temporal/dependency_tracker.py', 'services/graph/syntactic_context_classifier.py',
     'resolve_edge_type', 'import'):
        ('TRUE', 'Line 39: explicitly imported'),
    ('services/temporal/dependency_tracker.py', 'services/graph/syntactic_context_classifier.py',
     'resolve_enclosing_scope', 'import'):
        ('TRUE', 'Line 40: explicitly imported'),
    ('services/temporal/dependency_tracker.py', 'services/graph/syntactic_context_classifier.py',
     'SyntacticContext', 'import'):
        ('TRUE', 'Line 37: explicitly imported'),
    ('services/temporal/dependency_tracker.py', 'services/graph/dependency_graph.py',
     'create_dependency_graph', 'import'):
        ('TRUE', 'Line 48: from services.graph import create_dependency_graph'),
    ('services/temporal/dependency_tracker.py', 'services/graph/dependency_graph.py',
     'NetworkXDependencyGraph', 'import'):
        ('TRUE', 'Line 47: from services.graph import NetworkXDependencyGraph'),
    ('services/temporal/dependency_tracker.py', 'services/graph/dependency_graph.py',
     'ImpactAnalysis', 'import'):
        ('TRUE', 'Line 49: from services.graph import ImpactAnalysis'),
    ('services/temporal/dependency_tracker.py', 'services/graph/dependency_graph.py',
     'CouplingMetrics', 'import'):
        ('TRUE', 'Line 50: from services.graph import CouplingMetrics'),
    ('services/temporal/breaking_change_detector.py', 'services/graph/dependency_graph.py',
     'NetworkXDependencyGraph', 'import'):
        ('TRUE', 'Line 15: from services.graph import NetworkXDependencyGraph'),
    ('services/temporal/breaking_change_detector.py', 'services/temporal/dependency_tracker.py',
     'ARCHITECTURAL_CATEGORIES', 'import'):
        ('TRUE', 'Line 16: from ...dependency_tracker import ARCHITECTURAL_CATEGORIES'),
    ('services/temporal/breaking_change_detector.py', 'services/temporal/dependency_tracker.py',
     'is_architectural_symbol', 'import'):
        ('TRUE', 'Line 16: from ...dependency_tracker import is_architectural_symbol'),

    # Call edges - verified
    ('services/temporal/dependency_tracker.py', 'services/graph/dependency_graph.py',
     'create_dependency_graph', 'call'):
        ('TRUE', 'Line 305: graph = create_dependency_graph(commit_hash=commit_hash)'),
    ('services/temporal/dependency_tracker.py', 'services/graph/dependency_graph.py',
     'add_symbol', 'call'):
        ('TRUE', 'Line 372: graph.add_symbol(...)'),
    ('services/temporal/dependency_tracker.py', 'services/graph/dependency_graph.py',
     'add_dependency', 'call'):
        ('TRUE', 'Line 772: graph.add_dependency(...)'),
    ('services/temporal/dependency_tracker.py', 'services/graph/dependency_graph.py',
     'get_symbol', 'call'):
        ('TRUE', 'Line 750: graph.get_symbol(target_symbol_id)'),
    ('services/temporal/dependency_tracker.py', 'services/graph/syntactic_context_classifier.py',
     'classify_syntactic_context', 'call'):
        ('TRUE', 'Line 733: ctx = classify_syntactic_context(...)'),
    ('services/temporal/dependency_tracker.py', 'services/graph/syntactic_context_classifier.py',
     'resolve_edge_type', 'call'):
        ('TRUE', 'Line 736: edge_type = resolve_edge_type(ctx, ...)'),
    ('services/temporal/breaking_change_detector.py', 'services/graph/dependency_graph.py',
     'get_dependents', 'call'):
        ('TRUE', 'Line 61: return graph.get_dependents(symbol_id)'),
    ('services/temporal/breaking_change_detector.py', 'services/graph/dependency_graph.py',
     'get_transitive_dependents', 'call'):
        ('TRUE', 'Line 79: return graph.get_transitive_dependents(...)'),
    ('services/temporal/breaking_change_detector.py', 'services/graph/dependency_graph.py',
     'get_symbol', 'call'):
        ('TRUE', 'Line 112: sym_data = graph.get_symbol(symbol_id)'),

    # Instantiation edge
    ('services/temporal/dependency_tracker.py', 'services/graph/syntactic_context_classifier.py',
     'FileASTCache', 'instantiation'):
        ('TRUE', 'Line 316: ast_cache = FileASTCache(max_size=4, telemetry=telemetry)'),

    # Type reference edges
    ('services/temporal/breaking_change_detector.py', 'services/graph/dependency_graph.py',
     'NetworkXDependencyGraph', 'type_reference'):
        ('TRUE', 'Lines 56,73,105: Union[DependencyGraph, NetworkXDependencyGraph] type hints'),
    ('services/temporal/dependency_tracker.py', 'services/graph/dependency_graph.py',
     'NetworkXDependencyGraph', 'type_reference'):
        ('TRUE', 'Line 213: Dict[str, NetworkXDependencyGraph] type annotation'),

    # False positives from tree-sitter - method calls that are intra-file
    ('services/graph/dependency_graph.py', 'services/temporal/dependency_tracker.py',
     '_extract_display_name', 'call'):
        ('FALSE', 'FALSE POSITIVE: _extract_display_name is defined in dependency_graph.py itself, '
         'not in dependency_tracker.py. Name collision between files.'),
    ('services/graph/dependency_graph.py', 'services/graph/syntactic_context_classifier.py',
     'clear', 'call'):
        ('FALSE', 'FALSE POSITIVE: self._subclasses_cache.clear() is dict.clear(), '
         'not FileASTCache.clear(). Name collision.'),
    ('services/scip/python_scip_extractor.py', 'services/temporal/dependency_tracker.py',
     '__init__', 'call'):
        ('FALSE', 'FALSE POSITIVE: super().__init__ calls base_scip_extractor.SCIPExtractor.__init__, '
         'not dependency_tracker.__init__. Tree-sitter name matching error.'),
}

# ─── Write CSV ─────────────────────────────────────────────────────────────
sorted_rels = sorted(all_relationships.values(),
                     key=lambda x: (x['source_file'], x['target_file'],
                                    x['relationship_type'], x['target_symbol']))

csv_path = os.path.join(BASE, 'comparison.csv')
with open(csv_path, 'w', newline='') as f:
    writer = csv.writer(f)
    writer.writerow([
        'relationship_id', 'source_file', 'source_symbol', 'source_line',
        'target_file', 'target_symbol', 'relationship_type',
        'scip_only', 'treesitter_only', 'combined_pipeline', 'llm_claude',
        'combined_edge_type', 'classification_source',
        'manually_verified', 'notes'
    ])

    for i, rel in enumerate(sorted_rels, 1):
        key = (rel['source_file'], rel['target_file'],
               rel['target_symbol'], rel['relationship_type'])
        verified = ''
        notes = rel.get('notes', '')
        if key in VERIFIED:
            verified, v_notes = VERIFIED[key]
            notes = v_notes

        writer.writerow([
            f'R{i:03d}',
            rel['source_file'],
            rel['source_symbol'],
            rel['source_line'],
            rel['target_file'],
            rel['target_symbol'],
            rel['relationship_type'],
            '✅' if rel['scip_only'] else '❌',
            '✅' if rel['treesitter_only'] else '❌',
            '✅' if rel['combined_pipeline'] else '❌',
            '✅' if rel['llm_claude'] else '❌',
            rel['combined_edge_type'],
            rel['classification_source'],
            verified,
            notes,
        ])

# ─── Summary Statistics ──────────────────────────────────────────────────
total = len(sorted_rels)
scip_count = sum(1 for r in sorted_rels if r['scip_only'])
ts_count = sum(1 for r in sorted_rels if r['treesitter_only'])
combined_count = sum(1 for r in sorted_rels if r['combined_pipeline'])
llm_count = sum(1 for r in sorted_rels if r['llm_claude'])

print(f"Generated {csv_path} with {total} relationships")
print(f"\nDetection Counts:")
print(f"  SCIP only:          {scip_count:3d} / {total}")
print(f"  Tree-sitter only:   {ts_count:3d} / {total}")
print(f"  Combined Pipeline:  {combined_count:3d} / {total}")
print(f"  LLM (Claude):       {llm_count:3d} / {total}")

# Verified counts
verified_true = sum(1 for k, v in VERIFIED.items() if v[0] == 'TRUE')
verified_false = sum(1 for k, v in VERIFIED.items() if v[0] == 'FALSE')
print(f"\nManual Verification: {verified_true} TRUE, {verified_false} FALSE POSITIVE")

# By type
by_type = defaultdict(lambda: {'total': 0, 'scip': 0, 'ts': 0, 'combined': 0, 'llm': 0})
for r in sorted_rels:
    t = r['relationship_type']
    by_type[t]['total'] += 1
    if r['scip_only']: by_type[t]['scip'] += 1
    if r['treesitter_only']: by_type[t]['ts'] += 1
    if r['combined_pipeline']: by_type[t]['combined'] += 1
    if r['llm_claude']: by_type[t]['llm'] += 1

print(f"\nBy relationship type:")
for t, c in sorted(by_type.items()):
    print(f"  {t:20s}: total={c['total']:3d} scip={c['scip']:3d} "
          f"ts={c['ts']:3d} combined={c['combined']:3d} llm={c['llm']:3d}")

# Agreement
all_four = sum(1 for r in sorted_rels
               if r['scip_only'] and r['treesitter_only']
               and r['combined_pipeline'] and r['llm_claude'])
at_least_three = sum(1 for r in sorted_rels
                     if sum([r['scip_only'], r['treesitter_only'],
                             r['combined_pipeline'], r['llm_claude']]) >= 3)
at_least_two = sum(1 for r in sorted_rels
                   if sum([r['scip_only'], r['treesitter_only'],
                           r['combined_pipeline'], r['llm_claude']]) >= 2)
only_one = sum(1 for r in sorted_rels
               if sum([r['scip_only'], r['treesitter_only'],
                       r['combined_pipeline'], r['llm_claude']]) == 1)

print(f"\nAgreement:")
print(f"  All 4 passes:    {all_four}")
print(f"  >= 3 passes:     {at_least_three}")
print(f"  >= 2 passes:     {at_least_two}")
print(f"  Only 1 pass:     {only_one}")
