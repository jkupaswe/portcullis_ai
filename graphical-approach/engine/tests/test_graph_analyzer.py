"""Tests for the graph analyzer data classes and construction.

No live Memgraph needed – tests focus on data class instantiation,
default values, and structural properties.
"""

from __future__ import annotations

import pytest

from portcullis_engine.graph_analyzer import (
    AnalysisResults,
    ArchitecturalDriftInfo,
    CentralityResult,
    CommunityResult,
    CycleInfo,
    GraphAnalyzer,
)


# ---------------------------------------------------------------------------
# AnalysisResults data class
# ---------------------------------------------------------------------------

class TestAnalysisResults:

    def test_defaults(self):
        r = AnalysisResults()
        assert r.node_count == 0
        assert r.edge_count == 0
        assert r.module_count == 0
        assert r.class_count == 0
        assert r.function_count == 0
        assert r.method_count == 0
        assert r.betweenness_centrality == []
        assert r.pagerank == []
        assert r.degree_centrality == []
        assert r.communities == []
        assert r.community_count == 0
        assert r.community_sizes == {}
        assert r.cycles == []
        assert r.architectural_drift == []
        assert r.graph_properties == {}
        assert r.hub_nodes == []
        assert r.test_node_count == 0

    def test_mutable_lists_are_independent(self):
        r1 = AnalysisResults()
        r2 = AnalysisResults()
        r1.betweenness_centrality.append(
            CentralityResult("a", "a", "FN", "f.py", 1.0)
        )
        assert len(r2.betweenness_centrality) == 0

    def test_populated_results(self):
        r = AnalysisResults(
            node_count=50,
            edge_count=100,
            module_count=5,
            class_count=10,
            function_count=20,
            method_count=15,
        )
        assert r.node_count == 50
        assert r.edge_count == 100


# ---------------------------------------------------------------------------
# CentralityResult
# ---------------------------------------------------------------------------

class TestCentralityResult:

    def test_construction(self):
        c = CentralityResult(
            qualified_name="pkg.mod.Cls.method",
            name="method",
            kind="METHOD",
            file_path="mod.py",
            score=0.42,
        )
        assert c.name == "method"
        assert c.score == 0.42
        assert c.kind == "METHOD"
        assert c.qualified_name == "pkg.mod.Cls.method"

    def test_score_ordering(self):
        items = [
            CentralityResult("a", "a", "FN", "f.py", 0.1),
            CentralityResult("b", "b", "FN", "f.py", 0.9),
            CentralityResult("c", "c", "FN", "f.py", 0.5),
        ]
        sorted_items = sorted(items, key=lambda x: x.score, reverse=True)
        assert sorted_items[0].name == "b"
        assert sorted_items[-1].name == "a"


# ---------------------------------------------------------------------------
# CommunityResult
# ---------------------------------------------------------------------------

class TestCommunityResult:

    def test_construction(self):
        c = CommunityResult(
            qualified_name="pkg.mod",
            name="mod",
            kind="MODULE",
            file_path="mod.py",
            community_id=3,
        )
        assert c.community_id == 3


# ---------------------------------------------------------------------------
# CycleInfo
# ---------------------------------------------------------------------------

class TestCycleInfo:

    def test_construction(self):
        cycle = CycleInfo(nodes=["a", "b", "c", "a"])
        assert len(cycle.nodes) == 4
        assert cycle.nodes[0] == cycle.nodes[-1]

    def test_empty_cycle(self):
        cycle = CycleInfo(nodes=[])
        assert cycle.nodes == []


# ---------------------------------------------------------------------------
# ArchitecturalDriftInfo
# ---------------------------------------------------------------------------

class TestArchitecturalDriftInfo:

    def test_construction(self):
        d = ArchitecturalDriftInfo(
            source_name="mod_a",
            source_community=0,
            source_kind="MODULE",
            target_name="mod_b",
            target_community=1,
            target_kind="FUNCTION",
            edge_type="IMPORTS",
        )
        assert d.source_community != d.target_community
        assert d.edge_type == "IMPORTS"


# ---------------------------------------------------------------------------
# GraphAnalyzer init
# ---------------------------------------------------------------------------

class TestGraphAnalyzerInit:

    def test_creates_driver(self):
        """GraphAnalyzer should create a neo4j driver (will fail to connect but that's OK)."""
        # We just test that the constructor doesn't crash with a valid URI format
        analyzer = GraphAnalyzer("bolt://localhost:99999")
        assert analyzer._driver is not None
        analyzer.close()
