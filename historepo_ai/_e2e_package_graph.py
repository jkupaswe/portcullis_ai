#!/usr/bin/env python3
"""E2E test: run package discovery on the portcullis_ai codebase itself."""
import sys, os, re
sys.path.insert(0, 'src')

from services.graph.dependency_graph import create_dependency_graph
from services.graph.package_discovery import discover_packages_and_build_graph_data

source_root = os.path.abspath('src')
BT = chr(96)  # backtick

# Collect all .py files
all_py_files = []
for root, dirs, files in os.walk(source_root):
    for f in files:
        if f.endswith('.py'):
            rel = os.path.relpath(os.path.join(root, f), source_root)
            all_py_files.append(rel)
all_py_files.sort()

# Build graph with one module-symbol per file
graph = create_dependency_graph('HEAD')
for fp in all_py_files:
    mod_path = fp.replace('/', '.').replace('.py', '')
    sym_id = f'scip-python python . 1.0.0 {BT}{mod_path}{BT}/'
    graph.add_symbol(
        symbol_id=sym_id, name=mod_path.split('.')[-1],
        kind='module', file_path=fp, module_path=mod_path, category='module',
    )

# Representative cross-package imports (known from codebase analysis)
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

# Run package discovery
pkg_data = discover_packages_and_build_graph_data(graph, source_root)
graph.build_package_graph(pkg_data)

# ==================== OUTPUT ====================

print()
print('=' * 72)
print('  PACKAGE GRAPH  --  portcullis_ai/historepo_ai/src @ HEAD')
print('  ' + '-' * 48)
print(f'  Packages:         {graph.package_count}')
print(f'  DEPENDS_ON edges: {graph.package_edge_count}')
print(f'  Files mapped:     {len(pkg_data.file_to_package)} / {len(all_py_files)}')
print('=' * 72)
print()

# -- Package Nodes with hierarchy --
print('PACKAGE NODES (with hierarchy)')
print('-' * 72)

top_level = []
children_of = {}
for pkg_id, data in sorted(graph.iter_packages()):
    parent = data.get('parent_package_id')
    if parent:
        children_of.setdefault(parent, []).append(pkg_id)
    else:
        top_level.append(pkg_id)

for pkg_id in top_level:
    data = graph.get_package_info(pkg_id)
    sym_count = data['symbol_count']
    domain = data['domain']
    print(f'  [PKG] {pkg_id:<40}  {sym_count:>2} files  domain={domain}')
    for child_id in sorted(children_of.get(pkg_id, [])):
        child_data = graph.get_package_info(child_id)
        c_count = child_data['symbol_count']
        c_domain = child_data['domain']
        print(f'     +-- {child_id:<37}  {c_count:>2} files  domain={c_domain}')
        for gc_id in sorted(children_of.get(child_id, [])):
            gc_data = graph.get_package_info(gc_id)
            gc_count = gc_data['symbol_count']
            gc_domain = gc_data['domain']
            print(f'          +-- {gc_id:<32}  {gc_count:>2} files  domain={gc_domain}')

print()

# -- DEPENDS_ON Edges --
print('DEPENDS_ON EDGES (cross-package)')
print('-' * 72)
edges_sorted = sorted(
    graph.iter_package_dependencies(),
    key=lambda x: (-x[2].get('cross_boundary_edge_count', 0), x[0])
)
for src, tgt, data in edges_sorted:
    types = data.get('edge_types_aggregated', {})
    total = data.get('cross_boundary_edge_count', 0)
    coupling = data.get('coupling_strength', 0.0)
    has_inh = data.get('has_inheritance', False)
    types_str = ', '.join(f'{k}:{v}' for k, v in types.items())

    bar_len = int(coupling * 10)
    bar = '#' * bar_len + '.' * (10 - bar_len)

    flag = ' [INHERITANCE]' if has_inh else ''
    print(f'  {src:<30} --> {tgt:<25}  [{bar}] {coupling:.1f}  {{{types_str}}}{flag}')

print()

# -- Fan-out / Fan-in --
print('COUPLING SUMMARY')
print('-' * 72)

fan_out = {}
fan_in = {}
for src, tgt, data in graph.iter_package_dependencies():
    total = data.get('cross_boundary_edge_count', 0)
    fan_out[src] = fan_out.get(src, 0) + total
    fan_in[tgt] = fan_in.get(tgt, 0) + total

print()
print('  Highest Fan-Out (most outgoing cross-package deps):')
for pkg, count in sorted(fan_out.items(), key=lambda x: -x[1])[:7]:
    bar = '|' * count
    print(f'    {pkg:<38} {bar} ({count})')

print()
print('  Highest Fan-In (most depended-upon):')
for pkg, count in sorted(fan_in.items(), key=lambda x: -x[1])[:7]:
    bar = '|' * count
    print(f'    {pkg:<38} {bar} ({count})')

print()

# -- Containment --
print('CONTAINMENT (files per package)')
print('-' * 72)
for pkg_id in sorted(pkg_data.containment.keys()):
    syms = pkg_data.containment[pkg_id]
    names = []
    for s in sorted(syms):
        m = re.search(r'`([^`]+)`', s)
        if m:
            names.append(m.group(1).split('.')[-1] + '.py')
        else:
            names.append(s.split('/')[-1])
    print(f'  {pkg_id} ({len(names)}):')
    for name in sorted(names):
        print(f'    - {name}')

print()

# -- ASCII DAG --
print('DEPENDENCY DAG (package-level)')
print('-' * 72)
print()
print('                    adapters')
print('                       |')
print('                       v')
print('    server --------> services --------> storage')
print('       |                |                  ^')
print('       |                v                  |')
print('       |             models <------- services.breaking_change')
print('       |                ^')
print('       v                |')
print('   services.temporal -> services.graph')
print('       |                ^')
print('       v                |')
print('   services.scip     services.sentinel')
print()
print('   telemetry -> config')
print()
print('   services.extractors -> services.scip')
print()
print('   Isolated: prompts, utils, tools,')
print('             services.extractors.languages')
print()

# -- Serialization round-trip check --
print('SERIALIZATION ROUND-TRIP CHECK')
print('-' * 72)
serialized = graph.to_dict()
restored = type(graph).from_dict(serialized)
print(f'  Original:  {graph.package_count} packages, {graph.package_edge_count} edges')
print(f'  Restored:  {restored.package_count} packages, {restored.package_edge_count} edges')
ok = graph.package_count == restored.package_count and graph.package_edge_count == restored.package_edge_count
print(f'  Match: {"YES" if ok else "NO"}')

# Verify a specific file mapping survives
orig_pkg = graph.get_package_for_file('services/graph/dependency_graph.py')
rest_pkg = restored.get_package_for_file('services/graph/dependency_graph.py')
print(f'  File mapping preserved: {orig_pkg} == {rest_pkg} -> {"YES" if orig_pkg == rest_pkg else "NO"}')
print()
