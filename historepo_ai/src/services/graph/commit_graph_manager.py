"""
Commit Graph Manager - Manages per-commit dependency graph snapshots.

This provides the infrastructure for accurate point-in-time analysis:
- Each commit has its own clean graph snapshot
- Graphs are built incrementally (copy + patch)
- Historical graphs can be queried for any analysis
"""
import sys
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from datetime import datetime

from .dependency_graph import RustworkxDependencyGraph, create_dependency_graph
from .incremental_dependency_graph import (
    IncrementalDependencyGraph, 
    GraphDelta, 
    create_incremental_graph
)
from models.temporal_schemas import SymbolSnapshot, DependencyEdge
from storage.scip_store import SCIPStore


@dataclass
class CommitGraphInfo:
    """Metadata about a commit's graph."""
    commit_hash: str
    total_nodes: int
    total_edges: int
    hotspot_count: int
    circular_dep_count: int
    built_at: datetime = field(default_factory=datetime.now)


class CommitGraphManager:
    """
    Manages per-commit dependency graph snapshots.
    
    Key responsibilities:
    1. Build graphs incrementally from deltas
    2. Cache and persist per-commit graphs
    3. Provide query API for historical analysis
    4. Track graph evolution metadata
    """
    
    def __init__(self, repo_id: str, store: SCIPStore):
        self.repo_id = repo_id
        self.store = store
        
        # In-memory cache of recent graphs (LRU-style)
        self._graph_cache: Dict[str, IncrementalDependencyGraph] = {}
        self._cache_max_size = 10  # Keep last N graphs in memory
        self._cache_order: List[str] = []  # Track access order
        
        # Metadata about all graphs
        self._graph_info: Dict[str, CommitGraphInfo] = {}
    
    async def build_graph_incrementally(
        self,
        commit_hash: str,
        base_commit: Optional[str],
        delta: GraphDelta
    ) -> IncrementalDependencyGraph:
        """
        Build a graph for a commit using incremental construction.
        
        Args:
            commit_hash: The commit to build graph for
            base_commit: Previous commit to copy from (or None for first commit)
            delta: Changes from base_commit to commit_hash
            
        Returns:
            Clean per-commit graph snapshot
        """
        print(f"[CommitGraphManager] Building graph for {commit_hash[:8]}", file=sys.stderr)
        
        # Get base graph if we have one
        base_graph = None
        if base_commit:
            base_graph = await self._get_graph(base_commit)
            if base_graph:
                print(f"[CommitGraphManager]   Base: {base_commit[:8]} "
                      f"({base_graph.total_nodes} nodes, {base_graph.total_edges} edges)", 
                      file=sys.stderr)
        
        # Create incremental graph (copies base if provided)
        graph = create_incremental_graph(
            commit_hash=commit_hash,
            base_graph=base_graph.graph if base_graph else None
        )
        
        # Apply the delta
        if delta.has_changes:
            graph.apply_delta(delta)
            print(f"[CommitGraphManager]   Applied delta: {delta.summary()}", file=sys.stderr)
        
        print(f"[CommitGraphManager]   Result: {graph.total_nodes} nodes, "
              f"{graph.total_edges} edges", file=sys.stderr)
        
        # Cache and persist
        await self._cache_graph(commit_hash, graph)
        await self._persist_graph(commit_hash, graph)
        
        return graph
    
    async def build_graph_from_scratch(
        self,
        commit_hash: str,
        symbols: Dict[str, SymbolSnapshot],
        dependencies: List[DependencyEdge]
    ) -> IncrementalDependencyGraph:
        """
        Build a graph from scratch (for first commit or cache miss).
        
        Args:
            commit_hash: The commit to build graph for
            symbols: All symbols at this commit
            dependencies: All dependencies at this commit
            
        Returns:
            Clean per-commit graph snapshot
        """
        print(f"[CommitGraphManager] Building graph from scratch for {commit_hash[:8]}", 
              file=sys.stderr)
        
        graph = create_incremental_graph(commit_hash=commit_hash, base_graph=None)
        
        # Add all symbols
        for sym_id, snap in symbols.items():
            graph._add_symbol_from_snapshot(snap)
        
        # Add all dependencies
        for edge in dependencies:
            if not graph.has_symbol(edge.source_symbol):
                graph._graph.add_symbol(
                    symbol_id=edge.source_symbol,
                    name=graph._extract_display_name(edge.source_symbol)
                )
            if not graph.has_symbol(edge.target_symbol):
                graph._graph.add_symbol(
                    symbol_id=edge.target_symbol,
                    name=edge.target_display_name or graph._extract_display_name(edge.target_symbol)
                )
            
            graph._graph.add_dependency(
                source_symbol=edge.source_symbol,
                target_symbol=edge.target_symbol,
                dependency_type=edge.dependency_type,
                first_seen=edge.first_seen,
                last_seen=edge.last_seen,
                source_file=edge.source_file,
                target_display_name=edge.target_display_name
            )
        
        print(f"[CommitGraphManager]   Result: {graph.total_nodes} nodes, "
              f"{graph.total_edges} edges", file=sys.stderr)
        
        # Cache and persist
        await self._cache_graph(commit_hash, graph)
        await self._persist_graph(commit_hash, graph)
        
        return graph
    
    async def get_graph_at_commit(
        self, 
        commit_hash: str
    ) -> Optional[IncrementalDependencyGraph]:
        """
        Get the graph snapshot at a specific commit.
        
        This is the primary query method for historical analysis.
        """
        return await self._get_graph(commit_hash)
    
    async def get_hotspots_at_commit(
        self, 
        commit_hash: str,
        threshold_std: float = 2.0
    ) -> List[str]:
        """Get hotspots at a specific point in history."""
        graph = await self._get_graph(commit_hash)
        if not graph:
            return []
        return graph.find_hotspots(threshold_std)
    
    async def get_circular_deps_at_commit(
        self, 
        commit_hash: str,
        limit: int = 50
    ) -> List[Tuple[str, str]]:
        """Get circular dependencies at a specific point in history."""
        graph = await self._get_graph(commit_hash)
        if not graph:
            return []
        return graph.find_circular_dependencies(limit)
    
    async def analyze_impact_at_commit(
        self, 
        commit_hash: str,
        symbol_id: str
    ) -> Optional[Any]:
        """Analyze impact of changing a symbol at a specific point in history."""
        graph = await self._get_graph(commit_hash)
        if not graph:
            return None
        return graph.analyze_impact(symbol_id)
    
    async def get_dependents_at_commit(
        self,
        commit_hash: str,
        symbol_id: str
    ) -> List[str]:
        """Get dependents of a symbol at a specific point in history."""
        graph = await self._get_graph(commit_hash)
        if not graph:
            return []
        return graph.get_dependents(symbol_id)
    
    async def find_when_circular_dep_appeared(
        self,
        source: str,
        target: str,
        commits: List[str]
    ) -> Optional[str]:
        """
        Binary search to find when a circular dependency first appeared.
        
        Args:
            source: Source symbol of the circular dep
            target: Target symbol of the circular dep
            commits: Chronologically ordered list of commits to search
            
        Returns:
            Commit hash where the circular dep first appeared, or None
        """
        def has_circular_dep(graph: IncrementalDependencyGraph) -> bool:
            if not graph.has_symbol(source) or not graph.has_symbol(target):
                return False
            # Check if both directions exist
            deps_from_source = graph.get_dependencies(source)
            deps_from_target = graph.get_dependencies(target)
            return target in deps_from_source and source in deps_from_target
        
        # Binary search
        lo, hi = 0, len(commits) - 1
        result = None
        
        while lo <= hi:
            mid = (lo + hi) // 2
            graph = await self._get_graph(commits[mid])
            
            if graph and has_circular_dep(graph):
                result = commits[mid]
                hi = mid - 1  # Search earlier
            else:
                lo = mid + 1  # Search later
        
        return result
    
    async def compare_graphs(
        self,
        commit_a: str,
        commit_b: str
    ) -> Dict[str, Any]:
        """
        Compare two commit graphs to see what changed.
        
        Returns detailed diff of symbols and dependencies.
        """
        graph_a = await self._get_graph(commit_a)
        graph_b = await self._get_graph(commit_b)
        
        if not graph_a or not graph_b:
            return {"error": "One or both graphs not found"}
        
        # Get symbol sets
        symbols_a = set(sym_id for sym_id, _ in graph_a.graph.iter_symbols())
        symbols_b = set(sym_id for sym_id, _ in graph_b.graph.iter_symbols())
        
        # Get edge sets
        edges_a = set((s, t) for s, t, _ in graph_a.graph.iter_dependencies())
        edges_b = set((s, t) for s, t, _ in graph_b.graph.iter_dependencies())
        
        return {
            "commit_a": commit_a,
            "commit_b": commit_b,
            "symbols": {
                "only_in_a": len(symbols_a - symbols_b),
                "only_in_b": len(symbols_b - symbols_a),
                "common": len(symbols_a & symbols_b),
                "added": list(symbols_b - symbols_a)[:20],
                "removed": list(symbols_a - symbols_b)[:20]
            },
            "dependencies": {
                "only_in_a": len(edges_a - edges_b),
                "only_in_b": len(edges_b - edges_a),
                "common": len(edges_a & edges_b)
            },
            "metrics": {
                "a": {
                    "nodes": graph_a.total_nodes,
                    "edges": graph_a.total_edges,
                    "hotspots": len(graph_a.find_hotspots())
                },
                "b": {
                    "nodes": graph_b.total_nodes,
                    "edges": graph_b.total_edges,
                    "hotspots": len(graph_b.find_hotspots())
                }
            }
        }
    
    # ==================== Internal Methods ====================
    
    async def _get_graph(self, commit_hash: str) -> Optional[IncrementalDependencyGraph]:
        """Get a graph, checking cache then storage."""
        # Normalize to handle both full and short hashes
        cache_key = commit_hash[:12]
        
        # Check memory cache
        if cache_key in self._graph_cache:
            # Move to end of LRU order
            if cache_key in self._cache_order:
                self._cache_order.remove(cache_key)
            self._cache_order.append(cache_key)
            return self._graph_cache[cache_key]
        
        # Try loading from storage
        graph_data = await self.store.load_commit_graph(self.repo_id, commit_hash)
        if graph_data:
            graph = IncrementalDependencyGraph.from_dict(graph_data)
            await self._cache_graph(commit_hash, graph)
            return graph
        
        return None
    
    async def _cache_graph(self, commit_hash: str, graph: IncrementalDependencyGraph):
        """Add graph to memory cache with LRU eviction."""
        cache_key = commit_hash[:12]
        
        # Evict oldest if at capacity
        while len(self._graph_cache) >= self._cache_max_size and self._cache_order:
            oldest = self._cache_order.pop(0)
            self._graph_cache.pop(oldest, None)
        
        self._graph_cache[cache_key] = graph
        self._cache_order.append(cache_key)
        
        # Update metadata
        self._graph_info[cache_key] = CommitGraphInfo(
            commit_hash=commit_hash,
            total_nodes=graph.total_nodes,
            total_edges=graph.total_edges,
            hotspot_count=len(graph.find_hotspots()),
            circular_dep_count=len(graph.find_circular_dependencies(limit=100))
        )
    
    async def _persist_graph(self, commit_hash: str, graph: IncrementalDependencyGraph):
        """Persist graph to storage."""
        await self.store.save_commit_graph(
            self.repo_id,
            commit_hash,
            graph.to_dict()
        )
    
    def get_cached_graph_info(self) -> List[CommitGraphInfo]:
        """Get metadata about cached graphs."""
        return list(self._graph_info.values())