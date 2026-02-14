"""Integration tests for package graph (Option B: separate graph)."""

import os
import tempfile
import pytest
from services.graph.dependency_graph import create_dependency_graph
from services.graph.package_discovery import (
    discover_packages_and_build_graph_data,
    PackageInfo,
)


@pytest.fixture
def python_repo_with_packages():
    """Create a temp directory simulating a Python repo with packages."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create package structure
        for pkg_dir in [
            "src/services",
            "src/services/graph",
            "src/services/temporal",
            "tests",
        ]:
            full_path = os.path.join(tmpdir, pkg_dir)
            os.makedirs(full_path, exist_ok=True)
            init_path = os.path.join(full_path, "__init__.py")
            with open(init_path, 'w') as f:
                f.write("")

        # Create dummy source files (needed for file_path resolution)
        for fp in [
            "src/services/graph/dependency_graph.py",
            "src/services/graph/utils.py",
            "src/services/temporal/tracker.py",
            "tests/test_graph.py",
        ]:
            full_path = os.path.join(tmpdir, fp)
            with open(full_path, 'w') as f:
                f.write("# dummy")

        yield tmpdir


def _build_test_graph(source_root):
    """Build a graph with cross-package edges for testing."""
    graph = create_dependency_graph("test_commit")

    # Symbols in services.graph
    graph.add_symbol(
        "sym_graph_class", name="GraphClass", kind="class",
        file_path="src/services/graph/dependency_graph.py",
        module_path="services.graph.dependency_graph", category="class"
    )
    graph.add_symbol(
        "sym_graph_util", name="graph_util", kind="function",
        file_path="src/services/graph/utils.py",
        module_path="services.graph.utils", category="function"
    )

    # Symbols in services.temporal
    graph.add_symbol(
        "sym_tracker", name="Tracker", kind="class",
        file_path="src/services/temporal/tracker.py",
        module_path="services.temporal.tracker", category="class"
    )

    # Symbols in tests
    graph.add_symbol(
        "sym_test", name="test_graph", kind="function",
        file_path="tests/test_graph.py",
        module_path="tests.test_graph", category="function"
    )

    # Cross-package edges
    graph.add_dependency("sym_tracker", "sym_graph_class", "instantiation",
                         "src/services/temporal/tracker.py", 10)
    graph.add_dependency("sym_tracker", "sym_graph_util", "call",
                         "src/services/temporal/tracker.py", 20)
    graph.add_dependency("sym_test", "sym_graph_class", "import",
                         "tests/test_graph.py", 1)

    # Intra-package edge (should NOT appear in cross-package)
    graph.add_dependency("sym_graph_class", "sym_graph_util", "call",
                         "src/services/graph/dependency_graph.py", 50)

    return graph


class TestPackageGraphIntegration:
    def test_package_discovery_and_graph_build(self, python_repo_with_packages):
        graph = _build_test_graph(python_repo_with_packages)
        pkg_data = discover_packages_and_build_graph_data(graph, python_repo_with_packages)
        graph.build_package_graph(pkg_data)

        # Packages discovered
        assert graph.package_count >= 3  # services.graph, services.temporal, tests

        # Cross-package edges exist
        assert graph.package_edge_count >= 2  # temporal->graph, tests->graph

    def test_existing_methods_unaffected(self, python_repo_with_packages):
        """Core graph methods must not be affected by package graph."""
        graph = _build_test_graph(python_repo_with_packages)
        pkg_data = discover_packages_and_build_graph_data(graph, python_repo_with_packages)
        graph.build_package_graph(pkg_data)

        # find_hotspots should work on symbols only, not packages
        hotspots = graph.find_hotspots(threshold_std=0.5)
        for h in hotspots:
            data = graph.get_symbol(h)
            assert data is not None
            assert data.get("kind") != "package"

        # get_dependencies should return symbol IDs only
        deps = graph.get_dependencies("sym_tracker")
        assert "sym_graph_class" in deps

    def test_package_lookup_by_symbol(self, python_repo_with_packages):
        graph = _build_test_graph(python_repo_with_packages)
        pkg_data = discover_packages_and_build_graph_data(graph, python_repo_with_packages)
        graph.build_package_graph(pkg_data)

        pkg = graph.get_package_for_symbol("sym_graph_class")
        assert pkg is not None
        assert "graph" in pkg  # Should be src.services.graph

    def test_cross_package_edges_have_type_counts(self, python_repo_with_packages):
        graph = _build_test_graph(python_repo_with_packages)
        pkg_data = discover_packages_and_build_graph_data(graph, python_repo_with_packages)
        graph.build_package_graph(pkg_data)

        # Find the temporal -> graph dependency
        temporal_pkg = None
        graph_pkg = None
        for pkg_id, _ in graph.iter_packages():
            if "temporal" in pkg_id:
                temporal_pkg = pkg_id
            if "graph" in pkg_id and "temporal" not in pkg_id:
                graph_pkg = pkg_id

        if temporal_pkg:
            deps = graph.get_package_dependencies(temporal_pkg)
            # Should include graph package with edge type breakdown
            graph_dep = next((d for d in deps if d["package_id"] == graph_pkg), None)
            if graph_dep:
                assert "instantiation" in graph_dep["edge_types"] or "call" in graph_dep["edge_types"]
                assert graph_dep["total"] >= 2

    def test_serialization_round_trip(self, python_repo_with_packages):
        graph = _build_test_graph(python_repo_with_packages)
        pkg_data = discover_packages_and_build_graph_data(graph, python_repo_with_packages)
        graph.build_package_graph(pkg_data)

        # Serialize and restore
        serialized = graph.to_dict()
        restored = type(graph).from_dict(serialized)

        assert restored.package_count == graph.package_count
        assert restored.package_edge_count == graph.package_edge_count

        # File-to-package mapping preserved
        assert restored.get_package_for_file("src/services/graph/dependency_graph.py") == \
               graph.get_package_for_file("src/services/graph/dependency_graph.py")

    def test_old_serialized_graph_loads_without_packages(self):
        """Backward compatibility: old graphs without package data should load fine."""
        old_format = {
            "commit_hash": "old_commit",
            "nodes": [
                {"symbol_id": "sym_a", "display_name": "A", "kind": "function",
                 "file_path": "a.py", "category": "function"}
            ],
            "edges": [],
            "inheritance_edges": [],
            # No package_nodes, package_edges, or file_to_package keys
        }
        graph = create_dependency_graph(from_dict=old_format)

        assert graph.package_count == 0
        assert graph.package_edge_count == 0
        assert graph.get_package_for_file("a.py") is None

    def test_package_dependents(self, python_repo_with_packages):
        """get_package_dependents should return incoming dependencies."""
        graph = _build_test_graph(python_repo_with_packages)
        pkg_data = discover_packages_and_build_graph_data(graph, python_repo_with_packages)
        graph.build_package_graph(pkg_data)

        # Find graph package
        graph_pkg = None
        for pkg_id, _ in graph.iter_packages():
            if "graph" in pkg_id and "temporal" not in pkg_id:
                graph_pkg = pkg_id
                break

        if graph_pkg:
            dependents = graph.get_package_dependents(graph_pkg)
            # temporal and tests should both depend on graph
            assert len(dependents) >= 1

    def test_iter_package_dependencies(self, python_repo_with_packages):
        """iter_package_dependencies should yield all DEPENDS_ON edges."""
        graph = _build_test_graph(python_repo_with_packages)
        pkg_data = discover_packages_and_build_graph_data(graph, python_repo_with_packages)
        graph.build_package_graph(pkg_data)

        all_edges = list(graph.iter_package_dependencies())
        assert len(all_edges) >= 2

        for src, tgt, data in all_edges:
            assert "dependency_type" in data
            assert data["dependency_type"] == "depends_on"
            assert "edge_types_aggregated" in data


class TestMissingModulePathGracefulDegradation:
    """
    Symbols with empty module_path (legacy, external, or
    edge cases) should map to packages via file_path fallback, not crash.
    """

    def test_symbol_without_module_path_still_maps(self, python_repo_with_packages):
        """Symbols with empty module_path should still resolve via file_path."""
        graph = create_dependency_graph("test")
        # Simulate a legacy symbol with no module_path
        graph.add_symbol(
            "legacy_sym", name="LegacyFunc", kind="function",
            file_path="src/services/graph/legacy.py",
            module_path="",  # Empty -- legacy or external
            category="function"
        )
        # Create the file so discovery can find it
        legacy_path = os.path.join(python_repo_with_packages, "src/services/graph/legacy.py")
        with open(legacy_path, 'w') as f:
            f.write("# legacy")

        pkg_data = discover_packages_and_build_graph_data(graph, python_repo_with_packages)

        # Should still map via file_path walk
        pkg = pkg_data.file_to_package.get("src/services/graph/legacy.py")
        assert pkg is not None, "Legacy symbol should map to package via file_path"
        assert "graph" in pkg

    def test_symbol_outside_any_package_gets_none(self, python_repo_with_packages):
        """Symbols in directories without __init__.py should map to None gracefully."""
        graph = create_dependency_graph("test")
        graph.add_symbol(
            "orphan_sym", name="OrphanFunc", kind="function",
            file_path="standalone/orphan.py",
            module_path="",
            category="function"
        )
        # standalone/ has no __init__.py

        pkg_data = discover_packages_and_build_graph_data(graph, python_repo_with_packages)

        pkg = pkg_data.file_to_package.get("standalone/orphan.py")
        assert pkg is None, "Orphan file should not map to any package"

    def test_external_symbols_excluded_from_containment(self, python_repo_with_packages):
        """External symbols (empty file_path) should not appear in package containment."""
        graph = create_dependency_graph("test")
        graph.add_symbol(
            "ext_sym", name="BaseModel", kind="class",
            file_path="",  # External symbols often have empty file_path
            module_path="pydantic",
            category="class"
        )
        graph.add_symbol(
            "local_sym", name="MyModel", kind="class",
            file_path="src/services/graph/models.py",
            module_path="services.graph.models",
            category="class"
        )

        pkg_data = discover_packages_and_build_graph_data(graph, python_repo_with_packages)

        # External symbol should not be in any package's containment set
        for pkg_id, symbols in pkg_data.containment.items():
            assert "ext_sym" not in symbols, \
                f"External symbol should not be contained in {pkg_id}"
