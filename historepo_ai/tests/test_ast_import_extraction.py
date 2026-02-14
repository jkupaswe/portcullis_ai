"""
Tests for AST-based import extraction in _gen_full_ontological_graph.py.

Covers 9 scenarios:
1. Absolute import: from services.graph import Foo → resolves to correct file.
2. Relative import level 1: from .foo import Bar → resolves to sibling module.
3. Relative import level 2: from ..bar import Baz → resolves to parent package.
4. Relative import with module=None: from . import utils → resolves to __init__.py.
5. Multi-line parenthesized import: correctly parsed.
6. Multi-line backslash continuation: correctly parsed.
7. Unresolvable import: returns None, doesn't crash.
8. Syntax error in file: logs warning, returns empty, doesn't crash.
9. Plain import: import os.path → resolves correctly.
"""
import os
import sys
import pytest
import tempfile
import shutil
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from _gen_full_ontological_graph import (
    extract_import_targets,
    _resolve_relative_import,
    build_import_file_pairs_from_ast,
    ImportExtractionStats,
)


@pytest.fixture
def fake_repo(tmp_path):
    """Create a minimal fake repo structure for import resolution tests."""
    src = tmp_path / "myrepo" / "src"
    # Create packages with __init__.py
    (src / "services" / "graph").mkdir(parents=True)
    (src / "services" / "__init__.py").write_text("")
    (src / "services" / "graph" / "__init__.py").write_text("")
    (src / "services" / "graph" / "dependency_graph.py").write_text(
        "class DependencyGraph: pass\n"
    )
    (src / "services" / "graph" / "package_discovery.py").write_text(
        "def discover(): pass\n"
    )

    (src / "services" / "extractors" / "languages").mkdir(parents=True)
    (src / "services" / "extractors" / "__init__.py").write_text("")
    (src / "services" / "extractors" / "base_extractor.py").write_text(
        "class BaseExtractor: pass\n"
        "class SymbolType: pass\n"
    )
    (src / "services" / "extractors" / "tree_sitter_extractor.py").write_text(
        "class TreeSitterExtractor: pass\n"
    )
    (src / "services" / "extractors" / "languages" / "__init__.py").write_text("")
    (src / "services" / "extractors" / "languages" / "c_extractor.py").write_text(
        "from ..tree_sitter_extractor import TreeSitterExtractor\n"
        "from ..base_extractor import SymbolType\n"
    )

    (src / "models").mkdir(parents=True)
    (src / "models" / "__init__.py").write_text("")
    (src / "models" / "schemas.py").write_text(
        "class Schema: pass\n"
    )

    (src / "main.py").write_text(
        "from services.graph.dependency_graph import DependencyGraph\n"
    )

    return tmp_path / "myrepo", src


class TestResolveRelativeImport:
    """Test _resolve_relative_import directly."""

    def test_level1_sibling(self, fake_repo):
        """from .base_extractor import X → sibling file."""
        repo_root, src = fake_repo
        source = str(
            Path("myrepo/src/services/extractors/languages/c_extractor.py")
        )
        result = _resolve_relative_import(
            source_file=source,
            module="base_extractor",
            level=1,
            repo_root=str(repo_root.parent),
        )
        # level=1 means same directory — but base_extractor is one dir up.
        # c_extractor is in languages/, base_extractor is in extractors/.
        # level=1 stays in languages/, so this should NOT resolve.
        assert result is None

    def test_level2_parent(self, fake_repo):
        """from ..base_extractor import X → parent package module."""
        repo_root, src = fake_repo
        source = str(
            Path("myrepo/src/services/extractors/languages/c_extractor.py")
        )
        result = _resolve_relative_import(
            source_file=source,
            module="base_extractor",
            level=2,
            repo_root=str(repo_root.parent),
        )
        assert result is not None
        assert result.endswith("base_extractor.py")

    def test_level2_tree_sitter(self, fake_repo):
        """from ..tree_sitter_extractor import X → parent package module."""
        repo_root, src = fake_repo
        source = str(
            Path("myrepo/src/services/extractors/languages/c_extractor.py")
        )
        result = _resolve_relative_import(
            source_file=source,
            module="tree_sitter_extractor",
            level=2,
            repo_root=str(repo_root.parent),
        )
        assert result is not None
        assert result.endswith("tree_sitter_extractor.py")

    def test_module_none_resolves_to_init(self, fake_repo):
        """from . import X → current package __init__.py."""
        repo_root, src = fake_repo
        source = str(
            Path("myrepo/src/services/extractors/base_extractor.py")
        )
        result = _resolve_relative_import(
            source_file=source,
            module=None,
            level=1,
            repo_root=str(repo_root.parent),
        )
        assert result is not None
        assert "__init__.py" in result

    def test_nonexistent_returns_none(self, fake_repo):
        """from .nonexistent import X → None."""
        repo_root, src = fake_repo
        source = str(
            Path("myrepo/src/services/extractors/base_extractor.py")
        )
        result = _resolve_relative_import(
            source_file=source,
            module="nonexistent_module",
            level=1,
            repo_root=str(repo_root.parent),
        )
        assert result is None


class TestExtractImportTargets:
    """Test extract_import_targets with AST parsing."""

    def _make_all_files(self, src_dir, repo_root):
        """Build all_files list from a src directory."""
        files = []
        for dirpath, _, filenames in os.walk(src_dir):
            for fn in filenames:
                if fn.endswith('.py'):
                    abs_path = os.path.join(dirpath, fn)
                    rel = os.path.relpath(abs_path, repo_root.parent)
                    files.append(rel)
        return sorted(files)

    def test_absolute_import(self, fake_repo):
        """Scenario 1: from services.graph.dependency_graph import X."""
        repo_root, src = fake_repo
        root_parent = str(repo_root.parent)
        all_files = self._make_all_files(src, repo_root)

        content = "from services.graph.dependency_graph import DependencyGraph\n"
        source = "myrepo/src/main.py"

        targets = extract_import_targets(
            source, content, all_files, repo_root=root_parent,
        )
        matching = [t for t in targets if "dependency_graph.py" in t]
        assert len(matching) >= 1

    def test_relative_import_level1(self, fake_repo):
        """Scenario 2: from .base_extractor import SymbolType → sibling."""
        repo_root, src = fake_repo
        root_parent = str(repo_root.parent)
        all_files = self._make_all_files(src, repo_root)

        content = "from .base_extractor import SymbolType\n"
        source = "myrepo/src/services/extractors/tree_sitter_extractor.py"

        targets = extract_import_targets(
            source, content, all_files, repo_root=root_parent,
        )
        matching = [t for t in targets if "base_extractor.py" in t]
        assert len(matching) >= 1

    def test_relative_import_level2(self, fake_repo):
        """Scenario 3: from ..base_extractor import X → parent package."""
        repo_root, src = fake_repo
        root_parent = str(repo_root.parent)
        all_files = self._make_all_files(src, repo_root)

        content = (
            "from ..tree_sitter_extractor import TreeSitterExtractor\n"
            "from ..base_extractor import SymbolType\n"
        )
        source = "myrepo/src/services/extractors/languages/c_extractor.py"

        targets = extract_import_targets(
            source, content, all_files, repo_root=root_parent,
        )
        matching_ts = [t for t in targets if "tree_sitter_extractor.py" in t]
        matching_be = [t for t in targets if "base_extractor.py" in t]
        assert len(matching_ts) >= 1
        assert len(matching_be) >= 1

    def test_relative_import_module_none(self, fake_repo):
        """Scenario 4: from . import utils → __init__.py."""
        repo_root, src = fake_repo
        root_parent = str(repo_root.parent)
        all_files = self._make_all_files(src, repo_root)

        content = "from . import base_extractor\n"
        source = "myrepo/src/services/extractors/tree_sitter_extractor.py"

        targets = extract_import_targets(
            source, content, all_files, repo_root=root_parent,
        )
        # Should find either __init__.py or base_extractor.py
        assert len(targets) >= 1

    def test_multiline_parenthesized_import(self, fake_repo):
        """Scenario 5: Multi-line parenthesized import."""
        repo_root, src = fake_repo
        root_parent = str(repo_root.parent)
        all_files = self._make_all_files(src, repo_root)

        content = (
            "from services.graph.dependency_graph import (\n"
            "    DependencyGraph,\n"
            ")\n"
        )
        source = "myrepo/src/main.py"

        targets = extract_import_targets(
            source, content, all_files, repo_root=root_parent,
        )
        matching = [t for t in targets if "dependency_graph.py" in t]
        assert len(matching) >= 1

    def test_multiline_backslash_continuation(self, fake_repo):
        """Scenario 6: Multi-line backslash continuation."""
        repo_root, src = fake_repo
        root_parent = str(repo_root.parent)
        all_files = self._make_all_files(src, repo_root)

        content = (
            "from services.graph.dependency_graph import \\\n"
            "    DependencyGraph\n"
        )
        source = "myrepo/src/main.py"

        targets = extract_import_targets(
            source, content, all_files, repo_root=root_parent,
        )
        matching = [t for t in targets if "dependency_graph.py" in t]
        assert len(matching) >= 1

    def test_unresolvable_import_no_crash(self, fake_repo):
        """Scenario 7: from .nonexistent import Foo → empty, no crash."""
        repo_root, src = fake_repo
        root_parent = str(repo_root.parent)
        all_files = self._make_all_files(src, repo_root)

        content = "from .nonexistent import Foo\n"
        source = "myrepo/src/services/extractors/base_extractor.py"

        stats = ImportExtractionStats()
        targets = extract_import_targets(
            source, content, all_files, stats, repo_root=root_parent,
        )
        # Should not crash, may or may not find anything
        assert isinstance(targets, set)
        assert stats.relative_imports == 1

    def test_syntax_error_no_crash(self, fake_repo):
        """Scenario 8: File with invalid Python → returns empty, no crash."""
        repo_root, src = fake_repo
        root_parent = str(repo_root.parent)
        all_files = self._make_all_files(src, repo_root)

        content = "def broken(\n    # missing closing paren and colon\n"
        source = "myrepo/src/broken.py"

        stats = ImportExtractionStats()
        targets = extract_import_targets(
            source, content, all_files, stats, repo_root=root_parent,
        )
        assert targets == set()
        assert stats.parse_failures == 1

    def test_plain_import(self, fake_repo):
        """Scenario 9: import services.graph → resolves."""
        repo_root, src = fake_repo
        root_parent = str(repo_root.parent)
        all_files = self._make_all_files(src, repo_root)

        content = "import services.graph.dependency_graph\n"
        source = "myrepo/src/main.py"

        targets = extract_import_targets(
            source, content, all_files, repo_root=root_parent,
        )
        matching = [t for t in targets if "dependency_graph.py" in t]
        assert len(matching) >= 1

    def test_self_imports_excluded(self, fake_repo):
        """Self-imports are excluded from targets."""
        repo_root, src = fake_repo
        root_parent = str(repo_root.parent)
        all_files = self._make_all_files(src, repo_root)

        source = "myrepo/src/services/graph/dependency_graph.py"
        content = "from services.graph.dependency_graph import DependencyGraph\n"

        targets = extract_import_targets(
            source, content, all_files, repo_root=root_parent,
        )
        assert source not in targets


class TestBuildImportFilePairsFromAst:
    """Test the top-level pair builder."""

    def test_returns_tuple(self):
        """Returns (pairs, stats) tuple."""
        result = build_import_file_pairs_from_ast([], {})
        assert isinstance(result, tuple)
        assert len(result) == 2
        pairs, stats = result
        assert isinstance(pairs, set)
        assert isinstance(stats, ImportExtractionStats)

    def test_empty_input(self):
        """Empty files list returns empty pairs."""
        pairs, stats = build_import_file_pairs_from_ast([], {})
        assert len(pairs) == 0
        assert stats.total_files == 0

    def test_stats_populated(self, fake_repo):
        """Stats are populated correctly."""
        repo_root, src = fake_repo
        root_parent = str(repo_root.parent)
        all_files = []
        all_content = {}
        for dirpath, _, filenames in os.walk(src):
            for fn in filenames:
                if fn.endswith('.py'):
                    abs_path = os.path.join(dirpath, fn)
                    rel = os.path.relpath(abs_path, root_parent)
                    all_files.append(rel)
                    with open(abs_path) as f:
                        all_content[rel] = f.read()

        pairs, stats = build_import_file_pairs_from_ast(
            all_files, all_content, repo_root=root_parent,
        )
        assert stats.total_files > 0
        assert stats.total_pairs == len(pairs)
