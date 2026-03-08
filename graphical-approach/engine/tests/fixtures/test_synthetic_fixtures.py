"""Synthetic fixture tests for ontology rule logic.

Validates that classification rules and deny/threshold/role-expectation
rules correctly detect (or don't detect) the patterns they claim to,
independent of any specific real codebase.

Complementary to tests/integration/test_ontology_validation.py which
tests pipeline output on the real historepo_ai codebase.
"""

from __future__ import annotations

import pytest

from ontology.schema import DEPENDENCY_EDGE_TYPES

pytestmark = pytest.mark.synthetic


# ── Category 1: Deny Rules Fire ────────────────────────────────────────────


class TestDenyRulesFire:
    """Violations that MUST be detected."""

    def test_d1_composition_root_instantiation(self, analysis):
        """Interface->persistence INSTANTIATION fires on composition_root.py.

        Pattern: wire_services() constructs UserStore() and OrderStore().
        Ref: Ontology validation Phase 3.1
        """
        violations = [
            v for v in analysis.violations
            if v.rule_type == "deny"
            and v.source_node_id == "d1_wire_services"
            and v.edge_type == "INSTANTIATION"
        ]
        targets = {v.target_node_id for v in violations}
        assert len(violations) == 2, (
            f"Expected 2 INSTANTIATION violations from wire_services, "
            f"got {len(violations)}. If 0: pipeline not detecting "
            f"interface->persistence INSTANTIATION."
        )
        assert "d1_user_store" in targets
        assert "d1_order_store" in targets

    def test_d2_law_of_demeter(self, analysis):
        """Interface->persistence CALL via transitive access.

        Pattern: ToolHandler reaches through service.store.get_all().
        Ref: Ontology validation Phase 3.4 (violation #8)
        """
        violations = [
            v for v in analysis.violations
            if v.rule_type == "deny"
            and v.source_node_id == "d2_tool_handler"
            and v.edge_type == "CALL"
            and v.target_layer == "persistence"
        ]
        assert len(violations) == 1, (
            "Law of Demeter violation not detected. ToolHandler "
            "calls get_all() in persistence layer."
        )

    def test_d3_schema_imports_service(self, analysis):
        """Schema->service IMPORT + CALL fires on order_model.py.

        Pattern: get_display_name imports and calls format_order_name.
        Ref: Ontology validation Phase 3.2
        """
        violations = [
            v for v in analysis.violations
            if v.rule_type == "deny"
            and v.source_node_id == "d3_get_display_name"
        ]
        edge_types = {v.edge_type for v in violations}
        assert len(violations) == 2, (
            f"Expected 2 violations (IMPORT + CALL), got {len(violations)}"
        )
        assert "IMPORT" in edge_types, "IMPORT violation missing"
        assert "CALL" in edge_types, "CALL violation missing"
        for v in violations:
            assert v.source_layer == "schema"
            assert v.target_layer == "service"

    def test_d8_observability_warning(self, analysis):
        """Observability->service deny rule fires with warning severity.

        Pattern: collector calls SomeService.
        Ref: Ontology validation Phase 3, deny rule #7
        """
        violations = [
            v for v in analysis.violations
            if v.rule_type == "deny"
            and v.source_node_id == "d8_collector"
        ]
        assert len(violations) == 1, (
            f"Expected 1 observability->service violation, got {len(violations)}"
        )
        assert violations[0].severity == "warning", (
            f"Expected warning severity, got '{violations[0].severity}'"
        )

    def test_deny_violation_count(self, analysis):
        """Total deny violations match the sum of all deny patterns.

        D1: 2 (UserStore + OrderStore INSTANTIATION)
        D2: 1 (ToolHandler CALL)
        D3: 2 (IMPORT + CALL)
        D8: 1 (observability warning)
        Total: 6
        """
        deny = [v for v in analysis.violations if v.rule_type == "deny"]
        assert len(deny) == 6, (
            f"Expected 6 deny violations (D1:2 + D2:1 + D3:2 + D8:1), "
            f"got {len(deny)}. Extra violations: "
            f"{[(v.source_node_id, v.target_node_id, v.edge_type) for v in deny]}"
        )


# ── Category 2: Zero Cells ────────────────────────────────────────────────


class TestZeroCells:
    """Architectural directions that must have ZERO dependency edges."""

    def _count_layer_pair_edges(self, analysis, src_layer, tgt_layer):
        dep_edges = [
            e for e in analysis.edges
            if e.edge_type in DEPENDENCY_EDGE_TYPES
        ]
        count = 0
        for e in dep_edges:
            src = analysis.lookup.get(e.source_node_id)
            tgt = analysis.lookup.get(e.target_node_id)
            if src and tgt and src.layer == src_layer and tgt.layer == tgt_layer:
                count += 1
        return count

    def test_persistence_to_service_zero(self, analysis):
        """No edges from persistence to service layer.
        Ref: Ontology validation Phase 6.2"""
        count = self._count_layer_pair_edges(analysis, "persistence", "service")
        assert count == 0, f"Found {count} persistence->service edges"

    def test_persistence_to_interface_zero(self, analysis):
        """No edges from persistence to interface layer.
        Ref: Ontology validation Phase 6.2"""
        count = self._count_layer_pair_edges(analysis, "persistence", "interface")
        assert count == 0, f"Found {count} persistence->interface edges"

    def test_integration_to_interface_zero(self, analysis):
        """No edges from integration to interface layer.
        Ref: Ontology validation Phase 6.2"""
        count = self._count_layer_pair_edges(analysis, "integration", "interface")
        assert count == 0, f"Found {count} integration->interface edges"

    def test_schema_to_persistence_zero(self, analysis):
        """No edges from schema to persistence layer.
        Ref: Ontology validation Phase 6.2"""
        count = self._count_layer_pair_edges(analysis, "schema", "persistence")
        assert count == 0, f"Found {count} schema->persistence edges"


# ── Category 3: Allowed Flows ──────────────────────────────────────────────


class TestAllowedFlows:
    """Edges that must NOT produce deny violations."""

    def _deny_violations_for_pair(self, analysis, src_layer, tgt_layer):
        return [
            v for v in analysis.violations
            if v.rule_type == "deny"
            and v.source_layer == src_layer
            and v.target_layer == tgt_layer
        ]

    def test_a1_service_to_persistence_allowed(self, analysis):
        """Service->persistence is normal flow, not a deny rule.
        Ref: Ontology validation Phase 4.1"""
        violations = self._deny_violations_for_pair(
            analysis, "service", "persistence")
        assert len(violations) == 0, (
            "Service->persistence flagged as violation. This is allowed flow."
        )

    def test_a2_service_to_schema_allowed(self, analysis):
        """Service->schema is normal flow.
        Ref: Ontology validation Phase 4.1"""
        violations = self._deny_violations_for_pair(
            analysis, "service", "schema")
        assert len(violations) == 0, (
            "Service->schema flagged as violation. This is allowed flow."
        )

    def test_a3_interface_to_service_allowed(self, analysis):
        """Interface->service is normal flow.
        Ref: Ontology validation Phase 4.1"""
        violations = self._deny_violations_for_pair(
            analysis, "interface", "service")
        assert len(violations) == 0, (
            "Interface->service flagged as violation. This is allowed flow."
        )

    def test_a4_interface_to_observability_allowed(self, analysis):
        """Interface->observability is normal flow.
        Ref: Ontology validation Phase 4.1"""
        violations = self._deny_violations_for_pair(
            analysis, "interface", "observability")
        assert len(violations) == 0, (
            "Interface->observability flagged as violation. This is allowed flow."
        )


# ── Category 4: Threshold Calibration ──────────────────────────────────────


class TestThresholdCalibration:
    """Threshold rules fire correctly based on unique-file counting."""

    def test_t1_enum_heavy_no_threshold(self, analysis):
        """6 ATTRIBUTE_ACCESS edges to 1 file = fan-out of 1.

        Unique-file counting prevents threshold violation despite
        6 raw edges.  All 6 enum nodes share file_path enums.py.
        Ref: Ontology validation Phase 4.3 (breaking_change_detector)
        """
        threshold_violations = [
            v for v in analysis.violations
            if v.rule_type == "threshold"
            and v.source_node_id == "t1_order_svc_mod"
        ]
        assert len(threshold_violations) == 0, (
            "Threshold fired on order_service module despite targeting only "
            "1 unique file (enums.py). Unique-file counting may have "
            "regressed to raw-edge counting."
        )

    def test_t2_high_fan_out_fires(self, analysis):
        """4 CALL edges to 4 different files exceeds max=3.

        Ref: Ontology validation Phase 4.3
        """
        threshold_violations = [
            v for v in analysis.violations
            if v.rule_type == "threshold"
            and v.source_node_id == "t2_big_mod"
        ]
        assert len(threshold_violations) == 1, (
            f"Expected 1 threshold violation for big_module (fan-out 4, "
            f"max 3), got {len(threshold_violations)}"
        )
        assert "fan-out" in threshold_violations[0].message.lower()

    def test_t3_import_edges_excluded(self, analysis):
        """IMPORTS edges excluded — fan-out should be 0.

        Ref: Ontology validation Phase 4.3
        """
        threshold_violations = [
            v for v in analysis.violations
            if v.rule_type == "threshold"
            and v.source_node_id == "t3_svc_mod"
        ]
        assert len(threshold_violations) == 0, (
            "Threshold fired on IMPORTS-only module. "
            "exclude_edge_types filter may have regressed."
        )


# ── Category 5: Role Guards ────────────────────────────────────────────────


class TestRoleGuards:
    """Role classification guards prevent false positives."""

    def test_r1_service_class_gets_core_domain(self, analysis):
        """CLASS named 'UserService' should get core_domain role.
        Ref: Ontology validation Phase 5.2"""
        node = analysis.lookup["r1_user_service"]
        assert node.role == "core_domain", (
            f"Expected core_domain, got '{node.role}'"
        )

    def test_r2_extractor_gets_transformer(self, analysis):
        """CLASS named 'DataExtractor' should get transformer role.
        Ref: Ontology validation Phase 5.3"""
        node = analysis.lookup["r2_data_extractor"]
        assert node.role == "transformer", (
            f"Expected transformer, got '{node.role}'"
        )

    def test_r3_test_class_no_role(self, analysis):
        """Test CLASS 'TestUserService' must NOT get role (Guard 2).

        Name contains 'Service' but test layer exclusion prevents
        role assignment.
        Ref: Ontology validation Phase 5
        """
        node = analysis.lookup["r3_test_user_service"]
        assert node.layer == "test", f"Wrong layer: {node.layer}"
        assert node.role is None, (
            f"Test node got role '{node.role}'. Guard 2 "
            "(test layer exclusion) may have regressed."
        )

    def test_r4_module_no_role(self, analysis):
        """MODULE node 'user_service' must NOT get role (Guard 1).

        Name contains 'service' but kind is MODULE, not CLASS.
        Ref: Ontology validation Phase 5
        """
        node = analysis.lookup["r4_user_service_mod"]
        assert node.kind == "MODULE"
        assert node.role is None, (
            f"MODULE node got role '{node.role}'. Guard 1 "
            "(kind: CLASS filter) may have regressed."
        )

    def test_r5_function_no_role(self, analysis):
        """FUNCTION node must NOT get role (Guard 1).

        Name contains 'service' but kind is FUNCTION.
        Ref: Ontology validation Phase 5
        """
        node = analysis.lookup["r5_format_service_name"]
        assert node.kind == "FUNCTION"
        assert node.role is None, (
            f"FUNCTION node got role '{node.role}'. Guard 1 "
            "should restrict roles to CLASS nodes only."
        )


# ── Category 6: Role Expectations ──────────────────────────────────────────


class TestRoleExpectations:
    """Role expectation rules fire when structural expectations are violated.

    Each test has a two-step assertion:
    1. Verify the classifier assigned the expected role (precondition)
    2. Verify the role expectation violation fired
    This prevents silent false passes.
    """

    def test_re1_orchestrator_persistence_flagged(self, analysis):
        """Orchestrator calling persistence directly.

        TaskOrchestrator has CALL edge to persistence layer.
        max_direct_persistence_edges=0 should fire.
        Ref: Ontology validation Phase 5.1
        """
        # Precondition: classifier assigned orchestrator role
        node = analysis.lookup["re1_task_orchestrator"]
        assert node.role == "orchestrator", (
            f"Classifier assigned '{node.role}' instead of 'orchestrator'. "
            f"Name 'TaskOrchestrator' should match 'orchestrat' substring."
        )
        # Violation fired
        violations = [
            v for v in analysis.violations
            if v.rule_type == "role_expectation"
            and v.source_node_id == "re1_task_orchestrator"
        ]
        assert len(violations) >= 1, (
            "Role expectation rule didn't fire. Orchestrator has "
            "1 direct persistence edge but max is 0."
        )
        assert "persistence" in violations[0].message.lower()

    def test_re2_utility_high_out_degree_flagged(self, analysis):
        """Utility with high outbound coupling.

        CacheUtil has 4 outbound edges, max_out_degree=3.
        Ref: Ontology validation Phase 5
        """
        # Precondition: classifier assigned utility role
        node = analysis.lookup["re2_cache_util"]
        assert node.role == "utility", (
            f"Classifier assigned '{node.role}' instead of 'utility'. "
            f"Name 'CacheUtil' should match 'util' substring."
        )
        # Violation fired
        violations = [
            v for v in analysis.violations
            if v.rule_type == "role_expectation"
            and v.source_node_id == "re2_cache_util"
        ]
        assert len(violations) >= 1, (
            "Role expectation rule didn't fire. CacheUtil has "
            "4 outbound edges but max_out_degree is 3."
        )
        assert "out-degree" in violations[0].message.lower()


# ── Category 7: Edge Types ─────────────────────────────────────────────────


class TestEdgeTypesPresent:
    """Edge type classification produces expected types."""

    def test_call_and_instantiation_edges_exist(self, analysis):
        """CALL and INSTANTIATION edges exist in the synthetic graph."""
        edge_types = {e.edge_type for e in analysis.edges}
        assert "CALL" in edge_types, "No CALL edges in graph"
        assert "INSTANTIATION" in edge_types, "No INSTANTIATION edges in graph"

    def test_attribute_access_edges_exist(self, analysis):
        """ATTRIBUTE_ACCESS edges exist (from T1 enum pattern)."""
        attrs = [e for e in analysis.edges if e.edge_type == "ATTRIBUTE_ACCESS"]
        assert len(attrs) > 0, "No ATTRIBUTE_ACCESS edges found"


# ── Category 8: Same-File and Barrel ───────────────────────────────────────


class TestSameFileCrossFile:
    """Same-file edges are cohesion, not cross-layer coupling."""

    def test_same_file_not_cross_layer(self, analysis):
        """Same-file edges should not produce cross-layer fan-out.

        S1 pattern: UserService CLASS and get_user METHOD share the
        same file_path. The CALL edge between them is same-file and
        should not contribute to cross-layer coupling.
        Ref: Ontology validation Phase 6.1
        """
        src = analysis.lookup.get("s1_user_service_cls")
        tgt = analysis.lookup.get("s1_get_user")
        assert src is not None and tgt is not None
        assert src.file_path == tgt.file_path, "S1 nodes should share file_path"
        assert src.layer == tgt.layer, "S1 nodes should be same layer"
        # No threshold violations from S1 pattern
        violations = [
            v for v in analysis.violations
            if v.rule_type == "threshold"
            and v.source_node_id == "s1_user_service_cls"
        ]
        assert len(violations) == 0


class TestBarrelReexport:
    """Barrel file re-exports should not cause false violations."""

    def test_b1_same_layer_barrel_no_violation(self, analysis):
        """Same-layer barrel (services/__init__.py) must not trigger deny.

        Edge from interface to service, imported via service-layer barrel.
        import_visible_file overrides target layer to service (same as
        definition), so no layer boundary is crossed from the barrel's
        perspective.
        Ref: Ontology validation Phase 3.3
        """
        violations = [
            v for v in analysis.violations
            if v.rule_type == "deny"
            and v.source_node_id == "b1_consumer"
            and v.target_node_id == "b1_user_service"
        ]
        assert len(violations) == 0, (
            "Same-layer barrel re-export produced a deny violation. "
            "import_visible_file should override target layer to service."
        )
