# SCIP Knowledge Reference for Portcullis AI

This document captures SCIP-specific knowledge relevant to implementing cross-file dependency tracking in this codebase.

---

## What is SCIP?

SCIP (Source Code Indexing Protocol) is a language-agnostic format for code intelligence data. It provides:
- Symbol definitions and references
- Cross-file navigation
- Type information
- Documentation extraction

**Key insight for V1:** SCIP excels at in-file precision but underreports cross-file dependencies when symbols are referenced dynamically or through complex import patterns.

---

## SCIP in This Codebase

### Core SCIP Services

| File | Purpose |
|------|---------|
| `historepo_ai/src/services/scip_service.py` | SCIP index generation orchestration |
| `historepo_ai/src/services/temporal/temporal_scip_service.py` | Temporal SCIP indexing across commits |
| `historepo_ai/src/storage/scip_store.py` | SCIP index persistence |
| `historepo_ai/src/models/scip_schemas.py` | Schema definitions |

### SCIP Index Structure

The SCIP index is parsed and stored as a dictionary with this structure:

```python
# From dependency_tracker.py - how SCIP index is processed
{
    "documents": [
        {
            "relative_path": "src/services/compression.py",
            "occurrences": [
                {
                    "symbol": "scip-python python historepo_ai 0.1.0 `compression`/CompressionEngine#compress().",
                    "symbol_roles": 1,  # 1 = Definition, 0 = Reference
                    "range": [45, 4, 45, 12],  # [start_line, start_col, end_line, end_col]
                }
            ],
            "symbols": [
                {
                    "symbol": "scip-python python historepo_ai 0.1.0 `compression`/CompressionEngine#",
                    "kind": "Class",
                    "display_name": "CompressionEngine",
                    "signature_documentation": {...}
                }
            ]
        }
    ]
}
```

### Symbol ID Format

SCIP symbol IDs follow this pattern:
```
scip-{language} {package} {version} `{module_path}`{class}#{method}().
```

**Examples from this codebase:**
```
scip-python python historepo_ai 0.1.0 `services/graph/`RustworkxDependencyGraph#get_dependents().
scip-python python historepo_ai 0.1.0 `services/temporal/`BreakingChangeDetector#
scip-python python historepo_ai 0.1.0 `services/`CouplingService#analyze_impact().
```

**For V1 cross-file index:** We use simplified `ClassName.method_name` keys (e.g., `RustworkxDependencyGraph.get_dependents`) rather than full SCIP symbol IDs for:
- Easier ripgrep pattern matching
- More intuitive lookup interface
- Alignment with how developers think

---

## Symbol Roles (Bitmask)

The `symbol_roles` field is a bitmask indicating the occurrence type:

| Value | Meaning | Significance |
|-------|---------|--------------|
| 1 | Definition | Where symbol is declared |
| 0 | Reference | Where symbol is used |
| 2 | Import | Import statement |
| 4 | Write | Assignment target |
| 8 | Read | Value read |

**How this codebase uses it:** `dependency_tracker.py:302-358` filters for definition occurrences (role=1) in Pass 1, then processes reference occurrences (role=0) in Pass 2.

```python
# From dependency_tracker.py:456-475
def _determine_dependency_type_from_target(self, target_symbol: str, symbol_roles: int) -> str:
    if symbol_roles & 2:  # Import role
        return "import"
    elif "#" in target_symbol and "()" in target_symbol:
        return "call"
    elif target_symbol.endswith("#"):
        return "inheritance"
    else:
        return "reference"
```

---

## Two-Pass Graph Building

The codebase uses a two-pass approach to build dependency graphs from SCIP indices:

### Pass 1: Create Nodes from Definitions (lines 302-358)

```python
# Only architectural symbols become nodes
ARCHITECTURAL_KINDS = {"module", "class", "function", "method"}

for doc in index.get("documents", []):
    file_path = doc.get("relative_path", "")
    for occ in doc.get("occurrences", []):
        # Only definitions (symbol_roles & 1)
        if occ.get("symbol_roles", 0) & 1:
            kind = self._get_symbol_kind(occ["symbol"])
            if kind in ARCHITECTURAL_KINDS:
                graph.add_symbol(
                    symbol_id=occ["symbol"],
                    kind=kind,
                    file_path=file_path,
                    line_number=occ["range"][0],
                )
```

### Pass 2: Create Edges from References (lines 364-416)

```python
for doc in index.get("documents", []):
    file_path = doc.get("relative_path", "")
    for occ in doc.get("occurrences", []):
        # Only references (not definitions)
        if not (occ.get("symbol_roles", 0) & 1):
            target_symbol = occ["symbol"]
            line = occ["range"][0]

            # Find enclosing source symbol (the caller)
            source_symbol = self._find_enclosing_definition(file_path, line, definitions)

            if source_symbol and target_symbol in graph:
                graph.add_dependency(
                    source_symbol=source_symbol,
                    target_symbol=target_symbol,
                    source_file=file_path,
                    source_line=line,
                )
```

---

## What SCIP Captures Well

1. **Direct imports**
   ```python
   from compression import CompressionEngine  # SCIP sees this
   ```

2. **Method calls on typed variables**
   ```python
   engine: CompressionEngine = get_engine()
   engine.compress(data)  # SCIP sees if type inference works
   ```

3. **Class inheritance**
   ```python
   class LZWStrategy(CompressionStrategy):  # SCIP captures inheritance edge
   ```

4. **Static method calls**
   ```python
   CompressionEngine.from_config(cfg)  # SCIP sees direct class reference
   ```

---

## What SCIP Misses (V1 Must Address)

### 1. Dynamic Variable Assignment

```python
# SCIP loses the connection
engine = factory.create_engine("lzw")  # Returns CompressionEngine
engine.compress(data)  # SCIP doesn't know engine is CompressionEngine
```

**V1 strategy:** Skip for now. Ripgrep pattern matching on `ClassName.method(` catches static calls.

### 2. Import Aliasing

```python
from compression import CompressionEngine as CE
ce = CE()
ce.compress(data)  # SCIP may not link CE back to CompressionEngine
```

**V1 strategy:** Skip alias resolution. Document as known limitation.

### 3. Star Imports

```python
from compression import *
engine = CompressionEngine()  # Which file did this come from?
```

**V1 strategy:** Skip `from x import *`. Encourage explicit imports.

### 4. Cross-Module References Without Import

```python
# In file A
def process(engine):
    engine.compress(data)  # engine param - no import of CompressionEngine

# If engine is passed from file B that created it,
# SCIP doesn't connect file A to CompressionEngine
```

**V1 strategy:** Ripgrep finds `.compress(` calls; import check confirms relevance.

---

## SCIP Symbol Resolution in This Codebase

### Resolving Symbol Names

The codebase has logic to resolve human-readable symbol names to SCIP IDs:

```python
# From temporal_tools.py - symbol resolution
async def _resolve_symbol(
    symbol_name: str,
    file_path: Optional[str],
    graph: RustworkxDependencyGraph
) -> Optional[str]:
    """Resolve 'CompressionEngine.compress' to full SCIP ID."""

    # Try exact match first
    if symbol_name in graph._symbol_id_to_node:
        return symbol_name

    # Try matching by suffix
    for scip_id in graph._symbol_id_to_node.keys():
        if scip_id.endswith(f"#{symbol_name}()."):
            return scip_id
        if scip_id.endswith(f"/{symbol_name}#"):
            return scip_id

    # Try class.method pattern
    if "." in symbol_name:
        class_name, method_name = symbol_name.rsplit(".", 1)
        for scip_id in graph._symbol_id_to_node.keys():
            if f"/{class_name}#{method_name}()" in scip_id:
                return scip_id

    return None
```

### V1 Index Key Strategy

For the PrecomputedDependencyIndex, use simplified keys that match this resolution pattern:

```python
# Index keys for V1
"CompressionEngine.compress"  # -> matches SCIP ending in /CompressionEngine#compress().
"CouplingService.analyze_impact"  # -> matches SCIP ending in /CouplingService#analyze_impact().

# NOT full SCIP IDs - too verbose and hard to match
```

---

## Existing Cross-File Discovery Mechanisms

### 1. IDE Search Integration (temporal_tools.py:862-922)

```python
# predict_change_impact already supports IDE search results
additional_references = arguments.get("additional_references", [])

# IDE finds references SCIP misses
ide_files = set(ref.get("file") for ref in additional_references if ref.get("file"))
scip_files = set(affected_files)
ide_only = ide_files - scip_files

if len(ide_only) > len(scip_files) and len(ide_only) > 2:
    # IDE found significant references SCIP missed - escalate risk
    risk_level = escalate(risk_level)
```

### 2. Cross-File Pattern Generator (cross_file_pattern_generator.py)

Generates regex patterns to find cross-file references:

```python
PYTHON_IMPORT_PATTERNS = [
    r"from\s+{module}\s+import\s+.*\b{name}\b",
    r"import\s+{module}",
]

PYTHON_USAGE_PATTERNS = {
    SymbolCategory.CLASS: [
        r"\b{name}\s*\(",              # Instantiation
        r":\s*{name}\b",               # Type hints
        r"class\s+\w+\s*\([^)]*{name}[^)]*\)",  # Inheritance
    ],
    SymbolCategory.FUNCTION: [
        r"\b{name}\s*\(",              # Function call
    ],
}
```

### 3. Temporal Coupling (coupling_service.py)

Catches implicit dependencies through co-change analysis:

```python
# Files that frequently change together have implicit coupling
# Even if SCIP doesn't see a direct dependency

coupling_strength = weighted_cooccurrences / total_commits
# > 0.7 = high coupling (warn on separate changes)
```

---

## V1 Integration Strategy

### Augment, Don't Replace

```python
def get_dependents(
    self,
    symbol_id: str,
    include_cross_file: bool = False,  # Feature flag
) -> List[str]:
    # Always get SCIP results first
    scip_results = self._get_scip_dependents(symbol_id)

    if not include_cross_file:
        return scip_results  # Existing behavior preserved

    # Augment with cross-file index
    cross_file_results = self._cross_file_index.get_callers(symbol_id)

    # Merge, deduplicate, return
    return self._merge_results(scip_results, cross_file_results)
```

### Confidence Scoring

When SCIP and cross-file index both find a reference:
```python
if in_scip and in_cross_file:
    confidence = 1.0  # Both agree
elif in_cross_file:
    confidence = 0.85  # Cross-file index only (SCIP missed it)
elif in_scip:
    confidence = 0.99  # SCIP only (cross-file index missed it - less common)
```

---

## Testing SCIP Accuracy

### Current Test Approach

```python
# From the codebase - testing SCIP index quality
def test_scip_captures_method_call():
    index = scip_service.build_index()
    graph = tracker.build_graph_from_index(index)

    # CompressionEngine.compress should have dependents
    dependents = graph.get_dependents(
        "scip-python python historepo_ai 0.1.0 `compression`/CompressionEngine#compress()."
    )

    assert len(dependents) > 0, "SCIP should find callers"
```

### V1 Accuracy Testing

```python
# Compare SCIP vs cross-file index
async def measure_cross_file_accuracy():
    scip_dependents = graph.get_dependents(symbol_id)
    cross_file_dependents = index.method_callers.get(simplified_key, [])

    # Ground truth: manual inspection or IDE reference search
    ground_truth = manually_verified_callers(symbol_id)

    scip_recall = len(set(scip_dependents) & ground_truth) / len(ground_truth)
    cross_file_recall = len(set(cross_file_dependents) & ground_truth) / len(ground_truth)
    combined_recall = len((set(scip_dependents) | set(cross_file_dependents)) & ground_truth) / len(ground_truth)

    print(f"SCIP recall: {scip_recall:.2%}")
    print(f"Cross-file recall: {cross_file_recall:.2%}")
    print(f"Combined recall: {combined_recall:.2%}")  # Target: > 90%
```

---

## Key Files for V1 Implementation

| File | What to Do |
|------|------------|
| `services/graph/precomputed_dependency_index.py` | NEW - Core V1 implementation |
| `services/graph/dependency_graph.py:586-598` | Modify `get_dependents()` with feature flag |
| `server/temporal_tools.py:751-922` | Integrate into `predict_change_impact` |
| `services/temporal/dependency_tracker.py:284-418` | Reference for SCIP parsing patterns |

---

## Common Pitfalls

### 1. SCIP Symbol ID Matching

SCIP IDs include version strings and can change between builds:
```
scip-python python historepo_ai 0.1.0 `...`  # Version may change
```

**Mitigation:** Match on suffix pattern, not exact string.

### 2. Range Interpretation

SCIP ranges are 0-indexed:
```python
range = [45, 4, 45, 12]  # Line 45 (0-indexed = line 46 in editor), cols 4-12
```

**Mitigation:** Add 1 when displaying to users.

### 3. Local Symbols

SCIP generates "local N" symbols for variables without cross-file significance:
```
local 0  # First local variable in a function
local 1  # Second local variable
```

**Mitigation:** Filter these out; they're not useful for cross-file tracking.

### 4. Missing Type Information

Python's dynamic typing means SCIP may not infer types:
```python
def process(engine):  # engine type unknown to SCIP
    engine.compress(data)  # SCIP can't link to CompressionEngine
```

**Mitigation:** V1 uses ripgrep + import analysis instead of relying on type inference.
