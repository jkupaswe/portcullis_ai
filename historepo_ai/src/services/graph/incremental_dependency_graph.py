"""
Incremental Dependency Graph - Copy + Patch approach for per-commit graphs.

Each commit gets its own clean graph snapshot that only contains
symbols and dependencies that exist at that exact point in time.
"""
import sys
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
            f"Δ: +{len(self.symbols_added)} -{len(self.symbols_removed)} "
            f"~{len(self.symbols_modified)} symbols, "
            f"+{len(self.dependencies_added)} -{len(self.dependencies_removed)} deps"
        )


class IncrementalDependencyGraph:
    """
    Incremental dependency graph with copy-on-write semantics.
    
    Instead of rebuilding from scratch for each commit, this:
    1. Copies the previous commit's graph (shallow copy of structure)
    2. Applies the delta (adds, removes, modifies)
    3. Produces a clean per-commit snapshot
    
    This gives you:
    - O(changed symbols) construction instead of O(all symbols)
    - Accurate per-commit hotspot detection
    - Accurate per-commit circular dependency detection
    - Accurate impact analysis at any point in history
    """
    
    def __init__(
        self, 
        commit_hash: str,
        base_graph: Optional[RustworkxDependencyGraph] = None
    ):
        """
        Initialize an incremental graph.
        
        Args:
            commit_hash: The commit this graph represents
            base_graph: Optional previous graph to copy from
        """
        self.commit_hash = commit_hash
        
        if base_graph is not None:
            # Deep copy the base graph
            self._graph = self._deep_copy_graph(base_graph)
            self._graph.commit_hash = commit_hash
        else:
            # Start fresh
            self._graph = create_dependency_graph(commit_hash)
        
        # Track what changed in this graph vs base
        self._added_symbols: Set[str] = set()
        self._removed_symbols: Set[str] = set()
        self._modified_symbols: Set[str] = set()
        self._added_edges: Set[Tuple[str, str]] = set()
        self._removed_edges: Set[Tuple[str, str]] = set()
    
    def _deep_copy_graph(self, source: RustworkxDependencyGraph) -> RustworkxDependencyGraph:
        """Create a deep copy of a RustworkxDependencyGraph."""
        # Serialize and deserialize for a clean deep copy
        data = source.to_dict()
        new_graph = RustworkxDependencyGraph.from_dict(data)
        return new_graph
    
    @property
    def graph(self) -> RustworkxDependencyGraph:
        """Access the underlying graph."""
        return self._graph
    
    @property
    def total_nodes(self) -> int:
        return self._graph.total_nodes
    
    @property
    def total_edges(self) -> int:
        return self._graph.total_edges

    def apply_delta(self, delta: GraphDelta) -> "IncrementalDependencyGraph":
        """
        Apply a delta to this graph, mutating it in place.
        
        Operations are applied in order:
        1. Remove deleted symbols (and all their edges)
        2. Add new symbols
        3. Update modified symbols
        4. Remove deleted dependencies
        5. Add new dependencies
        
        Args:
            delta: The changes to apply
            
        Returns:
            self for chaining
        """
        # 1. Remove deleted symbols (removes all connected edges too)
        for sym in delta.symbols_removed:
            symbol_id = sym.symbol_id
            if self._graph.has_symbol(symbol_id):
                self._graph.remove_symbol(symbol_id)
                self._removed_symbols.add(symbol_id)
        
        # 2. Add new symbols
        for snap in delta.symbols_added:
            self._add_symbol_from_snapshot(snap)
            self._added_symbols.add(snap.symbol_id)
        
        # 3. Update modified symbols (change node attributes)
        for before, after in delta.symbols_modified:
            self._update_symbol(after)
            self._modified_symbols.add(after.symbol_id)
        
        # 4. Remove deleted dependencies
        for edge in delta.dependencies_removed:
            src, tgt = edge.source_symbol, edge.target_symbol
            # Always track the removal in _removed_edges
            self._removed_edges.add((src, tgt))
            # Actually remove from graph if it exists
            if self._graph.has_dependency(src, tgt):
                self._graph.remove_dependency(src, tgt)
        
        
        # 5. Add new dependencies
        for edge in delta.dependencies_added:
            src, tgt = edge.source_symbol, edge.target_symbol
            # Ensure both endpoints exist
            if not self._graph.has_symbol(src):
                # Create minimal node for source
                self._graph.add_symbol(
                    symbol_id=src,
                    name=self._extract_display_name(src),
                    kind="unknown"
                )
            if not self._graph.has_symbol(tgt):
                # Create minimal node for target
                self._graph.add_symbol(
                    symbol_id=tgt,
                    name=self._extract_display_name(tgt),
                    kind="unknown"
                )
            
            self._graph.add_dependency(
                source_symbol=src,
                target_symbol=tgt,
                dependency_type=edge.dependency_type,
                first_seen=edge.first_seen or self.commit_hash,
                last_seen=edge.last_seen or self.commit_hash,
                strength=edge.strength,
                source_file=edge.source_file,
                target_display_name=edge.target_display_name,
                target_qualified_name=edge.target_qualified_name,
                target_category=edge.target_category
            )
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
            qualified_name=snap.qualified_name,
            visibility=snap.visibility,
            documentation=snap.documentation
        )
    
    def _update_symbol(self, snap: SymbolSnapshot):
        """Update an existing symbol's attributes."""
        if not self._graph.has_symbol(snap.symbol_id):
            # Symbol doesn't exist, add it
            self._add_symbol_from_snapshot(snap)
            return
        
        # Get current data and update
        idx = self._graph._symbol_to_idx.get(snap.symbol_id)
        if idx is not None:
            current_data = self._graph._graph.get_node_data(idx)
            if current_data:
                current_data["display_name"] = snap.name
                current_data["kind"] = snap.kind
                current_data["file_path"] = snap.file_path
                current_data["line_number"] = snap.line_number
                current_data["qualified_name"] = snap.qualified_name
                current_data["visibility"] = snap.visibility
                current_data["documentation"] = snap.documentation
    
    def _extract_display_name(self, symbol_id: str) -> str:
        """Extract a display name from a SCIP symbol ID."""
        if not symbol_id:
            return "unknown"
        
        parts = symbol_id.split('/')
        if parts:
            last_part = parts[-1]
            # Remove descriptor suffix like (params). or #
            for suffix in ['().', '.', '#', '(']:
                if suffix in last_part:
                    last_part = last_part.split(suffix)[0]
            return last_part or "unknown"
        return "unknown"
    
    # ==================== Delegation to underlying graph ====================
    
    def find_hotspots(self, threshold_std: float = 2.0) -> List[str]:
        """Find hotspots in this graph snapshot."""
        return self._graph.find_hotspots(threshold_std)
    
    def find_circular_dependencies(self, limit: int = 50) -> List[Tuple[str, str]]:
        """Find circular dependencies in this graph snapshot."""
        return self._graph.find_circular_dependencies(limit)
    
    def analyze_impact(self, symbol_id: str):
        """Analyze impact of changing a symbol in this snapshot."""
        return self._graph.analyze_impact(symbol_id)
    
    def get_dependents(self, symbol_id: str) -> List[str]:
        """Get symbols that depend on this symbol in this snapshot."""
        return self._graph.get_dependents(symbol_id)
    
    def get_dependencies(self, symbol_id: str) -> List[str]:
        """Get symbols this symbol depends on in this snapshot."""
        return self._graph.get_dependencies(symbol_id)
    
    def get_centrality(self, centrality_type: str = "in_degree") -> Dict[str, float]:
        """Get centrality scores for all symbols in this snapshot."""
        return self._graph.get_centrality(centrality_type)
    
    def get_coupling_metrics(self):
        """Get coupling metrics for this graph snapshot."""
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
        """Serialize to dictionary for storage."""
        base_dict = self._graph.to_dict()
        base_dict["commit_hash"] = self.commit_hash
        base_dict["_meta"] = {
            "added_symbols": list(self._added_symbols),
            "removed_symbols": list(self._removed_symbols),
            "modified_symbols": list(self._modified_symbols),
            "added_edges": list(self._added_edges),
            "removed_edges": list(self._removed_edges)
        }
        return base_dict
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "IncrementalDependencyGraph":
        """Deserialize from dictionary."""
        commit_hash = data.get("commit_hash", "")
        
        # Create instance without base graph
        instance = cls(commit_hash=commit_hash, base_graph=None)
        
        # Restore the underlying graph
        instance._graph = RustworkxDependencyGraph.from_dict(data)
        instance._graph.commit_hash = commit_hash
        
        # Restore metadata if present
        meta = data.get("_meta", {})
        instance._added_symbols = set(meta.get("added_symbols", []))
        instance._removed_symbols = set(meta.get("removed_symbols", []))
        instance._modified_symbols = set(meta.get("modified_symbols", []))
        instance._added_edges = set(tuple(e) for e in meta.get("added_edges", []))
        instance._removed_edges = set(tuple(e) for e in meta.get("removed_edges", []))
        
        return instance
    
    def get_change_summary(self) -> Dict[str, Any]:
        """Get summary of changes from base graph."""
        return {
            "commit_hash": self.commit_hash,
            "added_symbols": len(self._added_symbols),
            "removed_symbols": len(self._removed_symbols),
            "modified_symbols": len(self._modified_symbols),
            "added_edges": len(self._added_edges),
            "removed_edges": len(self._removed_edges),
            "total_nodes": self.total_nodes,
            "total_edges": self.total_edges
        }


def create_incremental_graph(
    commit_hash: str,
    base_graph: Optional[RustworkxDependencyGraph] = None
) -> IncrementalDependencyGraph:
    """Factory function to create an incremental graph."""
    return IncrementalDependencyGraph(commit_hash, base_graph)