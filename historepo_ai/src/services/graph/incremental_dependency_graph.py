"""
Incremental Dependency Graph - Copy + Patch approach for per-commit graphs.

Each commit gets its own clean graph snapshot that only contains
symbols and dependencies that exist at that exact point in time.

NOTE: The graph is now clean by construction - only architectural symbols
(classes, functions, methods, modules) are added during ingestion.
"""
from typing import Dict, List, Optional, Any, Tuple, Set, Iterator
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
        return self._graph.get_display_name(symbol_id)
    
    def count_edges_by_type(self, symbol_id: str) -> Dict[str, int]:
        """Count edges by dependency type for a symbol."""
        return self._graph.count_edges_by_type(symbol_id)

    def iter_dependencies(self) -> "Iterator[Tuple[str, str, Dict[str, Any]]]":
        """Iterate over all dependencies in the graph."""
        return self._graph.iter_dependencies()

    def iter_symbols(self) -> "Iterator[Tuple[str, Dict[str, Any]]]":
        """
        Iterate over all symbols in the graph.
        
        Yields:
            Tuples of (symbol_id, symbol_data_dict)
        """
        return self._graph.iter_symbols()
    
    # ==================== Additional Delegated Methods ====================
    
    def get_subclasses(self, symbol_id: str, include_external: bool = False) -> List[str]:
        """Get all subclasses of a symbol from the inheritance graph."""
        return self._graph.get_subclasses(symbol_id, include_external)
    
    def get_inheritance_depth(self, symbol_id: str) -> int:
        """Get the inheritance depth of a symbol."""
        return self._graph.get_inheritance_depth(symbol_id)
    
    def get_transitive_dependents(self, symbol_id: str, max_depth: int = 10) -> Set[str]:
        """Get all transitive dependents of a symbol."""
        return self._graph.get_transitive_dependents(symbol_id, max_depth)
    
    def has_dependency(self, source_symbol: str, target_symbol: str) -> bool:
        """Check if a dependency exists between two symbols."""
        return self._graph.has_dependency(source_symbol, target_symbol)
    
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
        """Add a symbol to the graph."""
        self._added_symbols.add(symbol_id)
        return self._graph.add_symbol(
            symbol_id=symbol_id,
            name=name,
            kind=kind,
            file_path=file_path,
            line_number=line_number,
            category=category,
            qualified_name=qualified_name,
            module_path=module_path,
            visibility=visibility,
            documentation=documentation
        )
    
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
        documentation: str = None,
        signature: str = None
    ) -> bool:
        """Update a symbol's attributes."""
        self._modified_symbols.add(symbol_id)
        return self._graph.update_symbol(
            symbol_id=symbol_id,
            name=name,
            kind=kind,
            file_path=file_path,
            line_number=line_number,
            category=category,
            qualified_name=qualified_name,
            module_path=module_path,
            visibility=visibility,
            documentation=documentation,
            signature=signature
        )
    
    def add_dependency(
        self,
        source_symbol: str,
        target_symbol: str,
        dependency_type: str = "reference",
        source_file: str = "",
        source_line: int = 0
    ) -> bool:
        """Add a dependency between two symbols."""
        self._added_edges.add((source_symbol, target_symbol))
        return self._graph.add_dependency(
            source_symbol=source_symbol,
            target_symbol=target_symbol,
            dependency_type=dependency_type,
            source_file=source_file,
            source_line=source_line
        )
    
    def remove_symbol(self, symbol_id: str) -> bool:
        """Remove a symbol from the graph."""
        self._removed_symbols.add(symbol_id)
        return self._graph.remove_symbol(symbol_id)
    
    def remove_dependency(self, source_symbol: str, target_symbol: str) -> bool:
        """Remove a dependency between two symbols."""
        self._removed_edges.add((source_symbol, target_symbol))
        return self._graph.remove_dependency(source_symbol, target_symbol)
    
    def to_dependency_graph(self) -> "DependencyGraph":
        """Convert to a DependencyGraph dataclass."""
        return self._graph.to_dependency_graph()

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