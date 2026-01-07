# Type-First SCIP Symbol Parsing: Implementation Plan

## Executive Summary

This document provides a complete implementation plan for replacing the current regex-based SCIP symbol parsing with a deterministic type-first approach. The goal is to eliminate symbol name truncation issues (e.g., `validate_code_not` instead of `validate_code_not_empty`) that affect dependency tracking reliability.

**Validation Status**: 107/107 tests passed against real SCIP index data.
**Validation Script**: `test_scip_parsing_validation.py` (root of repository)

---

## Table of Contents

1. [Problem Statement](#problem-statement)
2. [Root Cause Analysis](#root-cause-analysis)
3. [The Type-First Solution](#the-type-first-solution)
4. [Files to Modify](#files-to-modify)
5. [Implementation Steps](#implementation-steps)
6. [Risk Areas & Mitigations](#risk-areas--mitigations)
7. [Testing Strategy](#testing-strategy)
8. [Rollback Plan](#rollback-plan)

---

## Problem Statement

### Symptoms
- Method names with underscores get truncated: `validate_code_not_empty` → `validate_code_not`
- Inconsistent symbol names across different parts of the system
- Dependency tracking shows unreliable results

### Impact
- Breaking change detection misses affected symbols
- Dependency graphs have incorrect node names
- Symbol lookups fail due to name mismatches

---

## Root Cause Analysis

### Issue #1: 8 Divergent `_extract_display_name` Implementations

The codebase has **8 different implementations** that produce different results for the same SCIP ID:

| File | Line | Logic | Problem |
|------|------|-------|---------|
| `scip_schemas.py` | 366 | `replace()` ALL chars | **DESTRUCTIVE** - concatenates everything |
| `dependency_graph.py` | 581 | Split `/`, rstrip | Missing type awareness |
| `dependency_tracker.py` | 477 | Regex patterns | Most correct, but fragile |
| `symbol_name_resolver.py` | 393 | Regex + fallbacks | Complex, can over-strip |
| `symbol_resolver.py` | 549 | Split + rstrip | Missing method handling |
| `scip_service.py` | 496 | Split + rstrip | Same issues |
| `temporal_scip_service.py` | 4565 | Varies | Need to check |
| `incremental_dependency_graph.py` | 167 | Delegates | Inherits issues |

### Issue #2: The `scip_schemas.py` Bug (Worst Offender)

```python
# CURRENT CODE - DESTRUCTIVE
@staticmethod
def get_display_name(symbol: str) -> str:
    parts = symbol.split(" ")
    last = parts[-1]
    for suffix in ["#", ".", "/", "(", ")"]:
        last = last.replace(suffix, "")  # Removes ALL occurrences!
    return last.strip("`")

# Example failure:
# Input:  "scip-python python . 1.0.0 app/MinifyRequest#validate_code_not_empty()."
# Output: "appMinifyRequestvalidate_code_not_empty"  # WRONG!
```

### Issue #3: Regex Fallback Chains

In `symbol_name_resolver.py`, when primary patterns don't match, fallback logic runs:
```python
# Can over-strip underscored names
clean = last_part.strip('`').rstrip('().')
```

### Issue #4: Multi-line Range Bug

In `source_resolver.py:330-337`, 4-element ranges use `endChar` from the wrong line:
```python
elif len(occ_range) >= 4:
    line = occ_range[0]        # startLine
    start_char = occ_range[1]  # startChar
    end_char = occ_range[3]    # BUG: Uses endChar from END line!
```

---

## The Type-First Solution

### Core Principle

Instead of using regex to guess what a symbol might be, we **first determine the type** using suffix patterns, then apply **type-specific extraction rules**.

### SCIP Symbol Type Matrix

For Python, the finite symbol universe is:

| Type | SCIP Suffix Pattern | Example | Architectural? |
|------|---------------------|---------|----------------|
| **MODULE** | Ends with `/` | `app/` | ✓ |
| **CLASS** | Ends with `#` (no `()`) | `MinifyRequest#` | ✓ |
| **FUNCTION** | Ends with `().` (no `#`) | `health_check().` | ✓ |
| **METHOD** | Has `#` AND ends with `().` | `#validate_code_not_empty().` | ✓ |
| PROPERTY | Has `#`, ends with `.`, no `()` | `#code.` | ✗ (filtered) |
| PARAMETER | Ends with `().(name)` | `().(cls)` | ✗ (filtered) |
| VARIABLE | No `#`, no `()`, ends with `.` | `semantic_engine.` | ✗ (filtered) |
| LOCAL | Starts with `local ` | `local 99` | ✗ (filtered) |

### Canonical Implementation

```python
from enum import Enum
from typing import Tuple, Optional

class SymbolType(Enum):
    MODULE = "module"
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    PROPERTY = "property"
    PARAMETER = "parameter"
    VARIABLE = "variable"
    LOCAL = "local"
    UNKNOWN = "unknown"

ARCHITECTURAL_TYPES = frozenset({
    SymbolType.MODULE,
    SymbolType.CLASS,
    SymbolType.FUNCTION,
    SymbolType.METHOD,
})


def determine_symbol_type(scip_id: str) -> SymbolType:
    """
    Deterministic type detection using SCIP suffix patterns.

    Uses explicit has_hash/has_callable flags for self-documenting decision tree.
    This makes debugging straightforward - if extraction fails, you know exactly
    which rule matched and can trace the issue immediately.
    """
    s = scip_id.rstrip()

    # LOCAL: Not SCIP format, handle first
    if s.startswith("local "):
        return SymbolType.LOCAL

    # PARAMETER: ().(name) - most specific pattern, check first
    if s.endswith(')') and '().(' in s:
        return SymbolType.PARAMETER

    # Extract structural markers for explicit decision tree
    has_hash = '#' in s          # Class membership indicator
    has_callable = '()' in s     # Callable indicator (function/method)

    # METHOD: has both # (class member) and () (callable)
    if has_hash and has_callable and s.endswith('().'):
        return SymbolType.METHOD

    # FUNCTION: callable but no class membership
    if not has_hash and has_callable and s.endswith('().'):
        return SymbolType.FUNCTION

    # CLASS: ends with # (class definition, not member access)
    if s.endswith('#'):
        return SymbolType.CLASS

    # PROPERTY: class member but not callable
    if has_hash and not has_callable and s.endswith('.'):
        return SymbolType.PROPERTY

    # MODULE: package/module path
    if s.endswith('/'):
        return SymbolType.MODULE

    # VARIABLE: module-level, not a class member, not callable
    if s.endswith('.') and not has_hash and not has_callable:
        return SymbolType.VARIABLE

    return SymbolType.UNKNOWN


def extract_descriptor(scip_id: str) -> str:
    """
    Extract the descriptor portion from a SCIP ID.
    Format: "scip-python python <manager> <version> <descriptor>"
    """
    if scip_id.startswith("local "):
        return scip_id

    parts = scip_id.split(' ', 4)
    if len(parts) >= 5:
        return parts[4]
    return scip_id


def extract_name_by_type(scip_id: str, symbol_type: SymbolType) -> str:
    """
    Type-specific name extraction - NO regex fallbacks needed.
    Each type has ONE deterministic extraction rule using index-based slicing.
    """
    if symbol_type == SymbolType.LOCAL:
        return scip_id.replace("local ", "")

    descriptor = extract_descriptor(scip_id)

    if symbol_type == SymbolType.METHOD:
        # Pattern: ...ClassName#method_name().
        # Extract between last # and ()
        hash_idx = descriptor.rfind('#')
        paren_idx = descriptor.rfind('()')
        if hash_idx != -1 and paren_idx != -1 and hash_idx < paren_idx:
            return descriptor[hash_idx + 1:paren_idx]

    elif symbol_type == SymbolType.FUNCTION:
        # Pattern: .../function_name().
        # Extract between last / and ()
        slash_idx = descriptor.rfind('/')
        paren_idx = descriptor.rfind('()')
        if slash_idx != -1 and paren_idx != -1 and slash_idx < paren_idx:
            name = descriptor[slash_idx + 1:paren_idx]
            return name.strip('`')

    elif symbol_type == SymbolType.CLASS:
        # Pattern: .../ClassName#
        # Extract between last / and #
        slash_idx = descriptor.rfind('/')
        hash_idx = descriptor.rfind('#')
        if slash_idx != -1 and hash_idx != -1 and slash_idx < hash_idx:
            name = descriptor[slash_idx + 1:hash_idx]
            return name.strip('`')

    elif symbol_type == SymbolType.MODULE:
        # Pattern: `module.path`/
        # Extract content within backticks, return last segment
        if '`' in descriptor:
            start = descriptor.find('`') + 1
            end = descriptor.find('`', start)
            if end != -1:
                module_path = descriptor[start:end]
                return module_path.split('.')[-1]
        # Fallback for non-backtick format
        slash_idx = descriptor.rfind('/')
        if slash_idx > 0:
            prev_slash = descriptor.rfind('/', 0, slash_idx)
            if prev_slash != -1:
                return descriptor[prev_slash + 1:slash_idx].strip('`')

    elif symbol_type == SymbolType.PARAMETER:
        # Pattern: ...method().(param_name)
        idx = descriptor.rfind('().(')
        if idx != -1:
            name_start = idx + 4
            name_end = descriptor.rfind(')')
            if name_end > name_start:
                return descriptor[name_start:name_end]

    elif symbol_type == SymbolType.PROPERTY:
        # Pattern: ...ClassName#property_name.
        hash_idx = descriptor.rfind('#')
        if hash_idx != -1:
            name = descriptor[hash_idx + 1:].rstrip('.')
            return name.strip('`')

    elif symbol_type == SymbolType.VARIABLE:
        # Pattern: .../variable_name.
        slash_idx = descriptor.rfind('/')
        if slash_idx != -1:
            name = descriptor[slash_idx + 1:].rstrip('.')
            return name.strip('`')

    return descriptor  # Fallback for unknown


def parse_scip_symbol(scip_id: str) -> Tuple[str, SymbolType, bool]:
    """
    Main entry point: Parse a SCIP symbol and return (name, type, is_architectural).
    """
    symbol_type = determine_symbol_type(scip_id)
    name = extract_name_by_type(scip_id, symbol_type)
    is_architectural = symbol_type in ARCHITECTURAL_TYPES
    return name, symbol_type, is_architectural


# Backward-compatible wrapper for existing code
def extract_display_name(scip_id: str) -> str:
    """
    Backward-compatible function that returns just the display name.
    Use this to replace existing _extract_display_name implementations.
    """
    name, _, _ = parse_scip_symbol(scip_id)
    return name
```

---

## Files to Modify

### Priority 1: Create Central Module (NEW FILE)

**Create**: `historepo_ai/src/services/scip/scip_symbol_parser.py`

This becomes the single source of truth for symbol parsing.

### Priority 2: Replace Destructive Implementation

**File**: `historepo_ai/src/models/scip_schemas.py`
**Line**: 366-378
**Change**: Replace `SCIPSymbol.get_display_name()` to use central parser

```python
# BEFORE (destructive)
@staticmethod
def get_display_name(symbol: str) -> str:
    parts = symbol.split(" ")
    last = parts[-1]
    for suffix in ["#", ".", "/", "(", ")"]:
        last = last.replace(suffix, "")
    return last.strip("`")

# AFTER (use central parser)
@staticmethod
def get_display_name(symbol: str) -> str:
    from services.scip.scip_symbol_parser import extract_display_name
    return extract_display_name(symbol)
```

### Priority 3: Replace All Other Implementations

Each of these files has an `_extract_display_name` method to replace:

| File | Line | Replace With |
|------|------|--------------|
| `services/graph/dependency_graph.py` | 581 | Import and call central parser |
| `services/temporal/dependency_tracker.py` | 477 | Import and call central parser |
| `services/temporal/symbol_name_resolver.py` | 393 | Import and call central parser |
| `services/scip/symbol_resolver.py` | 549 | Import and call central parser |
| `services/scip_service.py` | 496 | Import and call central parser |
| `services/temporal/temporal_scip_service.py` | 4565 | Import and call central parser |
| `services/graph/incremental_dependency_graph.py` | 167 | Import and call central parser |

### Priority 4: Fix Range Bug (Optional, Separate PR)

**File**: `historepo_ai/src/services/temporal/source_resolver.py`
**Lines**: 330-337

This is a separate issue and should be fixed in a follow-up PR.

---

## Implementation Steps

### Step 1: Create the Central Parser Module

1. Create `historepo_ai/src/services/scip/scip_symbol_parser.py`
2. Copy the canonical implementation from this document
3. Add comprehensive docstrings explaining the type-first approach
4. Include the `SymbolType` enum and `ARCHITECTURAL_TYPES` constant

### Step 2: Add Unit Tests for Central Parser

Create `historepo_ai/tests/test_scip_symbol_parser.py` with test cases from `test_scip_parsing_validation.py`:

```python
import pytest
from services.scip.scip_symbol_parser import (
    determine_symbol_type,
    extract_display_name,
    parse_scip_symbol,
    SymbolType
)

class TestDetermineSymbolType:
    def test_method_with_underscores(self):
        scip_id = "scip-python python . 1.0.0 app/MinifyRequest#validate_code_not_empty()."
        assert determine_symbol_type(scip_id) == SymbolType.METHOD

    def test_function(self):
        scip_id = "scip-python python . 1.0.0 app/health_check()."
        assert determine_symbol_type(scip_id) == SymbolType.FUNCTION

    def test_class(self):
        scip_id = "scip-python python . 1.0.0 app/MinifyRequest#"
        assert determine_symbol_type(scip_id) == SymbolType.CLASS

    # ... more tests from validation script

class TestExtractDisplayName:
    def test_method_name_not_truncated(self):
        scip_id = "scip-python python . 1.0.0 app/MinifyRequest#validate_code_not_empty()."
        assert extract_display_name(scip_id) == "validate_code_not_empty"

    def test_private_method(self):
        scip_id = "scip-python python . 1.0.0 app/Foo#_private_method()."
        assert extract_display_name(scip_id) == "_private_method"

    def test_dunder_method(self):
        scip_id = "scip-python python . 1.0.0 app/Foo#__init__()."
        assert extract_display_name(scip_id) == "__init__"
```

### Step 3: Replace `scip_schemas.py` First

This is the most destructive implementation and highest priority:

```python
# In historepo_ai/src/models/scip_schemas.py

@staticmethod
def get_display_name(symbol: str) -> str:
    """Extract a human-readable name from a SCIP symbol using type-first parsing."""
    from services.scip.scip_symbol_parser import extract_display_name
    return extract_display_name(symbol)
```

### Step 4: Replace All Other Implementations

For each file, replace the `_extract_display_name` method:

```python
def _extract_display_name(self, symbol_id: str) -> str:
    """Extract display name using centralized type-first parser."""
    from services.scip.scip_symbol_parser import extract_display_name
    return extract_display_name(symbol_id)
```

### Step 5: Run Full Test Suite

```bash
cd historepo_ai
pytest tests/ -v
```

### Step 6: Run Integration Tests

If available, run any integration tests that exercise the dependency tracking pipeline end-to-end.

---

## Risk Areas & Mitigations

### Risk 1: Cached Symbol Names

**Risk**: Previously extracted names may be stored in databases, caches, or logs.

**Mitigation**:
- The new implementation produces **correct** names, so this is actually fixing bad data
- If strict backward compatibility is needed, add a migration script to re-extract names
- Check if symbol names are used as lookup keys anywhere

**Check these locations**:
- Any SQLite/PostgreSQL databases storing symbol metadata
- Redis caches with symbol lookups
- Log analysis that parses symbol names

### Risk 2: Symbol Name Comparisons

**Risk**: Code that compares `extracted_name == some_value` might break if `some_value` was based on the old (buggy) extraction.

**Mitigation**:
- Search for direct string comparisons involving display names
- Test thoroughly with real SCIP index data

**Search pattern**:
```bash
grep -r "display_name ==" historepo_ai/src/
grep -r "get_display_name.*==" historepo_ai/src/
```

### Risk 3: Return Type Changes

**Risk**: The new parser could return different types.

**Mitigation**:
- All implementations return `str` - **NO CHANGE**
- The `parse_scip_symbol` function returns a tuple, but `extract_display_name` returns just `str` for backward compatibility

### Risk 4: Performance Regression

**Risk**: New parsing logic could be slower.

**Mitigation**:
- The new logic uses simple string operations (`rfind`, slicing)
- No regex compilation overhead
- Should be **faster** than regex-based implementations

**Benchmark if needed**:
```python
import timeit
# Compare old vs new implementation on 10,000 symbols
```

### Risk 5: Edge Cases Not Covered

**Risk**: Some SCIP ID patterns might not match the expected format.

**Mitigation**:
- The validation script tests 107 cases including edge cases
- The `UNKNOWN` type handles unrecognized patterns gracefully
- Add logging for `UNKNOWN` types to catch new patterns in production

```python
if symbol_type == SymbolType.UNKNOWN:
    logger.warning(f"Unknown symbol type for: {scip_id}")
```

### Risk 6: Import Cycles

**Risk**: Adding imports to `scip_schemas.py` could create circular imports.

**Mitigation**:
- Use lazy imports inside the function:
  ```python
  @staticmethod
  def get_display_name(symbol: str) -> str:
      from services.scip.scip_symbol_parser import extract_display_name
      return extract_display_name(symbol)
  ```

---

## Testing Strategy

### Unit Tests (Must Pass)

1. Run existing tests:
   ```bash
   pytest historepo_ai/tests/test_scip_service.py -v
   pytest historepo_ai/tests/test_temporal_intelligence.py -v
   pytest historepo_ai/tests/test_python_scip.py -v
   ```

2. Run validation script:
   ```bash
   python test_scip_parsing_validation.py
   ```

### Integration Tests

1. Index a real repository and verify symbol names are correct
2. Check dependency graph node names
3. Verify breaking change detection finds correct symbols

### Manual Verification

For the critical case that was failing, verify:
```
Input:  scip-python python . 1.0.0 app/MinifyRequest#validate_code_not_empty().
Output: validate_code_not_empty (NOT truncated)
```

---

## Rollback Plan

If issues are discovered after deployment:

1. **Immediate**: Revert the commit that introduced changes
2. **The old implementations are preserved** in git history
3. **No database migrations** are involved, so no data cleanup needed

### Git Revert Command
```bash
git revert <commit-hash>
```

---

## Success Criteria

- [ ] All 107 validation tests pass
- [ ] Existing test suite passes
- [ ] `validate_code_not_empty` extracts as `validate_code_not_empty` (not truncated)
- [ ] Dependency tracking shows correct symbol names
- [ ] No performance regression (< 10% slower is acceptable)

---

## Appendix: Test Cases

### Critical Test Cases (Must Pass)

```python
# Methods with multiple underscores
("scip-python python . 1.0.0 app/Foo#validate_code_not_empty().", "validate_code_not_empty", METHOD)
("scip-python python . 1.0.0 app/Foo#very_long_method_name_with_many_underscores().", "very_long_method_name_with_many_underscores", METHOD)

# Private/dunder methods
("scip-python python . 1.0.0 app/Foo#_private_method().", "_private_method", METHOD)
("scip-python python . 1.0.0 app/Foo#__dunder_method__().", "__dunder_method__", METHOD)

# Functions
("scip-python python . 1.0.0 app/health_check().", "health_check", FUNCTION)
("scip-python python . 1.0.0 app/minify_python_code().", "minify_python_code", FUNCTION)

# Classes
("scip-python python . 1.0.0 app/ChainedTransformRequest#", "ChainedTransformRequest", CLASS)

# Properties with underscores
("scip-python python . 1.0.0 app/Response#processing_time_ms.", "processing_time_ms", PROPERTY)

# Parameters
("scip-python python . 1.0.0 app/func().(http_request)", "http_request", PARAMETER)

# Local (should be filtered)
("local 99", "99", LOCAL)
```

---

## Contact

If you encounter issues during implementation, the key insight is:

> **Determine the type FIRST using suffix patterns, THEN apply type-specific extraction rules.**

The decision tree in `determine_symbol_type()` is the source of truth. If a symbol isn't parsed correctly, check which branch it's hitting and whether the suffix pattern matches.
