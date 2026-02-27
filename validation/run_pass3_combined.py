#!/usr/bin/env python3
"""
Pass 3: Combined Pipeline (SCIP + Tree-sitter Enrichment)
Run the actual Portcullis production pipeline on target files.
"""
import sys
import os
import json
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'historepo_ai', 'src'))

import scip_pb2
from services.temporal.dependency_tracker import (
    DependencyTracker, canonicalize_scip_id, is_definition,
    create_dependency_graph,
)
from services.graph.syntactic_context_classifier import (
    FileASTCache, classify_syntactic_context, resolve_edge_type,
    resolve_enclosing_scope,
)
from services.graph.enrichment_telemetry import EnrichmentTelemetry
from services.graph.import_visibility import (
    build_file_to_package_map, build_import_file_pairs, ImportVisibilityFilter,
)
from services.scip.scip_symbol_parser import (
    determine_symbol_type, extract_display_name, parse_scip_symbol, SymbolType,
    get_enclosing_scope,
)
from models.edge_types import EdgeType

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

TARGET_FILES_SHORT = [
    'services/temporal/dependency_tracker.py',
    'services/graph/dependency_graph.py',
    'services/scip/python_scip_extractor.py',
    'services/graph/syntactic_context_classifier.py',
    'services/temporal/breaking_change_detector.py',
]

# Parse SCIP index
with open('/tmp/scip_validation.scip', 'rb') as f:
    index = scip_pb2.Index()
    index.ParseFromString(f.read())

# Convert protobuf index to dict format expected by DependencyTracker
def pb_to_dict(index):
    """Convert protobuf Index to dict format."""
    docs = []
    for doc in index.documents:
        occurrences = []
        for occ in doc.occurrences:
            occ_dict = {
                'symbol': occ.symbol,
                'symbol_roles': occ.symbol_roles,
                'range': list(occ.range),
            }
            occurrences.append(occ_dict)

        symbols = []
        for sym in doc.symbols:
            sym_dict = {
                'symbol': sym.symbol,
                'documentation': list(sym.documentation),
            }
            if sym.relationships:
                sym_dict['relationships'] = [
                    {
                        'symbol': r.symbol,
                        'is_reference': r.is_reference,
                        'is_implementation': r.is_implementation,
                        'is_type_definition': r.is_type_definition,
                        'is_definition': r.is_definition,
                    }
                    for r in sym.relationships
                ]
            symbols.append(sym_dict)

        docs.append({
            'relative_path': doc.relative_path,
            'occurrences': occurrences,
            'symbols': symbols,
            'language': doc.language,
        })

    return {
        'documents': docs,
        'metadata': {
            'version': index.metadata.version if index.metadata else 1,
        },
    }


index_dict = pb_to_dict(index)
print(f"Converted index: {len(index_dict['documents'])} documents")

# Run the pipeline's _build_graph_from_index directly
# We need to create a minimal DependencyTracker, so mock the git_service

class MockGitService:
    class MockRepo:
        working_dir = '/home/user/portcullis_ai/historepo_ai'
    repo = MockRepo()

tracker = DependencyTracker(MockGitService(), None)

# VALIDATION NOTE: scip-python was run from the historepo_ai/ subdirectory for this
# analysis, which causes it to pick up the project name from pyproject.toml/setup.cfg
# (producing "historepository-ai" as the package manager field). In production the
# indexing is done from the repository root, so symbols get the "." convention that
# _is_local_project_symbol() expects. We auto-detect the actual package name from
# the SCIP index and patch accordingly so the rest of the pipeline runs normally.

# Auto-detect the local package name from the first definition symbol in the index
detected_pkg = None
for doc in index_dict['documents']:
    for occ in doc['occurrences']:
        sym = occ.get('symbol', '')
        if sym.startswith('scip-python python ') and not sym.startswith('scip-python python python-stdlib'):
            # Extract the third token (package/manager field)
            parts = sym.split(' ', 4)
            if len(parts) >= 4 and parts[2] != '.':
                detected_pkg = parts[2]
                break
    if detected_pkg:
        break

if detected_pkg:
    original_is_local = tracker._is_local_project_symbol

    def patched_is_local(symbol_id):
        if symbol_id.startswith(f"scip-python python {detected_pkg}"):
            return True
        return original_is_local(symbol_id)

    tracker._is_local_project_symbol = patched_is_local

pipeline_finding = (
    f"NOTE: scip-python was invoked from a subdirectory, producing package name "
    f"'{detected_pkg}' instead of '.'. Patched _is_local_project_symbol() to accept "
    f"'{detected_pkg}' for this validation run. In production, indexing from the repo "
    f"root produces '.' and no patch is needed."
)
print(f"\n*** {pipeline_finding}")

# Build graph using the actual pipeline
repo_root = '/home/user/portcullis_ai/historepo_ai'
graph = tracker._build_graph_from_index(index_dict, "validation", source_root=repo_root)

print(f"\nGraph built: {graph.total_nodes} symbols, {graph.total_edges} edges")

# Determine prefix
prefix = 'src/'  # Based on SCIP document paths

TARGET_FILES_FULL = [prefix + f for f in TARGET_FILES_SHORT]

# Extract symbols in target files
symbols = []
for sym_id, sym_data in graph.iter_symbols():
    file_path = sym_data.get('file_path', '')
    if any(tf in file_path for tf in TARGET_FILES_SHORT):
        short_path = file_path
        # Strip prefix if present
        for p in ['src/', 'historepo_ai/src/']:
            if short_path.startswith(p):
                short_path = short_path[len(p):]
        symbols.append({
            'file': short_path,
            'name': sym_data.get('display_name', ''),
            'type': sym_data.get('category', 'unknown'),
            'line': sym_data.get('line_number', 0),
            'scip_id': sym_id,
        })

print(f"Target file symbols: {len(symbols)}")

# Extract cross-file edges between target files
cross_file_edges = []
for source_id, target_id, edge_data in graph.iter_dependencies():
    source_data = graph.get_symbol(source_id)
    target_data = graph.get_symbol(target_id)
    if source_data and target_data:
        sf = source_data.get('file_path', '')
        tf = target_data.get('file_path', '')
        # Cross-file edges only
        if sf != tf and any(t in sf for t in TARGET_FILES_SHORT) and any(t in tf for t in TARGET_FILES_SHORT):
            # Clean up paths
            sf_clean = sf
            tf_clean = tf
            for p in ['src/', 'historepo_ai/src/']:
                if sf_clean.startswith(p):
                    sf_clean = sf_clean[len(p):]
                if tf_clean.startswith(p):
                    tf_clean = tf_clean[len(p):]

            cross_file_edges.append({
                'source_file': sf_clean,
                'source_symbol': source_data.get('display_name', ''),
                'source_line': source_data.get('line_number', 0),
                'target_file': tf_clean,
                'target_symbol': target_data.get('display_name', ''),
                'relationship': edge_data.get('dependency_type', 'unknown'),
                'edge_type': edge_data.get('dependency_type', 'unknown'),
                'classification_source': edge_data.get('classification_source', 'unknown'),
            })

# Deduplicate
seen = set()
unique_edges = []
for e in cross_file_edges:
    key = (e['source_file'], e['source_symbol'], e['target_file'],
           e['target_symbol'], e['edge_type'])
    if key not in seen:
        seen.add(key)
        unique_edges.append(e)

result = {
    'pass': 'Pass 3: Combined Pipeline (SCIP + Tree-sitter)',
    'findings': [pipeline_finding],
    'symbols': symbols,
    'cross_file_edges': unique_edges,
    'stats': {
        'total_symbols_in_graph': graph.total_nodes,
        'total_edges_in_graph': graph.total_edges,
        'target_symbols': len(symbols),
        'target_cross_file_edges': len(unique_edges),
        'symbols_per_file': {},
        'edges_per_source_file': {},
        'classification_source_distribution': {},
        'edge_type_distribution': {},
    },
}

for sym in symbols:
    f = sym['file']
    result['stats']['symbols_per_file'][f] = result['stats']['symbols_per_file'].get(f, 0) + 1

for e in unique_edges:
    f = e['source_file']
    result['stats']['edges_per_source_file'][f] = result['stats']['edges_per_source_file'].get(f, 0) + 1

    cs = e.get('classification_source', 'unknown')
    result['stats']['classification_source_distribution'][cs] = result['stats']['classification_source_distribution'].get(cs, 0) + 1

    et = e.get('edge_type', 'unknown')
    result['stats']['edge_type_distribution'][et] = result['stats']['edge_type_distribution'].get(et, 0) + 1

with open('/home/user/portcullis_ai/validation/pass3_combined_pipeline.json', 'w') as f:
    json.dump(result, f, indent=2)

print(f"\n=== Pass 3 Results ===")
print(f"Total symbols in graph: {graph.total_nodes}")
print(f"Total edges in graph: {graph.total_edges}")
print(f"Target file symbols: {len(symbols)}")
print(f"Target cross-file edges: {len(unique_edges)}")
print(f"\nSymbols per file:")
for f, count in result['stats']['symbols_per_file'].items():
    print(f"  {f}: {count}")
print(f"\nEdges per source file:")
for f, count in result['stats']['edges_per_source_file'].items():
    print(f"  {f}: {count}")
print(f"\nClassification source distribution:")
for cs, count in result['stats']['classification_source_distribution'].items():
    print(f"  {cs}: {count}")
print(f"\nEdge type distribution:")
for et, count in result['stats']['edge_type_distribution'].items():
    print(f"  {et}: {count}")
print(f"\nSample edges:")
for e in unique_edges[:30]:
    print(f"  [{e['edge_type']}|{e['classification_source']}] "
          f"{e['source_file']}:{e['source_line']} {e['source_symbol']} -> "
          f"{e['target_file']} {e['target_symbol']}")
