"""Graph services for dependency analysis."""

from .syntactic_context_classifier import (
    SyntacticContext,
    FileASTCache,
    classify_syntactic_context,
    resolve_edge_type,
    LANGUAGE_REGISTRY,
)

from .enrichment_telemetry import EnrichmentTelemetry

from .dependency_graph import (
    RustworkxDependencyGraph,
    NetworkXDependencyGraph,
    create_dependency_graph,
    CouplingMetrics,
    ImpactAnalysis,
    DependencyEdge,
    HAS_GRAPH_LIBRARY,
    HAS_RUSTWORKX,
    HAS_NETWORKX,
    HAS_NETWORKX_GRAPH,
)

from .incremental_dependency_graph import (
    IncrementalDependencyGraph,
    GraphDelta,
    create_incremental_graph,
)

from .commit_graph_manager import (
    CommitGraphManager,
    CommitGraphInfo,
)

from .package_discovery import (
    discover_packages_and_build_graph_data,
    discover_repo_source_files,
    discover_python_packages,
    discover_typescript_packages,
    build_file_to_package_map,
    detect_cross_project_boundaries,
    extract_import_module_paths,
    extract_string_literals,
    extract_path_construct_targets,
    classify_domain,
    PackageInfo,
    PackageGraphData,
)

from .import_visibility import (
    has_import_visibility,
    build_file_to_package_map as build_visibility_package_map,
    build_import_file_pairs,
    ImportVisibilityFilter,
)

# Export legacy constants from dependency_tracker (no longer used as filter gate)
try:
    from services.temporal.dependency_tracker import (
        ARCHITECTURAL_CATEGORIES,
        is_architectural_symbol,
    )
except ImportError:
    ARCHITECTURAL_CATEGORIES = {'module', 'class', 'function', 'method'}
    def is_architectural_symbol(category: str, symbol_id: str = "") -> bool:
        """Legacy shim — always returns True."""
        return True


__all__ = [
    # Main graph class
    "RustworkxDependencyGraph",
    "NetworkXDependencyGraph",
    "create_dependency_graph",
    
    # Metrics
    "CouplingMetrics",
    "ImpactAnalysis",
    "DependencyEdge",
    
    # Incremental
    "IncrementalDependencyGraph",
    "GraphDelta",
    "create_incremental_graph",
    
    # Manager
    "CommitGraphManager",
    "CommitGraphInfo",
    
    # Flags
    "HAS_GRAPH_LIBRARY",
    "HAS_RUSTWORKX",
    "HAS_NETWORKX",
    "HAS_NETWORKX_GRAPH",
    
    # Architectural filtering
    "ARCHITECTURAL_CATEGORIES",
    "is_architectural_symbol",

    # Package discovery
    "discover_packages_and_build_graph_data",
    "discover_repo_source_files",
    "discover_python_packages",
    "discover_typescript_packages",
    "build_file_to_package_map",
    "detect_cross_project_boundaries",
    "extract_import_module_paths",
    "extract_string_literals",
    "extract_path_construct_targets",
    "classify_domain",
    "PackageInfo",
    "PackageGraphData",

    # Import visibility
    "has_import_visibility",
    "build_visibility_package_map",
    "build_import_file_pairs",
    "ImportVisibilityFilter",
]