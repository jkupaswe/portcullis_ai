"""
Commit Graph Manager - Manages per-commit dependency graph snapshots.

This provides the infrastructure for accurate point-in-time analysis:
- Each commit has its own clean graph snapshot
- Graphs are built incrementally (copy + patch)
- Historical graphs can be queried for any analysis
- Graphs are persisted to storage for later retrieval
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
        
        # Create incremental graph (copies base if provided)
        graph = create_incremental_graph(
            commit_hash=commit_hash,
            base_graph=base_graph.graph if base_graph else None
        )
        
        # Apply the delta
        if delta.has_changes:
            graph.apply_delta(delta)
        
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
            graph._graph.add_symbol(
                symbol_id=sym_id,
                name=snap.name,
                kind=snap.kind,
                file_path=snap.file_path,
                line_number=snap.line_number,
                visibility=snap.visibility,
                qualified_name=snap.qualified_name or "",
                documentation=snap.documentation or ""
            )
        
        # Add all dependencies - use the simplified API (no first_seen/last_seen)
        for edge in dependencies:
            # Extract source_file and source_line if available on the edge
            source_file = getattr(edge, 'file_path', '') or getattr(edge, 'source_file', '') or ''
            source_line = getattr(edge, 'line_number', 0) or getattr(edge, 'source_line', 0) or 0
            
            graph._graph.add_dependency(
                source_symbol=edge.source_symbol,
                target_symbol=edge.target_symbol,
                dependency_type=edge.dependency_type,
                source_file=source_file,
                source_line=source_line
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
        """Analyze impact of a symbol at a specific commit."""
        graph = await self._get_graph(commit_hash)
        if not graph:
            return None
        return graph.analyze_impact(symbol_id)
    
    async def get_dependents_at_commit(
        self,
        commit_hash: str,
        symbol_id: str
    ) -> List[str]:
        """Get dependents of a symbol at a specific commit."""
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
        """Find the first commit where a circular dependency appeared."""
        for commit in commits:
            graph = await self._get_graph(commit)
            if graph:
                circular = graph.find_circular_dependencies()
                for edge in circular:
                    if (edge[0] == source and edge[1] == target) or \
                       (edge[0] == target and edge[1] == source):
                        return commit
        return None
    
    async def compare_graphs(
        self,
        commit_a: str,
        commit_b: str
    ) -> Dict[str, Any]:
        """Compare graphs between two commits."""
        graph_a = await self._get_graph(commit_a)
        graph_b = await self._get_graph(commit_b)
        
        if not graph_a or not graph_b:
            return {"error": "One or both graphs not found"}
        
        return {
            "commit_a": commit_a,
            "commit_b": commit_b,
            "nodes_a": graph_a.total_nodes,
            "nodes_b": graph_b.total_nodes,
            "edges_a": graph_a.total_edges,
            "edges_b": graph_b.total_edges,
            "node_diff": graph_b.total_nodes - graph_a.total_nodes,
            "edge_diff": graph_b.total_edges - graph_a.total_edges
        }
    
    # ==================== Internal Methods ====================
    
    async def _get_graph(self, commit_hash: str) -> Optional[IncrementalDependencyGraph]:
        """Get a graph from cache or storage."""
        # Check memory cache first
        if commit_hash in self._graph_cache:
            # Move to end of LRU order
            if commit_hash in self._cache_order:
                self._cache_order.remove(commit_hash)
            self._cache_order.append(commit_hash)
            return self._graph_cache[commit_hash]
        
        # Try loading from storage
        graph = await self._load_graph_from_storage(commit_hash)
        if graph:
            # Add to cache
            await self._cache_graph(commit_hash, graph)
            return graph
        
        return None
    
    async def _load_graph_from_storage(
        self, 
        commit_hash: str
    ) -> Optional[IncrementalDependencyGraph]:
        """Load a graph from persistent storage."""
        if not self.store:
            return None
        
        try:
            graph_dict = await self.store.load_commit_graph(self.repo_id, commit_hash)
            if not graph_dict:
                return None
            
            # Reconstruct IncrementalDependencyGraph from dict
            graph = IncrementalDependencyGraph.from_dict(graph_dict)
            
            print(f"[CommitGraphManager] Loaded graph from storage for {commit_hash[:8]}: "
                  f"{graph.total_nodes} nodes, {graph.total_edges} edges", file=sys.stderr)
            
            return graph
            
        except Exception as e:
            print(f"[CommitGraphManager] Failed to load graph from storage: {e}", file=sys.stderr)
            return None
    
    async def _cache_graph(self, commit_hash: str, graph: IncrementalDependencyGraph):
        """Add a graph to the memory cache with LRU eviction."""
        # Evict oldest if at capacity
        while len(self._graph_cache) >= self._cache_max_size:
            if self._cache_order:
                oldest = self._cache_order.pop(0)
                self._graph_cache.pop(oldest, None)
        
        self._graph_cache[commit_hash] = graph
        self._cache_order.append(commit_hash)
        
        # Update metadata
        self._graph_info[commit_hash] = CommitGraphInfo(
            commit_hash=commit_hash,
            total_nodes=graph.total_nodes,
            total_edges=graph.total_edges,
            hotspot_count=len(graph.find_hotspots()),
            circular_dep_count=len(graph.find_circular_dependencies())
        )
    
    async def _persist_graph(self, commit_hash: str, graph: IncrementalDependencyGraph):
        """Persist graph to storage for later retrieval."""
        if not self.store:
            print(f"[CommitGraphManager] No store configured, skipping persistence", file=sys.stderr)
            return
        
        try:
            # Serialize the graph to dict
            graph_dict = graph.to_dict()
            
            # Save to storage
            success = await self.store.save_commit_graph(
                self.repo_id, 
                commit_hash, 
                graph_dict
            )
            
            if success:
                print(f"[CommitGraphManager] Persisted graph for {commit_hash[:8]}", file=sys.stderr)
            else:
                print(f"[CommitGraphManager] Failed to persist graph for {commit_hash[:8]}", 
                      file=sys.stderr)
                
        except Exception as e:
            print(f"[CommitGraphManager] Error persisting graph: {e}", file=sys.stderr)
    
    def get_cached_graph_info(self) -> List[CommitGraphInfo]:
        """Get info about all cached graphs."""
        return list(self._graph_info.values())
    
    async def get_persisted_commit_hashes(self) -> List[str]:
        """Get list of commits that have persisted graphs."""
        if not self.store:
            return []
        
        try:
            return await self.store.get_cached_commit_hashes_with_graphs(self.repo_id)
        except Exception as e:
            print(f"[CommitGraphManager] Error getting persisted commits: {e}", file=sys.stderr)
            return []
    
    async def clear_cache(self):
        """Clear the in-memory cache."""
        self._graph_cache.clear()
        self._cache_order.clear()
        self._graph_info.clear()
        print(f"[CommitGraphManager] Cache cleared", file=sys.stderr)
    
    async def preload_graphs(self, commit_hashes: List[str]) -> int:
        """
        Preload graphs from storage into cache.
        
        Returns the number of graphs successfully loaded.
        """
        loaded = 0
        for commit_hash in commit_hashes:
            if commit_hash not in self._graph_cache:
                graph = await self._load_graph_from_storage(commit_hash)
                if graph:
                    await self._cache_graph(commit_hash, graph)
                    loaded += 1
        
        print(f"[CommitGraphManager] Preloaded {loaded} graphs into cache", file=sys.stderr)
        return loaded