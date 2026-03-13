"""Synthetic fixture tests for TypeScript ontology rule logic.

Validates that the ontology pipeline (layer classification, deny rules,
threshold rules, role rules, role expectation rules) works identically
for TypeScript codebases.  Exercises TS-specific constructs:
  - interface → CLASS (design decision D1)
  - enum → CLASS (design decision D1)
  - arrow function → FUNCTION (Guard 1 prevents role)
  - .tsx file extension (TSX grammar selection)
  - __tests__/ directory (Jest convention for test layer)
  - index.ts barrel re-export pattern
"""

from __future__ import annotations

import pytest

from ontology.schema import DEPENDENCY_EDGE_TYPES

from tests.fixtures.conftest_ts import ts_analysis  # noqa: F401 — fixture import

pytestmark = pytest.mark.synthetic


# ── Category 1: Deny Rules Fire ────────────────────────────────────────────


class TestTSDenyRulesFire:
    """Violations that MUST be detected with TS file paths."""

    def test_ts_d1_interface_to_persistence(self, ts_analysis):
        """Interface→persistence INSTANTIATION fires on .tsx route file."""
        violations = [
            v for v in ts_analysis.violations
            if v.rule_type == "deny"
            and v.source_node_id == "ts_d1_route_handler"
            and v.edge_type == "INSTANTIATION"
        ]
        assert len(violations) == 1, (
            f"Expected 1 INSTANTIATION violation from .tsx route, got {len(violations)}"
        )
        assert violations[0].source_layer == "interface"
        assert violations[0].target_layer == "persistence"

    def test_ts_d2_schema_imports_service(self, ts_analysis):
        """Schema→service IMPORT + CALL fires on TS model file."""
        violations = [
            v for v in ts_analysis.violations
            if v.rule_type == "deny"
            and v.source_node_id == "ts_d2_order_dto"
        ]
        edge_types = {v.edge_type for v in violations}
        assert len(violations) == 2, (
            f"Expected 2 violations (IMPORT + CALL), got {len(violations)}"
        )
        assert "IMPORT" in edge_types
        assert "CALL" in edge_types

    def test_ts_d3_observability_warning(self, ts_analysis):
        """Observability→service fires with warning severity."""
        violations = [
            v for v in ts_analysis.violations
            if v.rule_type == "deny"
            and v.source_node_id == "ts_d3_metrics"
        ]
        assert len(violations) == 1
        assert violations[0].severity == "warning"

    def test_deny_violation_count(self, ts_analysis):
        """Total deny violations: D1(1) + D2(2) + D3(1) = 4."""
        deny = [v for v in ts_analysis.violations if v.rule_type == "deny"]
        assert len(deny) == 4, (
            f"Expected 4 deny violations, got {len(deny)}. "
            f"Violations: {[(v.source_node_id, v.target_node_id, v.edge_type) for v in deny]}"
        )


# ── Category 2: TS-Specific Construct Classification ──────────────────────


class TestTSConstructClassification:
    """TypeScript constructs mapped to CodeNode kinds get correct classification."""

    def test_interface_as_class_gets_role(self, ts_analysis):
        """TS interface mapped to CLASS should get core_domain role.

        Design decision D1: interface → kind=CLASS.
        Role rule: name_contains 'service' + kind CLASS → core_domain.
        """
        node = ts_analysis.lookup["ts_r1_user_service"]
        assert node.kind == "CLASS"
        assert node.layer == "service"
        assert node.role == "core_domain", (
            f"TS interface-as-CLASS got role '{node.role}', expected 'core_domain'"
        )

    def test_enum_as_class_no_matching_role(self, ts_analysis):
        """TS enum mapped to CLASS — no role rule matches 'Status'."""
        node = ts_analysis.lookup["ts_r2_status"]
        assert node.kind == "CLASS"
        assert node.layer == "schema"
        assert node.role is None, (
            f"Enum 'Status' should have no role, got '{node.role}'"
        )

    def test_arrow_function_no_role(self, ts_analysis):
        """Arrow function mapped to FUNCTION — Guard 1 prevents role.

        Name contains 'service' but kind is FUNCTION, not CLASS.
        """
        node = ts_analysis.lookup["ts_r3_format_service_name"]
        assert node.kind == "FUNCTION"
        assert node.role is None, (
            f"Arrow function got role '{node.role}'. Guard 1 should "
            "restrict roles to CLASS nodes only."
        )

    def test_jest_test_directory_classified(self, ts_analysis):
        """__tests__/ directory classified as test layer."""
        node = ts_analysis.lookup["ts_r4_test_service"]
        assert node.layer == "test", (
            f"__tests__/ node got layer '{node.layer}', expected 'test'"
        )

    def test_jest_test_no_role(self, ts_analysis):
        """Test CLASS in __tests__/ should NOT get role (Guard 2)."""
        node = ts_analysis.lookup["ts_r4_test_service"]
        assert node.role is None, (
            f"Test CLASS got role '{node.role}'. Guard 2 should "
            "exclude test layer from role classification."
        )

    def test_spec_file_test_layer(self, ts_analysis):
        """File in tests/ directory classified as test layer."""
        node = ts_analysis.lookup["ts_r5_describe_block"]
        assert node.layer == "test"
        assert node.role is None

    def test_tsx_file_classified(self, ts_analysis):
        """TSX file (.tsx) in server/ classified as interface layer."""
        node = ts_analysis.lookup["ts_d1_route_handler"]
        assert node.layer == "interface", (
            f".tsx file got layer '{node.layer}', expected 'interface'"
        )


# ── Category 3: Allowed Flows ────────────────────────────────────────────


class TestTSAllowedFlows:
    """Edges that must NOT produce deny violations."""

    def _deny_violations_for_pair(self, ts_analysis, src_layer, tgt_layer):
        return [
            v for v in ts_analysis.violations
            if v.rule_type == "deny"
            and v.source_layer == src_layer
            and v.target_layer == tgt_layer
        ]

    def test_service_to_schema_allowed(self, ts_analysis):
        violations = self._deny_violations_for_pair(
            ts_analysis, "service", "schema")
        assert len(violations) == 0

    def test_interface_to_service_allowed(self, ts_analysis):
        violations = self._deny_violations_for_pair(
            ts_analysis, "interface", "service")
        assert len(violations) == 0


# ── Category 4: Zero Cells ──────────────────────────────────────────────


class TestTSZeroCells:
    """Architectural directions that must have ZERO dependency edges."""

    def _count_layer_pair_edges(self, ts_analysis, src_layer, tgt_layer):
        dep_edges = [
            e for e in ts_analysis.edges
            if e.edge_type in DEPENDENCY_EDGE_TYPES
        ]
        count = 0
        for e in dep_edges:
            src = ts_analysis.lookup.get(e.source_node_id)
            tgt = ts_analysis.lookup.get(e.target_node_id)
            if src and tgt and src.layer == src_layer and tgt.layer == tgt_layer:
                count += 1
        return count

    def test_persistence_to_service_zero(self, ts_analysis):
        count = self._count_layer_pair_edges(ts_analysis, "persistence", "service")
        assert count == 0

    def test_persistence_to_interface_zero(self, ts_analysis):
        count = self._count_layer_pair_edges(ts_analysis, "persistence", "interface")
        assert count == 0

    def test_schema_to_persistence_zero(self, ts_analysis):
        count = self._count_layer_pair_edges(ts_analysis, "schema", "persistence")
        assert count == 0


# ── Category 5: Threshold Calibration ──────────────────────────────────


class TestTSThresholdCalibration:
    """Threshold rules fire correctly with TS file paths."""

    def test_enum_heavy_no_threshold(self, ts_analysis):
        """6 ATTRIBUTE_ACCESS edges to 1 .ts file = fan-out 1.

        Unique-file counting on enums.ts prevents false threshold.
        """
        violations = [
            v for v in ts_analysis.violations
            if v.rule_type == "threshold"
            and v.source_node_id == "ts_t1_svc_mod"
        ]
        assert len(violations) == 0, (
            "Threshold fired on TS enum-heavy module with single target file"
        )

    def test_high_fan_out_fires(self, ts_analysis):
        """4 CALL edges to 4 different .ts files exceeds max=3."""
        violations = [
            v for v in ts_analysis.violations
            if v.rule_type == "threshold"
            and v.source_node_id == "ts_t2_big_mod"
        ]
        assert len(violations) == 1, (
            f"Expected 1 threshold violation, got {len(violations)}"
        )


# ── Category 6: Role Expectations ──────────────────────────────────────


class TestTSRoleExpectations:
    """Role expectation rules fire correctly with TS constructs."""

    def test_orchestrator_persistence_flagged(self, ts_analysis):
        """TaskOrchestrator calling persistence directly."""
        node = ts_analysis.lookup["ts_re1_task_orchestrator"]
        assert node.role == "orchestrator", (
            f"Classifier assigned '{node.role}' instead of 'orchestrator'"
        )
        violations = [
            v for v in ts_analysis.violations
            if v.rule_type == "role_expectation"
            and v.source_node_id == "ts_re1_task_orchestrator"
        ]
        assert len(violations) >= 1, (
            "Role expectation rule didn't fire for TS orchestrator"
        )

    def test_utility_high_out_degree_flagged(self, ts_analysis):
        """CacheUtil with 4 outbound edges, max_out_degree=3."""
        node = ts_analysis.lookup["ts_re2_cache_util"]
        assert node.role == "utility"
        violations = [
            v for v in ts_analysis.violations
            if v.rule_type == "role_expectation"
            and v.source_node_id == "ts_re2_cache_util"
        ]
        assert len(violations) >= 1, (
            "Role expectation rule didn't fire for TS utility"
        )


# ── Category 7: Barrel Re-export ─────────────────────────────────────────


class TestTSBarrelReexport:
    """Barrel file re-exports through index.ts should not cause violations."""

    def test_barrel_no_violation(self, ts_analysis):
        """Same-layer barrel (services/index.ts) must not trigger deny."""
        violations = [
            v for v in ts_analysis.violations
            if v.rule_type == "deny"
            and v.source_node_id == "ts_b1_consumer"
            and v.target_node_id == "ts_b1_user_service"
        ]
        assert len(violations) == 0, (
            "index.ts barrel re-export produced a deny violation"
        )


# ── Category 8: Same-File ────────────────────────────────────────────────


class TestTSSameFile:
    """Same-file edges are cohesion, not cross-layer coupling."""

    def test_same_file_not_cross_layer(self, ts_analysis):
        """Same .ts file edges should not produce violations."""
        src = ts_analysis.lookup.get("ts_s1_user_service_cls")
        tgt = ts_analysis.lookup.get("ts_s1_get_user")
        assert src is not None and tgt is not None
        assert src.file_path == tgt.file_path
        assert src.layer == tgt.layer
        violations = [
            v for v in ts_analysis.violations
            if v.rule_type == "threshold"
            and v.source_node_id == "ts_s1_user_service_cls"
        ]
        assert len(violations) == 0
