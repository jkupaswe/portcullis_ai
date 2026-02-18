# Ontology Architecture — SCIP + Tree-Sitter Dependency Graph

## 1. Pipeline Overview

> **Question answered**: How does source code become a typed dependency graph?

```mermaid
flowchart TD
    SRC["Source Files<br/>.py / .ts / .tsx / .js / .java / .go"]

    subgraph PHASE1 ["Phase 1 — SCIP Indexing"]
        DETECT["Language Detection<br/>scip_factory.py"]
        SCIP_CMD["Subprocess<br/>scip-python / scip-typescript / scip-java / scip-go"]
        PROTO[".scip Protobuf Binary"]
        PARSE["_parse_scip_output()<br/>scip_pb2.Index().ParseFromString()"]
        INDEX["Index Dataclass<br/>documents[], external_symbols[], metadata"]
    end

    subgraph PHASE2 ["Phase 2 — Graph Construction (DependencyTracker)"]
        P1["Pass 1: Nodes<br/>DEFINITION occurrences → graph symbols"]
        P1H["Range Hydration<br/>tree-sitter AST → end-line resolution"]
        P15["Pass 1.5: Import Bindings<br/>tree-sitter import queries → {local_name → SCIP ID}"]
        P2A["Pass 2a: Visibility Filter<br/>cross-file refs require import path"]
        P2B["Pass 2b: Edges<br/>classify_syntactic_context() → resolve_edge_type()"]
        P3["Pass 3: Packages<br/>directory-based discovery → package graph"]
        P4["Pass 4: Structural Edges<br/>CONTAINS + OVERRIDES (gated)"]
    end

    subgraph PHASE3 ["Phase 3 — Serialization"]
        GRAPH["RustworkxDependencyGraph<br/>nodes, edges, inheritance_graph, package_graph"]
        METRICS["SnapshotMetrics<br/>hotspots, cycles, typed_edge_matrix"]
        CACHE["Cache<br/>.json.gz per commit"]
    end

    SRC --> DETECT --> SCIP_CMD --> PROTO --> PARSE --> INDEX
    INDEX --> P1 --> P1H --> P15 --> P2A --> P2B --> P3 --> P4
    P4 --> GRAPH --> METRICS --> CACHE

    style PHASE1 fill:#1a1a2e,stroke:#e94560
    style PHASE2 fill:#1a1a2e,stroke:#0f3460
    style PHASE3 fill:#1a1a2e,stroke:#16213e
```

---

## 2. SCIP Indexing (Phase 1)

### 2.1 Extractor Registry

Each language maps to a subprocess that produces a `.scip` protobuf binary.

| Language | Extractor Class | Command | Requires Build? | Extensions |
|----------|----------------|---------|-----------------|------------|
| Python | `PythonSCIPExtractor` | `scip-python index . --project-version 1.0.0` | No | `.py .pyw .pyi` |
| TypeScript | `TypeScriptSCIPExtractor` | `scip-typescript index --infer-tsconfig` | No | `.ts .tsx .js .jsx .mjs .cjs` |
| Java | `JavaSCIPExtractor` | `scip-java index` | Yes (Maven/Gradle) | `.java` |
| Go | `GoSCIPExtractor` | `scip-go --module-root .` | No | `.go` |

**Files**: `services/scip/python_scip_extractor.py`, `typescript_scip_extractor.py`, `java_scip_extractor.py`, `go_scip_extractor.py`

**Factory**: `services/scip/scip_factory.py` — registry dict maps language string → extractor class.

### 2.2 Index Structure

The `.scip` protobuf is parsed into Python dataclasses defined in `models/scip_schemas.py`.

> **Question answered**: What does the SCIP index contain?

```mermaid
classDiagram
    class Index {
        metadata: Metadata
        documents: List~Document~
        external_symbols: List~SymbolInformation~
        commit_hash: str
        +find_definition(symbol) → (Document, Occurrence)
        +find_references(symbol) → List~(Document, Occurrence)~
    }
    class Document {
        relative_path: str
        language: Language
        occurrences: List~Occurrence~
        symbols: List~SymbolInformation~
        +get_definitions() → List~Occurrence~
        +get_symbol_at(line, char) → str
    }
    class Occurrence {
        range: Range
        symbol: str
        symbol_roles: int
        +is_definition() → bool
        +is_reference() → bool
        +is_import() → bool
    }
    class SymbolInformation {
        symbol: str
        documentation: List~str~
        relationships: List~Relationship~
        kind: SyntaxKind
        enclosing_symbol: str
    }
    Index "1" *-- "*" Document
    Document "1" *-- "*" Occurrence
    Document "1" *-- "*" SymbolInformation
```

### 2.3 Symbol ID Format

Every symbol gets a globally unique SCIP identifier:

```
┌─────────────┐ ┌──────────────────────────┐ ┌──────────────────────────────────┐
│   scheme     │ │       package            │ │         descriptors              │
│              │ │  manager  name  version  │ │                                  │
└──────────────┘ └──────────────────────────┘ └──────────────────────────────────┘

scip-python      python    .     1.0.0        `myapp.services`/AuthService#validate_token().
```

| Segment | Example | Meaning |
|---------|---------|---------|
| Scheme | `scip-python` | Language indexer |
| Manager | `python` | Package ecosystem |
| Name | `.` (local) or `pydantic` | Package name (`.` = current project) |
| Version | `1.0.0` | Package version (stripped by `normalize_symbol_id()` for cross-snapshot matching) |
| Descriptor: module | `` `myapp.services`/ `` | Module path (backtick-wrapped, `/`-terminated) |
| Descriptor: class | `AuthService#` | Class name (`#`-terminated) |
| Descriptor: method | `validate_token().` | Method/function (`.`-terminated after `()`) |
| Descriptor: property | `email.` | Property (`.`-terminated, no `()`) |

**Type determination** (`services/scip/scip_symbol_parser.py`) uses suffix patterns:

```python
# Decision tree (checked in order):
if starts_with("local "):           → LOCAL
if ends_with(')') and has '().(':    → PARAMETER
if has '#' and ends_with '().':     → METHOD
if no '#' and ends_with '().':     → FUNCTION
if ends_with '#':                   → CLASS
if has '#' and ends_with '.':      → PROPERTY
if ends_with '/':                   → MODULE
if ends_with '.':                   → VARIABLE
else:                               → UNKNOWN
```

### 2.4 Occurrence Roles

Each occurrence carries a bitmask describing how the symbol is used at that location.

```python
class SymbolRole(IntEnum):          # models/scip_schemas.py
    DEFINITION       = 1 << 0       # Symbol is defined here
    IMPORT           = 1 << 1       # Symbol is imported
    WRITE_ACCESS     = 1 << 2       # Symbol is written to
    READ_ACCESS      = 1 << 3       # Symbol is read from
    GENERATED        = 1 << 4       # Generated code
    TEST             = 1 << 5       # Test code
    FORWARD_DEFINITION = 1 << 6     # Forward declaration (C/C++)
```

**Graph builder rule**: `DEFINITION` → create node. Everything else → create edge (with type refined by tree-sitter in Phase 2).

### 2.5 Incremental Indexing

On subsequent commits, the extractor avoids re-indexing unchanged files.

```python
# base_scip_extractor.py — _merge_documents()
for old_doc in parent_documents:
    if old_doc.relative_path in changed_files:
        merged.append(new_doc_map[old_doc.relative_path])   # use fresh index
    elif old_doc.relative_path in existing_files:
        merged.append(old_doc)                               # carry forward
    # else: file deleted — drop
```

Index cache path: `{store}/commits/{commit_hash[:8]}.{language}.scip.gz` (gzip JSON).

---

## 3. Graph Construction (Phase 2)

**File**: `services/temporal/dependency_tracker.py`

The `DependencyTracker` converts an Index into a `RustworkxDependencyGraph` through 6 sequential passes.

### 3.1 Pass 1 — Node Creation (lines 324–490)

Creates a graph node for every `DEFINITION` occurrence whose symbol type is architectural.

```python
ARCHITECTURAL_TYPES = frozenset({MODULE, CLASS, FUNCTION, METHOD})
# Non-architectural (skipped): PROPERTY, PARAMETER, VARIABLE, LOCAL

for doc in index.documents:
    for occ in doc.occurrences:
        if occ.is_definition() and determine_symbol_type(occ.symbol) in ARCHITECTURAL_TYPES:
            graph.add_symbol(
                symbol_id=occ.symbol,
                name=extract_name_by_type(occ.symbol),
                kind=symbol_type.value,
                file_path=doc.relative_path,
                line_number=occ.range.start.line,
            )
```

**Range hydration**: SCIP often emits single-line ranges (3-element `[line, startChar, endChar]`). Pass 1 walks the tree-sitter AST to find the enclosing container node (function/class definition) and uses its end line. Fallback: `start_line + 200`.

### 3.2 Pass 1.5 — Import Binding Extraction (lines 504–591)

Builds a per-file map of `{local_name → (module_path, original_name)}` using tree-sitter import queries.

```
# Query file: extractors/queries/python_imports.scm
(import_from_statement
  module_name: (dotted_name) @import.module
  name: (dotted_name) @import.name)

# Example: from services.auth import validate_token
# Binding: {"validate_token" → ("services.auth", "validate_token")}
```

This lets Pass 2 resolve bare references like `validate_token(request)` to their SCIP symbol ID without relying on SCIP having full cross-file resolution for that occurrence.

### 3.3 Pass 2a — Import Visibility Filter (lines 593–619)

Pre-scans all `ROLE_IMPORT` occurrences to build an allowed set of `(source_file, target_file)` pairs. Cross-file non-import edges are only emitted if the source file has an import path to the target file. Import edges pass unconditionally.

### 3.4 Pass 2b — Edge Creation (lines 621–803)

> **Question answered**: How does each edge get its type?

For every non-definition occurrence, two classifiers run in sequence:

```mermaid
flowchart LR
    OCC["SCIP Occurrence<br/>symbol + range + role"]
    AST["tree-sitter AST<br/>parsed source file"]
    SC["classify_syntactic_context()<br/>→ SyntacticContext enum"]
    ET["resolve_edge_type()<br/>SyntacticContext × SymbolKind → EdgeType"]
    EDGE["graph.add_dependency()<br/>source → target, typed"]

    OCC --> SC
    AST --> SC
    SC --> ET
    OCC --> ET
    ET --> EDGE
```

**Step 1 — Syntactic context** (`services/graph/syntactic_context_classifier.py`):

Walk the tree-sitter AST from the occurrence's `(line, column)` up through at most 6 ancestor nodes, matching against language-specific node types:

| Priority | AST Pattern (Python) | AST Pattern (TypeScript) | → SyntacticContext |
|----------|---------------------|-------------------------|-------------------|
| 1 | `import_statement`, `import_from_statement` | `import_statement` | `IMPORT` |
| 2 | `decorator` | `decorator` | `DECORATOR` |
| 3 | `-> type` (function return) | `: type` (return type) | `RETURN_TYPE` |
| 4 | `param: type` | `param: type` | `PARAMETER_TYPE` |
| 5 | — | `implements_clause` | `IMPLEMENTS` |
| 6 | `(superclass)` | `extends_clause` | `BASE_CLASS_LIST` |
| 7 | `: type` (annotation) | `type_annotation` | `TYPE_ANNOTATION` |
| 8 | `call`, `argument_list` | `call_expression`, `new_expression` | `CALL_EXPRESSION` |
| 9 | assignment LHS | assignment LHS | `ASSIGNMENT_TARGET` |
| 10 | `attribute` | `member_expression` | `ATTRIBUTE_ACCESS` |
| — | (fallback) | (fallback) | `GENERIC_REFERENCE` |

**Step 2 — Edge type resolution**:

```python
# syntactic_context_classifier.py — resolve_edge_type()
def resolve_edge_type(ctx: SyntacticContext, target_symbol: str, symbol_roles: int) -> str:
    if symbol_roles & SymbolRole.IMPORT:     return IMPORT          # absolute precedence

    match ctx:
        case IMPORT:            return IMPORT
        case BASE_CLASS_LIST:   return INHERITANCE
        case IMPLEMENTS:        return IMPLEMENTATION
        case TYPE_ANNOTATION:   return TYPE_REFERENCE
        case PARAMETER_TYPE:    return PARAMETER_TYPE
        case RETURN_TYPE:       return RETURN_TYPE
        case DECORATOR:         return CALL
        case ASSIGNMENT_TARGET: return ASSIGNMENT
        case ARGUMENT:          return ARGUMENT
        case ATTRIBUTE_ACCESS:  return ATTRIBUTE_ACCESS
        case CALL_EXPRESSION:
            if target_is_class:  return INSTANTIATION
            else:                return CALL
        case GENERIC_REFERENCE:
            if target_is_class:  return TYPE_REFERENCE
            else:                return REFERENCE
```

### 3.5 Pass 3 — Package Discovery (lines 805–823)

Maps files to packages using directory structure, not language-level declarations.

```python
# services/graph/package_discovery.py
# Python:     check for __init__.py → package_id = dot-separated path
# TypeScript: check for package.json → package_id = @scope/name

# Domain classification:
#   "test/"  or "__tests__/" → domain = "test"
#   ".github/" or "scripts/" → domain = "infrastructure"
#   else                     → domain = "source"
```

Builds a `package_graph` on the `RustworkxDependencyGraph` with coupling strength per package pair:

```
coupling_strength = min(1.0, cross_boundary_edge_count / 10)
```

### 3.6 Pass 4 — Structural Edges (lines 825–998, gated by `emit_structural_edges`)

Only runs when `emit_structural_edges=True` (P2 analyses: coupling concentration, inheritance impact).

**CONTAINS edges** (scope containment):
```python
# module → class, class → method/property
for symbol in graph.iter_symbols():
    enclosing = get_enclosing_scope(symbol.symbol_id)  # SCIP enclosing_symbol or structural parse
    if enclosing:
        graph.add_dependency(enclosing, symbol.symbol_id, dependency_type="contains")
```

**OVERRIDES edges** (method override chains):
```python
# For each INHERITANCE edge (child_class → parent_class):
for child_method in graph.get_class_methods(child_class):
    for parent_method in graph.get_class_methods(parent_class):
        if method_name_matches(child_method, parent_method):
            graph.add_dependency(child_method, parent_method, dependency_type="overrides")

# Known limitation: TypeScript override detection has ~87% drop rate
# due to the import visibility filter (structural typing doesn't import base classes)
```

---

## 4. Edge Type Taxonomy

> **Question answered**: What types of dependencies exist and where do they come from?

**File**: `models/edge_types.py`

| Tier | Edge Type | Source | Meaning | Example |
|------|-----------|--------|---------|---------|
| **1 — SCIP** | `import` | SCIP `ROLE_IMPORT` bit | Module import statement | `from auth import validate` |
| | `call` | tree-sitter `CALL_EXPRESSION` + SCIP function | Function/method invocation | `validate_token(req)` |
| | `instantiation` | tree-sitter `CALL_EXPRESSION` + SCIP class | Constructor call | `user = User(name="x")` |
| | `inheritance` | tree-sitter `BASE_CLASS_LIST` | Class extends parent | `class Admin(User):` |
| **2 — Enriched** | `type_reference` | tree-sitter `TYPE_ANNOTATION` | Type used in annotation | `users: List[User]` |
| | `parameter_type` | tree-sitter `PARAMETER_TYPE` | Type in function param (contract surface) | `def get(u: User):` |
| | `return_type` | tree-sitter `RETURN_TYPE` | Type in return annotation (contract surface) | `def get() -> User:` |
| | `implementation` | tree-sitter `IMPLEMENTS_CLAUSE` | Class implements interface | `class Repo implements IRepo` |
| | `argument` | tree-sitter `ARGUMENT` | Symbol passed as argument | `process(user)` |
| | `assignment` | tree-sitter `ASSIGNMENT_TARGET` | Symbol on assignment LHS | `current_user = get_user()` |
| | `attribute_access` | tree-sitter `ATTRIBUTE_ACCESS` | Member/property access | `user.email` |
| **3 — Structural** | `contains` | SCIP `enclosing_symbol` / structural parse | Scope containment | module→class, class→method |
| | `overrides` | name-matching on inheritance edges | Method override | `Admin.save()` → `User.save()` |
| **Fallback** | `reference` | default | Generic dependency | unclassified symbol use |

```python
STRUCTURAL = frozenset({"contains", "overrides"})  # excluded from coupling counts
```

**Contract surface** (`parameter_type` + `return_type`) matters for breaking-change detection: changing a type in these positions affects callers.

---

## 5. Graph Structure

> **Question answered**: What does the in-memory graph look like?

**File**: `services/graph/dependency_graph.py`

```mermaid
classDiagram
    class RustworkxDependencyGraph {
        _graph: rx.PyDiGraph
        _inheritance_graph: rx.PyDiGraph
        _package_graph: rx.PyDiGraph
        _symbol_to_node: Dict~str, int~
        +add_symbol(symbol_id, name, kind, file_path, line) → int
        +add_dependency(source, target, type, file, line) → bool
        +find_circular_dependencies(limit=50) → List
        +find_hotspots(threshold_std=1.5) → List
        +analyze_impact(symbol_id) → ImpactAnalysis
        +to_dict() → Dict
        +from_dict(data) → Self
    }
    class NodeData {
        symbol_id: str
        display_name: str
        kind: str
        file_path: str
        line_number: int
        is_external: bool
    }
    class EdgeData {
        dependency_type: str
        source_file: str
        source_line: int
        classification_source: str
    }
    RustworkxDependencyGraph *-- NodeData : nodes
    RustworkxDependencyGraph *-- EdgeData : edges
```

Three sub-graphs serve different query patterns:

| Sub-graph | Contains | Used By |
|-----------|----------|---------|
| `_graph` | All edge types | In-degree, hotspots, cycles, coupling |
| `_inheritance_graph` | `INHERITANCE` + `OVERRIDES` only | `get_subclasses()`, `get_overrides()`, `get_inheritance_depth()` |
| `_package_graph` | Package-level `depends_on` edges | Cross-package coupling, boundary analysis |

### Serialization

```python
# to_dict() output → gzip JSON
{
    "commit_hash": "abc123",
    "nodes": [{"symbol_id": "...", "kind": "class", "file_path": "...", ...}],
    "edges": [{"source": "...", "target": "...", "dependency_type": "call", ...}],
    "inheritance_edges": [{"child": "...", "parent": "..."}],
    "package_nodes": [{"package_id": "services.auth", "symbol_count": 12, ...}],
    "package_edges": [{"source": "api", "target": "services", "edge_types_aggregated": {"call": 15, "import": 3}, ...}],
    "file_to_package": {"services/auth.py": "services.auth", ...}
}
```

| Cache | Path | Format |
|-------|------|--------|
| Normal mode | `.portcullis/graph.json` | JSON |
| Deep history graphs | `.historepo/deep_history/graphs/{commit[:12]}.graph.json.gz` | gzip JSON |
| Deep history metrics | `.historepo/deep_history/snapshot_metrics/{commit[:12]}.metrics.json.gz` | gzip JSON |

---

## 6. Metrics Extraction

**File**: `cli/deep_history/snapshot.py` — `extract_metrics()` (target: <500ms for 14K-node graph)

```python
@dataclass
class SnapshotMetrics:
    total_nodes: int
    total_edges: int
    node_count_by_kind: Dict[str, int]          # {"class": 45, "function": 120, ...}
    edge_count_by_type: Dict[str, int]          # {"call": 500, "import": 200, ...}
    contains_edges: int
    overrides_edges: int
    inheritance_edges: int
    package_count: int
    cross_package_edges: int
    typed_edge_matrix: List[Tuple[str, str, str, int]]   # (src_pkg, tgt_pkg, edge_type, count)
    hotspot_symbols: List[Tuple[str, int]]               # top 100 by in-degree
    cycle_count: int
    cycle_edges: List[Tuple[str, str]]                   # (source, target) pairs
    max_inheritance_depth: int
    classes_with_overrides: int
    total_override_methods: int
```

Computation pipeline:

```python
def extract_metrics(graph: RustworkxDependencyGraph) -> SnapshotMetrics:
    # 1. Basic counts
    total_nodes = graph.total_nodes
    total_edges = graph.total_edges

    # 2. Node/edge breakdowns
    node_count_by_kind = Counter(sym["kind"] for sym in graph.iter_symbols())
    edge_count_by_type = Counter(e["dependency_type"] for e in graph.iter_dependencies())

    # 3. Package-level typed edge matrix
    #    For each edge, map source → src_pkg, target → tgt_pkg via file_to_package
    #    Filter: src_pkg != tgt_pkg (cross-package only)
    #    Aggregate: (src_pkg, tgt_pkg, edge_type) → count
    matrix, pkg_count, cross_pkg = _compute_typed_edge_matrix(graph)

    # 4. Hotspot symbols (top 100 by in-degree)
    hotspots = sorted(
        [(sym_id, graph.in_degree(sym_id)) for sym_id in graph.iter_symbols()],
        key=lambda x: -x[1]
    )[:100]

    # 5. Cycle detection
    cycles = graph.find_circular_dependencies(limit=100)

    # 6. Inheritance depth (BFS from roots of inheritance_graph)
    max_depth = _compute_max_inheritance_depth(graph)

    # 7. Override stats
    classes_with_overrides, total_overrides = _compute_override_stats(graph)
```

These metrics are what the 8 temporal analyses (§3.1–3.8 in CLI_ARCHITECTURE.md) consume. P0/P1 analyses use only `SnapshotMetrics`; P2 analyses load the full graph.

---

## 7. Concrete Example — End to End

A single Python file flowing through the entire pipeline:

```python
# services/auth.py
from models.user import User

class AuthService:
    def validate_token(self, token: str) -> User:
        user = User.find_by_token(token)
        return user
```

### Phase 1 — SCIP produces:

```
Document: relative_path="services/auth.py"
Occurrences:
  [0, 0, 25]  symbol="...models.user/User#"              roles=IMPORT
  [2, 6, 17]  symbol="...services.auth/AuthService#"      roles=DEFINITION
  [3, 8, 22]  symbol="...AuthService#validate_token()."   roles=DEFINITION
  [3, 28, 35]  symbol="...str#"                           roles=READ_ACCESS
  [3, 40, 44]  symbol="...models.user/User#"              roles=READ_ACCESS
  [4, 15, 32]  symbol="...models.user/User#find_by_token()." roles=READ_ACCESS
```

### Phase 2 — DependencyTracker produces:

| Pass | Action | Result |
|------|--------|--------|
| **1** | `AuthService#` → DEFINITION, kind=CLASS | Node: `AuthService` |
| **1** | `validate_token().` → DEFINITION, kind=METHOD | Node: `validate_token` |
| **1.5** | tree-sitter parses `from models.user import User` | Binding: `{"User" → ("models.user", "User")}` |
| **2a** | Import from `services/auth.py` → `models/user.py` | Visibility set: `{(services/auth.py, models/user.py)}` |
| **2b** | `User` at line 0 → SCIP `ROLE_IMPORT` | Edge: `auth.py` → `User`, type=**import** |
| **2b** | `User` at line 3 → tree-sitter: `RETURN_TYPE` context | Edge: `validate_token` → `User`, type=**return_type** |
| **2b** | `User.find_by_token()` at line 4 → tree-sitter: `CALL_EXPRESSION` + target is method | Edge: `validate_token` → `find_by_token`, type=**call** |
| **3** | `services/auth.py` → package `services` | Package node: `services` |
| **4** | `AuthService` contains `validate_token` (structural) | Edge: `AuthService` → `validate_token`, type=**contains** |

### Phase 3 — Graph output:

```
Nodes: [AuthService (class), validate_token (method), User (class), find_by_token (method)]
Edges:
  auth.py         → User              : import
  validate_token  → User              : return_type     ← contract surface
  validate_token  → find_by_token     : call
  AuthService     → validate_token    : contains        ← structural (gated)
```

The `return_type` edge is why a breaking-change detector would flag this if `User`'s interface changes — `validate_token` exposes `User` in its contract surface.
