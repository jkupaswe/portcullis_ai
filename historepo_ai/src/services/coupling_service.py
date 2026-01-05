"""
Temporal Coupling Analysis Service.
Builds a graph of file co-occurrences to predict impact of changes.

Improvements to reduce noise from large commits and project setup:
- Filters out commits touching too many files (default: >15 files)
- Requires minimum commit history for meaningful coupling (default: >=3 commits)
- Weights recent commits higher than older ones (time decay)
"""
import os
import sys
import math
from datetime import datetime, timezone

# Ensure src is in path for absolute imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typing import Any, Dict, List, Optional, Set, Tuple
from dataclasses import dataclass, field
from collections import defaultdict

# Try rustworkx first, fall back to networkx
try:
    import rustworkx as rx
    HAS_RUSTWORKX = True
except ImportError:
    HAS_RUSTWORKX = False
    rx = None

try:
    import networkx as nx
    HAS_NETWORKX = True
except ImportError:
    HAS_NETWORKX = False
    nx = None

HAS_GRAPH_LIBRARY = HAS_RUSTWORKX or HAS_NETWORKX

from services.git_service import GitService
from storage.base_store import BaseStore


@dataclass
class CouplingResult:
    """Result of coupling analysis for a file."""
    file_path: str
    coupled_files: List[Dict[str, any]]
    total_commits: int
    coupling_strength: float
    warning_files: List[str] = None  # Files with high coupling that need attention
    # Metadata about analysis quality
    analyzed_commits: int = 0  # Commits actually used (after filtering)
    skipped_large_commits: int = 0  # Commits skipped due to too many files
    insufficient_history: bool = False  # True if file doesn't meet min commit threshold

    def __post_init__(self):
        if self.warning_files is None:
            self.warning_files = []


class CouplingService:
    """
    Analyzes temporal coupling between files.

    Temporal coupling = files that frequently change together.
    High coupling suggests implicit dependencies that aren't visible in imports.

    Quality improvements:
    - max_files_per_commit: Ignores commits touching too many files (bulk changes)
    - min_commits_threshold: Only considers files with sufficient history
    - recency_weight: Weights recent commits higher than older ones
    """

    def __init__(
        self,
        git_service: GitService,
        store: BaseStore,
        coupling_threshold: float = 0.7,  # 70% co-occurrence = coupled
        max_files_per_commit: int = 15,   # Ignore commits touching more files (likely bulk changes)
        min_commits_threshold: int = 3,   # Files need at least N commits for meaningful coupling
        recency_half_life_days: int = 180  # Commits lose half their weight after N days
    ):
        self.git_service = git_service
        self.store = store
        self.coupling_threshold = coupling_threshold
        self.max_files_per_commit = max_files_per_commit
        self.min_commits_threshold = min_commits_threshold
        self.recency_half_life_days = recency_half_life_days
        self.repo_id = git_service.repo_path

        if not HAS_GRAPH_LIBRARY:
            raise ImportError(
                "rustworkx or networkx is required for coupling analysis. "
                "Install with: pip install rustworkx"
            )

        # Use rustworkx if available, otherwise networkx
        self._use_rustworkx = HAS_RUSTWORKX

        if self._use_rustworkx:
            self._graph: Optional[rx.PyGraph] = None
            self._node_to_idx: Dict[str, int] = {}
            self._idx_to_node: Dict[int, str] = {}
        else:
            self._graph: Optional[nx.Graph] = None

        self._file_commit_count: Dict[str, int] = {}
        self._file_weighted_count: Dict[str, float] = {}  # Weighted by recency
        self._co_occurrence: Dict[Tuple[str, str], float] = defaultdict(float)  # Now weighted
        self._skipped_large_commits: int = 0
        self._analyzed_commits: int = 0

    def _calculate_recency_weight(self, commit_date: datetime) -> float:
        """
        Calculate time-decay weight for a commit.

        Uses exponential decay: weight = 0.5^(days_old / half_life)
        - A commit from today has weight 1.0
        - A commit from half_life days ago has weight 0.5
        - A commit from 2*half_life days ago has weight 0.25
        """
        now = datetime.now(timezone.utc)
        # Handle timezone-naive datetimes
        if commit_date.tzinfo is None:
            commit_date = commit_date.replace(tzinfo=timezone.utc)
        days_old = (now - commit_date).days
        if days_old < 0:
            days_old = 0
        return math.pow(0.5, days_old / self.recency_half_life_days)

    async def build_coupling_graph(self, max_commits: int = 500, force_rebuild: bool = False):
        """Build the temporal coupling graph from commit history.

        Args:
            max_commits: Maximum number of commits to analyze
            force_rebuild: If True, ignore cached graph and rebuild from scratch
        """
        # Check if we have a cached graph (skip if force_rebuild)
        cached = await self.store.get_coupling_graph(self.repo_id)
        if not force_rebuild and cached and "_graph_edges" in cached:
            if self._use_rustworkx:
                self._graph = rx.PyGraph()
                self._node_to_idx = {}
                self._idx_to_node = {}
                for node in cached.get("_nodes", []):
                    idx = self._graph.add_node(node)
                    self._node_to_idx[node] = idx
                    self._idx_to_node[idx] = node
                for edge in cached.get("_graph_edges", []):
                    source_idx = self._node_to_idx.get(edge["source"])
                    target_idx = self._node_to_idx.get(edge["target"])
                    if source_idx is not None and target_idx is not None:
                        self._graph.add_edge(
                            source_idx, target_idx,
                            {"weight": edge["weight"], "co_occurrences": edge["co_occurrences"]}
                        )
            else:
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
            # Restore analysis metadata from cache
            self._analyzed_commits = cached.get("_analyzed_commits", 0)
            self._skipped_large_commits = cached.get("_skipped_large_commits", 0)
            return self._graph
        
        # Build fresh graph
        if self._use_rustworkx:
            self._graph = rx.PyGraph()
            self._node_to_idx = {}
            self._idx_to_node = {}
        else:
            self._graph = nx.Graph()

        self._file_commit_count = defaultdict(int)
        self._file_weighted_count = defaultdict(float)
        self._co_occurrence = defaultdict(float)  # Now stores weighted co-occurrence
        self._skipped_large_commits = 0
        self._analyzed_commits = 0

        commits = self.git_service.get_commit_history(limit=max_commits)

        for commit in commits:
            # Get files changed in this commit
            changed_files = list(commit.stats.files.keys())

            # Filter out non-code files
            changed_files = [
                f for f in changed_files
                if not self._should_ignore_file(f)
            ]

            # IMPROVEMENT 1: Skip commits that touch too many files
            # These are likely bulk changes (initial commit, refactoring, etc.)
            if len(changed_files) > self.max_files_per_commit:
                self._skipped_large_commits += 1
                continue

            self._analyzed_commits += 1

            # IMPROVEMENT 3: Calculate recency weight for this commit
            commit_date = commit.committed_datetime
            recency_weight = self._calculate_recency_weight(commit_date)

            # Update individual file counts (both raw and weighted)
            for file in changed_files:
                self._file_commit_count[file] += 1
                self._file_weighted_count[file] += recency_weight
                if self._use_rustworkx:
                    if file not in self._node_to_idx:
                        idx = self._graph.add_node(file)
                        self._node_to_idx[file] = idx
                        self._idx_to_node[idx] = file
                else:
                    if not self._graph.has_node(file):
                        self._graph.add_node(file)

            # Update co-occurrence counts with recency weight
            for i, file_a in enumerate(changed_files):
                for file_b in changed_files[i+1:]:
                    pair = tuple(sorted([file_a, file_b]))
                    self._co_occurrence[pair] += recency_weight

        # Add edges with coupling strength
        for (file_a, file_b), weighted_co_count in self._co_occurrence.items():
            # Use weighted counts for coupling strength calculation
            min_weighted = min(
                self._file_weighted_count[file_a],
                self._file_weighted_count[file_b]
            )
            if min_weighted > 0:
                coupling_strength = weighted_co_count / min_weighted
                # Cap at 1.0 (can exceed due to floating point)
                coupling_strength = min(coupling_strength, 1.0)
                if coupling_strength >= 0.1:  # Only add edges with >= 10% coupling
                    if self._use_rustworkx:
                        idx_a = self._node_to_idx.get(file_a)
                        idx_b = self._node_to_idx.get(file_b)
                        if idx_a is not None and idx_b is not None:
                            self._graph.add_edge(
                                idx_a, idx_b,
                                {"weight": coupling_strength, "co_occurrences": weighted_co_count}
                            )
                    else:
                        self._graph.add_edge(
                            file_a,
                            file_b,
                            weight=coupling_strength,
                            co_occurrences=weighted_co_count
                        )
        
        # Cache the graph
        await self._save_graph_to_store()
        
        return self._graph
    
    async def _save_graph_to_store(self) -> None:
        """Save the coupling graph to storage."""
        if self._graph is None:
            return
        
        if self._use_rustworkx:
            nodes = list(self._node_to_idx.keys())
            edges = []
            for edge_idx in self._graph.edge_indices():
                endpoints = self._graph.get_edge_endpoints_by_index(edge_idx)
                if endpoints:
                    source_idx, target_idx = endpoints
                    if source_idx in self._idx_to_node and target_idx in self._idx_to_node:
                        edge_data = self._graph.get_edge_data_by_index(edge_idx)
                        edges.append({
                            "source": self._idx_to_node[source_idx],
                            "target": self._idx_to_node[target_idx],
                            "weight": edge_data.get("weight", 0) if edge_data else 0,
                            "co_occurrences": edge_data.get("co_occurrences", 0) if edge_data else 0
                        })
        else:
            nodes = list(self._graph.nodes())
            edges = [
                {
                    "source": u,
                    "target": v,
                    "weight": d.get("weight", 0),
                    "co_occurrences": d.get("co_occurrences", 0)
                }
                for u, v, d in self._graph.edges(data=True)
            ]
        
        await self.store.save_coupling_graph(
            self.repo_id,
            {
                "_nodes": nodes,
                "_graph_edges": edges,
                "_file_counts": dict(self._file_commit_count),
                "_analyzed_commits": self._analyzed_commits,
                "_skipped_large_commits": self._skipped_large_commits
            }
        )
    
    def _should_ignore_file(self, file_path: str) -> bool:
        """Check if a file should be ignored in coupling analysis."""
        ignore_patterns = [
            '.git/', 'node_modules/', '__pycache__/', '.pyc',
            '.lock', 'package-lock.json', 'yarn.lock',
            '.min.js', '.min.css', '.map',
            'dist/', 'build/', '.egg-info/',
            '.md', '.txt', '.rst', '.json', '.yaml', '.yml',
            '.png', '.jpg', '.gif', '.svg', '.ico',
        ]
        return any(pattern in file_path for pattern in ignore_patterns)
    
    async def get_coupled_files(
        self,
        file_path: str,
        threshold: Optional[float] = None
    ) -> List[Dict[str, any]]:
        """Get files that are temporally coupled with the given file.

        IMPROVEMENT 2: Only returns coupling for files that meet min_commits_threshold.
        Files with insufficient history are excluded as their coupling isn't meaningful.
        """
        if not self._graph:
            await self.build_coupling_graph()

        if threshold is None:
            threshold = self.coupling_threshold

        if self._use_rustworkx:
            if file_path not in self._node_to_idx:
                return []

            idx = self._node_to_idx[file_path]
            coupled = []

            for neighbor_idx in self._graph.neighbors(idx):
                if neighbor_idx not in self._idx_to_node:
                    continue
                neighbor = self._idx_to_node[neighbor_idx]

                # IMPROVEMENT 2: Skip files with insufficient commit history
                neighbor_commits = self._file_commit_count.get(neighbor, 0)
                if neighbor_commits < self.min_commits_threshold:
                    continue

                edge_data = self._graph.get_edge_data(idx, neighbor_idx)
                weight = edge_data.get("weight", 0) if edge_data else 0

                if weight >= threshold:
                    coupled.append({
                        "file": neighbor,
                        "coupling_strength": weight,
                        "co_occurrences": edge_data.get("co_occurrences", 0) if edge_data else 0,
                        "neighbor_commits": neighbor_commits  # Include for transparency
                    })
        else:
            if file_path not in self._graph:
                return []

            coupled = []
            for neighbor in self._graph.neighbors(file_path):
                # IMPROVEMENT 2: Skip files with insufficient commit history
                neighbor_commits = self._file_commit_count.get(neighbor, 0)
                if neighbor_commits < self.min_commits_threshold:
                    continue

                edge_data = self._graph.edges[file_path, neighbor]
                weight = edge_data.get("weight", 0)

                if weight >= threshold:
                    coupled.append({
                        "file": neighbor,
                        "coupling_strength": weight,
                        "co_occurrences": edge_data.get("co_occurrences", 0),
                        "neighbor_commits": neighbor_commits
                    })

        return sorted(coupled, key=lambda x: x["coupling_strength"], reverse=True)
    
    def get_graph_stats(self) -> Dict[str, Any]:
        """Get statistics about the coupling graph."""
        if self._graph is None:
            return {
                "total_files": 0,
                "total_coupling_edges": 0,
                "average_coupling": 0.0,
                "most_coupled_files": []
            }
        
        if self._use_rustworkx:
            total_files = self._graph.num_nodes()
            total_edges = self._graph.num_edges()
            
            # Calculate average coupling from edge weights
            total_weight = 0.0
            for edge_idx in self._graph.edge_indices():
                edge_data = self._graph.get_edge_data_by_index(edge_idx)
                if edge_data:
                    total_weight += edge_data.get("weight", 0)
            
            average_coupling = total_weight / total_edges if total_edges > 0 else 0.0
            
            # Find most coupled files (by degree)
            degrees = []
            for idx in self._graph.node_indices():
                if idx in self._idx_to_node:
                    degree = self._graph.degree(idx)
                    degrees.append((self._idx_to_node[idx], degree))
            
            degrees.sort(key=lambda x: x[1], reverse=True)
            most_coupled = degrees[:10]
        else:
            total_files = self._graph.number_of_nodes()
            total_edges = self._graph.number_of_edges()
            
            # Calculate average coupling from edge weights
            total_weight = sum(
                data.get("weight", 0) 
                for _, _, data in self._graph.edges(data=True)
            )
            average_coupling = total_weight / total_edges if total_edges > 0 else 0.0
            
            # Find most coupled files (by degree)
            degrees = [(node, self._graph.degree(node)) for node in self._graph.nodes()]
            degrees.sort(key=lambda x: x[1], reverse=True)
            most_coupled = degrees[:10]
        
        return {
            "total_files": total_files,
            "total_coupling_edges": total_edges,
            "average_coupling": average_coupling,
            "most_coupled_files": most_coupled
        }
    
    async def analyze_impact(self, file_path: str) -> CouplingResult:
        """Analyze the impact of changing a file based on temporal coupling.

        Returns a CouplingResult with metadata about analysis quality:
        - analyzed_commits: Number of commits used (after filtering large commits)
        - skipped_large_commits: Number of commits skipped (too many files)
        - insufficient_history: True if the target file has < min_commits_threshold
        """
        coupled_files = await self.get_coupled_files(file_path)

        total_commits = self._file_commit_count.get(file_path, 0)
        avg_coupling = (
            sum(f["coupling_strength"] for f in coupled_files) / len(coupled_files)
            if coupled_files else 0.0
        )

        # Check if target file has insufficient history for meaningful analysis
        insufficient_history = total_commits < self.min_commits_threshold

        # Identify warning files: highly coupled files (>= 80% coupling) that need attention
        # Note: coupling_strength is a decimal (0.0-1.0), so 80% = 0.80
        warning_threshold = 0.80
        warning_files = [
            cf["file"] for cf in coupled_files
            if cf.get("coupling_strength", 0) >= warning_threshold
        ]

        return CouplingResult(
            file_path=file_path,
            coupled_files=coupled_files,
            total_commits=total_commits,
            coupling_strength=avg_coupling,
            warning_files=warning_files,
            analyzed_commits=self._analyzed_commits,
            skipped_large_commits=self._skipped_large_commits,
            insufficient_history=insufficient_history
        )