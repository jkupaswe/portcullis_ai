"""
Dependency graph for symbol analysis.

Uses rustworkx (5-50x faster) with NetworkX fallback.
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


@dataclass
class ImpactAnalysis:
    """Result of impact analysis for a symbol."""
    symbol_id: str
    display_name: str
    risk_level: str  # "critical", "high", "medium", "low", "none"
    risk_score: float  # 0.0 to 1.0
    direct_dependents: List[str]
    transitive_dependents: List[str]
    total_affected: int
    affected_files: List[str]


@dataclass
class CouplingMetrics:
    """Coupling metrics for the dependency graph."""
    total_symbols: int
    total_dependencies: int
    average_in_degree: float
    average_out_degree: float
    max_in_degree: int = 0
    max_out_degree: int = 0
    hotspot_count: int = 0
    circular_dependency_count: int = 0
    circular_dependencies: int = 0
    most_depended_on: List[Dict[str, Any]] = field(default_factory=list)
    most_dependent: List[Dict[str, Any]] = field(default_factory=list)
    hotspots: List[str] = field(default_factory=list)


@dataclass
class DependencyEdge:
    """A dependency relationship between symbols with resolved names."""
    source_symbol: str
    target_symbol: str
    dependency_type: str
    first_seen: str
    last_seen: str
    is_active: bool = True
    strength: float = 1.0
    source_file: str = ""
    source_range: Tuple[int, int] = (0, 0)
    target_display_name: str = ""
    target_qualified_name: str = ""
    target_category: str = ""
    source_display_name: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_symbol": self.source_symbol,
            "target_symbol": self.target_symbol,
            "dependency_type": self.dependency_type,
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
            "is_active": self.is_active,
            "strength": self.strength,
            "source_file": self.source_file,
            "source_range": list(self.source_range),
            "target_display_name": self.target_display_name,
            "target_qualified_name": self.target_qualified_name,
            "target_category": self.target_category,
            "source_display_name": self.source_display_name,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DependencyEdge":
        source_range = data.get("source_range", [0, 0])
        if isinstance(source_range, list):
            source_range = tuple(source_range)
        return cls(
            source_symbol=data.get("source_symbol", ""),
            target_symbol=data.get("target_symbol", ""),
            dependency_type=data.get("dependency_type", "unknown"),
            first_seen=data.get("first_seen", ""),
            last_seen=data.get("last_seen", ""),
            is_active=data.get("is_active", True),
            strength=data.get("strength", 1.0),
            source_file=data.get("source_file", ""),
            source_range=source_range,
            target_display_name=data.get("target_display_name", ""),
            target_qualified_name=data.get("target_qualified_name", ""),
            target_category=data.get("target_category", ""),
            source_display_name=data.get("source_display_name", ""),
        )

    def to_llm_description(self) -> str:
        source = self.source_display_name or self.source_symbol
        target = self.target_display_name or self.target_symbol
        return f"{source} --[{self.dependency_type}]--> {target}"


class RustworkxDependencyGraph:
    """
    Rustworkx-based dependency graph with human-friendly symbol names.
    
    Uses rustworkx (Rust-based graph library) for 5-50x performance improvement
    over NetworkX, especially for large graphs with 10k+ nodes.
    """
    
    def __init__(self, commit_hash: str = ""):
        if not HAS_RUSTWORKX:
            raise ImportError(
                "rustworkx is required. Install with: pip install rustworkx"
            )
        
        self.commit_hash = commit_hash
        self._graph: rx.PyDiGraph = rx.PyDiGraph()
        
        # Bidirectional mapping: symbol_id <-> node_index
        self._symbol_to_idx: Dict[str, int] = {}
        self._idx_to_symbol: Dict[int, str] = {}
        
        # Caches
        self._hotspots_cache: Optional[List[str]] = None
        self._circular_deps_cache: Optional[List[Tuple[str, str]]] = None
        
        # Symbol resolution cache
        self._resolved_names: Dict[str, Dict[str, Any]] = {}
    
    # ==================== Helper Methods ====================
    
    def _extract_display_name(self, symbol_id: str) -> str:
        """Extract a human-friendly display name from a SCIP symbol ID."""
        if not symbol_id:
            return ""
        
        if symbol_id.startswith("local "):
            return symbol_id
        
        parts = symbol_id.split("/")
        if not parts:
            return symbol_id
        
        last_part = parts[-1]
        
        if last_part.startswith("(") and last_part.endswith(")"):
            return last_part[1:-1]
        
        last_part = last_part.rstrip("().#:")
        last_part = last_part.strip("`")
        
        if "#" in last_part:
            method_part = last_part.split("#")[-1]
            return method_part.rstrip("().")
        
        return last_part or symbol_id
    
    def get_display_name(self, symbol_id: str) -> str:
        """Get the human-friendly display name for a symbol."""
        if symbol_id in self._resolved_names:
            return self._resolved_names[symbol_id].get("display_name", symbol_id)
        
        if symbol_id in self._symbol_to_idx:
            idx = self._symbol_to_idx[symbol_id]
            data = self._graph.get_node_data(idx)
            if data:
                return data.get("display_name", self._extract_display_name(symbol_id))
        
        return self._extract_display_name(symbol_id)
    
    def get_symbol_info(self, symbol_id: str) -> Optional[Dict[str, Any]]:
        """Get symbol info - alias for get_symbol for compatibility."""
        return self.get_symbol(symbol_id)
    
    # ==================== Node Management ====================
    
    def add_symbol(
        self,
        symbol_id: str,
        name: str = "",
        kind: str = "unknown",
        file_path: str = "",
        line_number: int = 0,
        qualified_name: str = "",
        category: str = "unknown",
        module_path: str = "",
        visibility: str = "public",
        documentation: str = ""
    ):
        """Add a symbol node to the graph with resolved name info."""
        if symbol_id in self._symbol_to_idx:
            # Update existing node
            idx = self._symbol_to_idx[symbol_id]
            node_data = self._graph.get_node_data(idx)
            if node_data:
                node_data.update({
                    "display_name": name or node_data.get("display_name", self._extract_display_name(symbol_id)),
                    "kind": kind or node_data.get("kind", "unknown"),
                    "file_path": file_path or node_data.get("file_path", ""),
                    "line_number": line_number or node_data.get("line_number", 0),
                    "qualified_name": qualified_name or node_data.get("qualified_name", name),
                    "category": category or node_data.get("category", "unknown"),
                    "module_path": module_path or node_data.get("module_path", ""),
                    "visibility": visibility or node_data.get("visibility", "public"),
                    "documentation": documentation or node_data.get("documentation", ""),
                })
            return
        
        node_data = {
            "symbol_id": symbol_id,
            "display_name": name or self._extract_display_name(symbol_id),
            "kind": kind,
            "file_path": file_path,
            "line_number": line_number,
            "qualified_name": qualified_name or name,
            "category": category,
            "module_path": module_path,
            "visibility": visibility,
            "documentation": documentation
        }
        
        idx = self._graph.add_node(node_data)
        
        self._symbol_to_idx[symbol_id] = idx
        self._idx_to_symbol[idx] = symbol_id
        
        self._resolved_names[symbol_id] = {
            "display_name": node_data["display_name"],
            "kind": kind,
            "qualified_name": qualified_name or name,
            "category": category
        }
        
        self._hotspots_cache = None
    
    def add_symbol_from_snapshot(self, snapshot):
        """Add a symbol from a SymbolSnapshot object."""
        self.add_symbol(
            symbol_id=snapshot.symbol_id,
            name=snapshot.name,
            kind=snapshot.kind,
            file_path=snapshot.file_path,
            line_number=snapshot.line_number,
            qualified_name=snapshot.qualified_name,
            visibility=snapshot.visibility,
            documentation=snapshot.documentation
        )
    
    def has_symbol(self, symbol_id: str) -> bool:
        """Check if a symbol exists in the graph."""
        return symbol_id in self._symbol_to_idx
    
    def get_symbol(self, symbol_id: str) -> Optional[Dict[str, Any]]:
        """Get symbol data by ID."""
        if symbol_id not in self._symbol_to_idx:
            return None
        idx = self._symbol_to_idx[symbol_id]
        data = self._graph.get_node_data(idx)
        return dict(data) if data else None
    
    def remove_symbol(self, symbol_id: str) -> bool:
        """Remove a symbol from the graph."""
        if symbol_id not in self._symbol_to_idx:
            return False
        
        idx = self._symbol_to_idx[symbol_id]
        self._graph.remove_node(idx)
        
        del self._symbol_to_idx[symbol_id]
        del self._idx_to_symbol[idx]
        self._resolved_names.pop(symbol_id, None)
        
        self._hotspots_cache = None
        self._circular_deps_cache = None
        return True
    
    def iter_symbols(self) -> Iterator[Tuple[str, Dict[str, Any]]]:
        """Iterate over all symbols with their data."""
        for idx in self._graph.node_indices():
            if idx in self._idx_to_symbol:
                symbol_id = self._idx_to_symbol[idx]
                data = self._graph.get_node_data(idx)
                yield symbol_id, dict(data) if data else {}
                
    def remove_dependency(self, source: str, target: str) -> bool:
        """Remove a dependency edge between two symbols."""
        if source not in self._symbol_to_idx or target not in self._symbol_to_idx:
            return False
        
        source_idx = self._symbol_to_idx[source]
        target_idx = self._symbol_to_idx[target]
        
        # Find and remove the edge
        try:
            # Get all edge indices between source and target
            edge_indices_to_remove = []
            for edge_idx in self._graph.edge_indices():
                endpoints = self._graph.get_edge_endpoints_by_index(edge_idx)
                if endpoints and endpoints[0] == source_idx and endpoints[1] == target_idx:
                    edge_indices_to_remove.append(edge_idx)
            
            # Remove edges in reverse order to avoid index shifting issues
            for edge_idx in sorted(edge_indices_to_remove, reverse=True):
                self._graph.remove_edge(edge_idx)
            
            # Invalidate caches
            self._hotspots_cache = None
            self._circular_deps_cache = None
            
            return len(edge_indices_to_remove) > 0
        except Exception:
            return False
    
    # ==================== Edge Management ====================
    
    def add_dependency(
        self,
        source_symbol: str,
        target_symbol: str,
        dependency_type: str = "call",
        first_seen: str = "",
        last_seen: str = "",
        strength: float = 1.0,
        source_file: str = "",
        source_line: int = 0,
        target_display_name: str = "",
        target_qualified_name: str = "",
        target_category: str = ""
    ):
        """Add a dependency edge with resolved names."""
        if source_symbol not in self._symbol_to_idx:
            self.add_symbol(source_symbol, name=source_symbol)
        
        if target_symbol not in self._symbol_to_idx:
            self.add_symbol(
                target_symbol,
                name=target_display_name or self._extract_display_name(target_symbol),
                qualified_name=target_qualified_name,
                category=target_category
            )
        
        if target_display_name:
            self._graph.get_node_data(self._symbol_to_idx[target_symbol])["display_name"] = target_display_name
            self._resolved_names[target_symbol] = {
                "display_name": target_display_name,
                "qualified_name": target_qualified_name or target_display_name,
                "category": target_category
            }
        
        source_idx = self._symbol_to_idx[source_symbol]
        target_idx = self._symbol_to_idx[target_symbol]
        
        if self._graph.has_edge(source_idx, target_idx):
            return
        
        edge_data = {
            "dependency_type": dependency_type,
            "type": dependency_type,
            "first_seen": first_seen,
            "last_seen": last_seen,
            "strength": strength,
            "source_file": source_file,
            "source_line": source_line,
            "target_display_name": target_display_name,
            "target_qualified_name": target_qualified_name,
            "target_category": target_category,
            "is_active": True
        }
        
        self._graph.add_edge(source_idx, target_idx, edge_data)
        
        self._hotspots_cache = None
        self._circular_deps_cache = None
    
    def has_dependency(self, source: str, target: str) -> bool:
        """Check if a dependency exists between two symbols."""
        if source not in self._symbol_to_idx or target not in self._symbol_to_idx:
            return False
        source_idx = self._symbol_to_idx[source]
        target_idx = self._symbol_to_idx[target]
        return self._graph.has_edge(source_idx, target_idx)
    
    def get_dependency(self, source: str, target: str) -> Optional[Dict[str, Any]]:
        """Get dependency data between two symbols."""
        if source not in self._symbol_to_idx or target not in self._symbol_to_idx:
            return None
        source_idx = self._symbol_to_idx[source]
        target_idx = self._symbol_to_idx[target]
        if not self._graph.has_edge(source_idx, target_idx):
            return None
        edge_data = self._graph.get_edge_data(source_idx, target_idx)
        return dict(edge_data) if edge_data else {}
    
    def iter_dependencies(self) -> Iterator[Tuple[str, str, Dict[str, Any]]]:
        """Iterate over all dependencies with their data."""
        for edge_idx in self._graph.edge_indices():
            endpoints = self._graph.get_edge_endpoints_by_index(edge_idx)
            if endpoints:
                source_idx, target_idx = endpoints
                if source_idx in self._idx_to_symbol and target_idx in self._idx_to_symbol:
                    source = self._idx_to_symbol[source_idx]
                    target = self._idx_to_symbol[target_idx]
                    data = self._graph.get_edge_data_by_index(edge_idx)
                    yield source, target, dict(data) if data else {}
    
    # ==================== Dependency Query Methods ====================
    
    def get_dependencies(self, symbol_id: str) -> List[str]:
        """Get list of symbols that this symbol depends on."""
        if symbol_id not in self._symbol_to_idx:
            return []
        idx = self._symbol_to_idx[symbol_id]
        successors = self._graph.successor_indices(idx)
        return [self._idx_to_symbol[s] for s in successors if s in self._idx_to_symbol]
    
    def get_dependents(self, symbol_id: str) -> List[str]:
        """Get list of symbols that depend on this symbol."""
        if symbol_id not in self._symbol_to_idx:
            return []
        idx = self._symbol_to_idx[symbol_id]
        predecessors = self._graph.predecessor_indices(idx)
        return [self._idx_to_symbol[p] for p in predecessors if p in self._idx_to_symbol]
    
    def get_dependencies_for_symbol(self, symbol_id: str) -> List[Dict[str, Any]]:
        """Get detailed dependency info for a symbol."""
        if symbol_id not in self._symbol_to_idx:
            return []
        
        idx = self._symbol_to_idx[symbol_id]
        deps = []
        
        for target_idx in self._graph.successor_indices(idx):
            if target_idx not in self._idx_to_symbol:
                continue
            target_id = self._idx_to_symbol[target_idx]
            edge_data = self._graph.get_edge_data(idx, target_idx)
            deps.append({
                "target": target_id,
                "target_display_name": self.get_display_name(target_id),
                **(dict(edge_data) if edge_data else {})
            })
        
        return deps
    
    def get_dependents_for_symbol(self, symbol_id: str) -> List[Dict[str, Any]]:
        """Get detailed dependent info for a symbol."""
        if symbol_id not in self._symbol_to_idx:
            return []
        
        idx = self._symbol_to_idx[symbol_id]
        deps = []
        
        for source_idx in self._graph.predecessor_indices(idx):
            if source_idx not in self._idx_to_symbol:
                continue
            source_id = self._idx_to_symbol[source_idx]
            edge_data = self._graph.get_edge_data(source_idx, idx)
            deps.append({
                "source": source_id,
                "source_display_name": self.get_display_name(source_id),
                **(dict(edge_data) if edge_data else {})
            })
        
        return deps
    
    # ==================== Path Finding ====================
    
    def find_path(self, source: str, target: str) -> Optional[List[str]]:
        """Find a path from source to target."""
        if source not in self._symbol_to_idx or target not in self._symbol_to_idx:
            return None
        
        source_idx = self._symbol_to_idx[source]
        target_idx = self._symbol_to_idx[target]
        
        try:
            # Use BFS to find shortest path
            paths = rx.digraph_dijkstra_shortest_paths(
                self._graph, source_idx, target=target_idx
            )
            if target_idx in paths:
                path_indices = paths[target_idx]
                return [self._idx_to_symbol[idx] for idx in path_indices if idx in self._idx_to_symbol]
        except Exception:
            pass
        
        return None
    
    def get_dependency_chain(self, source: str, target: str) -> Optional[List[str]]:
        """Alias for find_path for backward compatibility."""
        return self.find_path(source, target)
    
    # ==================== Properties ====================
    
    @property
    def total_nodes(self) -> int:
        return self._graph.num_nodes()
    
    @property
    def total_edges(self) -> int:
        return self._graph.num_edges()
    
    # ==================== Analysis Methods ====================
    
    def get_transitive_dependencies(
        self, 
        symbol_id: str,
        max_depth: Optional[int] = None
    ) -> Set[str]:
        """Get all transitive dependencies of a symbol."""
        if symbol_id not in self._symbol_to_idx:
            return set()
        
        idx = self._symbol_to_idx[symbol_id]
        
        visited = set()
        to_visit = [(idx, 0)]
        
        while to_visit:
            current, depth = to_visit.pop(0)
            if current in visited:
                continue
            if max_depth is not None and depth > max_depth:
                continue
            visited.add(current)
            for successor in self._graph.successor_indices(current):
                if successor not in visited:
                    to_visit.append((successor, depth + 1))
        
        visited.discard(idx)
        return {self._idx_to_symbol[v] for v in visited if v in self._idx_to_symbol}
    
    def get_transitive_dependents(
        self,
        symbol_id: str,
        max_depth: Optional[int] = None
    ) -> Set[str]:
        """Get all symbols that transitively depend on this symbol."""
        if symbol_id not in self._symbol_to_idx:
            return set()
        
        idx = self._symbol_to_idx[symbol_id]
        
        visited = set()
        to_visit = [(idx, 0)]
        
        while to_visit:
            current, depth = to_visit.pop(0)
            if current in visited:
                continue
            if max_depth is not None and depth > max_depth:
                continue
            visited.add(current)
            for predecessor in self._graph.predecessor_indices(current):
                if predecessor not in visited:
                    to_visit.append((predecessor, depth + 1))
        
        visited.discard(idx)
        return {self._idx_to_symbol[v] for v in visited if v in self._idx_to_symbol}
    
    def analyze_impact(self, symbol_id: str) -> ImpactAnalysis:
        """Analyze the impact of changing a symbol."""
        display_name = self.get_display_name(symbol_id)
        
        if symbol_id not in self._symbol_to_idx:
            return ImpactAnalysis(
                symbol_id=symbol_id,
                display_name=display_name,
                risk_level="none",
                risk_score=0.0,
                direct_dependents=[],
                transitive_dependents=[],
                total_affected=0,
                affected_files=[]
            )
        
        direct = self.get_dependents(symbol_id)
        direct_names = [self.get_display_name(d) for d in direct]
        
        transitive = self.get_transitive_dependents(symbol_id)
        transitive_only = transitive - set(direct)
        transitive_names = [self.get_display_name(t) for t in transitive_only]
        
        affected_files = set()
        for dep in direct:
            sym = self.get_symbol(dep)
            if sym and sym.get("file_path"):
                affected_files.add(sym["file_path"])
        
        total = len(transitive)
        if total == 0:
            risk_level, risk_score = "none", 0.0
        elif total <= 2:
            risk_level, risk_score = "low", 0.2
        elif total <= 5:
            risk_level, risk_score = "medium", 0.5
        elif total <= 10:
            risk_level, risk_score = "high", 0.75
        else:
            risk_level, risk_score = "critical", 1.0
        
        return ImpactAnalysis(
            symbol_id=symbol_id,
            display_name=display_name,
            risk_level=risk_level,
            risk_score=risk_score,
            direct_dependents=direct_names,
            transitive_dependents=transitive_names,
            total_affected=total,
            affected_files=list(affected_files)
        )
    
    # ==================== Graph Metrics ====================
    
    def find_hotspots(self, threshold_std: float = 2.0) -> List[str]:
        """Find hotspots - symbols with unusually high in-degree."""
        if self._hotspots_cache is not None:
            return self._hotspots_cache
        
        if self.total_nodes == 0:
            return []
        
        # Calculate in-degrees
        in_degrees = {}
        for idx in self._graph.node_indices():
            if idx in self._idx_to_symbol:
                in_degrees[idx] = len(list(self._graph.predecessor_indices(idx)))
        
        if not in_degrees:
            return []
        
        values = list(in_degrees.values())
        if len(values) < 2:
            return []
        
        mean = sum(values) / len(values)
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        std = variance ** 0.5
        threshold = mean + threshold_std * std
        
        hotspots = [
            self._idx_to_symbol[idx] for idx, degree in in_degrees.items()
            if degree > threshold and idx in self._idx_to_symbol
        ]
        
        hotspots.sort(key=lambda n: in_degrees.get(self._symbol_to_idx.get(n, -1), 0), reverse=True)
        self._hotspots_cache = hotspots
        return hotspots
    
    def find_circular_dependencies(self, limit: int = 50) -> List[Tuple[str, str]]:
        """Find circular dependencies in the graph."""
        if self._circular_deps_cache is not None:
            return self._circular_deps_cache
        
        circular = []
        try:
            # Use rustworkx's cycle detection
            cycles = rx.digraph_find_cycle(self._graph)
            if cycles:
                seen = set()
                for edge in cycles[:limit]:
                    if len(edge) >= 2:
                        source_idx, target_idx = edge[0], edge[1]
                        if source_idx in self._idx_to_symbol and target_idx in self._idx_to_symbol:
                            pair = (self._idx_to_symbol[source_idx], self._idx_to_symbol[target_idx])
                            if pair not in seen:
                                circular.append(pair)
                                seen.add(pair)
        except Exception:
            pass
        
        self._circular_deps_cache = circular
        return circular
    
    def get_coupling_metrics(self) -> CouplingMetrics:
        """Calculate coupling metrics for the graph."""
        if self.total_nodes == 0:
            return CouplingMetrics(
                total_symbols=0,
                total_dependencies=0,
                average_in_degree=0.0,
                average_out_degree=0.0,
                max_in_degree=0,
                max_out_degree=0,
                hotspot_count=0,
                circular_dependency_count=0,
                circular_dependencies=0,
                most_depended_on=[],
                most_dependent=[],
                hotspots=[]
            )
        
        in_degrees = {}
        out_degrees = {}
        
        for idx in self._graph.node_indices():
            if idx in self._idx_to_symbol:
                in_degrees[idx] = len(list(self._graph.predecessor_indices(idx)))
                out_degrees[idx] = len(list(self._graph.successor_indices(idx)))
        
        in_values = list(in_degrees.values())
        out_values = list(out_degrees.values())
        
        sorted_by_in = sorted(in_degrees.items(), key=lambda x: x[1], reverse=True)
        most_depended_on = [
            {
                "symbol": self._idx_to_symbol[idx],
                "dependents": count,
                "display_name": self.get_display_name(self._idx_to_symbol[idx])
            }
            for idx, count in sorted_by_in[:10] if count > 0 and idx in self._idx_to_symbol
        ]
        
        sorted_by_out = sorted(out_degrees.items(), key=lambda x: x[1], reverse=True)
        most_dependent = [
            {
                "symbol": self._idx_to_symbol[idx],
                "dependencies": count,
                "display_name": self.get_display_name(self._idx_to_symbol[idx])
            }
            for idx, count in sorted_by_out[:10] if count > 0 and idx in self._idx_to_symbol
        ]
        
        hotspots = self.find_hotspots()
        hotspot_names = [self.get_display_name(h) for h in hotspots]
        
        circular_deps = self.find_circular_dependencies();
        
        return CouplingMetrics(
            total_symbols=self.total_nodes,
            total_dependencies=self.total_edges,
            average_in_degree=sum(in_values) / len(in_values) if in_values else 0.0,
            average_out_degree=sum(out_values) / len(out_values) if out_values else 0.0,
            max_in_degree=max(in_values) if in_values else 0,
            max_out_degree=max(out_values) if out_values else 0,
            hotspot_count=len(hotspots),
            circular_dependency_count=len(circular_deps),
            circular_dependencies=len(circular_deps),
            most_depended_on=most_depended_on,
            most_dependent=most_dependent,
            hotspots=hotspot_names
        )
    
    def get_centrality(self, centrality_type: str = "in_degree") -> Dict[str, float]:
        """Calculate centrality metrics for all nodes."""
        if self.total_nodes == 0:
            return {}
        
        if centrality_type == "in_degree":
            degrees = {}
            for idx in self._graph.node_indices():
                if idx in self._idx_to_symbol:
                    degrees[self._idx_to_symbol[idx]] = len(list(self._graph.predecessor_indices(idx)))
            max_degree = max(degrees.values()) if degrees else 0
            if max_degree == 0:
                return {k: 0.0 for k in degrees}
            return {k: v / max_degree for k, v in degrees.items()}
        
        elif centrality_type == "out_degree":
            degrees = {}
            for idx in self._graph.node_indices():
                if idx in self._idx_to_symbol:
                    degrees[self._idx_to_symbol[idx]] = len(list(self._graph.successor_indices(idx)))
            max_degree = max(degrees.values()) if degrees else 0
            if max_degree == 0:
                return {k: 0.0 for k in degrees}
            return {k: v / max_degree for k, v in degrees.items()}
        
        elif centrality_type == "betweenness":
            try:
                betweenness = rx.digraph_betweenness_centrality(self._graph)
                return {
                    self._idx_to_symbol[idx]: score
                    for idx, score in enumerate(betweenness)
                    if idx in self._idx_to_symbol
                }
            except Exception:
                return {}
        
        return {}
    
    # ==================== LLM-Friendly Serialization ====================
    
    def to_llm_summary(self, max_symbols: int = 20, max_deps: int = 30) -> str:
        """Generate a comprehensive LLM-friendly summary."""
        lines = ["# Dependency Graph Summary\n"]
        
        if self.commit_hash:
            lines.append(f"**Commit:** `{self.commit_hash[:8]}`\n")
        
        lines.append("## Overview\n")
        lines.append(f"- **Total Symbols:** {self.total_nodes}")
        lines.append(f"- **Total Dependencies:** {self.total_edges}")
        
        if self.total_nodes > 0:
            metrics = self.get_coupling_metrics()
            lines.append(f"- **Avg In-Degree:** {metrics.average_in_degree:.2f}")
            lines.append(f"- **Avg Out-Degree:** {metrics.average_out_degree:.2f}")
            lines.append("")
        
        hotspots = self.find_hotspots()
        if hotspots:
            lines.append("## 🔥 Hotspots (High Dependency Targets)\n")
            for symbol_id in hotspots[:10]:
                display_name = self.get_display_name(symbol_id)
                info = self.get_symbol(symbol_id)
                kind = info.get("kind", "symbol") if info else "symbol"
                dependents = len(self.get_dependents(symbol_id))
                lines.append(f"- **{display_name}** ({kind}) - {dependents} dependents")
            lines.append("")
        
        return "\n".join(lines)
    
    def to_llm_impact_summary(self, symbol_id: str) -> str:
        """Generate LLM-friendly impact summary for a symbol."""
        analysis = self.analyze_impact(symbol_id)
        
        lines = [f"# Impact Analysis: `{analysis.display_name}`\n"]
        lines.append(f"**Risk Level:** {analysis.risk_level.upper()} (score: {analysis.risk_score:.2f})\n")
        lines.append(f"**Total Affected:** {analysis.total_affected} symbol(s)\n")
        
        if analysis.direct_dependents:
            lines.append("## Direct Dependents\n")
            for dep in analysis.direct_dependents[:10]:
                lines.append(f"- `{dep}`")
            lines.append("")
        
        if analysis.affected_files:
            lines.append("## Affected Files\n")
            for f in analysis.affected_files[:10]:
                lines.append(f"- `{f}`")
            lines.append("")
        
        return "\n".join(lines)
    
    def to_llm_dependency_list(self, symbol_id: str) -> str:
        """Generate LLM-friendly list of dependencies for a symbol."""
        display_name = self.get_display_name(symbol_id)
        deps = self.get_dependencies_for_symbol(symbol_id)
        dependents = self.get_dependents_for_symbol(symbol_id)
        
        lines = [f"# Dependencies for `{display_name}`\n"]
        
        if deps:
            lines.append("## Uses (Dependencies)\n")
            for dep in deps:
                target_name = dep.get("target_display_name", dep.get("target", ""))
                dep_type = dep.get("dependency_type", "unknown")
                lines.append(f"- `{target_name}` ({dep_type})")
            lines.append("")
        else:
            lines.append("## Uses (Dependencies)\n*No dependencies found.*\n")
        
        if dependents:
            lines.append("## Used By (Dependents)\n")
            for dep in dependents:
                source_name = dep.get("source_display_name", dep.get("source", ""))
                dep_type = dep.get("dependency_type", "unknown")
                lines.append(f"- `{source_name}` ({dep_type})")
            lines.append("")
        else:
            lines.append("## Used By (Dependents)\n*No dependents found.*\n")
        
        return "\n".join(lines)
    
    # ==================== Serialization ====================
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize graph to dictionary."""
        nodes = []
        for symbol_id, data in self.iter_symbols():
            nodes.append({"id": symbol_id, **data})
        
        edges = []
        for source, target, data in self.iter_dependencies():
            edges.append({"source": source, "target": target, **data})
        
        return {
            "commit_hash": self.commit_hash,
            "nodes": nodes,
            "edges": edges,
            "resolved_names": self._resolved_names
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RustworkxDependencyGraph":
        """Deserialize graph from dictionary."""
        graph = cls(commit_hash=data.get("commit_hash", ""))
        
        graph._resolved_names = data.get("resolved_names", {})
        
        for node_data in data.get("nodes", []):
            node_data = dict(node_data)  # Make a copy to avoid modifying original
            node_id = node_data.pop("id", "")
            # Remove symbol_id if present to avoid duplicate
            node_data.pop("symbol_id", None)
            # Map display_name back to name parameter
            if "display_name" in node_data:
                node_data["name"] = node_data.pop("display_name")
            if node_id:
                graph.add_symbol(symbol_id=node_id, **node_data)
        
        for edge_data in data.get("edges", []):
            edge_data = dict(edge_data)  # Make a copy
            source = edge_data.pop("source", "")
            target = edge_data.pop("target", "")
            # Remove fields that aren't parameters to add_dependency
            edge_data.pop("type", None)  # We use dependency_type
            edge_data.pop("is_active", None)
            if source and target:
                graph.add_dependency(source_symbol=source, target_symbol=target, **edge_data)
        
        return graph
    
    def to_dependency_graph(self):
        """Convert to legacy DependencyGraph dataclass format."""
        from models.temporal_schemas import DependencyGraph, DependencyEdge as TemporalDependencyEdge, SymbolSnapshot
        from datetime import datetime, timezone
        
        edges = []
        for source, target, data in self.iter_dependencies():
            source_range = data.get("source_range", (0, 0))
            if isinstance(source_range, list):
                source_range = tuple(source_range)
            
            edge = TemporalDependencyEdge(
                source_symbol=source,
                target_symbol=target,
                dependency_type=data.get("dependency_type", "reference"),
                first_seen=data.get("first_seen", self.commit_hash),
                last_seen=data.get("last_seen", self.commit_hash),
                is_active=data.get("is_active", True),
                strength=data.get("strength", 1.0),
                source_file=data.get("source_file", ""),
                source_range=source_range,
                target_display_name=data.get("target_display_name", ""),
                target_qualified_name=data.get("target_qualified_name", ""),
                target_category=data.get("target_category", ""),
                source_display_name=data.get("source_display_name", "")
            )
            edges.append(edge)
        
        nodes = {}
        for node_id, data in self.iter_symbols():
            nodes[node_id] = SymbolSnapshot(
                symbol_id=node_id,
                name=data.get("display_name", self._extract_display_name(node_id)),
                qualified_name=data.get("qualified_name", ""),
                kind=data.get("kind", "unknown"),
                file_path=data.get("file_path", ""),
                line_number=data.get("line_number", 0),
                signature="",
                documentation="",
                visibility="public",
                dependencies=[],
                dependents=[],
                commit_hash=self.commit_hash,
                timestamp=datetime.now(timezone.utc)
            )
        
        return DependencyGraph(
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
    """
    Factory function to create a new dependency graph.
    
    Uses rustworkx for 5-50x better performance.
    """
    if from_dict is not None:
        return RustworkxDependencyGraph.from_dict(from_dict)
    return RustworkxDependencyGraph(commit_hash=commit_hash)