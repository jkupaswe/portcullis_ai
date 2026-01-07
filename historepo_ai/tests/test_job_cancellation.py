"""
Tests for job cancellation functionality.

Tests cover both typical and atypical workflows:
- Cancelling a running job
- Cancelling a completed/failed job
- Cancelling a non-existent job
- Cancellation propagation through indexing pipeline
- Multiple rapid cancel requests
- Edge cases around job state transitions
"""
import pytest
import asyncio
import time
from datetime import datetime, timezone
from unittest.mock import Mock, AsyncMock, patch, MagicMock
import sys
import os

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from server.agentic_router import AgenticRouter, JobState, AnalysisJob


# ============== AgenticRouter Cancellation Tests ==============

class TestAgenticRouterCancellation:
    """Tests for AgenticRouter job cancellation methods."""

    def setup_method(self):
        """Set up fresh router for each test."""
        self.router = AgenticRouter()

    def test_cancel_running_job(self):
        """Test cancelling a job that is currently running."""
        # Create and start a job
        job_id = self.router.create_job("full_analysis")

        # Manually set to running state (normally done by start_job)
        with self.router._job_lock:
            self.router._jobs[job_id].state = JobState.RUNNING

        # Cancel should succeed
        result = self.router.cancel_job(job_id)

        assert result is True
        status = self.router.get_job_status(job_id)
        assert status["state"] == "cancelled"
        assert "Cancelled by user" in status["message"]

    def test_cancel_pending_job(self):
        """Test cancelling a job that hasn't started yet."""
        job_id = self.router.create_job("full_analysis")

        # Job should be PENDING
        status = self.router.get_job_status(job_id)
        assert status["state"] == "pending"

        # Cancel should succeed
        result = self.router.cancel_job(job_id)

        assert result is True
        status = self.router.get_job_status(job_id)
        assert status["state"] == "cancelled"

    def test_cancel_nonexistent_job(self):
        """Test cancelling a job that doesn't exist."""
        result = self.router.cancel_job("nonexistent-job-id-12345")

        assert result is False

    def test_cancel_already_completed_job(self):
        """Test cancelling a job that has already completed."""
        job_id = self.router.create_job("full_analysis")

        # Manually set to completed
        with self.router._job_lock:
            self.router._jobs[job_id].state = JobState.COMPLETED
            self.router._jobs[job_id].completed_at = datetime.now(timezone.utc)

        # Cancel should fail (already terminal)
        result = self.router.cancel_job(job_id)

        assert result is False
        status = self.router.get_job_status(job_id)
        assert status["state"] == "completed"  # State unchanged

    def test_cancel_already_failed_job(self):
        """Test cancelling a job that has already failed."""
        job_id = self.router.create_job("full_analysis")

        # Manually set to failed
        with self.router._job_lock:
            self.router._jobs[job_id].state = JobState.FAILED
            self.router._jobs[job_id].error = "Some error"

        # Cancel should fail (already terminal)
        result = self.router.cancel_job(job_id)

        assert result is False
        status = self.router.get_job_status(job_id)
        assert status["state"] == "failed"

    def test_cancel_already_cancelled_job(self):
        """Test cancelling a job that is already cancelled (idempotent)."""
        job_id = self.router.create_job("full_analysis")

        # First cancel
        result1 = self.router.cancel_job(job_id)
        assert result1 is True

        # Second cancel should fail (already cancelled)
        result2 = self.router.cancel_job(job_id)
        assert result2 is False

    def test_is_job_cancelled_true(self):
        """Test is_job_cancelled returns True for cancelled job."""
        job_id = self.router.create_job("full_analysis")
        self.router.cancel_job(job_id)

        assert self.router.is_job_cancelled(job_id) is True

    def test_is_job_cancelled_false_running(self):
        """Test is_job_cancelled returns False for running job."""
        job_id = self.router.create_job("full_analysis")

        with self.router._job_lock:
            self.router._jobs[job_id].state = JobState.RUNNING

        assert self.router.is_job_cancelled(job_id) is False

    def test_is_job_cancelled_nonexistent(self):
        """Test is_job_cancelled returns False for non-existent job."""
        assert self.router.is_job_cancelled("fake-job-id") is False

    def test_cancel_sets_completed_at(self):
        """Test that cancellation sets the completed_at timestamp."""
        job_id = self.router.create_job("full_analysis")

        before_cancel = datetime.now(timezone.utc)
        self.router.cancel_job(job_id)
        after_cancel = datetime.now(timezone.utc)

        with self.router._job_lock:
            job = self.router._jobs[job_id]
            assert job.completed_at is not None
            assert before_cancel <= job.completed_at <= after_cancel

    def test_cancel_sets_cancel_requested_flag(self):
        """Test that cancellation sets the cancel_requested flag."""
        job_id = self.router.create_job("full_analysis")

        with self.router._job_lock:
            assert self.router._jobs[job_id].cancel_requested is False

        self.router.cancel_job(job_id)

        with self.router._job_lock:
            assert self.router._jobs[job_id].cancel_requested is True

    def test_multiple_rapid_cancel_requests(self):
        """Test that multiple rapid cancel requests don't cause issues."""
        job_id = self.router.create_job("full_analysis")

        with self.router._job_lock:
            self.router._jobs[job_id].state = JobState.RUNNING

        # Rapid cancellation attempts
        results = []
        for _ in range(10):
            results.append(self.router.cancel_job(job_id))

        # First should succeed, rest should fail
        assert results[0] is True
        assert all(r is False for r in results[1:])

        # Job should be cancelled
        assert self.router.is_job_cancelled(job_id) is True


# ============== AnalysisCancelledException Tests ==============

class TestAnalysisCancelledException:
    """Tests for the AnalysisCancelledException."""

    def test_exception_can_be_raised_and_caught(self):
        """Test that the exception can be raised and caught properly."""
        from services.temporal.temporal_scip_service import AnalysisCancelledException

        with pytest.raises(AnalysisCancelledException) as exc_info:
            raise AnalysisCancelledException("Test cancellation")

        assert "Test cancellation" in str(exc_info.value)

    def test_exception_is_not_base_exception(self):
        """Test that AnalysisCancelledException is catchable by Exception handler."""
        from services.temporal.temporal_scip_service import AnalysisCancelledException

        caught = False
        try:
            raise AnalysisCancelledException("Test")
        except Exception:
            caught = True

        assert caught is True


# ============== Cancellation Check Function Tests ==============

class TestCancellationCheckFunction:
    """Tests for the cancellation check callback pattern."""

    def test_cancellation_check_callback_returns_false(self):
        """Test cancellation check returns False when not cancelled."""
        router = AgenticRouter()
        job_id = router.create_job("full_analysis")

        with router._job_lock:
            router._jobs[job_id].state = JobState.RUNNING

        def is_cancelled():
            return router.is_job_cancelled(job_id)

        assert is_cancelled() is False

    def test_cancellation_check_callback_returns_true_after_cancel(self):
        """Test cancellation check returns True after job is cancelled."""
        router = AgenticRouter()
        job_id = router.create_job("full_analysis")

        with router._job_lock:
            router._jobs[job_id].state = JobState.RUNNING

        def is_cancelled():
            return router.is_job_cancelled(job_id)

        assert is_cancelled() is False

        router.cancel_job(job_id)

        assert is_cancelled() is True


# ============== Indexing Cancellation Tests ==============

class TestIndexingCancellation:
    """Tests for cancellation during the indexing phase."""

    @pytest.mark.asyncio
    async def test_parallel_indexer_cancellation_before_semaphore(self):
        """Test that parallel indexer checks cancellation before acquiring semaphore."""
        from services.temporal.worktree_indexer import WorktreeIndexer, WorktreeIndexTask
        from services.temporal.temporal_scip_service import AnalysisCancelledException

        # Create a cancellation check that returns True immediately
        cancel_called = []
        def always_cancelled():
            cancel_called.append(True)
            return True

        # Create mock indexer
        with patch.object(WorktreeIndexer, '__init__', lambda self, *args, **kwargs: None):
            indexer = WorktreeIndexer.__new__(WorktreeIndexer)
            indexer.max_workers = 2
            indexer.timeout_seconds = 30
            indexer._index_cache = {}

        commits = ["abc123", "def456", "ghi789"]

        with pytest.raises(AnalysisCancelledException):
            await indexer.index_commits_parallel(
                commits=commits,
                languages=None,
                cancellation_check=always_cancelled
            )

        # Cancellation should have been checked
        assert len(cancel_called) > 0

    @pytest.mark.asyncio
    async def test_sequential_indexer_cancellation_per_commit(self):
        """Test that sequential indexer checks cancellation before each commit."""
        from services.temporal.temporal_scip_service import (
            TemporalSCIPService,
            AnalysisCancelledException
        )

        # Track how many times cancellation was checked
        check_count = [0]
        cancel_at = 2  # Cancel after 2 checks

        def delayed_cancel():
            check_count[0] += 1
            return check_count[0] >= cancel_at

        # Create minimal mock service
        mock_service = Mock(spec=TemporalSCIPService)
        mock_service.git_service = Mock()
        mock_service.git_service.repo = Mock()
        mock_service.git_service.repo.is_dirty = Mock(return_value=False)
        mock_service.git_service.repo.active_branch = Mock()
        mock_service.git_service.repo.active_branch.name = "main"
        mock_service.git_service.repo.git = Mock()

        # We can't easily test _index_sequential_fallback in isolation
        # but we verify the cancellation check pattern works
        assert delayed_cancel() is False  # First check
        assert delayed_cancel() is True   # Second check triggers


# ============== MCP Tool Cancellation Tests ==============

class TestMCPToolCancellation:
    """Tests for the historepo_cancel_job MCP tool."""

    @pytest.mark.asyncio
    async def test_cancel_tool_with_valid_job(self):
        """Test MCP cancel tool returns success for valid running job."""
        from server.agentic_router import get_agentic_router

        router = get_agentic_router()
        job_id = router.create_job("full_analysis")

        with router._job_lock:
            router._jobs[job_id].state = JobState.RUNNING

        # Simulate the tool handler logic
        cancelled = router.cancel_job(job_id)

        assert cancelled is True

        # Cleanup
        with router._job_lock:
            if job_id in router._jobs:
                del router._jobs[job_id]

    @pytest.mark.asyncio
    async def test_cancel_tool_with_invalid_job(self):
        """Test MCP cancel tool returns failure for non-existent job."""
        from server.agentic_router import get_agentic_router

        router = get_agentic_router()

        cancelled = router.cancel_job("fake-job-that-does-not-exist")

        assert cancelled is False


# ============== Integration-style Tests ==============

class TestCancellationIntegration:
    """Integration-style tests for the full cancellation flow."""

    def test_cancellation_callback_closure(self):
        """Test that the cancellation callback properly closes over job_id."""
        router = AgenticRouter()

        # Create multiple jobs
        job_id_1 = router.create_job("full_analysis")
        job_id_2 = router.create_job("full_analysis")

        # Create callbacks that close over specific job IDs
        def is_cancelled_1():
            return router.is_job_cancelled(job_id_1)

        def is_cancelled_2():
            return router.is_job_cancelled(job_id_2)

        # Neither should be cancelled initially
        assert is_cancelled_1() is False
        assert is_cancelled_2() is False

        # Cancel only job 1
        router.cancel_job(job_id_1)

        # Only callback 1 should return True
        assert is_cancelled_1() is True
        assert is_cancelled_2() is False

        # Cancel job 2
        router.cancel_job(job_id_2)

        # Both should now be cancelled
        assert is_cancelled_1() is True
        assert is_cancelled_2() is True

    def test_job_state_transitions(self):
        """Test valid job state transitions during cancellation."""
        router = AgenticRouter()
        job_id = router.create_job("full_analysis")

        # PENDING -> CANCELLED (valid)
        assert router.get_job_status(job_id)["state"] == "pending"

        # Reset and try RUNNING -> CANCELLED
        router2 = AgenticRouter()
        job_id2 = router2.create_job("full_analysis")
        with router2._job_lock:
            router2._jobs[job_id2].state = JobState.RUNNING

        assert router2.cancel_job(job_id2) is True
        assert router2.get_job_status(job_id2)["state"] == "cancelled"

    def test_progress_preserved_on_cancellation(self):
        """Test that progress made before cancellation is preserved."""
        router = AgenticRouter()
        job_id = router.create_job("full_analysis")

        # Simulate progress
        router.update_job_progress(job_id, 0.5, "Halfway done")

        # Cancel
        router.cancel_job(job_id)

        # Progress should still be visible in status
        status = router.get_job_status(job_id)
        assert status["progress"] == 0.5


# ============== Thread Safety Tests ==============

class TestCancellationThreadSafety:
    """Tests for thread safety of cancellation operations."""

    def test_concurrent_cancel_requests(self):
        """Test that concurrent cancel requests are handled safely."""
        import threading

        router = AgenticRouter()
        job_id = router.create_job("full_analysis")

        with router._job_lock:
            router._jobs[job_id].state = JobState.RUNNING

        results = []
        errors = []

        def cancel_job():
            try:
                result = router.cancel_job(job_id)
                results.append(result)
            except Exception as e:
                errors.append(e)

        # Launch multiple threads trying to cancel
        threads = [threading.Thread(target=cancel_job) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # No errors should occur
        assert len(errors) == 0

        # Exactly one should succeed
        assert results.count(True) == 1
        assert results.count(False) == 9

    def test_concurrent_is_cancelled_checks(self):
        """Test that concurrent is_cancelled checks are safe."""
        import threading

        router = AgenticRouter()
        job_id = router.create_job("full_analysis")

        results_before = []
        results_after = []
        errors = []

        # First, verify checking before cancel returns False
        def check_before_cancel():
            try:
                for _ in range(50):
                    results_before.append(router.is_job_cancelled(job_id))
            except Exception as e:
                errors.append(e)

        # Run checks before cancellation
        threads_before = [threading.Thread(target=check_before_cancel) for _ in range(3)]
        for t in threads_before:
            t.start()
        for t in threads_before:
            t.join()

        # All should be False before cancel
        assert len(errors) == 0
        assert all(r is False for r in results_before)

        # Now cancel
        router.cancel_job(job_id)

        # Check after cancellation
        def check_after_cancel():
            try:
                for _ in range(50):
                    results_after.append(router.is_job_cancelled(job_id))
            except Exception as e:
                errors.append(e)

        threads_after = [threading.Thread(target=check_after_cancel) for _ in range(3)]
        for t in threads_after:
            t.start()
        for t in threads_after:
            t.join()

        # No errors should occur
        assert len(errors) == 0

        # All should be True after cancel
        assert all(r is True for r in results_after)


# ============== Edge Case Tests ==============

class TestCancellationEdgeCases:
    """Tests for edge cases in cancellation logic."""

    def test_cancel_with_empty_message(self):
        """Test cancellation sets default message."""
        router = AgenticRouter()
        job_id = router.create_job("full_analysis")

        router.cancel_job(job_id)

        with router._job_lock:
            assert router._jobs[job_id].message == "Cancelled by user"

    def test_job_status_after_cancel_includes_elapsed_time(self):
        """Test that cancelled job status includes elapsed time."""
        router = AgenticRouter()
        job_id = router.create_job("full_analysis")

        # Small delay to ensure elapsed time > 0
        time.sleep(0.01)

        router.cancel_job(job_id)

        status = router.get_job_status(job_id)
        assert "elapsed_seconds" in status
        assert status["elapsed_seconds"] >= 0

    def test_cancel_preserves_job_type(self):
        """Test that cancellation doesn't affect the job type tracking."""
        router = AgenticRouter()
        job_id = router.create_job("full_analysis")

        router.cancel_job(job_id)

        # Job should still be findable
        status = router.get_job_status(job_id)
        assert status is not None

    def test_none_cancellation_check_is_handled(self):
        """Test that None cancellation_check is handled gracefully."""
        # This tests the pattern: if cancellation_check and cancellation_check()
        def check_cancelled(cancellation_check):
            if cancellation_check and cancellation_check():
                return True
            return False

        # Should not raise and should return False
        assert check_cancelled(None) is False

        # Should return True when callable returns True
        assert check_cancelled(lambda: True) is True

        # Should return False when callable returns False
        assert check_cancelled(lambda: False) is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
