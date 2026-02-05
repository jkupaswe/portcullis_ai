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

**Status:** Enums defined, but **SCIP does not provide granular semantic data** for most edge types. Current detection relies on symbol ID pattern heuristics.

#### Schema vs Reality

| Edge Type | Enum Defined? | Actually Detected? | Detection Method |
|-----------|---------------|-------------------|------------------|
| IMPORT | Yes | **Yes** | SCIP `symbol_roles` IMPORT flag (0x02) |
| CALL | Yes | **Heuristic** | Target symbol contains `()` |
| INHERITANCE | Yes | **Heuristic** | Source AND target both end with `#` (class→class) |
| INSTANTIATION | Yes | **Heuristic** | Target ends with `#` (is a class) |
| IMPLEMENTATION | Yes | **Not detected** | No SCIP signal; would require manual extension |
| TYPE_REFERENCE | Yes | **Fallback only** | Default when other patterns don't match |
| ATTRIBUTE_ACCESS | Yes | **Not detected** | SCIP resolves to "variable 1, variable 2" |
| ASSIGNMENT | Yes | **Not detected** | No SCIP signal for assignment context |
| ARGUMENT | Yes | **Not detected** | No SCIP signal for argument position |
| RETURN_TYPE | Yes | **Not detected** | No SCIP signal for return position |

#### Actual Detection Logic

**Location:** `dependency_tracker.py:456-475`

```python
def _determine_dependency_type_from_target(self, target_symbol, symbol_roles):
    # IMPORT: Only type with reliable SCIP signal
    if symbol_roles & SCIPSymbolRole.IMPORT:
        return "import"

    # INSTANTIATION: Heuristic - if target is a class symbol
    if is_class_symbol(target_symbol):      # pattern: ends with #
        return "instantiation"

    # CALL: Heuristic - if target is a function/method
    if is_method_or_function_symbol(target_symbol):  # pattern: contains ()
        return "call"

    # Everything else becomes generic "reference"
    return "reference"
```

**Enhanced detection (lines 628-670)** adds INHERITANCE via same pattern heuristics:
```python
# Both source and target end with # → inheritance
source_is_class = source_symbol.endswith("#") and "()" not in source_symbol
target_is_class = target_symbol.endswith("#") and "()" not in target_symbol
if source_is_class and target_is_class:
    return "inheritance"
```

#### Critical Limitation

**SCIP provides:**
- Symbol IDs (opaque addresses like `scip-python python . 1.0.0 \`myapp\`/User#save().`)
- Occurrence locations (file, line, column)
- Role flags (DEFINITION=0x01, IMPORT=0x02, and a few others)

**SCIP does NOT provide:**
- Call vs instantiation vs attribute access distinction
- Argument position context
- Assignment target vs source
- Return type vs parameter type context
- Interface implementation relationships

**Result:** Most edge type classification is **inferred from symbol ID structure**, not from SCIP semantic data. This is a known MVP limitation with future improvement potential.

#### Concrete SCIP Output Examples

**What SCIP actually provides per occurrence** (from `scip_schemas.py:166-177`):

```python
@dataclass
class Occurrence:
    range: Range              # Line/column position only
    symbol: str               # Opaque SCIP ID (see examples below)
    symbol_roles: int         # Bitmask: DEFINITION=1, IMPORT=2, WRITE=4, READ=8
    syntax_kind: SyntaxKind   # IDENTIFIER, KEYWORD, etc. (not semantic)
```

**SymbolRole bitmask values** (from `scip_schemas.py:13-22`):
```python
class SymbolRole(IntEnum):
    UNSPECIFIED = 0
    DEFINITION = 1 << 0       # 0x01 - Symbol is defined here
    IMPORT = 1 << 1           # 0x02 - Symbol is imported (ONLY RELIABLE SIGNAL)
    WRITE_ACCESS = 1 << 2     # 0x04 - Symbol is written to
    READ_ACCESS = 1 << 3      # 0x08 - Symbol is read from
    GENERATED = 1 << 4        # 0x10 - Generated code
    TEST = 1 << 5             # 0x20 - Test code
```

**Example: Python source code and resulting SCIP occurrences**

```python
# Source: app/services/user_service.py
from app.models import User           # Line 1

class UserService:                     # Line 3
    def create_user(self, name: str) -> User:   # Line 4
        user = User(name=name)         # Line 5
        user.validate()                # Line 6
        return user                    # Line 7
```

**SCIP produces these occurrences:**

| Line | Symbol ID | symbol_roles | What We Know | What We DON'T Know |
|------|-----------|--------------|--------------|-------------------|
| 1 | `scip-python python . 1.0.0 \`app.models\`/User#` | `0x02` (IMPORT) | **Import** ✓ | - |
| 3 | `scip-python python . 1.0.0 \`app.services.user_service\`/UserService#` | `0x01` (DEFINITION) | Definition | - |
| 4 | `scip-python python . 1.0.0 \`app.models\`/User#` | `0x00` (reference) | Target ends with `#` | Is this return type or just reference? |
| 5 | `scip-python python . 1.0.0 \`app.models\`/User#` | `0x00` (reference) | Target ends with `#` | Is this instantiation or type hint? |
| 6 | `scip-python python . 1.0.0 \`app.models\`/User#validate().` | `0x00` (reference) | Target has `()` | Call? Or just attribute access of method? |

**Our heuristic classification:**

| Line | Raw SCIP Data | Our Heuristic | Assigned Type | Accuracy |
|------|--------------|---------------|---------------|----------|
| 1 | `symbol_roles & 0x02 = true` | IMPORT flag set | `import` | **Correct** ✓ |
| 4 | `symbol_roles = 0`, target ends `#` | Class reference = instantiation | `instantiation` | **Wrong** ✗ (it's a return type annotation) |
| 5 | `symbol_roles = 0`, target ends `#` | Class reference = instantiation | `instantiation` | **Correct** ✓ (actually is `User()`) |
| 6 | `symbol_roles = 0`, target has `()` | Callable = call | `call` | **Correct** ✓ |

**The fundamental problem:**
- Line 4 and Line 5 both reference `User#` with `symbol_roles=0`
- SCIP gives us **no context** to distinguish:
  - Return type annotation (`-> User`)
  - Instantiation (`User(name=name)`)
  - Type hint (`name: User`)
  - Assignment target (`user: User = ...`)

**Symbol ID structure patterns we rely on:**

| Pattern | Example | Our Inference |
|---------|---------|---------------|
| Ends with `#` (no `()`) | `\`app.models\`/User#` | Class → assume instantiation |
| Has `()` after name | `\`app.models\`/User#validate().` | Method/function → assume call |
| Ends with `/` | `\`app.models\`/` | Module |
| Has `#` AND `()` | `\`app.models\`/User#save().` | Method |
| Both source+target end `#` | `AdminUser# → User#` | Inheritance (class→class) |

**Example of inheritance detection:**

```python
# Source
class AdminUser(User):    # AdminUser# references User#
    pass
```

```
Occurrence: symbol="...`app.models`/User#", symbol_roles=0
Source context: "...`app.models`/AdminUser#"

Heuristic: source.endswith("#") AND target.endswith("#") → "inheritance"
```

This works because in a class definition body, a class referencing another class is almost always inheritance. But this same pattern would **misfire** if a class had a class attribute:

```python
class UserService:
    model = User  # UserService# references User# → wrongly classified as inheritance!
```

#### Definition Locations (Schema)
- `/historepo_ai/src/models/temporal_schemas.py:31-40` (`DependencyType` enum)
- `/historepo_ai/src/models/semantic_anchor.py:28-40` (`InteractionType` enum)
- `/historepo_ai/src/models/scip_schemas.py:13-22` (`SymbolRole` bitmask)
- `/historepo_ai/src/models/scip_schemas.py:166-177` (`Occurrence` dataclass)

### 1.3 Schema Formality Assessment

| Aspect | Status | Evidence |
|--------|--------|----------|
| Node types | **Formally defined** | `SymbolKind` enum; detected via symbol ID patterns |
| Edge types | **Schema exists** | Enums defined; **only 4 types actually detected** |
| Graph structure | **Semi-formal** | Dataclasses define structure |
| Ontology document | **Not present** | No OWL/RDF |
| Validation | **Partial** | Enum values used but not validated on write |

**Assessment:** The schema aspirationally defines 10 edge types, but current SCIP limitations mean we reliably detect only **4 distinct types**: `import`, `call`, `instantiation`, `inheritance` (all via heuristics except import). Everything else collapses to `reference` or `type_reference`. Extending to granular edge types would require:
1. Tree-sitter AST analysis to detect context (argument position, assignment, etc.)
2. Type inference engine beyond SCIP capabilities
3. Manual classification rules per language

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

**Schema effort:** LOW (add string to enum)
**Detection effort:** HIGH (requires new signal source)

The graph infrastructure accepts any string for `dependency_type`:
```python
# From dependency_graph.py:278-321
def add_dependency(self, ..., dependency_type: str = "reference", ...):
    # No enum validation - accepts any string
```

**The hard part is detection, not schema:**

| New Edge Type | Detection Difficulty | Required Work |
|---------------|---------------------|---------------|
| `implements_interface` | HIGH | Language-specific AST rules (Python has no interfaces) |
| `attribute_access` | MEDIUM | Tree-sitter AST to find `.` access patterns |
| `argument_to` | HIGH | Tree-sitter + scope analysis to match arg position |
| `assigned_to` | MEDIUM | Tree-sitter assignment detection |
| `return_value` | MEDIUM | Tree-sitter return statement detection |

**Why SCIP doesn't help:** SCIP provides symbol occurrences with minimal role flags. It doesn't tell you "this occurrence is an argument" or "this is on the left side of an assignment." The context is lost.

**To actually add "implements_contract":**
1. Add to `DependencyType` enum (trivial)
2. **Build Tree-sitter query** to detect interface/protocol implementation patterns per language
3. **Extend `_determine_dependency_type()`** with AST context, not just symbol ID patterns
4. Test across languages (Python ABC, TypeScript interface, Java implements)

---

## 7. EXTENSIBILITY AND GAPS

### 7.1 Hard Limitations

| Limitation | Impact | Workaround |
|------------|--------|------------|
| **SCIP lacks semantic edge data** | **Only 4 of 10 edge types detected** (import, call, instantiation, inheritance via heuristics) | Tree-sitter AST + type inference needed |
| SCIP symbol resolution | Often resolves to "variable 1, variable 2" without context | Pattern-based heuristics on symbol ID |
| scip-python lacks `--files` flag | Full re-index per commit | Parent index merging |
| Python dynamic typing | Cross-file resolution incomplete | Confidence scoring + agent search |
| No betweenness centrality | Load-bearing function detection limited | Use in/out degree as proxy |
| External symbol boundary | No third-party source analysis | Track as boundary nodes |
| Single repository scope | No cross-repo dependencies | External flag only |

#### SCIP Edge Type Gap Detail

**Schema defines 10 edge types. Reality:**

| Type | Detection | Reliability |
|------|-----------|-------------|
| `import` | SCIP role flag 0x02 | **High** |
| `call` | Symbol ID contains `()` | **Medium** (false positives for instantiation) |
| `instantiation` | Target ends with `#` | **Medium** (assumes class ref = instantiation) |
| `inheritance` | Source + target both end with `#` | **Medium** (class→class = inheritance) |
| `type_reference` | Fallback | **Low** (catch-all) |
| `implementation` | Not detected | - |
| `attribute_access` | Not detected | - |
| `assignment` | Not detected | - |
| `argument` | Not detected | - |
| `return_type` | Not detected | - |

**Why this matters:** Risk scoring multipliers in `risk_engine.py` weight edge types differently (inheritance=2.0x, call=1.0-1.5x, import=0.5x, type_reference=0.3x). Misclassification affects risk accuracy.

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
1. **Edge type detection via Tree-sitter AST:** Currently only 4 of 10 edge types detected via symbol ID heuristics. Tree-sitter can provide occurrence context (is this a call argument? assignment target? return value?) that SCIP lacks.
2. Investigate scip-python `--files` flag support for incremental indexing
3. Ensure complete history scanning for oscillation metrics
4. Add betweenness centrality calculation for load-bearing function detection
5. Consider runtime instrumentation for dynamic dispatch coverage

---

## 8. SUMMARY FOR THREATGRAPH MAPPING

### Direct Mappings Available

| ThreatGraph Concept | Portcullis Equivalent | Completeness |
|---------------------|----------------------|--------------|
| Entity nodes | SymbolSnapshot | High |
| Relationship edges (existence) | DependencyEdge | High |
| **Relationship edge typing** | **4 of 10 types detected** | **Low-Medium** |
| Temporal evolution | Per-commit graphs | High |
| Risk scoring | Multi-signal assessment | High |
| Blast radius | get_transitive_dependents() | High |
| Hotspot detection | find_hotspots() | High |

### Gaps Requiring New Development

| ThreatGraph Concept | Status | Effort |
|---------------------|--------|--------|
| **Granular edge type detection** | **Heuristic-only (4/10)** | **High** (Tree-sitter AST + type inference) |
| Betweenness centrality | Not implemented | Medium |
| Cross-repo dependencies | Not supported | High |
| Runtime behavior integration | Not supported | Very High |
| Formal ontology export (OWL/RDF) | Not supported | Medium |

### Architectural Strengths

1. **Clean separation:** Schema (enums) → Construction (DependencyTracker) → Storage (Rustworkx) → Queries
2. **Dual graph architecture:** Efficient inheritance queries for breaking change detection
3. **Language-agnostic core:** Factory pattern supports 9 languages
4. **Temporal depth:** Full commit history with revert/oscillation tracking
5. **Extensible schema:** Adding edge types to graph is trivial; **detection is the bottleneck**

### Key Limitation for ThreatGraph Mapping

SCIP provides symbol-level indexing but **lacks semantic context** for edge classification. Current edge type detection uses **symbol ID pattern matching**, not true semantic analysis:

- `#` suffix → assumed class → instantiation
- `()` suffix → assumed callable → call
- Both end with `#` → assumed inheritance

This means edge type multipliers in risk scoring (inheritance=2.0x, call=1.5x) may be **misapplied** when heuristics misclassify. Improving this requires Tree-sitter AST integration to understand occurrence context (argument position, assignment target, etc.).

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
