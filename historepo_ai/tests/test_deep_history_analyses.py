"""
Tests for deep history Step 2: temporal analysis layer.

All tests use synthetic GraphSnapshot objects with pre-computed metrics.
No SCIP indexing or real repos required.

32 tests covering:
- Hotspot velocity (4 tests)
- Coupling drift (4 tests)
- Cycle evolution (3 tests)
- Structural reverts (2 tests)
- Boundary stability (3 tests)
- Report orchestration (8 tests)
- TypeScript-specific (4 tests)
- Coupling concentration (2 tests)
- Inheritance impact (2 tests)
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import pytest

# Ensure src is importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from cli.deep_history.snapshot import (
    EdgeProvenance,
    GraphSnapshot,
    SnapshotMetrics,
)
from cli.deep_history.analyses.hotspot_velocity import (
    compute_hotspot_velocity,
    HotspotVelocityResult,
)
from cli.deep_history.analyses.coupling_drift import (
    compute_coupling_drift,
    CouplingDriftResult,
)
from cli.deep_history.analyses.cycle_evolution import (
    compute_cycle_evolution,
    CycleEvolutionResult,
)
from cli.deep_history.analyses.structural_reverts import (
    compute_structural_reverts,
    StructuralRevertResult,
)
from cli.deep_history.analyses.boundary_stability import (
    compute_boundary_stability,
    BoundaryStabilityResult,
)
from cli.deep_history.analyses.coupling_concentration import (
    compute_coupling_concentration,
    CouplingConcentrationResult,
)
from cli.deep_history.analyses.inheritance_impact import (
    compute_inheritance_impact_drift,
    InheritanceImpactResult,
)
from cli.deep_history.analyses.report import (
    generate_report,
    format_report_text,
    DeepHistoryReport,
)


# ============================================================
# Helpers
# ============================================================

BASE_TIME = datetime(2026, 1, 8, tzinfo=timezone.utc)


def _make_snapshot(
    index: int,
    total_nodes: int = 100,
    total_edges: int = 80,
    hotspot_symbols: Optional[List[Tuple[str, int]]] = None,
    typed_edge_matrix: Optional[List[Tuple[str, str, str, int]]] = None,
    cycle_edges: Optional[List[Tuple[str, str]]] = None,
    package_count: int = 10,
    cross_package_edges: int = 30,
    contains_edges: int = 20,
    overrides_edges: int = 5,
    inheritance_edges: int = 3,
    failed: bool = False,
    days_offset: int = 0,
) -> GraphSnapshot:
    """Create a synthetic GraphSnapshot for testing."""
    commit_hash = f"{index:040x}"
    ts = BASE_TIME + timedelta(days=days_offset or index * 7)

    metrics = SnapshotMetrics(
        total_nodes=total_nodes,
        total_edges=total_edges,
        hotspot_symbols=hotspot_symbols or [],
        typed_edge_matrix=typed_edge_matrix or [],
        cycle_edges=cycle_edges or [],
        package_count=package_count,
        cross_package_edges=cross_package_edges,
        contains_edges=contains_edges,
        overrides_edges=overrides_edges,
        inheritance_edges=inheritance_edges,
        cycle_count=len(cycle_edges) if cycle_edges else 0,
    )

    snap = GraphSnapshot(
        commit_hash=commit_hash,
        timestamp=ts,
        metrics=metrics if not failed else None,
        failed=failed,
    )

    # Build typed_edge_matrix dict for provenance
    if not failed and typed_edge_matrix:
        for src, tgt, etype, count in typed_edge_matrix:
            snap.typed_edge_matrix[(src, tgt, etype)] = count

    return snap


def _make_provenance(
    src: str, tgt: str, etype: str,
    first_commit: str = "aaa", last_commit: str = "bbb",
    lifespan: int = 8, is_current: bool = True,
    gaps: Optional[List[Tuple[str, str]]] = None,
) -> EdgeProvenance:
    """Create a synthetic EdgeProvenance."""
    return EdgeProvenance(
        source_package=src,
        target_package=tgt,
        edge_type=etype,
        first_seen_commit=first_commit,
        first_seen_timestamp=BASE_TIME,
        last_seen_commit=last_commit,
        last_seen_timestamp=BASE_TIME + timedelta(days=49),
        is_current=is_current,
        lifespan_commits=lifespan,
        gaps=gaps or [],
    )


# ============================================================
# HOTSPOT VELOCITY TESTS (4)
# ============================================================

class TestHotspotVelocity:
    def test_stable_detection(self):
        """A symbol with constant in-degree is classified as 'stable'."""
        snaps = [
            _make_snapshot(i, hotspot_symbols=[("SymbolInfo#", 162)])
            for i in range(4)
        ]
        result = compute_hotspot_velocity(snaps)

        sym_map = {t.symbol: t for t in result.trajectories}
        assert "SymbolInfo#" in sym_map
        t = sym_map["SymbolInfo#"]
        assert t.trend == "stable"
        assert t.delta == 0
        assert t.first_degree == 162
        assert t.last_degree == 162

    def test_acceleration_detection(self):
        """A symbol whose in-degree doubles is 'accelerating'."""
        snaps = [
            _make_snapshot(0, hotspot_symbols=[("Logger#info()", 50)]),
            _make_snapshot(1, hotspot_symbols=[("Logger#info()", 70)]),
            _make_snapshot(2, hotspot_symbols=[("Logger#info()", 90)]),
            _make_snapshot(3, hotspot_symbols=[("Logger#info()", 110)]),
        ]
        result = compute_hotspot_velocity(snaps, acceleration_threshold=2.0)

        sym_map = {t.symbol: t for t in result.trajectories}
        t = sym_map["Logger#info()"]
        assert t.trend == "accelerating"
        assert t.first_degree == 50
        assert t.last_degree == 110

    def test_new_emergence(self):
        """A symbol absent at first then present is classified as 'new'."""
        snaps = [
            _make_snapshot(0, hotspot_symbols=[("OldSym#", 100)]),
            _make_snapshot(1, hotspot_symbols=[("OldSym#", 100), ("NewSym#", 30)]),
            _make_snapshot(2, hotspot_symbols=[("OldSym#", 100), ("NewSym#", 60)]),
        ]
        result = compute_hotspot_velocity(snaps)

        sym_map = {t.symbol: t for t in result.trajectories}
        assert sym_map["NewSym#"].trend == "new"

    def test_empty_input(self):
        """Empty snapshot list returns empty result."""
        result = compute_hotspot_velocity([])
        assert result.snapshot_count == 0
        assert result.trajectories == []


# ============================================================
# COUPLING DRIFT TESTS (4)
# ============================================================

class TestCouplingDrift:
    def test_density_decrease_improving(self):
        """Density decrease > 10% => architecture_health='improving'."""
        # First snapshot: 30 cross-pkg edges, 10 packages => density 0.3
        # Last snapshot: 30 cross-pkg edges, 20 packages => density 0.075
        snaps = [
            _make_snapshot(0, package_count=10, cross_package_edges=30),
            _make_snapshot(1, package_count=15, cross_package_edges=30),
            _make_snapshot(2, package_count=20, cross_package_edges=30),
        ]
        result = compute_coupling_drift(snaps)
        assert result.architecture_health == "improving"
        assert result.first_density > result.last_density

    def test_density_increase_degrading(self):
        """Density increase > 10% => architecture_health='degrading'."""
        snaps = [
            _make_snapshot(0, package_count=10, cross_package_edges=10),
            _make_snapshot(1, package_count=10, cross_package_edges=30),
            _make_snapshot(2, package_count=10, cross_package_edges=50),
        ]
        result = compute_coupling_drift(snaps)
        assert result.architecture_health == "degrading"

    def test_growing_pair_detected(self):
        """A package pair with growing edge count is flagged."""
        matrix0 = [("pkg_a", "pkg_b", "import", 5)]
        matrix1 = [("pkg_a", "pkg_b", "import", 15)]
        snaps = [
            _make_snapshot(0, typed_edge_matrix=matrix0),
            _make_snapshot(1, typed_edge_matrix=matrix1),
        ]
        result = compute_coupling_drift(snaps, min_delta=3)
        growing = [p for p in result.pair_drifts if p.trend == "growing"]
        assert len(growing) >= 1
        assert growing[0].source_package == "pkg_a"

    def test_insufficient_data(self):
        """Single snapshot returns insufficient_data."""
        result = compute_coupling_drift([_make_snapshot(0)])
        assert result.architecture_health == "insufficient_data"


# ============================================================
# CYCLE EVOLUTION TESTS (3)
# ============================================================

class TestCycleEvolution:
    def test_persistent_cycles(self):
        """Cycles present in all snapshots are 'persistent'."""
        cycle = [("A", "B")]
        snaps = [_make_snapshot(i, cycle_edges=cycle) for i in range(5)]
        result = compute_cycle_evolution(snaps)

        assert result.persistent_count == 1
        assert result.introduced_count == 0
        assert result.broken_count == 0

    def test_introduced_cycle(self):
        """A cycle appearing mid-timeline is 'introduced'."""
        snaps = [
            _make_snapshot(0, cycle_edges=[]),
            _make_snapshot(1, cycle_edges=[]),
            _make_snapshot(2, cycle_edges=[("X", "Y")]),
            _make_snapshot(3, cycle_edges=[("X", "Y")]),
        ]
        result = compute_cycle_evolution(snaps)

        assert result.introduced_count == 1
        assert result.persistent_count == 0

    def test_broken_cycle(self):
        """A cycle present at first but absent at last is 'broken'."""
        snaps = [
            _make_snapshot(0, cycle_edges=[("M", "N")]),
            _make_snapshot(1, cycle_edges=[("M", "N")]),
            _make_snapshot(2, cycle_edges=[]),
            _make_snapshot(3, cycle_edges=[]),
        ]
        result = compute_cycle_evolution(snaps)

        assert result.broken_count == 1
        assert result.persistent_count == 0


# ============================================================
# STRUCTURAL REVERTS TESTS (2)
# ============================================================

class TestStructuralReverts:
    def test_no_gaps_no_reverts(self):
        """Provenance with no gaps produces 0 reverts."""
        prov = {
            ("a", "b", "import"): _make_provenance("a", "b", "import"),
        }
        result = compute_structural_reverts(prov)
        assert result.edges_with_gaps == 0
        assert result.total_revert_count == 0

    def test_gap_detected_as_revert(self):
        """Provenance with gaps produces structural reverts."""
        prov = {
            ("a", "b", "import"): _make_provenance(
                "a", "b", "import",
                gaps=[("commit2", "commit3")],
            ),
            ("c", "d", "call"): _make_provenance(
                "c", "d", "call",
                gaps=[("commit2", "commit3"), ("commit5", "commit6")],
            ),
        }
        result = compute_structural_reverts(prov)
        assert result.edges_with_gaps == 2
        assert result.total_revert_count == 3  # 1 + 2


# ============================================================
# BOUNDARY STABILITY TESTS (3)
# ============================================================

class TestBoundaryStability:
    def test_load_bearing_classification(self):
        """Boundary present since first snapshot with high edge count is 'load_bearing'."""
        first_commit = f"{0:040x}"
        prov = {
            ("pkg_a", "pkg_b", "import"): _make_provenance(
                "pkg_a", "pkg_b", "import",
                first_commit=first_commit, lifespan=5,
            ),
        }
        # Include typed_edge_matrix in last snapshot so total_edge_count >= threshold
        snaps = [
            _make_snapshot(0, typed_edge_matrix=[("pkg_a", "pkg_b", "import", 10)]),
            _make_snapshot(1, typed_edge_matrix=[("pkg_a", "pkg_b", "import", 10)]),
            _make_snapshot(2, typed_edge_matrix=[("pkg_a", "pkg_b", "import", 10)]),
            _make_snapshot(3, typed_edge_matrix=[("pkg_a", "pkg_b", "import", 10)]),
            _make_snapshot(4, typed_edge_matrix=[("pkg_a", "pkg_b", "import", 10)]),
        ]
        result = compute_boundary_stability(snaps, prov, load_bearing_threshold=5)
        assert result.load_bearing_count >= 1

    def test_recent_classification(self):
        """Boundary not present in first snapshot is 'recent'."""
        # Provenance first_seen is NOT the first snapshot's commit
        first_snap_commit = f"{0:040x}"
        later_commit = f"{2:040x}"
        prov = {
            ("new_a", "new_b", "import"): _make_provenance(
                "new_a", "new_b", "import",
                first_commit=later_commit, lifespan=2,
            ),
        }
        snaps = [
            _make_snapshot(0),
            _make_snapshot(1),
            _make_snapshot(2, typed_edge_matrix=[("new_a", "new_b", "import", 3)]),
            _make_snapshot(3, typed_edge_matrix=[("new_a", "new_b", "import", 3)]),
        ]
        result = compute_boundary_stability(snaps, prov)
        recent = [b for b in result.boundaries if b.classification == "recent"]
        assert len(recent) >= 1

    def test_volatile_classification(self):
        """Boundary with gaps is 'volatile'."""
        first_commit = f"{0:040x}"
        prov = {
            ("vol_a", "vol_b", "import"): _make_provenance(
                "vol_a", "vol_b", "import",
                first_commit=first_commit, lifespan=5,
                gaps=[("commit2", "commit3")],
            ),
        }
        snaps = [_make_snapshot(i) for i in range(5)]
        result = compute_boundary_stability(snaps, prov)
        volatile = [b for b in result.boundaries if b.classification == "volatile"]
        assert len(volatile) >= 1


# ============================================================
# REPORT ORCHESTRATION TESTS (8)
# ============================================================

class TestReport:
    def _make_standard_snapshots(self, count=4):
        """Create a standard set of snapshots for report tests."""
        return [
            _make_snapshot(
                i,
                total_nodes=100 + i * 50,
                total_edges=80 + i * 30,
                hotspot_symbols=[("SymA#", 50 + i * 10), ("SymB#", 30)],
                typed_edge_matrix=[("p1", "p2", "import", 5 + i)],
                cycle_edges=[("CycA", "CycB")],
                package_count=10 + i,
                cross_package_edges=30 + i * 5,
            )
            for i in range(count)
        ]

    def _make_standard_provenance(self):
        first_commit = f"{0:040x}"
        return {
            ("p1", "p2", "import"): _make_provenance(
                "p1", "p2", "import", first_commit=first_commit,
            ),
        }

    def test_full_report_runs(self):
        """Full report with all analyses runs without error."""
        snaps = self._make_standard_snapshots()
        prov = self._make_standard_provenance()
        report = generate_report(snaps, prov)
        assert report.hotspot_velocity is not None
        assert report.coupling_drift is not None
        assert report.cycle_evolution is not None
        assert report.structural_reverts is not None
        assert report.boundary_stability is not None

    def test_lightweight_skips_p2(self):
        """Lightweight mode skips P2 analyses."""
        snaps = self._make_standard_snapshots()
        prov = self._make_standard_provenance()
        report = generate_report(snaps, prov, lightweight=True)
        assert report.coupling_concentration is None
        assert report.inheritance_impact is None
        assert report.hotspot_velocity is not None  # P0 still runs

    def test_single_analysis(self):
        """Single analysis mode runs only one analysis."""
        snaps = self._make_standard_snapshots()
        prov = self._make_standard_provenance()
        report = generate_report(snaps, prov, single_analysis="hotspot_velocity")
        assert report.hotspot_velocity is not None
        assert report.coupling_drift is None
        assert report.cycle_evolution is None

    def test_format_report_text(self):
        """Report formatting produces valid text."""
        snaps = self._make_standard_snapshots()
        prov = self._make_standard_provenance()
        report = generate_report(snaps, prov)
        text = format_report_text(report)
        assert "DEEP HISTORY TEMPORAL ANALYSIS REPORT" in text
        assert "HOTSPOT VELOCITY" in text
        assert "COUPLING DRIFT" in text
        assert "CYCLE EVOLUTION" in text

    def test_health_verdict_improving(self):
        """Health verdict reflects improving architecture."""
        # Decreasing density = improving
        snaps = [
            _make_snapshot(0, package_count=10, cross_package_edges=30,
                          hotspot_symbols=[("A#", 50)],
                          cycle_edges=[]),
            _make_snapshot(1, package_count=20, cross_package_edges=30,
                          hotspot_symbols=[("A#", 50)],
                          cycle_edges=[]),
        ]
        prov = {}
        report = generate_report(snaps, prov)
        assert report.architecture_health == "improving"

    def test_health_verdict_degrading(self):
        """Health verdict reflects degrading architecture."""
        snaps = [
            _make_snapshot(0, package_count=10, cross_package_edges=10,
                          hotspot_symbols=[("A#", 10)],
                          cycle_edges=[]),
            _make_snapshot(1, package_count=10, cross_package_edges=50,
                          hotspot_symbols=[("A#", 10)],
                          cycle_edges=[("X", "Y")]),
        ]
        prov = {}
        report = generate_report(snaps, prov)
        assert report.architecture_health == "degrading"

    def test_empty_report(self):
        """Empty snapshot list produces empty report."""
        report = generate_report([], {})
        assert report.snapshot_count == 0
        assert report.architecture_health == "insufficient_data"

    def test_timings_present(self):
        """All run analyses have timing data."""
        snaps = self._make_standard_snapshots()
        prov = self._make_standard_provenance()
        report = generate_report(snaps, prov)
        assert "hotspot_velocity" in report.analysis_timings
        assert "coupling_drift" in report.analysis_timings
        assert "cycle_evolution" in report.analysis_timings
        assert all(v >= 0 for v in report.analysis_timings.values())


# ============================================================
# TYPESCRIPT-SPECIFIC TESTS (4)
# ============================================================

class TestTypeScriptSpecific:
    """Tests verifying analyses work correctly with TypeScript-style symbols."""

    def test_ts_hotspot_symbols(self):
        """TypeScript symbols (e.g. 'module.Class.method') work in hotspot tracking."""
        snaps = [
            _make_snapshot(0, hotspot_symbols=[
                ("src/components/Button.tsx#Button#render", 50),
                ("src/utils/api.ts#fetchData", 30),
            ]),
            _make_snapshot(1, hotspot_symbols=[
                ("src/components/Button.tsx#Button#render", 55),
                ("src/utils/api.ts#fetchData", 80),
            ]),
        ]
        result = compute_hotspot_velocity(snaps)
        sym_map = {t.symbol: t for t in result.trajectories}
        assert "src/utils/api.ts#fetchData" in sym_map

    def test_ts_package_pair_drift(self):
        """TypeScript-style package paths work in coupling drift."""
        matrix0 = [("src/components", "src/utils", "import", 10)]
        matrix1 = [("src/components", "src/utils", "import", 25)]
        snaps = [
            _make_snapshot(0, typed_edge_matrix=matrix0),
            _make_snapshot(1, typed_edge_matrix=matrix1),
        ]
        result = compute_coupling_drift(snaps, min_delta=3)
        assert len(result.pair_drifts) >= 1
        assert result.pair_drifts[0].source_package == "src/components"

    def test_ts_cycle_edges(self):
        """TypeScript-style cycle edges are correctly tracked."""
        snaps = [
            _make_snapshot(0, cycle_edges=[
                ("src/a.ts#ClassA", "src/b.ts#ClassB"),
            ]),
            _make_snapshot(1, cycle_edges=[
                ("src/a.ts#ClassA", "src/b.ts#ClassB"),
            ]),
        ]
        result = compute_cycle_evolution(snaps)
        assert result.persistent_count == 1

    def test_ts_boundary_stability(self):
        """TypeScript-style package names work in boundary stability."""
        first_commit = f"{0:040x}"
        prov = {
            ("src/components", "src/hooks", "import"): _make_provenance(
                "src/components", "src/hooks", "import",
                first_commit=first_commit, lifespan=3,
            ),
        }
        snaps = [
            _make_snapshot(0, typed_edge_matrix=[("src/components", "src/hooks", "import", 8)]),
            _make_snapshot(1, typed_edge_matrix=[("src/components", "src/hooks", "import", 8)]),
            _make_snapshot(2, typed_edge_matrix=[("src/components", "src/hooks", "import", 8)]),
        ]
        result = compute_boundary_stability(snaps, prov, load_bearing_threshold=5)
        assert result.load_bearing_count >= 1


# ============================================================
# COUPLING CONCENTRATION TESTS (2)
# ============================================================

class TestCouplingConcentration:
    def _make_graph_dict(
        self,
        nodes: List[Dict[str, Any]],
        edges: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        return {"nodes": nodes, "edges": edges}

    def test_god_object_detection(self):
        """A symbol with high in-degree ratio is flagged as god-object."""
        # Last graph: SymA has 25 incoming edges out of 30 total => high concentration
        last_graph = self._make_graph_dict(
            nodes=[
                {"id": "SymA#", "file_path": "src/god.py"},
                {"id": "SymB#", "file_path": "src/normal.py"},
                {"id": "SymC#", "file_path": "src/caller1.py"},
            ],
            edges=[
                {"source": f"caller{i}", "target": "SymA#", "dependency_type": "import"}
                for i in range(25)
            ] + [
                {"source": "SymA#", "target": "SymB#", "dependency_type": "contains"}
                for _ in range(5)
            ],
        )
        first_graph = self._make_graph_dict(
            nodes=[
                {"id": "SymA#", "file_path": "src/god.py"},
            ],
            edges=[
                {"source": f"caller{i}", "target": "SymA#", "dependency_type": "import"}
                for i in range(10)
            ],
        )

        snaps = [
            _make_snapshot(0, total_edges=10),
            _make_snapshot(1, total_edges=30),
        ]

        def loader(prefix):
            if prefix == snaps[0].commit_hash[:12]:
                return first_graph
            return last_graph

        result = compute_coupling_concentration(snaps, loader, concentration_threshold=0.3)
        assert result.total_candidates >= 1
        assert result.candidates[0].symbol == "SymA#"

    def test_no_graph_loader_returns_empty(self):
        """Without graph loader, coupling concentration returns empty result."""
        snaps = [_make_snapshot(0), _make_snapshot(1)]
        result = compute_coupling_concentration(snaps, lambda x: None)
        assert result.total_candidates == 0


# ============================================================
# INHERITANCE IMPACT TESTS (2)
# ============================================================

class TestInheritanceImpact:
    def _make_override_graph(self, base_method: str, override_count: int) -> Dict[str, Any]:
        """Create a graph with a base method and N overrides."""
        nodes = [{"id": base_method, "file_path": "src/base.py"}]
        edges = []
        for i in range(override_count):
            child = f"Child{i}#{base_method.split('#')[-1]}"
            nodes.append({"id": child, "file_path": f"src/child{i}.py"})
            edges.append({
                "source": child,
                "target": base_method,
                "dependency_type": "overrides",
            })
        return {"nodes": nodes, "edges": edges}

    def test_override_chain_detection(self):
        """Base method with many overrides is detected with correct multiplier."""
        first_graph = self._make_override_graph("Base#_traverse_tree", 4)
        last_graph = self._make_override_graph("Base#_traverse_tree", 8)

        # Use distinct commit hash prefixes so loader can differentiate
        snap0 = _make_snapshot(0)
        snap0.commit_hash = "a" * 40
        snap1 = _make_snapshot(1)
        snap1.commit_hash = "b" * 40
        snaps = [snap0, snap1]

        def loader(prefix):
            if prefix == snap0.commit_hash[:12]:
                return first_graph
            return last_graph

        result = compute_inheritance_impact_drift(snaps, loader, min_overrides=4)
        assert len(result.chains) >= 1
        chain = result.chains[0]
        assert chain.override_count_first == 4
        assert chain.override_count_last == 8
        assert chain.multiplier == 8.0
        assert chain.trend == "growing"

    def test_no_graph_returns_empty(self):
        """Without loadable graphs, inheritance impact returns empty."""
        snaps = [_make_snapshot(0), _make_snapshot(1)]
        result = compute_inheritance_impact_drift(snaps, lambda x: None, min_overrides=2)
        assert len(result.chains) == 0
        assert result.max_multiplier == 0.0
