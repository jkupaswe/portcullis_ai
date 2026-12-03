"""Tests for the EngineOrchestrator.

All tests are unit-level – no Docker, no Memgraph. We validate
construction, configuration, and the _resolve_repo() helper.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from portcullis_engine.orchestrator import EngineOrchestrator


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------

class TestOrchestratorInit:

    def test_defaults(self, tmp_path: Path):
        orch = EngineOrchestrator(repo_path=tmp_path)
        assert orch.repo_path == tmp_path
        assert orch.github_repo is None
        assert orch.branch is None
        assert orch.memgraph_port == 7687
        assert orch.keep_container is False
        assert orch._cloned_dir is None

    def test_custom_config(self, tmp_path: Path):
        orch = EngineOrchestrator(
            repo_path=tmp_path,
            branch="develop",
            memgraph_port=9999,
            output_path=tmp_path / "out.md",
            keep_container=True,
        )
        assert orch.branch == "develop"
        assert orch.memgraph_port == 9999
        assert orch.keep_container is True
        assert orch.output_path == (tmp_path / "out.md").resolve()

    def test_github_repo(self):
        orch = EngineOrchestrator(github_repo="owner/repo")
        assert orch.github_repo == "owner/repo"
        assert orch.repo_path is None


# ---------------------------------------------------------------------------
# _resolve_repo()
# ---------------------------------------------------------------------------

class TestResolveRepo:

    def test_local_path(self, tmp_path: Path):
        orch = EngineOrchestrator(repo_path=tmp_path)
        resolved = orch._resolve_repo()
        assert resolved == tmp_path.resolve()

    def test_no_repo_raises(self):
        orch = EngineOrchestrator()
        with pytest.raises(ValueError, match="No repository specified"):
            orch._resolve_repo()

    @patch("portcullis_engine.orchestrator.clone_repo")
    def test_github_repo_clones(self, mock_clone: MagicMock, tmp_path: Path):
        mock_clone.return_value = tmp_path
        orch = EngineOrchestrator(github_repo="owner/repo", branch="main")
        result = orch._resolve_repo()
        assert result == tmp_path
        mock_clone.assert_called_once_with("owner/repo", branch="main", github_token=None)


# ---------------------------------------------------------------------------
# cleanup()
# ---------------------------------------------------------------------------

class TestCleanup:

    def test_cleanup_no_crash(self, tmp_path: Path):
        orch = EngineOrchestrator(repo_path=tmp_path)
        # cleanup() should be safe to call even without a running container
        orch.cleanup()


# ---------------------------------------------------------------------------
# All exports importable
# ---------------------------------------------------------------------------

class TestImports:

    def test_all_modules_import(self):
        """Smoke test: all engine modules should import without error."""
        import portcullis_engine
        from portcullis_engine import __main__
        from portcullis_engine import orchestrator
        from portcullis_engine import docker_manager
        from portcullis_engine import git_utils
        from portcullis_engine import tree_sitter_parser
        from portcullis_engine import scip_parser
        from portcullis_engine import graph_ingester
        from portcullis_engine import graph_analyzer
        from portcullis_engine import report_writer

    def test_ts_parser_importable(self):
        """TypeScript parser module should import without error."""
        from portcullis_engine import tree_sitter_parser_ts

    def test_version(self):
        import portcullis_engine
        assert portcullis_engine.__version__ == "0.1.0"


# ---------------------------------------------------------------------------
# _detect_languages()
# ---------------------------------------------------------------------------

class TestDetectLanguages:

    def test_empty_dir(self, tmp_path: Path):
        langs = EngineOrchestrator._detect_languages(tmp_path)
        assert langs == set()

    def test_python_only(self, tmp_path: Path):
        (tmp_path / "main.py").write_text("print('hello')")
        langs = EngineOrchestrator._detect_languages(tmp_path)
        assert langs == {"python"}

    def test_typescript_only(self, tmp_path: Path):
        (tmp_path / "package.json").write_text('{"name": "app"}')
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "index.ts").write_text("export default {}")
        langs = EngineOrchestrator._detect_languages(tmp_path)
        assert langs == {"typescript"}

    def test_mixed_languages(self, tmp_path: Path):
        (tmp_path / "main.py").write_text("print('hello')")
        (tmp_path / "package.json").write_text('{"name": "app"}')
        langs = EngineOrchestrator._detect_languages(tmp_path)
        assert langs == {"python", "typescript"}

    def test_package_json_in_subdirectory(self, tmp_path: Path):
        """package.json in a subdirectory triggers TypeScript detection."""
        sub = tmp_path / "frontend"
        sub.mkdir()
        (sub / "package.json").write_text('{"name": "frontend"}')
        langs = EngineOrchestrator._detect_languages(tmp_path)
        assert "typescript" in langs

    def test_node_modules_skipped(self, tmp_path: Path):
        """package.json inside node_modules should not trigger detection."""
        nm = tmp_path / "node_modules" / "lodash"
        nm.mkdir(parents=True)
        (nm / "package.json").write_text('{"name": "lodash"}')
        langs = EngineOrchestrator._detect_languages(tmp_path)
        # No .py files either
        assert langs == set()
