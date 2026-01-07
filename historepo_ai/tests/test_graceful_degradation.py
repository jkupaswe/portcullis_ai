"""
Tests for graceful degradation during indexing.

Tests the implementation that provides instant value to users
while SCIP indexing is in progress.
"""
import os
import sys
import pytest
from unittest.mock import Mock, AsyncMock, patch, MagicMock
from datetime import datetime, timedelta, timezone

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))


# =============================================================================
# Tests for indexing_status.py
# =============================================================================

class TestIndexingStatus:
    """Tests for the indexing status service."""

    def test_initial_status_is_not_started(self):
        """Status should be NOT_STARTED initially."""
        from services.indexing_status import (
            get_indexing_status, IndexingPhase,
            update_indexing_status
        )
        # Reset to initial state
        update_indexing_status(IndexingPhase.NOT_STARTED, 0.0, "")

        status = get_indexing_status()
        assert status.phase == IndexingPhase.NOT_STARTED
        assert status.progress_percent == 0.0
        assert status.is_ready == False

    def test_mark_indexing_updates_status(self):
        """mark_indexing should update progress and message."""
        from services.indexing_status import (
            get_indexing_status, mark_indexing, IndexingPhase,
            update_indexing_status
        )
        # Reset first
        update_indexing_status(IndexingPhase.NOT_STARTED, 0.0, "")

        mark_indexing(45.0, "Building code graph...")

        status = get_indexing_status()
        assert status.phase == IndexingPhase.INDEXING
        assert status.progress_percent == 45.0
        assert status.message == "Building code graph..."
        assert status.is_ready == False

    def test_mark_ready_sets_ready_status(self):
        """mark_ready should set status to READY."""
        from services.indexing_status import (
            get_indexing_status, mark_ready, mark_indexing, IndexingPhase
        )
        # First set to indexing
        mark_indexing(50.0, "Indexing...")

        # Then mark ready
        mark_ready()

        status = get_indexing_status()
        assert status.phase == IndexingPhase.READY
        assert status.progress_percent == 100.0
        assert status.is_ready == True

    def test_is_ready_property(self):
        """is_ready should only be True when phase is READY."""
        from services.indexing_status import (
            IndexingStatus, IndexingPhase
        )

        not_started = IndexingStatus(IndexingPhase.NOT_STARTED, 0.0)
        indexing = IndexingStatus(IndexingPhase.INDEXING, 50.0)
        ready = IndexingStatus(IndexingPhase.READY, 100.0)

        assert not_started.is_ready == False
        assert indexing.is_ready == False
        assert ready.is_ready == True


# =============================================================================
# Tests for _get_git_risk_verdict helper
# =============================================================================

class TestGitRiskVerdict:
    """Tests for the git-based risk verdict helper."""

    @pytest.fixture
    def mock_commit(self):
        """Create a mock commit object."""
        def _create_commit(hexsha, message, author_name, days_ago=0):
            commit = Mock()
            commit.hexsha = hexsha
            commit.message = message
            commit.author = Mock()
            commit.author.name = author_name
            commit.committed_datetime = datetime.now(timezone.utc) - timedelta(days=days_ago)
            return commit
        return _create_commit

    @pytest.mark.asyncio
    async def test_no_git_service_returns_unknown(self):
        """Should return unknown risk when git service is unavailable."""
        from server.agentic_tools import _get_git_risk_verdict

        result = await _get_git_risk_verdict("test.py", None)

        assert result["risk"] == "unknown"
        assert "Git service unavailable" in result["evidence"]
        assert result["commit_count"] == 0

    @pytest.mark.asyncio
    async def test_git_error_returns_unknown(self):
        """Should return unknown risk when git throws an error."""
        from server.agentic_tools import _get_git_risk_verdict

        mock_git = Mock()
        mock_git.get_file_commits = Mock(side_effect=Exception("Git error"))

        result = await _get_git_risk_verdict("test.py", mock_git)

        assert result["risk"] == "unknown"
        assert any("Git error" in e for e in result["evidence"])

    @pytest.mark.asyncio
    async def test_no_commits_returns_unknown(self):
        """Should return unknown risk when file has no commits."""
        from server.agentic_tools import _get_git_risk_verdict

        mock_git = Mock()
        mock_git.get_file_commits = Mock(return_value=[])

        result = await _get_git_risk_verdict("test.py", mock_git)

        assert result["risk"] == "unknown"
        assert "No git history found" in result["evidence"]

    @pytest.mark.asyncio
    async def test_reverts_increase_risk(self, mock_commit):
        """Files with reverts should have higher risk."""
        from server.agentic_tools import _get_git_risk_verdict

        commits = [
            mock_commit("abc1234", "Revert: fix auth bug", "Alice", 5),
            mock_commit("def5678", "Fix auth bug", "Alice", 10),
            mock_commit("ghi9012", "Add auth feature", "Alice", 30),
        ]

        mock_git = Mock()
        mock_git.get_file_commits = Mock(return_value=commits)

        result = await _get_git_risk_verdict("auth.py", mock_git)

        assert result["risk"] in ("high", "critical")
        assert result["revert_count"] == 1
        assert any("Revert" in e for e in result["evidence"])

    @pytest.mark.asyncio
    async def test_hotspot_detection(self, mock_commit):
        """Files with many recent changes should be flagged as hotspots."""
        from server.agentic_tools import _get_git_risk_verdict

        # 8 changes in last 30 days = hotspot
        commits = [mock_commit(f"abc{i}", f"Change {i}", "Alice", i) for i in range(8)]

        mock_git = Mock()
        mock_git.get_file_commits = Mock(return_value=commits)

        result = await _get_git_risk_verdict("hot.py", mock_git)

        assert result["risk"] in ("medium", "high")
        assert any("Hotspot" in e for e in result["evidence"])

    @pytest.mark.asyncio
    async def test_single_author_bus_factor(self, mock_commit):
        """Files with single author should flag bus factor."""
        from server.agentic_tools import _get_git_risk_verdict

        commits = [
            mock_commit("abc1", "Change 1", "Alice", 100),
            mock_commit("abc2", "Change 2", "Alice", 200),
            mock_commit("abc3", "Change 3", "Alice", 300),
        ]

        mock_git = Mock()
        mock_git.get_file_commits = Mock(return_value=commits)

        result = await _get_git_risk_verdict("lonely.py", mock_git)

        assert result["author_count"] == 1
        assert any("Single author" in e for e in result["evidence"])

    @pytest.mark.asyncio
    async def test_legacy_code_detection(self, mock_commit):
        """Files older than 2 years should be flagged as legacy."""
        from server.agentic_tools import _get_git_risk_verdict

        commits = [
            mock_commit("abc1", "Recent change", "Alice", 10),
            mock_commit("abc2", "Old change", "Bob", 800),  # > 730 days
        ]

        mock_git = Mock()
        mock_git.get_file_commits = Mock(return_value=commits)

        result = await _get_git_risk_verdict("old.py", mock_git)

        assert any("Legacy" in e for e in result["evidence"])

    @pytest.mark.asyncio
    async def test_low_risk_clean_file(self, mock_commit):
        """Clean files should have low risk."""
        from server.agentic_tools import _get_git_risk_verdict

        commits = [
            mock_commit("abc1", "Add feature", "Alice", 60),
            mock_commit("abc2", "Fix bug", "Bob", 120),
            mock_commit("abc3", "Initial", "Charlie", 180),
        ]

        mock_git = Mock()
        mock_git.get_file_commits = Mock(return_value=commits)

        result = await _get_git_risk_verdict("clean.py", mock_git)

        assert result["risk"] == "low"
        assert result["evidence"] == []  # No risk signals

    @pytest.mark.asyncio
    async def test_critical_risk_multiple_signals(self, mock_commit):
        """Multiple risk signals should escalate to critical."""
        from server.agentic_tools import _get_git_risk_verdict

        # Reverts + hotspot + legacy = critical
        commits = [
            mock_commit("abc1", "Revert: broke production", "Alice", 1),
            mock_commit("abc2", "Revert: caused data loss", "Alice", 2),
            mock_commit("abc3", "Change 3", "Alice", 3),
            mock_commit("abc4", "Change 4", "Alice", 5),
            mock_commit("abc5", "Change 5", "Alice", 10),
            mock_commit("abc6", "Change 6", "Alice", 15),
            mock_commit("abc7", "Change 7", "Alice", 20),
            mock_commit("abc8", "Original", "Alice", 800),  # Legacy
        ]

        mock_git = Mock()
        mock_git.get_file_commits = Mock(return_value=commits)

        result = await _get_git_risk_verdict("dangerous.py", mock_git)

        assert result["risk"] == "critical"
        assert len(result["evidence"]) >= 3


# =============================================================================
# Tests for historepo_why_does_this_exist tool
# =============================================================================

class TestWhyDoesThisExist:
    """Tests for the Chesterton's Fence investigation tool."""

    @pytest.fixture
    def mock_services(self):
        """Create mock services for testing."""
        mock_git = Mock()
        mock_sentinel = AsyncMock()
        mock_temporal = AsyncMock()
        mock_legend = AsyncMock()

        return {
            "git": mock_git,
            "sentinel": mock_sentinel,
            "temporal": mock_temporal,
            "legend": mock_legend,
            "repo_path": "/test/repo"
        }

    @pytest.fixture
    def mock_commit(self):
        """Create a mock commit."""
        def _create(hexsha, message, author, days_ago=0):
            c = Mock()
            c.hexsha = hexsha
            c.message = message
            c.author = Mock()
            c.author.name = author
            c.committed_datetime = datetime.now(timezone.utc) - timedelta(days=days_ago)
            return c
        return _create

    @pytest.mark.asyncio
    async def test_quick_mode_when_not_ready(self, mock_services, mock_commit):
        """Should return quick analysis when indexing is not ready."""
        from server.agentic_tools import handle_agentic_tool
        from services.indexing_status import update_indexing_status, IndexingPhase

        # Set indexing status to not ready
        update_indexing_status(IndexingPhase.INDEXING, 45.0, "Building graph...")

        # Mock git service
        mock_services["git"].get_file_commits = Mock(return_value=[
            mock_commit("abc123", "Revert: broke auth", "Alice", 5),
            mock_commit("def456", "Add auth", "Alice", 30),
        ])

        result = await handle_agentic_tool(
            "historepo_why_does_this_exist",
            {"file_path": "auth.py"},
            mock_services
        )

        assert len(result) == 1
        text = result[0].text

        # Should indicate quick mode
        assert "Quick Analysis" in text
        # Should show progress message or percentage
        assert "Building graph..." in text or "45%" in text

        # Should show risk verdict
        assert "HIGH" in text or "Risk" in text

        # Should mention full analysis available later
        assert "after indexing" in text.lower()

    @pytest.mark.asyncio
    async def test_full_mode_when_ready(self, mock_services, mock_commit):
        """Should return full analysis when indexing is ready."""
        from server.agentic_tools import handle_agentic_tool
        from services.indexing_status import mark_ready

        # Set indexing status to ready
        mark_ready()

        # Mock git service
        mock_services["git"].get_file_commits = Mock(return_value=[
            mock_commit("abc123", "Add auth", "Alice", 30),
        ])

        # Mock sentinel service
        mock_services["sentinel"].find_chestertons_fences = AsyncMock(return_value=[
            {"line_number": 45, "insight": "Added after security audit", "risk_level": "high"}
        ])

        result = await handle_agentic_tool(
            "historepo_why_does_this_exist",
            {"file_path": "auth.py"},
            mock_services
        )

        text = result[0].text

        # Should be full analysis
        assert "Full Analysis" in text

        # Should include Chesterton's Fences
        assert "Chesterton" in text or "Fence" in text

    @pytest.mark.asyncio
    async def test_quick_mode_with_no_signals(self, mock_services, mock_commit):
        """Quick mode should handle clean files gracefully."""
        from server.agentic_tools import handle_agentic_tool
        from services.indexing_status import update_indexing_status, IndexingPhase

        update_indexing_status(IndexingPhase.INDEXING, 30.0)

        # Clean file with no risk signals
        mock_services["git"].get_file_commits = Mock(return_value=[
            mock_commit("abc123", "Add feature", "Alice", 60),
            mock_commit("def456", "Improve feature", "Bob", 90),
        ])

        result = await handle_agentic_tool(
            "historepo_why_does_this_exist",
            {"file_path": "clean.py"},
            mock_services
        )

        text = result[0].text

        # Should show low risk
        assert "LOW" in text
        # Should have standard review recommendation
        assert "Standard review" in text


# =============================================================================
# Tests for predict_change_impact tool
# =============================================================================

class TestPredictChangeImpact:
    """Tests for the impact prediction tool."""

    @pytest.fixture
    def mock_temporal_service(self):
        """Create a mock temporal service."""
        service = AsyncMock()
        service._nx_dependency_graph = None
        service._load_analysis_state = AsyncMock()
        return service

    @pytest.mark.asyncio
    async def test_quick_mode_no_refs_returns_search_patterns(self, mock_temporal_service):
        """When not ready and no IDE refs, should return search patterns."""
        from server.temporal_tools import _handle_predict_change_impact
        from services.indexing_status import update_indexing_status, IndexingPhase

        update_indexing_status(IndexingPhase.INDEXING, 25.0)

        result = await _handle_predict_change_impact(
            {"symbol_name": "UserService"},
            mock_temporal_service
        )

        # Should include search patterns
        assert "Search for References" in result
        assert "UserService" in result
        assert "from .* import" in result

        # Should indicate indexing progress
        assert "25%" in result

    @pytest.mark.asyncio
    async def test_quick_mode_with_ide_refs_uses_refs(self, mock_temporal_service):
        """When not ready but has IDE refs, should use them as primary."""
        from server.temporal_tools import _handle_predict_change_impact
        from services.indexing_status import update_indexing_status, IndexingPhase

        update_indexing_status(IndexingPhase.INDEXING, 50.0)

        ide_refs = [
            {"file": "api/users.py", "line": 42},
            {"file": "api/users.py", "line": 67},
            {"file": "services/auth.py", "line": 15},
            {"file": "tests/test_users.py", "line": 100},
        ]

        result = await _handle_predict_change_impact(
            {
                "symbol_name": "UserService",
                "additional_references": ide_refs
            },
            mock_temporal_service
        )

        # Should show risk based on IDE refs
        assert "MEDIUM" in result or "Risk" in result
        assert "4 references" in result
        assert "3 files" in result

        # Should indicate quick mode
        assert "Quick mode" in result or "IDE search" in result

    @pytest.mark.asyncio
    async def test_quick_mode_high_risk_many_refs(self, mock_temporal_service):
        """Many IDE refs should result in high risk."""
        from server.temporal_tools import _handle_predict_change_impact
        from services.indexing_status import update_indexing_status, IndexingPhase

        update_indexing_status(IndexingPhase.INDEXING, 50.0)

        # 20 references = critical
        ide_refs = [{"file": f"file{i}.py", "line": i} for i in range(20)]

        result = await _handle_predict_change_impact(
            {
                "symbol_name": "CoreFunction",
                "additional_references": ide_refs
            },
            mock_temporal_service
        )

        assert "CRITICAL" in result

    @pytest.mark.asyncio
    async def test_no_graph_ready_returns_no_graph_response(self, mock_temporal_service):
        """When ready but no graph, should show no graph response."""
        from server.temporal_tools import _handle_predict_change_impact
        from services.indexing_status import mark_ready

        mark_ready()
        mock_temporal_service._nx_dependency_graph = None

        result = await _handle_predict_change_impact(
            {"symbol_name": "SomeSymbol"},
            mock_temporal_service
        )

        assert "No Dependency Graph" in result or "graph" in result.lower()

    @pytest.mark.asyncio
    async def test_symbol_name_required(self, mock_temporal_service):
        """Should return error when symbol_name is missing."""
        from server.temporal_tools import _handle_predict_change_impact

        result = await _handle_predict_change_impact(
            {"file_path": "test.py"},  # Missing symbol_name
            mock_temporal_service
        )

        assert "Error" in result or "required" in result.lower()


# =============================================================================
# Tests for historepo_quick_safety_check tool
# =============================================================================

class TestQuickSafetyCheck:
    """Tests for the quick safety check tool."""

    @pytest.fixture
    def mock_services(self):
        """Create mock services."""
        return {
            "git": Mock(),
            "sentinel": AsyncMock(),
            "repo_path": "/test/repo"
        }

    @pytest.fixture
    def mock_commit(self):
        """Create a mock commit."""
        def _create(hexsha, message, author, days_ago=0):
            c = Mock()
            c.hexsha = hexsha
            c.message = message
            c.author = Mock()
            c.author.name = author
            c.committed_datetime = datetime.now(timezone.utc) - timedelta(days=days_ago)
            return c
        return _create

    @pytest.mark.asyncio
    async def test_quick_mode_when_not_ready(self, mock_services, mock_commit):
        """Should return quick analysis when indexing is not ready."""
        from server.agentic_tools import _handle_quick_safety_check
        from services.indexing_status import update_indexing_status, IndexingPhase

        update_indexing_status(IndexingPhase.INDEXING, 60.0)

        mock_services["git"].get_file_commits = Mock(return_value=[
            mock_commit("abc123", "Revert: broke tests", "Alice", 5),
            mock_commit("def456", "Add feature", "Alice", 30),
        ])

        result = await _handle_quick_safety_check(
            {"file_path": "feature.py"},
            mock_services
        )

        # Should indicate quick mode
        assert "Quick mode" in result or "60%" in result

        # Should show risk verdict
        assert "HIGH" in result or "Verdict" in result

        # Should mention full analysis available later
        assert "after indexing" in result.lower()

    @pytest.mark.asyncio
    async def test_quick_mode_no_sentinel(self, mock_services, mock_commit):
        """Should fall back to quick mode when sentinel unavailable."""
        from server.agentic_tools import _handle_quick_safety_check
        from services.indexing_status import mark_ready

        mark_ready()

        mock_services["sentinel"] = None  # No sentinel
        mock_services["git"].get_file_commits = Mock(return_value=[
            mock_commit("abc123", "Add feature", "Alice", 30),
        ])

        result = await _handle_quick_safety_check(
            {"file_path": "feature.py"},
            mock_services
        )

        # Should still work with git-based analysis
        assert "Verdict" in result or "Risk" in result
        assert "LOW" in result

    @pytest.mark.asyncio
    async def test_full_mode_combines_all_signals(self, mock_services, mock_commit):
        """Full mode should combine git, sentinel, and validation signals."""
        from server.agentic_tools import _handle_quick_safety_check
        from services.indexing_status import mark_ready

        mark_ready()

        mock_services["git"].get_file_commits = Mock(return_value=[
            mock_commit("abc123", "Add feature", "Alice", 30),
        ])

        # Mock sentinel responses
        mock_services["sentinel"].get_symbol_risk_profile = AsyncMock(return_value={
            "risk_level": "medium",
            "revert_count": 0
        })
        mock_services["sentinel"].find_chestertons_fences = AsyncMock(return_value=[
            {"line_number": 10, "insight": "Edge case handler"}
        ])
        mock_services["sentinel"].validate_refactor_safety = AsyncMock(return_value={
            "risk_level": "low",
            "is_safe": True,
            "warnings": []
        })

        result = await _handle_quick_safety_check(
            {"file_path": "feature.py", "symbol_name": "my_function"},
            mock_services
        )

        # Should include Chesterton's Fences
        assert "Chesterton" in result or "Fence" in result

        # Should have recommendation
        assert "Recommendation" in result

    @pytest.mark.asyncio
    async def test_critical_risk_blocks_proceed(self, mock_services, mock_commit):
        """Critical risk should recommend not proceeding."""
        from server.agentic_tools import _handle_quick_safety_check
        from services.indexing_status import update_indexing_status, IndexingPhase

        update_indexing_status(IndexingPhase.INDEXING, 80.0)

        # Multiple reverts = critical
        mock_services["git"].get_file_commits = Mock(return_value=[
            mock_commit("abc1", "Revert: broke production", "Alice", 1),
            mock_commit("abc2", "Revert: caused data loss", "Alice", 2),
            mock_commit("abc3", "Revert: security issue", "Alice", 3),
            mock_commit("abc4", "Original", "Alice", 100),
        ])

        result = await _handle_quick_safety_check(
            {"file_path": "dangerous.py"},
            mock_services
        )

        # Should recommend not proceeding
        assert "CRITICAL" in result or "DO NOT" in result or "high" in result.lower()


# =============================================================================
# Integration Tests
# =============================================================================

class TestIntegration:
    """Integration tests for the graceful degradation workflow."""

    @pytest.mark.asyncio
    async def test_status_transitions_affect_tool_output(self):
        """Tool output should change as indexing progresses."""
        from services.indexing_status import (
            update_indexing_status, mark_indexing, mark_ready, IndexingPhase
        )
        from server.agentic_tools import _get_git_risk_verdict

        # Create mock git service
        mock_git = Mock()
        commit = Mock()
        commit.hexsha = "abc123"
        commit.message = "Add feature"
        commit.author = Mock()
        commit.author.name = "Alice"
        commit.committed_datetime = datetime.now(timezone.utc) - timedelta(days=30)
        mock_git.get_file_commits = Mock(return_value=[commit])

        # Test at different stages
        update_indexing_status(IndexingPhase.NOT_STARTED)
        result1 = await _get_git_risk_verdict("test.py", mock_git)

        mark_indexing(50.0, "Indexing...")
        result2 = await _get_git_risk_verdict("test.py", mock_git)

        mark_ready()
        result3 = await _get_git_risk_verdict("test.py", mock_git)

        # Git risk verdict should be consistent regardless of status
        assert result1["risk"] == result2["risk"] == result3["risk"]

    @pytest.mark.asyncio
    async def test_agent_workflow_during_indexing(self):
        """Simulate the full agent workflow during indexing."""
        from services.indexing_status import update_indexing_status, IndexingPhase

        # Set status to indexing
        update_indexing_status(IndexingPhase.INDEXING, 30.0, "Building graph...")

        # Create mock commit
        mock_git = Mock()
        commit = Mock()
        commit.hexsha = "abc123"
        commit.message = "Add auth feature"
        commit.author = Mock()
        commit.author.name = "Alice"
        commit.committed_datetime = datetime.now(timezone.utc) - timedelta(days=30)
        mock_git.get_file_commits = Mock(return_value=[commit])

        services = {
            "git": mock_git,
            "sentinel": None,  # Not available during indexing
            "temporal": None,
            "legend": None,
            "repo_path": "/test"
        }

        # Step 1: historepo_why_does_this_exist
        from server.agentic_tools import handle_agentic_tool

        result1 = await handle_agentic_tool(
            "historepo_why_does_this_exist",
            {"file_path": "auth.py"},
            services
        )
        assert len(result1) == 1
        assert "Quick Analysis" in result1[0].text

        # Step 2: Would normally call predict_change_impact
        # Step 3: historepo_quick_safety_check
        from server.agentic_tools import _handle_quick_safety_check

        result3 = await _handle_quick_safety_check(
            {"file_path": "auth.py"},
            services
        )
        assert "Verdict" in result3


# =============================================================================
# Edge Case Tests
# =============================================================================

class TestEdgeCases:
    """Tests for edge cases and error handling."""

    @pytest.mark.asyncio
    async def test_empty_file_path(self):
        """Should handle empty file path gracefully."""
        from server.agentic_tools import _get_git_risk_verdict

        mock_git = Mock()
        mock_git.get_file_commits = Mock(return_value=[])

        result = await _get_git_risk_verdict("", mock_git)

        assert result["risk"] == "unknown"

    @pytest.mark.asyncio
    async def test_unicode_in_commit_messages(self):
        """Should handle unicode in commit messages."""
        from server.agentic_tools import _get_git_risk_verdict

        mock_git = Mock()
        commit = Mock()
        commit.hexsha = "abc123"
        commit.message = "Revert: Fix bug with émojis 🎉"
        commit.author = Mock()
        commit.author.name = "José García"
        commit.committed_datetime = datetime.now(timezone.utc)
        mock_git.get_file_commits = Mock(return_value=[commit])

        result = await _get_git_risk_verdict("test.py", mock_git)

        # Should still detect revert
        assert result["revert_count"] == 1

    @pytest.mark.asyncio
    async def test_very_old_commits(self):
        """Should handle very old commits (10+ years)."""
        from server.agentic_tools import _get_git_risk_verdict

        mock_git = Mock()
        commit = Mock()
        commit.hexsha = "abc123"
        commit.message = "Initial commit"
        commit.author = Mock()
        commit.author.name = "Alice"
        commit.committed_datetime = datetime.now(timezone.utc) - timedelta(days=4000)
        mock_git.get_file_commits = Mock(return_value=[commit])

        result = await _get_git_risk_verdict("ancient.py", mock_git)

        # Should detect as legacy
        assert any("Legacy" in e for e in result["evidence"])

    @pytest.mark.asyncio
    async def test_rapid_status_changes(self):
        """Should handle rapid status changes correctly."""
        from services.indexing_status import (
            get_indexing_status, mark_indexing, mark_ready, IndexingPhase
        )

        # Rapid changes
        for i in range(10):
            mark_indexing(i * 10, f"Phase {i}")

        status = get_indexing_status()
        assert status.phase == IndexingPhase.INDEXING
        assert status.progress_percent == 90.0

        mark_ready()
        status = get_indexing_status()
        assert status.is_ready == True

    @pytest.mark.asyncio
    async def test_additional_references_with_missing_fields(self):
        """Should handle IDE refs with missing fields."""
        from server.temporal_tools import _handle_predict_change_impact
        from services.indexing_status import update_indexing_status, IndexingPhase

        update_indexing_status(IndexingPhase.INDEXING, 50.0)

        # Refs with missing fields
        ide_refs = [
            {"file": "test.py"},  # Missing line
            {"line": 42},  # Missing file
            {},  # Empty
            {"file": "valid.py", "line": 10},  # Valid
        ]

        mock_temporal = AsyncMock()
        mock_temporal._nx_dependency_graph = None
        mock_temporal._load_analysis_state = AsyncMock()

        result = await _handle_predict_change_impact(
            {
                "symbol_name": "TestSymbol",
                "additional_references": ide_refs
            },
            mock_temporal
        )

        # Should still work with partial data
        assert "Risk" in result

    @pytest.mark.asyncio
    async def test_concurrent_status_updates(self):
        """Should handle concurrent status updates."""
        import asyncio
        from services.indexing_status import mark_indexing, get_indexing_status

        async def update_status(progress):
            mark_indexing(progress, f"Progress {progress}")
            await asyncio.sleep(0.01)

        # Run concurrent updates
        await asyncio.gather(*[update_status(i * 10) for i in range(10)])

        # Status should be valid (last one wins)
        status = get_indexing_status()
        assert 0 <= status.progress_percent <= 100


# =============================================================================
# Regression Tests
# =============================================================================

class TestRegressions:
    """Tests to prevent regressions in existing functionality."""

    @pytest.mark.asyncio
    async def test_full_mode_still_works_when_ready(self):
        """Full mode should still work correctly when indexing is complete."""
        from services.indexing_status import mark_ready
        from server.agentic_tools import _get_git_risk_verdict

        mark_ready()

        # Git verdict should work the same
        mock_git = Mock()
        commit = Mock()
        commit.hexsha = "abc123"
        commit.message = "Add feature"
        commit.author = Mock()
        commit.author.name = "Alice"
        commit.committed_datetime = datetime.now(timezone.utc) - timedelta(days=30)
        mock_git.get_file_commits = Mock(return_value=[commit])

        result = await _get_git_risk_verdict("test.py", mock_git)

        assert result["risk"] == "low"
        assert result["commit_count"] == 1

    @pytest.mark.asyncio
    async def test_tool_still_returns_text_content(self):
        """Tools should still return proper TextContent objects."""
        from server.agentic_tools import handle_agentic_tool
        from services.indexing_status import update_indexing_status, IndexingPhase
        from mcp.types import TextContent

        update_indexing_status(IndexingPhase.INDEXING, 50.0)

        mock_git = Mock()
        commit = Mock()
        commit.hexsha = "abc123"
        commit.message = "Add feature"
        commit.author = Mock()
        commit.author.name = "Alice"
        commit.committed_datetime = datetime.now(timezone.utc) - timedelta(days=30)
        mock_git.get_file_commits = Mock(return_value=[commit])

        services = {
            "git": mock_git,
            "sentinel": None,
            "temporal": None,
            "legend": None,
            "repo_path": "/test"
        }

        result = await handle_agentic_tool(
            "historepo_why_does_this_exist",
            {"file_path": "test.py"},
            services
        )

        assert isinstance(result, list)
        assert len(result) == 1
        assert isinstance(result[0], TextContent)
        assert result[0].type == "text"
        assert isinstance(result[0].text, str)
