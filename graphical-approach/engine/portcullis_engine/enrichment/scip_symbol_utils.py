"""
SCIP Symbol Utilities — Minimal extraction from scip_symbol_parser.py.

Contains only the determine_symbol_type function and SymbolType enum,
which are needed by the syntactic context classifier for edge type resolution.
"""

from enum import Enum


class SymbolType(Enum):
    MODULE = "module"
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    PARAMETER = "parameter"
    PROPERTY = "property"
    VARIABLE = "variable"
    LOCAL = "local"
    UNKNOWN = "unknown"


def determine_symbol_type(symbol_id: str) -> SymbolType:
    """Type-first deterministic parsing of SCIP symbol IDs by suffix pattern."""
    if not symbol_id:
        return SymbolType.UNKNOWN
    s = symbol_id.rstrip()
    if s.startswith("local "):
        return SymbolType.LOCAL
    if s.endswith(")") and "().(" in s:
        return SymbolType.PARAMETER
    if "#" in s and s.endswith("()."):
        return SymbolType.METHOD
    if "#" not in s and s.endswith("()."):
        return SymbolType.FUNCTION
    if s.endswith("#"):
        return SymbolType.CLASS
    if "#" in s and "()" not in s and s.endswith("."):
        return SymbolType.PROPERTY
    if s.endswith("/"):
        return SymbolType.MODULE
    if s.endswith(".") and "#" not in s and "()" not in s:
        return SymbolType.VARIABLE
    return SymbolType.UNKNOWN
