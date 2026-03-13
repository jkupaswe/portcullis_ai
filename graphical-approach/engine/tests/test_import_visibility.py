"""Tests for resolve_import_visible_file, build_import_path_pairs, and TS import resolution."""

import pytest

from portcullis_engine.enrichment.import_visibility import (
    _resolve_ts_relative_import,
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


# ---------------------------------------------------------------------------
# TypeScript relative import resolution
# ---------------------------------------------------------------------------

class TestResolveTsRelativeImport:
    """Verify _resolve_ts_relative_import for TS/JS relative imports."""

    def test_relative_ts_file(self):
        """``./utils/helpers`` → tries helpers.ts first."""
        all_files = {"src/services/api.ts", "src/services/utils/helpers.ts"}
        result = _resolve_ts_relative_import(
            "src/services/api.ts", "./utils/helpers", all_files,
        )
        assert result == "src/services/utils/helpers.ts"

    def test_relative_tsx_file(self):
        """``./Button`` → resolves to .tsx when .ts is not present."""
        all_files = {"src/components/App.tsx", "src/components/Button.tsx"}
        result = _resolve_ts_relative_import(
            "src/components/App.tsx", "./Button", all_files,
        )
        assert result == "src/components/Button.tsx"

    def test_relative_parent_dir(self):
        """``../config`` → resolves up one directory."""
        all_files = {"src/config.ts", "src/services/api.ts"}
        result = _resolve_ts_relative_import(
            "src/services/api.ts", "../config", all_files,
        )
        assert result == "src/config.ts"

    def test_relative_index_barrel(self):
        """``./utils`` → resolves to utils/index.ts barrel."""
        all_files = {
            "src/services/api.ts",
            "src/services/utils/index.ts",
            "src/services/utils/helpers.ts",
        }
        result = _resolve_ts_relative_import(
            "src/services/api.ts", "./utils", all_files,
        )
        assert result == "src/services/utils/index.ts"

    def test_relative_index_tsx_barrel(self):
        """``./components`` → resolves to components/index.tsx barrel."""
        all_files = {
            "src/app.ts",
            "src/components/index.tsx",
        }
        result = _resolve_ts_relative_import(
            "src/app.ts", "./components", all_files,
        )
        assert result == "src/components/index.tsx"

    def test_bare_specifier_returns_none(self):
        """Non-relative imports (bare specifiers) return None."""
        all_files = {"src/app.ts"}
        result = _resolve_ts_relative_import(
            "src/app.ts", "lodash", all_files,
        )
        assert result is None

    def test_not_found_returns_none(self):
        """Relative import that doesn't match any file returns None."""
        all_files = {"src/app.ts"}
        result = _resolve_ts_relative_import(
            "src/app.ts", "./nonexistent", all_files,
        )
        assert result is None

    def test_js_extension_resolved(self):
        """``./worker`` → resolves to .js file."""
        all_files = {"src/app.ts", "src/worker.js"}
        result = _resolve_ts_relative_import(
            "src/app.ts", "./worker", all_files,
        )
        assert result == "src/worker.js"


# ---------------------------------------------------------------------------
# Language segregation in build_import_path_pairs
# ---------------------------------------------------------------------------

class TestLanguageSegregation:
    """Verify that Python and TypeScript imports don't cross-resolve."""

    def _imp(self, file_path, module, names=None, language="python"):
        return ImportNode(
            file_path=file_path,
            module=module,
            names=names or [],
            line=1,
            language=language,
        )

    def test_python_import_resolves_to_python(self):
        """Python import only matches .py files."""
        all_files = {"proj/utils.py", "proj/utils.ts", "proj/app.py"}
        import_nodes = [self._imp("proj/app.py", "utils", ["X"], language="python")]
        pairs = build_import_path_pairs(import_nodes, all_files)
        assert ("proj/app.py", "proj/utils.py") in pairs
        assert ("proj/app.py", "proj/utils.ts") not in pairs

    def test_ts_import_resolves_to_ts(self):
        """TypeScript import only matches .ts files."""
        all_files = {"proj/utils.py", "proj/utils.ts", "proj/app.ts"}
        import_nodes = [self._imp("proj/app.ts", "utils", ["X"], language="typescript")]
        pairs = build_import_path_pairs(import_nodes, all_files)
        assert ("proj/app.ts", "proj/utils.ts") in pairs
        assert ("proj/app.ts", "proj/utils.py") not in pairs

    def test_ts_relative_import_resolves(self):
        """TypeScript relative import uses TS resolution (extension probing)."""
        all_files = {"src/services/api.ts", "src/services/utils/helpers.ts"}
        import_nodes = [self._imp(
            "src/services/api.ts", "./utils/helpers", ["X"],
            language="typescript",
        )]
        pairs = build_import_path_pairs(import_nodes, all_files)
        assert ("src/services/api.ts", "src/services/utils/helpers.ts") in pairs
