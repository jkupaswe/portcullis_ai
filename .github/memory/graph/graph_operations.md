# Graph Operations Memory

## Critical Learnings from Graph & Dependency Implementation

### 1. Graph Architecture Overview

The dependency graph system has multiple layers:

```
RustworkxDependencyGraph (primary implementation - uses rustworkx or networkx)
    ↓
NetworkXDependencyGraph = RustworkxDependencyGraph  # Alias for backward compat
    ↓
IncrementalDependencyGraph (wraps RustworkxDependencyGraph with copy-on-write)
    ↓
CommitGraphManager (manages per-commit graph snapshots + persistence)
```

**Key files:**
- `services/graph/dependency_graph.py` - Core graph implementation
- `services/graph/incremental_dependency_graph.py` - Copy-on-write wrapper + GraphDelta
- `services/graph/commit_graph_manager.py` - Per-commit snapshot management + persistence
- `services/temporal/dependency_tracker.py` - SCIP → graph ingestion with architectural filtering

---

### 2. Architectural Symbol Filtering (CRITICAL)

**Only these categories are included in the dependency graph:**

```python
ARCHITECTURAL_CATEGORIES = frozenset({'module', 'class', 'function', 'method'})
```

**Excluded (implementation details):**
- `parameter` - Function/method parameters
- `variable` - Local/instance variables
- `local` - Block-scoped variables
- `constant` - Configuration values
- `property` - Class attributes

**Filtering happens at INGESTION time** in `DependencyTracker._build_graph_from_index()`, so all graph queries return clean results without additional filtering.

```python
def is_architectural_symbol(category: str, symbol_id: str = "") -> bool:
    if category not in ARCHITECTURAL_CATEGORIES:
        return False
    # Also check for local project symbols
    if symbol_id:
        is_local = (
            symbol_id.startswith("scip-python python local") or
            symbol_id.startswith("scip-python python . ")
        )
        if not is_local:
            return False
    return True
```

---

### 3. Dependency Edge Format Mismatch (BUG FIX)

**Problem we solved:** Dependency edges had `source_symbol` in display name format (`app.<module>`) while `indexed.symbols` used full SCIP IDs (`scip-python python . 1.0.0 \`app\`/`).

**Root cause:** `_find_enclosing_symbol()` was returning display names, but filtering compared against full SCIP IDs.

**Solution:** Use `_find_enclosing_symbol_scip_id()` that returns full SCIP IDs, with `_make_module_symbol_id()` as fallback:

```python
def _find_enclosing_symbol_scip_id(self, definitions: List[Dict], line: int, file_path: str) -> Optional[str]:
    """Returns FULL SCIP ID of enclosing definition."""
    for defn in definitions:
        if defn["start_line"] <= line:
            symbol_id = defn["symbol"]  # Already full SCIP ID
            if "().(" in symbol_id:  # Skip parameters
                continue
            return symbol_id
    return None

def _make_module_symbol_id(self, file_path: str) -> str:
    """Create SCIP-style module symbol ID."""
    module_path = file_path.replace("/", ".").replace("\\", ".").rstrip(".py")
    return f"scip-python python . 1.0.0 `{module_path}`/"
```

---

### 4. Graph Access Pattern in TemporalSCIPService

The `_nx_dependency_graph` attribute holds a `RustworkxDependencyGraph`. It may not be in memory, requiring a fallback chain:

```python
# Step 1: Try in-memory graph first
nx_graph = getattr(temporal_service, '_nx_dependency_graph', None)

# Step 2: If not in memory, try loading via get_temporal_context()
if not nx_graph:
    context = await temporal_service.get_temporal_context()
    nx_graph = getattr(temporal_service, '_nx_dependency_graph', None)

# Step 3: If still not available, build from cached index
if not nx_graph:
    head_commit = temporal_service.git_service.get_current_commit()
    graph = await temporal_service._dependency_tracker.build_graph_at_commit(head_commit)
    temporal_service._nx_dependency_graph = graph

# Step 4: Last resort - run minimal analysis
if not nx_graph:
    await temporal_service.analyze_repository(max_commits=1, incremental=True)
    nx_graph = temporal_service._nx_dependency_graph
```

---

### 5. get_dependency_metrics() Implementation

```python
async def get_dependency_metrics(self) -> Dict[str, Any]:
    """Get dependency metrics with fallback to load/build graph if not available."""
    
    # Step 1: Try in-memory graph
    if self._nx_dependency_graph and self._nx_dependency_graph.total_nodes > 0:
        return self._extract_metrics_from_graph(self._nx_dependency_graph)
    
    # Step 2: Try loading from storage via get_temporal_context()
    context = await self.get_temporal_context()
    if not context.get('error') and self._nx_dependency_graph:
        return self._extract_metrics_from_graph(self._nx_dependency_graph)
    
    # Step 3: Build from cached index at HEAD
    head_commit = self.git_service.get_current_commit()
    cached_index = await self.store.get_index(self.repo_id, head_commit)
    if cached_index:
        graph = await self._dependency_tracker.build_graph_at_commit(head_commit)
        self._nx_dependency_graph = graph
        return self._extract_metrics_from_graph(graph)
    
    # Step 4: Run minimal analysis
    await self.analyze_repository(max_commits=1, incremental=True)
    if self._nx_dependency_graph:
        return self._extract_metrics_from_graph(self._nx_dependency_graph)
    
    # Step 5: Return empty metrics with error
    return {"error": "No dependency graph available", ...}
```

---

### 6. CouplingMetrics Data Structure

**Critical Bug Fixed:** `get_coupling_metrics()` returns a `CouplingMetrics` dataclass where `most_depended_on` and `most_dependent` are **already formatted as dicts**, not symbol IDs.

**Wrong approach** (causes `unhashable type: 'dict'`):
```python
# BAD - metrics.most_depended_on contains dicts, not strings!
for s in metrics.most_depended_on:
    graph.get_display_name(s)  # FAILS - s is a dict
```

**Correct approach:**
```python
def _extract_metrics_from_graph(self, graph: RustworkxDependencyGraph) -> Dict[str, Any]:
    metrics = graph.get_coupling_metrics()
    
    # most_depended_on and most_dependent are ALREADY formatted dicts
    return {
        "total_symbols": metrics.total_symbols,
        "total_dependencies": metrics.total_dependencies,
        "average_in_degree": metrics.average_in_degree,
        "average_out_degree": metrics.average_out_degree,
        "max_in_degree": metrics.max_in_degree,
        "max_out_degree": metrics.max_out_degree,
        # Already dicts - just slice
        "most_depended_on": metrics.most_depended_on[:10],
        "most_dependent": metrics.most_dependent[:10],
        # hotspots are symbol IDs - need formatting
        "hotspots": [
            {"symbol": s, "display_name": graph.get_display_name(s), 
             "dependents": len(graph.get_dependents(s))}
            for s in graph.find_hotspots(threshold_std=1.5)[:10]
        ]
    }
```

---

### 7. Graph Persistence (CommitGraphManager)

**Key insight:** Graphs are persisted to local storage for later retrieval without rebuilding.

**Storage location:** `.historepo/{repo_id}/commit_graphs/{commit[:12]}.graph.json.gz`

**Persistence flow:**
```python
# In CommitGraphManager.build_graph_from_scratch() or build_graph_incrementally():
await self._cache_graph(commit_hash, graph)  # LRU in-memory cache
await self._persist_graph(commit_hash, graph)  # Compressed JSON to disk

# _persist_graph implementation:
async def _persist_graph(self, commit_hash: str, graph: IncrementalDependencyGraph):
    if not self.store:
        return
    graph_dict = graph.to_dict()
    success = await self.store.save_commit_graph(self.repo_id, commit_hash, graph_dict)
```

**Loading flow:**
```python
async def _load_graph_from_storage(self, commit_hash: str) -> Optional[IncrementalDependencyGraph]:
    graph_dict = await self.store.load_commit_graph(self.repo_id, commit_hash)
    if not graph_dict:
        return None
    return IncrementalDependencyGraph.from_dict(graph_dict)
```

---

### 8. Single Commit Dependency Graph (BUG FIX)

**Problem:** `_track_dependency_evolution()` required 2+ commits to build a graph.

**Reality:** Dependencies exist within a single commit. A snapshot graph is valid.

**Solution:** Handle `len(commits) == 1` as a special case:

```python
async def _track_dependency_evolution(self, commits, indexed_commits):
    if len(commits) == 1:
        commit_hash = commits[0]
        indexed = indexed_commits.get(commit_hash)
        
        current_graph = create_incremental_graph(commit_hash=commit_hash)
        
        if indexed:
            filtered_symbols, filtered_deps = self._filter_symbols_and_dependencies(
                indexed.symbols, indexed.dependencies
            )
            
            if self._commit_graph_manager:
                current_graph = await self._commit_graph_manager.build_graph_from_scratch(
                    commit_hash=commit_hash,
                    symbols=filtered_symbols,
                    dependencies=filtered_deps
                )
            # ... in-memory fallback
        
        self._current_commit_graph = current_graph
        self._nx_dependency_graph = current_graph._graph
        
        return current_graph, [{"commit": commit_hash, "nodes": ..., "edges": ...}]
    
    # Multi-commit path with deltas...
```

---

### 9. GraphDelta for Incremental Updates

```python
@dataclass
class GraphDelta:
    symbols_added: List[SymbolSnapshot]
    symbols_removed: List[SymbolSnapshot]
    symbols_modified: List[Tuple[SymbolSnapshot, SymbolSnapshot]]
    dependencies_added: List[DependencyEdge]
    dependencies_removed: List[DependencyEdge]
    
    @property
    def has_changes(self) -> bool:
        return bool(
            self.symbols_added or self.symbols_removed or 
            self.symbols_modified or self.dependencies_added or 
            self.dependencies_removed
        )
```

**Computing deltas:**
```python
def _compute_graph_delta_from_filtered(self, prev_commit, prev_symbols, prev_deps,
                                        curr_commit, curr_symbols, curr_deps) -> GraphDelta:
    prev_ids = set(prev_symbols.keys())
    curr_ids = set(curr_symbols.keys())
    
    symbols_added = [curr_symbols[s] for s in curr_ids - prev_ids]
    symbols_removed = [prev_symbols[s] for s in prev_ids - curr_ids]
    symbols_modified = [(prev_symbols[s], curr_symbols[s]) 
                        for s in prev_ids & curr_ids 
                        if self._symbol_changed(prev_symbols[s], curr_symbols[s])]
    
    prev_dep_keys = {(e.source_symbol, e.target_symbol): e for e in prev_deps}
    curr_dep_keys = {(e.source_symbol, e.target_symbol): e for e in curr_deps}
    
    dependencies_added = [curr_dep_keys[k] for k in set(curr_dep_keys) - set(prev_dep_keys)]
    dependencies_removed = [prev_dep_keys[k] for k in set(prev_dep_keys) - set(curr_dep_keys)]
    
    return GraphDelta(...)
```

---

### 10. Key Methods on RustworkxDependencyGraph

| Method | Returns | Notes |
|--------|---------|-------|
| `add_symbol(symbol_id, name, kind, ...)` | `int` (index) | Adds node to graph |
| `add_dependency(source, target, type, ...)` | `bool` | Both nodes must exist |
| `get_coupling_metrics()` | `CouplingMetrics` | `most_depended_on` contains dicts |
| `find_hotspots(threshold_std)` | `List[str]` | Returns symbol IDs |
| `find_circular_dependencies(limit)` | `List[Tuple[str, str]]` | Edge pairs |
| `get_dependents(symbol_id)` | `List[str]` | Symbols that depend on this |
| `get_dependencies(symbol_id)` | `List[str]` | Symbols this depends on |
| `get_display_name(symbol_id)` | `str` | Human-friendly name |
| `analyze_impact(symbol_id)` | `ImpactAnalysis` | Full impact analysis |
| `to_dict()` | `Dict[str, Any]` | Serialization |
| `from_dict(data)` | `RustworkxDependencyGraph` | Deserialization |
| `iter_symbols()` | `Iterator[Tuple[str, Dict]]` | All symbols with data |
| `iter_dependencies()` | `Iterator[Tuple[str, str, Dict]]` | All edges with data |

---

### 11. Dependency Filtering Debug Diagnostics

When dependencies are unexpectedly filtered out, use:

```python
def _filter_symbols_and_dependencies(self, symbols, dependencies):
    # ... filtering logic ...
    
    print(f"[ArchFilter] Filtered symbols: {len(symbols)} -> {len(filtered_symbols)}")
    print(f"[ArchFilter] Filtered deps: {len(dependencies)} -> {len(filtered_deps)}")
    print(f"[ArchFilter]   kept={stats['kept']}, source_missing={stats['source_missing']}, "
          f"target_missing={stats['target_missing']}, both_missing={stats['both_missing']}")
    
    if len(filtered_deps) == 0 and len(dependencies) > 0:
        # DEBUG: Show format comparison
        sample_deps = list(dependencies)[:3]
        sample_symbols = list(allowed_symbol_ids)[:3]
        print(f"[ArchFilter]   Sample dependency sources: {[e.source_symbol[:60] for e in sample_deps]}")
        print(f"[ArchFilter]   Sample symbol IDs: {[s[:60] for s in sample_symbols]}")
```

---

### 12. Evolution Tracking Formats

**Old format (event-based):**
```python
{'type': 'dependency_added', 'source': '...', 'target': '...'}
{'type': 'dependency_removed', 'source': '...', 'target': '...'}
```

**New format (snapshot-based):**
```python
{'commit': 'abc123', 'nodes': 2453, 'edges': 709}
{'commit': 'def456', 'nodes': 2455, 'edges': 712}
```

The `_analyze_evolution_patterns()` method handles both formats:

```python
async def _analyze_evolution_patterns(self, evolution, timelines):
    has_type = any(isinstance(e, dict) and "type" in e for e in evolution)
    
    if has_type:
        # Legacy event-based logic
        add_count = sum(1 for e in evolution if e.get("type") == "dependency_added")
        remove_count = sum(1 for e in evolution if e.get("type") == "dependency_removed")
    else:
        # Snapshot-based: compute edge deltas
        edge_deltas = []
        prev = None
        for e in evolution:
            if prev:
                edge_deltas.append(e.get("edges", 0) - prev.get("edges", 0))
            prev = e
```

---

### 13. Type Hints and Imports

Always use the correct types:

```python
from services.graph import (
    RustworkxDependencyGraph,
    NetworkXDependencyGraph,  # Alias for RustworkxDependencyGraph
    create_dependency_graph,
    IncrementalDependencyGraph,
    GraphDelta,
    create_incremental_graph,
    CommitGraphManager,
    CouplingMetrics,
    ImpactAnalysis,
    ARCHITECTURAL_CATEGORIES,
    is_architectural_symbol,
    HAS_GRAPH_LIBRARY,
)
```

**NOT** `nx.DiGraph` - that's the internal implementation detail.

---

### 14. LRU Cache for Commit Graphs

```python
class CommitGraphManager:
    def __init__(self, repo_id: str, store: SCIPStore):
        self._graph_cache: Dict[str, IncrementalDependencyGraph] = {}
        self._cache_max_size = 10  # Keep last N graphs in memory
        self._cache_order: List[str] = []  # Track access order for LRU
    
    async def _cache_graph(self, commit_hash: str, graph: IncrementalDependencyGraph):
        # Evict oldest if at capacity
        while len(self._graph_cache) >= self._cache_max_size:
            if self._cache_order:
                oldest = self._cache_order.pop(0)
                self._graph_cache.pop(oldest, None)
        
        self._graph_cache[commit_hash] = graph
        self._cache_order.append(commit_hash)
```

---

### 15. Common Issues and Solutions

| Issue | Cause | Solution |
|-------|-------|----------|
| "0 deps after filtering" | Source/target symbol ID format mismatch | Use `_find_enclosing_symbol_scip_id()` for full SCIP IDs |
| `'type' KeyError` in evolution | Old code expecting event format, new code using snapshot format | Handle both formats in `_analyze_evolution_patterns()` |
| "No dependency graph available" | Graph not in memory, not persisted | Use fallback chain: memory → storage → build from index |
| `unhashable type: 'dict'` | Treating `most_depended_on` items as strings | They're already dicts - just slice them |
| Single commit fails | Code required 2+ commits for evolution | Handle `len(commits) == 1` as snapshot case |
| Graph not persisted | `_persist_graph` was a stub | Implement with `store.save_commit_graph()` |

---

### 16. Package Graph (Option B: Separate Graph)

The package graph is a separate Rustworkx/NetworkX DiGraph stored in
`_package_graph`, parallel to `_inheritance_graph`. It contains:

- **PACKAGE nodes**: One per discovered package (Python: directory with `__init__.py`, TypeScript: directory with `package.json`)
- **DEPENDS_ON edges**: Derived from symbol-level cross-package edges, with aggregated type counts

**Key files:**
- `services/graph/package_discovery.py` - Discovery logic (pure functions, no side effects)
- `services/graph/dependency_graph.py` - Package graph storage and query methods
- `models/package_schema.py` - TypedDict contracts for package node/edge metadata

**Key methods:**
| Method | Returns | Notes |
|--------|---------|-------|
| `build_package_graph(pkg_data)` | None | Batch-builds from PackageGraphData |
| `package_count` | int | Number of packages |
| `package_edge_count` | int | Number of DEPENDS_ON edges |
| `get_package_for_symbol(sym_id)` | Optional[str] | Package containing a symbol |
| `get_package_for_file(file_path)` | Optional[str] | Package containing a file |
| `get_package_dependencies(pkg_id)` | List[Dict] | Outgoing DEPENDS_ON with type breakdown |
| `get_package_dependents(pkg_id)` | List[Dict] | Incoming DEPENDS_ON with type breakdown |
| `get_symbols_in_package(pkg_id)` | List[str] | All symbol IDs in package |
| `iter_packages()` | Iterator | All (pkg_id, data) tuples |
| `iter_package_dependencies()` | Iterator | All (source, target, data) tuples |

**Serialization:** Stored as `package_nodes`, `package_edges`, and
`file_to_package` keys in `to_dict()`. Old graphs without these keys
load with zero packages (backward compatible).

**Pipeline insertion:** Runs as "Pass 3" in `_build_graph_from_index()`,
after all symbol nodes and edges. Non-blocking -- failures are logged
and do not prevent graph construction.

**Edge metadata serialization:** Extra metadata on edges (e.g., `edge_types_aggregated`)
is serialized under a nested `metadata` key in `to_dict()` and un-nested back into
the flat edge data dict in `from_dict()`. This prevents key collision in JSON while
keeping in-memory access simple (`edge_data.get("edge_types_aggregated")`).

---

### 17. Structural Edges: CONTAINS and OVERRIDES (Dogfood Findings)

Structural edges are emitted in **Pass 4** of `_build_graph_from_index()`,
gated by `emit_structural_edges=True`. They provide containment hierarchy
(module→class→method) and override relationships (SubClass.method→BaseClass.method).

**Key files:**
- `services/temporal/dependency_tracker.py` - `_emit_containment_edges()`, `_emit_override_edges()`
- `services/graph/dependency_graph.py` - Query methods: `get_contained_symbols()`, `get_overrides()`, etc.
- `models/edge_types.py` - `EdgeType.CONTAINS`, `EdgeType.OVERRIDES`, `EdgeType.STRUCTURAL`
- `tests/test_structural_edges.py` - Unit tests

**Known limitations (from full-repo dogfood, 289 docs / 14,137 nodes):**

| Limitation | Impact | Status |
|------------|--------|--------|
| L1: `enclosing_symbol` universally empty | Low — ID parsing fallback works | Documentation only |
| L2: TS override detection starved | Medium — Python overrides work | Import filter ticket needed |
| L3: Success criteria miscalibrated | Low — real values exceed recalibrated thresholds | Thresholds updated |

**L1: `enclosing_symbol` is universally empty.**
Neither scip-python nor scip-typescript populates `SymbolInformation.enclosing_symbol`.
The field exists in the SCIP protobuf spec but indexers don't emit it.
ID parsing via `get_enclosing_scope()` is the sole production path for both languages.
The two-priority architecture in `_emit_containment_edges()` is future-proofing —
if a future indexer version starts populating the field, it will be used automatically.

**L2: TypeScript override detection is starved.**
Three contributing factors:
1. Import filter drops ~87% of `implementation` edges (8 detected → 1 survives).
   TS structural typing allows satisfying an interface without importing it.
2. TS class members are typed as `property` (not `method`) by scip-typescript
   when using arrow function class fields. Fixed by allowing `class→property`
   containment for TS symbols.
3. TS projects use functional patterns (functions > classes), which is a
   legitimate architectural choice, not a bug.

**Inheritance-aware impact (recalibrated success criteria):**
- `get_overrides(BaseExtractor._get_language())` returns 8
- `get_overrides(BaseExtractor._traverse_tree())` returns 8
- `≥1.5x` impact multiplier on methods with 4+ overrides
  (observed: `_traverse_tree` 2.6x, `__init__` 2.1x, `get_language_name` 1.9x)
- `extract_symbols` has 1 override (correct — intermediate `TreeSitterExtractor`
  overrides `BaseExtractor.extract_symbols()`, language extractors inherit without
  redefining it)