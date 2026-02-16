"""
Type-First SCIP Symbol Parser.

This module provides a canonical implementation for parsing SCIP symbol IDs
using a deterministic type-first approach. Instead of using regex to guess
what a symbol might be, we first determine the type using suffix patterns,
then apply type-specific extraction rules.

This eliminates symbol name truncation issues (e.g., `validate_code_not` 
instead of `validate_code_not_empty`) that affect dependency tracking reliability.

SCIP Symbol Format:
    scip-python python <manager> <version> <descriptor>
    
Descriptor examples:
    - Module:    `module.path`/
    - Class:     `module.path`/ClassName#
    - Function:  `module.path`/function_name().
    - Method:    `module.path`/ClassName#method_name().
    - Property:  `module.path`/ClassName#property_name.
    - Parameter: `module.path`/ClassName#method().(param)
    - Variable:  `module.path`/variable_name.
    - Local:     local 99

Validation Status: 107/107 tests passed against real SCIP index data.
"""

from enum import Enum
from typing import Tuple, Optional, Set


class SymbolType(Enum):
    """Types of symbols that can appear in a SCIP index."""
    MODULE = "module"
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    PROPERTY = "property"
    PARAMETER = "parameter"
    VARIABLE = "variable"
    LOCAL = "local"
    UNKNOWN = "unknown"


# Architectural types represent the building blocks of system design.
# These are tracked in dependency graphs for breaking change detection.
ARCHITECTURAL_TYPES: Set[SymbolType] = frozenset({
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
    
    Decision Tree:
    1. LOCAL: starts with "local "
    2. PARAMETER: ends with ')' and has '().(' (most specific)
    3. METHOD: has '#' AND ends with '().'
    4. FUNCTION: no '#' AND ends with '().'
    5. CLASS: ends with '#'
    6. PROPERTY: has '#', no '()', ends with '.'
    7. MODULE: ends with '/'
    8. VARIABLE: ends with '.', no '#', no '()'
    9. UNKNOWN: fallback
    
    Args:
        scip_id: A SCIP symbol identifier string
        
    Returns:
        SymbolType enum value indicating the symbol's type
    """
    s = scip_id.rstrip()
    
    # LOCAL: Not SCIP format, handle first
    if s.startswith("local "):
        return SymbolType.LOCAL
    
    # PARAMETER: ().(name) - most specific pattern, check first
    # Pattern: ...method().(param_name)
    if s.endswith(')') and '().(' in s:
        return SymbolType.PARAMETER
    
    # Extract structural markers for explicit decision tree
    has_hash = '#' in s          # Class membership indicator
    has_callable = '()' in s     # Callable indicator (function/method)
    
    # METHOD: has both # (class member) and () (callable)
    # Pattern: ...ClassName#method_name().
    if has_hash and has_callable and s.endswith('().'):
        return SymbolType.METHOD
    
    # FUNCTION: callable but no class membership
    # Pattern: .../function_name().
    if not has_hash and has_callable and s.endswith('().'):
        return SymbolType.FUNCTION
    
    # CLASS: ends with # (class definition, not member access)
    # Pattern: .../ClassName#
    if s.endswith('#'):
        return SymbolType.CLASS
    
    # PROPERTY: class member but not callable
    # Pattern: ...ClassName#property_name.
    if has_hash and not has_callable and s.endswith('.'):
        return SymbolType.PROPERTY
    
    # MODULE: package/module path
    # Pattern: `module.path`/
    if s.endswith('/'):
        return SymbolType.MODULE
    
    # VARIABLE: module-level, not a class member, not callable
    # Pattern: .../variable_name.
    if s.endswith('.') and not has_hash and not has_callable:
        return SymbolType.VARIABLE
    
    return SymbolType.UNKNOWN


def extract_descriptor(scip_id: str) -> str:
    """
    Extract the descriptor portion from a SCIP ID.
    
    Format: "scip-python python <manager> <version> <descriptor>"
    
    Args:
        scip_id: Full SCIP symbol identifier
        
    Returns:
        The descriptor portion (everything after the version)
    """
    if scip_id.startswith("local "):
        return scip_id
    
    parts = scip_id.split(' ', 4)
    if len(parts) >= 5:
        return parts[4]
    return scip_id


def extract_name_by_type(scip_id: str, symbol_type: SymbolType) -> str:
    """
    Type-specific name extraction using index-based slicing.
    
    Each type has ONE deterministic extraction rule - NO regex fallbacks needed.
    This ensures consistent, predictable results for all symbol types.
    
    Args:
        scip_id: Full SCIP symbol identifier
        symbol_type: The type of symbol (from determine_symbol_type)
        
    Returns:
        The extracted symbol name (e.g., "validate_code_not_empty")
    """
    if symbol_type == SymbolType.LOCAL:
        # Local symbols: "local 99" -> "99"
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
        # Extract content between final ().( and )
        idx = descriptor.rfind('().(')
        if idx != -1:
            name_start = idx + 4
            name_end = descriptor.rfind(')')
            if name_end > name_start:
                return descriptor[name_start:name_end]
    
    elif symbol_type == SymbolType.PROPERTY:
        # Pattern: ...ClassName#property_name.
        # Extract between # and final .
        hash_idx = descriptor.rfind('#')
        if hash_idx != -1:
            name = descriptor[hash_idx + 1:].rstrip('.')
            return name.strip('`')
    
    elif symbol_type == SymbolType.VARIABLE:
        # Pattern: .../variable_name.
        # Extract between last / and .
        slash_idx = descriptor.rfind('/')
        if slash_idx != -1:
            name = descriptor[slash_idx + 1:].rstrip('.')
            return name.strip('`')
    
    # Fallback for unknown types
    return descriptor


def parse_scip_symbol(scip_id: str) -> Tuple[str, SymbolType, bool]:
    """
    Main entry point: Parse a SCIP symbol and return complete information.
    
    This function combines type detection and name extraction into a single
    call, returning all the information needed for dependency tracking.
    
    Args:
        scip_id: A SCIP symbol identifier string
        
    Returns:
        A tuple of (name, symbol_type, is_architectural) where:
        - name: The extracted display name (e.g., "validate_code_not_empty")
        - symbol_type: The SymbolType enum value
        - is_architectural: True if this symbol should be tracked in dependency graphs
        
    Example:
        >>> parse_scip_symbol("scip-python python . 1.0.0 app/Foo#validate_code_not_empty().")
        ('validate_code_not_empty', SymbolType.METHOD, True)
    """
    symbol_type = determine_symbol_type(scip_id)
    name = extract_name_by_type(scip_id, symbol_type)
    is_architectural = symbol_type in ARCHITECTURAL_TYPES
    return name, symbol_type, is_architectural


def extract_display_name(scip_id: str) -> str:
    """
    Backward-compatible function that returns just the display name.
    
    Use this to replace existing _extract_display_name implementations
    throughout the codebase. It provides consistent symbol name extraction
    without requiring callers to handle the full parse result.
    
    Args:
        scip_id: A SCIP symbol identifier string
        
    Returns:
        The extracted display name as a string
        
    Example:
        >>> extract_display_name("scip-python python . 1.0.0 app/Foo#validate_code_not_empty().")
        'validate_code_not_empty'
    """
    name, _, _ = parse_scip_symbol(scip_id)
    return name


def is_architectural_symbol(scip_id: str) -> bool:
    """
    Check if a SCIP symbol represents an architectural component.
    
    Architectural symbols are the building blocks of system design:
    - module: File/package containers
    - class: Object definitions
    - function: Standalone logic units
    - method: Class behaviors
    
    Non-architectural (implementation details):
    - parameter: Function arguments
    - variable: State containers
    - local: Block-scoped variables
    - property: Class attributes
    
    Args:
        scip_id: A SCIP symbol identifier string
        
    Returns:
        True if the symbol should be included in dependency graphs
    """
    symbol_type = determine_symbol_type(scip_id)
    return symbol_type in ARCHITECTURAL_TYPES


def get_symbol_type_value(scip_id: str) -> str:
    """
    Get the string value of a symbol's type.
    
    Convenience function for code that needs the type as a string
    rather than an enum value.
    
    Args:
        scip_id: A SCIP symbol identifier string
        
    Returns:
        The symbol type as a lowercase string (e.g., "method", "class")
    """
    symbol_type = determine_symbol_type(scip_id)
    return symbol_type.value


def get_enclosing_scope(symbol_id: str) -> Optional[str]:
    """
    Return the SCIP symbol ID of the enclosing scope.

    Structural rules (apply to both scip-python and scip-typescript):
    - Method `...ClassName#method().`  → class `...ClassName#`
    - Class  `...module`/ClassName#`   → module `...module`/`
    - Function `...module`/func().`    → module `...module`/`
    - Module `...module`/`             → None (top-level)
    - Parameter `...method().(param)`  → None (filtered at ingestion)

    Implementation:
    1. If ends with `().(...)` — parameter, return None
    2. If ends with `().` — method/function:
       a. Find last `#` before `().` — if found, strip from `#methodName().` → class ID
       b. If no `#`, find last `/` — strip from `/funcName().` → module ID
    3. If ends with `#` — class:
       a. Strip `ClassName#`, find preceding `#` or `/` → enclosing scope ID
    4. If ends with `/` — module, return None

    Handles:
    - Nested classes: `Outer#Inner#` → `Outer#`
    - Backtick-wrapped names: `name-with-dashes`/ (scip-typescript)
    - Overloaded methods: `method(+1).` (treat `(+N).` same as `().`)

    Returns None for: modules, externals, parameters, malformed IDs.
    """
    s = symbol_id.rstrip()

    # Skip non-SCIP symbols
    if not s or s.startswith("local "):
        return None

    # 1. Parameter: ends with ')' and has '().(' — skip
    if s.endswith(')') and '().(' in s:
        return None

    # Normalize overloaded methods: method(+1). → method().
    # scip-typescript uses (+N) for overload disambiguation
    import re
    s_normalized = re.sub(r'\(\+\d+\)\.$', '().', s)

    # 2. Method or function: ends with '().'
    if s_normalized.endswith('().'):
        # Strip the method/function suffix to find enclosing scope
        # We need to find the name before '().' — could be after '#' (method) or '/' (function)
        prefix = s_normalized[:-3]  # strip '().'

        # Find the last '#' that is NOT inside backticks
        # Strategy: scan from right, skip over backtick-quoted segments
        last_hash = _find_last_delimiter(prefix, '#')

        if last_hash is not None and last_hash >= 0:
            # Method: enclosing is the class
            return s[:last_hash + 1]  # Include the '#' to form class ID

        # Function: find last '/'
        last_slash = _find_last_delimiter(prefix, '/')
        if last_slash is not None and last_slash >= 0:
            return s[:last_slash + 1]  # Include '/' to form module ID

        return None

    # 3. Class: ends with '#'
    if s.endswith('#'):
        prefix = s[:-1]  # strip trailing '#'

        # Check for nested class: find previous '#' outside backticks
        last_hash = _find_last_delimiter(prefix, '#')
        if last_hash is not None and last_hash >= 0:
            # Nested class: enclosing is outer class
            return s[:last_hash + 1]

        # Top-level class: find last '/'
        last_slash = _find_last_delimiter(prefix, '/')
        if last_slash is not None and last_slash >= 0:
            return s[:last_slash + 1]  # Module ID

        return None

    # 4. Module: ends with '/'
    if s.endswith('/'):
        return None

    return None


def _find_last_delimiter(s: str, delimiter: str) -> Optional[int]:
    """
    Find the last occurrence of `delimiter` in `s` that is NOT inside
    a backtick-quoted segment.

    scip-typescript wraps names containing special characters in backticks:
        `src/services/auth.ts`/AuthService#
        `src/components/my-component.tsx`/`MyComponent`#render().

    We must not split on delimiters that appear inside backtick quotes.
    """
    in_backtick = False
    last_pos = None

    for i, ch in enumerate(s):
        if ch == '`':
            in_backtick = not in_backtick
        elif ch == delimiter and not in_backtick:
            last_pos = i

    return last_pos


# Export commonly used items
__all__ = [
    'SymbolType',
    'ARCHITECTURAL_TYPES',
    'determine_symbol_type',
    'extract_descriptor',
    'extract_name_by_type',
    'parse_scip_symbol',
    'extract_display_name',
    'is_architectural_symbol',
    'get_symbol_type_value',
    'get_enclosing_scope',
]
