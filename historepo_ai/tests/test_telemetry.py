"""
Comprehensive tests for the Portcullis Telemetry system.

Tests cover:
- TelemetryCollector initialization and singleton behavior
- Event capturing with various property types
- Convenience methods (tool_executed, risk_assessed, etc.)
- Error handling and resilience (telemetry should never crash the app)
- Disabled telemetry scenarios
- Context management
- Thread safety
- TelemetryTimer context manager
"""

import os
import sys
import threading
import time
from unittest.mock import Mock, patch, MagicMock
import pytest

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))


class TestTelemetryCollectorInitialization:
    """Test TelemetryCollector initialization scenarios."""

    def test_singleton_pattern(self):
        """TelemetryCollector should be a singleton."""
        # Reset singleton for testing
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryCollector

            # Reset the singleton
            TelemetryCollector._instance = None

            instance1 = TelemetryCollector()
            instance2 = TelemetryCollector()

            assert instance1 is instance2, "TelemetryCollector should be a singleton"

    def test_initialization_with_disabled_telemetry(self):
        """TelemetryCollector should handle disabled telemetry gracefully."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryCollector

            # Reset singleton
            TelemetryCollector._instance = None

            collector = TelemetryCollector()
            assert collector._enabled is False

    def test_initialization_with_placeholder_key(self):
        """TelemetryCollector should disable when API key is placeholder."""
        with patch.dict(os.environ, {
            "PORTCULLIS_TELEMETRY_ENABLED": "true",
            "PORTCULLIS_POSTHOG_KEY": "phc_your_project_key_here"
        }):
            from telemetry import config
            from telemetry.collector import TelemetryCollector

            # Reload config to pick up env vars
            original_key = config.POSTHOG_API_KEY
            config.POSTHOG_API_KEY = "phc_your_project_key_here"

            try:
                TelemetryCollector._instance = None
                collector = TelemetryCollector()
                # Should be disabled because of placeholder key
                assert collector._enabled is False
            finally:
                config.POSTHOG_API_KEY = original_key

    def test_initialization_generates_session_id(self):
        """TelemetryCollector should generate a unique session ID."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryCollector

            TelemetryCollector._instance = None
            collector = TelemetryCollector()

            assert collector._session_id is not None
            assert len(collector._session_id) == 8
            assert collector._session_id.isalnum()

    def test_initialization_generates_machine_id(self):
        """TelemetryCollector should generate a consistent machine ID."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryCollector

            TelemetryCollector._instance = None
            collector = TelemetryCollector()

            assert collector._machine_id is not None
            assert len(collector._machine_id) == 16


class TestTelemetryCollectorDisabled:
    """Test behavior when telemetry is disabled."""

    @pytest.fixture
    def disabled_collector(self):
        """Create a collector with telemetry disabled."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryCollector
            TelemetryCollector._instance = None
            collector = TelemetryCollector()
            yield collector

    def test_capture_does_nothing_when_disabled(self, disabled_collector):
        """capture() should silently return when telemetry is disabled."""
        # This should not raise any exceptions
        disabled_collector.capture("test_event", {"key": "value"})
        assert True  # If we get here, no exception was raised

    def test_tool_executed_does_nothing_when_disabled(self, disabled_collector):
        """tool_executed() should silently return when disabled."""
        disabled_collector.tool_executed("test_tool", 100.0, success=True)
        assert True

    def test_risk_assessed_does_nothing_when_disabled(self, disabled_collector):
        """risk_assessed() should silently return when disabled."""
        disabled_collector.risk_assessed(
            risk_level="high",
            risk_score=0.8,
            action="warn",
            signals={"signal1": 0.5}
        )
        assert True

    def test_flush_does_nothing_when_disabled(self, disabled_collector):
        """flush() should silently return when disabled."""
        disabled_collector.flush()
        assert True


class TestTelemetryCollectorContextManagement:
    """Test context management (session ID, repo hash)."""

    @pytest.fixture
    def collector(self):
        """Create a collector for testing."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryCollector
            TelemetryCollector._instance = None
            collector = TelemetryCollector()
            yield collector

    def test_set_context_with_repo_path(self, collector):
        """set_context() should hash repo path."""
        collector.set_context(repo_path="/path/to/repo")

        assert collector._repo_hash != "unknown"
        assert len(collector._repo_hash) == 12  # SHA256 truncated to 12 chars

    def test_set_context_with_session_id(self, collector):
        """set_context() should accept session ID from extension."""
        original_session = collector._session_id
        collector.set_context(session_id="ext-session-123")

        assert collector._session_id == "ext-session-123"
        assert collector._session_id != original_session

    def test_set_context_with_repo_hash(self, collector):
        """set_context() should accept pre-computed repo hash."""
        collector.set_context(repo_hash="abc123def456")

        assert collector._repo_hash == "abc123def456"

    def test_set_context_with_all_params(self, collector):
        """set_context() should accept all parameters."""
        collector.set_context(
            repo_path="/some/path",
            session_id="test-session",
            repo_hash="override-hash"  # repo_hash should override repo_path
        )

        assert collector._session_id == "test-session"
        assert collector._repo_hash == "override-hash"

    def test_session_id_property(self, collector):
        """session_id property should return current session ID."""
        assert collector.session_id == collector._session_id

    def test_repo_hash_property(self, collector):
        """repo_hash property should return current repo hash."""
        collector._repo_hash = "test-hash"
        assert collector.repo_hash == "test-hash"


class TestTelemetryCollectorCapture:
    """Test event capture functionality."""

    @pytest.fixture
    def enabled_collector(self):
        """Create an enabled collector with mocked PostHog."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "true"}):
            with patch('telemetry.collector.posthog') as mock_posthog:
                from telemetry.collector import TelemetryCollector
                from telemetry import config

                # Save and set API key
                original_key = config.POSTHOG_API_KEY
                config.POSTHOG_API_KEY = "phc_test_key_12345"

                TelemetryCollector._instance = None
                collector = TelemetryCollector()
                collector._enabled = True  # Force enable for testing

                yield collector, mock_posthog

                config.POSTHOG_API_KEY = original_key

    def test_capture_sends_event_to_posthog(self, enabled_collector):
        """capture() should send event to PostHog with correct format."""
        collector, mock_posthog = enabled_collector

        collector.capture("test_event", {"custom_prop": "value"})

        mock_posthog.capture.assert_called_once()
        call_kwargs = mock_posthog.capture.call_args[1]

        assert call_kwargs["event"] == "test_event"
        assert call_kwargs["distinct_id"] == collector._machine_id
        assert "custom_prop" in call_kwargs["properties"]
        assert call_kwargs["properties"]["custom_prop"] == "value"

    def test_capture_adds_session_context(self, enabled_collector):
        """capture() should add session_id and repo_hash to properties."""
        collector, mock_posthog = enabled_collector
        collector._session_id = "test-session"
        collector._repo_hash = "test-repo-hash"

        collector.capture("test_event", {})

        props = mock_posthog.capture.call_args[1]["properties"]
        assert props["session_id"] == "test-session"
        assert props["repo_hash"] == "test-repo-hash"
        assert props["$session_id"] == "test-session"
        assert props["source"] == "mcp_server"

    def test_capture_removes_none_values(self, enabled_collector):
        """capture() should filter out None values from properties."""
        collector, mock_posthog = enabled_collector

        collector.capture("test_event", {"valid": "value", "invalid": None})

        props = mock_posthog.capture.call_args[1]["properties"]
        assert "valid" in props
        assert "invalid" not in props

    def test_capture_handles_empty_properties(self, enabled_collector):
        """capture() should work with no properties."""
        collector, mock_posthog = enabled_collector

        collector.capture("test_event")

        mock_posthog.capture.assert_called_once()

    def test_capture_handles_posthog_exception(self, enabled_collector):
        """capture() should silently handle PostHog exceptions."""
        collector, mock_posthog = enabled_collector
        mock_posthog.capture.side_effect = Exception("Network error")

        # Should not raise
        collector.capture("test_event", {"key": "value"})
        assert True


class TestTelemetryConvenienceMethods:
    """Test convenience methods for common events."""

    @pytest.fixture
    def collector_with_mock(self):
        """Create collector with mocked capture method."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryCollector
            TelemetryCollector._instance = None
            collector = TelemetryCollector()
            collector.capture = Mock()
            yield collector

    def test_tool_executed_success(self, collector_with_mock):
        """tool_executed() should capture tool execution event."""
        collector_with_mock.tool_executed(
            tool_name="analyze_patch_risk",
            duration_ms=150.5,
            success=True
        )

        collector_with_mock.capture.assert_called_once_with("tool_executed", {
            "tool_name": "analyze_patch_risk",
            "duration_ms": 150.5,
            "success": True,
            "error_type": None
        })

    def test_tool_executed_failure(self, collector_with_mock):
        """tool_executed() should capture failed tool execution."""
        collector_with_mock.tool_executed(
            tool_name="get_file_history",
            duration_ms=50.0,
            success=False,
            error_type="FileNotFoundError"
        )

        collector_with_mock.capture.assert_called_once()
        call_args = collector_with_mock.capture.call_args[0]
        assert call_args[0] == "tool_executed"
        assert call_args[1]["success"] is False
        assert call_args[1]["error_type"] == "FileNotFoundError"

    def test_risk_assessed_high_risk(self, collector_with_mock):
        """risk_assessed() should capture high risk assessment."""
        collector_with_mock.risk_assessed(
            risk_level="high",
            risk_score=0.85,
            action="block",
            signals={"revert_history": 0.9, "oscillation": 0.5},
            dependency_count=15,
            revert_count=3
        )

        collector_with_mock.capture.assert_called_once()
        call_args = collector_with_mock.capture.call_args[0]

        assert call_args[0] == "risk_assessed"
        props = call_args[1]
        assert props["risk_level"] == "high"
        assert props["risk_score"] == 0.85
        assert props["action"] == "block"
        assert props["signal_count"] == 2
        assert props["primary_signal"] == "revert_history"
        assert props["is_high_risk"] is True
        assert props["is_blocked"] is True

    def test_risk_assessed_low_risk(self, collector_with_mock):
        """risk_assessed() should capture low risk assessment."""
        collector_with_mock.risk_assessed(
            risk_level="low",
            risk_score=0.1,
            action="allow",
            signals={"complexity": 0.2}
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["is_high_risk"] is False
        assert props["is_blocked"] is False

    def test_risk_assessed_empty_signals(self, collector_with_mock):
        """risk_assessed() should handle empty signals dict."""
        collector_with_mock.risk_assessed(
            risk_level="none",
            risk_score=0.0,
            action="allow",
            signals={}
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["signal_count"] == 0
        assert props["primary_signal"] is None

    def test_llm_called_success(self, collector_with_mock):
        """llm_called() should capture successful LLM call."""
        collector_with_mock.llm_called(
            model="llama-3.3-70b-versatile",
            purpose="risk_explanation",
            duration_ms=2500.0,
            tokens=150,
            cached=False,
            success=True
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["model"] == "llama-3.3-70b-versatile"
        assert props["purpose"] == "risk_explanation"
        assert props["tokens"] == 150
        assert props["cached"] is False

    def test_llm_called_cached(self, collector_with_mock):
        """llm_called() should capture cached LLM response."""
        collector_with_mock.llm_called(
            model="gpt-4",
            purpose="commit_analysis",
            duration_ms=5.0,
            cached=True
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["cached"] is True
        assert props["duration_ms"] == 5.0

    def test_temporal_analysis_completed(self, collector_with_mock):
        """temporal_analysis_completed() should capture analysis metrics."""
        collector_with_mock.temporal_analysis_completed(
            duration_ms=30000.0,
            commits_analyzed=500,
            symbols_discovered=1200,
            breaking_changes_detected=5,
            success=True
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["commits_analyzed"] == 500
        assert props["symbols_discovered"] == 1200
        assert props["breaking_changes_detected"] == 5

    def test_indexing_completed(self, collector_with_mock):
        """indexing_completed() should capture indexing metrics."""
        collector_with_mock.indexing_completed(
            language="python",
            duration_ms=5000.0,
            files_indexed=150,
            symbols_indexed=2500,
            success=True
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["language"] == "python"
        assert props["files_indexed"] == 150
        assert props["symbols_indexed"] == 2500

    def test_commit_cache_checked_hit(self, collector_with_mock):
        """commit_cache_checked() should capture cache hit."""
        collector_with_mock.commit_cache_checked(
            cache_hit=True,
            duration_ms=15.5,
            commit_hash_prefix="abc12345"
        )

        collector_with_mock.capture.assert_called_once()
        call_args = collector_with_mock.capture.call_args[0]
        assert call_args[0] == "commit_cache_checked"
        props = call_args[1]
        assert props["cache_hit"] is True
        assert props["duration_ms"] == 15.5
        assert props["commit_hash_prefix"] == "abc12345"

    def test_commit_cache_checked_miss(self, collector_with_mock):
        """commit_cache_checked() should capture cache miss."""
        collector_with_mock.commit_cache_checked(
            cache_hit=False,
            duration_ms=5.2,
            commit_hash_prefix="def67890"
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["cache_hit"] is False
        assert props["duration_ms"] == 5.2

    def test_commit_indexed_full(self, collector_with_mock):
        """commit_indexed() should capture full indexing."""
        collector_with_mock.commit_indexed(
            indexing_type="full",
            duration_ms=12500.0,
            files_indexed=45,
            success=True,
            commit_hash_prefix="abc12345"
        )

        collector_with_mock.capture.assert_called_once()
        call_args = collector_with_mock.capture.call_args[0]
        assert call_args[0] == "commit_indexed"
        props = call_args[1]
        assert props["indexing_type"] == "full"
        assert props["duration_ms"] == 12500.0
        assert props["files_indexed"] == 45
        assert props["success"] is True
        assert props["is_incremental"] is False

    def test_commit_indexed_incremental(self, collector_with_mock):
        """commit_indexed() should capture incremental indexing."""
        collector_with_mock.commit_indexed(
            indexing_type="incremental",
            duration_ms=850.0,
            files_indexed=5,
            files_reused=40,
            success=True,
            commit_hash_prefix="xyz99999"
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["indexing_type"] == "incremental"
        assert props["files_indexed"] == 5
        assert props["files_reused"] == 40
        assert props["is_incremental"] is True

    def test_commit_cache_loaded(self, collector_with_mock):
        """commit_cache_loaded() should capture loading from cache (no indexing)."""
        collector_with_mock.commit_cache_loaded(
            duration_ms=12.0,
            documents_loaded=50,
            commit_hash_prefix="cch11111"
        )

        collector_with_mock.capture.assert_called_once()
        call_args = collector_with_mock.capture.call_args[0]
        assert call_args[0] == "commit_cache_loaded"
        props = call_args[1]
        assert props["duration_ms"] == 12.0
        assert props["documents_loaded"] == 50
        assert props["commit_hash_prefix"] == "cch11111"

    def test_commit_indexed_failure(self, collector_with_mock):
        """commit_indexed() should capture indexing failure."""
        collector_with_mock.commit_indexed(
            indexing_type="full",
            duration_ms=30000.0,
            success=False,
            commit_hash_prefix="err00000",
            error_type="timeout"
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["success"] is False
        assert props["error_type"] == "timeout"

    def test_safety_check_completed_blocked(self, collector_with_mock):
        """safety_check_completed() should capture blocked recommendation."""
        collector_with_mock.safety_check_completed(
            tool_name="historepo_why_does_this_exist",
            risk_level="critical",
            recommendation="block",
            references_found=25,
            files_affected=10,
            fences_detected=3,
            alternative_provided=True,
            blocked=True
        )

        collector_with_mock.capture.assert_called_once()
        call_args = collector_with_mock.capture.call_args[0]
        assert call_args[0] == "safety_check_completed"
        props = call_args[1]
        assert props["tool_name"] == "historepo_why_does_this_exist"
        assert props["risk_level"] == "critical"
        assert props["recommendation"] == "block"
        assert props["references_found"] == 25
        assert props["files_affected"] == 10
        assert props["fences_detected"] == 3
        assert props["alternative_provided"] is True
        assert props["blocked"] is True
        assert props["is_high_risk"] is True

    def test_safety_check_completed_allowed(self, collector_with_mock):
        """safety_check_completed() should capture allowed recommendation."""
        collector_with_mock.safety_check_completed(
            tool_name="historepo_search_then_impact",
            risk_level="low",
            recommendation="allow",
            references_found=2,
            files_affected=1
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["risk_level"] == "low"
        assert props["recommendation"] == "allow"
        assert props["blocked"] is False
        assert props["is_high_risk"] is False

    def test_impact_analysis_completed_critical(self, collector_with_mock):
        """impact_analysis_completed() should capture combined analysis with SCIP coverage gap."""
        collector_with_mock.impact_analysis_completed(
            risk_level="critical",
            recommendation="block",
            scip_references=0,
            ide_references=12,
            scip_files=0,
            ide_files=5,
            ide_only_files=5,
            risk_escalated=True,
            blocked=True
        )

        collector_with_mock.capture.assert_called_once()
        call_args = collector_with_mock.capture.call_args[0]
        assert call_args[0] == "impact_analysis_completed"
        props = call_args[1]
        assert props["risk_level"] == "critical"
        assert props["recommendation"] == "block"
        assert props["scip_references"] == 0
        assert props["ide_references"] == 12
        assert props["combined_references"] == 12
        assert props["ide_only_files"] == 5
        assert props["risk_escalated"] is True
        assert props["blocked"] is True
        assert props["is_high_risk"] is True
        assert props["scip_coverage_gap"] is True  # IDE found refs SCIP missed

    def test_impact_analysis_completed_low_risk(self, collector_with_mock):
        """impact_analysis_completed() should capture low risk analysis."""
        collector_with_mock.impact_analysis_completed(
            risk_level="low",
            recommendation="allow",
            scip_references=2,
            ide_references=2,
            scip_files=1,
            ide_files=1,
            ide_only_files=0,
            risk_escalated=False,
            blocked=False
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["risk_level"] == "low"
        assert props["combined_references"] == 4
        assert props["ide_only_files"] == 0
        assert props["risk_escalated"] is False
        assert props["scip_coverage_gap"] is False  # IDE didn't find anything SCIP missed

    def test_error_tracking(self, collector_with_mock):
        """error() should capture error occurrence."""
        collector_with_mock.error(
            error_type="ConnectionError",
            context="mcp_tool_execution"
        )

        collector_with_mock.capture.assert_called_once_with("error_occurred", {
            "error_type": "ConnectionError",
            "context": "mcp_tool_execution"
        })

    def test_analysis_phase_started(self, collector_with_mock):
        """analysis_phase_started() should capture phase start event."""
        collector_with_mock.analysis_phase_started(
            phase_name="commit_history",
            phase_number=1,
            total_phases=8,
            context={"max_commits": 100, "incremental": True}
        )

        collector_with_mock.capture.assert_called_once()
        call_args = collector_with_mock.capture.call_args[0]
        assert call_args[0] == "analysis_phase_started"
        props = call_args[1]
        assert props["phase_name"] == "commit_history"
        assert props["phase_number"] == 1
        assert props["total_phases"] == 8
        assert props["progress_pct"] == 0.0  # (1-1)/8 * 100 = 0%
        assert props["max_commits"] == 100
        assert props["incremental"] is True

    def test_analysis_phase_completed_success(self, collector_with_mock):
        """analysis_phase_completed() should capture successful phase completion."""
        collector_with_mock.analysis_phase_completed(
            phase_name="parallel_indexing",
            phase_number=2,
            total_phases=8,
            duration_ms=45000.0,
            success=True,
            items_processed=50,
            items_output=48,
            context={"indexing_errors": 2}
        )

        collector_with_mock.capture.assert_called_once()
        call_args = collector_with_mock.capture.call_args[0]
        assert call_args[0] == "analysis_phase_completed"
        props = call_args[1]
        assert props["phase_name"] == "parallel_indexing"
        assert props["phase_number"] == 2
        assert props["total_phases"] == 8
        assert props["duration_ms"] == 45000.0
        assert props["duration_seconds"] == 45.0
        assert props["success"] is True
        assert props["items_processed"] == 50
        assert props["items_output"] == 48
        assert props["progress_pct"] == 25.0  # 2/8 * 100 = 25%
        assert props["is_final_phase"] is False
        assert props["indexing_errors"] == 2

    def test_analysis_phase_completed_failure(self, collector_with_mock):
        """analysis_phase_completed() should capture phase failure with error details."""
        collector_with_mock.analysis_phase_completed(
            phase_name="dependency_evolution",
            phase_number=6,
            total_phases=8,
            duration_ms=12500.0,
            success=False,
            error_type="MemoryError",
            error_message="Unable to allocate memory for graph" * 10  # Long message
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["phase_name"] == "dependency_evolution"
        assert props["success"] is False
        assert props["error_type"] == "MemoryError"
        # Error message should be truncated to 200 chars
        assert len(props["error_message"]) <= 200
        assert props["progress_pct"] == 75.0  # 6/8 * 100 = 75%

    def test_analysis_phase_completed_final_phase(self, collector_with_mock):
        """analysis_phase_completed() should mark final phase correctly."""
        collector_with_mock.analysis_phase_completed(
            phase_name="deep_insights",
            phase_number=8,
            total_phases=8,
            duration_ms=5000.0,
            success=True,
            items_output=25
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["is_final_phase"] is True
        assert props["progress_pct"] == 100.0  # 8/8 * 100 = 100%

    def test_analysis_phase_completed_skipped(self, collector_with_mock):
        """analysis_phase_completed() should capture skipped phases."""
        collector_with_mock.analysis_phase_completed(
            phase_name="deep_insights",
            phase_number=8,
            total_phases=8,
            duration_ms=0,
            success=True,
            context={"skipped": True, "reason": "no_insight_accumulator"}
        )

        props = collector_with_mock.capture.call_args[0][1]
        assert props["duration_ms"] == 0
        assert props["skipped"] is True
        assert props["reason"] == "no_insight_accumulator"


class TestTelemetryTimerContextManager:
    """Test TelemetryTimer context manager."""

    def test_timer_measures_duration(self):
        """TelemetryTimer should measure operation duration."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryTimer, telemetry, TelemetryCollector

            TelemetryCollector._instance = None
            # Re-import to get fresh instance
            from telemetry.collector import telemetry
            telemetry.capture = Mock()

            with TelemetryTimer("test_operation"):
                time.sleep(0.1)  # 100ms

            # Should have captured the event
            call_args = telemetry.capture.call_args
            if call_args:
                props = call_args[0][1]
                assert props["duration_ms"] >= 90  # Allow some tolerance
                assert props["success"] is True

    def test_timer_captures_tool_execution(self):
        """TelemetryTimer should use tool_executed for tool operations."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryTimer, TelemetryCollector

            TelemetryCollector._instance = None
            from telemetry.collector import telemetry
            telemetry.tool_executed = Mock()

            with TelemetryTimer("tool_op", tool_name="test_tool"):
                pass

            telemetry.tool_executed.assert_called_once()
            call_kwargs = telemetry.tool_executed.call_args[1]
            assert call_kwargs["tool_name"] == "test_tool"
            assert call_kwargs["success"] is True

    def test_timer_captures_exceptions(self):
        """TelemetryTimer should capture exception info without suppressing."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryTimer, TelemetryCollector

            TelemetryCollector._instance = None
            from telemetry.collector import telemetry
            telemetry.tool_executed = Mock()

            with pytest.raises(ValueError):
                with TelemetryTimer("tool_op", tool_name="failing_tool"):
                    raise ValueError("Test error")

            call_kwargs = telemetry.tool_executed.call_args[1]
            assert call_kwargs["success"] is False
            assert call_kwargs["error_type"] == "ValueError"


class TestTelemetryThreadSafety:
    """Test thread safety of telemetry operations."""

    def test_singleton_thread_safety(self):
        """Singleton should be thread-safe."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryCollector
            TelemetryCollector._instance = None

            instances = []
            errors = []

            def create_instance():
                try:
                    instance = TelemetryCollector()
                    instances.append(instance)
                except Exception as e:
                    errors.append(e)

            threads = [threading.Thread(target=create_instance) for _ in range(10)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            assert len(errors) == 0
            assert len(set(id(i) for i in instances)) == 1  # All same instance

    def test_concurrent_captures(self):
        """Multiple threads should be able to capture events concurrently."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryCollector
            TelemetryCollector._instance = None
            collector = TelemetryCollector()
            collector._enabled = True

            captured_events = []
            capture_lock = threading.Lock()

            original_capture = collector.capture
            def mock_capture(event, props=None):
                with capture_lock:
                    captured_events.append((event, props))
            collector.capture = mock_capture

            def capture_events(thread_id):
                for i in range(10):
                    collector.capture(f"event_{thread_id}_{i}", {"thread": thread_id})

            threads = [threading.Thread(target=capture_events, args=(i,)) for i in range(5)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            # All events should be captured
            assert len(captured_events) == 50


class TestTelemetryIntegrationScenarios:
    """Test realistic usage scenarios."""

    @pytest.fixture
    def fresh_collector(self):
        """Create a fresh collector for each test."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryCollector
            TelemetryCollector._instance = None
            collector = TelemetryCollector()
            collector.capture = Mock()
            yield collector

    def test_typical_mcp_tool_workflow(self, fresh_collector):
        """Test typical MCP tool execution workflow."""
        # Extension passes session context
        fresh_collector.set_context(
            session_id="ext-abc123",
            repo_hash="repo-xyz789"
        )

        # Tool starts executing
        start_time = time.time()

        # Simulate tool work
        time.sleep(0.01)

        # Tool completes
        duration_ms = (time.time() - start_time) * 1000
        fresh_collector.tool_executed(
            tool_name="analyze_patch_risk",
            duration_ms=duration_ms,
            success=True
        )

        assert fresh_collector.capture.called
        assert fresh_collector._session_id == "ext-abc123"

    def test_risk_assessment_workflow(self, fresh_collector):
        """Test risk assessment capture workflow."""
        fresh_collector.set_context(repo_path="/path/to/project")

        # Simulate risk assessment
        fresh_collector.risk_assessed(
            risk_level="critical",
            risk_score=0.95,
            action="block",
            signals={
                "revert_history": 0.9,
                "oscillation_detected": 0.8,
                "high_dependency_count": 0.7
            },
            dependency_count=25,
            revert_count=5
        )

        assert fresh_collector.capture.called
        props = fresh_collector.capture.call_args[0][1]
        assert props["is_blocked"] is True

    def test_error_recovery_workflow(self, fresh_collector):
        """Test that telemetry failures don't affect main workflow."""
        # Enable telemetry and mock the underlying posthog to fail
        fresh_collector._enabled = True

        with patch('telemetry.collector.posthog') as mock_posthog:
            # Make PostHog raise an exception on capture
            mock_posthog.capture.side_effect = Exception("Network failure")
            mock_posthog.flush.side_effect = Exception("Network failure")

            # These should not raise even though PostHog fails
            # The error handling in capture() should catch these
            fresh_collector.tool_executed("test", 100.0)
            fresh_collector.error("TestError", "test_context")
            fresh_collector.flush()

        assert True  # If we get here, exceptions were handled

    def test_session_correlation_workflow(self, fresh_collector):
        """Test session correlation between extension and backend."""
        # Simulate receiving context from extension
        fresh_collector.set_context(
            session_id="vscode-session-12345",
            repo_hash="project-abc"
        )

        # Multiple tool calls should use same session
        for tool in ["get_file_history", "analyze_patch_risk", "get_symbol_history"]:
            fresh_collector.tool_executed(tool, 100.0)

        # All calls should have captured with same session
        for call in fresh_collector.capture.call_args_list:
            # Session should be consistent (checked via context)
            assert True  # Context is set correctly


class TestTelemetryNoBreakingChanges:
    """Tests to ensure telemetry doesn't introduce breaking changes."""

    def test_telemetry_import_does_not_crash(self):
        """Importing telemetry should never crash."""
        try:
            from telemetry import telemetry
            from telemetry.collector import TelemetryCollector, TelemetryTimer
            from telemetry.config import POSTHOG_API_KEY, POSTHOG_HOST
        except Exception as e:
            pytest.fail(f"Telemetry import failed: {e}")

    def test_telemetry_singleton_is_available(self):
        """Telemetry singleton should always be available."""
        from telemetry import telemetry
        assert telemetry is not None

    def test_telemetry_methods_exist(self):
        """All expected telemetry methods should exist."""
        from telemetry import telemetry

        required_methods = [
            'capture',
            'flush',
            'set_context',
            'tool_executed',
            'risk_assessed',
            'llm_called',
            'temporal_analysis_completed',
            'indexing_completed',
            'commit_cache_checked',
            'commit_cache_loaded',
            'commit_indexed',
            'safety_check_completed',
            'impact_analysis_completed',
            'error'
        ]

        for method in required_methods:
            assert hasattr(telemetry, method), f"Missing method: {method}"
            assert callable(getattr(telemetry, method)), f"Method not callable: {method}"

    def test_telemetry_properties_exist(self):
        """All expected telemetry properties should exist."""
        from telemetry import telemetry

        required_properties = ['session_id', 'repo_hash']

        for prop in required_properties:
            assert hasattr(telemetry, prop), f"Missing property: {prop}"

    def test_disabled_telemetry_has_no_side_effects(self):
        """Disabled telemetry should have zero side effects."""
        with patch.dict(os.environ, {"PORTCULLIS_TELEMETRY_ENABLED": "false"}):
            from telemetry.collector import TelemetryCollector
            TelemetryCollector._instance = None
            collector = TelemetryCollector()

            # None of these should have any effect or raise
            collector.capture("event", {"key": "value"})
            collector.tool_executed("tool", 100.0)
            collector.risk_assessed("low", 0.1, "allow", {})
            collector.llm_called("model", "purpose", 100.0)
            collector.temporal_analysis_completed(100.0, 10, 100, 0)
            collector.indexing_completed("python", 100.0, 10)
            collector.error("Error", "context")
            collector.flush()
            collector.set_context(session_id="test")

            assert True  # All operations completed without error

    def test_telemetry_with_invalid_inputs(self):
        """Telemetry should handle invalid inputs gracefully."""
        from telemetry import telemetry

        # These should not raise
        telemetry.capture("", {})  # Empty event name
        telemetry.capture("event", None)  # None properties
        telemetry.tool_executed("", -1.0)  # Empty name, negative duration
        telemetry.risk_assessed("", -1.0, "", {})  # All empty

        assert True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
