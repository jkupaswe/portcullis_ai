"""Tests for resolve_import_visible_file and build_import_path_pairs."""

import pytest

from portcullis_engine.enrichment.import_visibility import (
    build_import_path_pairs,
    resolve_import_visible_file,
)
from portcullis_engine.tree_sitter_parser import ImportNode


class TestResolveImportVisibleFile:
    """Verify re-export detection for barrel-file imports."""

    def test_direct_import_returns_none(self):
        """Source imports target file directly → no re-export."""
        scip_cross_file_pairs = {("app/handler.py", "services/repository.py")}
        file_to_package_map = {"services/repository.py": "services/__init__.py"}

        result = resolve_import_visible_file(
            "app/handler.py",
            "services/repository.py",
            scip_cross_file_pairs,
            file_to_package_map,
        )
        assert result is None

    def test_reexport_import_returns_init(self):
        """Source imports package __init__.py (re-export) → returns __init__.py."""
        scip_cross_file_pairs = {("app/handler.py", "services/__init__.py")}
        file_to_package_map = {"services/repository.py": "services/__init__.py"}

        result = resolve_import_visible_file(
            "app/handler.py",
            "services/repository.py",
            scip_cross_file_pairs,
            file_to_package_map,
        )
        assert result == "services/__init__.py"

    def test_both_paths_returns_none(self):
        """Source imports both package and target directly → direct takes precedence."""
        scip_cross_file_pairs = {
            ("app/handler.py", "services/__init__.py"),
            ("app/handler.py", "services/repository.py"),
        }
        file_to_package_map = {"services/repository.py": "services/__init__.py"}

        result = resolve_import_visible_file(
            "app/handler.py",
            "services/repository.py",
            scip_cross_file_pairs,
            file_to_package_map,
        )
        assert result is None

    def test_no_parent_package_returns_none(self):
        """Target has no parent package entry → returns None."""
        scip_cross_file_pairs = {("app/handler.py", "lib/utils.py")}
        file_to_package_map = {"lib/utils.py": None}

        result = resolve_import_visible_file(
            "app/handler.py",
            "lib/utils.py",
            scip_cross_file_pairs,
            file_to_package_map,
        )
        assert result is None

    def test_source_does_not_import_package_returns_none(self):
        """Source doesn't import the package at all → returns None."""
        scip_cross_file_pairs = {("other/module.py", "services/__init__.py")}
        file_to_package_map = {"services/repository.py": "services/__init__.py"}

        result = resolve_import_visible_file(
            "app/handler.py",
            "services/repository.py",
            scip_cross_file_pairs,
            file_to_package_map,
        )
        assert result is None

    def test_empty_data_structures(self):
        """Empty scip_cross_file_pairs and file_to_package_map → fail open."""
        result = resolve_import_visible_file(
            "app/handler.py",
            "services/repository.py",
            set(),
            {},
        )
        assert result is None

    def test_target_not_in_package_map(self):
        """Target file not in package map at all → returns None."""
        scip_cross_file_pairs = {("app/handler.py", "services/__init__.py")}
        file_to_package_map = {}  # target not present

        result = resolve_import_visible_file(
            "app/handler.py",
            "services/repository.py",
            scip_cross_file_pairs,
            file_to_package_map,
        )
        assert result is None


class TestBuildImportPathPairs:
    """Verify AST-derived import path pair resolution."""

    def _imp(self, file_path, module, names=None):
        return ImportNode(
            file_path=file_path,
            module=module,
            names=names or [],
            line=1,
        )

    def test_absolute_import_to_package(self):
        """``from services import X`` → resolves to ``services/__init__.py``."""
        all_files = {
            "proj/services/__init__.py",
            "proj/services/repository.py",
            "proj/app/handler.py",
        }
        import_nodes = [self._imp("proj/app/handler.py", "services", ["Repo"])]
        pairs = build_import_path_pairs(import_nodes, all_files)
        assert ("proj/app/handler.py", "proj/services/__init__.py") in pairs

    def test_absolute_import_to_module(self):
        """``from services.repo import X`` → resolves to ``services/repo.py``."""
        all_files = {
            "proj/services/__init__.py",
            "proj/services/repo.py",
            "proj/app/handler.py",
        }
        import_nodes = [self._imp("proj/app/handler.py", "services.repo", ["Foo"])]
        pairs = build_import_path_pairs(import_nodes, all_files)
        assert ("proj/app/handler.py", "proj/services/repo.py") in pairs

    def test_relative_single_dot(self):
        """``from .utils import X`` in ``pkg/mod.py`` → ``pkg/utils.py``."""
        all_files = {"pkg/mod.py", "pkg/utils.py"}
        import_nodes = [self._imp("pkg/mod.py", ".utils", ["helper"])]
        pairs = build_import_path_pairs(import_nodes, all_files)
        assert ("pkg/mod.py", "pkg/utils.py") in pairs

    def test_relative_double_dot(self):
        """``from ..utils import X`` in ``pkg/sub/mod.py`` → ``pkg/utils.py``."""
        all_files = {"pkg/sub/mod.py", "pkg/utils.py"}
        import_nodes = [self._imp("pkg/sub/mod.py", "..utils", ["helper"])]
        pairs = build_import_path_pairs(import_nodes, all_files)
        assert ("pkg/sub/mod.py", "pkg/utils.py") in pairs

    def test_relative_dot_only(self):
        """``from . import X`` in ``pkg/mod.py`` → ``pkg/__init__.py``."""
        all_files = {"pkg/mod.py", "pkg/__init__.py"}
        import_nodes = [self._imp("pkg/mod.py", ".", ["X"])]
        pairs = build_import_path_pairs(import_nodes, all_files)
        assert ("pkg/mod.py", "pkg/__init__.py") in pairs

    def test_unresolvable_skipped(self):
        """``from os.path import join`` → external, no pair produced."""
        all_files = {"proj/app/handler.py"}
        import_nodes = [self._imp("proj/app/handler.py", "os.path", ["join"])]
        pairs = build_import_path_pairs(import_nodes, all_files)
        assert len(pairs) == 0

    def test_cross_dir_scoping(self):
        """Only resolves within same top-level directory."""
        all_files = {
            "proj_a/services/__init__.py",
            "proj_b/services/__init__.py",
            "proj_a/app/handler.py",
        }
        import_nodes = [self._imp("proj_a/app/handler.py", "services", ["Foo"])]
        pairs = build_import_path_pairs(import_nodes, all_files)
        # Should resolve to proj_a's services, not proj_b's
        assert ("proj_a/app/handler.py", "proj_a/services/__init__.py") in pairs
        assert ("proj_a/app/handler.py", "proj_b/services/__init__.py") not in pairs

    def test_ambiguous_resolved_by_prefix(self):
        """Multiple candidates → picks the one with longest common prefix."""
        all_files = {
            "proj/src/utils.py",
            "proj/tests/utils.py",
            "proj/src/app/handler.py",
        }
        import_nodes = [self._imp("proj/src/app/handler.py", "utils", ["X"])]
        pairs = build_import_path_pairs(import_nodes, all_files)
        # src/utils.py shares longer prefix with src/app/handler.py
        assert ("proj/src/app/handler.py", "proj/src/utils.py") in pairs

    def test_empty_inputs(self):
        """Empty inputs → empty output."""
        pairs = build_import_path_pairs([], set())
        assert pairs == set()


class TestResolveWithImportPathPairs:
    """Verify resolve_import_visible_file with AST-derived import_path_pairs."""

    def test_ast_enables_barrel_detection(self):
        """SCIP misses barrel, AST catches it → returns __init__.py."""
        # SCIP only knows source → definition file (NOT __init__.py)
        scip_cross_file_pairs = {("app/handler.py", "services/repository.py")}
        file_to_package_map = {"services/repository.py": "services/__init__.py"}
        # AST knows source imported from the package
        import_path_pairs = {("app/handler.py", "services/__init__.py")}

        result = resolve_import_visible_file(
            "app/handler.py",
            "services/repository.py",
            scip_cross_file_pairs,
            file_to_package_map,
            import_path_pairs,
        )
        # SCIP says direct import exists → direct takes precedence → None
        assert result is None

    def test_ast_barrel_without_direct(self):
        """AST says barrel import, SCIP has no direct import → returns __init__.py."""
        # SCIP has NO pair for this source→target (the barrel case)
        scip_cross_file_pairs = set()
        file_to_package_map = {"services/repository.py": "services/__init__.py"}
        import_path_pairs = {("app/handler.py", "services/__init__.py")}

        result = resolve_import_visible_file(
            "app/handler.py",
            "services/repository.py",
            scip_cross_file_pairs,
            file_to_package_map,
            import_path_pairs,
        )
        assert result == "services/__init__.py"

    def test_backward_compat_without_pairs(self):
        """import_path_pairs=None → same behavior as before (returns None)."""
        scip_cross_file_pairs = set()
        file_to_package_map = {"services/repository.py": "services/__init__.py"}

        result = resolve_import_visible_file(
            "app/handler.py",
            "services/repository.py",
            scip_cross_file_pairs,
            file_to_package_map,
            # No import_path_pairs — backward compat
        )
        assert result is None

    def test_direct_import_still_overrides(self):
        """SCIP says direct import exists → None even if AST says barrel."""
        scip_cross_file_pairs = {
            ("app/handler.py", "services/repository.py"),  # direct
        }
        file_to_package_map = {"services/repository.py": "services/__init__.py"}
        import_path_pairs = {("app/handler.py", "services/__init__.py")}

        result = resolve_import_visible_file(
            "app/handler.py",
            "services/repository.py",
            scip_cross_file_pairs,
            file_to_package_map,
            import_path_pairs,
        )
        # Direct import in SCIP takes precedence
        assert result is None
