# Code Graph Technical Inventory
## Portcullis AI Architecture Assessment for ThreatGraph Ontology Mapping

**Generated:** 2026-02-05
**Purpose:** Strategic inventory of graph representation and traversal capabilities for mapping against CrowdStrike ThreatGraph ontology patterns.

---

## 1. GRAPH SCHEMA INVENTORY

### 1.1 Node Types (Symbol Kinds)

**Status:** Explicitly defined as enums with formal typing.

| Node Type | Enum Value | Description | Architectural? |
|-----------|------------|-------------|----------------|
| CLASS | `"class"` | Class definitions | Yes |
| FUNCTION | `"function"` | Standalone functions | Yes |
| METHOD | `"method"` | Class methods | Yes |
| MODULE | `"module"` | File/package containers | Yes |
| VARIABLE | `"variable"` | Variables | No (filtered) |
| CONSTANT | `"constant"` | Constants | No (filtered) |
| PARAMETER | `"parameter"` | Function parameters | No (filtered) |
| PROPERTY | `"property"` | Class properties | No (filtered) |
| INTERFACE | `"interface"` | Interfaces (TypeScript/Java) | Yes |
| ENUM | `"enum"` | Enumerations | No (filtered) |
| IMPORT | `"import"` | Import statements | No (filtered) |

**Definition Locations:**
- Primary: `/historepo_ai/src/models/semantic_anchor.py:12-25` (`SymbolKind` enum)
- Secondary: `/historepo_ai/src/services/extractors/base_extractor.py` (`SymbolType` enum)

```python
# From semantic_anchor.py:12-25
class SymbolKind(Enum):
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    VARIABLE = "variable"
    CONSTANT = "constant"
    MODULE = "module"
    INTERFACE = "interface"
    ENUM = "enum"
    PROPERTY = "property"
    PARAMETER = "parameter"
    IMPORT = "import"
    UNKNOWN = "unknown"
```

### 1.2 Edge Types (Dependency/Interaction Types)

**Status:** Explicitly defined as enums with formal typing.

| Edge Type | Enum Value | Semantic Meaning |
|-----------|------------|------------------|
| IMPORT | `"import"` | Module/symbol import |
| CALL | `"call"` | Function/method invocation |
| INHERITANCE | `"inheritance"` | Class extends base class |
| IMPLEMENTATION | `"implementation"` | Class implements interface |
| INSTANTIATION | `"instantiation"` | Object creation (new/call) |
| TYPE_REFERENCE | `"type_reference"` | Type annotation usage |
| ATTRIBUTE_ACCESS | `"attribute_access"` | Property/field access |
| ASSIGNMENT | `"assignment"` | Variable assignment |
| ARGUMENT | `"argument"` | Passed as function argument |
| RETURN_TYPE | `"return_type"` | Used as return type |

**Definition Locations:**
- `/historepo_ai/src/models/temporal_schemas.py:31-40` (`DependencyType` enum)
- `/historepo_ai/src/models/semantic_anchor.py:28-40` (`InteractionType` enum)
- `/historepo_ai/src/services/breaking_change/schemas.py:11-17` (subset)

```python
# From temporal_schemas.py:31-40
class DependencyType(Enum):
    IMPORT = "import"
    CALL = "call"
    INHERITANCE = "inheritance"
    IMPLEMENTATION = "implementation"
    TYPE_REFERENCE = "type_reference"
    INSTANTIATION = "instantiation"
    PARAMETER = "parameter"
    RETURN_TYPE = "return_type"
```

### 1.3 Schema Formality Assessment

| Aspect | Status | Evidence |
|--------|--------|----------|
| Node types | **Formally defined** | `SymbolKind` enum in semantic_anchor.py |
| Edge types | **Formally defined** | `DependencyType`, `InteractionType` enums |
| Graph structure | **Semi-formal** | Dataclasses define structure, but graph is dynamic |
| Ontology document | **Not present** | No standalone schema file or OWL/RDF definition |
| Validation | **Runtime** | Enum membership checked at ingestion |

**Assessment:** The graph schema is emergent from indexing logic but constrained by explicit enums. There is no formal ontology document (OWL, JSON-LD, or similar), but the type system provides equivalent guarantees.

---

## 2. GRAPH CONSTRUCTION PIPELINE

### 2.1 Data Flow Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         GRAPH CONSTRUCTION PIPELINE                      │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  ┌──────────────┐    ┌─────────────────┐    ┌─────────────────────────┐ │
│  │  Raw Source  │───>│  SCIP Indexer   │───>│  Index (protobuf→dict)  │ │
│  │    Code      │    │  (scip-python)  │    │  documents, symbols,    │ │
│  └──────────────┘    └─────────────────┘    │  occurrences            │ │
│         │                    │              └───────────┬─────────────┘ │
│         │                    │                          │               │
│         │            ┌───────▼───────┐                  │               │
│         │            │  Tree-sitter  │                  │               │
│         └───────────>│   Fallback    │                  │               │
│         (if SCIP     │  (AST parse)  │                  │               │
│          fails)      └───────────────┘                  │               │
│                                                         │               │
│  ┌─────────────────────────────────────────────────────┼───────────────┤
│  │                 DEPENDENCY TRACKER                   │               │
│  │                                                      ▼               │
│  │  ┌─────────────────┐    ┌─────────────────────────────────────────┐ │
│  │  │  Pass 1: Nodes  │    │  Filter: ONLY module/class/function/    │ │
│  │  │  (DEFINITION    │───>│         method (architectural symbols)  │ │
│  │  │   occurrences)  │    │  Exclude: parameter, variable, local,   │ │
│  │  └─────────────────┘    │          constant, property             │ │
│  │                         └─────────────────────────────────────────┘ │
│  │  ┌─────────────────┐    ┌─────────────────────────────────────────┐ │
│  │  │  Pass 2: Edges  │    │  Determine edge type:                   │ │
│  │  │  (REFERENCE     │───>│  - IMPORT → "import"                    │ │
│  │  │   occurrences)  │    │  - target is class → "instantiation"   │ │
│  │  └─────────────────┘    │  - target is func/method → "call"      │ │
│  │                         └─────────────────────────────────────────┘ │
│  └──────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  ┌──────────────────────────────────────────────────────────────────────┤
│  │              RUSTWORKX DEPENDENCY GRAPH                              │
│  │  ┌─────────────────────────────────────────────────────────────────┐ │
│  │  │  DUAL GRAPH ARCHITECTURE:                                       │ │
│  │  │  • _graph: PyDiGraph with ALL edge types                       │ │
│  │  │  • _inheritance_graph: PyDiGraph with ONLY inheritance edges   │ │
│  │  │                                                                  │ │
│  │  │  Node data: {symbol_id, display_name, kind, file_path,         │ │
│  │  │             line_number, qualified_name, is_external, ...}     │ │
│  │  │  Edge data: {dependency_type, source_file, source_line}        │ │
│  │  └─────────────────────────────────────────────────────────────────┘ │
│  └──────────────────────────────────────────────────────────────────────┘
└─────────────────────────────────────────────────────────────────────────┘
```

### 2.2 SCIP Indexing

**What it produces:**
- `Index` object containing:
  - `documents`: List of source files with occurrences and symbol definitions
  - `external_symbols`: Stdlib/third-party symbol references
  - `metadata`: Version info, project root, tool info

**Where output goes:**
- Memory cache: `self._index_cache` in `SCIPExtractor`
- Disk persistence: `~/.portcullis/scip_store/{repo_id}/commits/{hash[:8]}.{lang}.scip.gz`

**Key files:**
- `/historepo_ai/src/services/scip/base_scip_extractor.py:113-150` - Main indexing
- `/historepo_ai/src/services/scip/base_scip_extractor.py:796-868` - Protobuf parsing
- `/historepo_ai/src/services/scip/python_scip_extractor.py:49-68` - Python-specific config

### 2.3 Tree-sitter Usage

**What we extract with Tree-sitter (vs SCIP):**

| Feature | SCIP | Tree-sitter |
|---------|------|-------------|
| Cross-file references | Yes | No |
| Type information | Yes | No |
| Method resolution order | Yes | No |
| Definition vs Reference | Yes | Limited |
| Import resolution | Fully resolved | Syntax-level only |
| Fallback when SCIP unavailable | N/A | Yes |

**Key files:**
- `/historepo_ai/src/services/extractors/tree_sitter_extractor.py:31-114`
- `/historepo_ai/src/services/extractors/languages/python_extractor.py:133-162` - Import extraction

### 2.4 Rustworkx Graph Construction

**Node addition sequence:**
```python
# From dependency_graph.py:169-221
def add_symbol(self, symbol_id, name, kind, file_path, line_number, ...):
    node_data = {
        "symbol_id": symbol_id,           # Full SCIP address
        "display_name": name,             # Human-readable
        "kind": kind,                     # class/function/method/module
        "file_path": file_path,
        "line_number": line_number,
        "is_external": self._is_external_symbol(symbol_id),
        # ... additional metadata
    }
    idx = self._graph.add_node(node_data)
    self._symbol_to_idx[symbol_id] = idx
```

**Edge addition sequence:**
```python
# From dependency_graph.py:278-321
def add_dependency(self, source_symbol, target_symbol, dependency_type, ...):
    edge_data = {
        "dependency_type": dependency_type,  # call/import/inheritance/...
        "source_file": source_file,
        "source_line": source_line
    }
    self._graph.add_edge(source_idx, target_idx, edge_data)
    if dependency_type == "inheritance":
        self._add_to_inheritance_graph(source_symbol, target_symbol)
```

### 2.5 Tool Seams (Integration Points)

| Seam | Input Tool | Output Tool | Location |
|------|------------|-------------|----------|
| SCIP → Index | scip-python CLI | Python dataclasses | `base_scip_extractor.py:870-940` |
| Index → Graph | SCIPService | DependencyTracker | `dependency_tracker.py:243-418` |
| Fallback | SCIP failure | Tree-sitter | `python_scip_extractor.py:121-162` |
| Graph → Queries | RustworkxDependencyGraph | Query APIs | `dependency_graph.py:363+` |

### 2.6 Node Metadata

| Field | Type | Description |
|-------|------|-------------|
| `symbol_id` | str | Full SCIP address (e.g., `scip-python python . 1.0.0 \`myapp\`/User#`) |
| `display_name` | str | Human-readable name |
| `kind` | str | Symbol category |
| `file_path` | str | Source file location |
| `line_number` | int | Line number in file |
| `qualified_name` | str | Full module.class.method path |
| `visibility` | str | public/private/protected |
| `documentation` | str | Docstring content |
| `is_external` | bool | True if stdlib/third-party |

### 2.7 Edge Metadata

| Field | Type | Description |
|-------|------|-------------|
| `dependency_type` | str | call/import/inheritance/instantiation/type_reference |
| `source_file` | str | File where dependency occurs |
| `source_line` | int | Line number of dependency |

**Temporal edge metadata (in `DependencyEdge` dataclass):**
| Field | Type | Description |
|-------|------|-------------|
| `first_seen` | str | Commit hash where relationship started |
| `last_seen` | str | Most recent commit with relationship |
| `is_active` | bool | Whether relationship still exists |
| `strength` | float | Coupling strength (0.0-1.0) |

---

## 3. GRAPH QUERY CAPABILITIES

### 3.1 Complete Query Function Inventory

| Function | Input | Output | Algorithm | Location |
|----------|-------|--------|-----------|----------|
| `get_dependents(symbol_id)` | Symbol ID | List[str] | Direct predecessor lookup | `dependency_graph.py:424-445` |
| `get_dependencies(symbol_id)` | Symbol ID | List[str] | Direct successor lookup | `dependency_graph.py:447-468` |
| `get_transitive_dependents(symbol_id, max_depth)` | Symbol ID, depth | Set[str] | BFS traversal | `dependency_graph.py:470-520` |
| `get_subclasses(symbol_id)` | Symbol ID | List[str] | BFS on inheritance graph | `dependency_graph.py:363-422` |
| `find_hotspots(threshold_std)` | Std dev multiplier | List[str] | Statistical anomaly detection | `dependency_graph.py:670-713` |
| `find_circular_dependencies(limit)` | Max cycles | List[Tuple] | `rx.simple_cycles()` | `dependency_graph.py:715-744` |
| `analyze_impact(symbol_id)` | Symbol ID | ImpactAnalysis | BFS + risk scoring | `dependency_graph.py:746-812` |
| `get_centrality(type)` | "in_degree"/"out_degree" | Dict[str,float] | Degree centrality | `dependency_graph.py:640-668` |
| `get_coupling_metrics()` | None | CouplingMetrics | Graph-wide statistics | `dependency_graph.py:814-873` |
| `count_edges_by_type(symbol_id)` | Symbol ID | Dict[str,int] | Edge type aggregation | `dependency_graph.py:522-550` |

### 3.2 Five Target Capabilities Assessment

| Capability | Status | Implementation | Location |
|------------|--------|----------------|----------|
| **Blast Radius (BFS/DFS)** | **IMPLEMENTED** | `get_transitive_dependents()` with BFS, stops at external boundaries | `dependency_graph.py:470-520` |
| **Betweenness Centrality Delta** | **PARTIAL** | Only in/out degree centrality; betweenness not implemented | `dependency_graph.py:640-668` |
| **Hotspot Collision** | **IMPLEMENTED** | `find_hotspots()` uses statistical threshold on in-degree | `dependency_graph.py:670-713` |
| **Pattern Divergence** | **IMPLEMENTED** | `CommitGraphManager.compare_graphs()` diffs nodes/edges | `commit_graph_manager.py:220-270` |
| **Revert Risk Score** | **IMPLEMENTED** | Full pipeline: `RevertDetector` + `OscillationTracker` + `RiskAssessor` | `sentinel/` directory |

#### Blast Radius Implementation Detail
```python
# From dependency_graph.py:470-520
def get_transitive_dependents(self, symbol_id: str, max_depth: int = 10) -> Set[str]:
    """BFS traversal to find all affected symbols."""
    visited = set()
    queue = deque([(symbol_id, 0)])

    while queue:
        current, depth = queue.popleft()
        if depth >= max_depth:
            continue
        if current in visited:
            continue
        visited.add(current)

        # Stop at external boundary nodes
        if self._is_external_symbol(current):
            continue

        for dependent in self.get_dependents(current):
            queue.append((dependent, depth + 1))

    return visited - {symbol_id}
```

#### Revert Risk Score Implementation Detail
```python
# Multi-signal risk assessment from risk_assessor.py
risk_score = (
    revert_risk × 0.35 +           # Recent reverts in area
    oscillation_risk × 0.25 +      # Code churn/volatility
    zombie_risk × 0.20 +           # Reintroduced reverted code
    graph_risk × 0.20              # Dependency graph centrality
)
```

---

## 4. TEMPORAL / HISTORICAL DIMENSION

### 4.1 Graph State Tracking Strategy

**Approach:** Per-commit snapshots with incremental computation.

| Mechanism | Description | Location |
|-----------|-------------|----------|
| Per-commit graphs | Each commit gets full `IncrementalDependencyGraph` | `commit_graph_manager.py:36-100` |
| Graph delta | `GraphDelta` dataclass for incremental updates | `incremental_dependency_graph.py:20-46` |
| LRU cache | In-memory cache of 10 most recent graphs | `commit_graph_manager.py:52-54` |
| Disk persistence | Gzipped JSON at `{repo}/commits/{hash}.scip.gz` | `scip_store.py:187-250` |

```python
# From incremental_dependency_graph.py:20-46
@dataclass
class GraphDelta:
    symbols_added: List[SymbolSnapshot]
    symbols_removed: List[SymbolSnapshot]
    symbols_modified: List[Tuple[SymbolSnapshot, SymbolSnapshot]]
    dependencies_added: List[DependencyEdge]
    dependencies_removed: List[DependencyEdge]
```

### 4.2 Git History Data Ingested

| Data Type | Ingested | Location |
|-----------|----------|----------|
| Commit hashes | Yes | `SymbolSnapshot.commit_hash` |
| Timestamps | Yes | `SymbolSnapshot.timestamp` |
| Authors | Yes | `SymbolEvent.author` (sentinel_schemas.py:115) |
| Diffs | Yes | `diff_analyzer.py:56-402` |
| Reverts (explicit) | Yes | Pattern matching on commit messages |
| Reverts (implicit) | Yes | Patch hash inversion detection |
| File renames | Yes | `git diff --name-status -M` |

### 4.3 Arbitrary Point-in-Time Reconstruction

**Status:** SUPPORTED

```python
# From commit_graph_manager.py:160-170
def get_graph_at_commit(self, commit_hash: str) -> Optional[IncrementalDependencyGraph]:
    """Retrieve or reconstruct graph at specific commit."""
    # Check memory cache
    if commit_hash in self._graph_cache:
        return self._graph_cache[commit_hash]
    # Load from persistent storage
    return self._load_graph_from_storage(commit_hash)
```

**Temporal query methods:**
- `get_hotspots_at_commit(commit_hash)`
- `get_circular_deps_at_commit(commit_hash)`
- `analyze_impact_at_commit(commit_hash, symbol_id)`
- `compare_graphs(commit_a, commit_b)`
- `find_when_circular_dep_appeared(source, target, commits)`

### 4.4 Revert/Oscillation Detection

**Revert Detection (3 methods):**
| Type | Method | Location |
|------|--------|----------|
| EXPLICIT | Regex on commit message ("Revert", "This reverts commit") | `revert_detector.py:105-166` |
| IMPLICIT | Patch hash inversion (adds match dels) | `revert_detector.py:351-388` |
| REVERT_OF_REVERT | Chain detection | `revert_detector.py:390-396` |

**Oscillation Index Formula:**
```
O_i(s) = Σ(Impact(c) × Decay(t_c)) / BaseSize(s)

where:
  Impact(c) = log₁₀(lines_changed + 1) × TypeMultiplier
    - DELETE: 1.5x, MODIFY: 1.0x, ADD: 0.8x
    - Reverted changes: 2.0x boost
  Decay(t_c) = 2^(-days_old / 14)  # 14-day half-life
```

**Location:** `oscillation_tracker.py:81-171`

---

## 5. CROSS-FILE AND CROSS-BOUNDARY RESOLUTION

### 5.1 Resolution Strategy

| Mechanism | Cross-file? | Accuracy | Fallback |
|-----------|-------------|----------|----------|
| SCIP | Yes (fully resolved) | High | Tree-sitter |
| Tree-sitter | No (same-file only) | Medium | Regex patterns |
| Regex patterns | Limited | Low | Agent-driven search |

### 5.2 Where SCIP Succeeds

- Well-typed imports with clear name resolution
- Direct method calls with known receiver type
- Package-level symbols with explicit imports
- Inheritance chains within project

### 5.3 Where SCIP Fails

| Failure Mode | Example | Mitigation |
|--------------|---------|------------|
| Dynamic imports | `__import__(name)` | Agent pattern search |
| Decorator factories | `@decorator()` | Confidence scoring |
| Dependency injection | `container.resolve(Service)` | MEDIUM confidence flag |
| `__init__.py` re-exports | `from package import *` | Reduced confidence |
| Polymorphic dispatch | `obj.method()` where type unknown | MEDIUM confidence |
| Python dynamic typing | General limitation | Always noted |

**Confidence Assessment Location:** `scip_confidence.py:26-95`

### 5.4 Cross-Repository Resolution

**Status:** NOT IMPLEMENTED

External symbols are tracked as boundary nodes (`is_external=True`) but not resolved to their source repositories. The system stops traversal at external boundaries.

```python
# From dependency_graph.py:151-167
def _is_external_symbol(self, symbol_id: str) -> bool:
    is_local = (
        symbol_id.startswith("scip-python python local") or
        symbol_id.startswith("scip-python python . ")
    )
    return not is_local  # External = stdlib/third-party
```

---

## 6. ABSTRACTION LEVEL ASSESSMENT

### 6.1 Multi-Level Representation

**Status:** SUPPORTED - Four architectural levels tracked simultaneously.

| Level | SCIP Pattern | Example |
|-------|--------------|---------|
| Package/Module | Ends with `/` | `scip-python python . 1.0.0 \`myapp\`/` |
| Class | Ends with `#` | `scip-python python . 1.0.0 \`myapp\`/User#` |
| Function | Has `()` no `#` | `scip-python python . 1.0.0 \`myapp\`/process().` |
| Method | Has `#` and `()` | `scip-python python . 1.0.0 \`myapp\`/User#save().` |

**Cross-module tracking:**
```python
# From dependency_graph.py:896-900
# Explicitly computes cross_module_dependencies and cross_module_ratio
```

### 6.2 Language Agnosticism

**Status:** LANGUAGE-AGNOSTIC by design.

**Supported languages:**
| Language | SCIP Extractor | Tree-sitter Fallback |
|----------|----------------|----------------------|
| Python | Yes | Yes |
| TypeScript | Yes | Yes |
| JavaScript | Yes | Yes |
| Java | Yes | No |
| Go | Yes | No |
| Rust | Yes | No |
| C | Yes | Yes |
| C++ | Yes | Yes |
| C# | Yes | Yes |

**Factory pattern enables extension:**
- `/historepo_ai/src/services/scip/scip_factory.py:22-82`
- `/historepo_ai/src/services/extractors/extractor_factory.py:16-72`

### 6.3 Adding New Relationship Types

**Effort estimate:** LOW (1-2 hours)

The `dependency_type` field accepts any string value:
```python
# From dependency_graph.py:278-321
def add_dependency(self, ..., dependency_type: str = "reference", ...):
    # No enum validation - accepts any string
```

**To add "implements_contract" relationship:**
1. Add to `DependencyType` enum (optional, for type safety)
2. Modify `DependencyTracker._determine_dependency_type()` to detect it
3. No graph code changes required

---

## 7. EXTENSIBILITY AND GAPS

### 7.1 Hard Limitations

| Limitation | Impact | Workaround |
|------------|--------|------------|
| scip-python lacks `--files` flag | Full re-index per commit | Parent index merging |
| Python dynamic typing | Cross-file resolution incomplete | Confidence scoring + agent search |
| No betweenness centrality | Load-bearing function detection limited | Use in/out degree as proxy |
| External symbol boundary | No third-party source analysis | Track as boundary nodes |
| Single repository scope | No cross-repo dependencies | External flag only |

### 7.2 Relationships We Cannot Represent

| Relationship | Why Missing | Example |
|--------------|-------------|---------|
| Runtime dispatch | Static analysis limitation | `getattr(obj, method_name)()` |
| Configuration-driven routes | String-based wiring | Flask route decorators with variables |
| Reflection-based instantiation | No static trace | `importlib.import_module()` |
| Template inheritance | Non-code files | Django template `{% extends %}` |
| Database FK relationships | Not in source code | ORM model relationships |
| API contract dependencies | Cross-service boundary | REST/GraphQL consumers |

### 7.3 Gap Between Index and Engineer Intuition

| What Engineer Knows | What Index Captures |
|---------------------|---------------------|
| "This is a critical API endpoint" | Just another function |
| "These files always change together" | Temporal coupling (implemented) |
| "Don't touch this without talking to Bob" | Nothing |
| "This code has caused 3 incidents" | Revert history (implemented) |
| "This is the only implementation of interface X" | Inheritance graph |
| "This function is called 1000x/sec in prod" | Nothing (no runtime data) |

### 7.4 TODO/FIXME/HACK Comments in Graph Code

| File | Line | Comment | Impact |
|------|------|---------|--------|
| `incremental_dependency_graph.py` | 7 | NOTE: graph clean by construction | Documentation |
| `python_scip_extractor.py` | 56 | NOTE: scip-python CLI requires path | Workaround documented |
| `base_scip_extractor.py` | 364-366 | NOTE: scip-python doesn't support --files | **Critical limitation** |
| `sentinel_service.py` | 1352 | NOTE: Oscillation tracker may lack events | **Gap mitigation needed** |
| `worktree_manager.py` | 410 | Note: async cleanup best-effort | Cleanup reliability |
| `worktree_indexer.py` | 1531 | Fallback for batch indexing | Performance impact |

**Critical path for improvement:**
1. Investigate scip-python `--files` flag support
2. Ensure complete history scanning for oscillation
3. Add betweenness centrality calculation
4. Consider runtime instrumentation for dispatch coverage

---

## 8. SUMMARY FOR THREATGRAPH MAPPING

### Direct Mappings Available

| ThreatGraph Concept | Portcullis Equivalent | Completeness |
|---------------------|----------------------|--------------|
| Entity nodes | SymbolSnapshot | High |
| Relationship edges | DependencyEdge | High |
| Temporal evolution | Per-commit graphs | High |
| Risk scoring | Multi-signal assessment | High |
| Blast radius | get_transitive_dependents() | High |
| Hotspot detection | find_hotspots() | High |

### Gaps Requiring New Development

| ThreatGraph Concept | Status | Effort |
|---------------------|--------|--------|
| Betweenness centrality | Not implemented | Medium |
| Cross-repo dependencies | Not supported | High |
| Runtime behavior integration | Not supported | Very High |
| Formal ontology export (OWL/RDF) | Not supported | Medium |

### Architectural Strengths

1. **Clean separation:** Schema (enums) → Construction (DependencyTracker) → Storage (Rustworkx) → Queries
2. **Dual graph architecture:** Efficient inheritance queries for breaking change detection
3. **Language-agnostic core:** Factory pattern supports 9 languages
4. **Temporal depth:** Full commit history with revert/oscillation tracking
5. **Extensible edge types:** String-based dependency_type accepts new relationships

### Key Files for Deep Dive

| Purpose | File |
|---------|------|
| Graph schema | `models/semantic_anchor.py`, `models/temporal_schemas.py` |
| Graph implementation | `services/graph/dependency_graph.py` |
| Construction pipeline | `services/temporal/dependency_tracker.py` |
| SCIP integration | `services/scip/base_scip_extractor.py` |
| Temporal analysis | `services/sentinel/revert_detector.py`, `oscillation_tracker.py` |
| Risk assessment | `services/breaking_change/risk_engine.py` |
| Storage | `storage/scip_store.py` |

---

*End of Technical Inventory*
