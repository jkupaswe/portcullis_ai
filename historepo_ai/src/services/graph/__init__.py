"""Graph services for dependency analysis."""

from .dependency_graph import (
    RustworkxDependencyGraph,
    CouplingMetrics,
    ImpactAnalysis,
    HAS_GRAPH_LIBRARY,
    HAS_NETWORKX_GRAPH,
    HAS_RUSTWORKX,
    HAS_NETWORKX,
    create_dependency_graph,
)

# Backward compatibility alias
NetworkXDependencyGraph = RustworkxDependencyGraph

from .incremental_dependency_graph import (
    IncrementalDependencyGraph,
    GraphDelta,
    create_incremental_graph,
)

from .commit_graph_manager import (
    CommitGraphManager,
    CommitGraphInfo,
)

# Import architectural categories from dependency_tracker
try:
    from services.temporal.dependency_tracker import (
        ARCHITECTURAL_CATEGORIES,
        is_architectural_symbol,
    )
except ImportError:
    # Define locally if dependency_tracker not available
    ARCHITECTURAL_CATEGORIES = frozenset({'module', 'class', 'function', 'method'})
    
    def is_architectural_symbol(category: str, symbol_id: str = "") -> bool:
        return category in ARCHITECTURAL_CATEGORIES

__all__ = [
    # Main graph class
    "RustworkxDependencyGraph",
    "NetworkXDependencyGraph",  # Backward compat alias
    
    # Factory function
    "create_dependency_graph",
    
    # Data classes
    "CouplingMetrics",
    "ImpactAnalysis",
    
    # Feature flags
    "HAS_GRAPH_LIBRARY",
    "HAS_NETWORKX_GRAPH",
    "HAS_RUSTWORKX",
    "HAS_NETWORKX",
    
    # Incremental graph
    "IncrementalDependencyGraph",
    "GraphDelta",
    "create_incremental_graph",
    
    # Commit graph manager
    "CommitGraphManager",
    "CommitGraphInfo",
    
    # Architectural filtering
    "ARCHITECTURAL_CATEGORIES",
    "is_architectural_symbol",
]