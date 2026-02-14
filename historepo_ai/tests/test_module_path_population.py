"""Test that module_path is populated on graph nodes during SCIP ingestion."""

import pytest
from unittest.mock import MagicMock
from services.temporal.dependency_tracker import DependencyTracker


@pytest.fixture
def dependency_tracker():
    git_service = MagicMock()
    git_service.repo.working_dir = "/tmp/test_repo"
    scip_service = MagicMock()
    tracker = DependencyTracker(git_service, scip_service)
    return tracker


def test_module_path_populated_from_scip_id(dependency_tracker):
    """module_path should be extracted from SCIP symbol ID backtick content."""
    index = {
        "documents": [{
            "relative_path": "src/services/graph/dependency_graph.py",
            "symbols": [
                {"symbol": "scip-python python . 1.0.0 `services.graph.dependency_graph`/MyClass#"}
            ],
            "occurrences": [
                {
                    "symbol": "scip-python python . 1.0.0 `services.graph.dependency_graph`/MyClass#",
                    "symbol_roles": 1,  # Definition
                    "range": [10, 0, 20]
                }
            ]
        }]
    }

    graph = dependency_tracker._build_graph_from_index(index, "test_commit")

    symbol_id = "scip-python python . 1.0.0 `services.graph.dependency_graph`/MyClass#"
    symbol_data = graph.get_symbol(symbol_id)
    assert symbol_data is not None, "Symbol should exist in graph"
    assert symbol_data.get("module_path") == "services.graph.dependency_graph", \
        f"Expected module_path='services.graph.dependency_graph', got '{symbol_data.get('module_path')}'"


def test_module_path_fallback_to_file_path(dependency_tracker):
    """module_path should fall back to file path derivation when backticks missing."""
    index = {
        "documents": [{
            "relative_path": "src/utils/helper.py",
            "symbols": [
                {"symbol": "scip-python python . 1.0.0 helper_func()."}
            ],
            "occurrences": [
                {
                    "symbol": "scip-python python . 1.0.0 helper_func().",
                    "symbol_roles": 1,
                    "range": [5, 0, 15]
                }
            ]
        }]
    }

    graph = dependency_tracker._build_graph_from_index(index, "test_commit")

    symbol_id = "scip-python python . 1.0.0 helper_func()."
    symbol_data = graph.get_symbol(symbol_id)
    if symbol_data is not None:
        module_path = symbol_data.get("module_path", "")
        # Should be derived from file path since no backticks in symbol ID
        assert module_path != "", "module_path should not be empty when file_path is available"


def test_module_path_survives_serialization(dependency_tracker):
    """module_path should survive to_dict() -> from_dict() round-trip."""
    index = {
        "documents": [{
            "relative_path": "src/services/graph/dependency_graph.py",
            "symbols": [
                {"symbol": "scip-python python . 1.0.0 `services.graph.dependency_graph`/MyClass#"}
            ],
            "occurrences": [
                {
                    "symbol": "scip-python python . 1.0.0 `services.graph.dependency_graph`/MyClass#",
                    "symbol_roles": 1,
                    "range": [10, 0, 20]
                }
            ]
        }]
    }

    graph = dependency_tracker._build_graph_from_index(index, "test_commit")
    serialized = graph.to_dict()
    restored = type(graph).from_dict(serialized)

    symbol_id = "scip-python python . 1.0.0 `services.graph.dependency_graph`/MyClass#"
    symbol_data = restored.get_symbol(symbol_id)
    assert symbol_data is not None
    assert symbol_data.get("module_path") == "services.graph.dependency_graph"
