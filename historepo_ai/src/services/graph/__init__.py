"""Graph analysis services."""

from .dependency_graph import (
    RustworkxDependencyGraph,
    NetworkXDependencyGraph,  # Alias for backward compatibility
    create_dependency_graph,
    ImpactAnalysis,
    CouplingMetrics,
    DependencyEdge
)

from .incremental_dependency_graph import (
    IncrementalDependencyGraph,
    GraphDelta,
    create_incremental_graph
)

from .commit_graph_manager import (
    CommitGraphManager,
    CommitGraphInfo
)

__all__ = [
    # Core graph
    'RustworkxDependencyGraph',
    'NetworkXDependencyGraph',
    'create_dependency_graph',
    'ImpactAnalysis',
    'CouplingMetrics',
    'DependencyEdge',
    # Incremental graph
    'IncrementalDependencyGraph',
    'GraphDelta',
    'create_incremental_graph',
    # Per-commit graph management
    'CommitGraphManager',
    'CommitGraphInfo'
]