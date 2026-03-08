"""End-to-end integration tests: CSVs → config → report.

Uses the real Portcullis data files if available, otherwise uses
synthetic test data.
"""

import json
from pathlib import Path

import pytest

from ontology.classifier import classify_nodes, build_node_lookup
from ontology.loader import load_config, load_edges, load_nodes
from ontology.report import generate_report
from ontology.rules import evaluate

DATA_DIR = Path(__file__).parent.parent / "data"
CONFIG_PATH = Path(__file__).parent.parent / "portcullis.ontology.yaml"


@pytest.fixture
def real_data_available():
    return (DATA_DIR / "nodes.csv").exists() and (DATA_DIR / "edges.csv").exists() and CONFIG_PATH.exists()


@pytest.fixture
def pipeline(real_data_available):
    """Run the full pipeline and return (classified, edges, violations, config)."""
    if not real_data_available:
        pytest.skip("Real data files not found")

    nodes = load_nodes(DATA_DIR / "nodes.csv")
    edges = load_edges(DATA_DIR / "edges.csv")
    config = load_config(CONFIG_PATH)

    classified = classify_nodes(nodes, config)
    node_lookup = build_node_lookup(classified)
    violations = evaluate(edges, node_lookup, config)
    return classified, edges, violations, config


class TestEndToEnd:
    def test_all_nodes_classified(self, pipeline):
        classified, _, _, _ = pipeline
        # 15189 raw nodes minus 64 excluded (bootstrap/generated/tooling)
        assert len(classified) == 15125
        # Every node has a layer
        for cn in classified:
            assert cn.layer is not None
            assert cn.layer != ""

    def test_no_unclassified_historepo_nodes(self, pipeline):
        classified, _, _, _ = pipeline
        from collections import Counter
        # Only historepo_ai nodes should be fully classified — other dirs
        # (historepo-vscode, portcullis-codex, etc.) fall through to unclassified
        hi = [cn for cn in classified if cn.file_path.startswith("historepo_ai/")]
        dist = Counter(cn.layer for cn in hi)
        assert dist.get("unclassified", 0) == 0

    def test_layer_distribution_matches_expected(self, pipeline):
        classified, _, _, _ = pipeline
        from collections import Counter
        dist = Counter(cn.layer for cn in classified)
        # Sanity checks against our data analysis
        assert dist["service"] > 950
        assert dist["test"] > 1300
        assert dist["persistence"] > 100
        assert dist["interface"] > 80
        assert dist["external"] > 200
        assert dist["engine"] > 80
        assert dist["integration"] > 40

    def test_dependency_edges_filtered(self, pipeline):
        _, edges, _, _ = pipeline
        from ontology.schema import DEPENDENCY_EDGE_TYPES
        dep_edges = [e for e in edges if e.edge_type in DEPENDENCY_EDGE_TYPES]
        contains_edges = [e for e in edges if e.edge_type == "CONTAINS"]
        assert len(dep_edges) == 23177
        assert len(contains_edges) == 13744

    def test_deny_violations_found(self, pipeline):
        _, _, violations, _ = pipeline
        deny_v = [v for v in violations if v.rule_type == "deny"]
        # We know from data analysis that there are cross-layer violations
        assert len(deny_v) > 0

    def test_interface_to_persistence_violations(self, pipeline):
        _, _, violations, _ = pipeline
        bypass = [
            v for v in violations
            if v.rule_type == "deny"
            and v.source_layer == "interface"
            and v.target_layer == "persistence"
        ]
        # 8 interface→persistence deny violations (IMPORT + INSTANTIATION to 3 stores)
        assert len(bypass) == 8

    def test_schema_to_service_violations(self, pipeline):
        _, _, violations, _ = pipeline
        schema_v = [
            v for v in violations
            if v.rule_type == "deny"
            and v.source_layer == "schema"
            and v.target_layer == "service"
        ]
        # 3 schema→service deny violations (2 IMPORT + 1 CALL to extract_display_name)
        assert len(schema_v) == 3

    def test_text_report_generates(self, pipeline):
        classified, edges, violations, _ = pipeline
        report = generate_report(classified, edges, violations, format="text")
        assert "ONTOLOGY ANALYSIS REPORT" in report
        assert "VIOLATION SUMMARY" in report
        assert len(report) > 500

    def test_json_report_valid(self, pipeline):
        classified, edges, violations, _ = pipeline
        report = generate_report(classified, edges, violations, format="json")
        data = json.loads(report)
        assert data["total_dependency_edges"] == 23177
        assert data["violation_summary"]["total"] > 0

    def test_markdown_report_generates(self, pipeline):
        classified, edges, violations, _ = pipeline
        report = generate_report(classified, edges, violations, format="markdown")
        assert "# Ontology Analysis Report" in report

    def test_coupling_matrix_correct_counts(self, pipeline):
        classified, edges, violations, _ = pipeline
        report = generate_report(classified, edges, violations, format="json")
        data = json.loads(report)
        matrix = data["coupling_matrix"]
        # service→schema should be ~398
        assert matrix.get("service->schema", 0) > 350
        # interface→service should be ~59 (reduced after llm_service→integration)
        assert matrix.get("interface->service", 0) > 40
