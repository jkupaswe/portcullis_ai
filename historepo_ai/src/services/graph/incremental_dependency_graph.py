"""
Incremental Dependency Graph - Copy + Patch approach for per-commit graphs.

Each commit gets its own clean graph snapshot that only contains
symbols and dependencies that exist at that exact point in time.

NOTE: The graph is now clean by construction - only architectural symbols
(classes, functions, methods, modules) are added during ingestion.
"""
from typing import Dict, List, Optional, Any, Tuple, Set
from datetime import datetime, timezone
from dataclasses import dataclass, field

from .dependency_graph import RustworkxDependencyGraph, create_dependency_graph

# Import from models
from models.temporal_schemas import SymbolSnapshot, DependencyEdge


@dataclass
class GraphDelta:
    """Represents changes to apply to a graph."""
    symbols_added: List[SymbolSnapshot] = field(default_factory=list)
    symbols_removed: List[SymbolSnapshot] = field(default_factory=list)
    symbols_modified: List[Tuple[SymbolSnapshot, SymbolSnapshot]] = field(default_factory=list)
    dependencies_added: List[DependencyEdge] = field(default_factory=list)
    dependencies_removed: List[DependencyEdge] = field(default_factory=list)
    
    @property
    def has_changes(self) -> bool:
        return bool(
            self.symbols_added or 
            self.symbols_removed or 
            self.symbols_modified or
            self.dependencies_added or 
            self.dependencies_removed
        )
    
    def summary(self) -> str:
        return (
            f"+{len(self.symbols_added)} symbols, "
            f"-{len(self.symbols_removed)} symbols, "
            f"~{len(self.symbols_modified)} modified, "
            f"+{len(self.dependencies_added)} deps, "
            f"-{len(self.dependencies_removed)} deps"
        )


class IncrementalDependencyGraph:
    """
    Incremental dependency graph with copy-on-write semantics.
    
    The graph is now clean by construction - only architectural symbols
    (classes, functions, methods, modules) are added during ingestion.
    No runtime filtering needed.
    """
    
    def __init__(
        self, 
        commit_hash: str,
        base_graph: Optional[RustworkxDependencyGraph] = None
    ):
        self.commit_hash = commit_hash
        
        if base_graph is not None:
            self._graph = self._deep_copy_graph(base_graph)
        else:
            self._graph = create_dependency_graph(commit_hash)
        
        # Track what changed in this graph vs base
        self._added_symbols: Set[str] = set()
        self._removed_symbols: Set[str] = set()
        self._modified_symbols: Set[str] = set()
        self._added_edges: Set[Tuple[str, str]] = set()
        self._removed_edges: Set[Tuple[str, str]] = set()
    
    def _deep_copy_graph(self, source: RustworkxDependencyGraph) -> RustworkxDependencyGraph:
        """Create a deep copy of a RustworkxDependencyGraph."""
        data = source.to_dict()
        new_graph = RustworkxDependencyGraph.from_dict(data)
        return new_graph
    
    @property
    def graph(self) -> RustworkxDependencyGraph:
        return self._graph
    
    @property
    def total_nodes(self) -> int:
        return self._graph.total_nodes
    
    @property
    def total_edges(self) -> int:
        return self._graph.total_edges

    def apply_delta(self, delta: GraphDelta) -> "IncrementalDependencyGraph":
        """Apply a delta to this graph, mutating it in place."""
        # 1. Remove deleted symbols
        for sym in delta.symbols_removed:
            if self._graph.has_symbol(sym.symbol_id):
                self._graph.remove_symbol(sym.symbol_id)
                self._removed_symbols.add(sym.symbol_id)
        
        # 2. Add new symbols
        for snap in delta.symbols_added:
            self._add_symbol_from_snapshot(snap)
            self._added_symbols.add(snap.symbol_id)
        
        # 3. Update modified symbols
        for before, after in delta.symbols_modified:
            self._update_symbol(after)
            self._modified_symbols.add(after.symbol_id)
        
        # 4. Remove deleted dependencies
        for edge in delta.dependencies_removed:
            src, tgt = edge.source_symbol, edge.target_symbol
            self._removed_edges.add((src, tgt))
            if self._graph.has_dependency(src, tgt):
                self._graph.remove_dependency(src, tgt)
        
        # 5. Add new dependencies
        for edge in delta.dependencies_added:
            src, tgt = edge.source_symbol, edge.target_symbol
            if not self._graph.has_symbol(src):
                self._graph.add_symbol(
                    symbol_id=src,
                    name=self._extract_display_name(src),
                    kind="unknown"
                )
            if not self._graph.has_symbol(tgt):
                self._graph.add_symbol(
                    symbol_id=tgt,
                    name=self._extract_display_name(tgt),
                    kind="unknown"
                )
            self._graph.add_dependency(src, tgt, edge.dependency_type)
            self._added_edges.add((src, tgt))
        
        # Invalidate caches
        self._graph._hotspots_cache = None
        self._graph._circular_deps_cache = None
        
        return self
    
    def _add_symbol_from_snapshot(self, snap: SymbolSnapshot):
        """Add a symbol from a SymbolSnapshot."""
        self._graph.add_symbol(
            symbol_id=snap.symbol_id,
            name=snap.name,
            kind=snap.kind,
            file_path=snap.file_path,
            line_number=snap.line_number,
            category=snap.kind,  # Use kind as category
            visibility=snap.visibility,
            documentation=snap.documentation
        )
    
    def _update_symbol(self, snap: SymbolSnapshot):
        """Update an existing symbol's attributes."""
        if self._graph.has_symbol(snap.symbol_id):
            self._graph.update_symbol(
                snap.symbol_id,
                signature=snap.signature,
                documentation=snap.documentation,
                visibility=snap.visibility
            )
    
    def _extract_display_name(self, symbol_id: str) -> str:
        """Extract a display name from a SCIP symbol ID."""
        if '/' in symbol_id:
            last_part = symbol_id.split('/')[-1]
            name = last_part.strip('`').rstrip('#').rstrip('().')
            if '(' in name:
                name = name.split('(')[0]
            return name
        return symbol_id.split('.')[-1] if '.' in symbol_id else symbol_id
    
    # ==================== Delegation to underlying graph ====================
    # Since the graph is now clean by construction, these methods just delegate
    
    def find_hotspots(self, threshold_std: float = 2.0) -> List[str]:
        """Find hotspots in this graph snapshot."""
        return self._graph.find_hotspots(threshold_std)
    
    def find_circular_dependencies(self, limit: int = 50) -> List[Tuple[str, str]]:
        """Find circular dependencies in this graph snapshot."""
        return self._graph.find_circular_dependencies(limit)
    
    def analyze_impact(self, symbol_id: str):
        """Analyze impact of changing a symbol."""
        return self._graph.analyze_impact(symbol_id)
    
    def get_dependents(self, symbol_id: str) -> List[str]:
        """Get symbols that depend on this symbol."""
        return self._graph.get_dependents(symbol_id)
    
    def get_dependencies(self, symbol_id: str) -> List[str]:
        """Get symbols this symbol depends on."""
        return self._graph.get_dependencies(symbol_id)
    
    def get_dependency_insights(self) -> Dict[str, Any]:
        """Get dependency insights - delegates to underlying graph."""
        return self._graph.get_dependency_insights()
    
    def get_centrality(self, centrality_type: str = "in_degree") -> Dict[str, float]:
        """Get centrality metrics - delegates to underlying graph."""
        return self._graph.get_centrality(centrality_type)
    
    def get_coupling_metrics(self):
        """Get coupling metrics."""
        return self._graph.get_coupling_metrics()
    
    def get_symbol(self, symbol_id: str) -> Optional[Dict[str, Any]]:
        """Get symbol data."""
        return self._graph.get_symbol(symbol_id)
    
    def has_symbol(self, symbol_id: str) -> bool:
        """Check if symbol exists."""
        return self._graph.has_symbol(symbol_id)
    
    def get_display_name(self, symbol_id: str) -> str:
        """Get display name for a symbol."""
        return self._graph.get_display_name(symbol_id)
    
    # ==================== Serialization ====================
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize the graph to a dictionary."""
        return {
            'commit_hash': self.commit_hash,
            'graph': self._graph.to_dict(),
            'added_symbols': list(self._added_symbols),
            'removed_symbols': list(self._removed_symbols),
            'modified_symbols': list(self._modified_symbols),
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "IncrementalDependencyGraph":
        """Deserialize from a dictionary."""
        graph = RustworkxDependencyGraph.from_dict(data['graph'])
        instance = cls(data['commit_hash'], graph)
        instance._added_symbols = set(data.get('added_symbols', []))
        instance._removed_symbols = set(data.get('removed_symbols', []))
        instance._modified_symbols = set(data.get('modified_symbols', []))
        return instance
    
    def get_change_summary(self) -> Dict[str, Any]:
        """Get summary of changes in this graph."""
        return {
            'commit_hash': self.commit_hash,
            'total_nodes': self.total_nodes,
            'total_edges': self.total_edges,
            'added_symbols': len(self._added_symbols),
            'removed_symbols': len(self._removed_symbols),
            'modified_symbols': len(self._modified_symbols),
            'added_edges': len(self._added_edges),
            'removed_edges': len(self._removed_edges),
        }


def create_incremental_graph(
    commit_hash: str,
    base_graph: Optional[RustworkxDependencyGraph] = None
) -> IncrementalDependencyGraph:
    """Factory function to create an incremental graph."""
    return IncrementalDependencyGraph(commit_hash, base_graph)