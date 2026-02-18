"""
Graph snapshot infrastructure for deep history analysis.

Provides:
- SnapshotMetrics: lightweight metrics extracted once per snapshot
- GraphSnapshot: complete snapshot at a specific commit
- build_snapshot(): SCIP indexing → graph building → metrics → persist
- extract_metrics(): graph → SnapshotMetrics
- EdgeProvenance / compute_edge_provenance(): temporal edge tracking

This data feeds into:
- Cycle evolution (Analysis 3): "which commit introduced this cycle edge"
- Structural reverts (Analysis 5): "these edges disappeared then reappeared"
- Boundary baselines (Analysis 9): "this boundary has existed since commit Y"
"""
import gzip
import json
import os
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional

from .sampler import CommitInfo


# ================================================================
# Data Classes
# ================================================================

@dataclass
class ProjectConfig:
    """Configuration for a single project within a monorepo."""
    name: str                        # Display name, e.g. "historepo_ai"
    path: str                        # Relative path from repo root
    language: str                    # "python" or "typescript"
    indexer: str                     # "scip-python" or "scip-typescript"


@dataclass
class SnapshotMetrics:
    """
    Lightweight metrics extracted from a snapshot.

    Computed once per snapshot at build time. Enables Phase 2 analyses
    (temporal comparisons) WITHOUT loading the full graph into memory.

    Design principle: anything that can be computed from the graph
    and reduced to a scalar, vector, or small matrix belongs here.
    Anything that requires graph traversal at query time does NOT.
    """
    # Counts
    total_nodes: int = 0
    total_edges: int = 0
    node_count_by_kind: Dict[str, int] = field(default_factory=dict)
    edge_count_by_type: Dict[str, int] = field(default_factory=dict)

    # Structural (from Step 0)
    contains_edges: int = 0
    overrides_edges: int = 0
    inheritance_edges: int = 0

    # Package-level
    package_count: int = 0
    cross_package_edges: int = 0

    # Typed edge matrix: (src_pkg, tgt_pkg, edge_type) → count
    # Serialized as list of tuples for JSON compatibility.
    typed_edge_matrix: List[Tuple[str, str, str, int]] = field(default_factory=list)

    # Hotspot symbols (top N by in-degree)
    hotspot_symbols: List[Tuple[str, int]] = field(default_factory=list)

    # Cycle count
    cycle_count: int = 0
    cycle_edges: List[Tuple[str, str]] = field(default_factory=list)

    # Inheritance metrics (from Step 0 enrichment)
    max_inheritance_depth: int = 0
    classes_with_overrides: int = 0
    total_override_methods: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "total_nodes": self.total_nodes,
            "total_edges": self.total_edges,
            "node_count_by_kind": self.node_count_by_kind,
            "edge_count_by_type": self.edge_count_by_type,
            "contains_edges": self.contains_edges,
            "overrides_edges": self.overrides_edges,
            "inheritance_edges": self.inheritance_edges,
            "package_count": self.package_count,
            "cross_package_edges": self.cross_package_edges,
            "typed_edge_matrix": [list(t) for t in self.typed_edge_matrix],
            "hotspot_symbols": [list(t) for t in self.hotspot_symbols],
            "cycle_count": self.cycle_count,
            "cycle_edges": [list(t) for t in self.cycle_edges],
            "max_inheritance_depth": self.max_inheritance_depth,
            "classes_with_overrides": self.classes_with_overrides,
            "total_override_methods": self.total_override_methods,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SnapshotMetrics":
        """Deserialize from dict."""
        return cls(
            total_nodes=data.get("total_nodes", 0),
            total_edges=data.get("total_edges", 0),
            node_count_by_kind=data.get("node_count_by_kind", {}),
            edge_count_by_type=data.get("edge_count_by_type", {}),
            contains_edges=data.get("contains_edges", 0),
            overrides_edges=data.get("overrides_edges", 0),
            inheritance_edges=data.get("inheritance_edges", 0),
            package_count=data.get("package_count", 0),
            cross_package_edges=data.get("cross_package_edges", 0),
            typed_edge_matrix=[tuple(t) for t in data.get("typed_edge_matrix", [])],
            hotspot_symbols=[tuple(t) for t in data.get("hotspot_symbols", [])],
            cycle_count=data.get("cycle_count", 0),
            cycle_edges=[tuple(t) for t in data.get("cycle_edges", [])],
            max_inheritance_depth=data.get("max_inheritance_depth", 0),
            classes_with_overrides=data.get("classes_with_overrides", 0),
            total_override_methods=data.get("total_override_methods", 0),
        )


@dataclass
class GraphSnapshot:
    """A complete graph snapshot at a specific commit."""
    commit_hash: str
    timestamp: Optional[datetime] = None

    # The graph dict (full serialized form for persistence)
    graph_dict: Optional[Dict[str, Any]] = None

    # Lightweight metrics (always computed, cheap to store)
    metrics: Optional[SnapshotMetrics] = None

    # typed_edge_matrix for provenance (shortcut from metrics)
    typed_edge_matrix: Dict[Tuple[str, str, str], int] = field(default_factory=dict)

    # Build metadata
    build_duration_seconds: float = 0.0
    indexer_version: str = ""
    structural_edges_enabled: bool = True
    failed: bool = False
    failure_reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """Serialize snapshot metadata (not the full graph) to dict."""
        return {
            "commit_hash": self.commit_hash,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "metrics": self.metrics.to_dict() if self.metrics else None,
            "typed_edge_matrix": {
                f"{k[0]}|{k[1]}|{k[2]}": v
                for k, v in self.typed_edge_matrix.items()
            },
            "build_duration_seconds": self.build_duration_seconds,
            "indexer_version": self.indexer_version,
            "structural_edges_enabled": self.structural_edges_enabled,
            "failed": self.failed,
            "failure_reason": self.failure_reason,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "GraphSnapshot":
        """Deserialize from dict."""
        ts = data.get("timestamp")
        if ts and isinstance(ts, str):
            ts = datetime.fromisoformat(ts)

        metrics = None
        if data.get("metrics"):
            metrics = SnapshotMetrics.from_dict(data["metrics"])

        # Rebuild typed_edge_matrix from serialized form
        tem = {}
        for key_str, count in data.get("typed_edge_matrix", {}).items():
            parts = key_str.split("|", 2)
            if len(parts) == 3:
                tem[tuple(parts)] = count

        return cls(
            commit_hash=data["commit_hash"],
            timestamp=ts,
            metrics=metrics,
            typed_edge_matrix=tem,
            build_duration_seconds=data.get("build_duration_seconds", 0.0),
            indexer_version=data.get("indexer_version", ""),
            structural_edges_enabled=data.get("structural_edges_enabled", True),
            failed=data.get("failed", False),
            failure_reason=data.get("failure_reason", ""),
        )


# ================================================================
# EdgeProvenance (from Step 0, extended with gap detection)
# ================================================================

@dataclass
class EdgeProvenance:
    """When a cross-package edge first appeared and last appeared."""
    source_package: str
    target_package: str
    edge_type: str
    first_seen_commit: str
    first_seen_timestamp: Optional[datetime]
    last_seen_commit: str
    last_seen_timestamp: Optional[datetime]
    is_current: bool              # present in most recent snapshot
    lifespan_commits: int         # snapshots where edge was present
    # Gap detection for structural reverts
    gaps: List[Tuple[str, str]] = field(default_factory=list)  # (gap_start_commit, gap_end_commit)


def compute_edge_provenance(
    snapshots: List[GraphSnapshot],
) -> Dict[Tuple[str, str, str], EdgeProvenance]:
    """
    Compute temporal provenance for every cross-package typed edge.

    Uses typed_edge_matrix from pre-computed snapshot metrics.
    No full graph load needed.

    Algorithm:
    For each snapshot in chronological order:
      For each (src_pkg, tgt_pkg, edge_type) in typed_edge_matrix:
        If not seen before -> record first_seen
        Update last_seen
        Increment lifespan_commits

    After all snapshots:
      For each key: detect gaps (present, absent, present = structural revert)

    Returns dict keyed by (src_pkg, tgt_pkg, edge_type) -> EdgeProvenance
    """
    # Filter to non-failed snapshots
    valid_snapshots = [s for s in snapshots if not s.failed]

    if not valid_snapshots:
        return {}

    provenance: Dict[Tuple[str, str, str], EdgeProvenance] = {}

    # Track per-edge presence across snapshots for gap detection
    # key -> list of (commit_hash, present: bool)
    edge_history: Dict[Tuple[str, str, str], List[Tuple[str, bool]]] = defaultdict(list)

    # Collect all edge keys across all snapshots
    all_keys: set = set()
    for snapshot in valid_snapshots:
        for edge_key, count in snapshot.typed_edge_matrix.items():
            if count > 0:
                all_keys.add(edge_key)

    for snapshot in valid_snapshots:
        present_keys = set()
        for edge_key, count in snapshot.typed_edge_matrix.items():
            if count <= 0:
                continue

            present_keys.add(edge_key)
            src_pkg, tgt_pkg, edge_type = edge_key

            if edge_key not in provenance:
                provenance[edge_key] = EdgeProvenance(
                    source_package=src_pkg,
                    target_package=tgt_pkg,
                    edge_type=edge_type,
                    first_seen_commit=snapshot.commit_hash,
                    first_seen_timestamp=snapshot.timestamp,
                    last_seen_commit=snapshot.commit_hash,
                    last_seen_timestamp=snapshot.timestamp,
                    is_current=False,
                    lifespan_commits=1,
                )
            else:
                prov = provenance[edge_key]
                prov.last_seen_commit = snapshot.commit_hash
                prov.last_seen_timestamp = snapshot.timestamp
                prov.lifespan_commits += 1

        # Record presence/absence for all known keys
        for key in all_keys:
            edge_history[key].append((snapshot.commit_hash, key in present_keys))

    # Mark edges present in the last snapshot as current
    if valid_snapshots:
        last_snapshot = valid_snapshots[-1]
        for edge_key, count in last_snapshot.typed_edge_matrix.items():
            if count > 0 and edge_key in provenance:
                provenance[edge_key].is_current = True

    # Gap detection: present -> absent -> present = structural revert
    for edge_key, history in edge_history.items():
        if edge_key not in provenance:
            continue
        prov = provenance[edge_key]
        gaps = _detect_gaps(history)
        prov.gaps = gaps

    return provenance


def _detect_gaps(
    history: List[Tuple[str, bool]],
) -> List[Tuple[str, str]]:
    """
    Detect gaps in edge presence across snapshots.

    A gap is a contiguous run of absent snapshots bounded by present ones.
    Returns list of (gap_start_commit, gap_end_commit) where:
    - gap_start_commit is the FIRST absent snapshot in the run
    - gap_end_commit is the LAST absent snapshot in the run
    """
    gaps = []
    in_gap = False
    gap_start = None

    for commit_hash, present in history:
        if not present and not in_gap:
            # Entering a gap — but only if we've seen it present before
            # Check if any earlier entry was present
            if any(p for _, p in history[:history.index((commit_hash, present))]):
                in_gap = True
                gap_start = commit_hash
        elif present and in_gap:
            # Exiting a gap — record it
            # gap_end is the last absent commit
            # Walk backwards to find it
            idx = history.index((commit_hash, present))
            gap_end = history[idx - 1][0] if idx > 0 else gap_start
            gaps.append((gap_start, gap_end))
            in_gap = False
            gap_start = None

    return gaps


# ================================================================
# Metrics Extraction
# ================================================================

def extract_metrics(graph, source_root: Optional[str] = None) -> SnapshotMetrics:
    """
    Extract lightweight metrics from a fully-built graph.

    Runs ONCE per snapshot at build time. The metrics are
    cached alongside the graph and used for all Phase 2 analyses
    without reloading the graph.

    Performance target: <500ms for a 14K-node graph.

    Args:
        graph: A RustworkxDependencyGraph (or NetworkXDependencyGraph)
        source_root: Repo root for package discovery (optional)
    """
    metrics = SnapshotMetrics()

    # Basic counts
    metrics.total_nodes = graph.total_nodes
    metrics.total_edges = graph.total_edges

    # Node counts by kind
    kind_counts: Dict[str, int] = defaultdict(int)
    for _, data in graph.iter_symbols():
        kind = data.get("kind", "unknown")
        kind_counts[kind] += 1
    metrics.node_count_by_kind = dict(kind_counts)

    # Edge counts by type + structural counts
    edge_type_counts: Dict[str, int] = defaultdict(int)
    contains_count = 0
    overrides_count = 0
    inheritance_count = 0

    for _, _, data in graph.iter_dependencies():
        etype = data.get("dependency_type", "unknown")
        edge_type_counts[etype] += 1
        if etype == "contains":
            contains_count += 1
        elif etype == "overrides":
            overrides_count += 1
        elif etype == "inheritance":
            inheritance_count += 1

    metrics.edge_count_by_type = dict(edge_type_counts)
    metrics.contains_edges = contains_count
    metrics.overrides_edges = overrides_count
    metrics.inheritance_edges = inheritance_count

    # Package-level metrics via package discovery
    typed_edge_matrix, package_count, cross_pkg_count = _compute_typed_edge_matrix(
        graph, source_root
    )
    metrics.typed_edge_matrix = typed_edge_matrix
    metrics.package_count = package_count
    metrics.cross_package_edges = cross_pkg_count

    # Hotspot symbols (top N by in-degree)
    metrics.hotspot_symbols = _compute_hotspots(graph, top_n=100)

    # Cycle detection
    try:
        cycles = graph.find_circular_dependencies(limit=100)
        metrics.cycle_count = len(cycles)
        metrics.cycle_edges = [(src, tgt) for src, tgt in cycles]
    except Exception:
        metrics.cycle_count = 0
        metrics.cycle_edges = []

    # Inheritance metrics
    metrics.max_inheritance_depth = _compute_max_inheritance_depth(graph)
    override_classes, override_methods = _compute_override_stats(graph)
    metrics.classes_with_overrides = override_classes
    metrics.total_override_methods = override_methods

    return metrics


def _compute_typed_edge_matrix(
    graph,
    source_root: Optional[str] = None,
) -> Tuple[List[Tuple[str, str, str, int]], int, int]:
    """
    Compute the typed edge matrix: (src_pkg, tgt_pkg, edge_type) -> count.

    Uses file path prefixes as package proxies when PackageDiscovery
    is not available or source_root is not provided.

    Returns: (matrix_entries, package_count, cross_pkg_edge_count)
    """
    # Build file -> package mapping from file paths
    file_to_pkg: Dict[str, str] = {}
    for _, data in graph.iter_symbols():
        fp = data.get("file_path", "")
        if fp:
            # Use directory as package proxy
            pkg = _file_to_package_name(fp)
            file_to_pkg[fp] = pkg

    # Build symbol -> file mapping
    symbol_to_file: Dict[str, str] = {}
    for sym_id, data in graph.iter_symbols():
        fp = data.get("file_path", "")
        if fp:
            symbol_to_file[sym_id] = fp

    # Accumulate cross-package edges
    matrix: Dict[Tuple[str, str, str], int] = defaultdict(int)
    for src_id, tgt_id, data in graph.iter_dependencies():
        etype = data.get("dependency_type", "unknown")
        # Skip intra-symbol edges (contains, etc.)
        src_file = symbol_to_file.get(src_id, "")
        tgt_file = symbol_to_file.get(tgt_id, "")
        if not src_file or not tgt_file:
            continue
        src_pkg = file_to_pkg.get(src_file, "")
        tgt_pkg = file_to_pkg.get(tgt_file, "")
        if not src_pkg or not tgt_pkg:
            continue
        if src_pkg == tgt_pkg:
            continue  # Only cross-package
        matrix[(src_pkg, tgt_pkg, etype)] += 1

    all_packages = set(file_to_pkg.values())

    entries = [(src, tgt, etype, count) for (src, tgt, etype), count in matrix.items()]
    return entries, len(all_packages), len(matrix)


def _file_to_package_name(file_path: str) -> str:
    """
    Derive a package name from a file path.

    Uses the top two directory components as the package identifier.
    E.g., "historepo_ai/src/services/graph/foo.py" -> "historepo_ai/src/services/graph"
    """
    parts = file_path.replace("\\", "/").split("/")
    # Use directory path (everything except filename)
    if len(parts) > 1:
        return "/".join(parts[:-1])
    return parts[0] if parts else ""


def _compute_hotspots(graph, top_n: int = 100) -> List[Tuple[str, int]]:
    """Compute top-N symbols by in-degree."""
    in_degrees: Dict[str, int] = defaultdict(int)
    for _, tgt_id, _ in graph.iter_dependencies():
        in_degrees[tgt_id] += 1

    sorted_symbols = sorted(in_degrees.items(), key=lambda x: -x[1])
    return [(sym_id, deg) for sym_id, deg in sorted_symbols[:top_n]]


def _compute_max_inheritance_depth(graph) -> int:
    """Compute maximum inheritance chain depth."""
    # Build parent -> children map from inheritance edges
    children: Dict[str, List[str]] = defaultdict(list)
    has_inheritance = False
    for src_id, tgt_id, data in graph.iter_dependencies():
        if data.get("dependency_type") == "inheritance":
            children[tgt_id].append(src_id)  # tgt is parent, src is child
            has_inheritance = True

    if not has_inheritance:
        return 0

    # BFS from roots (nodes with no parents in inheritance graph)
    all_children = set()
    for kids in children.values():
        all_children.update(kids)
    roots = set(children.keys()) - all_children

    max_depth = 0
    for root in roots:
        depth = _bfs_depth(root, children)
        max_depth = max(max_depth, depth)

    return max_depth


def _bfs_depth(root: str, children: Dict[str, List[str]]) -> int:
    """BFS to find max depth from root."""
    queue = [(root, 0)]
    max_depth = 0
    visited = {root}
    while queue:
        node, depth = queue.pop(0)
        max_depth = max(max_depth, depth)
        for child in children.get(node, []):
            if child not in visited:
                visited.add(child)
                queue.append((child, depth + 1))
    return max_depth


def _compute_override_stats(graph) -> Tuple[int, int]:
    """Count classes with overrides and total override methods."""
    override_targets: set = set()  # classes being overridden
    total_overrides = 0
    for _, _, data in graph.iter_dependencies():
        if data.get("dependency_type") == "overrides":
            total_overrides += 1
            # The target of an override edge is the base method
            # The source's class is the class with overrides
    # For override edges, count unique source symbols' enclosing classes
    classes_with_overrides: set = set()
    for src_id, tgt_id, data in graph.iter_dependencies():
        if data.get("dependency_type") == "overrides":
            # Heuristic: extract class from symbol ID (before #method)
            if "#" in src_id:
                class_part = src_id.rsplit("#", 1)[0] + "#"
                classes_with_overrides.add(class_part)

    return len(classes_with_overrides), total_overrides


# ================================================================
# Snapshot Persistence
# ================================================================

def get_snapshot_cache_dir(repo_path: str, cache_dir: str = "") -> Path:
    """Get the cache directory for deep history snapshots."""
    if cache_dir:
        p = Path(cache_dir)
    else:
        p = Path(repo_path) / ".historepo" / "deep_history"
    p.mkdir(parents=True, exist_ok=True)
    return p


def save_snapshot_metrics(
    cache_dir: Path,
    commit_hash: str,
    snapshot: GraphSnapshot,
) -> bool:
    """
    Persist snapshot metadata (metrics, not the full graph) atomically.

    D4: Atomic persistence — write to temp file, then rename.
    """
    metrics_dir = cache_dir / "snapshot_metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)
    target_path = metrics_dir / f"{commit_hash[:12]}.metrics.json.gz"
    temp_path = target_path.with_suffix(".tmp")

    try:
        data = snapshot.to_dict()
        with gzip.open(temp_path, "wt", encoding="utf-8") as f:
            json.dump(data, f, default=str)
        temp_path.rename(target_path)  # Atomic on POSIX
        return True
    except Exception as e:
        print(f"[DeepHistory] Failed to save metrics for {commit_hash[:8]}: {e}",
              file=sys.stderr)
        if temp_path.exists():
            temp_path.unlink()
        return False


def load_snapshot_metrics(
    cache_dir: Path,
    commit_hash: str,
) -> Optional[GraphSnapshot]:
    """Load snapshot metadata from cache."""
    metrics_dir = cache_dir / "snapshot_metrics"
    target_path = metrics_dir / f"{commit_hash[:12]}.metrics.json.gz"

    if not target_path.exists():
        return None

    try:
        with gzip.open(target_path, "rt", encoding="utf-8") as f:
            data = json.load(f)
        return GraphSnapshot.from_dict(data)
    except Exception as e:
        print(f"[DeepHistory] Failed to load metrics for {commit_hash[:8]}: {e}",
              file=sys.stderr)
        return None


def save_graph_atomic(
    graph_path: Path,
    graph_dict: Dict[str, Any],
) -> bool:
    """
    D4: Atomic graph persistence — write to temp, then rename.
    Prevents corrupt cache from mid-write crashes.
    """
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = graph_path.with_suffix(".tmp")
    try:
        with gzip.open(temp_path, "wt", encoding="utf-8") as f:
            json.dump(graph_dict, f, default=str)
        temp_path.rename(graph_path)
        return True
    except Exception as e:
        print(f"[DeepHistory] Failed to save graph: {e}", file=sys.stderr)
        if temp_path.exists():
            temp_path.unlink()
        return False
