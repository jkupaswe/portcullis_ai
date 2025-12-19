# Historepo.AI - SCIP Symbol Format Reference Memory

## SCIP Symbol Format Reference

### Critical Knowledge: SCIP Symbol ID Structure

SCIP (Sourcegraph Code Intelligence Protocol) symbol IDs follow a specific format that **MUST** be parsed correctly for proper symbol resolution.

#### Format Structure

```
scip-python python . 1.0.0 `module.path`/ClassName#methodName().(paramName)
│          │      │ │     │             │         │          │    │
│          │      │ │     │             │         │          │    └─ Parameter (inside final parens)
│          │      │ │     │             │         │          └─ Method marker
│          │      │ │     │             │         └─ Method name (after #)
│          │      │ │     │             └─ Class name (after / and before #)
│          │      │ │     └─ Module path (in backticks)
│          │      │ └─ Version
│          │      └─ Package marker (. = local project)
│          └─ Language
└─ Scheme
```

#### Symbol Type Patterns

| Symbol Type | Pattern | Example |
|-------------|---------|---------|
| **Module** | Ends with `/` | `` `utils.logger`/ `` |
| **Class** | Ends with `#` | `/MinifierLogger#` |
| **Method** | Has `#` + `().` | `#log_error().` |
| **Parameter** | Ends with `().(name)` | `#log_error().(self)` |
| **Function** | Has `().` but no `#` | `/process_data().` |
| **Property** | Has `#` but no `()` | `#name.` |
| **Variable** | Ends with `.` (no special markers) | `/my_var.` |

#### Detection Order (CRITICAL)

When determining symbol kind, check in this order (most specific first):

1. **Parameter**: `\.\([^)]+\)$` - Has `().(name)` at end
2. **Method**: `#[^#]+\(\)` - Has `#` followed by `name()`
3. **Class**: Ends with `#` (after class name)
4. **Property**: Has `#` but no `()`
5. **Function**: Has `()` but no `#`
6. **Module**: Ends with `/`
7. **Variable**: Everything else

#### Common Parsing Bugs to Avoid

1. **Stripping closing parenthesis from parameters**
   - WRONG: `log_error().(self` 
   - RIGHT: Extract `self` from `().(self)`
   - Use regex: `\.\(([^)]+)\)$` to capture parameter name

2. **Misclassifying parameters as methods**
   - `ClassName#method().(param)` is a PARAMETER, not a method
   - Check for `().(` pattern BEFORE checking for `#...()`

3. **Wrong qualified name construction**
   - Extract module from backticks: `` `utils.logger` `` → `utils.logger`
   - Extract class after `/` and before `#`
   - Extract method after `#` and before `()`
   - Build: `module.ClassName.method_name.param_name`

### Regex Patterns for Symbol Parsing

```python
import re

# Parameter detection (MUST check first)
PARAM_PATTERN = re.compile(r'\.\(([^)]+)\)$')

# Method detection (after # and before ())
METHOD_PATTERN = re.compile(r'#([^#(]+)\(\)')

# Class detection (after / and before #)
CLASS_PATTERN = re.compile(r'/`?([^`#/]+)`?#')

# Module extraction from backticks
MODULE_PATTERN = re.compile(r'`([^`]+)`/')

# Function detection (no #, has ())
FUNCTION_PATTERN = re.compile(r'/`?([^`#/]+)`?\(\)\.?$')
```

### Local Project Symbol Filter

SCIP symbols for local project code can have TWO formats:

```python
# Accept BOTH formats for local project symbols
is_local_project = (
    symbol_id.startswith("scip-python python local") or
    symbol_id.startswith("scip-python python . ")  # Current scip-python format
)
```

**Bug to avoid**: Only checking for `"scip-python python local"` will drop ALL symbols from newer scip-python versions.

---

## Symbol Name Resolver Implementation

### Location
`src/services/temporal/symbol_name_resolver.py`

### Key Methods

```python
def _extract_display_name(self, scip_id: str) -> str:
    """
    Extract human-readable name from SCIP ID.
    
    Order of checks:
    1. Parameter: return param name from ().(name)
    2. Method: return method name from #name()
    3. Class: return class name from /Name#
    4. Module: return last part of module path
    5. Function: return function name
    6. Variable: return cleaned last segment
    """

def _determine_kind(self, scip_id: str, sym: Optional[Dict] = None) -> SymbolKind:
    """
    Determine symbol kind from SCIP ID.
    
    CRITICAL: Check parameter pattern BEFORE method pattern!
    """

def _build_qualified_name(self, scip_id: str, file_path: Optional[str]) -> str:
    """
    Build fully qualified name: module.Class.method.param
    """
```

### Expected Output Examples

| SCIP ID | Display Name | Kind | Qualified Name |
|---------|--------------|------|----------------|
| `...MinifierLogger#log_error().` | `log_error` | METHOD | `utils.logger.MinifierLogger.log_error` |
| `...MinifierLogger#log_error().(self)` | `self` | PARAMETER | `utils.logger.MinifierLogger.log_error.self` |
| `...MinifierLogger#` | `MinifierLogger` | CLASS | `utils.logger.MinifierLogger` |
| `` `utils.logger`/ `` | `logger` | MODULE | `utils.logger` |

---

## Diagnostic Logging Best Practices

When debugging symbol extraction issues, add counters:

```python
from collections import Counter
diag = Counter()

for occ in occurrences:
    diag["occ_seen"] += 1
    
    if symbol_id.startswith("local "):
        diag["skip_local"] += 1
        continue
    
    if not is_local_project:
        diag["skip_not_local_project"] += 1
        if diag["sample_not_local_project"] < 5:
            print(f"[DEBUG] Rejected: {symbol_id[:80]}", file=sys.stderr)
            diag["sample_not_local_project"] += 1
        continue

# Print summary
print(f"[DEBUG] occ_seen={diag['occ_seen']} skip_local={diag['skip_local']} "
      f"skip_not_local_project={diag['skip_not_local_project']}", file=sys.stderr)
```

---

## Common Issues and Fixes

### Issue: "0 symbols tracked" despite having occurrences

**Cause**: Symbol filter rejecting all symbols  
**Debug**: Add diagnostic counters to `_extract_symbols_from_index`  
**Fix**: Check `is_local_project` filter matches actual SCIP ID prefixes

### Issue: "name 're' is not defined"

**Cause**: Missing `import re` in symbol_name_resolver.py  
**Fix**: Add `import re` at top of file

### Issue: Parameters showing as methods

**Cause**: Method detection running before parameter detection  
**Fix**: Check `\.\([^)]+\)$` pattern FIRST

### Issue: Qualified names missing closing parenthesis

**Cause**: Regex not capturing full parameter pattern  
**Fix**: Use `\.\(([^)]+)\)$` to capture complete pattern

---

## Testing Symbol Resolution

Always test with these edge cases:

```python
test_cases = [
    # Method
    ("scip-python python . 1.0.0 `utils.logger`/MinifierLogger#log_error().", 
     "log_error", "method"),
    
    # Parameter
    ("scip-python python . 1.0.0 `utils.logger`/MinifierLogger#log_error().(self)", 
     "self", "parameter"),
    
    # Class
    ("scip-python python . 1.0.0 `utils.logger`/MinifierLogger#", 
     "MinifierLogger", "class"),
    
    # Module
    ("scip-python python . 1.0.0 `utils.logger`/", 
     "logger", "module"),
    
    # Function (no class)
    ("scip-python python . 1.0.0 `utils.helper`/process_data().", 
     "process_data", "function"),
]
```

---

## File Organization

```
historepo_ai/
├── src/
│   ├── services/
│   │   ├── temporal/
│   │   │   ├── symbol_name_resolver.py  # CRITICAL - Symbol parsing
│   │   │   ├── temporal_scip_service.py # Main orchestrator
│   │   │   ├── source_resolver.py       # Local variable resolution
│   │   │   └── ...
│   │   ├── scip/
│   │   │   ├── symbol_resolver.py       # SCIP ID to human name
│   │   │   └── python_scip_extractor.py
│   │   ├── graph/
│   │   │   ├── dependency_graph.py      # Rustworkx-based graph
│   │   │   └── commit_graph_manager.py
│   │   └── sentinel/
│   │       └── ...                      # AI guardrail services
│   ├── models/
│   │   ├── temporal_schemas.py
│   │   ├── scip_schemas.py
│   │   └── sentinel_schemas.py
│   └── server/
│       └── mcp_server.py
└── tests/
    ├── test_temp_intelligence_e2e.py
    └── test_incremental_graph.py
```

---

## Required Imports for Symbol Resolution

```python
import re
import sys
import hashlib
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict

from models.semantic_anchor import SymbolKind
```

---

## Performance Notes

- Use rustworkx for graphs (5-50x faster than NetworkX)
- Cache resolved symbol names (avoid re-parsing same SCIP IDs)
- Use worktrees for parallel commit indexing
- LRU cache for commit graphs (keep last 10 in memory)