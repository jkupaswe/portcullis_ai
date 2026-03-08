"""Tests for the ontology report generator."""

import json

import pytest

from ontology.report import generate_report
from ontology.schema import ClassifiedNode, Edge, Violation


def _node(nid, name, kind, layer, role=None) -> ClassifiedNode:
    return ClassifiedNode(
        node_id=nid, name=name, kind=kind,
        file_path="", layer=layer, role=role,
    )


class TestTextReport:
    def test_report_includes_layer_distribution(self):
        nodes = [
            _node("1", "a", "MODULE", "service"),
            _node("2", "b", "CLASS", "persistence"),
        ]
        report = generate_report(nodes, [], [], format="text")
        assert "LAYER DISTRIBUTION" in report
        assert "service" in report
        assert "persistence" in report

    def test_report_includes_violations(self):
        nodes = [_node("1", "a", "MODULE", "service")]
        v = Violation(
            rule_type="deny", severity="error",
            message="Bad dependency detected",
            source_name="store", target_name="svc",
            source_layer="persistence", target_layer="service",
            edge_type="IMPORTS",
            rule_detail="deny: persistence -> service",
        )
        report = generate_report(nodes, [], [v], format="text")
        assert "Bad dependency detected" in report
        assert "deny: persistence -> service" in report

    def test_clean_graph_shows_100_percent(self):
        nodes = [
            _node("1", "a", "MODULE", "service"),
            _node("2", "b", "CLASS", "service"),
        ]
        edges = [Edge("1", "2", "IMPORTS")]
        report = generate_report(nodes, edges, [], format="text")
        assert "100.0%" in report

    def test_coupling_matrix_present(self):
        nodes = [
            _node("1", "a", "MODULE", "service"),
            _node("2", "b", "CLASS", "persistence"),
        ]
        edges = [Edge("1", "2", "IMPORTS")]
        report = generate_report(nodes, edges, [], format="text")
        assert "LAYER COUPLING MATRIX" in report


class TestMarkdownReport:
    def test_markdown_has_headers(self):
        nodes = [_node("1", "a", "MODULE", "service")]
        report = generate_report(nodes, [], [], format="markdown")
        assert "# Ontology Analysis Report" in report
        assert "## Layer Distribution" in report

    def test_markdown_violations_section(self):
        nodes = [_node("1", "a", "MODULE", "service")]
        v = Violation(
            rule_type="deny", severity="error",
            message="Bad edge",
            source_name="x", target_name="y",
            rule_detail="deny: a -> b",
        )
        report = generate_report(nodes, [], [v], format="markdown")
        assert "## Violations" in report
        assert "Bad edge" in report


class TestJsonReport:
    def test_json_is_valid(self):
        nodes = [_node("1", "a", "MODULE", "service")]
        report = generate_report(nodes, [], [], format="json")
        data = json.loads(report)
        assert "layer_distribution" in data
        assert "violation_summary" in data

    def test_json_includes_violations(self):
        nodes = [_node("1", "a", "MODULE", "service")]
        v = Violation(
            rule_type="deny", severity="error",
            message="Bad edge",
            rule_detail="deny: a -> b",
        )
        report = generate_report(nodes, [], [v], format="json")
        data = json.loads(report)
        assert len(data["violations"]) == 1
        assert data["violations"][0]["message"] == "Bad edge"

    def test_json_coupling_matrix(self):
        nodes = [
            _node("1", "a", "MODULE", "service"),
            _node("2", "b", "CLASS", "persistence"),
        ]
        edges = [Edge("1", "2", "IMPORTS")]
        report = generate_report(nodes, edges, [], format="json")
        data = json.loads(report)
        assert "service->persistence" in data["coupling_matrix"]
        assert data["coupling_matrix"]["service->persistence"] == 1


class TestEdgeCases:
    def test_empty_graph_all_formats(self):
        for fmt in ("text", "markdown", "json"):
            report = generate_report([], [], [], format=fmt)
            assert len(report) > 0

    def test_contains_edges_excluded_from_counts(self):
        nodes = [
            _node("1", "mod", "MODULE", "service"),
            _node("2", "cls", "CLASS", "service"),
        ]
        edges = [
            Edge("1", "2", "CONTAINS"),
            Edge("1", "2", "IMPORTS"),
        ]
        report = generate_report(nodes, edges, [], format="json")
        data = json.loads(report)
        # Only IMPORTS should appear in dependency counts
        assert data["total_dependency_edges"] == 1
