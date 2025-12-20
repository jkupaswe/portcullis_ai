"""
Dependency graph for symbol analysis.

Uses rustworkx (5-50x faster) with NetworkX fallback.

ARCHITECTURAL FOCUS:
This graph is designed to contain ONLY architecturally meaningful symbols:
- module, class, function, method

Filtering happens at INGESTION time in DependencyTracker, so all query
methods return clean, meaningful results without additional filtering.

DUAL GRAPH ARCHITECTURE (NEW):
- _graph: Main dependency graph (all edge types)
- _inheritance_graph: Inheritance-only subgraph for O(1) subclass queries
"""
import sys
import math
from typing import Dict, List, Optional, Set, Tuple, Any, Iterator
from dataclasses import dataclass, field
from collections import defaultdict

# Try rustworkx first (preferred), fall back to networkx
try:
    import rustworkx as rx
    HAS_RUSTWORKX = True
except ImportError:
    HAS_RUSTWORKX = False
    rx = None

# Fallback to NetworkX if rustworkx not available
try:
    import networkx as nx
    HAS_NETWORKX = True
except ImportError:
    HAS_NETWORKX = False
    nx = None

# Export flag for compatibility
HAS_GRAPH_LIBRARY = HAS_RUSTWORKX or HAS_NETWORKX

# Re-export for backward compatibility (but no longer used for filtering)
HAS_NETWORKX_GRAPH = HAS_GRAPH_LIBRARY

# Import enhanced ImpactAnalysis from temporal_schemas (Phase 3)
from models.temporal_schemas import ImpactAnalysis as TemporalImpactAnalysis


@dataclass
class CouplingMetrics:
    """Metrics about code coupling in the dependency graph."""
    total_symbols: int = 0
    total_dependencies: int = 0
    avg_dependencies_per_symbol: float = 0.0
    max_incoming: int = 0
    max_outgoing: int = 0
    most_depended_on: List[Dict[str, Any]] = field(default_factory=list)
    most_dependent: List[Dict[str, Any]] = field(default_factory=list)
    hotspot_count: int = 0
    circular_dependency_count: int = 0


# Keep local ImpactAnalysis for backward compatibility
@dataclass
class ImpactAnalysis:
    """Basic impact analysis result (backward compat)."""
    symbol_id: str
    risk_level: str
    risk_score: float
    direct_dependents: int
    transitive_dependents: int
    affected_files: List[str] = field(default_factory=list)
    explanation: str = ""
    suggestions: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize the graph to a dictionary for persistence."""
        # Serialize nodes
        nodes = []
        for symbol_id, idx in self._symbol_to_idx.items():
            if HAS_RUSTWORKX:
                node_data = dict(self._graph[idx])
            else:
                node_data = dict(self._graph.nodes[idx])
            nodes.append({
                "symbol_id": symbol_id,
                "idx": idx,
                "data": node_data
            })
        
        # Serialize edges
        edges = []
        if HAS_RUSTWORKX:
            for source_idx, target_idx, edge_data in self._graph.edge_index_map().values():
                source_symbol = self._idx_to_symbol.get(source_idx, "")
                target_symbol = self._idx_to_symbol.get(target_idx, "")
                edges.append({
                    "source": source_symbol,
                    "target": target_symbol,
                    "data": dict(edge_data) if edge_data else {}
                })
        else:
            for source_idx, target_idx, edge_data in self._graph.edges(data=True):
                source_symbol = self._idx_to_symbol.get(source_idx, "")
                target_symbol = self._idx_to_symbol.get(target_idx, "")
                edges.append({
                    "source": source_symbol,
                    "target": target_symbol,
                    "data": dict(edge_data)
                })
        
        return {
            "commit_hash": self.commit_hash,
            "nodes": nodes,
            "edges": edges
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RustworkxDependencyGraph":
        """Deserialize a graph from a dictionary."""
        graph = cls(commit_hash=data.get("commit_hash", ""))
        
        # Restore nodes
        for node_info in data.get("nodes", []):
            symbol_id = node_info["symbol_id"]
            node_data = node_info["data"]
            
            # Add symbol with data
            graph.add_symbol(
                symbol_id=symbol_id,
                name=node_data.get("display_name", ""),
                kind=node_data.get("kind", "unknown"),
                file_path=node_data.get("file_path", ""),
                line_number=node_data.get("line_number", 0),
                category=node_data.get("category", "unknown"),
                qualified_name=node_data.get("qualified_name", ""),
                module_path=node_data.get("module_path", ""),
                visibility=node_data.get("visibility", "public"),
                documentation=node_data.get("documentation", "")
            )
        
        # Restore edges
        for edge_info in data.get("edges", []):
            source = edge_info["source"]
            target = edge_info["target"]
            edge_data = edge_info.get("data", {})
            
            graph.add_dependency(
                source_symbol=source,
                target_symbol=target,
                dependency_type=edge_data.get("dependency_type", "reference"),
                source_file=edge_data.get("source_file", ""),
                source_line=edge_data.get("source_line", 0)
            )
        
        return graph

    def to_dependency_graph(self) -> "DependencyGraph":
        """Convert to a DependencyGraph dataclass for compatibility."""
        from models.temporal_schemas import DependencyGraph, DependencyEdge
        
        edges = []
        if HAS_RUSTWORKX:
            for source_idx, target_idx, edge_data in self._graph.edge_index_map().values():
                source_symbol = self._idx_to_symbol.get(source_idx, "")
                target_symbol = self._idx_to_symbol.get(target_idx, "")
                edges.append(DependencyEdge(
                    source_symbol=source_symbol,
                    target_symbol=target_symbol,
                    dependency_type=edge_data.get("dependency_type", "reference") if edge_data else "reference",
                    weight=1.0
                ))
        else:
            for source_idx, target_idx, edge_data in self._graph.edges(data=True):
                source_symbol = self._idx_to_symbol.get(source_idx, "")
                target_symbol = self._idx_to_symbol.get(target_idx, "")
                edges.append(DependencyEdge(
                    source_symbol=source_symbol,
                    target_symbol=target_symbol,
                    dependency_type=edge_data.get("dependency_type", "reference"),
                    weight=1.0
                ))
        
        return DependencyGraph(
            nodes=list(self._symbol_to_idx.keys()),
            edges=edges,
            commit_hash=self.commit_hash
        )


class RustworkxDependencyGraph:
    """
    High-performance dependency graph using rustworkx or networkx.
    
    PHASE 3 ENHANCEMENT:
    - analyze_impact() now returns detailed dependency type breakdown
    - Risk scoring uses weighted dependency types
    - Subclass analysis for inheritance impact
    """
    
    # Phase 3: Risk weights by dependency type
    # Higher weights = higher risk when that dependency exists
    TYPE_RISK_WEIGHTS = {
        "instantiation": 2.0,     # Highest - object creation breaks all instances
        "inheritance": 3.0,       # Very high - all subclasses affected
        "method_call": 1.0,       # High - callers may break
        "import": 0.8,            # Medium-high - module dependency
        "call": 1.0,              # Medium - function callers
        "static_call": 0.7,       # Medium-low - typically stable
        "class_call": 0.7,        # Same as static
        "attribute_access": 0.5,  # Lower - often internal
        "type_reference": 0.3,    # Type hints
        "reference": 0.2,         # Lowest - generic
    }
    
    ARCHITECTURAL_FOCUS = """
    This graph contains only architecturally meaningful symbols
    (classes, functions, methods, modules). Filtering is done at
    ingestion time by DependencyTracker, so all methods return
    clean results without additional filtering.
    """
    
    DUAL_GRAPH_ARCHITECTURE = """
    - _graph: Primary graph containing ALL dependencies
    - _inheritance_graph: Subset containing only inheritance edges
    
    The inheritance graph enables O(V+E) subclass queries which is
    critical for breaking change detection (modifying a base class
    with 12 subclasses is far more dangerous than one with 12 callers).
    """
    
    def __init__(self, commit_hash: str = ""):
        self.commit_hash = commit_hash
        
        # Create the primary graph
        if HAS_RUSTWORKX:
            self._graph = rx.PyDiGraph()
            self._inheritance_graph = rx.PyDiGraph()  # NEW: Inheritance-only graph
        elif HAS_NETWORKX:
            self._graph = nx.DiGraph()
            self._inheritance_graph = nx.DiGraph()  # NEW
        else:
            raise ImportError("No graph library available (rustworkx or networkx)")
        
        # Symbol ID to graph index mapping (main graph)
        self._symbol_to_idx: Dict[str, int] = {}
        self._idx_to_symbol: Dict[int, str] = {}
        
        # NEW: Inheritance graph mappings (may have different indices)
        self._inheritance_symbol_to_idx: Dict[str, int] = {}
        self._inheritance_idx_to_symbol: Dict[int, str] = {}
        
        # Caches (invalidated on modification)
        self._hotspots_cache: Optional[List[str]] = None
        self._circular_deps_cache: Optional[List[Tuple[str, str]]] = None
        self._subclasses_cache: Dict[str, List[str]] = {}  # NEW: Subclass cache
    
    @property
    def total_nodes(self) -> int:
        """Total number of symbols in the graph."""
        if HAS_RUSTWORKX:
            return self._graph.num_nodes()
        return self._graph.number_of_nodes()
    
    @property
    def total_edges(self) -> int:
        """Total number of dependencies in the graph."""
        if HAS_RUSTWORKX:
            return self._graph.num_edges()
        return self._graph.number_of_edges()
    
    @property
    def inheritance_edge_count(self) -> int:
        """Total number of inheritance relationships."""
        if HAS_RUSTWORKX:
            return self._inheritance_graph.num_edges()
        return self._inheritance_graph.number_of_edges()
    
    def _is_external_symbol(self, symbol_id: str) -> bool:
        """
        Check if a symbol is external (from stdlib or third-party).
        
        External symbols are "Boundary Nodes" - we track inheritance TO them
        but don't traverse INTO their hierarchy.
        
        Examples:
            Local:    "scip-python python . 1.0.0 `myapp.models`/User#"
            External: "scip-python python pydantic 1.0 `pydantic`/BaseModel#"
        """
        # Non-SCIP symbols (simple IDs without scip-* prefix) are treated as local
        # This enables test fixtures and simple graph usage without false-external filtering
        if not symbol_id.startswith("scip-"):
            return False
        # Local project symbols have these prefixes
        is_local = (
            symbol_id.startswith("scip-python python local") or
            symbol_id.startswith("scip-python python . ")
        )
        return not is_local
    
    def add_symbol(
        self,
        symbol_id: str,
        name: str = "",
        kind: str = "unknown",
        file_path: str = "",
        line_number: int = 0,
        category: str = "unknown",
        qualified_name: str = "",
        module_path: str = "",
        visibility: str = "public",
        documentation: str = ""
    ) -> int:
        """
        Add a symbol (node) to the graph.
        
        Note: Filtering should be done by the caller (DependencyTracker).
        This method adds whatever it's given.
        """
        if symbol_id in self._symbol_to_idx:
            return self._symbol_to_idx[symbol_id]
        
        # Invalidate caches
        self._hotspots_cache = None
        self._circular_deps_cache = None
        
        # Check if external (for boundary node flagging)
        is_external = self._is_external_symbol(symbol_id)
        
        node_data = {
            "symbol_id": symbol_id,
            "display_name": name or self._extract_display_name(symbol_id),
            "kind": kind,
            "category": category if category != "unknown" else ("external" if is_external else category),
            "file_path": file_path,
            "line_number": line_number,
            "qualified_name": qualified_name,
            "module_path": module_path,
            "visibility": visibility,
            "documentation": documentation,
            "is_external": is_external  # NEW: Flag for boundary nodes
        }
        
        if HAS_RUSTWORKX:
            idx = self._graph.add_node(node_data)
        else:
            idx = len(self._symbol_to_idx)
            self._graph.add_node(idx, **node_data)
        
        self._symbol_to_idx[symbol_id] = idx
        self._idx_to_symbol[idx] = symbol_id
        
        return idx
    
    def update_symbol(
        self,
        symbol_id: str,
        name: str = None,
        kind: str = None,
        file_path: str = None,
        line_number: int = None,
        category: str = None,
        qualified_name: str = None,
        module_path: str = None,
        visibility: str = None,
        documentation: str = None
    ) -> bool:
        """Update an existing symbol's attributes."""
        if symbol_id not in self._symbol_to_idx:
            return False
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            current_data = self._graph[idx]
        else:
            current_data = dict(self._graph.nodes[idx])
        
        # Update only provided fields
        if name is not None:
            current_data["display_name"] = name
        if kind is not None:
            current_data["kind"] = kind
        if file_path is not None:
            current_data["file_path"] = file_path
        if line_number is not None:
            current_data["line_number"] = line_number
        if category is not None:
            current_data["category"] = category
        if qualified_name is not None:
            current_data["qualified_name"] = qualified_name
        if module_path is not None:
            current_data["module_path"] = module_path
        if visibility is not None:
            current_data["visibility"] = visibility
        if documentation is not None:
            current_data["documentation"] = documentation
        
        if HAS_RUSTWORKX:
            self._graph[idx] = current_data
        else:
            for key, value in current_data.items():
                self._graph.nodes[idx][key] = value
        
        return True
    
    

    
    def add_dependency(
        self,
        source_symbol: str,
        target_symbol: str,
        dependency_type: str = "reference",
        source_file: str = "",
        source_line: int = 0
    ) -> bool:
        """
        Add a dependency (edge) between two symbols.
        
        Also adds to inheritance graph if dependency_type is "inheritance".
        
        Note: Both symbols must already exist in the graph.
        """
        if source_symbol not in self._symbol_to_idx:
            return False
        if target_symbol not in self._symbol_to_idx:
            return False
        
        # Invalidate caches
        self._hotspots_cache = None
        self._circular_deps_cache = None
        self._subclasses_cache.clear()  # NEW: Invalidate subclass cache
        
        source_idx = self._symbol_to_idx[source_symbol]
        target_idx = self._symbol_to_idx[target_symbol]
        
        edge_data = {
            "dependency_type": dependency_type,
            "source_file": source_file,
            "source_line": source_line
        }
        
        if HAS_RUSTWORKX:
            self._graph.add_edge(source_idx, target_idx, edge_data)
        else:
            self._graph.add_edge(source_idx, target_idx, **edge_data)
        
        # NEW: If inheritance edge, add to inheritance graph
        # Normalize check: handle string, enum, case variations
        dep_type_str = str(dependency_type).lower().replace("dependencytype.", "")
        if dep_type_str == "inheritance":
            self._add_to_inheritance_graph(source_symbol, target_symbol)
        
        return True
    
    def _add_to_inheritance_graph(self, child: str, parent: str):
        """
        Add inheritance relationship: child extends parent.
        
        Edge direction: child -> parent (child depends on parent)
        This allows us to find all subclasses by finding predecessors.
        """
        # Ensure nodes exist in inheritance graph
        for symbol in [child, parent]:
            if symbol not in self._inheritance_symbol_to_idx:
                idx = len(self._inheritance_symbol_to_idx)
                is_external = self._is_external_symbol(symbol)
                
                node_data = {
                    "symbol_id": symbol,
                    "display_name": self._extract_display_name(symbol),
                    "is_external": is_external  # Boundary node flag
                }
                
                if HAS_RUSTWORKX:
                    actual_idx = self._inheritance_graph.add_node(node_data)
                else:
                    actual_idx = idx
                    self._inheritance_graph.add_node(actual_idx, **node_data)
                
                self._inheritance_symbol_to_idx[symbol] = actual_idx
                self._inheritance_idx_to_symbol[actual_idx] = symbol
        
        # Add edge: child -> parent
        child_idx = self._inheritance_symbol_to_idx[child]
        parent_idx = self._inheritance_symbol_to_idx[parent]
        
        if HAS_RUSTWORKX:
            self._inheritance_graph.add_edge(child_idx, parent_idx, {})
        else:
            self._inheritance_graph.add_edge(child_idx, parent_idx)
        
        # Invalidate subclasses cache
        self._subclasses_cache.clear()
    
    def get_subclasses(self, symbol_id: str, include_external: bool = False) -> List[str]:
        """
        Get all classes that inherit from this symbol (direct + transitive).
        
        Uses inheritance graph for O(V+E) traversal.
        Stops at external boundary nodes unless include_external=True.
        
        Args:
            symbol_id: The parent class to find subclasses of
            include_external: If True, include external classes in results
            
        Returns:
            List of symbol IDs that are subclasses
        """
        cache_key = f"{symbol_id}:{include_external}"
        if cache_key in self._subclasses_cache:
            return self._subclasses_cache[cache_key]
        
        if symbol_id not in self._inheritance_symbol_to_idx:
            return []
        
        parent_idx = self._inheritance_symbol_to_idx[symbol_id]
        subclasses = []
        
        # BFS to find all nodes that point TO this parent (its children/subclasses)
        visited = set()
        queue = [parent_idx]
        
        while queue:
            current = queue.pop(0)
            
            # Get nodes that point to current (its children/subclasses)
            if HAS_RUSTWORKX:
                predecessors = list(self._inheritance_graph.predecessor_indices(current))
            else:
                predecessors = list(self._inheritance_graph.predecessors(current))
            
            for pred_idx in predecessors:
                if pred_idx in visited:
                    continue
                visited.add(pred_idx)
                
                child_symbol = self._inheritance_idx_to_symbol.get(pred_idx)
                if not child_symbol:
                    continue
                
                # Check boundary node
                if HAS_RUSTWORKX:
                    node_data = self._inheritance_graph[pred_idx]
                else:
                    node_data = dict(self._inheritance_graph.nodes[pred_idx])
                
                if node_data.get("is_external", False) and not include_external:
                    continue
                
                subclasses.append(child_symbol)
                queue.append(pred_idx)
        
        self._subclasses_cache[cache_key] = subclasses
        return subclasses
    
    def get_inheritance_depth(self, symbol_id: str) -> int:
        """Get depth in inheritance hierarchy (0 = no parents tracked)."""
        if symbol_id not in self._inheritance_symbol_to_idx:
            return 0
        
        idx = self._inheritance_symbol_to_idx[symbol_id]
        
        # Count successors (parents) - traverse up the hierarchy
        depth = 0
        visited = set()
        current = [idx]
        
        while current:
            next_level = []
            for node in current:
                if node in visited:
                    continue
                visited.add(node)
                
                if HAS_RUSTWORKX:
                    parents = list(self._inheritance_graph.successor_indices(node))
                else:
                    parents = list(self._inheritance_graph.successors(node))
                
                if parents:
                    depth += 1
                    next_level.extend(parents)
            current = next_level
        
        return depth
    
    def has_symbol(self, symbol_id: str) -> bool:
        """Check if a symbol exists in the graph."""
        return symbol_id in self._symbol_to_idx
    
    def get_symbol(self, symbol_id: str) -> Optional[Dict[str, Any]]:
        """Get symbol data by ID."""
        if symbol_id not in self._symbol_to_idx:
            return None
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            return dict(self._graph[idx])
        else:
            return dict(self._graph.nodes[idx])
    
    def remove_symbol(self, symbol_id: str) -> bool:
        """
        Remove a symbol (node) from the graph.
        
        Also removes all edges connected to this symbol.
        """
        if symbol_id not in self._symbol_to_idx:
            return False
        
        # Invalidate caches
        self._hotspots_cache = None
        self._circular_deps_cache = None
        self._subclasses_cache.clear()
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            self._graph.remove_node(idx)
        else:
            self._graph.remove_node(idx)
        
        # Update mappings
        del self._symbol_to_idx[symbol_id]
        del self._idx_to_symbol[idx]
        
        # Also remove from inheritance graph if present
        if symbol_id in self._inheritance_symbol_to_idx:
            inh_idx = self._inheritance_symbol_to_idx[symbol_id]
            if HAS_RUSTWORKX:
                try:
                    self._inheritance_graph.remove_node(inh_idx)
                except Exception:
                    pass
            else:
                try:
                    self._inheritance_graph.remove_node(inh_idx)
                except Exception:
                    pass
            del self._inheritance_symbol_to_idx[symbol_id]
            del self._inheritance_idx_to_symbol[inh_idx]
        
        return True
    
    def remove_dependency(self, source_symbol: str, target_symbol: str) -> bool:
        """Remove a dependency (edge) from the graph."""
        if source_symbol not in self._symbol_to_idx:
            return False
        if target_symbol not in self._symbol_to_idx:
            return False
        
        # Invalidate caches
        self._hotspots_cache = None
        self._circular_deps_cache = None
        self._subclasses_cache.clear()
        
        source_idx = self._symbol_to_idx[source_symbol]
        target_idx = self._symbol_to_idx[target_symbol]
        
        if HAS_RUSTWORKX:
            try:
                edge_indices = self._graph.edge_indices_from_endpoints(source_idx, target_idx)
                if edge_indices:
                    self._graph.remove_edge(edge_indices[0])
            except Exception:
                return False
        else:
            try:
                self._graph.remove_edge(source_idx, target_idx)
            except Exception:
                return False
        
        # Also remove from inheritance graph if present
        if (source_symbol in self._inheritance_symbol_to_idx and 
            target_symbol in self._inheritance_symbol_to_idx):
            inh_source = self._inheritance_symbol_to_idx[source_symbol]
            inh_target = self._inheritance_symbol_to_idx[target_symbol]
            try:
                if HAS_RUSTWORKX:
                    edge_indices = self._inheritance_graph.edge_indices_from_endpoints(inh_source, inh_target)
                    if edge_indices:
                        self._inheritance_graph.remove_edge(edge_indices[0])
                else:
                    self._inheritance_graph.remove_edge(inh_source, inh_target)
            except Exception:
                pass
        
        return True
    
    def has_dependency(self, source_symbol: str, target_symbol: str) -> bool:
        """Check if a dependency exists between two symbols."""
        if source_symbol not in self._symbol_to_idx:
            return False
        if target_symbol not in self._symbol_to_idx:
            return False
        
        source_idx = self._symbol_to_idx[source_symbol]
        target_idx = self._symbol_to_idx[target_symbol]
        
        if HAS_RUSTWORKX:
            return self._graph.has_edge(source_idx, target_idx)
        else:
            return self._graph.has_edge(source_idx, target_idx)
    
    def get_display_name(self, symbol_id: str) -> str:
        """Get the display name for a symbol."""
        data = self.get_symbol(symbol_id)
        if data:
            return data.get("display_name", symbol_id)
        return self._extract_display_name(symbol_id)
    
    def _extract_display_name(self, symbol_id: str) -> str:
        """Extract a human-readable name from a SCIP symbol ID."""
        if '/' in symbol_id:
            last_part = symbol_id.split('/')[-1]
            name = last_part.strip('`').rstrip('#').rstrip('().')
            if '(' in name:
                name = name.split('(')[0]
            return name
        return symbol_id.split('.')[-1] if '.' in symbol_id else symbol_id
    
    def get_dependents(self, symbol_id: str) -> List[str]:
        """Get symbols that depend on this symbol (predecessors)."""
        if symbol_id not in self._symbol_to_idx:
            return []
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            predecessor_indices = self._graph.predecessor_indices(idx)
            return [self._idx_to_symbol[i] for i in predecessor_indices if i in self._idx_to_symbol]
        else:
            predecessors = self._graph.predecessors(idx)
            return [self._idx_to_symbol[i] for i in predecessors if i in self._idx_to_symbol]
    
    def get_transitive_dependents(self, symbol_id: str, max_depth: int = 10) -> Set[str]:
        """Get all transitive dependents via BFS, stopping at external nodes."""
        if symbol_id not in self._symbol_to_idx:
            return set()
        
        visited = set()
        queue = [(symbol_id, 0)]
        
        while queue:
            current, depth = queue.pop(0)
            if current in visited or depth > max_depth:
                continue
            visited.add(current)
            
            # Stop traversal at external nodes
            symbol_data = self.get_symbol(current)
            if symbol_data and symbol_data.get("is_external", False):
                continue
            
            for dep in self.get_dependents(current):
                if dep not in visited:
                    queue.append((dep, depth + 1))
        
        visited.discard(symbol_id)
        return visited
    
    def get_dependencies(self, symbol_id: str) -> List[str]:
        """Get symbols this symbol depends on (successors)."""
        if symbol_id not in self._symbol_to_idx:
            return []
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            successor_indices = self._graph.successor_indices(idx)
            return [self._idx_to_symbol[i] for i in successor_indices if i in self._idx_to_symbol]
        else:
            successors = self._graph.successors(idx)
            return [self._idx_to_symbol[i] for i in successors if i in self._idx_to_symbol]
    
    def get_centrality(self, centrality_type: str = "in_degree") -> Dict[str, float]:
        """Get centrality metrics for all symbols."""
        result = {}
        
        if HAS_RUSTWORKX:
            if centrality_type == "in_degree":
                for idx in self._graph.node_indices():
                    symbol_id = self._idx_to_symbol.get(idx)
                    if symbol_id:
                        result[symbol_id] = float(self._graph.in_degree(idx))
            elif centrality_type == "out_degree":
                for idx in self._graph.node_indices():
                    symbol_id = self._idx_to_symbol.get(idx)
                    if symbol_id:
                        result[symbol_id] = float(self._graph.out_degree(idx))
        else:
            if centrality_type == "in_degree":
                centrality = nx.in_degree_centrality(self._graph)
            elif centrality_type == "out_degree":
                centrality = nx.out_degree_centrality(self._graph)
            else:
                centrality = nx.in_degree_centrality(self._graph)
            
            for idx, value in centrality.items():
                symbol_id = self._idx_to_symbol.get(idx)
                if symbol_id:
                    result[symbol_id] = value
        
        return result
    
    def find_hotspots(self, threshold_std: float = 1.5) -> List[str]:
        """
        Find symbols with unusually high in-degree (many dependents).
        """
        if self._hotspots_cache is not None:
            return self._hotspots_cache
        
        if self.total_nodes == 0:
            return []
        
        # Calculate in-degrees
        in_degrees: Dict[str, int] = {}
        
        if HAS_RUSTWORKX:
            for idx in self._graph.node_indices():
                symbol_id = self._idx_to_symbol.get(idx)
                if symbol_id:
                    in_degrees[symbol_id] = self._graph.in_degree(idx)
        else:
            for idx in self._graph.nodes():
                symbol_id = self._idx_to_symbol.get(idx)
                if symbol_id:
                    in_degrees[symbol_id] = self._graph.in_degree(idx)
        
        if not in_degrees:
            return []
        
        # Calculate threshold
        values = list(in_degrees.values())
        mean = sum(values) / len(values)
        variance = sum((x - mean) ** 2 for x in values) / len(values)
        std_dev = variance ** 0.5
        threshold = mean + (threshold_std * std_dev)
        
        # Find hotspots
        hotspots = [
            symbol_id for symbol_id, degree in sorted(
                in_degrees.items(), key=lambda x: -x[1]
            )
            if degree >= threshold and degree > 0
        ]
        
        self._hotspots_cache = hotspots
        return hotspots
    
    def find_circular_dependencies(self, limit: int = 50) -> List[Tuple[str, str]]:
        """Find circular dependencies in the graph."""
        if self._circular_deps_cache is not None:
            return self._circular_deps_cache[:limit]
        
        cycles = []
        
        try:
            if HAS_RUSTWORKX:
                simple_cycles = rx.simple_cycles(self._graph)
            else:
                simple_cycles = list(nx.simple_cycles(self._graph))
            
            for cycle in simple_cycles:
                if len(cycles) >= limit:
                    break
                if len(cycle) >= 2:
                    for i in range(len(cycle)):
                        src_idx = cycle[i]
                        tgt_idx = cycle[(i + 1) % len(cycle)]
                        
                        if src_idx in self._idx_to_symbol and tgt_idx in self._idx_to_symbol:
                            src = self._idx_to_symbol[src_idx]
                            tgt = self._idx_to_symbol[tgt_idx]
                            cycles.append((src, tgt))
        except Exception as e:
            print(f"[Graph] Error finding cycles: {e}", file=sys.stderr)
        
        self._circular_deps_cache = cycles
        return cycles[:limit]
    
    def iter_symbols(self) -> Iterator[Tuple[str, Dict[str, Any]]]:
        """
        Iterate over all symbols in the graph.
        
        Yields:
            Tuples of (symbol_id, symbol_data_dict)
        """
        if HAS_RUSTWORKX:
            # rustworkx stores node data directly
            for node_idx in self._graph.node_indices():
                node_data = self._graph.get_node_data(node_idx)
                if node_data and isinstance(node_data, dict):
                    symbol_id = node_data.get("symbol_id", "")
                    if symbol_id:
                        yield (symbol_id, node_data)
        else:
            # networkx: iterate nodes with data
            for symbol_id, data in self._graph.nodes(data=True):
                yield (symbol_id, data)
    
    def iter_dependencies(self) -> Iterator[Tuple[str, str, Dict[str, Any]]]:
        """
        Iterate over all dependencies (edges) in the graph.
        
        Yields:
            Tuples of (source_symbol, target_symbol, edge_data_dict)
        """
        if HAS_RUSTWORKX:
            for edge_idx in self._graph.edge_indices():
                edge_data = self._graph.get_edge_data(edge_idx)
                # Get source and target nodes
                endpoints = self._graph.get_edge_endpoints_by_index(edge_idx)
                if endpoints:
                    source_idx, target_idx = endpoints
                    source_data = self._graph.get_node_data(source_idx)
                    target_data = self._graph.get_node_data(target_idx)
                    if source_data and target_data:
                        source_id = source_data.get("symbol_id", "")
                        target_id = target_data.get("symbol_id", "")
                        if source_id and target_id:
                            yield (source_id, target_id, edge_data or {})
        else:
            # networkx: iterate edges with data
            for source, target, data in self._graph.edges(data=True):
                yield (source, target, data)
    
    def analyze_impact(self, symbol_id: str) -> TemporalImpactAnalysis:
        """
        Phase 3: Generate high-fidelity impact analysis with dependency type breakdown.
        
        Risk calculation uses weighted dependency types:
        - instantiation: 2.0x weight (breaking class breaks all instances)
        - inheritance: 3.0x weight (affects all subclasses)
        - method_call: 1.0x weight
        - call: 1.0x weight
        - reference: 0.2x weight
        
        Also considers:
        - Subclass count (breaking base class is very high risk)
        - Transitive dependents (logarithmic scaling)
        
        Args:
            symbol_id: The symbol to analyze
            
        Returns:
            TemporalImpactAnalysis with full breakdown and risk assessment
        """
        if not self.has_symbol(symbol_id):
            return TemporalImpactAnalysis(
                symbol_id=symbol_id,
                risk_level="none",
                risk_score=0.0,
                direct_dependents=0,
                transitive_dependents=0,
                explanation=f"Symbol '{symbol_id}' not found in dependency graph",
                suggestions=["Verify symbol exists before making changes"]
            )
        
        # 1. Topology Metrics
        direct_deps = self.get_dependents(symbol_id)
        transitive_deps = self.get_transitive_dependents(symbol_id)
        
        # 2. Inheritance Metrics (from dual graph if available)
        subclasses = self.get_subclasses(symbol_id)
        inheritance_depth = self.get_inheritance_depth(symbol_id)
        
        # 3. Dependency Type Breakdown
        edge_counts = self.count_edges_by_type(symbol_id)
        
        # 4. Affected files
        affected_files = self._get_affected_files(direct_deps)
        
        # 5. Weighted Risk Calculation
        risk_score = self._calculate_weighted_risk_score(
            edge_counts=edge_counts,
            subclass_count=len(subclasses),
            transitive_count=len(transitive_deps)
        )
        
        # 6. Determine Risk Level
        risk_level = self._score_to_risk_level(risk_score)
        
        # 7. Generate Explanation
        explanation = self._generate_impact_explanation(
            symbol_id=symbol_id,
            risk_level=risk_level,
            edge_counts=edge_counts,
            subclass_count=len(subclasses)
        )
        
        # 8. Generate Suggestions
        suggestions = self._generate_impact_suggestions(
            edge_counts=edge_counts,
            subclass_count=len(subclasses),
            risk_level=risk_level
        )
        
        return TemporalImpactAnalysis(
            symbol_id=symbol_id,
            risk_level=risk_level,
            risk_score=risk_score,
            direct_dependents=len(direct_deps),
            transitive_dependents=len(transitive_deps),
            affected_files=affected_files,
            explanation=explanation,
            suggestions=suggestions,
            # Phase 3: Type breakdown
            instantiation_count=edge_counts.get("instantiation", 0),
            method_call_count=edge_counts.get("method_call", 0),
            static_call_count=edge_counts.get("static_call", 0),
            inheritance_count=edge_counts.get("inheritance", 0),
            import_count=edge_counts.get("import", 0),
            call_count=edge_counts.get("call", 0),
            attribute_access_count=edge_counts.get("attribute_access", 0),
            reference_count=edge_counts.get("reference", 0),
            # Inheritance impact
            subclass_count=len(subclasses),
            inheritance_depth=inheritance_depth
        )
    
    def _calculate_weighted_risk_score(
        self,
        edge_counts: Dict[str, int],
        subclass_count: int,
        transitive_count: int
    ) -> float:
        """
        Phase 3: Calculate weighted risk score based on dependency types.
        
        Formula:
        score = Σ(count[type] * weight[type]) + subclass_penalty + transitive_penalty
        
        Then normalized to 0-1 using logarithmic scaling.
        
        Args:
            edge_counts: Count of each edge type
            subclass_count: Number of subclasses
            transitive_count: Total transitive dependents
            
        Returns:
            Risk score from 0.0 to 1.0
        """
        # Calculate weighted sum from edge types
        weighted_sum = 0.0
        
        for edge_type, count in edge_counts.items():
            weight = self.TYPE_RISK_WEIGHTS.get(edge_type, 0.2)
            weighted_sum += count * weight
        
        # Subclass penalty (breaking a base class is very bad)
        # Each subclass adds significant risk
        weighted_sum += subclass_count * 5.0
        
        # Transitive penalty (logarithmic to prevent explosion)
        if transitive_count > 0:
            weighted_sum += math.log1p(transitive_count) * 2.0
        
        # Normalize to 0-1 range using logarithmic scaling
        # Scale: 1 weighted point = 0.1, 10 = 0.5, 50 = 0.8, 100+ = 0.95
        if weighted_sum == 0:
            return 0.0
        
        normalized = math.log1p(weighted_sum) / math.log1p(100)
        
        return min(1.0, normalized)
    
    def _score_to_risk_level(self, score: float) -> str:
        """Convert a risk score to a risk level string."""
        if score >= 0.8:
            return "critical"
        elif score >= 0.6:
            return "high"
        elif score >= 0.4:
            return "medium"
        elif score >= 0.2:
            return "low"
        else:
            return "none"
    
    def _generate_impact_explanation(
        self,
        symbol_id: str,
        risk_level: str,
        edge_counts: Dict[str, int],
        subclass_count: int
    ) -> str:
        """
        Phase 3: Generate human-readable explanation of impact.
        
        Highlights the most significant risk factors.
        """
        display_name = self.get_display_name(symbol_id)
        
        parts = [f"Modifying `{display_name}` has **{risk_level.upper()}** risk."]
        
        reasons = []
        
        # Highlight most impactful dependencies
        if subclass_count > 0:
            reasons.append(f"base class for {subclass_count} subclasses")
        
        if edge_counts.get("instantiation", 0) > 0:
            reasons.append(f"instantiated in {edge_counts['instantiation']} locations")
        
        if edge_counts.get("inheritance", 0) > 0:
            reasons.append(f"{edge_counts['inheritance']} inheritance dependencies")
        
        if edge_counts.get("method_call", 0) > 0:
            reasons.append(f"{edge_counts['method_call']} method calls")
        
        if edge_counts.get("import", 0) > 0:
            reasons.append(f"imported by {edge_counts['import']} modules")
        
        if edge_counts.get("call", 0) > 0:
            reasons.append(f"{edge_counts['call']} function calls")
        
        if reasons:
            parts.append(f"It is a {', '.join(reasons)}.")
        else:
            total = sum(edge_counts.values())
            if total == 0:
                parts.append("No detected dependencies - low risk change.")
            else:
                parts.append(f"{total} total references found.")
        
        return " ".join(parts)
    
    def _generate_impact_suggestions(
        self,
        edge_counts: Dict[str, int],
        subclass_count: int,
        risk_level: str
    ) -> List[str]:
        """
        Phase 3: Generate actionable suggestions based on impact analysis.
        """
        suggestions = []
        
        if risk_level in ("critical", "high"):
            suggestions.append(
                "Consider adding deprecation warnings before removing functionality."
            )
            suggestions.append(
                "Create a migration guide for dependent code."
            )
        
        if edge_counts.get("instantiation", 0) > 5:
            suggestions.append(
                "High instantiation count - consider factory pattern for easier migration."
            )
        
        if subclass_count > 0:
            suggestions.append(
                f"Review all {subclass_count} subclasses for override compatibility."
            )
            suggestions.append(
                "Consider using abstract methods to enforce interface contracts."
            )
        
        if edge_counts.get("method_call", 0) > 10:
            suggestions.append(
                "Many method callers - add type hints and maintain backward compatibility."
            )
        
        if edge_counts.get("import", 0) > 0:
            suggestions.append(
                "If renaming, consider keeping old name as alias temporarily."
            )
        
        if not suggestions:
            suggestions.append("Low impact - standard review process should suffice.")
        
        return suggestions
    
    def count_edges_by_type(self, symbol_id: str) -> Dict[str, int]:
        """
        Count incoming edges by dependency type for a symbol.
        
        Args:
            symbol_id: The target symbol to count incoming edges for
            
        Returns:
            Dictionary mapping dependency_type -> count
        """
        counts: Dict[str, int] = defaultdict(int)
        
        if not self.has_symbol(symbol_id):
            return dict(counts)
        
        if self._use_rustworkx:
            node_idx = self._symbol_to_node.get(symbol_id)
            if node_idx is None:
                return dict(counts)
            
            # Get all incoming edges
            in_edges = self._graph.in_edges(node_idx)
            for edge_idx in in_edges:
                edge_data = self._graph.get_edge_data(edge_idx)
                if edge_data:
                    dep_type = edge_data.get("dependency_type", "reference")
                    counts[dep_type] += 1
        else:
            # networkx
            in_edges = self._graph.in_edges(symbol_id, data=True)
            for _, _, data in in_edges:
                dep_type = data.get("dependency_type", "reference")
                counts[dep_type] += 1
        
        return dict(counts)
    
    def _normalize_dependency_type(self, raw: Any) -> str:
        """Normalize dependency type to standard string."""
        if raw is None:
            return "reference"
        if isinstance(raw, str):
            return raw.lower()
        if hasattr(raw, 'value'):
            return str(raw.value).lower()
        if hasattr(raw, 'name'):
            return str(raw.name).lower()
        return str(raw).lower()
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize the graph to a dictionary for persistence."""
        nodes = []
        for symbol_id, idx in self._symbol_to_idx.items():
            if HAS_RUSTWORKX:
                node_data = dict(self._graph[idx])
            else:
                node_data = dict(self._graph.nodes[idx])
            nodes.append({
                "symbol_id": symbol_id,
                "idx": idx,
                "data": node_data
            })
        
        edges = []
        if HAS_RUSTWORKX:
            for source_idx, target_idx, edge_data in self._graph.edge_index_map().values():
                source_symbol = self._idx_to_symbol.get(source_idx, "")
                target_symbol = self._idx_to_symbol.get(target_idx, "")
                edges.append({
                    "source": source_symbol,
                    "target": target_symbol,
                    "data": dict(edge_data) if edge_data else {}
                })
        else:
            for source_idx, target_idx, edge_data in self._graph.edges(data=True):
                source_symbol = self._idx_to_symbol.get(source_idx, "")
                target_symbol = self._idx_to_symbol.get(target_idx, "")
                edges.append({
                    "source": source_symbol,
                    "target": target_symbol,
                    "data": dict(edge_data)
                })
        
        return {
            "commit_hash": self.commit_hash,
            "nodes": nodes,
            "edges": edges
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RustworkxDependencyGraph":
        """Deserialize a graph from a dictionary."""
        graph = cls(commit_hash=data.get("commit_hash", ""))
        
        for node_info in data.get("nodes", []):
            symbol_id = node_info["symbol_id"]
            node_data = node_info["data"]
            graph.add_symbol(
                symbol_id=symbol_id,
                name=node_data.get("display_name", ""),
                kind=node_data.get("kind", "unknown"),
                file_path=node_data.get("file_path", ""),
                line_number=node_data.get("line_number", 0),
                category=node_data.get("category", "unknown"),
                qualified_name=node_data.get("qualified_name", ""),
                module_path=node_data.get("module_path", ""),
                visibility=node_data.get("visibility", "public"),
                documentation=node_data.get("documentation", "")
            )
        
        for edge_info in data.get("edges", []):
            source = edge_info["source"]
            target = edge_info["target"]
            edge_data = edge_info.get("data", {})
            graph.add_dependency(
                source_symbol=source,
                target_symbol=target,
                dependency_type=edge_data.get("dependency_type", "reference"),
                source_file=edge_data.get("source_file", ""),
                source_line=edge_data.get("source_line", 0)
            )
        
        return graph
    
def create_dependency_graph(commit_hash: str = "") -> RustworkxDependencyGraph:
        """
        Factory function to create a dependency graph.
        
        Args:
            commit_hash: Optional commit hash to associate with the graph
            
        Returns:
            A new RustworkxDependencyGraph instance
        """
        return RustworkxDependencyGraph(commit_hash=commit_hash)
    
# Backward compatibility alias
NetworkXDependencyGraph = RustworkxDependencyGraph