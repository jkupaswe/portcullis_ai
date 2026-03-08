"""Tests for the git_utils module.

Validates:
- detect_current_repo() from the workspace
- get_repo_name() remote URL parsing
- get_current_branch() execution
- resolve_branch() logic
- clone_repo() and checkout_branch() error handling
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from portcullis_engine.git_utils import (
    checkout_branch,
    clone_repo,
    detect_current_repo,
    get_current_branch,
    get_repo_name,
    resolve_branch,
)


# ---------------------------------------------------------------------------
# detect_current_repo() – integration
# ---------------------------------------------------------------------------

class TestDetectCurrentRepo:

    def test_detects_workspace_repo(self):
        """We're running inside the portcullis_ai workspace, so detection should work."""
        repo = detect_current_repo()
        assert repo is not None
        assert (repo / ".git").exists()

    def test_detected_repo_is_portcullis(self):
        repo = detect_current_repo()
        assert repo is not None
        # Should be the portcullis_ai root (has ARCHITECTURE.md, graphical-approach/, etc.)
        assert (repo / "graphical-approach").is_dir()


# ---------------------------------------------------------------------------
# get_current_branch() – integration
# ---------------------------------------------------------------------------

class TestGetCurrentBranch:

    def test_returns_string(self):
        repo = detect_current_repo()
        assert repo is not None
        branch = get_current_branch(repo)
        assert isinstance(branch, str)
        assert len(branch) > 0


# ---------------------------------------------------------------------------
# get_repo_name() – integration + mocked
# ---------------------------------------------------------------------------

class TestGetRepoName:

    def test_returns_owner_name(self):
        repo = detect_current_repo()
        if repo is None:
            pytest.skip("Not inside a git repo")
        name = get_repo_name(repo)
        assert isinstance(name, str)
        assert len(name) > 0

    def test_fallback_to_dir_name(self, tmp_path: Path):
        """If git remote fails, fall back to directory name."""
        name = get_repo_name(tmp_path)
        assert name == tmp_path.name


# ---------------------------------------------------------------------------
# resolve_branch() – integration + mocked
# ---------------------------------------------------------------------------

class TestResolveBranch:

    def test_explicit_branch_returned(self):
        repo = detect_current_repo()
        if repo is None:
            pytest.skip("Not inside a git repo")
        assert resolve_branch(repo, "my-feature") == "my-feature"

    def test_none_resolves_to_main_or_master(self):
        repo = detect_current_repo()
        if repo is None:
            pytest.skip("Not inside a git repo")
        branch = resolve_branch(repo, None)
        assert isinstance(branch, str)
        assert len(branch) > 0


# ---------------------------------------------------------------------------
# clone_repo() – mocked (no network)
# ---------------------------------------------------------------------------

class TestCloneRepo:

    @patch("portcullis_engine.git_utils.subprocess.run")
    def test_clone_success(self, mock_run: MagicMock, tmp_path: Path):
        mock_run.return_value = MagicMock(returncode=0, stderr="", stdout="")
        # clone_repo creates a tmpdir internally; just verify it doesn't crash
        # when subprocess succeeds
        result = clone_repo("owner/repo", branch="main")
        assert isinstance(result, Path)
        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0]
        assert "git" in cmd
        assert "clone" in cmd
        assert "--branch" in cmd
        assert "main" in cmd

    @patch("portcullis_engine.git_utils.subprocess.run")
    def test_clone_without_branch(self, mock_run: MagicMock):
        mock_run.return_value = MagicMock(returncode=0, stderr="", stdout="")
        result = clone_repo("owner/repo")
        assert isinstance(result, Path)
        cmd = mock_run.call_args[0][0]
        assert "--branch" not in cmd

    @patch("portcullis_engine.git_utils.subprocess.run")
    def test_clone_failure_raises(self, mock_run: MagicMock):
        mock_run.return_value = MagicMock(returncode=1, stderr="fatal error", stdout="")
        with pytest.raises(RuntimeError, match="git clone failed"):
            clone_repo("owner/repo")


# ---------------------------------------------------------------------------
# checkout_branch() – mocked
# ---------------------------------------------------------------------------

class TestCheckoutBranch:

    @patch("portcullis_engine.git_utils.subprocess.run")
    def test_checkout_success(self, mock_run: MagicMock, tmp_path: Path):
        mock_run.return_value = MagicMock(returncode=0, stderr="", stdout="")
        checkout_branch(tmp_path, "develop")
        mock_run.assert_called_once()

    @patch("portcullis_engine.git_utils.subprocess.run")
    def test_checkout_failure_raises(self, mock_run: MagicMock, tmp_path: Path):
        mock_run.return_value = MagicMock(returncode=1, stderr="error: branch not found", stdout="")
        with pytest.raises(RuntimeError, match="git checkout"):
            checkout_branch(tmp_path, "nonexistent-branch")
