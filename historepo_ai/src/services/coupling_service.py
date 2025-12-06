"""
Temporal Coupling Analysis Service.
Builds a graph of file co-occurrences to predict impact of changes.
"""
import os
import sys

# Ensure src is in path for absolute imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typing import Dict, List, Optional, Set, Tuple
from dataclasses import dataclass
from collections import defaultdict

try:
    import networkx as nx
    HAS_NETWORKX = True
except ImportError:
    HAS_NETWORKX = False
    nx = None

from services.git_service import GitService
from storage.base_store import BaseStore


@dataclass
class CouplingResult:
    """Result of coupling analysis for a file."""
    file_path: str
    coupled_files: List[Dict[str, any]]
    warning_files: List[str]  # Files that should be checked
    total_commits_analyzed: int


class CouplingService:
    """
    Analyzes temporal coupling between files.
    
    Temporal coupling = files that frequently change together.
    High coupling suggests implicit dependencies that aren't visible in imports.
    """
    
    def __init__(
        self, 
        git_service: GitService, 
        store: BaseStore,
        coupling_threshold: float = 0.7  # 70% co-occurrence = coupled
    ):
        self.git_service = git_service
        self.store = store
        self.coupling_threshold = coupling_threshold
        self.repo_id = git_service.repo_path
        
        if not HAS_NETWORKX:
            raise ImportError(
                "networkx is required for coupling analysis. "
                "Install with: pip install networkx"
            )
        
        self._graph: Optional[nx.Graph] = None
        self._file_commit_count: Dict[str, int] = {}
        self._co_occurrence: Dict[Tuple[str, str], int] = defaultdict(int)
    
    async def build_coupling_graph(self, max_commits: int = 500) -> nx.Graph:
        """
        Build the temporal coupling graph from commit history.
        
        Args:
            max_commits: Maximum number of commits to analyze
            
        Returns:
            NetworkX graph with files as nodes and coupling strength as edges
        """
        # Check if we have a cached graph
        cached = await self.store.get_coupling_graph(self.repo_id)
        if cached and "_graph_edges" in cached:
            self._graph = nx.Graph()
            self._graph.add_nodes_from(cached.get("_nodes", []))
            for edge in cached.get("_graph_edges", []):
                self._graph.add_edge(
                    edge["source"], 
                    edge["target"], 
                    weight=edge["weight"],
                    co_occurrences=edge["co_occurrences"]
                )
            self._file_commit_count = cached.get("_file_counts", {})
            return self._graph
        
        # Build fresh graph
        self._graph = nx.Graph()
        self._file_commit_count = defaultdict(int)
        self._co_occurrence = defaultdict(int)
        
        commits = self.git_service.get_commit_history(limit=max_commits)
        
        for commit in commits:
            # Get files changed in this commit
            changed_files = list(commit.stats.files.keys())
            
            # Filter out non-code files
            changed_files = [
                f for f in changed_files 
                if not self._should_ignore_file(f)
            ]
            
            # Update individual file counts
            for file in changed_files:
                self._file_commit_count[file] += 1
                if not self._graph.has_node(file):
                    self._graph.add_node(file)
            
            # Update co-occurrence counts
            for i, file_a in enumerate(changed_files):
                for file_b in changed_files[i+1:]:
                    pair = tuple(sorted([file_a, file_b]))
                    self._co_occurrence[pair] += 1
        
        # Add edges with coupling strength
        for (file_a, file_b), co_count in self._co_occurrence.items():
            min_commits = min(
                self._file_commit_count[file_a],
                self._file_commit_count[file_b]
            )
            if min_commits > 0:
                coupling_strength = co_count / min_commits
                if coupling_strength >= 0.1:  # Only add edges with >= 10% coupling
                    self._graph.add_edge(
                        file_a, 
                        file_b, 
                        weight=coupling_strength,
                        co_occurrences=co_count
                    )
        
        # Cache the graph
        await self._save_graph_to_store()
        
        return self._graph
    
    async def _save_graph_to_store(self) -> None:
        """Save the coupling graph to storage."""
        if not self._graph:
            return
        
        edges = []
        for u, v, data in self._graph.edges(data=True):
            edges.append({
                "source": u,
                "target": v,
                "weight": data.get("weight", 0),
                "co_occurrences": data.get("co_occurrences", 0)
            })
        
        await self.store.save_coupling_graph(self.repo_id, {
            "_nodes": list(self._graph.nodes()),
            "_graph_edges": edges,
            "_file_counts": dict(self._file_commit_count),
            "total_files": len(self._graph.nodes()),
            "total_edges": len(edges)
        })
    
    def _should_ignore_file(self, file_path: str) -> bool:
        """Check if a file should be ignored in coupling analysis."""
        ignore_patterns = [
            ".lock", ".min.", "package-lock", "yarn.lock",
            ".pyc", "__pycache__", ".git", ".idea", ".vscode",
            "node_modules", "dist/", "build/", ".egg-info"
        ]
        return any(pattern in file_path for pattern in ignore_patterns)
    
    async def get_coupled_files(
        self, 
        file_path: str, 
        threshold: Optional[float] = None
    ) -> List[Dict[str, any]]:
        """
        Get files that are temporally coupled with the given file.
        
        Args:
            file_path: The file to analyze
            threshold: Minimum coupling strength (default: self.coupling_threshold)
            
        Returns:
            List of coupled files with their coupling strength
        """
        if not self._graph:
            await self.build_coupling_graph()
        
        if threshold is None:
            threshold = self.coupling_threshold
        
        if file_path not in self._graph:
            return []
        
        coupled = []
        for neighbor in self._graph.neighbors(file_path):
            edge_data = self._graph.edges[file_path, neighbor]
            weight = edge_data.get("weight", 0)
            
            if weight >= threshold:
                coupled.append({
                    "file": neighbor,
                    "coupling_strength": round(weight * 100, 1),  # As percentage
                    "co_occurrences": edge_data.get("co_occurrences", 0),
                    "file_commits": self._file_commit_count.get(neighbor, 0)
                })
        
        # Sort by coupling strength (descending)
        coupled.sort(key=lambda x: x["coupling_strength"], reverse=True)
        
        return coupled
    
    async def analyze_impact(self, file_path: str) -> CouplingResult:
        """
        Analyze the potential impact of changing a file.
        Checks if coupled files are currently modified in the working tree.
        
        Args:
            file_path: The file being changed
            
        Returns:
            CouplingResult with coupled files and warnings
        """
        coupled_files = await self.get_coupled_files(file_path)
        
        # Get currently modified files in the working tree
        try:
            dirty_files = set()
            if self.git_service.repo.is_dirty():
                # Get unstaged changes
                for item in self.git_service.repo.index.diff(None):
                    dirty_files.add(item.a_path)
                # Get staged changes
                for item in self.git_service.repo.index.diff("HEAD"):
                    dirty_files.add(item.a_path)
        except Exception:
            dirty_files = set()
        
        # Check which coupled files are NOT being modified
        warning_files = []
        for coupled in coupled_files:
            coupled_file = coupled["file"]
            if coupled_file not in dirty_files and coupled["coupling_strength"] >= 70:
                warning_files.append(coupled_file)
        
        return CouplingResult(
            file_path=file_path,
            coupled_files=coupled_files,
            warning_files=warning_files,
            total_commits_analyzed=sum(self._file_commit_count.values()) // 2
        )
    
    def get_graph_stats(self) -> Dict[str, any]:
        """Get statistics about the coupling graph."""
        if not self._graph:
            return {"error": "Graph not built. Call build_coupling_graph() first."}
        
        return {
            "total_files": self._graph.number_of_nodes(),
            "total_coupling_edges": self._graph.number_of_edges(),
            "average_coupling": round(
                sum(d["weight"] for _, _, d in self._graph.edges(data=True)) / 
                max(self._graph.number_of_edges(), 1), 
                3
            ),
            "most_coupled_files": sorted(
                [(n, self._graph.degree(n)) for n in self._graph.nodes()],
                key=lambda x: x[1],
                reverse=True
            )[:10]
        }