# SCIP Knowledge Reference

A conceptual reference document for understanding SCIP symbol parsing, cross-file dependency analysis, and temporal architectural intelligence. This document captures key insights and rationale, not implementation details.

---

## Table of Contents

1. [SCIP Symbol Fundamentals](#scip-symbol-fundamentals)
2. [Why SCIP Cannot Handle Cross-File Dependencies](#why-scip-cannot-handle-cross-file-dependencies)
3. [Understanding `local N` Symbols](#understanding-local-n-symbols)
4. [The Hybrid Architecture Rationale](#the-hybrid-architecture-rationale)
5. [Pre-Computed Index Pattern](#pre-computed-index-pattern)
6. [Temporal Cross-File Analysis (V1)](#temporal-cross-file-analysis-v1)
7. [Multi-Language Scalability](#multi-language-scalability)
8. [Common Pitfalls](#common-pitfalls)

---

## SCIP Symbol Fundamentals

### What is a SCIP Symbol ID?

SCIP (Source Code Intelligence Protocol) uses fully-qualified symbol IDs that encode:
- Language and indexer info
- Package/module path
- Symbol type (via suffix patterns)
- Symbol name

**Example Structure**:
```
scip-python python . 1.0.0 services.compression/CompressionEngine#compress().
│          │      │ │     │                    │                 │
│          │      │ │     │                    │                 └─ Method suffix
│          │      │ │     │                    └─ Class#Method
│          │      │ │     └─ Module path
│          │      │ └─ Version
│          │      └─ Package manager
│          └─ Language
└─ Scheme
```

### Symbol Type Determination

The symbol type is encoded in the **suffix pattern**, not the name. This is the key insight for reliable parsing:

| Suffix Pattern | Type | Example |
|----------------|------|---------|
| Ends with `/` | MODULE | `services.compression/` |
| Ends with `#` (no `()`) | CLASS | `CompressionEngine#` |
| Ends with `().` (no `#`) | FUNCTION | `health_check().` |
| Has `#` AND ends with `().` | METHOD | `#compress().` |
| Has `#`, ends with `.`, no `()` | PROPERTY | `#status.` |
| Ends with `().(name)` | PARAMETER | `().(data)` |
| Starts with `local ` | LOCAL | `local 99` |

### Architectural vs Non-Architectural Symbols

For dependency analysis, only track **architectural** symbols:

| Track | Don't Track |
|-------|-------------|
| Module | Property |
| Class | Parameter |
| Function | Variable |
| Method | Local |

Properties and parameters are implementation details. Local variables are unresolved references.

---

## Why SCIP Cannot Handle Cross-File Dependencies

### The Core Limitation

SCIP requires a **buildable environment** to resolve symbols across files:
1. All dependencies must be installed
2. Correct Python/language version
3. Virtual environment properly configured
4. Type stubs available

### Historical Commits Don't Build

When analyzing git history:
- Dependencies change between commits
- Some commits have broken builds
- Package versions may no longer exist
- Build environment is ephemeral

### What SCIP CAN Do

Within a single file:
- Identify classes, methods, functions
- Provide qualified symbol IDs
- Track local definitions
- Handle imports (records them, doesn't resolve cross-file)

### What SCIP CANNOT Do Reliably

Across files:
- Resolve `CompressionEngine` to its definition file
- Track method call chains across modules
- Build full dependency graphs
- Trace inheritance hierarchies

### Why VS Code Handles This

VS Code's language servers (Pylance, etc.) work in a **live environment**:
- User has installed dependencies
- Editor runs on actual working code
- Build succeeds before analysis
- Can query at runtime

Historical git commits don't have this luxury.

---

## Understanding `local N` Symbols

### What Are They?

`local N` symbols (e.g., `local 99`, `local 142`) appear when SCIP cannot resolve a symbol to its qualified form.

### When They Appear

1. **Unresolved imports**: Package not installed
2. **Dynamic references**: `getattr()`, `importlib.import_module()`
3. **Type inference failures**: Complex patterns the indexer can't follow
4. **Missing type stubs**: Third-party library without type hints

### Example

```python
from missing_package import SomeClass  # Not installed

obj = SomeClass()  # SCIP can't resolve → local 99
obj.method()       # Also local → local 100
```

### How to Handle Them

For architectural analysis:
- **Filter them out**: They're noise for dependency tracking
- **Don't treat as errors**: This is expected behavior
- **High `local N` counts** indicate unresolved dependencies (e.g., virtualenv not activated)

---

## The Hybrid Architecture Rationale

### Core Insight

Use **each tool for what it does best**:

| Tool | Strength | Use For |
|------|----------|---------|
| SCIP | Qualified symbol IDs | Disambiguation, type detection |
| Import Parsing | Which symbols a file imports | Scoping search |
| Ripgrep | Fast text search | Finding usages |

### The "Scope-Then-Search" Pattern

Instead of searching the entire codebase:

1. **Parse imports** in each file to build `{symbol: source_module}` map
2. **Query import map** to find files that import the target symbol
3. **Ripgrep only those files** for specific usage patterns

This reduces search space from O(n) to O(relevant files).

### Why Not Just Ripgrep Everything?

Searching for `compress` in a large codebase will find:
- The class we want
- Unrelated classes with `compress` methods
- Variables named `compress`
- String literals containing "compress"
- Comments

Import awareness eliminates false positives from unrelated code.

### Variable Assignment Tracking

To attribute method calls:

```python
engine = CompressionEngine()  # Track: engine → CompressionEngine
engine.compress(data)         # Now we know this calls CompressionEngine.compress
```

Without this, `.compress()` could be any class's method.

---

## Pre-Computed Index Pattern

### The Key Optimization

Do **all expensive work at index time**, not query time.

### Traditional Approach (Slow)

```
Query: "What calls CompressionEngine.compress?"

1. Parse all files for imports
2. Find files importing CompressionEngine
3. Ripgrep those files for .compress(
4. Return results

Time: O(files) per query
```

### Pre-Computed Approach (Fast)

```
Index Time (once per commit):
1. For each file: parse imports
2. For each import: ripgrep usages immediately
3. Store: dependency_index[symbol] = [locations]

Query Time:
1. dependency_index["CompressionEngine#compress()."]
2. Return pre-computed list

Time: O(1) per query
```

### Break-Even Point

~8 queries make pre-computation worthwhile. For refactoring analysis, this is easily exceeded.

### What to Store

```json
{
  "dependents": {
    "services.compression/CompressionEngine#": [
      {"file": "app.py", "line": 5, "type": "import"},
      {"file": "app.py", "line": 45, "type": "instantiation"}
    ],
    "services.compression/CompressionEngine#compress().": [
      {"file": "app.py", "line": 46, "type": "method_call"},
      {"file": "handlers/upload.py", "line": 23, "type": "method_call"}
    ]
  }
}
```

---

## Temporal Cross-File Analysis (V1)

### The Core Insight

**Static snapshots tell you WHO depends on a symbol. Temporal analysis tells you HOW those dependencies are EVOLVING.**

A single snapshot: "X has 5 callers"

Temporal analysis reveals:
- "X had 2 callers 20 commits ago, now has 12" → **Emerging hotspot**
- "X had 8 callers, now has 0" → **Dead code candidate**
- "X's caller count: 3→7→2→8→3" → **Oscillating API**

### The "Covert Signals" Value Proposition

The real value isn't "who calls this" but:
- **Is this API stabilizing or churning?**
- **Is this code becoming more or less important?**
- **Where is the architecture drifting?**

These insights emerge from **patterns across time**, not static snapshots.

### Shallow History Approach

**Why "shallow"?** Analyzing full history is computationally prohibitive. Key insight: **recent trends matter more than ancient history**.

```python
LOOKBACK_DEPTH = 20  # commits (typically 2-4 weeks)
```

20 commits captures enough trend data while keeping compute bounded.

### Differential Indexing

The optimization that makes temporal analysis practical:

```
Naive:     20 commits × 500 files × 30ms = 5 minutes
Optimized: 20 commits × ~50 changed files × 30ms = 30 seconds
```

**Key insight**: Between commits, only ~10% of files change. Build each snapshot incrementally from the previous one, only re-indexing changed files and their importers.

### Temporal Metrics

**Coupling Velocity**: Rate of change in cross-file callers
- Positive velocity = accumulating callers
- Negative velocity = losing callers
- Normalized by mean to compare across symbols

**Trend Classification**:
- `increasing`: velocity > 0.1
- `decreasing`: velocity < -0.1
- `stable`: velocity near 0
- `oscillating`: frequent direction changes

**Emerging Hotspot Detection**:
```python
is_hotspot = (
    velocity > 0.2 and                    # Strong positive velocity
    current_callers > initial * 1.5       # 50%+ growth
)
```

**Dead Code Detection**:
```python
is_dead = (
    recent_callers == 0 and               # Zero callers recently
    had_callers_historically and          # But DID have callers before
    zero_for_N_commits                    # Grace period (e.g., 3 commits)
)
```

### Architectural Drift

Track how a file's **import graph** changes over the analysis window:

```
File: handlers/payment.py

20 commits ago: imports [models, utils, db]
Now: imports [models, utils, db, auth, cache, notifications]

Drift Score: 0.5 (50% of dependencies are new)
Insight: "Taking on new responsibilities. May be accumulating concerns."
```

### Oscillation Detection

Count direction changes in caller count:

```
Caller counts: [3, 7, 2, 8, 3, 9, 2]
               ↑  ↓  ↑  ↓  ↑  ↓    = 6 direction changes

Interpretation: Unstable/controversial API
```

Oscillation suggests:
- API design uncertainty
- Frequent refactoring in progress
- Competing usage patterns

### MCP Tool Applications

| Tool | Signal Used | Value |
|------|-------------|-------|
| `predict_change_impact` | Velocity, trend | Escalate risk for emerging hotspots |
| `get_load_bearing_symbols` | High callers + positive velocity | Find critical AND growing APIs |
| `get_dead_code_candidates` | Zero recent callers | Safe removal candidates |
| `get_file_drift` | Import changes | Detect scope creep |
| `get_unstable_apis` | Oscillation count | Identify controversial interfaces |

### Temporal Analysis vs. Temporal Coupling

| Aspect | Temporal Coupling (CouplingService) | Temporal Cross-File (V1) |
|--------|-------------------------------------|--------------------------|
| Tracks | File co-changes | Symbol caller evolution |
| Granularity | File-level | Symbol-level |
| Question answered | "What files change together?" | "How is this symbol's usage evolving?" |
| Signal type | Correlation | Trend direction |

They're complementary: coupling finds relationships, temporal analysis reveals their dynamics.

---

## Multi-Language Scalability

### Core Algorithm is Language-Agnostic

The algorithm doesn't change:
1. Parse imports
2. Track variable assignments
3. Find usages
4. Store edges
5. (V1) Analyze trends across commits

### What Changes Per Language

**Import Parsing**:
- Python: `from x import Y`, `import x.y`
- TypeScript: `import { Y } from 'x'`
- Java: `import x.y.Y;`
- Go: `import "x/y"`

**Instantiation Patterns**:
- Python: `Y()`
- TypeScript/Java: `new Y()`
- Go: `&Y{}` or `Y{}`

**Inheritance Detection**:
- Python: `class Foo(Bar):`
- TypeScript: `class Foo extends Bar`
- Java: `class Foo extends Bar`
- Go: Embedded structs

### Language Adapter Pattern

Each language implements:
```
parse_imports(content) → [ImportInfo]
get_instantiation_pattern(symbol) → regex
get_inheritance_pattern(symbol) → regex
get_method_call_pattern(method) → regex
```

The core index builder uses these adapters but remains unchanged.

### SCIP Suffix Patterns Are Language-Specific

Python uses `.`, `#`, `().` etc. Other languages have different conventions:
- TypeScript: Similar but with different module separators
- Java: Package notation with `.`
- Go: Package paths

When adding a new language, study its SCIP output to determine suffix patterns.

---

## Common Pitfalls

### Pitfall 1: Regex-Based Type Detection

**Wrong**: Using regex to guess symbol type from the name.

**Right**: Use suffix patterns to deterministically identify type FIRST.

### Pitfall 2: Destructive String Replacement

**Wrong**:
```python
for char in ["#", ".", "/", "(", ")"]:
    name = name.replace(char, "")  # Destroys ALL occurrences
```

**Right**: Use index-based slicing between known markers.

### Pitfall 3: Ignoring Aliases

**Wrong**: Only searching for `CompressionEngine` when file uses `from x import CompressionEngine as CE`.

**Right**: Parse aliases and search for both original name and alias.

### Pitfall 4: Query-Time Search

**Wrong**: Running ripgrep on every query.

**Right**: Pre-compute at index time for instant queries.

### Pitfall 5: Treating `local N` as Errors

**Wrong**: Failing when SCIP returns `local` symbols.

**Right**: Filter them out; they indicate unresolved references (expected for historical commits).

### Pitfall 6: Over-Engineering Disambiguation

**Wrong**: Building complex type inference to handle every edge case.

**Right**: For architectural analysis, 90% accuracy with confidence scores is sufficient. Over-reporting (false positives) is better than under-reporting (missed dependencies).

### Pitfall 7: Full-History Compute Trap (V1)

**Wrong**: Analyzing entire git history for perfect temporal data.

**Right**: Shallow history (20 commits) captures actionable trends without prohibitive compute cost. Recent patterns matter more than ancient history.

### Pitfall 8: Re-Indexing Everything Per Commit

**Wrong**: Full repository scan for each historical commit.

**Right**: Differential indexing - only re-index changed files and their importers. 10x speedup.

### Pitfall 9: Ignoring Import Graph Changes

**Wrong**: Only tracking caller counts.

**Right**: Also track which modules a file imports. Changes in import graph reveal architectural drift that caller counts miss.

---

## Key Takeaways

1. **SCIP is for intra-file analysis**, not cross-file dependency resolution
2. **Symbol type is in the suffix**, not the name
3. **`local N` symbols are expected**, not errors
4. **Pre-compute everything** at index time
5. **Scope before search** - use import maps to reduce search space
6. **Track variable assignments** to attribute method calls
7. **Language adapters** keep the core algorithm generic
8. **Shallow history (20 commits)** captures actionable trends
9. **Differential indexing** makes temporal analysis practical
10. **Temporal signals** reveal architecture health that static snapshots miss

---

## Related Documents

- `cross_file_dependency_implementation_plan.md` - V1 Shallow-History Cross-File implementation spec
- `type_first_parsing_implementation_plan.md` - Implementation plan for SCIP symbol parsing
- `cross_file_dependency_v1_workaround.md` - Original V1 workaround (agent-driven regex)
