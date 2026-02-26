#!/usr/bin/env python3
"""
Pass 1: SCIP-Only Analysis
Extract raw symbols and cross-file references from SCIP index for target files.
"""
import sys
import os
import json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'historepo_ai', 'src'))
import scip_pb2
from services.scip.scip_symbol_parser import (
    determine_symbol_type, extract_display_name, parse_scip_symbol, SymbolType
)

# Parse SCIP index
with open('/tmp/scip_validation.scip', 'rb') as f:
    index = scip_pb2.Index()
    index.ParseFromString(f.read())

# Print all document paths to find the right prefix
print("=== All document paths ===")
for doc in index.documents:
    print(f"  {doc.relative_path}")

TARGET_FILES_SHORT = [
    'services/temporal/dependency_tracker.py',
    'services/graph/dependency_graph.py',
    'services/scip/python_scip_extractor.py',
    'services/graph/syntactic_context_classifier.py',
    'services/temporal/breaking_change_detector.py',
]

# Determine actual prefix used in SCIP documents
prefix = ""
for doc in index.documents:
    for tf in TARGET_FILES_SHORT:
        if doc.relative_path.endswith(tf):
            actual = doc.relative_path
            prefix = actual[:actual.index(tf)]
            break
    if prefix:
        break

print(f"\n=== Detected prefix: '{prefix}' ===")
TARGET_FILES = [prefix + f for f in TARGET_FILES_SHORT]
print(f"Target files: {TARGET_FILES}")

# Build definition map: symbol_id -> (file, line, col, name, type)
definition_map = {}
for doc in index.documents:
    for occ in doc.occurrences:
        if occ.symbol_roles & 1:  # Definition bit
            sym_type = determine_symbol_type(occ.symbol)
            name = extract_display_name(occ.symbol)
            line = occ.range[0] + 1 if len(occ.range) >= 1 else 0
            col = occ.range[1] if len(occ.range) >= 2 else 0
            definition_map[occ.symbol] = {
                'file': doc.relative_path,
                'line': line,
                'col': col,
                'name': name,
                'type': sym_type.value,
            }

# Extract symbols and cross-file edges for target files
symbols = []
cross_file_edges = []
all_refs = []

for doc in index.documents:
    if doc.relative_path not in TARGET_FILES:
        continue

    short_path = doc.relative_path.replace(prefix, '')

    for occ in doc.occurrences:
        sym_type = determine_symbol_type(occ.symbol)
        name = extract_display_name(occ.symbol)
        line = occ.range[0] + 1 if len(occ.range) >= 1 else 0
        col = occ.range[1] if len(occ.range) >= 2 else 0

        is_definition = bool(occ.symbol_roles & 1)
        is_import = bool(occ.symbol_roles & 2)
        is_read = bool(occ.symbol_roles & 8)

        if is_definition:
            symbols.append({
                'file': short_path,
                'name': name,
                'type': sym_type.value,
                'line': line,
                'scip_id': occ.symbol,
            })

        # Check for cross-file references
        if not is_definition and occ.symbol in definition_map:
            def_info = definition_map[occ.symbol]
            def_file = def_info['file']

            # Cross-file: reference in this file, definition in another target file
            if def_file != doc.relative_path and def_file in TARGET_FILES:
                def_short = def_file.replace(prefix, '')
                relationship = "import" if is_import else "reference"

                cross_file_edges.append({
                    'source_file': short_path,
                    'source_symbol': name,
                    'source_line': line,
                    'target_file': def_short,
                    'target_symbol': def_info['name'],
                    'target_line': def_info['line'],
                    'relationship': relationship,
                    'source_scip_id': occ.symbol,
                    'symbol_roles': occ.symbol_roles,
                })

# Also check cross-file edges where target is outside target files but
# definition is in target files
for doc in index.documents:
    if doc.relative_path in TARGET_FILES:
        continue  # already handled above

    for occ in doc.occurrences:
        if occ.symbol_roles & 1:  # Skip definitions
            continue

        if occ.symbol in definition_map:
            def_info = definition_map[occ.symbol]
            if def_info['file'] in TARGET_FILES:
                # Reference from non-target file to target file definition
                # We'll skip these as we focus on inter-target-file edges
                pass

# Deduplicate edges
seen_edges = set()
unique_edges = []
for edge in cross_file_edges:
    key = (edge['source_file'], edge['source_symbol'], edge['source_line'],
           edge['target_file'], edge['target_symbol'], edge['relationship'])
    if key not in seen_edges:
        seen_edges.add(key)
        unique_edges.append(edge)

# Remove scip_id and symbol_roles from output for cleanliness
output_edges = []
for e in unique_edges:
    output_edges.append({
        'source_file': e['source_file'],
        'source_symbol': e['source_symbol'],
        'source_line': e['source_line'],
        'target_file': e['target_file'],
        'target_symbol': e['target_symbol'],
        'relationship': e['relationship'],
    })

result = {
    'pass': 'Pass 1: SCIP Only',
    'symbols': symbols,
    'cross_file_edges': output_edges,
    'stats': {
        'total_symbols': len(symbols),
        'total_cross_file_edges': len(output_edges),
        'symbols_per_file': {},
        'edges_per_source_file': {},
    }
}

# Compute per-file stats
for sym in symbols:
    f = sym['file']
    result['stats']['symbols_per_file'][f] = result['stats']['symbols_per_file'].get(f, 0) + 1

for edge in output_edges:
    f = edge['source_file']
    result['stats']['edges_per_source_file'][f] = result['stats']['edges_per_source_file'].get(f, 0) + 1

with open('/home/user/portcullis_ai/validation/pass1_scip_only.json', 'w') as f:
    json.dump(result, f, indent=2)

print(f"\n=== Pass 1 Results ===")
print(f"Total symbols: {len(symbols)}")
print(f"Total cross-file edges: {len(output_edges)}")
print(f"\nSymbols per file:")
for f, count in result['stats']['symbols_per_file'].items():
    print(f"  {f}: {count}")
print(f"\nCross-file edges per source file:")
for f, count in result['stats']['edges_per_source_file'].items():
    print(f"  {f}: {count}")
print(f"\nSample edges:")
for edge in output_edges[:20]:
    print(f"  [{edge['relationship']}] {edge['source_file']}:{edge['source_line']} "
          f"{edge['source_symbol']} -> {edge['target_file']} {edge['target_symbol']}")
