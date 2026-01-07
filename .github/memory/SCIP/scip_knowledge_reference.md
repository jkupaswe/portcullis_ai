# SCIP Knowledge Reference

A conceptual reference document for understanding SCIP symbol parsing and cross-file dependency analysis. This document captures key insights and rationale, not implementation details.

---

## Table of Contents

1. [SCIP Symbol Fundamentals](#scip-symbol-fundamentals)
2. [Why SCIP Cannot Handle Cross-File Dependencies](#why-scip-cannot-handle-cross-file-dependencies)
3. [Understanding `local N` Symbols](#understanding-local-n-symbols)
4. [The Hybrid Architecture Rationale](#the-hybrid-architecture-rationale)
5. [Pre-Computed Index Pattern](#pre-computed-index-pattern)
6. [Multi-Language Scalability](#multi-language-scalability)
7. [Common Pitfalls](#common-pitfalls)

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
- ✅ Identify classes, methods, functions
- ✅ Provide qualified symbol IDs
- ✅ Track local definitions
- ✅ Handle imports (records them, doesn't resolve cross-file)

### What SCIP CANNOT Do Reliably

Across files:
- ❌ Resolve `CompressionEngine` to its definition file
- ❌ Track method call chains across modules
- ❌ Build full dependency graphs
- ❌ Trace inheritance hierarchies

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

## Multi-Language Scalability

### Core Algorithm is Language-Agnostic

The algorithm doesn't change:
1. Parse imports
2. Track variable assignments
3. Find usages
4. Store edges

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

---

## Key Takeaways

1. **SCIP is for intra-file analysis**, not cross-file dependency resolution
2. **Symbol type is in the suffix**, not the name
3. **`local N` symbols are expected**, not errors
4. **Pre-compute everything** at index time
5. **Scope before search** - use import maps to reduce search space
6. **Track variable assignments** to attribute method calls
7. **Language adapters** keep the core algorithm generic

---

## Related Documents

- `type_first_parsing_implementation_plan.md` - Implementation plan for SCIP symbol parsing
- `cross_file_dependency_implementation_plan.md` - Implementation plan for pre-computed dependency index
- `test_scip_parsing_validation.py` - Validation script for type-first parsing
