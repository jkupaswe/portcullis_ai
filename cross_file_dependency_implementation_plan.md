# Cross-File Dependency V1 Implementation Plan

**Version:** 1.0 (Minimal Viable)
**Target:** Ship in 1 week
**Scope:** `predict_change_impact` tool only

---

## Problem Statement

SCIP provides excellent in-file symbol resolution but underreports cross-file dependencies. When analyzing `CompressionEngine.compress()`, SCIP correctly identifies local callers within the same file but misses callers from other files that import and invoke the method.

**Evidence from current codebase:**
- `RustworkxDependencyGraph.get_dependents()` returns symbol IDs, but many cross-file references show as "local N" symbols
- `predict_change_impact` already supports `additional_references` parameter for IDE search results to supplement SCIP (see `temporal_tools.py:862-922`)
- Temporal coupling via `CouplingService` catches file-level co-occurrence but lacks symbol-level precision

---

## V1 Scope (Strict Boundaries)

### IN SCOPE

| Component | Description |
|-----------|-------------|
| `PrecomputedDependencyIndex` | New class for cross-file dependency lookups |
| Import map | `file → [imported_symbols]` mapping |
| Method caller index | `"Class.method" → [DependencyLocation]` |
| Single integration | `predict_change_impact` tool only |
| Feature flag | `include_cross_file=False` default |
| HEAD-only builds | Full rebuild on each invocation |

### OUT OF SCOPE (V2+)

| Feature | Reason to Defer |
|---------|-----------------|
| Variable assignment tracking | Hard problem, separate spike needed |
| `CouplingService` integration | Already works at file level; don't conflate |
| `IncrementalDependencyGraph` integration | V1 can rebuild fully |
| Per-commit index storage | Optimize after proving value |
| All other MCP tool integrations | Ship one, validate, expand |
| Import alias resolution (`as` imports) | Edge case, handle after core works |
| `from x import *` handling | Edge case, skip for V1 |

---

## Architecture

### PrecomputedDependencyIndex Schema

```python
@dataclass
class DependencyLocation:
    """Location where a symbol is referenced."""
    file_path: str
    line_number: int
    column: int
    context: str  # The line of code (for display)
    confidence: float  # 0.0-1.0

@dataclass
class PrecomputedDependencyIndex:
    """Cross-file dependency index built from AST parsing + ripgrep."""

    # Import map: which files import which symbols
    # Key: file_path, Value: list of imported symbol names
    imports_by_file: Dict[str, List[str]]

    # Reverse import map: which files import a given symbol
    # Key: symbol_name (e.g., "CompressionEngine"), Value: list of file paths
    files_importing: Dict[str, List[str]]

    # Method callers: where methods are called from
    # Key: "ClassName.method_name", Value: list of call locations
    method_callers: Dict[str, List[DependencyLocation]]

    # Build metadata
    commit_hash: str
    built_at: datetime
    file_count: int
    symbol_count: int
```

### Index Key Format Decision

**Decision:** Use `ClassName.method_name` format (not fully qualified SCIP symbol ID).

**Rationale:**
- Matches how developers think about code
- Aligns with ripgrep search patterns
- SCIP symbol IDs can be used for disambiguation when needed via existing `_symbol_id_to_node` map

**Example:**
```python
# Key format
"CompressionEngine.compress"  # Preferred
"LZWStrategy.encode"          # Preferred

# NOT these formats (too verbose for lookup):
# "scip-python python historepo_ai 0.1.0 `historepo_ai/services/`CompressionEngine#compress()."
```

---

## Implementation Steps

### Day 1-2: PrecomputedDependencyIndex Core

**File:** `historepo_ai/src/services/graph/precomputed_dependency_index.py`

```python
class PrecomputedDependencyIndexBuilder:
    """Builds cross-file dependency index from source files."""

    def __init__(self, repo_path: str):
        self.repo_path = repo_path
        self._imports_by_file: Dict[str, List[str]] = {}
        self._files_importing: Dict[str, List[str]] = defaultdict(list)
        self._method_callers: Dict[str, List[DependencyLocation]] = defaultdict(list)

    async def build(self) -> PrecomputedDependencyIndex:
        """Build index at current HEAD."""
        # Step 1: Parse imports from all Python files (AST-based)
        await self._parse_all_imports()

        # Step 2: Find method calls via scoped ripgrep
        await self._find_method_calls()

        return PrecomputedDependencyIndex(
            imports_by_file=self._imports_by_file,
            files_importing=dict(self._files_importing),
            method_callers=dict(self._method_callers),
            commit_hash=self._get_current_commit(),
            built_at=datetime.now(),
            file_count=len(self._imports_by_file),
            symbol_count=len(self._method_callers),
        )

    async def _parse_all_imports(self):
        """Parse import statements from all Python files using AST."""
        python_files = glob.glob(f"{self.repo_path}/**/*.py", recursive=True)

        for file_path in python_files:
            try:
                with open(file_path) as f:
                    tree = ast.parse(f.read())

                imports = []
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            imports.append(alias.name.split('.')[-1])
                    elif isinstance(node, ast.ImportFrom):
                        # Skip "from x import *" for V1
                        if node.module:
                            for alias in node.names:
                                if alias.name != '*':
                                    imports.append(alias.name)

                rel_path = os.path.relpath(file_path, self.repo_path)
                self._imports_by_file[rel_path] = imports

                # Build reverse index
                for symbol in imports:
                    self._files_importing[symbol].append(rel_path)

            except SyntaxError:
                continue  # Skip unparseable files

    async def _find_method_calls(self):
        """Find method calls using ripgrep, scoped to files that import the class."""
        # Get known classes from SCIP or AST scan
        known_classes = await self._get_known_classes()

        for class_name in known_classes:
            # Only search files that import this class
            importing_files = self._files_importing.get(class_name, [])
            if not importing_files:
                continue

            # Search for method calls: pattern like "instance.method(" or "ClassName.method("
            pattern = rf"\b{class_name}\s*\.\s*(\w+)\s*\("

            for file_path in importing_files:
                full_path = os.path.join(self.repo_path, file_path)
                matches = await self._ripgrep_file(full_path, pattern)

                for match in matches:
                    method_name = match['captured_group']
                    key = f"{class_name}.{method_name}"

                    self._method_callers[key].append(DependencyLocation(
                        file_path=file_path,
                        line_number=match['line_number'],
                        column=match['column'],
                        context=match['line_content'],
                        confidence=0.99,  # Direct method call = high confidence
                    ))
```

### Day 3: Integration with predict_change_impact

**File:** `historepo_ai/src/server/temporal_tools.py` (modify existing)

```python
async def _handle_predict_change_impact(
    arguments: Dict[str, Any],
    temporal_service: TemporalSCIPService
) -> str:
    symbol_name = arguments.get("symbol_name", "")
    file_path = arguments.get("file_path")
    include_transitive = arguments.get("include_transitive", True)
    include_cross_file = arguments.get("include_cross_file", False)  # NEW: Feature flag
    additional_references = arguments.get("additional_references", [])

    # Existing SCIP analysis...
    direct_dependents = graph.get_dependents(resolved_id)

    # NEW: Augment with cross-file index if enabled
    cross_file_refs = []
    if include_cross_file:
        index = await _get_or_build_cross_file_index(temporal_service)
        cross_file_refs = index.get_callers(symbol_name, file_path)

        # Merge with SCIP results, deduplicating
        for ref in cross_file_refs:
            if ref.file_path not in scip_files:
                # SCIP missed this - add to results
                ...

    # Rest of existing logic...
```

### Day 4: Confidence Model

**Simple two-tier model for V1:**

| Scenario | Confidence |
|----------|------------|
| Direct import + method call found | 0.99 |
| Import found but method call not confirmed | 0.85 |
| Neither (fallback/heuristic match) | 0.70 |

```python
def calculate_confidence(
    has_import: bool,
    has_method_call: bool,
) -> float:
    if has_import and has_method_call:
        return 0.99  # High confidence: both signals present
    elif has_import:
        return 0.85  # Medium: imported but call site not confirmed
    else:
        return 0.70  # Low: heuristic match only
```

### Day 5: Testing & Validation

**Test on Portcullis codebase itself:**

```python
# Test cases to validate:
test_cases = [
    # Symbol name, expected file count (approximate)
    ("RustworkxDependencyGraph.get_dependents", 3),  # Called from detector, tracker, etc.
    ("CouplingService.analyze_impact", 2),
    ("TemporalSCIPService.get_commit_graph", 4),
]

async def test_cross_file_accuracy():
    index = await builder.build()

    for symbol, expected_min in test_cases:
        callers = index.method_callers.get(symbol, [])
        assert len(callers) >= expected_min, f"{symbol}: expected {expected_min}+, got {len(callers)}"
```

---

## Integration Point: RustworkxDependencyGraph.get_dependents()

**Location:** `historepo_ai/src/services/graph/dependency_graph.py:586-598`

**Current implementation:**
```python
def get_dependents(self, symbol_id: str) -> List[str]:
    """Get symbols that depend on this symbol."""
    if symbol_id not in self._symbol_id_to_node:
        return []

    node_idx = self._symbol_id_to_node[symbol_id]
    predecessors = self._graph.predecessors(node_idx)
    return [self._node_to_symbol_id[p] for p in predecessors if p in self._node_to_symbol_id]
```

**V1 augmentation (feature-flagged):**
```python
def get_dependents(
    self,
    symbol_id: str,
    include_cross_file: bool = False,  # NEW
    cross_file_index: Optional[PrecomputedDependencyIndex] = None,  # NEW
) -> List[str]:
    """Get symbols that depend on this symbol."""
    # Existing SCIP-based lookup
    scip_dependents = self._get_scip_dependents(symbol_id)

    if not include_cross_file or cross_file_index is None:
        return scip_dependents

    # Augment with cross-file index
    symbol_name = self._extract_symbol_name(symbol_id)  # e.g., "CompressionEngine.compress"
    cross_file_locs = cross_file_index.method_callers.get(symbol_name, [])

    # Convert locations back to symbol IDs where possible
    cross_file_symbols = []
    for loc in cross_file_locs:
        # Try to find enclosing symbol at this location
        enclosing = self._find_enclosing_symbol(loc.file_path, loc.line_number)
        if enclosing and enclosing not in scip_dependents:
            cross_file_symbols.append(enclosing)

    return scip_dependents + cross_file_symbols
```

---

## File Structure

```
historepo_ai/src/services/graph/
├── dependency_graph.py              # Existing - minor modification
├── incremental_dependency_graph.py  # Existing - NO CHANGES for V1
├── precomputed_dependency_index.py  # NEW - core V1 implementation
└── __init__.py                      # Export new class
```

---

## Success Criteria

| Metric | Target |
|--------|--------|
| Accuracy on test cases | ≥90% of known cross-file calls found |
| Build time (Portcullis repo) | <30 seconds |
| Index size | <5MB for Portcullis |
| False positive rate | <10% |

---

## Questions to Answer Before Building

1. **Index key format:** Using `ClassName.method_name` - is disambiguation needed for same-named methods in different classes?
   - **Answer:** For V1, prefix with module path only if collision detected during build

2. **`from x import *` handling:** Skip entirely for V1?
   - **Answer:** Yes, skip. Document as known limitation.

3. **Acceptable build time:** What's the upper bound?
   - **Answer:** 30 seconds for Portcullis-sized repos. Can optimize later.

4. **Index storage:** Persist to disk or rebuild each time?
   - **Answer:** Rebuild each time for V1. Cache in memory during session.

---

## Risk Mitigation

| Risk | Mitigation |
|------|------------|
| Ripgrep too slow on large repos | Scope search to importing files only |
| False positives from string matches | Require import presence for high confidence |
| SCIP symbol ID mismatch | Use simplified `Class.method` keys, not full SCIP IDs |
| Index stale after file changes | Rebuild on-demand, no caching for V1 |

---

## V2 Roadmap (Post-Validation)

After V1 ships and is validated on OfferLetR pilot:

1. **Variable assignment tracking** - Handle `engine = CompressionEngine(); engine.compress()`
2. **Per-commit index storage** - Avoid rebuilds on historical queries
3. **IncrementalDependencyGraph integration** - Efficient updates
4. **Additional MCP tool integrations** - `get_symbol_timeline`, `analyze_breaking_changes`
5. **Import alias resolution** - Handle `from x import Y as Z`
6. **Cross-language support** - TypeScript, Go, Java

---

## Appendix: Existing Integration Points

### predict_change_impact (temporal_tools.py:751-922)
- Already supports `additional_references` for IDE search augmentation
- Risk escalation logic at lines 903-911 compares IDE vs SCIP coverage
- Natural integration point for cross-file index

### RustworkxDependencyGraph.get_dependents (dependency_graph.py:586-598)
- Returns predecessors in the dependency graph
- Can be extended with optional cross-file augmentation

### BreakingChangeDetector._find_all_dependents (breaking_change_detector.py:53-68)
- Uses graph.get_dependents() - will automatically benefit from V1 enhancement
- No direct changes needed for V1

### CouplingService (coupling_service.py:61-476)
- Orthogonal to V1 scope - handles temporal file coupling
- V2 could merge semantic + temporal signals
