"""Tests for the Docker / Memgraph manager module.

All tests are unit-level (no actual Docker usage required).
Validates:
- Container name format
- bolt_uri property
- Port configuration
- Error handling for missing Docker CLI
"""

from __future__ import annotations

import re
from unittest.mock import patch, MagicMock

import pytest

from portcullis_engine.docker_manager import (
    CONTAINER_PREFIX,
    MEMGRAPH_IMAGE,
    MemgraphManager,
)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

class TestMemgraphManagerConfig:

    def test_default_port(self):
        mgr = MemgraphManager()
        assert mgr.bolt_port == 7687

    def test_custom_port(self):
        mgr = MemgraphManager(bolt_port=9999)
        assert mgr.bolt_port == 9999

    def test_bolt_uri(self):
        mgr = MemgraphManager(bolt_port=1234)
        assert mgr.bolt_uri == "bolt://localhost:1234"

    def test_container_name_format(self):
        mgr = MemgraphManager()
        # Should match "portcullis-memgraph-<8 hex chars>"
        assert mgr.container_name.startswith(CONTAINER_PREFIX)
        pattern = rf"^{re.escape(CONTAINER_PREFIX)}-[0-9a-f]{{8}}$"
        assert re.match(pattern, mgr.container_name), (
            f"Container name doesn't match expected pattern: {mgr.container_name}"
        )

    def test_unique_container_names(self):
        """Each instance should get a unique name."""
        names = {MemgraphManager().container_name for _ in range(10)}
        assert len(names) == 10

    def test_not_started_initially(self):
        mgr = MemgraphManager()
        assert mgr._started is False


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

class TestConstants:

    def test_image_name(self):
        assert MEMGRAPH_IMAGE == "memgraph/memgraph-mage:latest"


# ---------------------------------------------------------------------------
# start() error handling
# ---------------------------------------------------------------------------

class TestStartErrors:

    @patch("portcullis_engine.docker_manager.shutil.which", return_value=None)
    def test_no_docker_raises_environment_error(self, _mock_which: MagicMock):
        mgr = MemgraphManager()
        with pytest.raises(EnvironmentError, match="Docker CLI not found"):
            mgr.start()


# ---------------------------------------------------------------------------
# stop()
# ---------------------------------------------------------------------------

class TestStop:

    def test_stop_when_not_started_is_noop(self):
        mgr = MemgraphManager()
        # Should not raise
        mgr.stop()
        assert mgr._started is False

    @patch("portcullis_engine.docker_manager.subprocess.run")
    def test_stop_when_started(self, mock_run: MagicMock):
        mock_run.return_value = MagicMock(returncode=0)
        mgr = MemgraphManager()
        mgr._started = True
        mgr.stop()
        assert mgr._started is False
        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0]
        assert "docker" in cmd
        assert "rm" in cmd
        assert "-f" in cmd
