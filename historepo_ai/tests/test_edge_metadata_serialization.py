"""Test that arbitrary edge metadata survives serialization round-trip."""

import pytest
from services.graph.dependency_graph import create_dependency_graph


def test_nested_metadata_serialization_round_trip():
    """Metadata should nest in JSON and un-nest on load."""
    graph = create_dependency_graph("test")
    graph.add_symbol("a", name="A", kind="package")
    graph.add_symbol("b", name="B", kind="package")
    graph.add_dependency("a", "b", "depends_on", metadata={
        "edge_types_aggregated": {"call": 5, "import": 2},
        "cross_boundary_edge_count": 7,
        "coupling_strength": 0.7,
    })

    serialized = graph.to_dict()

    # Verify nested structure in serialized format
    edge = serialized["edges"][0]
    assert "metadata" in edge, "Extra fields should be nested under 'metadata'"
    assert edge["metadata"]["edge_types_aggregated"] == {"call": 5, "import": 2}
    assert "edge_types_aggregated" not in edge, "Should not be at top level"

    # Verify un-nesting on load
    restored = create_dependency_graph(from_dict=serialized)
    for src, tgt, data in restored.iter_dependencies():
        if src == "a":
            assert data["edge_types_aggregated"] == {"call": 5, "import": 2}
            assert data["coupling_strength"] == 0.7


def test_depends_on_metadata_round_trip():
    """DEPENDS_ON edge with aggregated type counts should survive to_dict/from_dict."""
    graph = create_dependency_graph("test_commit")

    # Add two package-like nodes
    graph.add_symbol(symbol_id="pkg:services.graph", name="services.graph", kind="package")
    graph.add_symbol(symbol_id="pkg:services.temporal", name="services.temporal", kind="package")

    # Add a DEPENDS_ON edge with aggregated metadata
    graph.add_dependency(
        source_symbol="pkg:services.graph",
        target_symbol="pkg:services.temporal",
        dependency_type="depends_on",
        metadata={
            "edge_types_aggregated": {"call": 5, "import": 2, "instantiation": 1},
            "cross_boundary_edge_count": 8
        }
    )

    # Serialize and restore
    serialized = graph.to_dict()
    restored = create_dependency_graph(from_dict=serialized)

    # Find the depends_on edge
    found = False
    for source, target, data in restored.iter_dependencies():
        if source == "pkg:services.graph" and target == "pkg:services.temporal":
            assert data["dependency_type"] == "depends_on"
            assert data["edge_types_aggregated"] == {"call": 5, "import": 2, "instantiation": 1}
            assert data["cross_boundary_edge_count"] == 8
            found = True
            break

    assert found, "DEPENDS_ON edge should exist after deserialization"


def test_standard_edges_unaffected():
    """Standard edges (call, import, etc.) should still work identically."""
    graph = create_dependency_graph("test_commit")
    graph.add_symbol(symbol_id="sym_a", name="A", kind="function")
    graph.add_symbol(symbol_id="sym_b", name="B", kind="function")
    graph.add_dependency("sym_a", "sym_b", "call", "file.py", 10)

    serialized = graph.to_dict()
    restored = create_dependency_graph(from_dict=serialized)

    for source, target, data in restored.iter_dependencies():
        if source == "sym_a" and target == "sym_b":
            assert data["dependency_type"] == "call"
            assert data["source_file"] == "file.py"
            assert data["source_line"] == 10
            # No metadata key should be present for standard edges
            break


def test_metadata_none_is_not_serialized():
    """When no extra metadata, no 'metadata' key should appear in serialized output."""
    graph = create_dependency_graph("test")
    graph.add_symbol("x", name="X", kind="function")
    graph.add_symbol("y", name="Y", kind="function")
    graph.add_dependency("x", "y", "call", "f.py", 1)

    serialized = graph.to_dict()
    edge = serialized["edges"][0]
    assert "metadata" not in edge, "Standard edges should not have a metadata key"
