"""
Dependency graph for symbol analysis.

Uses rustworkx (5-50x faster) with NetworkX fallback.

ARCHITECTURAL FOCUS:
This graph is designed to contain ONLY architecturally meaningful symbols:
- module, class, function, method

Filtering happens at INGESTION time in DependencyTracker, so all query
methods return clean, meaningful results without additional filtering.
"""
import sys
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


@dataclass
class CouplingMetrics:
    """Metrics about code coupling in the dependency graph."""
    total_symbols: int
    total_dependencies: int
    average_in_degree: float
    average_out_degree: float
    max_in_degree: int
    max_out_degree: int
    most_depended_on: List[Dict[str, Any]] = field(default_factory=list)
    most_dependent: List[Dict[str, Any]] = field(default_factory=list)
    hotspots: List[str] = field(default_factory=list)


@dataclass
class ImpactAnalysis:
    """Analysis of the impact of changing a symbol."""
    symbol_id: str
    display_name: str
    direct_dependents: int
    transitive_dependents: int
    affected_files: List[str]
    risk_level: str  # "critical", "high", "medium", "low", "none"
    risk_score: float  # 0.0 to 1.0
    dependents_by_type: Dict[str, int] = field(default_factory=dict)
    recommendations: List[str] = field(default_factory=list)


@dataclass
class DependencyEdge:
    """Represents a dependency between two symbols."""
    source: str
    target: str
    dependency_type: str = "reference"
    source_file: str = ""
    source_line: int = 0


class RustworkxDependencyGraph:
    """
    High-performance dependency graph using rustworkx or networkx.
    
    ARCHITECTURAL FOCUS:
    This graph contains only architecturally meaningful symbols
    (classes, functions, methods, modules). Filtering is done at
    ingestion time by DependencyTracker, so all methods return
    clean results without additional filtering.
    
    Key capabilities:
    - Fast graph algorithms (cycles, shortest path, centrality)
    - Impact analysis for symbol changes
    - Coupling metrics and hotspot detection
    - Serialization for persistence
    """
    
    def __init__(self, commit_hash: str = ""):
        self.commit_hash = commit_hash
        
        # Create the graph
        if HAS_RUSTWORKX:
            self._graph = rx.PyDiGraph()
        elif HAS_NETWORKX:
            self._graph = nx.DiGraph()
        else:
            raise ImportError("No graph library available (rustworkx or networkx)")
        
        # Symbol ID to graph index mapping
        self._symbol_to_idx: Dict[str, int] = {}
        self._idx_to_symbol: Dict[int, str] = {}
        
        # Caches (invalidated on modification)
        self._hotspots_cache: Optional[List[str]] = None
        self._circular_deps_cache: Optional[List[Tuple[str, str]]] = None
    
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
        
        node_data = {
            "symbol_id": symbol_id,
            "display_name": name or self._extract_display_name(symbol_id),
            "kind": kind,
            "category": category,
            "file_path": file_path,
            "line_number": line_number,
            "qualified_name": qualified_name,
            "module_path": module_path,
            "visibility": visibility,
            "documentation": documentation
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
        """
        Update an existing symbol's attributes.
        
        Only updates fields that are explicitly provided (not None).
        
        Args:
            symbol_id: The symbol to update
            name, kind, etc.: Fields to update (None = don't change)
            
        Returns:
            True if symbol was updated, False if symbol doesn't exist
        """
        if symbol_id not in self._symbol_to_idx:
            return False
        
        # Invalidate caches
        self._hotspots_cache = None
        self._circular_deps_cache = None
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            current_data = self._graph.get_node_data(idx)
            if current_data is None:
                return False
            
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
            
            # rustworkx node data is mutable, so changes are applied in place
        else:
            # NetworkX
            node_data = self._graph.nodes[symbol_id]
            if name is not None:
                node_data["display_name"] = name
            if kind is not None:
                node_data["kind"] = kind
            if file_path is not None:
                node_data["file_path"] = file_path
            if line_number is not None:
                node_data["line_number"] = line_number
            if category is not None:
                node_data["category"] = category
            if qualified_name is not None:
                node_data["qualified_name"] = qualified_name
            if module_path is not None:
                node_data["module_path"] = module_path
            if visibility is not None:
                node_data["visibility"] = visibility
            if documentation is not None:
                node_data["documentation"] = documentation
        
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
        
        Note: Both symbols must already exist in the graph.
        """
        if source_symbol not in self._symbol_to_idx:
            return False
        if target_symbol not in self._symbol_to_idx:
            return False
        
        # Invalidate caches
        self._hotspots_cache = None
        self._circular_deps_cache = None
        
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
        
        return True
    
    def has_symbol(self, symbol_id: str) -> bool:
        """Check if a symbol exists in the graph."""
        return symbol_id in self._symbol_to_idx
    
    def get_symbol(self, symbol_id: str) -> Optional[Dict[str, Any]]:
        """Get symbol data by ID."""
        if symbol_id not in self._symbol_to_idx:
            return None
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            return self._graph.get_node_data(idx)
        else:
            return dict(self._graph.nodes[idx])
    
    def remove_symbol(self, symbol_id: str) -> bool:
        """
        Remove a symbol (node) from the graph.
        
        Also removes all edges connected to this symbol.
        
        Args:
            symbol_id: The symbol ID to remove
            
        Returns:
            True if symbol was removed, False if it didn't exist
        """
        if symbol_id not in self._symbol_to_idx:
            return False
        
        # Invalidate caches
        self._hotspots_cache = None
        self._circular_deps_cache = None
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            # rustworkx: remove_node removes the node and all its edges
            self._graph.remove_node(idx)
        else:
            # networkx: remove_node removes the node and all its edges
            self._graph.remove_node(idx)
        
        # Update mappings
        del self._symbol_to_idx[symbol_id]
        del self._idx_to_symbol[idx]
        
        return True
    
    def remove_dependency(self, source_symbol: str, target_symbol: str) -> bool:
        """
        Remove a dependency (edge) from the graph.
        
        Args:
            source_symbol: Source symbol ID
            target_symbol: Target symbol ID
            
        Returns:
            True if edge was removed, False if it didn't exist
        """
        if source_symbol not in self._symbol_to_idx:
            return False
        if target_symbol not in self._symbol_to_idx:
            return False
        
        # Invalidate caches
        self._hotspots_cache = None
        self._circular_deps_cache = None
        
        source_idx = self._symbol_to_idx[source_symbol]
        target_idx = self._symbol_to_idx[target_symbol]
        
        if HAS_RUSTWORKX:
            # rustworkx: find and remove the edge
            try:
                # Get edge index between source and target
                edge_indices = self._graph.edge_indices_from_endpoints(source_idx, target_idx)
                if edge_indices:
                    self._graph.remove_edge(edge_indices[0])
                    return True
            except Exception:
                return False
        else:
            # networkx: remove_edge
            try:
                self._graph.remove_edge(source_idx, target_idx)
                return True
            except nx.NetworkXError:
                return False
        
        return False
    
    def has_dependency(self, source_symbol: str, target_symbol: str) -> bool:
        """
        Check if a dependency exists between two symbols.
        
        Args:
            source_symbol: Source symbol ID
            target_symbol: Target symbol ID
            
        Returns:
            True if the dependency exists
        """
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
        """Get human-friendly display name for a symbol."""
        data = self.get_symbol(symbol_id)
        if data:
            return data.get("display_name", symbol_id)
        return self._extract_display_name(symbol_id)
    
    def _extract_display_name(self, symbol_id: str) -> str:
        """Extract display name from SCIP symbol ID."""
        import re
        
        # Parameter
        param_match = re.search(r'\.\(([^)]+)\)$', symbol_id)
        if param_match:
            return param_match.group(1)
        
        # Method
        method_match = re.search(r'#([^#(]+)\(\)', symbol_id)
        if method_match:
            return method_match.group(1)
        
        # Class
        class_match = re.search(r'/`?([^`#/]+)`?#', symbol_id)
        if class_match:
            return class_match.group(1)
        
        # Function
        func_match = re.search(r'/`?([^`#/]+)`?\(\)\.?$', symbol_id)
        if func_match:
            return func_match.group(1)
        
        # Module
        module_match = re.search(r'`([^`]+)`/', symbol_id)
        if module_match:
            parts = module_match.group(1).split('.')
            return parts[-1] if parts else module_match.group(1)
        
        # Fallback
        parts = symbol_id.rstrip('().#/').split('/')
        if parts:
            return parts[-1].strip('`').split('.')[-1]
        
        return symbol_id
    
    def get_dependents(self, symbol_id: str) -> List[str]:
        """Get symbols that depend on this symbol (predecessors)."""
        if symbol_id not in self._symbol_to_idx:
            return []
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            pred_indices = self._graph.predecessor_indices(idx)
        else:
            pred_indices = list(self._graph.predecessors(idx))
        
        return [self._idx_to_symbol[i] for i in pred_indices if i in self._idx_to_symbol]
    
    def get_dependencies(self, symbol_id: str) -> List[str]:
        """Get symbols this symbol depends on (successors)."""
        if symbol_id not in self._symbol_to_idx:
            return []
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            succ_indices = list(self._graph.successor_indices(idx))
        else:
            succ_indices = list(self._graph.successors(idx))
        
        return [self._idx_to_symbol[i] for i in succ_indices if i in self._idx_to_symbol]
    
    def get_centrality(self, centrality_type: str = "in_degree") -> Dict[str, float]:
        """
        Compute centrality metrics for all nodes in the graph.
        
        Args:
            centrality_type: Type of centrality to compute:
                - "in_degree": Number of incoming edges (default)
                - "out_degree": Number of outgoing edges
                - "betweenness": Betweenness centrality
                - "pagerank": PageRank centrality
                
        Returns:
            Dictionary mapping symbol_id to centrality score
        """
        if self.total_nodes == 0:
            return {}
        
        centrality: Dict[str, float] = {}
        
        try:
            if HAS_RUSTWORKX:
                if centrality_type == "in_degree":
                    # In-degree: count of predecessors
                    for idx, symbol_id in self._idx_to_symbol.items():
                        try:
                            predecessors = self._graph.predecessor_indices(idx)
                            centrality[symbol_id] = float(len(list(predecessors)))
                        except Exception:
                            centrality[symbol_id] = 0.0
                            
                elif centrality_type == "out_degree":
                    # Out-degree: count of successors
                    for idx, symbol_id in self._idx_to_symbol.items():
                        try:
                            successors = self._graph.successor_indices(idx)
                            centrality[symbol_id] = float(len(list(successors)))
                        except Exception:
                            centrality[symbol_id] = 0.0
                            
                elif centrality_type == "betweenness":
                    try:
                        bc = rx.betweenness_centrality(self._graph)
                        for idx, score in bc.items():
                            if idx in self._idx_to_symbol:
                                centrality[self._idx_to_symbol[idx]] = score
                    except Exception:
                        return self.get_centrality("in_degree")
                        
                elif centrality_type == "pagerank":
                    try:
                        pr = rx.pagerank(self._graph)
                        for idx, score in pr.items():
                            if idx in self._idx_to_symbol:
                                centrality[self._idx_to_symbol[idx]] = score
                    except Exception:
                        return self.get_centrality("in_degree")
                else:
                    return self.get_centrality("in_degree")
                    
            elif HAS_NETWORKX:
                if centrality_type == "in_degree":
                    deg = dict(self._graph.in_degree())
                    for symbol_id in self._symbol_to_idx.keys():
                        centrality[symbol_id] = float(deg.get(symbol_id, 0))
                        
                elif centrality_type == "out_degree":
                    deg = dict(self._graph.out_degree())
                    for symbol_id in self._symbol_to_idx.keys():
                        centrality[symbol_id] = float(deg.get(symbol_id, 0))
                        
                elif centrality_type == "betweenness":
                    try:
                        bc = nx.betweenness_centrality(self._graph)
                        centrality = {k: float(v) for k, v in bc.items()}
                    except Exception:
                        return self.get_centrality("in_degree")
                        
                elif centrality_type == "pagerank":
                    try:
                        pr = nx.pagerank(self._graph)
                        centrality = {k: float(v) for k, v in pr.items()}
                    except Exception:
                        return self.get_centrality("in_degree")
                else:
                    return self.get_centrality("in_degree")
                    
        except Exception as e:
            print(f"[DependencyGraph] Error computing {centrality_type} centrality: {e}", 
                  file=sys.stderr)
            return {}
        
        return centrality
    
    def find_hotspots(self, threshold_std: float = 1.5) -> List[str]:
        """
        Find hotspots (symbols with high in-degree).
        
        Since the graph only contains architectural symbols,
        this returns meaningful hotspots like central classes/services.
        """
        if self._hotspots_cache is not None:
            return self._hotspots_cache
        
        if self.total_nodes == 0:
            return []
        
        # Calculate in-degrees
        in_degrees: Dict[str, int] = {}
        for symbol_id in self._symbol_to_idx:
            in_degrees[symbol_id] = len(self.get_dependents(symbol_id))
        
        if not in_degrees:
            return []
        
        # Calculate threshold
        values = list(in_degrees.values())
        mean = sum(values) / len(values)
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        std = variance ** 0.5
        threshold = mean + (threshold_std * std)
        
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
        """
        Find circular dependencies in the graph.
        
        Returns pairs of (source, target) that form cycles.
        """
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
    
    def analyze_impact(self, symbol_id: str) -> ImpactAnalysis:
        """
        Analyze the impact of modifying a symbol.
        
        Since the graph only contains architectural symbols,
        this gives accurate impact for classes, functions, methods.
        """
        if symbol_id not in self._symbol_to_idx:
            return ImpactAnalysis(
                symbol_id=symbol_id,
                display_name=self._extract_display_name(symbol_id),
                direct_dependents=0,
                transitive_dependents=0,
                affected_files=[],
                risk_level="none",
                risk_score=0.0
            )
        
        display_name = self.get_display_name(symbol_id)
        direct = self.get_dependents(symbol_id)
        
        # Get transitive dependents using BFS
        visited: Set[str] = set()
        queue = list(direct)
        
        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)
            queue.extend(self.get_dependents(current))
        
        transitive = visited
        
        # Get affected files
        affected_files: Set[str] = set()
        for dep in transitive | set(direct):
            data = self.get_symbol(dep)
            if data and data.get("file_path"):
                affected_files.add(data["file_path"])
        
        # Calculate risk
        total_dependents = len(transitive)
        if total_dependents > 20:
            risk_level = "critical"
            risk_score = 1.0
        elif total_dependents > 10:
            risk_level = "high"
            risk_score = 0.8
        elif total_dependents > 5:
            risk_level = "medium"
            risk_score = 0.5
        elif total_dependents > 0:
            risk_level = "low"
            risk_score = 0.3
        else:
            risk_level = "none"
            risk_score = 0.0
        
        return ImpactAnalysis(
            symbol_id=symbol_id,
            display_name=display_name,
            direct_dependents=len(direct),
            transitive_dependents=len(transitive),
            affected_files=list(affected_files),
            risk_level=risk_level,
            risk_score=risk_score
        )
    
    def get_coupling_metrics(self) -> CouplingMetrics:
        """
        Calculate coupling metrics for the graph.
        
        Since the graph only contains architectural symbols,
        these metrics reflect actual system architecture.
        """
        if self.total_nodes == 0:
            return CouplingMetrics(
                total_symbols=0,
                total_dependencies=0,
                average_in_degree=0.0,
                average_out_degree=0.0,
                max_in_degree=0,
                max_out_degree=0,
                most_depended_on=[],
                most_dependent=[],
                hotspots=[]
            )
        
        # Calculate degrees
        in_degrees: Dict[str, int] = {}
        out_degrees: Dict[str, int] = {}
        
        for symbol_id in self._symbol_to_idx:
            in_degrees[symbol_id] = len(self.get_dependents(symbol_id))
            out_degrees[symbol_id] = len(self.get_dependencies(symbol_id))
        
        in_values = list(in_degrees.values())
        out_values = list(out_degrees.values())
        
        avg_in = sum(in_values) / len(in_values) if in_values else 0
        avg_out = sum(out_values) / len(out_values) if out_values else 0
        max_in = max(in_values) if in_values else 0
        max_out = max(out_values) if out_values else 0
        
        # Most depended on (highest in-degree)
        sorted_by_in = sorted(in_degrees.items(), key=lambda x: -x[1])
        most_depended_on = []
        for symbol_id, count in sorted_by_in[:10]:
            if count > 0:
                data = self.get_symbol(symbol_id) or {}
                most_depended_on.append({
                    "symbol": symbol_id,
                    "display_name": data.get("display_name", self._extract_display_name(symbol_id)),
                    "dependents": count,
                    "category": data.get("category", "unknown"),
                    "file_path": data.get("file_path", "")
                })
        
        # Most dependent (highest out-degree)
        sorted_by_out = sorted(out_degrees.items(), key=lambda x: -x[1])
        most_dependent = []
        for symbol_id, count in sorted_by_out[:10]:
            if count > 0:
                data = self.get_symbol(symbol_id) or {}
                most_dependent.append({
                    "symbol": symbol_id,
                    "display_name": data.get("display_name", self._extract_display_name(symbol_id)),
                    "dependencies": count,
                    "category": data.get("category", "unknown"),
                    "file_path": data.get("file_path", "")
                })
        
        # Hotspots
        hotspots = self.find_hotspots(threshold_std=1.5)
        
        return CouplingMetrics(
            total_symbols=self.total_nodes,
            total_dependencies=self.total_edges,
            average_in_degree=avg_in,
            average_out_degree=avg_out,
            max_in_degree=max_in,
            max_out_degree=max_out,
            most_depended_on=most_depended_on,
            most_dependent=most_dependent,
            hotspots=hotspots
        )
        
    def get_dependency_insights(self) -> Dict[str, Any]:
        """
        Get high-level insights about the dependency structure.
        
        Since the graph only contains architectural symbols
        (classes, functions, methods, modules), all insights
        are meaningful without additional filtering.
        
        Returns:
            Dict with dependency insights for LLM context
        """
        total_edges = self.total_edges
        total_nodes = self.total_nodes
        
        if total_nodes == 0:
            return {
                'total_dependencies': 0,
                'cross_module_dependencies': 0,
                'average_deps_per_symbol': 0.0,
                'high_fan_out_symbols': [],
                'high_fan_in_symbols': []
            }
        
        # Count cross-module dependencies
        cross_module = 0
        
        for source, target, attrs in self.iter_dependencies():
            source_data = self.get_symbol(source)
            target_data = self.get_symbol(target)
            
            if source_data and target_data:
                source_file = source_data.get('file_path', '')
                target_file = target_data.get('file_path', '')
                
                if source_file and target_file and source_file != target_file:
                    cross_module += 1
        
        # Find high fan-out (symbols that depend on many others)
        fan_out: List[Tuple[str, int]] = []
        for symbol_id, _ in self.iter_symbols():
            deps = self.get_dependencies(symbol_id)
            if len(deps) > 5:
                fan_out.append((symbol_id, len(deps)))
        fan_out.sort(key=lambda x: x[1], reverse=True)
        
        # Find high fan-in (symbols that many others depend on)
        fan_in: List[Tuple[str, int]] = []
        for symbol_id, _ in self.iter_symbols():
            dependents = self.get_dependents(symbol_id)
            if len(dependents) > 5:
                fan_in.append((symbol_id, len(dependents)))
        fan_in.sort(key=lambda x: x[1], reverse=True)
        
        return {
            'total_dependencies': total_edges,
            'cross_module_dependencies': cross_module,
            'average_deps_per_symbol': total_edges / total_nodes if total_nodes > 0 else 0,
            'cross_module_ratio': cross_module / total_edges if total_edges > 0 else 0,
            'high_fan_out_symbols': [
                {'symbol': s, 'display_name': self.get_display_name(s), 'count': c}
                for s, c in fan_out[:10]
            ],
            'high_fan_in_symbols': [
                {'symbol': s, 'display_name': self.get_display_name(s), 'count': c}
                for s, c in fan_in[:10]
            ]
        }
    
    def iter_symbols(self) -> Iterator[Tuple[str, Dict[str, Any]]]:
        """Iterate over all symbols in the graph."""
        for symbol_id, idx in self._symbol_to_idx.items():
            if HAS_RUSTWORKX:
                data = self._graph.get_node_data(idx)
            else:
                data = dict(self._graph.nodes[idx])
            yield symbol_id, data or {}
    
    def iter_dependencies(self) -> Iterator[Tuple[str, str, Dict[str, Any]]]:
        """Iterate over all dependencies in the graph."""
        if HAS_RUSTWORKX:
            for edge in self._graph.edge_list():
                src_idx, tgt_idx = edge
                if src_idx in self._idx_to_symbol and tgt_idx in self._idx_to_symbol:
                    edge_data = self._graph.get_edge_data(src_idx, tgt_idx)
                    yield (
                        self._idx_to_symbol[src_idx],
                        self._idx_to_symbol[tgt_idx],
                        edge_data or {}
                    )
        else:
            for src_idx, tgt_idx, data in self._graph.edges(data=True):
                if src_idx in self._idx_to_symbol and tgt_idx in self._idx_to_symbol:
                    yield (
                        self._idx_to_symbol[src_idx],
                        self._idx_to_symbol[tgt_idx],
                        dict(data)
                    )
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize graph to dictionary."""
        nodes = []
        for symbol_id, data in self.iter_symbols():
            node_dict = {
                "id": symbol_id,
                "symbol_id": symbol_id,
                "display_name": data.get("display_name", ""),
                "category": data.get("category", "unknown"),
                "kind": data.get("kind", "unknown"),
                "file_path": data.get("file_path", ""),
                "line_number": data.get("line_number", 0),
                "qualified_name": data.get("qualified_name", ""),
                "module_path": data.get("module_path", ""),
                "visibility": data.get("visibility", "public"),
                "documentation": data.get("documentation", "")
            }
            nodes.append(node_dict)
        
        edges = []
        for source, target, data in self.iter_dependencies():
            edge_dict = {
                "source": source,
                "target": target,
                "dependency_type": data.get("dependency_type", "reference"),
                "source_file": data.get("source_file", ""),
                "source_line": data.get("source_line", 0)
            }
            edges.append(edge_dict)
        
        return {
            "commit_hash": self.commit_hash,
            "nodes": nodes,
            "edges": edges,
            "total_nodes": len(nodes),
            "total_edges": len(edges)
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RustworkxDependencyGraph":
        """Deserialize graph from dictionary."""
        graph = cls(commit_hash=data.get("commit_hash", ""))
        
        for node in data.get("nodes", []):
            graph.add_symbol(
                symbol_id=node.get("symbol_id", node.get("id", "")),
                name=node.get("display_name", ""),
                kind=node.get("kind", "unknown"),
                category=node.get("category", "unknown"),
                file_path=node.get("file_path", ""),
                line_number=node.get("line_number", 0),
                qualified_name=node.get("qualified_name", ""),
                module_path=node.get("module_path", ""),
                visibility=node.get("visibility", "public"),
                documentation=node.get("documentation", "")
            )
        
        for edge in data.get("edges", []):
            graph.add_dependency(
                source_symbol=edge.get("source", ""),
                target_symbol=edge.get("target", ""),
                dependency_type=edge.get("dependency_type", "reference"),
                source_file=edge.get("source_file", ""),
                source_line=edge.get("source_line", 0)
            )
        
        return graph
    
    def to_dependency_graph(self) -> "DependencyGraph":
        """Convert to legacy DependencyGraph type for backward compatibility."""
        from models.temporal_schemas import DependencyGraph as LegacyGraph, DependencyEdge as LegacyEdge, SymbolSnapshot
        
        nodes: Dict[str, SymbolSnapshot] = {}
        edges: List[LegacyEdge] = []
        
        for symbol_id, data in self.iter_symbols():
            nodes[symbol_id] = SymbolSnapshot(
                symbol_id=symbol_id,
                name=data.get("display_name", ""),
                qualified_name=data.get("qualified_name", ""),
                kind=data.get("kind", "unknown"),
                file_path=data.get("file_path", ""),
                line_number=data.get("line_number", 0),
                signature="",
                documentation=data.get("documentation", ""),
                visibility=data.get("visibility", "public"),
                commit_hash=self.commit_hash,
                timestamp=None
            )
        
        for source, target, data in self.iter_dependencies():
            edges.append(LegacyEdge(
                source_symbol=source,
                target_symbol=target,
                dependency_type=data.get("dependency_type", "reference"),
                file_path=data.get("source_file", ""),
                line_number=data.get("source_line", 0)
            ))
        
        return LegacyGraph(
            commit_hash=self.commit_hash,
            edges=edges,
            nodes=nodes,
            hotspots=[self.get_display_name(h) for h in self.find_hotspots()],
            circular_deps=self.find_circular_dependencies()
        )


# ==================== Backward Compatibility Alias ====================
NetworkXDependencyGraph = RustworkxDependencyGraph


# ==================== Factory Function ====================

def create_dependency_graph(
    commit_hash: str = "",
    from_dict: Optional[Dict[str, Any]] = None
) -> RustworkxDependencyGraph:
    """Factory function to create a dependency graph."""
    if from_dict:
        return RustworkxDependencyGraph.from_dict(from_dict)
    return RustworkxDependencyGraph(commit_hash)