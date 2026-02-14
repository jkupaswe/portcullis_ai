"""
Tests for import visibility check — cross-file edge filtering.

Covers the 8 core scenarios from the specification:
1. Intra-file reference: source == target -> always True
2. Direct import exists: source has import edge to target -> True
3. Package-level import (Python __init__.py): -> True
4. No import relationship: -> False
5. Root file with no package (None in map): -> False if no direct import
6. TypeScript index.ts package: -> True when import to index.ts
7. TypeScript index.tsx fallback: -> True when index.tsx used
8. Package-level import for `from services import X`: -> True via package
"""
import os
import sys
import tempfile
import pathlib
import pytest

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from services.graph.import_visibility import (
    has_import_visibility,
    build_file_to_package_map,
    build_import_file_pairs,
    ImportVisibilityFilter,
)


# ========================= has_import_visibility =========================

class TestHasImportVisibility:
    """Core visibility check logic."""

    def test_intra_file_always_true(self):
        """Scenario 1: source == target is always valid."""
        assert has_import_visibility(
            source_file="src/utils.py",
            target_file="src/utils.py",
            import_file_pairs=set(),
            file_to_package_map={},
        ) is True

    def test_direct_import_exists(self):
        """Scenario 2: Direct import edge -> True."""
        pairs = {("src/app.py", "src/utils.py")}
        assert has_import_visibility(
            source_file="src/app.py",
            target_file="src/utils.py",
            import_file_pairs=pairs,
            file_to_package_map={},
        ) is True

    def test_package_level_import_python(self):
        """Scenario 3: Import to __init__.py covers siblings in package."""
        pairs = {("src/app.py", "src/services/__init__.py")}
        pkg_map = {"src/services/temporal.py": "src/services/__init__.py"}
        assert has_import_visibility(
            source_file="src/app.py",
            target_file="src/services/temporal.py",
            import_file_pairs=pairs,
            file_to_package_map=pkg_map,
        ) is True

    def test_no_import_relationship(self):
        """Scenario 4: No direct or package import -> False."""
        pairs = {("src/app.py", "src/models.py")}
        pkg_map = {"src/utils.py": None}
        assert has_import_visibility(
            source_file="src/app.py",
            target_file="src/utils.py",
            import_file_pairs=pairs,
            file_to_package_map=pkg_map,
        ) is False

    def test_root_file_no_package(self):
        """Scenario 5: Root file with None package -> only direct applies."""
        pairs = set()
        pkg_map = {"src/main.py": None}
        assert has_import_visibility(
            source_file="src/app.py",
            target_file="src/main.py",
            import_file_pairs=pairs,
            file_to_package_map=pkg_map,
        ) is False

    def test_root_file_with_direct_import(self):
        """Scenario 5 variant: Root file + direct import -> True."""
        pairs = {("src/app.py", "src/main.py")}
        pkg_map = {"src/main.py": None}
        assert has_import_visibility(
            source_file="src/app.py",
            target_file="src/main.py",
            import_file_pairs=pairs,
            file_to_package_map=pkg_map,
        ) is True

    def test_typescript_index_ts(self):
        """Scenario 6: TypeScript index.ts package."""
        pairs = {("src/app.tsx", "src/components/index.ts")}
        pkg_map = {"src/components/Button.tsx": "src/components/index.ts"}
        assert has_import_visibility(
            source_file="src/app.tsx",
            target_file="src/components/Button.tsx",
            import_file_pairs=pairs,
            file_to_package_map=pkg_map,
        ) is True

    def test_typescript_index_tsx_fallback(self):
        """Scenario 7: TypeScript index.tsx fallback."""
        pairs = {("src/app.tsx", "src/hooks/index.tsx")}
        pkg_map = {"src/hooks/useAuth.ts": "src/hooks/index.tsx"}
        assert has_import_visibility(
            source_file="src/app.tsx",
            target_file="src/hooks/useAuth.ts",
            import_file_pairs=pairs,
            file_to_package_map=pkg_map,
        ) is True

    def test_package_level_from_services_import(self):
        """Scenario 8: from services import X -> services/__init__.py."""
        pairs = {("src/main.py", "src/services/__init__.py")}
        pkg_map = {"src/services/submodule.py": "src/services/__init__.py"}
        assert has_import_visibility(
            source_file="src/main.py",
            target_file="src/services/submodule.py",
            import_file_pairs=pairs,
            file_to_package_map=pkg_map,
        ) is True

    def test_no_package_map_entry_for_target(self):
        """Target not in package map -> only direct check applies."""
        pairs = set()
        pkg_map = {}  # target not in map at all
        assert has_import_visibility(
            source_file="src/app.py",
            target_file="src/unknown.py",
            import_file_pairs=pairs,
            file_to_package_map=pkg_map,
        ) is False


# ========================= build_file_to_package_map =========================

class TestBuildFileToPackageMap:
    """Package map construction from filesystem."""

    def test_python_package(self, tmp_path):
        """Python file in directory with __init__.py."""
        pkg_dir = tmp_path / "services"
        pkg_dir.mkdir()
        (pkg_dir / "__init__.py").write_text("")
        (pkg_dir / "service.py").write_text("")

        result = build_file_to_package_map(
            {"services/service.py"},
            str(tmp_path),
        )
        assert result["services/service.py"] == "services/__init__.py"

    def test_root_file_no_package(self, tmp_path):
        """Root file with no __init__.py in parent."""
        (tmp_path / "main.py").write_text("")

        result = build_file_to_package_map(
            {"main.py"},
            str(tmp_path),
        )
        assert result["main.py"] is None

    def test_typescript_index_ts(self, tmp_path):
        """TypeScript directory with index.ts."""
        comp_dir = tmp_path / "components"
        comp_dir.mkdir()
        (comp_dir / "index.ts").write_text("")
        (comp_dir / "Button.tsx").write_text("")

        result = build_file_to_package_map(
            {"components/Button.tsx"},
            str(tmp_path),
        )
        assert result["components/Button.tsx"] == "components/index.ts"

    def test_typescript_index_tsx_fallback(self, tmp_path):
        """TypeScript directory with index.tsx (no index.ts)."""
        hooks_dir = tmp_path / "hooks"
        hooks_dir.mkdir()
        (hooks_dir / "index.tsx").write_text("")
        (hooks_dir / "useAuth.ts").write_text("")

        result = build_file_to_package_map(
            {"hooks/useAuth.ts"},
            str(tmp_path),
        )
        assert result["hooks/useAuth.ts"] == "hooks/index.tsx"

    def test_typescript_index_ts_priority(self, tmp_path):
        """index.ts takes priority over index.tsx."""
        comp_dir = tmp_path / "components"
        comp_dir.mkdir()
        (comp_dir / "index.ts").write_text("")
        (comp_dir / "index.tsx").write_text("")
        (comp_dir / "Widget.ts").write_text("")

        result = build_file_to_package_map(
            {"components/Widget.ts"},
            str(tmp_path),
        )
        assert result["components/Widget.ts"] == "components/index.ts"

    def test_nested_python_packages(self, tmp_path):
        """Nested Python packages resolve to immediate parent."""
        svc = tmp_path / "services"
        svc.mkdir()
        (svc / "__init__.py").write_text("")

        graph = svc / "graph"
        graph.mkdir()
        (graph / "__init__.py").write_text("")
        (graph / "dep_graph.py").write_text("")

        result = build_file_to_package_map(
            {"services/graph/dep_graph.py"},
            str(tmp_path),
        )
        # Should resolve to the immediate parent's __init__.py
        assert result["services/graph/dep_graph.py"] == "services/graph/__init__.py"


# ========================= build_import_file_pairs =========================

class TestBuildImportFilePairs:
    """Pre-scan for import file pairs from SCIP index."""

    def _make_graph_stub(self, symbols):
        """Create a minimal graph-like object for testing."""
        class GraphStub:
            def __init__(self, symbols):
                self._symbols = symbols

            def get_symbol(self, symbol_id):
                return self._symbols.get(symbol_id)

        return GraphStub(symbols)

    def test_basic_import_pair(self):
        """Import occurrence creates file pair."""
        index = {
            "documents": [{
                "relative_path": "src/app.py",
                "symbols": [],
                "occurrences": [{
                    "symbol": "scip-python python . 1.0 `utils`/helper().",
                    "symbol_roles": 2,  # ROLE_IMPORT
                    "range": [0, 5, 30],
                }],
            }],
        }
        graph = self._make_graph_stub({
            "scip-python python . 1.0 `utils`/helper().": {
                "file_path": "src/utils.py"
            }
        })

        result = build_import_file_pairs(
            index, graph,
            is_definition_fn=lambda r: bool(r & 1),
            canonicalize_fn=lambda s: s,
        )
        assert ("src/app.py", "src/utils.py") in result

    def test_definition_occurrences_skipped(self):
        """Definition occurrences are not treated as imports."""
        index = {
            "documents": [{
                "relative_path": "src/utils.py",
                "symbols": [],
                "occurrences": [{
                    "symbol": "scip-python python . 1.0 `utils`/helper().",
                    "symbol_roles": 1,  # ROLE_DEFINITION only
                    "range": [5, 0, 20],
                }],
            }],
        }
        graph = self._make_graph_stub({
            "scip-python python . 1.0 `utils`/helper().": {
                "file_path": "src/utils.py"
            }
        })

        result = build_import_file_pairs(
            index, graph,
            is_definition_fn=lambda r: bool(r & 1),
            canonicalize_fn=lambda s: s,
        )
        assert len(result) == 0

    def test_non_import_reference_skipped(self):
        """Non-import reference occurrences are skipped."""
        index = {
            "documents": [{
                "relative_path": "src/app.py",
                "symbols": [],
                "occurrences": [{
                    "symbol": "scip-python python . 1.0 `utils`/helper().",
                    "symbol_roles": 8,  # READ_ACCESS only
                    "range": [10, 5, 30],
                }],
            }],
        }
        graph = self._make_graph_stub({
            "scip-python python . 1.0 `utils`/helper().": {
                "file_path": "src/utils.py"
            }
        })

        result = build_import_file_pairs(
            index, graph,
            is_definition_fn=lambda r: bool(r & 1),
            canonicalize_fn=lambda s: s,
        )
        assert len(result) == 0

    def test_same_file_import_skipped(self):
        """Import within same file doesn't create pair."""
        index = {
            "documents": [{
                "relative_path": "src/utils.py",
                "symbols": [],
                "occurrences": [{
                    "symbol": "scip-python python . 1.0 `utils`/helper().",
                    "symbol_roles": 2,  # ROLE_IMPORT
                    "range": [0, 5, 30],
                }],
            }],
        }
        graph = self._make_graph_stub({
            "scip-python python . 1.0 `utils`/helper().": {
                "file_path": "src/utils.py"
            }
        })

        result = build_import_file_pairs(
            index, graph,
            is_definition_fn=lambda r: bool(r & 1),
            canonicalize_fn=lambda s: s,
        )
        assert len(result) == 0


# ========================= ImportVisibilityFilter =========================

class TestImportVisibilityFilter:
    """Diagnostics and filtering wrapper."""

    def test_accepts_valid_edge(self):
        """Edge with import visibility passes."""
        pairs = {("a.py", "b.py")}
        pkg_map = {"b.py": None}
        f = ImportVisibilityFilter(pairs, pkg_map)

        assert f.check("a.py", "b.py", "call", "foo") is True
        assert f.total_accepted == 1
        assert f.total_dropped == 0

    def test_drops_invalid_edge(self):
        """Edge without import visibility is dropped."""
        pairs = set()
        pkg_map = {"b.py": None}
        f = ImportVisibilityFilter(pairs, pkg_map)

        assert f.check("a.py", "b.py", "call", "get") is False
        assert f.total_dropped == 1
        assert f._dropped_symbols["get"] == 1

    def test_per_type_tracking(self):
        """Drop counts tracked per edge type."""
        pairs = set()
        pkg_map = {"b.py": None}
        f = ImportVisibilityFilter(pairs, pkg_map)

        f.check("a.py", "b.py", "call", "get")
        f.check("a.py", "b.py", "call", "set")
        f.check("a.py", "b.py", "attribute_access", "path")

        assert f._by_type["call"]["dropped"] == 2
        assert f._by_type["attribute_access"]["dropped"] == 1

    def test_no_package_entry_tracking(self):
        """Tracks drops where target has no package entry."""
        pairs = set()
        pkg_map = {"b.py": None}
        f = ImportVisibilityFilter(pairs, pkg_map)

        f.check("a.py", "b.py", "call", "foo")
        assert f.dropped_no_package_entry == 1

    def test_log_summary_no_error(self):
        """Summary logging doesn't raise."""
        import logging
        pairs = {("a.py", "b.py")}
        pkg_map = {"b.py": None, "c.py": None}
        f = ImportVisibilityFilter(pairs, pkg_map)

        f.check("a.py", "b.py", "call", "foo")
        f.check("a.py", "c.py", "call", "bar")

        test_logger = logging.getLogger("test_import_vis")
        f.log_summary(test_logger)  # Should not raise
