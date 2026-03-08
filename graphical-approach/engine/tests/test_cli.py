"""Tests for the CLI entry-point (__main__.py).

Validates:
- Argument parser construction
- --help exits cleanly
- Mutually exclusive --repo / --local
- Default values
- Auto-detect repo logic via main()
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from portcullis_engine.__main__ import _build_parser, main


# ---------------------------------------------------------------------------
# Parser construction
# ---------------------------------------------------------------------------

class TestBuildParser:

    def test_parser_creates(self):
        parser = _build_parser()
        assert parser is not None
        assert parser.prog == "portcullis-engine"

    def test_default_values(self):
        parser = _build_parser()
        args = parser.parse_args([])
        assert args.repo is None
        assert args.local is None
        assert args.branch is None
        assert args.memgraph_port == 7687
        assert args.keep_container is False
        assert args.verbose is False
        assert args.output is None

    def test_repo_flag(self):
        parser = _build_parser()
        args = parser.parse_args(["--repo", "owner/name"])
        assert args.repo == "owner/name"
        assert args.local is None

    def test_local_flag(self):
        parser = _build_parser()
        args = parser.parse_args(["--local", "/tmp/my-repo"])
        assert args.local == "/tmp/my-repo"
        assert args.repo is None

    def test_branch_flag(self):
        parser = _build_parser()
        args = parser.parse_args(["--branch", "develop"])
        assert args.branch == "develop"

    def test_output_flag(self):
        parser = _build_parser()
        args = parser.parse_args(["-o", "/tmp/report.md"])
        assert args.output == "/tmp/report.md"

    def test_verbose_flag(self):
        parser = _build_parser()
        args = parser.parse_args(["-v"])
        assert args.verbose is True

    def test_memgraph_port(self):
        parser = _build_parser()
        args = parser.parse_args(["--memgraph-port", "9999"])
        assert args.memgraph_port == 9999

    def test_keep_container(self):
        parser = _build_parser()
        args = parser.parse_args(["--keep-container"])
        assert args.keep_container is True

    def test_repo_and_local_mutually_exclusive(self):
        parser = _build_parser()
        with pytest.raises(SystemExit):
            parser.parse_args(["--repo", "owner/name", "--local", "/tmp/repo"])


# ---------------------------------------------------------------------------
# --help
# ---------------------------------------------------------------------------

class TestHelp:
    def test_help_exits_zero(self):
        """--help should print usage and exit with code 0."""
        result = subprocess.run(
            [sys.executable, "-m", "portcullis_engine", "--help"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode == 0
        assert "portcullis-engine" in result.stdout
        assert "--repo" in result.stdout
        assert "--local" in result.stdout


# ---------------------------------------------------------------------------
# main() error paths
# ---------------------------------------------------------------------------

class TestMainErrors:

    def test_nonexistent_local_path(self):
        """--local with a non-existent path should return 1."""
        rc = main(["--local", "/nonexistent/path/xyz"])
        assert rc == 1
