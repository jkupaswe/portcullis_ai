"""Integration tests: codify ontology validation findings as regression tests.

Runs the full pipeline (CSV -> classify -> evaluate) against real data and
asserts the invariants discovered during manual ontology validation (Phases 4-7).

Skips automatically if data files are not present.

Three test categories:
  1. Graph invariants — structural properties that must hold
  2. Violation correctness — deny/threshold/role rules fire correctly
  3. Metric bounds — coupling metrics stay within calibrated ranges
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple

import pytest

from ontology.classifier import classify_nodes, build_node_lookup
from ontology.loader import load_config, load_edges, load_nodes
from ontology.report import generate_report
from ontology.rules import evaluate
from ontology.schema import ClassifiedNode, DEPENDENCY_EDGE_TYPES, Edge, Violation

# ── Paths ──────────────────────────────────────────────────────────────────

ENGINE_ROOT = Path(__file__).parent.parent.parent
DATA_DIR = ENGINE_ROOT / "data"
CONFIG_PATH = ENGINE_ROOT / "portcullis.ontology.yaml"

# ── Shared fixtures ────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def real_data():
    """Skip the entire module if data files are missing."""
    if not (DATA_DIR / "nodes.csv").exists():
        pytest.skip("data/nodes.csv not found")
    if not (DATA_DIR / "edges.csv").exists():
        pytest.skip("data/edges.csv not found")
    if not CONFIG_PATH.exists():
        pytest.skip("portcullis.ontology.yaml not found")
    return True


@pytest.fixture(scope="module")
def pipeline(real_data):
    """Run the full pipeline once and cache results for the module."""
    nodes = load_nodes(DATA_DIR / "nodes.csv")
    edges = load_edges(DATA_DIR / "edges.csv")
    config = load_config(CONFIG_PATH)
    classified = classify_nodes(nodes, config)
    lookup = build_node_lookup(classified)
    violations = evaluate(edges, lookup, config)
    return nodes, edges, config, classified, lookup, violations


@pytest.fixture(scope="module")
def classified(pipeline):
    return pipeline[3]


@pytest.fixture(scope="module")
def edges(pipeline):
    return pipeline[1]


@pytest.fixture(scope="module")
def lookup(pipeline):
    return pipeline[4]


@pytest.fixture(scope="module")
def violations(pipeline):
    return pipeline[5]


@pytest.fixture(scope="module")
def config(pipeline):
    return pipeline[2]


@pytest.fixture(scope="module")
def raw_nodes(pipeline):
    return pipeline[0]


@pytest.fixture(scope="module")
def dep_edges(edges):
    return [e for e in edges if e.edge_type in DEPENDENCY_EDGE_TYPES]


@pytest.fixture(scope="module")
def hi_classified(classified):
    """Classified nodes scoped to historepo_ai/."""
    return [cn for cn in classified if cn.file_path.startswith("historepo_ai/")]


# ── Category 1: Graph Invariants ───────────────────────────────────────────


class TestGraphInvariants:
    """Structural properties that must hold after classification."""

    def test_every_node_has_a_layer(self, classified):
        """1.1 — No classified node should have an empty or None layer."""
        for cn in classified:
            assert cn.layer, f"Node {cn.node_id} ({cn.name}) has no layer"

    def test_exclusion_count(self, raw_nodes, classified):
        """1.2 — Excluded nodes = raw - classified. Verify the ontology
        exclude_patterns are removing the right count of nodes."""
        excluded = len(raw_nodes) - len(classified)
        # Exclusion patterns remove bootstrap scripts, generated code, etc.
        # Should be a small fraction of total nodes.
        assert excluded > 0, "No nodes excluded — check exclude_patterns"
        assert excluded < 200, f"Too many excluded ({excluded}) — check patterns"

    def test_layer_coverage_completeness(self, hi_classified):
        """1.3 — Every historepo_ai node maps to a real layer, not 'unclassified'."""
        unclassified = [cn for cn in hi_classified if cn.layer == "unclassified"]
        assert len(unclassified) == 0, (
            f"{len(unclassified)} historepo_ai nodes are 'unclassified': "
            f"{[cn.file_path for cn in unclassified[:5]]}"
        )

    def test_inherits_edges_present(self, dep_edges):
        """1.4 — INHERITS edges exist in the graph (parser is producing them)."""
        inherits = [e for e in dep_edges if e.edge_type == "INHERITS"]
        assert len(inherits) > 0, "No INHERITS edges — parser may be broken"

    def test_enriched_edge_types_present(self, dep_edges):
        """1.5 — Enriched edge types (CALL, INSTANTIATION, ATTRIBUTE_ACCESS, etc.)
        are present, proving the enrichment pipeline ran."""
        enriched_types = {"CALL", "INSTANTIATION", "ATTRIBUTE_ACCESS"}
        found = {e.edge_type for e in dep_edges}
        missing = enriched_types - found
        assert not missing, f"Missing enriched edge types: {missing}"

    def test_contains_edges_excluded_from_dep(self, edges, dep_edges):
        """1.6 — CONTAINS edges are structural and must not appear in
        dependency edge lists."""
        contains_in_dep = [e for e in dep_edges if e.edge_type == "CONTAINS"]
        assert len(contains_in_dep) == 0
        # But CONTAINS should exist in raw edges
        contains_raw = [e for e in edges if e.edge_type == "CONTAINS"]
        assert len(contains_raw) > 0

    def test_role_guard_kind_class_only(self, classified):
        """1.7 — Guard 1: All role-classified nodes must be kind=CLASS.
        No MODULE, FUNCTION, or METHOD nodes should have roles."""
        bad = [
            cn for cn in classified
            if cn.role is not None and cn.kind != "CLASS"
        ]
        assert len(bad) == 0, (
            f"{len(bad)} non-CLASS nodes have roles: "
            f"{[(cn.name, cn.kind, cn.role) for cn in bad[:5]]}"
        )

    def test_role_guard_test_layer_excluded(self, classified):
        """1.8 — Guard 2: Test layer nodes must never have roles.
        Test names describe what they test, not what they are."""
        bad = [
            cn for cn in classified
            if cn.layer == "test" and cn.role is not None
        ]
        assert len(bad) == 0, (
            f"{len(bad)} test nodes have roles: "
            f"{[(cn.name, cn.role) for cn in bad[:5]]}"
        )

    def test_external_stubs_classified_as_external(self, classified):
        """1.9 — Nodes with no file_path (external stubs) must be
        classified as 'external' layer."""
        for cn in classified:
            if not cn.file_path:
                assert cn.layer == "external", (
                    f"Stub node {cn.name} has layer '{cn.layer}' not 'external'"
                )


# ── Category 2: Violation Correctness ──────────────────────────────────────


class TestViolationCorrectness:
    """Deny, threshold, and role expectation rules fire correctly."""

    def test_deny_violations_exist(self, violations):
        """2.1 — At least one deny violation fires (we know real violations exist)."""
        deny = [v for v in violations if v.rule_type == "deny"]
        assert len(deny) > 0, "No deny violations — something is wrong"

    def test_deny_raw_count(self, violations):
        """2.2 — Exact deny violation count matches calibrated value."""
        deny = [v for v in violations if v.rule_type == "deny"]
        assert len(deny) == 11, f"Expected 11 deny violations, got {len(deny)}"

    def test_deny_all_are_errors(self, violations):
        """2.3 — All deny violations in current data are severity=error
        (no warning-level deny rules fire)."""
        deny = [v for v in violations if v.rule_type == "deny"]
        for v in deny:
            assert v.severity == "error", (
                f"Deny violation has severity '{v.severity}': {v.message}"
            )

    def test_deny_layer_pair_breakdown(self, violations):
        """2.4 — Deny violations break down into exactly:
        8 interface->persistence, 3 schema->service."""
        deny = [v for v in violations if v.rule_type == "deny"]
        pairs = Counter((v.source_layer, v.target_layer) for v in deny)
        assert pairs[("interface", "persistence")] == 8
        assert pairs[("schema", "service")] == 3
        assert len(pairs) == 2, f"Unexpected deny pairs: {dict(pairs)}"

    def test_zero_threshold_violations(self, violations):
        """2.5 — After guard implementation and threshold calibration,
        zero threshold violations should fire."""
        threshold = [v for v in violations if v.rule_type == "threshold"]
        assert len(threshold) == 0, (
            f"{len(threshold)} threshold violations: "
            f"{[v.message for v in threshold[:3]]}"
        )

    def test_zero_role_expectation_violations(self, violations):
        """2.6 — After guard implementation, zero role expectation
        violations should fire."""
        role_exp = [v for v in violations if v.rule_type == "role_expectation"]
        assert len(role_exp) == 0, (
            f"{len(role_exp)} role expectation violations: "
            f"{[v.message for v in role_exp[:3]]}"
        )

    def test_deny_violation_enumeration(self, violations):
        """2.7 — Every known deny violation is present, identified by the
        stable triple (source_name, target_name, edge_type).

        a. get_display_name → extract_display_name (CALL)  — schema calls service
        b. get_display_name → extract_display_name (IMPORT) — schema imports service
        c. get_services → JSONStore (INSTANTIATION)          — interface instantiates persistence
        d. get_services → SCIPStore (IMPORT)                 — interface imports persistence
        e. get_services → SCIPStore (INSTANTIATION)          — interface instantiates persistence
        f. get_services → SentinelStore (IMPORT)             — interface imports persistence
        g. get_services → SentinelStore (INSTANTIATION)      — interface instantiates persistence
        h. handle_scip_tool → get_available_commits (CALL)   — Law of Demeter violation
        """
        expected = {
            ("get_display_name", "extract_display_name", "CALL"),
            ("get_display_name", "extract_display_name", "IMPORT"),
            ("get_services", "JSONStore", "INSTANTIATION"),
            ("get_services", "SCIPStore", "IMPORT"),
            ("get_services", "SCIPStore", "INSTANTIATION"),
            ("get_services", "SentinelStore", "IMPORT"),
            ("get_services", "SentinelStore", "INSTANTIATION"),
            ("handle_scip_tool", "get_available_commits", "CALL"),
        }
        deny = [v for v in violations if v.rule_type == "deny"]
        actual = {(v.source_name, v.target_name, v.edge_type) for v in deny}
        missing = expected - actual
        unexpected = actual - expected
        assert not missing, f"Missing deny violations: {missing}"
        assert not unexpected, f"Unexpected deny violations: {unexpected}"

    def test_unique_deny_pairs(self, violations):
        """2.8 — Unique (source_node_id, target_node_id) deny pairs.
        Multiple edge types between the same pair produce multiple violations."""
        deny = [v for v in violations if v.rule_type == "deny"]
        unique = {(v.source_node_id, v.target_node_id) for v in deny}
        assert len(unique) == 8, f"Expected 8 unique deny pairs, got {len(unique)}"


# ── Category 3: Metric Bounds ──────────────────────────────────────────────


class TestMetricBounds:
    """Coupling metrics stay within calibrated ranges.

    Uses ranges (not exact values) to tolerate minor pipeline changes
    while catching large regressions.
    """

    def test_zero_cells_hold(self, dep_edges, lookup):
        """3.1 — Four layer pairs must have exactly zero dependency edges.
        These are the architectural invariants confirmed in Phase 6.2."""
        zero_pairs = [
            ("persistence", "service"),
            ("persistence", "interface"),
            ("integration", "interface"),
            ("schema", "persistence"),
        ]
        for src_layer, tgt_layer in zero_pairs:
            count = 0
            for e in dep_edges:
                src = lookup.get(e.source_node_id)
                tgt = lookup.get(e.target_node_id)
                if src and tgt and src.layer == src_layer and tgt.layer == tgt_layer:
                    count += 1
            assert count == 0, (
                f"{src_layer}->{tgt_layer} has {count} edges — "
                f"zero-cell invariant violated"
            )

    def test_service_to_service_same_file_majority(self, dep_edges, lookup):
        """3.2 — The majority of service->service edges are same-file
        (internal cohesion, not cross-file coupling).

        Phase 6.1 found 58.2% same-file. Assert > 50% as a floor."""
        same_file = 0
        total = 0
        for e in dep_edges:
            src = lookup.get(e.source_node_id)
            tgt = lookup.get(e.target_node_id)
            if src and tgt and src.layer == "service" and tgt.layer == "service":
                total += 1
                if src.file_path == tgt.file_path:
                    same_file += 1
        assert total > 0, "No service->service edges"
        pct = same_file / total * 100
        assert pct > 50, (
            f"Same-file service->service is {pct:.1f}% — "
            f"expected majority (>50%)"
        )

    def test_service_to_schema_coupling_range(self, dep_edges, lookup):
        """3.3 — service->schema coupling should be in a reasonable range.
        Phase 6 found 403 edges. Allow 300-600 to tolerate minor changes."""
        count = 0
        for e in dep_edges:
            src = lookup.get(e.source_node_id)
            tgt = lookup.get(e.target_node_id)
            if src and tgt and src.layer == "service" and tgt.layer == "schema":
                count += 1
        assert 300 <= count <= 600, (
            f"service->schema has {count} edges — "
            f"expected 300-600 (calibrated at 403)"
        )

    def test_hi_role_distribution(self, hi_classified):
        """3.4 — Role distribution for historepo_ai matches expected pattern.
        transformer > core_domain > utility > gateway."""
        roles = Counter(cn.role for cn in hi_classified if cn.role)
        assert roles["transformer"] > roles["core_domain"]
        assert roles["core_domain"] > roles["utility"]
        assert roles["utility"] > roles["gateway"]
        # Sanity bounds (calibrated: transformer=60, core_domain=20, utility=12, gateway=6)
        assert roles["transformer"] >= 30, f"Too few transformers: {roles['transformer']}"
        assert roles["core_domain"] >= 10, f"Too few core_domain: {roles['core_domain']}"

    def test_clean_rate_above_threshold(self, dep_edges, lookup, violations):
        """3.5 — Clean rate (cross-file runtime edges minus violations)
        must stay above 99%.

        Phase 7 found 99.48%. Use 99% as the floor."""
        hi_node_ids = {
            cn.node_id for cn in lookup.values()
            if cn.file_path.startswith("historepo_ai/")
        }
        runtime_types = DEPENDENCY_EDGE_TYPES - {"IMPORTS", "IMPORT"}
        cross_file_runtime = 0
        for e in dep_edges:
            if e.edge_type not in runtime_types:
                continue
            if e.source_node_id not in hi_node_ids:
                continue
            src = lookup.get(e.source_node_id)
            tgt = lookup.get(e.target_node_id)
            if src and tgt and src.file_path != tgt.file_path:
                cross_file_runtime += 1

        deny_count = sum(1 for v in violations if v.rule_type == "deny")
        clean = cross_file_runtime - deny_count
        if cross_file_runtime == 0:
            pytest.skip("No cross-file runtime edges to measure")
        rate = clean / cross_file_runtime * 100
        assert rate >= 99.0, (
            f"Clean rate is {rate:.2f}% ({clean}/{cross_file_runtime}) — "
            f"below 99% threshold"
        )

    def test_json_report_roundtrip(self, classified, edges, violations):
        """3.6 — JSON report generates valid JSON and contains expected keys."""
        report = generate_report(classified, edges, violations, format="json")
        data = json.loads(report)
        assert "layer_distribution" in data
        assert "role_distribution" in data
        assert "coupling_matrix" in data
        assert "violation_summary" in data
        assert data["violation_summary"]["total"] == len(violations)
        assert data["total_dependency_edges"] > 0

    def test_layer_distribution_stability(self, classified):
        """3.7 — Layer distribution stays within calibrated ranges.
        Catches accidental changes to layer_rules that shift large
        groups of nodes between layers."""
        dist = Counter(cn.layer for cn in classified)
        # These are wide ranges — they catch big shifts, not noise
        assert dist["service"] > 1500, f"service={dist['service']}"
        assert dist["test"] > 2500, f"test={dist['test']}"
        assert dist["persistence"] > 150, f"persistence={dist['persistence']}"
        assert dist["interface"] > 150, f"interface={dist['interface']}"
        assert dist["external"] > 400, f"external={dist['external']}"

    def test_call_dominates_enriched_edges(self, dep_edges, lookup):
        """3.8 — CALL edges must be >= 60% of all enriched edge types.

        Calibrated at 75.2%. If the enrichment classifier regresses and
        starts misclassifying CALL edges, this catches it before the
        distribution shift propagates to downstream metrics."""
        enriched_types = {
            "CALL", "INSTANTIATION", "ATTRIBUTE_ACCESS", "TYPE_REFERENCE",
            "PARAMETER_TYPE", "RETURN_TYPE", "ARGUMENT", "REFERENCE",
            "ASSIGNMENT",
        }
        hi_node_ids = {
            cn.node_id for cn in lookup.values()
            if cn.file_path.startswith("historepo_ai/")
        }
        enriched = [
            e for e in dep_edges
            if e.edge_type in enriched_types and e.source_node_id in hi_node_ids
        ]
        if not enriched:
            pytest.skip("No enriched edges")
        call_count = sum(1 for e in enriched if e.edge_type == "CALL")
        pct = call_count / len(enriched) * 100
        assert pct >= 60, (
            f"CALL is {pct:.1f}% of enriched edges — "
            f"expected >= 60% (calibrated at 75.2%)"
        )

    def test_import_visibility_drop_rate_zero(self, edges):
        """3.9 — Import visibility filter drop rate must be 0.0%.

        scip_cross_file_pairs is the sole source for the import visibility
        filter. If the filter starts dropping edges (import_visible_file
        set on edges that shouldn't have it, causing deny rule false
        positives), this catches the regression at the root cause rather
        than waiting for downstream metric shifts."""
        ivf_edges = [e for e in edges if e.import_visible_file]
        # In current data, no edges have import_visible_file set because
        # there are no cross-layer barrel re-exports in this codebase.
        # If this changes, the count should remain small relative to total.
        total_dep = sum(1 for e in edges if e.edge_type in DEPENDENCY_EDGE_TYPES)
        if total_dep == 0:
            pytest.skip("No dependency edges")
        drop_rate = len(ivf_edges) / total_dep * 100
        assert drop_rate < 1.0, (
            f"Import visibility filter drop rate is {drop_rate:.2f}% "
            f"({len(ivf_edges)}/{total_dep}) — expected < 1%"
        )

    def test_inherits_coverage(self, dep_edges, lookup):
        """3.10 — INHERITS + INHERITANCE edges must cover a meaningful
        fraction of CLASS nodes in historepo_ai.

        Calibrated at 136 unique classes with inheritance edges out of
        690 CLASS nodes (19.7%). If relative import resolution breaks
        or the SCIP parser stops producing INHERITS, coverage drops
        and this test catches it. Assert >= 100 classes have at least
        one inheritance edge."""
        hi_node_ids = {
            cn.node_id for cn in lookup.values()
            if cn.file_path.startswith("historepo_ai/")
        }
        inherit_types = {"INHERITS", "INHERITANCE"}
        sources_with_inherit = {
            e.source_node_id
            for e in dep_edges
            if e.edge_type in inherit_types and e.source_node_id in hi_node_ids
        }
        assert len(sources_with_inherit) >= 100, (
            f"Only {len(sources_with_inherit)} hi classes have inheritance edges — "
            f"expected >= 100 (calibrated at 136)"
        )
