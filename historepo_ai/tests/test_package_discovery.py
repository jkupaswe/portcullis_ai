"""Tests for package discovery module."""

import os
import tempfile
import pytest
from pathlib import Path
from services.graph.package_discovery import (
    discover_python_packages,
    discover_typescript_packages,
    build_file_to_package_map,
    classify_domain,
    module_path_to_package_id,
    derive_cross_package_edges,
    PackageInfo,
)
from services.graph.dependency_graph import create_dependency_graph


# ==================== Domain Classification ====================

class TestClassifyDomain:
    def test_source_default(self):
        assert classify_domain("src/services/graph/dep.py") == "source"

    def test_test_directory(self):
        assert classify_domain("tests/test_graph.py") == "test"
        assert classify_domain("src/__tests__/foo.ts") == "test"

    def test_test_file_suffix(self):
        assert classify_domain("src/graph/dep.test.ts") == "test"
        assert classify_domain("src/graph/test_dep.py") == "test"

    def test_infrastructure(self):
        assert classify_domain(".github/workflows/ci.yml") == "infrastructure"
        assert classify_domain("scripts/deploy.sh") == "infrastructure"


# ==================== Python Package Discovery ====================

class TestPythonPackageDiscovery:
    def _create_package_tree(self, tmpdir, structure):
        """Create directory structure with __init__.py files."""
        for dir_path in structure:
            full_dir = os.path.join(tmpdir, dir_path)
            os.makedirs(full_dir, exist_ok=True)
            # Create __init__.py
            init_file = os.path.join(full_dir, "__init__.py")
            with open(init_file, 'w') as f:
                f.write("")

    def test_discovers_packages_from_init_py(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self._create_package_tree(tmpdir, [
                "src/services",
                "src/services/graph",
                "src/services/temporal",
            ])
            file_paths = {
                "src/services/graph/dependency_graph.py",
                "src/services/temporal/dependency_tracker.py",
            }
            packages = discover_python_packages(file_paths, tmpdir)

            assert "src.services" in packages
            assert "src.services.graph" in packages
            assert "src.services.temporal" in packages

    def test_no_init_py_means_no_package(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create directories WITHOUT __init__.py
            os.makedirs(os.path.join(tmpdir, "src/utils"), exist_ok=True)
            file_paths = {"src/utils/helper.py"}
            packages = discover_python_packages(file_paths, tmpdir)

            assert "src.utils" not in packages

    def test_parent_package_linkage(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            self._create_package_tree(tmpdir, [
                "src/services",
                "src/services/graph",
            ])
            file_paths = {"src/services/graph/dependency_graph.py"}
            packages = discover_python_packages(file_paths, tmpdir)

            graph_pkg = packages.get("src.services.graph")
            assert graph_pkg is not None
            assert graph_pkg.parent_package_id == "src.services"


# ==================== File-to-Package Mapping ====================

class TestFileToPackageMapping:
    def test_python_file_maps_to_deepest_package(self):
        packages = {
            "src.services": PackageInfo("src.services", "src/services", "python", "source"),
            "src.services.graph": PackageInfo("src.services.graph", "src/services/graph", "python", "source"),
        }
        file_paths = {"src/services/graph/dependency_graph.py"}
        mapping = build_file_to_package_map(file_paths, packages, "python")

        assert mapping["src/services/graph/dependency_graph.py"] == "src.services.graph"

    def test_file_outside_any_package_not_mapped(self):
        packages = {
            "src.services": PackageInfo("src.services", "src/services", "python", "source"),
        }
        file_paths = {"standalone.py"}  # Root file, no package
        mapping = build_file_to_package_map(file_paths, packages, "python")

        assert "standalone.py" not in mapping


# ==================== Module Path Fast-Path ====================

class TestModulePathFastPath:
    def test_derives_package_from_module_path(self):
        packages = {
            "services.graph": PackageInfo("services.graph", "services/graph", "python", "source"),
            "services": PackageInfo("services", "services", "python", "source"),
        }
        result = module_path_to_package_id("services.graph.dependency_graph", packages)
        assert result == "services.graph"

    def test_falls_back_to_parent(self):
        packages = {
            "services": PackageInfo("services", "services", "python", "source"),
        }
        result = module_path_to_package_id("services.graph.dependency_graph", packages)
        assert result == "services"

    def test_no_match_returns_none(self):
        packages = {}
        result = module_path_to_package_id("unknown.module", packages)
        assert result is None


# ==================== Cross-Package Edge Derivation ====================

class TestCrossPackageEdges:
    def test_derives_cross_package_edges(self):
        graph = create_dependency_graph("test")
        graph.add_symbol("sym_a", name="A", kind="function", file_path="src/services/graph/a.py")
        graph.add_symbol("sym_b", name="B", kind="function", file_path="src/services/temporal/b.py")
        graph.add_dependency("sym_a", "sym_b", "call", "src/services/graph/a.py", 10)

        file_to_pkg = {
            "src/services/graph/a.py": "services.graph",
            "src/services/temporal/b.py": "services.temporal",
        }

        cross_edges = derive_cross_package_edges(graph, file_to_pkg)

        key = ("services.graph", "services.temporal")
        assert key in cross_edges
        assert cross_edges[key]["edge_types_aggregated"] == {"call": 1}
        assert cross_edges[key]["cross_boundary_edge_count"] == 1
        assert cross_edges[key]["coupling_strength"] == pytest.approx(0.1)
        assert cross_edges[key]["has_inheritance"] is False

    def test_intra_package_edges_excluded(self):
        graph = create_dependency_graph("test")
        graph.add_symbol("sym_a", name="A", kind="function", file_path="src/graph/a.py")
        graph.add_symbol("sym_b", name="B", kind="function", file_path="src/graph/b.py")
        graph.add_dependency("sym_a", "sym_b", "call")

        file_to_pkg = {
            "src/graph/a.py": "graph",
            "src/graph/b.py": "graph",
        }

        cross_edges = derive_cross_package_edges(graph, file_to_pkg)
        assert len(cross_edges) == 0

    def test_aggregates_multiple_edge_types(self):
        graph = create_dependency_graph("test")
        graph.add_symbol("sym_a", name="A", kind="class", file_path="pkg_a/a.py")
        graph.add_symbol("sym_b", name="B", kind="class", file_path="pkg_b/b.py")
        graph.add_symbol("sym_c", name="C", kind="function", file_path="pkg_b/c.py")
        graph.add_dependency("sym_a", "sym_b", "inheritance")
        graph.add_dependency("sym_a", "sym_c", "call")

        file_to_pkg = {
            "pkg_a/a.py": "pkg_a",
            "pkg_b/b.py": "pkg_b",
            "pkg_b/c.py": "pkg_b",
        }

        cross_edges = derive_cross_package_edges(graph, file_to_pkg)
        assert cross_edges[("pkg_a", "pkg_b")]["edge_types_aggregated"] == {"inheritance": 1, "call": 1}
        assert cross_edges[("pkg_a", "pkg_b")]["has_inheritance"] is True

    def test_coupling_strength_capped_at_one(self):
        """More than COUPLING_NORMALIZER edges should cap at 1.0."""
        graph = create_dependency_graph("test")
        # Create 15 cross-package edges (exceeds normalizer of 10)
        for i in range(15):
            src = f"sym_src_{i}"
            tgt = f"sym_tgt_{i}"
            graph.add_symbol(src, name=f"Src{i}", kind="function", file_path="pkg_a/src.py")
            graph.add_symbol(tgt, name=f"Tgt{i}", kind="function", file_path="pkg_b/tgt.py")
            graph.add_dependency(src, tgt, "call")

        file_to_pkg = {
            "pkg_a/src.py": "pkg_a",
            "pkg_b/tgt.py": "pkg_b",
        }

        cross_edges = derive_cross_package_edges(graph, file_to_pkg)
        assert cross_edges[("pkg_a", "pkg_b")]["coupling_strength"] == 1.0
