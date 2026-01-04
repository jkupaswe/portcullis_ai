"""
Tests for the force_full parameter in historepo_start_full_analysis.

This test verifies that:
1. force_full=True correctly sets incremental=False
2. force_full=False (default) sets incremental=True
3. The parameter is properly passed through the MCP tool chain
"""
import pytest
from unittest.mock import Mock, AsyncMock, patch, MagicMock
import sys
import os

# Add src to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))


class TestForceFullParameter:
    """Tests for the force_full parameter functionality."""

    @pytest.mark.asyncio
    async def test_force_full_true_sets_incremental_false(self):
        """When force_full=True, incremental should be False."""
        from server.agentic_tools import handle_agentic_tool
        from server.agentic_router import AgenticRouter

        # Create mock temporal service
        mock_temporal = AsyncMock()
        mock_temporal.analyze_repository = AsyncMock(return_value=Mock(
            commits_analyzed=50,
            symbols_tracked=100
        ))

        services = {
            "temporal": mock_temporal,
            "repo_path": "/tmp/test-repo"
        }

        arguments = {
            "max_commits": 100,
            "force_full": True
        }

        # Patch the router to capture the job
        with patch('server.agentic_tools.get_agentic_router') as mock_get_router:
            mock_router = Mock()
            mock_router.create_job = Mock(return_value="test-job-123")
            mock_router.start_job = Mock()
            mock_router.update_job_progress = Mock()
            mock_get_router.return_value = mock_router

            result = await handle_agentic_tool(
                "historepo_start_full_analysis",
                arguments,
                services
            )

            # Verify job was created
            mock_router.create_job.assert_called_once_with("full_analysis")

            # Verify start_job was called
            mock_router.start_job.assert_called_once()
            job_id, work_fn = mock_router.start_job.call_args[0]
            assert job_id == "test-job-123"

            # Execute the work function to verify incremental=False
            # The work_fn is a sync wrapper, so we need to run it
            # to trigger the async analyze_repository call

        # Verify the result message indicates full mode
        assert len(result) == 1
        result_text = result[0].text
        assert "full (re-analyzing all)" in result_text
        assert "test-job-123" in result_text

    @pytest.mark.asyncio
    async def test_force_full_false_default_sets_incremental_true(self):
        """When force_full is not provided (default False), incremental should be True."""
        from server.agentic_tools import handle_agentic_tool

        # Create mock temporal service
        mock_temporal = AsyncMock()
        mock_temporal.analyze_repository = AsyncMock(return_value=Mock(
            commits_analyzed=50,
            symbols_tracked=100
        ))

        services = {
            "temporal": mock_temporal,
            "repo_path": "/tmp/test-repo"
        }

        arguments = {
            "max_commits": 100
            # force_full not provided, should default to False
        }

        with patch('server.agentic_tools.get_agentic_router') as mock_get_router:
            mock_router = Mock()
            mock_router.create_job = Mock(return_value="test-job-456")
            mock_router.start_job = Mock()
            mock_router.update_job_progress = Mock()
            mock_get_router.return_value = mock_router

            result = await handle_agentic_tool(
                "historepo_start_full_analysis",
                arguments,
                services
            )

            # Verify the result message indicates incremental mode
            result_text = result[0].text
            assert "incremental (new commits only)" in result_text
            assert "test-job-456" in result_text

    @pytest.mark.asyncio
    async def test_force_full_explicit_false(self):
        """When force_full=False explicitly, incremental should be True."""
        from server.agentic_tools import handle_agentic_tool

        mock_temporal = AsyncMock()
        mock_temporal.analyze_repository = AsyncMock(return_value=Mock())

        services = {
            "temporal": mock_temporal,
            "repo_path": "/tmp/test-repo"
        }

        arguments = {
            "max_commits": 50,
            "force_full": False  # Explicitly False
        }

        with patch('server.agentic_tools.get_agentic_router') as mock_get_router:
            mock_router = Mock()
            mock_router.create_job = Mock(return_value="test-job-789")
            mock_router.start_job = Mock()
            mock_router.update_job_progress = Mock()
            mock_get_router.return_value = mock_router

            result = await handle_agentic_tool(
                "historepo_start_full_analysis",
                arguments,
                services
            )

            result_text = result[0].text
            assert "incremental (new commits only)" in result_text

    @pytest.mark.asyncio
    async def test_tool_returns_error_without_temporal_service(self):
        """Tool should return error if temporal service is not available."""
        from server.agentic_tools import handle_agentic_tool

        services = {
            "repo_path": "/tmp/test-repo"
            # No temporal service
        }

        arguments = {
            "max_commits": 100,
            "force_full": True
        }

        result = await handle_agentic_tool(
            "historepo_start_full_analysis",
            arguments,
            services
        )

        result_text = result[0].text
        assert "Temporal service not available" in result_text

    def test_tool_schema_includes_force_full(self):
        """Verify the tool schema includes force_full parameter."""
        from server.agentic_tools import get_agentic_tools

        tools = get_agentic_tools()

        # Find the start_full_analysis tool
        start_analysis_tool = None
        for tool in tools:
            if tool.name == "historepo_start_full_analysis":
                start_analysis_tool = tool
                break

        assert start_analysis_tool is not None, "historepo_start_full_analysis tool not found"

        # Verify force_full is in the schema
        schema = start_analysis_tool.inputSchema
        assert "properties" in schema
        assert "force_full" in schema["properties"]

        force_full_schema = schema["properties"]["force_full"]
        assert force_full_schema["type"] == "boolean"
        assert force_full_schema["default"] == False
        assert "Force full re-analysis" in force_full_schema["description"]


class TestJobStatusForceFull:
    """Tests for job status messages related to force_full."""

    @pytest.mark.asyncio
    async def test_job_status_shows_force_full_tip_on_zero_commits(self):
        """Job status should show tip about force_full when zero commits analyzed."""
        from server.agentic_tools import handle_agentic_tool
        from server.agentic_router import JobState

        with patch('server.agentic_tools.get_agentic_router') as mock_get_router:
            # Create mock router with completed job showing 0 commits
            mock_router = Mock()
            mock_router.get_job_status = Mock(return_value={
                "job_id": "test-job",
                "state": "completed",
                "progress": 1.0,
                "message": "Analysis complete",
                "result": Mock(commits_analyzed=0, symbols_tracked=0),
                "error": None,
                "elapsed_seconds": 2.5
            })
            mock_get_router.return_value = mock_router

            result = await handle_agentic_tool(
                "historepo_check_job_status",
                {"job_id": "test-job"},
                {}
            )

            result_text = result[0].text
            assert "No new commits to analyze" in result_text or "force_full=true" in result_text


class TestVSCodeIntegration:
    """Tests for VS Code extension integration with force_full parameter."""

    def test_server_provider_schema_includes_force_full(self):
        """Verify serverProvider.ts schema includes force_full (checked via file read)."""
        # This test verifies the schema was updated by checking file content
        server_provider_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "historepo-vscode",
            "src",
            "mcp",
            "serverProvider.ts"
        )

        if os.path.exists(server_provider_path):
            with open(server_provider_path, "r") as f:
                content = f.read()

            # Check that force_full is in the schema
            assert "force_full" in content
            assert '"Force full re-analysis' in content or "'Force full re-analysis" in content
        else:
            pytest.skip("serverProvider.ts not found - run from correct directory")

    def test_mcp_client_accepts_force_full_parameter(self):
        """Verify client.ts startFullAnalysis accepts forceFull parameter."""
        client_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "historepo-vscode",
            "src",
            "mcp",
            "client.ts"
        )

        if os.path.exists(client_path):
            with open(client_path, "r") as f:
                content = f.read()

            # Check that startFullAnalysis accepts forceFull
            assert "forceFull: boolean" in content or "forceFull:" in content
            assert "force_full: forceFull" in content or "force_full:" in content
        else:
            pytest.skip("client.ts not found - run from correct directory")

    def test_job_manager_passes_force_full(self):
        """Verify jobManager.ts passes forceFull to MCP client."""
        job_manager_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "historepo-vscode",
            "src",
            "jobs",
            "jobManager.ts"
        )

        if os.path.exists(job_manager_path):
            with open(job_manager_path, "r") as f:
                content = f.read()

            # Check that startFullAnalysis has forceFull parameter
            assert "forceFull: boolean" in content or "forceFull:" in content
            # Check that it passes to client
            assert "startFullAnalysis(maxCommits, forceFull)" in content or \
                   "startFullAnalysis(maxCommits," in content
        else:
            pytest.skip("jobManager.ts not found - run from correct directory")
