"""
Edge Type Constants — Single Source of Truth

All edge type string values used in the dependency graph MUST be referenced
from this module. Do NOT use raw string literals like "call" or "instantiation"
anywhere in the codebase. Import from here instead.

These constants correspond to the InteractionType enum in semantic_anchor.py
and the DependencyType enums in temporal_schemas.py and breaking_change/schemas.py.
"""


class EdgeType:
    """String constants for dependency graph edge types."""

    # ── Tier 1: Currently produced by SCIP heuristic ─────────────────────
    IMPORT = "import"
    CALL = "call"
    INSTANTIATION = "instantiation"
    INHERITANCE = "inheritance"

    # ── Tier 2: Newly produced by Tree-sitter enrichment ─────────────────
    TYPE_REFERENCE = "type_reference"
    PARAMETER_TYPE = "parameter_type"
    IMPLEMENTATION = "implementation"
    RETURN_TYPE = "return_type"
    ARGUMENT = "argument"
    ASSIGNMENT = "assignment"
    ATTRIBUTE_ACCESS = "attribute_access"

    # ── Tier 3: Structural edges (containment and override hierarchy) ───
    CONTAINS = "contains"          # module→class, class→method/function
    OVERRIDES = "overrides"        # SubClass.method() → BaseClass.method()

    # ── Fallback ─────────────────────────────────────────────────────────
    REFERENCE = "reference"
    UNKNOWN = "unknown"

    # ── Structural edge types (excluded from coupling/boundary counts) ──
    STRUCTURAL = frozenset({"contains", "overrides"})

    # ── All valid edge types (for validation) ────────────────────────────
    ALL = frozenset({
        IMPORT, CALL, INSTANTIATION, INHERITANCE,
        TYPE_REFERENCE, PARAMETER_TYPE, IMPLEMENTATION, RETURN_TYPE,
        ARGUMENT, ASSIGNMENT, ATTRIBUTE_ACCESS,
        CONTAINS, OVERRIDES,
        REFERENCE, UNKNOWN,
    })

    @classmethod
    def is_valid(cls, edge_type: str) -> bool:
        """Check if a string is a recognized edge type."""
        return edge_type in cls.ALL
