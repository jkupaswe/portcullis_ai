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

# Export architectural filter from dependency_tracker for reuse
try:
    from services.temporal.dependency_tracker import (
        ARCHITECTURAL_CATEGORIES,
        is_architectural_symbol,
    )
except ImportError:
    ARCHITECTURAL_CATEGORIES = {'module', 'class', 'function', 'method'}
    def is_architectural_symbol(category: str, symbol_id: str = "") -> bool:
        if category not in ARCHITECTURAL_CATEGORIES:
            return False
        if symbol_id:
            is_local = (
                symbol_id.startswith("scip-python python local") or
                symbol_id.startswith("scip-python python . ")
            )
            if not is_local:
                return False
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
]