# Pipeline Walkthrough: Source Code to Architectural Violations

Reference document. Read before conversations with Horace, Larry, or Olu.

---

## Part 1: What Goes In, What Comes Out

**Input:** A git repo with Python source files.
**Output:** A list of architectural violations with evidence — which function, which dependency, which layers, which line.

### Concrete example: the `handle_scip_tool` violation

In `historepo_ai/src/server/scip_tools.py:253`, the function `handle_scip_tool` calls `scip_service.store.get_available_commits()`. The `.store` attribute is a `SCIPStore` defined in `historepo_ai/src/storage/scip_store.py`. This is an interface-layer function reaching into the persistence layer, bypassing the service layer — a Law of Demeter violation.

Here is every pipeline stage this edge passes through:

1. **SCIP indexes the repo** → produces an occurrence: symbol `get_available_commits` referenced at `scip_tools.py:253`, defined in `scip_store.py`. This creates the pair `(scip_tools.py, scip_store.py)` in `scip_cross_file_pairs`.

2. **Tree-sitter parses `scip_tools.py`** → finds the AST node at line 253, column 42 (`get_available_commits` starts at character 42 in `available = await scip_service.store.get_available_commits(...)`). Walks up the ancestry: the reference is inside a `call` node (Python grammar). The classifier (`syntactic_context_classifier.py`) returns `SyntacticContext.CALL_EXPRESSION`.

3. **Edge type resolution** (`resolve_edge_type()`) → CALL_EXPRESSION + function symbol = `EdgeType.CALL`. Not INSTANTIATION (that requires a class symbol).

4. **Import visibility check** → `(scip_tools.py, scip_store.py)` exists in `scip_cross_file_pairs`. Edge passes. The `GraphIngester` writes a `:CALL` edge to Memgraph.

5. **CSV export** → The edge appears in `edges.csv` with `edge_type=CALL`, `source_node_id` pointing to `handle_scip_tool`, `target_node_id` pointing to `get_available_commits`.

6. **Layer classification** (`classifier.py:_match_layer`) → `scip_tools.py` starts with `historepo_ai/src/server/` → **interface**. `scip_store.py` starts with `historepo_ai/src/storage/` → **persistence**.

7. **Deny rule evaluation** (`rules.py:_check_deny_rules`) → Edge key is `(interface, persistence)`. The deny index has a rule for this pair: *"Interface layer bypassing service layer."* A `Violation` is created with `edge_type="CALL"`, `source_name="handle_scip_tool"`, `target_name="get_available_commits"`.

That violation tells you exactly what to fix: remove the `.store.get_available_commits()` chain call and route through the service layer instead.

---

## Part 2: The Graph Engine

### SCIP indexing

SCIP (Semanticdb for Code Intelligence Protocol) is a language-agnostic index format. `scip-python` is the Python indexer — it runs type inference and produces a protobuf file (`index.scip`) containing every symbol definition and reference in the codebase.

A SCIP occurrence has: symbol ID, file path, line, column range, and a `symbol_roles` bitmask (bit 0 = definition). For `get_available_commits`, SCIP produces a definition occurrence in `scip_store.py` and a reference occurrence in `scip_tools.py:253`.

What SCIP can see: cross-file symbol resolution with compiler-grade precision. If file A references a symbol defined in file B, SCIP knows.

What SCIP can't see: runtime semantics. It can't tell you whether a reference is a function call, a type annotation, or a class instantiation — it only knows "symbol X is referenced here."

**Code:** `scip_parser.py` — `SCIPParser.parse_index()` reads the protobuf, produces `SCIPOccurrence` objects (symbol, file_path, line, start_col, end_col, is_definition).

### Tree-sitter parsing

Tree-sitter is a grammar-based parser that builds a concrete syntax tree from source code. It extracts structural entities the graph needs as nodes.

**Code:** `tree_sitter_parser.py` — `TreeSitterParser.parse_directory()` walks every `.py` file. For each file:
- Creates a `MODULE` node (the file itself)
- `_walk()` recursively traverses the AST
- `_extract_class()` → `CLASS` node with base_classes, decorators
- `_extract_function()` → `FUNCTION` or `METHOD` node with parameters, return type
- `_extract_import()` → `ImportNode` with module path and imported names

Output: `List[CodeNode]` (structural nodes) + `List[ImportNode]` (import statements).

### Graph construction

The `GraphIngester` (`graph_ingester.py`) takes both data sources and builds a Memgraph graph:

1. **Nodes** — `ingest_code_nodes()`: each CodeNode becomes a labeled Memgraph node (`:Module`, `:Class`, `:Function`, `:Method`)
2. **CONTAINS edges** — `ingest_containment_edges()`: structural parent→child relationships derived from qualified names. Every code entity gets a dotted path that encodes its nesting: the file `historepo_ai/src/services/scip/scip_service.py` becomes the MODULE `historepo_ai.src.services.scip.scip_service`, a class inside it becomes `historepo_ai.src.services.scip.scip_service.SCIPService`, and a method inside that class becomes `historepo_ai.src.services.scip.scip_service.SCIPService.get_available_commits`. The ingester splits each qualified name to find its parent (everything before the last `.`) and creates a CONTAINS edge: MODULE →contains→ CLASS →contains→ METHOD. This encodes the structural nesting of the source code, not dependencies
3. **IMPORTS edges** — `ingest_import_edges()`: when Tree-sitter sees `from services.scip.scip_service import SCIPService` in a file, it records an ImportNode with `module="services.scip.scip_service"` and `names=["SCIPService"]`. The ingester resolves that module path to a MODULE node already in the graph and creates an IMPORTS edge from the importing file's MODULE node to the target MODULE node. If the target module isn't in the graph (e.g., `import json` — a stdlib module), the ingester creates an `:External` stub node so the import relationship is still recorded, but external stubs have no `file_path` and get classified as layer `"external"`, so they never trigger deny rules
4. **INHERITS edges** — `ingest_inheritance_edges()`: when Tree-sitter extracts a class like `class SCIPStore(BaseStore)`, it records `base_classes=["BaseStore"]` on the CLASS node. The ingester needs to resolve `"BaseStore"` to an actual node in the graph. It does this by checking three places in order: direct lookup by qualified name, same-module lookup (maybe `BaseStore` is defined in the same file), and import binding lookup (the file has `from .base_store import BaseStore`, so the ingester follows that import to find the real target). Once resolved, it creates an INHERITS edge from child class to base class
5. **SCIP enrichment** — `enrich_nodes_with_scip()`: at this point, Tree-sitter nodes and SCIP symbols exist independently — Tree-sitter knows "there's a class called `SCIPService` starting at line 25 of `scip_service.py`" and SCIP knows "there's a symbol `scip-python python ... SCIPService#` defined at line 25 of `scip_service.py`." The enrichment step matches them: for each CodeNode, it looks for a SCIP definition occurrence at the same (file_path, start_line) and links them by writing the SCIP symbol ID onto the graph node's `scip_symbol` property. This bridge is what enables step 6 (enriched edges) — without it, there's no way to connect SCIP's cross-file references back to the graph's nodes

### The gap

After steps 1-5, the graph has structural edges (CONTAINS, IMPORTS, INHERITS) but all cross-file symbol references from SCIP are generic REFERENCES. "Module A references module B" doesn't tell you whether A *calls* B, *instantiates* B, or just *type-annotates* with B. You can't write meaningful architectural rules against undifferentiated REFERENCES — the violation types are different, and the fixes are different.

---

## Part 3: Tree-sitter Enrichment

### What it does

Step 6 of the ingester: `create_enriched_reference_edges()` in `graph_ingester.py`. For every non-definition SCIP occurrence, it classifies the syntactic context using Tree-sitter AST analysis and writes a typed edge (CALL, INSTANTIATION, ATTRIBUTE_ACCESS, etc.) instead of generic REFERENCES.

### How classification works

The classifier (`syntactic_context_classifier.py:classify_syntactic_context()`) does:

1. **Find the AST node** at the occurrence's (line, column) position
2. **Walk up the ancestry** (up to 6 levels)
3. **Priority-based pattern matching** on ancestor node types:
   - `import_statement` / `import_from_statement` → IMPORT_STATEMENT
   - `decorator` → DECORATOR
   - `return_type` field of function → RETURN_TYPE
   - `typed_parameter` → PARAMETER_TYPE
   - `type` / `type_annotation` → TYPE_ANNOTATION
   - **`call` (Python grammar)** → CALL_EXPRESSION (if callee position; if qualifier, ATTRIBUTE_ACCESS)
   - `assignment` (left-hand side) → ASSIGNMENT_TARGET
   - `attribute` / `member_expression` → ATTRIBUTE_ACCESS
   - Fallback → GENERIC_REFERENCE

Then `resolve_edge_type()` combines context with symbol kind:
- CALL_EXPRESSION + class symbol → **INSTANTIATION** (constructor call)
- CALL_EXPRESSION + function symbol → **CALL**
- TYPE_ANNOTATION + any symbol → TYPE_REFERENCE
- IMPORT_STATEMENT → IMPORT

### Coordinate drift and the soft retry

SCIP and Tree-sitter sometimes disagree on the exact column offset of a symbol by ±1 character (different tokenization rules). When the AST node at the exact SCIP coordinates is a "miss indicator" — a node type that can't be the actual symbol (module, comment, expression_statement, ERROR) — the classifier retries at column±1. If someone asks *"is your AST matching exact?"*, the answer is: there's a soft retry for SCIP-to-Tree-sitter coordinate drift, but it's deterministic, not probabilistic. Same source code always produces the same SCIP coordinates and the same Tree-sitter AST, so the retry always takes the same path. The retry logic is in `classify_syntactic_context()` and records telemetry on soft retry hit/miss rates.

### Why this matters

The `get_services` function in our codebase has both IMPORT edges (pulling the `SCIPStore` module) and INSTANTIATION edges (constructing `SCIPStore()`). Both cross interface→persistence. But they mean different things architecturally: the IMPORT is a static dependency, the INSTANTIATION is a runtime coupling point. The violation report tells you *"interface instantiates persistence"* — that's an actionable finding. *"Interface references persistence"* is not.

### Determinism

Tree-sitter parsing is deterministic — same source code, same AST, always. The classification rules are pattern matching on AST node types, not probabilistic. The soft retry for coordinate drift (described above) is also deterministic. There are no random or model-based decisions anywhere in the classification chain.

---

## Part 4: Cross-File Edge Resolution

### The problem

SCIP tells us "symbol X at line 253 in `scip_tools.py` refers to symbol Y defined in `scip_store.py`." But how does that become a graph edge between two *nodes*?

### The flow (graph_ingester.py:create_enriched_reference_edges)

1. **Build a definition map**: `defs[symbol_id] → definition_occurrence` (the one with `is_definition=True`)
2. **Build container lookup**: for each file, a sorted list of (start_line, end_line, node_id) from CodeNodes. For an occurrence at line L, find the innermost container whose range covers L — that's the source node
3. **Build scip_cross_file_pairs**: for every reference occurrence where `occ.file_path != defs[occ.symbol].file_path`, add the pair `(source_file, def_file)` to the set. This is the authoritative source of truth for cross-file visibility
4. **For each reference occurrence**: find containing node (source), resolve target node via SCIP symbol, classify edge type via Tree-sitter, check import visibility, write edge

### scip_cross_file_pairs

These are computed directly from SCIP data: every reference occurrence that resolves to a definition in a different file produces a pair. Before this approach, the pipeline used `import_file_pairs` (derived from AST import statements), which missed many valid cross-file references because Python import paths don't always map cleanly to file paths. Switching to SCIP-derived pairs eliminated a 68.6% edge drop.

### Import visibility filter

`ImportVisibilityFilter` (`import_visibility.py`) gates every cross-file edge: if `(source_file, target_file)` is not in `scip_cross_file_pairs` (or its package entry point), the edge is dropped. This prevents false positives from symbol name collisions — two files can define `parse()` without creating phantom edges between them.

### Barrel detection and import-visible-file resolution

This is the most mechanically complex part of the pipeline. Here's the scenario:

A symbol like `User` is *defined* in `services/models.py` but *re-exported* through `services/__init__.py` (a "barrel" file). When a consumer writes `from services import User`, SCIP resolves the reference to the definition file (`services/models.py`). But the consumer's architectural relationship is with the package they imported from (`services/__init__.py`), not the internal file where the symbol happens to live.

`resolve_import_visible_file()` (`import_visibility.py`) detects this pattern:
1. Look up the target definition file's package entry point via `file_to_package_map` (e.g., `services/models.py` → `services/__init__.py`)
2. Check whether the source file imports the *package* (`services/__init__.py`) but *not* the definition file directly (`services/models.py`)
3. If yes: the consumer imported via the barrel. Return the `__init__.py` path as `import_visible_file`

This value is stored on the edge and used by deny rules (`rules.py:61-66`): when `edge.import_visible_file` is set, the deny rule classifies against the barrel file's layer instead of the definition file's layer. The reasoning: if you imported from the package's public API, your architectural dependency is on that package boundary, not on an internal implementation file. A symbol re-exported through a service-layer barrel should be evaluated as a service-layer dependency, even if the symbol's definition file sits in a different directory.

If someone asks *"why not just use the definition file's layer?"*: because that would penalize clean re-export patterns. A well-organized package that re-exports through `__init__.py` would generate violations based on internal file organization, not on the public API boundary the consumer actually depends on.

### Determinism

SCIP symbol resolution is deterministic — same indexed code, same cross-file references. One known limitation: `scip-python` doesn't set the Import role bit on occurrences, so we can't distinguish import-site references from usage-site references purely from SCIP. The Tree-sitter classifier handles this by checking for `import_statement` ancestors.

---

## Part 5: The Ontology Layer

### 1. Layer classification (`classifier.py:_match_layer`)

Path prefix matching, first-match-wins. The ontology YAML lists rules like `pattern: "historepo_ai/src/server/"` → `layer: interface`. The function iterates rules and returns the first match. Nodes with no `file_path` (external stubs) get `"external"`. No match → `"unclassified"`.

**Determinism:** Pure string prefix matching. 100% deterministic.

### 2. Role classification (`classifier.py:_match_role`)

Substring matching on node name: `"UserService".lower()` contains `"service"` → role `core_domain`. First-match-wins.

Three guards reduce false positives:
- **Guard 1** (kind filter): all role rules in `portcullis.ontology.yaml` specify `kind: CLASS`. MODULE, FUNCTION, and METHOD nodes are never role-classified.
- **Guard 2** (test exclusion): nodes in the `test` layer skip role classification entirely (`classifier.py:30`). A test named `TestUserService` doesn't get `core_domain`.
- **Guard 3** (rule ordering): more specific names first. `"orchestrat"` before `"service"` prevents `TaskOrchestrator` from matching `"service"`.

**Determinism: THIS IS A HEURISTIC.** `"UserService"` gets `core_domain` because the name contains `"service"`. After guards, precision is 90-100% on our codebase — but it's still name-based, not structural.

### 3. Deny rules (`rules.py:_check_deny_rules`)

Pre-indexes rules by `(from_layer, to_layer)`. For each dependency edge, looks up source and target layers. If the pair matches a deny rule, creates a violation.

Barrel import handling: if `edge.import_visible_file` is set, the effective target layer comes from the barrel file's path, not the definition file (`rules.py:61-66`). See Part 4 barrel detection for why.

**Determinism:** 100%. Edge has layers, rule has forbidden pair, match is boolean.

### 4. Threshold rules (`rules.py:_check_threshold_rules`)

Cross-layer fan-out per module. Three calibration principles:

1. **Unique target files, not raw edges** (`rules.py:128`): `cross_layer_targets[src.node_id].add(tgt.file_path)`. Six ATTRIBUTE_ACCESS edges to enums in one file = fan-out of 1, not 6.
2. **Runtime-only edge types**: `exclude_edge_types: ["IMPORTS", "IMPORT"]` removes static import stubs from coupling counts.
3. **Layer-specific overrides**: `interface: 15, persistence: 5, default: 8`. Interface modules (composition roots) naturally fan out more.

Only MODULE nodes are checked (`rules.py:132`). Per-role degree thresholds count total in+out degree for nodes with matching roles.

**Determinism:** 100% given the calibration parameters. The threshold values themselves (max=8, interface=15) are human-chosen parameters, not derived from data.

### 5. Role expectation rules (`rules.py:_check_role_expectation_rules`)

Pre-computes per-node stats: outbound edges to persistence, total out-degree. Then checks role-specific constraints:

- `orchestrator` + `max_direct_persistence_edges: 0` → orchestrators should delegate to services, never call storage directly
- `utility` + `max_out_degree: 5` → utilities with many outbound edges are accumulating business logic

**Determinism:** Deterministic evaluation, but depends on role classification which is heuristic.

### 6. Coupling matrix (`report.py:_coupling_matrix`)

Counts raw dependency edges between all layer pairs. Produces the matrix used in reports. Same-file edges count (they're still cross-layer if the layers differ, though this is rare). The matrix shows coupling density — different from fan-out which counts unique files.

---

## Part 6: Determinism Spectrum

| Component | Method | Deterministic? |
|---|---|---|
| SCIP indexing | Compiler-grade symbol resolution | Yes |
| Tree-sitter parsing | Grammar-based AST construction | Yes |
| Edge type classification | AST pattern matching on node types | Yes (with deterministic soft retry) |
| Cross-file resolution | SCIP occurrence data | Yes |
| Layer classification | Path prefix matching | Yes |
| Role classification | Name substring matching | **HEURISTIC** |
| Deny rule evaluation | Layer pair matching | Yes |
| Threshold calibration values | Human judgment (max=8, etc.) | **PARAMETERS** |
| Coupling matrix | Edge counting with filters | Yes |

**Why determinism matters:** An LLM reviewing code gives you a probabilistic opinion that changes between runs. This pipeline gives you a structural fact that is reproducible, auditable, and explainable. Same codebase → same graph → same violations → same coupling matrix. That's what makes it suitable for compliance, governance, and CI/CD integration where consistency matters.

**Where heuristics are acceptable:** Role classification doesn't need to be perfect because it feeds threshold rules and role expectations, not deny rules. A false positive in role classification means a threshold fires on the wrong node (noise, easily triaged). A false positive in deny rules would mean flagging a valid architectural edge as a violation (credibility-destroying). The pipeline is designed so that the highest-stakes decisions (deny rules) use only deterministic inputs — layers from paths, edge types from AST — and the lower-stakes decisions (thresholds, role expectations) are where heuristics are tolerated.

---

## Part 7: Unique Output

1. **Classified edge types on boundary violations.** Not *"module A references module B"* but *"handle_scip_tool calls get_available_commits, crossing from interface to persistence."* The edge type tells you the fix: move the call, not the import.

2. **Zero-cell proofs.** Not *"we didn't find violations"* but *"there are provably zero dependency edges from persistence to service across all 16 edge types."* This is a structural proof, not an absence of evidence. On our codebase: 4 coupling directions are provably zero.

3. **Architectural drift detection (future).** Because the analysis is deterministic, you can diff two snapshots: *"This PR added 2 new interface→persistence edges that didn't exist before."* An LLM reviewer can't do this because it doesn't maintain a stable representation between runs.

---

## Part 8: 30-Second Versions

**For Horace** (built the graph engine):
Your SCIP engine gives us compiler-grade symbol resolution across files. I added Tree-sitter enrichment to classify every cross-file edge by AST context — CALL vs INSTANTIATION vs ATTRIBUTE_ACCESS — by looking at the Tree-sitter ancestry at each SCIP occurrence coordinate (with a deterministic soft retry for coordinate drift). On top of that, the ontology classifies nodes into architectural layers by file path and evaluates every edge against deny rules. Barrel re-exports are handled by classifying against the package boundary the consumer imported from, not the internal definition file. The whole chain is deterministic except role classification which uses name heuristics. Result: 8 real violations on our codebase, 0 false positives, 99.68% clean rate.

**For Larry** (investor, understands software conceptually):
We analyze source code the way a compiler does — not with AI opinions, but with structural facts. We build a graph of every function, class, and dependency in the codebase, classify them into architectural layers, and check every connection against rules that say "this layer should never talk to that layer." The result is a deterministic, reproducible architectural health report. Same code, same report, every time. That's what makes it suitable for compliance and CI/CD — unlike AI-based code review, our findings don't change between runs.

**For Olu** (staff engineer, deep technical context):
We use SCIP for cross-file symbol resolution and Tree-sitter for AST-level edge classification. Every REFERENCES edge gets enriched to CALL, INSTANTIATION, ATTRIBUTE_ACCESS, etc. based on the syntactic context of the occurrence — deterministic pattern matching on AST node types, with a soft retry for SCIP-to-Tree-sitter coordinate drift. The ontology layer classifies nodes into architectural layers by path prefix and evaluates edges against deny rules — no LLM in the loop. Barrel re-exports are resolved so deny rules classify against the package boundary the consumer imported from, not the internal file. The only heuristic is role classification (substring matching on names, 90%+ precision after guards). On our own codebase: 8 violations, 0 false positives, 4 coupling directions provably zero across all edge types. The determinism is the point — you can diff two snapshots and get an exact architectural delta, which is what PR-level validation needs.
