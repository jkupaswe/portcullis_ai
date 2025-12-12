"""Graph services for dependency analysis."""

from .dependency_graph import (
    RustworkxDependencyGraph,
    NetworkXDependencyGraph,  # Alias for backward compatibility
    create_dependency_graph,
    ImpactAnalysis,
    CouplingMetrics,
    DependencyEdge,
    HAS_RUSTWORKX,
    HAS_NETWORKX,
    HAS_GRAPH_LIBRARY,
)

# Export HAS_NETWORKX as HAS_NETWORKX_GRAPH for backwards compatibility
HAS_NETWORKX_GRAPH = HAS_GRAPH_LIBRARY

__all__ = [
    "RustworkxDependencyGraph",
    "NetworkXDependencyGraph",
    "create_dependency_graph",
    "ImpactAnalysis",
    "CouplingMetrics",
    "DependencyEdge",
    "HAS_RUSTWORKX",
    "HAS_NETWORKX",
    "HAS_NETWORKX_GRAPH",
    "HAS_GRAPH_LIBRARY",
]