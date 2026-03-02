"""Tests for the ontology rule engine."""

import pytest

from ontology.rules import evaluate
from ontology.schema import (
    ClassifiedNode,
    DenyRule,
    Edge,
    OntologyConfig,
    RoleExpectationRule,
    ThresholdRule,
    Violation,
)


def _make_config(
    deny=None, threshold=None, role_expectation=None,
) -> OntologyConfig:
    return OntologyConfig(
        project="test",
        description="",
        layer_rules=[],
        role_rules=[],
        deny_rules=deny or [],
        threshold_rules=threshold or [],
        role_expectation_rules=role_expectation or [],
    )


def _node(nid, name, kind, layer, role=None) -> ClassifiedNode:
    return ClassifiedNode(
        node_id=nid, name=name, kind=kind,
        file_path="", layer=layer, role=role,
    )


def _lookup(*nodes) -> dict:
    return {n.node_id: n for n in nodes}


# ── Deny rules ──────────────────────────────────────────────────────────────

class TestDenyRules:
    def test_deny_catches_persistence_to_service(self):
        config = _make_config(deny=[
            DenyRule("persistence", "service", "error", "Storage->Service not allowed"),
        ])
        n1 = _node("1", "scip_store", "CLASS", "persistence")
        n2 = _node("2", "temporal_svc", "CLASS", "service")
        edges = [Edge("1", "2", "IMPORTS")]
        violations = evaluate(edges, _lookup(n1, n2), config)
        assert len(violations) == 1
        assert violations[0].rule_type == "deny"
        assert violations[0].severity == "error"
        assert violations[0].source_layer == "persistence"
        assert violations[0].target_layer == "service"

    def test_deny_passes_valid_direction(self):
        """interface → service is OK (no deny rule)."""
        config = _make_config(deny=[
            DenyRule("persistence", "service", "error", "not allowed"),
        ])
        n1 = _node("1", "handler", "MODULE", "interface")
        n2 = _node("2", "svc", "CLASS", "service")
        edges = [Edge("1", "2", "IMPORTS")]
        violations = evaluate(edges, _lookup(n1, n2), config)
        assert len(violations) == 0

    def test_deny_catches_multiple_violations(self):
        config = _make_config(deny=[
            DenyRule("interface", "persistence", "error", "bypass"),
        ])
        n1 = _node("1", "handler", "MODULE", "interface")
        n2 = _node("2", "store", "CLASS", "persistence")
        n3 = _node("3", "other_store", "CLASS", "persistence")
        edges = [
            Edge("1", "2", "IMPORTS"),
            Edge("1", "3", "REFERENCES"),
        ]
        violations = evaluate(edges, _lookup(n1, n2, n3), config)
        assert len(violations) == 2

    def test_contains_edges_excluded(self):
        """CONTAINS is structural — deny rules must not evaluate it."""
        config = _make_config(deny=[
            DenyRule("persistence", "service", "error", "not allowed"),
        ])
        n1 = _node("1", "store_mod", "MODULE", "persistence")
        n2 = _node("2", "store_cls", "CLASS", "service")
        edges = [Edge("1", "2", "CONTAINS")]
        violations = evaluate(edges, _lookup(n1, n2), config)
        assert len(violations) == 0

    def test_deny_warning_severity(self):
        config = _make_config(deny=[
            DenyRule("observability", "service", "warning", "telemetry smell"),
        ])
        n1 = _node("1", "metrics", "MODULE", "observability")
        n2 = _node("2", "svc", "CLASS", "service")
        edges = [Edge("1", "2", "IMPORTS")]
        violations = evaluate(edges, _lookup(n1, n2), config)
        assert len(violations) == 1
        assert violations[0].severity == "warning"

    def test_edges_with_unknown_nodes_skipped(self):
        """If a node id isn't in the lookup, skip (don't crash)."""
        config = _make_config(deny=[
            DenyRule("persistence", "service", "error", "not allowed"),
        ])
        n1 = _node("1", "store", "CLASS", "persistence")
        edges = [Edge("1", "999", "IMPORTS")]
        violations = evaluate(edges, _lookup(n1), config)
        assert len(violations) == 0


# ── Threshold rules ─────────────────────────────────────────────────────────

class TestThresholdRules:
    def test_cross_layer_threshold_fires(self):
        config = _make_config(threshold=[
            ThresholdRule("max_cross_layer", "warning", "too many", per="module", max=2),
        ])
        mod = _node("1", "big_mod", "MODULE", "service")
        t1 = _node("2", "a", "CLASS", "persistence")
        t2 = _node("3", "b", "CLASS", "schema")
        t3 = _node("4", "c", "CLASS", "interface")
        edges = [
            Edge("1", "2", "IMPORTS"),
            Edge("1", "3", "IMPORTS"),
            Edge("1", "4", "REFERENCES"),
        ]
        violations = evaluate(edges, _lookup(mod, t1, t2, t3), config)
        assert any(v.rule_type == "threshold" for v in violations)

    def test_cross_layer_threshold_does_not_fire_below_limit(self):
        config = _make_config(threshold=[
            ThresholdRule("max_cross_layer", "warning", "too many", per="module", max=8),
        ])
        mod = _node("1", "small_mod", "MODULE", "service")
        t1 = _node("2", "a", "CLASS", "persistence")
        edges = [Edge("1", "2", "IMPORTS")]
        violations = evaluate(edges, _lookup(mod, t1), config)
        assert not any(v.rule_type == "threshold" for v in violations)

    def test_role_degree_threshold_fires(self):
        config = _make_config(threshold=[
            ThresholdRule("max_degree", "warning", "high degree", role="core_domain", max_degree=3),
        ])
        svc = _node("1", "TemporalService", "CLASS", "service", role="core_domain")
        others = [_node(str(i), f"n{i}", "CLASS", "service") for i in range(2, 7)]
        edges = [Edge("1", str(i), "REFERENCES") for i in range(2, 7)]
        lookup = _lookup(svc, *others)
        violations = evaluate(edges, lookup, config)
        assert any(v.rule_type == "threshold" and "degree" in v.message for v in violations)


# ── Role expectation rules ──────────────────────────────────────────────────

class TestRoleExpectationRules:
    def test_orchestrator_persistence_edge_flagged(self):
        config = _make_config(role_expectation=[
            RoleExpectationRule(
                role="orchestrator",
                message="Orchestrator should not call persistence directly",
                max_direct_persistence_edges=0,
            ),
        ])
        orch = _node("1", "Orchestrator", "CLASS", "service", role="orchestrator")
        store = _node("2", "SCIPStore", "CLASS", "persistence")
        edges = [Edge("1", "2", "REFERENCES")]
        violations = evaluate(edges, _lookup(orch, store), config)
        assert any(
            v.rule_type == "role_expectation" and "persistence" in v.message.lower()
            for v in violations
        )

    def test_orchestrator_no_persistence_edges_clean(self):
        config = _make_config(role_expectation=[
            RoleExpectationRule(
                role="orchestrator",
                message="Orchestrator should not call persistence directly",
                max_direct_persistence_edges=0,
            ),
        ])
        orch = _node("1", "Orchestrator", "CLASS", "service", role="orchestrator")
        svc = _node("2", "SomeService", "CLASS", "service")
        edges = [Edge("1", "2", "REFERENCES")]
        violations = evaluate(edges, _lookup(orch, svc), config)
        assert not any(v.rule_type == "role_expectation" for v in violations)

    def test_utility_high_out_degree_flagged(self):
        config = _make_config(role_expectation=[
            RoleExpectationRule(
                role="utility",
                message="Utility accumulating business logic",
                max_out_degree=2,
            ),
        ])
        util = _node("1", "helper", "FUNCTION", "infrastructure", role="utility")
        targets = [_node(str(i), f"t{i}", "CLASS", "service") for i in range(2, 6)]
        edges = [Edge("1", str(i), "IMPORTS") for i in range(2, 6)]
        violations = evaluate(edges, _lookup(util, *targets), config)
        assert any(
            v.rule_type == "role_expectation" and "out-degree" in v.message
            for v in violations
        )


# ── Edge cases ──────────────────────────────────────────────────────────────

class TestEdgeCases:
    def test_empty_graph(self):
        config = _make_config(deny=[
            DenyRule("persistence", "service", "error", "not allowed"),
        ])
        violations = evaluate([], {}, config)
        assert violations == []

    def test_unclassified_nodes_dont_crash(self):
        config = _make_config(deny=[
            DenyRule("persistence", "unclassified", "error", "bad"),
        ])
        n1 = _node("1", "store", "CLASS", "persistence")
        n2 = _node("2", "unknown", "MODULE", "unclassified")
        edges = [Edge("1", "2", "IMPORTS")]
        violations = evaluate(edges, _lookup(n1, n2), config)
        assert len(violations) == 1
