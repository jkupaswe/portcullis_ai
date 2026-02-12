"""
Semantic Anchor Schema - Human-friendly symbol identification.

This module bridges the gap between how humans think about code
(names, locations, contexts) and how SCIP indexes code (opaque addresses).
"""
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from enum import Enum


class SymbolKind(Enum):
    """Human-readable symbol kinds."""
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    VARIABLE = "variable"
    CONSTANT = "constant"
    MODULE = "module"
    INTERFACE = "interface"
    ENUM = "enum"
    PROPERTY = "property"
    PARAMETER = "parameter"
    IMPORT = "import"
    UNKNOWN = "unknown"


class InteractionType(Enum):
    """How one symbol interacts with another."""
    IMPORT = "import"
    INSTANTIATION = "instantiation"
    CALL = "call"
    INHERITANCE = "inheritance"
    IMPLEMENTATION = "implementation"
    TYPE_REFERENCE = "type_reference"
    ATTRIBUTE_ACCESS = "attribute_access"
    ASSIGNMENT = "assignment"
    ARGUMENT = "argument"
    PARAMETER_TYPE = "parameter_type"
    RETURN_TYPE = "return_type"
    UNKNOWN = "unknown"


class ResolutionStrategy(Enum):
    """How to resolve a human name to SCIP ID."""
    EXACT = "exact"                    # Exact SCIP string match
    FUZZY_NAME = "fuzzy_name"          # Match by symbol name only
    FUZZY_LOCATION = "fuzzy_location"  # Match by file + name
    QUALIFIED = "qualified"            # Match by qualified name (module.Class.method)


@dataclass
class SemanticAnchor:
    """
    Human-friendly symbol identification.
    
    This is what users/agents provide - names and locations they understand.
    The resolver translates this to SCIP addresses.
    """
    name: str                                    # Simple name: "SemanticAwareCompressionEngine"
    kind: SymbolKind = SymbolKind.UNKNOWN       # What type of symbol
    module: Optional[str] = None                 # Python module path: "engine.semantic_compression_engine"
    file_path: Optional[str] = None              # File location: "engine/semantic_compression_engine.py"
    line_number: Optional[int] = None            # Line where defined
    qualified_name: Optional[str] = None         # Full path: "engine.semantic_compression_engine.SemanticAwareCompressionEngine"
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind.value,
            "module": self.module,
            "file_path": self.file_path,
            "line_number": self.line_number,
            "qualified_name": self.qualified_name
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SemanticAnchor":
        return cls(
            name=data["name"],
            kind=SymbolKind(data.get("kind", "unknown")),
            module=data.get("module"),
            file_path=data.get("file_path"),
            line_number=data.get("line_number"),
            qualified_name=data.get("qualified_name")
        )


@dataclass
class ResolutionContext:
    """
    Context for resolving symbols.
    """
    repo_path: str
    language: str = "python"
    commit_hash: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "repo_path": self.repo_path,
            "language": self.language,
            "commit_hash": self.commit_hash
        }


@dataclass
class ResolvedSymbol:
    """
    A symbol that has been resolved to its SCIP address.
    
    Contains both the human-friendly anchor and the machine address.
    """
    anchor: SemanticAnchor
    scip_id: str                                 # Full SCIP string
    confidence: float = 1.0                      # Resolution confidence (0.0-1.0)
    resolution_strategy: ResolutionStrategy = ResolutionStrategy.EXACT
    alternatives: List[str] = field(default_factory=list)  # Other possible matches
    
    # Extracted metadata from SCIP
    display_name: str = ""
    documentation: List[str] = field(default_factory=list)
    signature: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "anchor": self.anchor.to_dict(),
            "scip_id": self.scip_id,
            "confidence": self.confidence,
            "resolution_strategy": self.resolution_strategy.value,
            "alternatives": self.alternatives,
            "display_name": self.display_name,
            "documentation": self.documentation,
            "signature": self.signature
        }


@dataclass
class DependencyNode:
    """
    A node in the dependency graph - represents a symbol.
    
    Optimized for visualization and graph analysis.
    """
    id: str                                      # Short hash of SCIP string for easy reference
    label: str                                   # Human-readable name
    kind: SymbolKind
    location: str                                # "file.py:line"
    file_path: str
    line_number: int
    
    # Full metadata
    scip_id: str                                 # Full SCIP address
    module: Optional[str] = None
    documentation: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "kind": self.kind.value,
            "location": self.location,
            "file_path": self.file_path,
            "line_number": self.line_number,
            "metadata": {
                "scip_id": self.scip_id,
                "module": self.module,
                "documentation": self.documentation
            }
        }


@dataclass
class DependencyEdge:
    """
    An edge in the dependency graph - represents how symbols interact.
    
    Captures not just "A uses B" but "HOW A uses B".
    """
    source_id: str                               # Node ID of the dependent
    target_id: str                               # Node ID of the dependency
    interaction: InteractionType                 # How they interact
    
    # Location of the interaction
    source_file: str
    source_line: int
    
    # Context
    snippet: Optional[str] = None                # Code snippet showing usage
    is_direct: bool = True                       # Direct vs transitive dependency
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source_id,
            "target": self.target_id,
            "interaction": self.interaction.value,
            "file": self.source_file,
            "line": self.source_line,
            "snippet": self.snippet,
            "is_direct": self.is_direct
        }


@dataclass
class SemanticDependencyGraph:
    """
    Complete dependency graph with semantic information.
    
    Ready for visualization, NetworkX import, or LLM analysis.
    """
    nodes: Dict[str, DependencyNode] = field(default_factory=dict)
    edges: List[DependencyEdge] = field(default_factory=list)
    
    # Summary statistics
    total_nodes: int = 0
    total_edges: int = 0
    
    # Computed metrics
    hotspots: List[str] = field(default_factory=list)       # High in-degree nodes
    entry_points: List[str] = field(default_factory=list)   # High out-degree nodes
    
    def add_node(self, node: DependencyNode):
        self.nodes[node.id] = node
        self.total_nodes = len(self.nodes)
    
    def add_edge(self, edge: DependencyEdge):
        self.edges.append(edge)
        self.total_edges = len(self.edges)
    
    def get_dependents(self, node_id: str) -> List[DependencyEdge]:
        """Get all edges where this node is the target (things that depend on it)."""
        return [e for e in self.edges if e.target_id == node_id]
    
    def get_dependencies(self, node_id: str) -> List[DependencyEdge]:
        """Get all edges where this node is the source (things it depends on)."""
        return [e for e in self.edges if e.source_id == node_id]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges],
            "summary": {
                "total_nodes": self.total_nodes,
                "total_edges": self.total_edges,
                "hotspots": self.hotspots,
                "entry_points": self.entry_points
            }
        }
    
    def to_networkx(self) -> "nx.DiGraph":
        """
        Convert to a NetworkX DiGraph for advanced analysis.
        
        Returns:
            NetworkX DiGraph with node and edge attributes
        """
        try:
            import networkx as nx
        except ImportError:
            raise ImportError(
                "NetworkX is required. Install with: pip install networkx"
            )
        
        G = nx.DiGraph()
        
        # Add nodes
        for node_id, node in self.nodes.items():
            G.add_node(
                node_id,
                label=node.label,
                kind=node.kind.value,
                location=node.location,
                file_path=node.file_path,
                line_number=node.line_number,
                scip_id=node.scip_id,
                module=node.module,
                documentation=node.documentation
            )
        
        # Add edges
        for edge in self.edges:
            G.add_edge(
                edge.source_id,
                edge.target_id,
                interaction=edge.interaction.value,
                source_file=edge.source_file,
                source_line=edge.source_line,
                snippet=edge.snippet,
                is_direct=edge.is_direct
            )
        
        return G
    
    @classmethod
    def from_networkx(cls, G: "nx.DiGraph") -> "SemanticDependencyGraph":
        """Create from a NetworkX DiGraph."""
        graph = cls()
        
        # Convert nodes
        for node_id, data in G.nodes(data=True):
            try:
                kind = SymbolKind(data.get("kind", "unknown"))
            except ValueError:
                kind = SymbolKind.UNKNOWN
            
            node = DependencyNode(
                id=node_id,
                label=data.get("label", node_id),
                kind=kind,
                location=data.get("location", ""),
                file_path=data.get("file_path", ""),
                line_number=data.get("line_number", 0),
                scip_id=data.get("scip_id", node_id),
                module=data.get("module"),
                documentation=data.get("documentation")
            )
            graph.add_node(node)
        
        # Convert edges
        for u, v, data in G.edges(data=True):
            try:
                interaction = InteractionType(data.get("interaction", "unknown"))
            except ValueError:
                interaction = InteractionType.UNKNOWN
            
            edge = DependencyEdge(
                source_id=u,
                target_id=v,
                interaction=interaction,
                source_file=data.get("source_file", ""),
                source_line=data.get("source_line", 0),
                snippet=data.get("snippet"),
                is_direct=data.get("is_direct", True)
            )
            graph.add_edge(edge)
        
        return graph
    
    def compute_metrics(self) -> None:
        """
        Compute hotspots and entry points using NetworkX.
        
        Call this after building the graph to populate metrics.
        """
        try:
            G = self.to_networkx()
        except ImportError:
            return
        
        import networkx as nx
        
        # Find hotspots (high in-degree)
        in_degrees = dict(G.in_degree())
        if in_degrees:
            values = list(in_degrees.values())
            if len(values) >= 2:
                mean = sum(values) / len(values)
                variance = sum((v - mean) ** 2 for v in values) / len(values)
                std = variance ** 0.5
                threshold = mean + 1.5 * std
                
                self.hotspots = [
                    node for node, degree in in_degrees.items()
                    if degree > threshold
                ]
        
        # Find entry points (high out-degree)
        out_degrees = dict(G.out_degree())
        if out_degrees:
            values = list(out_degrees.values())
            if len(values) >= 2:
                mean = sum(values) / len(values)
                variance = sum((v - mean) ** 2 for v in values) / len(values)
                std = variance ** 0.5
                threshold = mean + 1.5 * std
                
                self.entry_points = [
                    node for node, degree in out_degrees.items()
                    if degree > threshold
                ]