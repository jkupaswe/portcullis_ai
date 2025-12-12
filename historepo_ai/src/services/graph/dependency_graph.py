"""
NetworkX-based dependency graph for symbol analysis.

Provides:
- Graph construction from SCIP indices
- Impact analysis
- Coupling metrics
- Hotspot detection
- Human-friendly resolved names throughout
"""
import sys
from typing import Dict, List, Optional, Set, Tuple, Any, Iterator
from dataclasses import dataclass, field
from collections import defaultdict

try:
    import networkx as nx
    HAS_NETWORKX = True
except ImportError:
    HAS_NETWORKX = False
    nx = None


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
    # Legacy fields for backward compatibility
    circular_dependencies: int = 0
    most_depended_on: List[Dict[str, Any]] = field(default_factory=list)
    most_dependent: List[Dict[str, Any]] = field(default_factory=list)
    hotspots: List[str] = field(default_factory=list)


@dataclass
class DependencyEdge:
    """A dependency relationship between symbols with resolved names."""
    source_symbol: str                # The symbol that depends (SCIP ID or display name)
    target_symbol: str                # The symbol being depended on (SCIP ID)
    dependency_type: str              # import, call, inheritance, etc.
    first_seen: str                   # Commit where relationship started
    last_seen: str                    # Most recent commit with relationship
    is_active: bool = True
    strength: float = 1.0             # How "strong" the coupling is
    
    # Location context
    source_file: str = ""
    source_range: Tuple[int, int] = (0, 0)  # (start_line, start_col)
    
    # Human-friendly resolved names
    target_display_name: str = ""     # e.g., "SemanticAwareCompressionEngine"
    target_qualified_name: str = ""   # e.g., "engine.semantic_compression_engine.SemanticAwareCompressionEngine"
    target_category: str = ""         # e.g., "class", "function", "method"
    source_display_name: str = ""     # Resolved source name
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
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
            "source_display_name": self.source_display_name
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DependencyEdge":
        """Create from dictionary."""
        source_range = data.get("source_range", [0, 0])
        if isinstance(source_range, list):
            source_range = tuple(source_range)
        
        return cls(
            source_symbol=data.get("source_symbol", ""),
            target_symbol=data.get("target_symbol", ""),
            dependency_type=data.get("dependency_type", ""),
            first_seen=data.get("first_seen", ""),
            last_seen=data.get("last_seen", ""),
            is_active=data.get("is_active", True),
            strength=data.get("strength", 1.0),
            source_file=data.get("source_file", ""),
            source_range=source_range,
            target_display_name=data.get("target_display_name", ""),
            target_qualified_name=data.get("target_qualified_name", ""),
            target_category=data.get("target_category", ""),
            source_display_name=data.get("source_display_name", "")
        )

    def to_llm_description(self) -> str:
        """Generate LLM-friendly description of this dependency."""
        source = self.source_display_name or self.source_symbol
        target = self.target_display_name or self.target_symbol
        
        if self.target_category:
            return f"{source} → {self.target_category} `{target}` ({self.dependency_type})"
        return f"{source} → `{target}` ({self.dependency_type})"
    
    def to_llm_detailed_description(self) -> str:
        """Generate detailed LLM-friendly description with context."""
        source = self.source_display_name or self.source_symbol
        target = self.target_display_name or self.target_symbol
        
        parts = []
        
        # Main relationship
        if self.target_category:
            parts.append(f"**{source}** uses {self.target_category} **{target}**")
        else:
            parts.append(f"**{source}** depends on **{target}**")
        
        # Dependency type
        parts.append(f"  - Type: {self.dependency_type}")
        
        # Location context
        if self.source_file:
            location = f"{self.source_file}"
            if self.source_range and self.source_range[0] > 0:
                location += f":{self.source_range[0]}"
            parts.append(f"  - Location: `{location}`")
        
        # Temporal context
        if self.first_seen:
            if self.first_seen == self.last_seen:
                parts.append(f"  - Seen in: commit `{self.first_seen[:8]}`")
            else:
                parts.append(f"  - First seen: `{self.first_seen[:8]}`, Last seen: `{self.last_seen[:8]}`")
        
        # Strength indicator
        if self.strength != 1.0:
            strength_label = "weak" if self.strength < 0.5 else "moderate" if self.strength < 0.8 else "strong"
            parts.append(f"  - Coupling strength: {strength_label} ({self.strength:.2f})")
        
        return "\n".join(parts)


class NetworkXDependencyGraph:
    """
    NetworkX-based dependency graph with human-friendly symbol names.
    
    All symbols are stored with both their SCIP ID and resolved display name
    to enable LLM-friendly output while maintaining precise lookups.
    """
    
    def __init__(self, commit_hash: str = ""):
        if not HAS_NETWORKX:
            raise ImportError("NetworkX is required. Install with: pip install networkx")
        
        self.commit_hash = commit_hash
        self._graph = nx.DiGraph()
        
        # Caches
        self._hotspots_cache: Optional[List[str]] = None
        self._circular_deps_cache: Optional[List[Tuple[str, str]]] = None
        
        # Symbol resolution cache: scip_id -> resolved info
        self._resolved_names: Dict[str, Dict[str, Any]] = {}
    
    # ==================== Helper Methods ====================
    
    def _extract_display_name(self, symbol_id: str) -> str:
        """
        Extract a human-friendly display name from a SCIP symbol ID.
        """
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
            last_part = last_part.split("#")[-1].rstrip("().")
        
        return last_part or symbol_id
    
    def get_display_name(self, symbol_id: str) -> str:
        """Get the human-friendly display name for a symbol."""
        if symbol_id in self._resolved_names:
            return self._resolved_names[symbol_id].get("display_name", "") or self._extract_display_name(symbol_id)
        
        if symbol_id in self._graph:
            display_name = self._graph.nodes[symbol_id].get("display_name", "")
            if display_name:
                return display_name
        
        return self._extract_display_name(symbol_id)
    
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
        self._graph.add_node(
            symbol_id,
            display_name=name or self._extract_display_name(symbol_id),
            kind=kind,
            file_path=file_path,
            line_number=line_number,
            qualified_name=qualified_name or name,
            category=category,
            module_path=module_path,
            visibility=visibility,
            documentation=documentation
        )
        
        self._resolved_names[symbol_id] = {
            "display_name": name or self._extract_display_name(symbol_id),
            "kind": kind,
            "qualified_name": qualified_name or name,
            "category": category
        }
        
        self._hotspots_cache = None
    
    def add_symbol_from_snapshot(self, snapshot: "SymbolSnapshot"):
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
        return symbol_id in self._graph
    
    def get_symbol(self, symbol_id: str) -> Optional[Dict[str, Any]]:
        """Get symbol data by ID."""
        if symbol_id not in self._graph:
            return None
        return dict(self._graph.nodes[symbol_id])
    
    def remove_symbol(self, symbol_id: str) -> bool:
        """Remove a symbol from the graph."""
        if symbol_id not in self._graph:
            return False
        
        self._graph.remove_node(symbol_id)
        self._resolved_names.pop(symbol_id, None)
        self._hotspots_cache = None
        self._circular_deps_cache = None
        return True
    
    def iter_symbols(self) -> Iterator[Tuple[str, Dict[str, Any]]]:
        """Iterate over all symbols with their data."""
        for node_id, data in self._graph.nodes(data=True):
            yield node_id, dict(data)
    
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
        if source_symbol not in self._graph:
            self.add_symbol(source_symbol, name=source_symbol)
        
        if target_symbol not in self._graph:
            self.add_symbol(
                target_symbol,
                name=target_display_name or self._extract_display_name(target_symbol),
                qualified_name=target_qualified_name,
                category=target_category
            )
        
        if target_display_name:
            self._graph.nodes[target_symbol]["display_name"] = target_display_name
            self._resolved_names[target_symbol] = {
                "display_name": target_display_name,
                "qualified_name": target_qualified_name or target_display_name,
                "category": target_category
            }
        if target_qualified_name:
            self._graph.nodes[target_symbol]["qualified_name"] = target_qualified_name
        if target_category:
            self._graph.nodes[target_symbol]["category"] = target_category
        
        self._graph.add_edge(
            source_symbol,
            target_symbol,
            dependency_type=dependency_type,
            type=dependency_type,
            first_seen=first_seen,
            last_seen=last_seen,
            strength=strength,
            source_file=source_file,
            source_line=source_line,
            target_display_name=target_display_name,
            target_qualified_name=target_qualified_name,
            target_category=target_category,
            is_active=True
        )
        
        self._hotspots_cache = None
        self._circular_deps_cache = None
    
    def has_dependency(self, source: str, target: str) -> bool:
        """Check if a dependency exists between two symbols."""
        return self._graph.has_edge(source, target)
    
    def get_dependency(self, source: str, target: str) -> Optional[Dict[str, Any]]:
        """Get dependency data between two symbols."""
        if not self._graph.has_edge(source, target):
            return None
        return dict(self._graph.edges[source, target])
    
    def iter_dependencies(self) -> Iterator[Tuple[str, str, Dict[str, Any]]]:
        """Iterate over all dependencies with their data."""
        for source, target, data in self._graph.edges(data=True):
            yield source, target, dict(data)
    
    # ==================== Dependency Query Methods ====================
    
    def get_dependencies(self, symbol_id: str) -> List[str]:
        """Get list of symbols that this symbol depends on."""
        if symbol_id not in self._graph:
            return []
        return [target for _, target in self._graph.out_edges(symbol_id)]
    
    def get_dependents(self, symbol_id: str) -> List[str]:
        """Get list of symbols that depend on this symbol."""
        if symbol_id not in self._graph:
            return []
        return [source for source, _ in self._graph.in_edges(symbol_id)]
    
    def get_dependencies_for_symbol(self, symbol_id: str) -> List[Dict[str, Any]]:
        """Get detailed dependency info for a symbol."""
        if symbol_id not in self._graph:
            return []
        
        deps = []
        for _, target, data in self._graph.out_edges(symbol_id, data=True):
            deps.append({
                "target": target,
                "target_display_name": data.get("target_display_name") or self.get_display_name(target),
                "dependency_type": data.get("dependency_type", "unknown"),
                "source_file": data.get("source_file", ""),
                **data
            })
        return deps
    
    def get_dependents_for_symbol(self, symbol_id: str) -> List[Dict[str, Any]]:
        """Get detailed dependent info for a symbol."""
        if symbol_id not in self._graph:
            return []
        
        deps = []
        for source, _, data in self._graph.in_edges(symbol_id, data=True):
            deps.append({
                "source": source,
                "source_display_name": data.get("source_display_name") or self.get_display_name(source),
                "dependency_type": data.get("dependency_type", "unknown"),
                **data
            })
        return deps
    
    # ==================== Path Finding ====================
    
    def find_path(self, source: str, target: str) -> Optional[List[str]]:
        """Find a path from source to target."""
        if source not in self._graph or target not in self._graph:
            return None
        
        try:
            return nx.shortest_path(self._graph, source, target)
        except nx.NetworkXNoPath:
            return None
    
    def get_dependency_chain(self, source: str, target: str) -> Optional[List[str]]:
        """Alias for find_path for backward compatibility."""
        return self.find_path(source, target)
    
    # ==================== Properties ====================
    
    @property
    def total_nodes(self) -> int:
        return self._graph.number_of_nodes()
    
    @property
    def total_edges(self) -> int:
        return self._graph.number_of_edges()
    
    # ==================== Analysis Methods ====================
    
    def get_transitive_dependencies(
        self, 
        symbol_id: str,
        max_depth: Optional[int] = None
    ) -> Set[str]:
        """Get all transitive dependencies of a symbol."""
        if symbol_id not in self._graph:
            return set()
        
        visited = set()
        to_visit = [(symbol_id, 0)]
        
        while to_visit:
            current, depth = to_visit.pop(0)
            if current in visited:
                continue
            if max_depth is not None and depth > max_depth:
                continue
            
            visited.add(current)
            
            for _, target in self._graph.out_edges(current):
                if target not in visited:
                    to_visit.append((target, depth + 1))
        
        visited.discard(symbol_id)
        return visited
    
    def get_transitive_dependents(
        self,
        symbol_id: str,
        max_depth: Optional[int] = None
    ) -> Set[str]:
        """Get all symbols that transitively depend on this symbol."""
        if symbol_id not in self._graph:
            return set()
        
        visited = set()
        to_visit = [(symbol_id, 0)]
        
        while to_visit:
            current, depth = to_visit.pop(0)
            if current in visited:
                continue
            if max_depth is not None and depth > max_depth:
                continue
            
            visited.add(current)
            
            for source, _ in self._graph.in_edges(current):
                if source not in visited:
                    to_visit.append((source, depth + 1))
        
        visited.discard(symbol_id)
        return visited
    
    def analyze_impact(self, symbol_id: str) -> ImpactAnalysis:
        """Analyze the impact of changing a symbol."""
        display_name = self.get_display_name(symbol_id)
        
        if symbol_id not in self._graph:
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
        
        direct = [src for src, _ in self._graph.in_edges(symbol_id)]
        direct_names = [self.get_display_name(d) for d in direct]
        
        transitive = self.get_transitive_dependents(symbol_id)
        transitive_only = transitive - set(direct)
        transitive_names = [self.get_display_name(t) for t in transitive_only]
        
        affected_files = set()
        for dep in direct:
            if dep in self._graph:
                file_path = self._graph.nodes[dep].get("file_path", "")
                if file_path:
                    affected_files.add(file_path)
        
        total = len(transitive)
        if total == 0:
            risk_level = "none"
            risk_score = 0.0
        elif total <= 2:
            risk_level = "low"
            risk_score = 0.2
        elif total <= 5:
            risk_level = "medium"
            risk_score = 0.4
        elif total <= 10:
            risk_level = "high"
            risk_score = 0.7
        else:
            risk_level = "critical"
            risk_score = min(0.9 + (total - 10) * 0.01, 1.0)
        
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
        
        in_degrees = dict(self._graph.in_degree())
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
            node for node, degree in in_degrees.items()
            if degree > threshold
        ]
        
        hotspots.sort(key=lambda n: in_degrees[n], reverse=True)
        self._hotspots_cache = hotspots
        return hotspots
    
    def find_circular_dependencies(self, limit: int = 50) -> List[Tuple[str, str]]:
        """Find circular dependencies in the graph."""
        if self._circular_deps_cache is not None:
            return self._circular_deps_cache
        
        circular = []
        try:
            cycles = list(nx.simple_cycles(self._graph))
            for cycle in cycles[:limit]:
                if len(cycle) >= 2:
                    for i in range(len(cycle)):
                        source = cycle[i]
                        target = cycle[(i + 1) % len(cycle)]
                        circular.append((source, target))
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
        
        in_degrees = dict(self._graph.in_degree())
        out_degrees = dict(self._graph.out_degree())
        
        in_values = list(in_degrees.values())
        out_values = list(out_degrees.values())
        
        # Find most depended on (highest in-degree)
        sorted_by_in = sorted(in_degrees.items(), key=lambda x: x[1], reverse=True)
        most_depended_on = [
            {"symbol": sym, "dependents": count, "display_name": self.get_display_name(sym)}
            for sym, count in sorted_by_in[:10] if count > 0
        ]
        
        # Find most dependent (highest out-degree)
        sorted_by_out = sorted(out_degrees.items(), key=lambda x: x[1], reverse=True)
        most_dependent = [
            {"symbol": sym, "dependencies": count, "display_name": self.get_display_name(sym)}
            for sym, count in sorted_by_out[:10] if count > 0
        ]
        
        # Get hotspots
        hotspots = self.find_hotspots()
        hotspot_names = [self.get_display_name(h) for h in hotspots]
        
        circular_deps = self.find_circular_dependencies()
        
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
        """
        Calculate centrality metrics for all nodes.
        
        Args:
            centrality_type: Type of centrality to calculate:
                - "in_degree": Number of incoming edges (dependents)
                - "out_degree": Number of outgoing edges (dependencies)
                - "betweenness": Nodes that act as bridges
                - "pagerank": Importance based on link structure
                
        Returns:
            Dictionary mapping symbol_id to centrality score
        """
        if self.total_nodes == 0:
            return {}
        
        if centrality_type == "in_degree":
            # Normalize in-degree by max possible
            in_degrees = dict(self._graph.in_degree())
            max_degree = max(in_degrees.values()) if in_degrees else 0
            if max_degree == 0:
                return {node: 0.0 for node in in_degrees}
            return {node: degree / max_degree for node, degree in in_degrees.items()}
        
        elif centrality_type == "out_degree":
            out_degrees = dict(self._graph.out_degree())
            max_degree = max(out_degrees.values()) if out_degrees else 0
            if max_degree == 0:
                return {node: 0.0 for node in out_degrees}
            return {node: degree / max_degree for node, degree in out_degrees.items()}
        
        elif centrality_type == "betweenness":
            try:
                return nx.betweenness_centrality(self._graph)
            except Exception:
                return {}
        
        elif centrality_type == "pagerank":
            try:
                return nx.pagerank(self._graph)
            except Exception:
                return {}
        
        else:
            # Default to in-degree
            in_degrees = dict(self._graph.in_degree())
            max_degree = max(in_degrees.values()) if in_degrees else 0
            if max_degree == 0:
                return {node: 0.0 for node in in_degrees}
            return {node: degree / max_degree for node, degree in in_degrees.items()}
        
    # ==================== LLM-Friendly Serialization ====================
    
    def to_llm_summary(self, max_symbols: int = 20, max_deps: int = 30) -> str:
        """
        Generate a comprehensive LLM-friendly summary of the dependency graph.
        
        Args:
            max_symbols: Maximum number of symbols to include in detail
            max_deps: Maximum number of dependencies to list
            
        Returns:
            Markdown-formatted summary suitable for LLM consumption
        """
        lines = []
        
        # Header
        lines.append("# Dependency Graph Summary\n")
        
        if self.commit_hash:
            lines.append(f"**Commit:** `{self.commit_hash[:8]}`\n")
        
        # Overview statistics
        lines.append("## Overview\n")
        lines.append(f"- **Total Symbols:** {self.total_nodes}")
        lines.append(f"- **Total Dependencies:** {self.total_edges}")
        
        # Calculate averages
        if self.total_nodes > 0:
            avg_in = sum(d for _, d in self._graph.in_degree()) / self.total_nodes
            avg_out = sum(d for _, d in self._graph.out_degree()) / self.total_nodes
            lines.append(f"- **Avg Dependencies Per Symbol:** {avg_out:.1f}")
            lines.append(f"- **Avg Dependents Per Symbol:** {avg_in:.1f}")
        
        lines.append("")
        
        # Hotspots (high in-degree)
        hotspots = self.find_hotspots()
        if hotspots:
            lines.append("## 🔥 Hotspots (Heavily Used Symbols)\n")
            lines.append("These symbols have many dependents - changes here have high impact:\n")
            for symbol_id in hotspots[:10]:
                display_name = self.get_display_name(symbol_id)
                in_degree = self._graph.in_degree(symbol_id)
                info = self.get_symbol_info(symbol_id)
                kind = info.get("kind", "symbol") if info else "symbol"
                file_path = info.get("file_path", "") if info else ""
                
                location = f" in `{file_path}`" if file_path else ""
                lines.append(f"- **{display_name}** ({kind}){location} - {in_degree} dependents")
            lines.append("")
        
        # Entry points (high out-degree)
        entry_points = self._find_entry_points()
        if entry_points:
            lines.append("## 🚀 Entry Points (High Dependency Symbols)\n")
            lines.append("These symbols depend on many others - potential orchestrators:\n")
            for symbol_id in entry_points[:10]:
                display_name = self.get_display_name(symbol_id)
                out_degree = self._graph.out_degree(symbol_id)
                info = self.get_symbol_info(symbol_id)
                kind = info.get("kind", "symbol") if info else "symbol"
                
                lines.append(f"- **{display_name}** ({kind}) - uses {out_degree} symbols")
            lines.append("")
        
        # Circular dependencies
        circular = self.find_circular_dependencies(limit=10)
        if circular:
            lines.append("## ⚠️ Circular Dependencies\n")
            lines.append("These symbols have circular dependency relationships:\n")
            for source, target in circular[:10]:
                source_name = self.get_display_name(source)
                target_name = self.get_display_name(target)
                lines.append(f"- `{source_name}` ↔ `{target_name}`")
            lines.append("")
        
        # Key dependencies by type
        dep_by_type = self._group_dependencies_by_type()
        if dep_by_type:
            lines.append("## 📊 Dependencies by Type\n")
            for dep_type, count in sorted(dep_by_type.items(), key=lambda x: -x[1]):
                lines.append(f"- **{dep_type}:** {count}")
            lines.append("")
        
        # Sample of important dependencies
        important_deps = self._get_important_dependencies(max_deps)
        if important_deps:
            lines.append("## 🔗 Key Dependencies\n")
            for source, target, data in important_deps:
                source_name = self.get_display_name(source)
                target_name = data.get("target_display_name") or self.get_display_name(target)
                dep_type = data.get("dependency_type", "depends on")
                target_category = data.get("target_category", "")
                
                if target_category:
                    lines.append(f"- `{source_name}` → {target_category} `{target_name}` ({dep_type})")
                else:
                    lines.append(f"- `{source_name}` → `{target_name}` ({dep_type})")
            lines.append("")
        
        return "\n".join(lines)
    
    def to_llm_impact_summary(self, symbol_id: str) -> str:
        """
        Generate LLM-friendly impact analysis for a specific symbol.
        
        Args:
            symbol_id: The symbol to analyze
            
        Returns:
            Markdown-formatted impact analysis
        """
        analysis = self.analyze_impact(symbol_id)
        
        lines = []
        lines.append(f"# Impact Analysis: `{analysis.display_name}`\n")
        
        # Risk assessment
        risk_emoji = {
            "critical": "🔴",
            "high": "🟠", 
            "medium": "🟡",
            "low": "🟢",
            "none": "⚪"
        }.get(analysis.risk_level, "⚪")
        
        lines.append(f"## Risk Level: {risk_emoji} {analysis.risk_level.upper()}\n")
        lines.append(f"**Risk Score:** {analysis.risk_score:.2f}\n")
        
        # Summary
        lines.append("## Impact Summary\n")
        lines.append(f"- **Direct Dependents:** {len(analysis.direct_dependents)}")
        lines.append(f"- **Transitive Dependents:** {len(analysis.transitive_dependents)}")
        lines.append(f"- **Total Affected:** {analysis.total_affected}")
        lines.append(f"- **Affected Files:** {len(analysis.affected_files)}")
        lines.append("")
        
        # Direct dependents
        if analysis.direct_dependents:
            lines.append("## Direct Dependents\n")
            lines.append("Symbols that directly use this symbol:\n")
            for dep in analysis.direct_dependents[:15]:
                lines.append(f"- `{dep}`")
            if len(analysis.direct_dependents) > 15:
                lines.append(f"- ... and {len(analysis.direct_dependents) - 15} more")
            lines.append("")
        
        # Affected files
        if analysis.affected_files:
            lines.append("## Affected Files\n")
            for file_path in analysis.affected_files[:10]:
                lines.append(f"- `{file_path}`")
            if len(analysis.affected_files) > 10:
                lines.append(f"- ... and {len(analysis.affected_files) - 10} more files")
            lines.append("")
        
        # Recommendations
        lines.append("## Recommendations\n")
        if analysis.risk_level == "critical":
            lines.append("⚠️ **High-impact change detected.** Consider:")
            lines.append("1. Creating backward-compatible wrappers before modifying")
            lines.append("2. Adding deprecation warnings if removing functionality")
            lines.append("3. Updating all affected files in a single atomic commit")
            lines.append("4. Comprehensive testing across all dependent modules")
        elif analysis.risk_level == "high":
            lines.append("⚠️ **Significant impact.** Consider:")
            lines.append("1. Testing all affected files after modification")
            lines.append("2. Reviewing usages before making breaking changes")
            lines.append("3. Communicating changes to team members")
        elif analysis.risk_level == "medium":
            lines.append("ℹ️ **Moderate impact.** Consider:")
            lines.append("1. Reviewing direct dependents before changes")
            lines.append("2. Running tests for affected components")
        else:
            lines.append("✅ **Low impact.** Standard testing should be sufficient.")
        
        return "\n".join(lines)
    
    def to_llm_dependency_list(self, symbol_id: str) -> str:
        """
        Generate LLM-friendly list of dependencies for a symbol.
        
        Args:
            symbol_id: The symbol to list dependencies for
            
        Returns:
            Markdown-formatted dependency list
        """
        display_name = self.get_display_name(symbol_id)
        deps = self.get_dependencies_for_symbol(symbol_id)
        dependents = self.get_dependents_for_symbol(symbol_id)
        
        lines = []
        lines.append(f"# Dependencies for `{display_name}`\n")
        
        # What this symbol depends on
        if deps:
            lines.append("## Uses (Dependencies)\n")
            lines.append(f"`{display_name}` depends on these symbols:\n")
            for dep in deps:
                target_name = dep.get("target_display_name", dep["target"])
                dep_type = dep.get("dependency_type", "unknown")
                lines.append(f"- `{target_name}` ({dep_type})")
            lines.append("")
        else:
            lines.append("## Uses (Dependencies)\n")
            lines.append("*No dependencies found.*\n")
        
        # What depends on this symbol
        if dependents:
            lines.append("## Used By (Dependents)\n")
            lines.append(f"These symbols depend on `{display_name}`:\n")
            for dep in dependents:
                source_name = dep.get("source_display_name", dep["source"])
                dep_type = dep.get("dependency_type", "unknown")
                lines.append(f"- `{source_name}` ({dep_type})")
            lines.append("")
        else:
            lines.append("## Used By (Dependents)\n")
            lines.append("*No dependents found.*\n")
        
        return "\n".join(lines)
    
    # ==================== Helper Methods for LLM Summaries ====================
    
    def _find_entry_points(self, threshold_std: float = 2.0) -> List[str]:
        """Find entry points - symbols with unusually high out-degree."""
        if self.total_nodes == 0:
            return []
        
        out_degrees = dict(self._graph.out_degree())
        if not out_degrees:
            return []
        
        values = list(out_degrees.values())
        if len(values) < 2:
            return []
        
        mean = sum(values) / len(values)
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        std = variance ** 0.5
        threshold = mean + threshold_std * std
        
        entry_points = [
            node for node, degree in out_degrees.items()
            if degree > threshold
        ]
        
        # Sort by out-degree descending
        entry_points.sort(key=lambda n: out_degrees[n], reverse=True)
        return entry_points
    
    def _group_dependencies_by_type(self) -> Dict[str, int]:
        """Group dependencies by their type."""
        type_counts: Dict[str, int] = {}
        for _, _, data in self._graph.edges(data=True):
            dep_type = data.get("dependency_type", "unknown")
            type_counts[dep_type] = type_counts.get(dep_type, 0) + 1
        return type_counts
    
    def _get_important_dependencies(self, limit: int = 30) -> List[Tuple[str, str, Dict[str, Any]]]:
        """Get the most important dependencies based on node degrees."""
        if self.total_edges == 0:
            return []
        
        # Score edges by importance (sum of source out-degree and target in-degree)
        scored_edges = []
        for source, target, data in self._graph.edges(data=True):
            score = self._graph.out_degree(source) + self._graph.in_degree(target)
            scored_edges.append((score, source, target, data))
        
        # Sort by score descending and take top N
        scored_edges.sort(key=lambda x: x[0], reverse=True)
        return [(source, target, data) for _, source, target, data in scored_edges[:limit]]

    # ==================== Serialization ====================
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize graph to dictionary for storage."""
        nodes = []
        for node_id, data in self._graph.nodes(data=True):
            nodes.append({
                "id": node_id,
                **data
            })
        
        edges = []
        for source, target, data in self._graph.edges(data=True):
            edges.append({
                "source": source,
                "target": target,
                **data
            })
        
        return {
            "commit_hash": self.commit_hash,
            "nodes": nodes,
            "edges": edges,
            "resolved_names": self._resolved_names
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "NetworkXDependencyGraph":
        """Deserialize graph from dictionary."""
        graph = cls(commit_hash=data.get("commit_hash", ""))
        
        # Load resolved names first
        graph._resolved_names = data.get("resolved_names", {})
        
        # Add nodes
        for node_data in data.get("nodes", []):
            node_id = node_data.pop("id")
            graph._graph.add_node(node_id, **node_data)
        
        # Add edges
        for edge_data in data.get("edges", []):
            source = edge_data.pop("source")
            target = edge_data.pop("target")
            graph._graph.add_edge(source, target, **edge_data)
        
        return graph

    # ============== Conversion to Legacy Format ==============
    
    def to_dependency_graph(self):
        """
        Convert to legacy DependencyGraph dataclass format.
        
        This is needed for compatibility with TemporalContext which
        expects the DependencyGraph dataclass.
        """
        # Import from temporal_schemas to avoid conflict with local DependencyEdge
        from models.temporal_schemas import DependencyGraph, DependencyEdge as TemporalDependencyEdge, SymbolSnapshot
        from datetime import datetime, timezone
        
        # Convert edges
        edges = []
        for source, target, data in self._graph.edges(data=True):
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
        
        # Convert nodes to minimal snapshots
        nodes = {}
        for node_id, data in self._graph.nodes(data=True):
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
        
# ==================== Factory Function ====================


def create_dependency_graph(
    commit_hash: str = "",
    from_dict: Optional[Dict[str, Any]] = None
) -> NetworkXDependencyGraph:
    """
    Factory function to create a new NetworkXDependencyGraph.
    
    Args:
        commit_hash: The commit hash this graph represents
        from_dict: Optional dictionary to restore graph from
        
    Returns:
        A new NetworkXDependencyGraph instance
    """
    if from_dict is not None:
        return NetworkXDependencyGraph.from_dict(from_dict)
    return NetworkXDependencyGraph(commit_hash=commit_hash)