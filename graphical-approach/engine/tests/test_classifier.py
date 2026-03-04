"""Tests for the ontology classifier."""

import pytest

from ontology.classifier import classify_nodes, _match_layer, _match_role
from ontology.schema import ClassifiedNode, LayerRule, Node, OntologyConfig, RoleRule


@pytest.fixture
def config() -> OntologyConfig:
    """Minimal config matching the portcullis.ontology.yaml structure."""
    return OntologyConfig(
        project="test",
        description="test config",
        layer_rules=[
            LayerRule("historepo_ai/src/server/", "interface"),
            LayerRule("historepo_ai/src/tools/", "interface"),
            LayerRule("historepo_ai/src/services/graph/", "service"),
            LayerRule("historepo_ai/src/services/temporal/", "service"),
            LayerRule("historepo_ai/src/services/", "service"),
            LayerRule("historepo_ai/src/storage/", "persistence"),
            LayerRule("historepo_ai/src/adapters/", "integration"),
            LayerRule("historepo_ai/src/models/", "schema"),
            LayerRule("historepo_ai/src/config/", "schema"),
            LayerRule("historepo_ai/src/telemetry/", "observability"),
            LayerRule("historepo_ai/src/utils/", "infrastructure"),
            LayerRule("historepo_ai/tests/", "test"),
            LayerRule("historepo_ai/src/", "unclassified"),
        ],
        role_rules=[
            RoleRule("orchestrat", "orchestrator", kind="CLASS"),
            RoleRule("service", "core_domain", kind="CLASS"),
            RoleRule("store", "utility", kind="CLASS"),
            RoleRule("extractor", "transformer", kind="CLASS"),
            RoleRule("parser", "transformer", kind="CLASS"),
            RoleRule("validator", "boundary_guard", kind="CLASS"),
            RoleRule("util", "utility", kind="CLASS"),
        ],
    )


# ── Layer classification ────────────────────────────────────────────────────

class TestLayerClassification:
    def test_server_file_maps_to_interface(self, config):
        layer, rule = _match_layer("historepo_ai/src/server/handler.py", config)
        assert layer == "interface"
        assert rule == "historepo_ai/src/server/"

    def test_tools_file_maps_to_interface(self, config):
        layer, _ = _match_layer("historepo_ai/src/tools/scip_tool.py", config)
        assert layer == "interface"

    def test_storage_file_maps_to_persistence(self, config):
        layer, _ = _match_layer("historepo_ai/src/storage/scip_store.py", config)
        assert layer == "persistence"

    def test_models_file_maps_to_schema(self, config):
        layer, _ = _match_layer("historepo_ai/src/models/sentinel_schemas.py", config)
        assert layer == "schema"

    def test_config_file_maps_to_schema(self, config):
        layer, _ = _match_layer("historepo_ai/src/config/settings.py", config)
        assert layer == "schema"

    def test_telemetry_maps_to_observability(self, config):
        layer, _ = _match_layer("historepo_ai/src/telemetry/metrics.py", config)
        assert layer == "observability"

    def test_adapters_maps_to_integration(self, config):
        layer, _ = _match_layer("historepo_ai/src/adapters/copilot_adapter.py", config)
        assert layer == "integration"

    def test_test_file_maps_to_test(self, config):
        layer, _ = _match_layer("historepo_ai/tests/test_graph.py", config)
        assert layer == "test"

    def test_most_specific_pattern_wins(self, config):
        """src/services/graph/ should match before src/services/."""
        layer, rule = _match_layer("historepo_ai/src/services/graph/analyzer.py", config)
        assert layer == "service"
        assert rule == "historepo_ai/src/services/graph/"

    def test_general_services_catches_remainder(self, config):
        layer, rule = _match_layer("historepo_ai/src/services/coupling_service.py", config)
        assert layer == "service"
        assert rule == "historepo_ai/src/services/"

    def test_unmatched_src_path_gets_unclassified(self, config):
        layer, _ = _match_layer("historepo_ai/src/main.py", config)
        assert layer == "unclassified"

    def test_empty_file_path_gets_external(self, config):
        layer, _ = _match_layer("", config)
        assert layer == "external"

    def test_completely_unknown_path_gets_unclassified(self, config):
        layer, _ = _match_layer("some/random/path.py", config)
        assert layer == "unclassified"


# ── Role classification ─────────────────────────────────────────────────────

class TestRoleClassification:
    def test_class_named_service_gets_core_domain(self, config):
        role, _ = _match_role("TemporalService", "CLASS", config)
        assert role == "core_domain"

    def test_module_named_service_no_match(self, config):
        """role_rule for 'service' requires kind=CLASS."""
        role, _ = _match_role("temporal_service", "MODULE", config)
        # MODULE doesn't match the CLASS-only rule, but "service" isn't in
        # any non-kind-restricted rule → falls through
        assert role is None

    def test_class_named_store_gets_utility(self, config):
        role, _ = _match_role("SCIPStore", "CLASS", config)
        assert role == "utility"

    def test_extractor_gets_transformer(self, config):
        role, _ = _match_role("PythonExtractor", "CLASS", config)
        assert role == "transformer"

    def test_parser_gets_transformer(self, config):
        role, _ = _match_role("SCIPParser", "CLASS", config)
        assert role == "transformer"

    def test_validator_gets_boundary_guard(self, config):
        role, _ = _match_role("InputValidator", "CLASS", config)
        assert role == "boundary_guard"

    def test_unmatched_name_gets_none(self, config):
        role, _ = _match_role("foo_bar", "FUNCTION", config)
        assert role is None

    def test_orchestrator_match(self, config):
        role, _ = _match_role("GraphOrchestrator", "CLASS", config)
        assert role == "orchestrator"

    def test_case_insensitive_match(self, config):
        role, _ = _match_role("UTILITY_HELPER", "CLASS", config)
        assert role == "utility"

    def test_kind_filter_skips_wrong_kind(self, config):
        """'store' rule requires CLASS; a FUNCTION named 'store_result' should not match."""
        role, _ = _match_role("store_result", "FUNCTION", config)
        # 'store' rule requires CLASS, so skipped → no match
        assert role is None


# ── Full classification pipeline ────────────────────────────────────────────

class TestClassifyNodes:
    def test_classify_returns_correct_count(self, config):
        nodes = [
            Node("1", "handler", "MODULE", "historepo_ai/src/server/handler.py"),
            Node("2", "SCIPStore", "CLASS", "historepo_ai/src/storage/scip_store.py"),
        ]
        result = classify_nodes(nodes, config)
        assert len(result) == 2
        assert result[0].layer == "interface"
        assert result[1].layer == "persistence"
        assert result[1].role == "utility"

    def test_empty_input(self, config):
        result = classify_nodes([], config)
        assert result == []

    def test_test_layer_nodes_get_no_role(self, config):
        """Guard 2: test nodes describe what they test, not what they are."""
        nodes = [
            Node("1", "TestSCIPService", "CLASS", "historepo_ai/tests/test_scip_service.py"),
            Node("2", "test_extractor_creation", "METHOD", "historepo_ai/tests/test_scip.py"),
        ]
        result = classify_nodes(nodes, config)
        assert result[0].layer == "test"
        assert result[0].role is None
        assert result[1].layer == "test"
        assert result[1].role is None

    def test_traceability_fields_populated(self, config):
        nodes = [Node("1", "TemporalService", "CLASS", "historepo_ai/src/services/temporal/temporal_scip_service.py")]
        result = classify_nodes(nodes, config)
        assert result[0].layer_rule == "historepo_ai/src/services/temporal/"
        assert "service" in result[0].role_rule
