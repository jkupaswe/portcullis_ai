"""
Typed schema for package graph nodes and edges.

These TypedDicts define the contract for metadata stored on package nodes
and DEPENDS_ON edges in the package graph. Fields marked total=False are
optional -- reserve the slot now, populate when extraction logic ships.

Design principle: structured metadata under explicit keys, never flattened
onto the parent dict. This prevents key collision with future named arguments
on add_dependency() or add_symbol().
"""

from typing import Dict, Optional, List
from typing_extensions import TypedDict


class PackageNodeMetadata(TypedDict, total=False):
    """Metadata stored on PACKAGE nodes in the package graph."""

    # === Populated at discovery time (Phase 3) ===
    package_id: str          # e.g., "services.graph" or "@myorg/shared"
    package_path: str        # Repo-relative directory path
    language: str            # "python" | "typescript"
    domain: str              # "source" | "test" | "infrastructure"
    parent_package_id: str   # Parent package in hierarchy (Python only)
    symbol_count: int        # Number of architectural symbols contained

    # === Reserved slots -- populated in future phases ===
    visibility: str          # "public" | "private" | "internal"
                             # Python: derived from __all__ in __init__.py
                             # TypeScript: derived from package.json "exports"
                             # Default: "public" (assume public until proven otherwise)

    stability: str           # "stable" | "alpha" | "deprecated"
                             # Derived from @deprecated decorators, docstrings,
                             # or package.json "deprecated" field
                             # Default: "stable"

    is_generated: bool       # True if package contains primarily AI-generated code
                             # Derived from git blame / Portcullis telemetry
                             # Default: False


class DependsOnEdgeMetadata(TypedDict, total=False):
    """Metadata stored on DEPENDS_ON edges between packages."""

    # === Populated at derivation time (Phase 3) ===
    dependency_type: str                    # Always "depends_on"
    edge_types_aggregated: Dict[str, int]   # {"call": 5, "import": 2, "inheritance": 1}
    cross_boundary_edge_count: int          # Total symbol-level edges crossing boundary
    coupling_strength: float                # Normalized 0.0-1.0, see computation below

    # === Reserved slots -- populated in future phases ===
    dependency_lifecycle: str   # "runtime" | "compile_time" | "test_time"
                                # Derived from source symbol's domain classification
                                # Default: "runtime"

    has_inheritance: bool       # True if any INHERITANCE edges cross this boundary
                                # Quick filter for "structurally dangerous" dependencies


# === Coupling Strength Computation ===
#
# coupling_strength = min(1.0, cross_boundary_edge_count / COUPLING_NORMALIZER)
#
# COUPLING_NORMALIZER is calibrated so that:
# - 1 cross-boundary edge  -> 0.1 (weak coupling)
# - 5 cross-boundary edges -> 0.5 (moderate coupling)
# - 10+ edges              -> 1.0 (strong coupling)
#
# This is a simple linear normalization. Replace with log-scale or
# percentile-based normalization once we have production data on
# typical edge count distributions.

COUPLING_NORMALIZER = 10
