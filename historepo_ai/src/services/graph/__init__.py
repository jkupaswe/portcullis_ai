"""Graph services for dependency analysis."""

from .dependency_graph import (
    NetworkXDependencyGraph,
    create_dependency_graph,
    ImpactAnalysis,
    CouplingMetrics,
    DependencyEdge,
    HAS_NETWORKX,
)

# Export HAS_NETWORKX as HAS_NETWORKX_GRAPH for backwards compatibility
HAS_NETWORKX_GRAPH = HAS_NETWORKX

__all__ = [
    "NetworkXDependencyGraph",
    "create_dependency_graph",
    "ImpactAnalysis",
    "CouplingMetrics",
    "DependencyEdge",
    "HAS_NETWORKX",
    "HAS_NETWORKX_GRAPH",
]