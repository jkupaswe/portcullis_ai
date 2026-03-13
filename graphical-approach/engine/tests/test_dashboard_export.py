"""Tests for the dashboard JSON payload export."""

import json
from pathlib import Path

import pytest

from ontology.dashboard_export import export_dashboard_payload
from ontology.schema import (
    ClassifiedNode,
    DenyRule,
    Edge,
    LayerRule,
    OntologyConfig,
    RoleRule,
    Violation,
)


# ── Factory helpers ─────────────────────────────────────────────────────────


def _node(nid, name, kind, layer, role=None, file_path="") -> ClassifiedNode:
    return ClassifiedNode(
        node_id=nid, name=name, kind=kind,
        file_path=file_path, layer=layer, role=role,
    )


def _deny(from_layer, to_layer, sev="error") -> DenyRule:
    return DenyRule(
        from_layer=from_layer,
        to_layer=to_layer,
        severity=sev,
        message=f"deny: {from_layer} -> {to_layer}",
    )


def _config(deny_rules, layer_rules=None) -> OntologyConfig:
    if layer_rules is None:
        layer_rules = [
            LayerRule(pattern="svc/", layer="service"),
            LayerRule(pattern="db/", layer="persistence"),
            LayerRule(pattern="api/", layer="interface"),
            LayerRule(pattern="lib/", layer="library"),
        ]
    return OntologyConfig(
        project="test-project",
        description="test",
        layer_rules=layer_rules,
        role_rules=[RoleRule(name_contains="handler", role="handler")],
        deny_rules=deny_rules,
    )


def _minimal_fixtures(tmp_path):
    """Return a minimal set of arguments for export_dashboard_payload."""
    nodes = [
        _node("1", "svc_a", "MODULE", "service", file_path="svc/a.py"),
        _node("2", "db_b", "MODULE", "persistence", file_path="db/b.py"),
    ]
    edges = [Edge("1", "2", "CALL")]
    config = _config(deny_rules=[])
    matrix = {("service", "persistence"): 1}
    vs = {"deny_errors": 0, "deny_warnings": 0, "threshold": 0, "role_expectation": 0, "total": 0}
    layer_dist = {"service": 1, "persistence": 1}
    return dict(
        repo_name="test/repo",
        languages={"python"},
        config=config,
        classified=nodes,
        dep_edges=edges,
        violations=[],
        matrix=matrix,
        vs=vs,
        layer_dist=layer_dist,
        ontology_source="handcrafted",
        output_path=tmp_path / "dashboard_payload.json",
    )


# ── Tests ───────────────────────────────────────────────────────────────────


class TestDashboardExport:
    def test_produces_valid_json(self, tmp_path):
        """Minimal fixtures produce valid JSON that parses to a dict."""
        kwargs = _minimal_fixtures(tmp_path)
        result_path = export_dashboard_payload(**kwargs)
        data = json.loads(result_path.read_text())
        assert isinstance(data, dict)

    def test_all_required_keys_present(self, tmp_path):
        """All 8 top-level keys are present in the payload."""
        kwargs = _minimal_fixtures(tmp_path)
        export_dashboard_payload(**kwargs)
        data = json.loads(kwargs["output_path"].read_text())
        expected_keys = {
            "metadata", "summary", "boundaries", "violations",
            "hotspots", "violation_breakdown_by_rule",
            "coupling_matrix", "layer_summary",
        }
        assert set(data.keys()) == expected_keys

    def test_with_violations(self, tmp_path):
        """Deny + role_expectation violations produce correct counts and statuses."""
        nodes = [
            _node("1", "svc_a", "MODULE", "service", file_path="svc/a.py"),
            _node("2", "db_b", "MODULE", "persistence", file_path="db/b.py"),
            _node("3", "api_c", "MODULE", "interface", role="handler", file_path="api/c.py"),
        ]
        deny1 = _deny("persistence", "service")
        deny2 = _deny("interface", "persistence", sev="warning")
        config = _config(deny_rules=[deny1, deny2])

        edges = [
            Edge("2", "1", "CALL"),       # persistence -> service (deny error)
            Edge("3", "2", "IMPORTS"),     # interface -> persistence (deny warning)
        ]
        violations = [
            Violation(
                rule_type="deny", severity="error",
                message="persistence -> service forbidden",
                source_node_id="2", target_node_id="1",
                source_name="db_b", target_name="svc_a",
                source_layer="persistence", target_layer="service",
                edge_type="CALL",
                rule_detail="deny: persistence -> service",
            ),
            Violation(
                rule_type="deny", severity="warning",
                message="interface -> persistence forbidden",
                source_node_id="3", target_node_id="2",
                source_name="api_c", target_name="db_b",
                source_layer="interface", target_layer="persistence",
                edge_type="IMPORTS",
                rule_detail="deny: interface -> persistence",
            ),
            Violation(
                rule_type="role_expectation", severity="warning",
                message="handler has too many outgoing edges",
                source_node_id="3",
                source_name="api_c",
                source_layer="interface",
                rule_detail="role_expectation: handler max_out_degree",
            ),
        ]
        matrix = {
            ("persistence", "service"): 1,
            ("interface", "persistence"): 1,
        }
        vs = {"deny_errors": 1, "deny_warnings": 1, "threshold": 0, "role_expectation": 1, "total": 3}
        layer_dist = {"service": 1, "persistence": 1, "interface": 1}

        export_dashboard_payload(
            repo_name="test/repo",
            languages={"python"},
            config=config,
            classified=nodes,
            dep_edges=edges,
            violations=violations,
            matrix=matrix,
            vs=vs,
            layer_dist=layer_dist,
            ontology_source="handcrafted",
            output_path=tmp_path / "dashboard_payload.json",
        )
        data = json.loads((tmp_path / "dashboard_payload.json").read_text())

        assert len(data["violations"]) == 3
        statuses = {b["status"] for b in data["boundaries"]}
        assert "breached" in statuses
        assert "clean" not in statuses  # both deny rules breached in this case

        # Violation breakdown has by_connection_type populated
        for rule_group in data["violation_breakdown_by_rule"]:
            if rule_group["rule_type"] == "deny":
                assert len(rule_group["by_connection_type"]) > 0

    def test_clean_graph(self, tmp_path):
        """Zero violations → empty violations, all boundaries clean, health 100."""
        nodes = [
            _node("1", "svc_a", "MODULE", "service", file_path="svc/a.py"),
            _node("2", "svc_b", "MODULE", "service", file_path="svc/b.py"),
        ]
        deny = _deny("persistence", "service")
        config = _config(deny_rules=[deny])
        edges = [Edge("1", "2", "CALL")]
        matrix = {("service", "service"): 1}
        vs = {"deny_errors": 0, "deny_warnings": 0, "threshold": 0, "role_expectation": 0, "total": 0}
        layer_dist = {"service": 2}

        export_dashboard_payload(
            repo_name="test/repo",
            languages={"python"},
            config=config,
            classified=nodes,
            dep_edges=edges,
            violations=[],
            matrix=matrix,
            vs=vs,
            layer_dist=layer_dist,
            ontology_source="llm_generated",
            output_path=tmp_path / "dashboard_payload.json",
        )
        data = json.loads((tmp_path / "dashboard_payload.json").read_text())

        assert data["violations"] == []
        assert all(b["status"] == "clean" for b in data["boundaries"])
        assert data["summary"]["errors"] == 0
        assert data["summary"]["warnings"] == 0
        assert data["summary"]["health_score"] == 100.0

    def test_hotspots_sorted_descending(self, tmp_path):
        """Hotspots are sorted by edge_count in descending order."""
        nodes = [
            _node("1", "a", "MODULE", "service", file_path="svc/a.py"),
            _node("2", "b", "MODULE", "persistence", file_path="db/b.py"),
            _node("3", "c", "MODULE", "interface", file_path="api/c.py"),
            _node("4", "d", "MODULE", "library", file_path="lib/d.py"),
        ]
        config = _config(deny_rules=[])
        edges = (
            [Edge("1", "2", "CALL")] * 5 +
            [Edge("1", "3", "CALL")] * 10 +
            [Edge("2", "3", "CALL")] * 2 +
            [Edge("3", "4", "CALL")] * 8
        )
        matrix = {
            ("service", "persistence"): 5,
            ("service", "interface"): 10,
            ("persistence", "interface"): 2,
            ("interface", "library"): 8,
        }
        vs = {"deny_errors": 0, "deny_warnings": 0, "threshold": 0, "role_expectation": 0, "total": 0}
        layer_dist = {"service": 1, "persistence": 1, "interface": 1, "library": 1}

        export_dashboard_payload(
            repo_name="test/repo",
            languages={"python"},
            config=config,
            classified=nodes,
            dep_edges=edges,
            violations=[],
            matrix=matrix,
            vs=vs,
            layer_dist=layer_dist,
            ontology_source="handcrafted",
            output_path=tmp_path / "dashboard_payload.json",
        )
        data = json.loads((tmp_path / "dashboard_payload.json").read_text())

        counts = [h["edge_count"] for h in data["hotspots"]]
        assert counts == sorted(counts, reverse=True)
        assert counts == [10, 8, 5, 2]

    def test_by_connection_type_no_zero_entries(self, tmp_path):
        """All by_connection_type dicts contain only entries with count > 0."""
        nodes = [
            _node("1", "a", "MODULE", "service", file_path="svc/a.py"),
            _node("2", "b", "MODULE", "persistence", file_path="db/b.py"),
        ]
        config = _config(deny_rules=[_deny("persistence", "service")])
        edges = [Edge("1", "2", "CALL"), Edge("1", "2", "IMPORTS")]
        violations = [
            Violation(
                rule_type="deny", severity="error",
                message="bad",
                source_node_id="2", target_node_id="1",
                source_name="b", target_name="a",
                source_layer="persistence", target_layer="service",
                edge_type="CALL",
                rule_detail="deny: persistence -> service",
            ),
        ]
        matrix = {("service", "persistence"): 2}
        vs = {"deny_errors": 1, "deny_warnings": 0, "threshold": 0, "role_expectation": 0, "total": 1}
        layer_dist = {"service": 1, "persistence": 1}

        export_dashboard_payload(
            repo_name="test/repo",
            languages={"python"},
            config=config,
            classified=nodes,
            dep_edges=edges,
            violations=violations,
            matrix=matrix,
            vs=vs,
            layer_dist=layer_dist,
            ontology_source="handcrafted",
            output_path=tmp_path / "dashboard_payload.json",
        )
        data = json.loads((tmp_path / "dashboard_payload.json").read_text())

        # Check hotspots
        for hotspot in data["hotspots"]:
            for k, v in hotspot["by_connection_type"].items():
                assert v > 0, f"Zero entry in hotspot by_connection_type: {k}"

        # Check coupling_matrix
        for entry in data["coupling_matrix"]:
            for k, v in entry["by_connection_type"].items():
                assert v > 0, f"Zero entry in coupling_matrix by_connection_type: {k}"

        # Check violation_breakdown_by_rule
        for rule_group in data["violation_breakdown_by_rule"]:
            for k, v in rule_group["by_connection_type"].items():
                assert v > 0, f"Zero entry in violation_breakdown by_connection_type: {k}"
