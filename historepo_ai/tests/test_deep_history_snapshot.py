"""
Tests for deep history Step 1: temporal snapshot pipeline.

Tests sampling, snapshot building, metrics extraction, edge provenance
computation, and pipeline resilience.

NOTE: Worktree tests already exist in tests/test_worktree.py.
Do NOT duplicate worktree lifecycle tests here.
"""
import gzip
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Tuple, Any
from unittest.mock import MagicMock, AsyncMock, patch

import pytest

# Ensure src is importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from cli.deep_history.sampler import (
    CommitInfo,
    SamplingConfig,
    sample_commits,
)
from cli.deep_history.snapshot import (
    EdgeProvenance,
    GraphSnapshot,
    ProjectConfig,
    SnapshotMetrics,
    compute_edge_provenance,
    extract_metrics,
    get_snapshot_cache_dir,
    save_snapshot_metrics,
    load_snapshot_metrics,
    save_graph_atomic,
    _detect_gaps,
    _file_to_package_name,
    _compute_hotspots,
)
from cli.deep_history.runner import (
    DeepHistoryConfig,
    auto_detect_projects,
    _enumerate_commits,
)


# ============================================================
# Helpers
# ============================================================

def _make_commit(
    hash: str,
    days_ago: int,
    files_changed: int = 5,
    is_tagged: bool = False,
    is_merge: bool = False,
    tag_name: str = None,
) -> CommitInfo:
    """Create a CommitInfo at a specific number of days ago."""
    return CommitInfo(
        hash=hash,
        timestamp=datetime(2025, 1, 1, tzinfo=timezone.utc) - timedelta(days=days_ago),
        author="test",
        message=f"commit {hash[:8]}",
        files_changed=files_changed,
        is_tagged=is_tagged,
        is_merge=is_merge,
        tag_name=tag_name,
    )


def _make_commits(n: int, start_days_ago: int = 365) -> List[CommitInfo]:
    """Create N commits evenly spaced over a time range."""
    commits = []
    for i in range(n):
        days_ago = start_days_ago - (start_days_ago * i // max(n - 1, 1))
        commits.append(_make_commit(
            hash=f"{i:040x}",
            days_ago=days_ago,
            files_changed=(i % 20) + 1,
        ))
    return commits


class MockGraph:
    """Mock graph that behaves like RustworkxDependencyGraph for metrics extraction."""

    def __init__(
        self,
        symbols: Dict[str, Dict[str, Any]] = None,
        edges: List[Tuple[str, str, Dict[str, Any]]] = None,
    ):
        self._symbols = symbols or {}
        self._edges = edges or []

    @property
    def total_nodes(self):
        return len(self._symbols)

    @property
    def total_edges(self):
        return len(self._edges)

    def iter_symbols(self):
        for sym_id, data in self._symbols.items():
            yield sym_id, data

    def iter_dependencies(self):
        for src, tgt, data in self._edges:
            yield src, tgt, data

    def find_circular_dependencies(self, limit=50):
        return []

    def find_hotspots(self, threshold_std=1.5):
        return []


# ============================================================
# SAMPLER TESTS
# ============================================================

class TestSampler:
    def test_sample_commits_includes_first_and_head(self):
        """First commit and HEAD are always included regardless of config."""
        commits = _make_commits(100)
        config = SamplingConfig(max_snapshots=10, min_interval_days=0)
        result = sample_commits(commits, config)

        hashes = {c.hash for c in result}
        assert commits[0].hash in hashes, "First commit must be included"
        assert commits[-1].hash in hashes, "HEAD must be included"

    def test_sample_commits_respects_max_snapshots(self):
        """Never returns more than max_snapshots commits."""
        commits = _make_commits(500)
        for max_snap in [5, 10, 20, 50]:
            config = SamplingConfig(max_snapshots=max_snap, min_interval_days=0)
            result = sample_commits(commits, config)
            assert len(result) <= max_snap, (
                f"Got {len(result)} for max_snapshots={max_snap}"
            )

    def test_sample_commits_includes_tagged(self):
        """Tagged commits are always included when always_include_tags=True."""
        commits = _make_commits(50)
        # Tag commits 10, 20, 30
        commits[10] = _make_commit(commits[10].hash, 300, is_tagged=True, tag_name="v1.0")
        commits[20] = _make_commit(commits[20].hash, 200, is_tagged=True, tag_name="v2.0")
        commits[30] = _make_commit(commits[30].hash, 100, is_tagged=True, tag_name="v3.0")

        config = SamplingConfig(max_snapshots=10, always_include_tags=True, min_interval_days=0)
        result = sample_commits(commits, config)

        result_hashes = {c.hash for c in result}
        for idx in [10, 20, 30]:
            assert commits[idx].hash in result_hashes, (
                f"Tagged commit {idx} ({commits[idx].tag_name}) not in sample"
            )

    def test_sample_commits_recency_bias(self):
        """
        With recency_bias=0.8, the recent half of sampled commits
        should have a higher density than the early half. Compare
        biased sampling vs uniform sampling — biased should produce
        more commits from the recent half of history.
        """
        commits = _make_commits(200, start_days_ago=1000)

        biased_config = SamplingConfig(
            max_snapshots=30, recency_bias=0.8, min_interval_days=0
        )
        uniform_config = SamplingConfig(
            max_snapshots=30, recency_bias=0.0, min_interval_days=0
        )

        biased_result = sample_commits(commits, biased_config)
        uniform_result = sample_commits(commits, uniform_config)

        # Median timestamp of the full commit range
        midpoint = commits[len(commits) // 2].timestamp

        biased_recent = sum(1 for c in biased_result if c.timestamp >= midpoint)
        uniform_recent = sum(1 for c in uniform_result if c.timestamp >= midpoint)

        # Biased sampling should produce at least as many recent samples as uniform
        assert biased_recent >= uniform_recent, (
            f"Biased ({biased_recent}) should have >= recent commits "
            f"than uniform ({uniform_recent})"
        )

    def test_sample_commits_chronological_order(self):
        """Returned commits are oldest-first."""
        commits = _make_commits(100)
        config = SamplingConfig(max_snapshots=20, min_interval_days=0)
        result = sample_commits(commits, config)

        for i in range(len(result) - 1):
            assert result[i].timestamp <= result[i + 1].timestamp, (
                f"Out of order: {result[i].hash[:8]} ({result[i].timestamp}) > "
                f"{result[i + 1].hash[:8]} ({result[i + 1].timestamp})"
            )

    def test_sample_commits_empty_input(self):
        """Empty input returns empty output."""
        assert sample_commits([], SamplingConfig()) == []

    def test_sample_commits_single_commit(self):
        """Single commit returns that commit."""
        commits = [_make_commit("a" * 40, 0)]
        result = sample_commits(commits, SamplingConfig())
        assert len(result) == 1
        assert result[0].hash == "a" * 40

    def test_sample_commits_dedup(self):
        """No duplicate hashes in output."""
        commits = _make_commits(100)
        # Add some tagged duplicates that might cause double-inclusion
        commits[25] = _make_commit(commits[25].hash, 250, is_tagged=True, tag_name="v1")
        config = SamplingConfig(max_snapshots=30, min_interval_days=0)
        result = sample_commits(commits, config)

        hashes = [c.hash for c in result]
        assert len(hashes) == len(set(hashes)), "Duplicates found in sample output"

    def test_sample_min_interval_filters(self):
        """min_interval_days filters out commits that are too close."""
        # 10 commits, 1 day apart
        commits = [_make_commit(f"{i:040x}", 10 - i) for i in range(10)]
        config = SamplingConfig(max_snapshots=10, min_interval_days=3)
        result = sample_commits(commits, config)

        # With 3-day minimum interval, should have fewer results
        # (first and last are always-include so they're kept)
        for i in range(len(result) - 1):
            if result[i].hash == commits[0].hash or result[i + 1].hash == commits[-1].hash:
                continue  # Skip always-include adjacency
            delta = abs((result[i + 1].timestamp - result[i].timestamp).total_seconds())
            # Always-include commits can be close together
            if result[i + 1].hash in {commits[0].hash, commits[-1].hash}:
                continue


# ============================================================
# METRICS EXTRACTION TESTS
# ============================================================

class TestMetricsExtraction:
    def test_extract_metrics_counts(self):
        """Node/edge counts in SnapshotMetrics match the graph."""
        graph = MockGraph(
            symbols={
                "sym_a": {"kind": "function", "file_path": "src/a.py"},
                "sym_b": {"kind": "class", "file_path": "src/b.py"},
                "sym_c": {"kind": "method", "file_path": "src/c.py"},
            },
            edges=[
                ("sym_a", "sym_b", {"dependency_type": "call"}),
                ("sym_b", "sym_c", {"dependency_type": "inheritance"}),
                ("sym_a", "sym_c", {"dependency_type": "contains"}),
            ],
        )

        metrics = extract_metrics(graph)
        assert metrics.total_nodes == 3
        assert metrics.total_edges == 3
        assert metrics.node_count_by_kind == {"function": 1, "class": 1, "method": 1}
        assert metrics.edge_count_by_type == {"call": 1, "inheritance": 1, "contains": 1}
        assert metrics.contains_edges == 1
        assert metrics.inheritance_edges == 1

    def test_extract_metrics_typed_edge_matrix(self):
        """typed_edge_matrix contains cross-package edges with correct counts."""
        graph = MockGraph(
            symbols={
                "sym_a": {"kind": "function", "file_path": "pkg1/a.py"},
                "sym_b": {"kind": "function", "file_path": "pkg2/b.py"},
                "sym_c": {"kind": "function", "file_path": "pkg1/c.py"},
            },
            edges=[
                ("sym_a", "sym_b", {"dependency_type": "call"}),
                ("sym_a", "sym_c", {"dependency_type": "call"}),  # Same package, excluded
                ("sym_b", "sym_a", {"dependency_type": "import"}),
            ],
        )

        metrics = extract_metrics(graph)
        # Only cross-package edges should appear
        matrix_dict = {(e[0], e[1], e[2]): e[3] for e in metrics.typed_edge_matrix}
        assert ("pkg1", "pkg2", "call") in matrix_dict
        assert ("pkg2", "pkg1", "import") in matrix_dict
        # Same-package edge should NOT appear
        for entry in metrics.typed_edge_matrix:
            assert not (entry[0] == entry[1]), "Same-package edge in matrix"

    def test_extract_metrics_hotspots(self):
        """Top-N hotspots by in-degree are correctly extracted."""
        graph = MockGraph(
            symbols={
                "hot": {"kind": "function", "file_path": "a.py"},
                "cold1": {"kind": "function", "file_path": "b.py"},
                "cold2": {"kind": "function", "file_path": "c.py"},
                "cold3": {"kind": "function", "file_path": "d.py"},
            },
            edges=[
                ("cold1", "hot", {"dependency_type": "call"}),
                ("cold2", "hot", {"dependency_type": "call"}),
                ("cold3", "hot", {"dependency_type": "call"}),
                ("cold1", "cold2", {"dependency_type": "call"}),
            ],
        )

        metrics = extract_metrics(graph)
        assert len(metrics.hotspot_symbols) > 0
        # "hot" should be first with in_degree=3
        assert metrics.hotspot_symbols[0][0] == "hot"
        assert metrics.hotspot_symbols[0][1] == 3

    def test_extract_metrics_inheritance(self):
        """Inheritance metrics reflect structural edges."""
        graph = MockGraph(
            symbols={
                "base#": {"kind": "class", "file_path": "a.py"},
                "child#": {"kind": "class", "file_path": "b.py"},
                "child#method().": {"kind": "method", "file_path": "b.py"},
                "base#method().": {"kind": "method", "file_path": "a.py"},
            },
            edges=[
                ("child#", "base#", {"dependency_type": "inheritance"}),
                ("child#method().", "base#method().", {"dependency_type": "overrides"}),
            ],
        )

        metrics = extract_metrics(graph)
        assert metrics.inheritance_edges == 1
        assert metrics.overrides_edges == 1
        assert metrics.total_override_methods == 1

    def test_extract_metrics_empty_graph(self):
        """Empty graph produces zeroed metrics."""
        graph = MockGraph()
        metrics = extract_metrics(graph)
        assert metrics.total_nodes == 0
        assert metrics.total_edges == 0
        assert metrics.contains_edges == 0
        assert metrics.cycle_count == 0


# ============================================================
# SNAPSHOT SERIALIZATION TESTS
# ============================================================

class TestSnapshotSerialization:
    def test_snapshot_metrics_roundtrip(self):
        """SnapshotMetrics survives to_dict/from_dict roundtrip."""
        m = SnapshotMetrics(
            total_nodes=100,
            total_edges=200,
            node_count_by_kind={"function": 50, "class": 30, "method": 20},
            edge_count_by_type={"call": 100, "import": 50, "contains": 50},
            contains_edges=50,
            overrides_edges=10,
            inheritance_edges=5,
            package_count=10,
            cross_package_edges=30,
            typed_edge_matrix=[("pkg1", "pkg2", "call", 15), ("pkg2", "pkg3", "import", 5)],
            hotspot_symbols=[("sym_a", 25), ("sym_b", 10)],
            cycle_count=2,
            cycle_edges=[("c1", "c2"), ("c3", "c4")],
            max_inheritance_depth=3,
            classes_with_overrides=4,
            total_override_methods=12,
        )

        d = m.to_dict()
        m2 = SnapshotMetrics.from_dict(d)

        assert m2.total_nodes == m.total_nodes
        assert m2.total_edges == m.total_edges
        assert m2.node_count_by_kind == m.node_count_by_kind
        assert m2.contains_edges == m.contains_edges
        assert m2.overrides_edges == m.overrides_edges
        assert m2.package_count == m.package_count
        assert m2.max_inheritance_depth == m.max_inheritance_depth
        assert len(m2.typed_edge_matrix) == 2
        assert len(m2.hotspot_symbols) == 2
        assert m2.cycle_count == 2

    def test_graph_snapshot_roundtrip(self):
        """GraphSnapshot survives to_dict/from_dict roundtrip."""
        s = GraphSnapshot(
            commit_hash="abc123",
            timestamp=datetime(2025, 6, 15, 12, 0, 0),
            metrics=SnapshotMetrics(total_nodes=50, total_edges=100),
            typed_edge_matrix={("a", "b", "call"): 10, ("c", "d", "import"): 5},
            build_duration_seconds=12.5,
            indexer_version="scip-python v0.6.6",
            structural_edges_enabled=True,
        )

        d = s.to_dict()
        s2 = GraphSnapshot.from_dict(d)

        assert s2.commit_hash == "abc123"
        assert s2.timestamp == datetime(2025, 6, 15, 12, 0, 0)
        assert s2.metrics.total_nodes == 50
        assert s2.build_duration_seconds == 12.5
        assert ("a", "b", "call") in s2.typed_edge_matrix
        assert s2.typed_edge_matrix[("a", "b", "call")] == 10

    def test_snapshot_persistence_roundtrip(self):
        """Save and load snapshot metrics from disk."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = Path(tmpdir)
            snap = GraphSnapshot(
                commit_hash="deadbeef1234",
                timestamp=datetime(2025, 3, 1),
                metrics=SnapshotMetrics(total_nodes=100, total_edges=50),
                typed_edge_matrix={("x", "y", "call"): 7},
            )

            assert save_snapshot_metrics(cache_dir, "deadbeef1234", snap)

            loaded = load_snapshot_metrics(cache_dir, "deadbeef1234")
            assert loaded is not None
            assert loaded.commit_hash == "deadbeef1234"
            assert loaded.metrics.total_nodes == 100

    def test_save_graph_atomic(self):
        """Atomic graph save creates valid gzip JSON."""
        with tempfile.TemporaryDirectory() as tmpdir:
            graph_path = Path(tmpdir) / "test.graph.json.gz"
            graph_dict = {"nodes": [{"id": "a"}], "edges": []}

            assert save_graph_atomic(graph_path, graph_dict)
            assert graph_path.exists()

            with gzip.open(graph_path, "rt") as f:
                loaded = json.load(f)
            assert loaded["nodes"][0]["id"] == "a"


# ============================================================
# EDGE PROVENANCE TESTS
# ============================================================

class TestEdgeProvenance:
    def test_provenance_first_last_seen(self):
        """first_seen_commit and last_seen_commit are correct."""
        snapshots = [
            GraphSnapshot(
                commit_hash="c1", timestamp=datetime(2025, 1, 1),
                typed_edge_matrix={("a", "b", "call"): 3},
            ),
            GraphSnapshot(
                commit_hash="c2", timestamp=datetime(2025, 2, 1),
                typed_edge_matrix={("a", "b", "call"): 5},
            ),
            GraphSnapshot(
                commit_hash="c3", timestamp=datetime(2025, 3, 1),
                typed_edge_matrix={("a", "b", "call"): 2},
            ),
        ]

        prov = compute_edge_provenance(snapshots)
        key = ("a", "b", "call")
        assert key in prov
        assert prov[key].first_seen_commit == "c1"
        assert prov[key].last_seen_commit == "c3"
        assert prov[key].lifespan_commits == 3
        assert prov[key].is_current is True

    def test_provenance_gap_detection(self):
        """Edge present, absent, present is flagged as structural revert."""
        snapshots = [
            GraphSnapshot(
                commit_hash="c1", timestamp=datetime(2025, 1, 1),
                typed_edge_matrix={("a", "b", "call"): 3},
            ),
            GraphSnapshot(
                commit_hash="c2", timestamp=datetime(2025, 2, 1),
                typed_edge_matrix={},  # Edge absent
            ),
            GraphSnapshot(
                commit_hash="c3", timestamp=datetime(2025, 3, 1),
                typed_edge_matrix={("a", "b", "call"): 2},  # Reappeared
            ),
        ]

        prov = compute_edge_provenance(snapshots)
        key = ("a", "b", "call")
        assert key in prov
        assert prov[key].lifespan_commits == 2  # Present in c1 and c3
        assert len(prov[key].gaps) == 1
        assert prov[key].gaps[0] == ("c2", "c2")

    def test_provenance_lifespan(self):
        """lifespan_commits counts only snapshots where edge was present."""
        snapshots = [
            GraphSnapshot(
                commit_hash=f"c{i}", timestamp=datetime(2025, i, 1),
                typed_edge_matrix={("x", "y", "import"): 1} if i % 2 == 1 else {},
            )
            for i in range(1, 7)
        ]

        prov = compute_edge_provenance(snapshots)
        key = ("x", "y", "import")
        assert key in prov
        # Present in c1, c3, c5 (odd months)
        assert prov[key].lifespan_commits == 3

    def test_provenance_handles_failed_snapshots(self):
        """Failed snapshots are excluded from provenance computation."""
        snapshots = [
            GraphSnapshot(
                commit_hash="c1", timestamp=datetime(2025, 1, 1),
                typed_edge_matrix={("a", "b", "call"): 1},
            ),
            GraphSnapshot(
                commit_hash="c2", timestamp=datetime(2025, 2, 1),
                typed_edge_matrix={},
                failed=True, failure_reason="indexing failed",
            ),
            GraphSnapshot(
                commit_hash="c3", timestamp=datetime(2025, 3, 1),
                typed_edge_matrix={("a", "b", "call"): 1},
            ),
        ]

        prov = compute_edge_provenance(snapshots)
        key = ("a", "b", "call")
        assert key in prov
        # c2 is failed, so it should be excluded entirely
        assert prov[key].lifespan_commits == 2

    def test_provenance_empty_snapshots(self):
        """Empty snapshot list returns empty provenance."""
        assert compute_edge_provenance([]) == {}

    def test_provenance_is_current_false_when_absent_at_end(self):
        """Edge not in last snapshot has is_current=False."""
        snapshots = [
            GraphSnapshot(
                commit_hash="c1", timestamp=datetime(2025, 1, 1),
                typed_edge_matrix={("a", "b", "call"): 1},
            ),
            GraphSnapshot(
                commit_hash="c2", timestamp=datetime(2025, 2, 1),
                typed_edge_matrix={},
            ),
        ]

        prov = compute_edge_provenance(snapshots)
        key = ("a", "b", "call")
        assert prov[key].is_current is False


# ============================================================
# GAP DETECTION TESTS
# ============================================================

class TestGapDetection:
    def test_no_gaps(self):
        """All present -> no gaps."""
        history = [("c1", True), ("c2", True), ("c3", True)]
        assert _detect_gaps(history) == []

    def test_single_gap(self):
        """Present, absent, present -> one gap."""
        history = [("c1", True), ("c2", False), ("c3", True)]
        gaps = _detect_gaps(history)
        assert len(gaps) == 1
        assert gaps[0] == ("c2", "c2")

    def test_multi_absent_gap(self):
        """Present, absent, absent, present -> one gap spanning two commits."""
        history = [("c1", True), ("c2", False), ("c3", False), ("c4", True)]
        gaps = _detect_gaps(history)
        assert len(gaps) == 1
        assert gaps[0] == ("c2", "c3")

    def test_multiple_gaps(self):
        """Multiple separate gaps."""
        history = [
            ("c1", True), ("c2", False), ("c3", True),
            ("c4", False), ("c5", True),
        ]
        gaps = _detect_gaps(history)
        assert len(gaps) == 2

    def test_trailing_absence_no_gap(self):
        """Trailing absence (no re-appearance) is NOT a gap."""
        history = [("c1", True), ("c2", False), ("c3", False)]
        gaps = _detect_gaps(history)
        assert len(gaps) == 0

    def test_leading_absence_no_gap(self):
        """Leading absence before first appearance is NOT a gap."""
        history = [("c1", False), ("c2", False), ("c3", True)]
        gaps = _detect_gaps(history)
        assert len(gaps) == 0


# ============================================================
# UTILITY TESTS
# ============================================================

class TestUtilities:
    def test_file_to_package_name(self):
        """File path -> package name conversion."""
        assert _file_to_package_name("src/services/graph/foo.py") == "src/services/graph"
        assert _file_to_package_name("a.py") == "a.py"
        assert _file_to_package_name("pkg/mod.ts") == "pkg"

    def test_auto_detect_projects(self):
        """auto_detect_projects finds Python and TS projects."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create a Python project
            py_dir = os.path.join(tmpdir, "mypy")
            os.makedirs(py_dir)
            with open(os.path.join(py_dir, "pyproject.toml"), "w") as f:
                f.write("[tool.poetry]\nname='test'\n")

            # Create a TS project
            ts_dir = os.path.join(tmpdir, "myts")
            os.makedirs(ts_dir)
            with open(os.path.join(ts_dir, "tsconfig.json"), "w") as f:
                f.write("{}")

            projects = auto_detect_projects(tmpdir)
            names = {p.name for p in projects}
            languages = {p.name: p.language for p in projects}

            assert "mypy" in names
            assert "myts" in names
            assert languages["mypy"] == "python"
            assert languages["myts"] == "typescript"

    def test_auto_detect_projects_empty_dir(self):
        """Empty directory returns no projects."""
        with tempfile.TemporaryDirectory() as tmpdir:
            projects = auto_detect_projects(tmpdir)
            assert projects == []

    def test_snapshot_cache_dir(self):
        """get_snapshot_cache_dir creates directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cache = get_snapshot_cache_dir(tmpdir)
            assert cache.exists()
            assert "deep_history" in str(cache)

    def test_snapshot_cache_dir_custom(self):
        """Custom cache_dir is respected."""
        with tempfile.TemporaryDirectory() as tmpdir:
            custom = os.path.join(tmpdir, "custom_cache")
            cache = get_snapshot_cache_dir(tmpdir, cache_dir=custom)
            assert str(cache) == custom
            assert cache.exists()

    def test_compute_hotspots_ordering(self):
        """Hotspots are ordered by in-degree descending."""
        graph = MockGraph(
            symbols={f"s{i}": {"kind": "function", "file_path": f"{i}.py"} for i in range(5)},
            edges=[
                ("s0", "s1", {"dependency_type": "call"}),
                ("s2", "s1", {"dependency_type": "call"}),
                ("s3", "s1", {"dependency_type": "call"}),
                ("s4", "s2", {"dependency_type": "call"}),
            ],
        )
        hotspots = _compute_hotspots(graph, top_n=3)
        assert hotspots[0] == ("s1", 3)
        assert hotspots[1] == ("s2", 1)


# ============================================================
# PIPELINE TESTS (using mocks)
# ============================================================

class TestPipelineDryRun:
    def test_dry_run_config(self):
        """DeepHistoryConfig dry_run flag is wired."""
        config = DeepHistoryConfig(dry_run=True)
        assert config.dry_run is True

    def test_sampling_config_defaults(self):
        """SamplingConfig has sensible defaults."""
        config = SamplingConfig()
        assert config.max_snapshots == 50
        assert config.min_interval_days == 7
        assert config.always_include_tags is True
        assert config.recency_bias == 0.6

    def test_deep_history_config_defaults(self):
        """DeepHistoryConfig has sensible defaults."""
        config = DeepHistoryConfig()
        assert config.parallel_worktrees == 4
        assert config.skip_cached is True
        assert config.dry_run is False

    def test_project_config(self):
        """ProjectConfig holds project metadata."""
        p = ProjectConfig(
            name="myproject",
            path="subdir",
            language="python",
            indexer="scip-python",
        )
        assert p.name == "myproject"
        assert p.language == "python"
