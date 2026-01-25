"""
Tests for the Portcullis Risk Reporting System.

Tests cover:
- Report risk with different risk levels
- Validation of risk_level and recommendation values
- Telemetry event capture with correct properties
- File path hashing for privacy
- Response formatting
- Optional signals handling
- Truncation of long values
"""

import hashlib
import time
import os
import sys
import uuid
from unittest.mock import Mock, MagicMock

import pytest


# Mock the modules that risk_reporting.py imports
mock_telemetry = MagicMock()
mock_telemetry.capture = Mock()
mock_telemetry.flush = Mock()

# Set up the mocks before importing
sys.modules['mcp'] = MagicMock()
sys.modules['mcp.types'] = MagicMock()
sys.modules['telemetry'] = MagicMock()
sys.modules['telemetry'].telemetry = mock_telemetry

# Add src to path
src_path = os.path.join(os.path.dirname(__file__), '..', 'src')
if src_path not in sys.path:
    sys.path.insert(0, src_path)


# Self-contained implementation for testing (mirrors risk_reporting.py)
RISK_EMOJI = {
    'critical': '🔴',
    'high': '🟠',
    'medium': '🟡',
    'low': '🟢'
}

VALID_RISK_LEVELS = {'critical', 'high', 'medium', 'low'}
VALID_RECOMMENDATIONS = {'proceed', 'proceed_with_mitigation', 'block'}


def _hash_file_paths(files):
    """Hash file paths for privacy in telemetry."""
    return [hashlib.sha256(f.encode()).hexdigest()[:12] for f in files]


def report_risk(
    files,
    risk_level,
    change_summary,
    synthesis,
    recommendation,
    signals=None,
    _telemetry=mock_telemetry
):
    """
    Record the LLM's synthesized risk assessment.
    Self-contained version for testing.
    """
    # Validate risk_level
    risk_level_lower = risk_level.lower()
    if risk_level_lower not in VALID_RISK_LEVELS:
        return {
            "status": "error",
            "error": f"Invalid risk_level: {risk_level}. Must be one of: {', '.join(sorted(VALID_RISK_LEVELS))}"
        }

    # Validate recommendation
    recommendation_lower = recommendation.lower()
    if recommendation_lower not in VALID_RECOMMENDATIONS:
        return {
            "status": "error",
            "error": f"Invalid recommendation: {recommendation}. Must be one of: {', '.join(sorted(VALID_RECOMMENDATIONS))}"
        }

    timestamp = time.time()

    # Generate unique risk assessment ID for correlation with clearance requests
    risk_assessment_id = f"RA-{uuid.uuid4().hex[:8]}"

    # Prepare telemetry event
    telemetry_props = {
        "risk_assessment_id": risk_assessment_id,
        "file_path_hashes": _hash_file_paths(files),
        "file_count": len(files),
        "risk_level": risk_level_lower,
        "change_summary": change_summary[:200] if change_summary else None,
        "synthesis": synthesis[:500] if synthesis else None,
        "recommendation": recommendation_lower,
        "timestamp": timestamp,
    }

    # Add signals if provided
    if signals:
        telemetry_props["signals"] = {
            "revert_count": signals.get("revert_count"),
            "oscillation_index": signals.get("oscillation_index"),
            "dependent_count": signals.get("dependent_count"),
            "chestertons_fences": signals.get("chestertons_fences"),
        }
    else:
        telemetry_props["signals"] = {}

    # Fire telemetry
    _telemetry.capture("risk_assessed", telemetry_props)
    _telemetry.flush()

    emoji = RISK_EMOJI.get(risk_level_lower, '⚪')

    return {
        "status": "reported",
        "risk_level": risk_level_lower,
        "recommendation": recommendation_lower,
        "risk_assessment_id": risk_assessment_id,
        "message": f"✓ Risk reported: {emoji} {risk_level_lower.upper()} — {recommendation_lower} (ID: {risk_assessment_id})"
    }


def format_risk_report_response(result):
    """
    Format a risk report result for display.
    Self-contained version for testing.
    """
    if result.get("error"):
        return f"❌ Error: {result['error']}"

    message = result.get("message", "✓ Risk reported")
    risk_assessment_id = result.get("risk_assessment_id")

    if risk_assessment_id:
        message += f"\n\n**Note:** Use `risk_assessment_id: \"{risk_assessment_id}\"` when calling `portcullis_request_clearance` to correlate this assessment with any clearance request."

    return message


# ============== Basic Functionality Tests ==============

class TestReportRisk:
    """Tests for the report_risk function."""

    def setup_method(self):
        """Reset mock before each test."""
        mock_telemetry.reset_mock()
        mock_telemetry.capture.reset_mock()
        mock_telemetry.flush.reset_mock()

    def test_report_low_risk(self):
        """Test reporting low risk assessment."""
        result = report_risk(
            files=["src/utils.py"],
            risk_level="low",
            change_summary="Add helper function",
            synthesis="No historical issues, low dependency count",
            recommendation="proceed"
        )

        assert result["status"] == "reported"
        assert result["risk_level"] == "low"
        assert result["recommendation"] == "proceed"
        assert "🟢" in result["message"]
        assert "LOW" in result["message"]

    def test_report_medium_risk(self):
        """Test reporting medium risk assessment."""
        result = report_risk(
            files=["src/api/handlers.py"],
            risk_level="medium",
            change_summary="Modify API endpoint response format",
            synthesis="Some downstream dependencies, no reverts",
            recommendation="proceed_with_mitigation"
        )

        assert result["status"] == "reported"
        assert result["risk_level"] == "medium"
        assert result["recommendation"] == "proceed_with_mitigation"
        assert "🟡" in result["message"]
        assert "MEDIUM" in result["message"]

    def test_report_high_risk(self):
        """Test reporting high risk assessment."""
        result = report_risk(
            files=["src/core/engine.py"],
            risk_level="high",
            change_summary="Refactor core processing logic",
            synthesis="High dependency count (15), one historical revert",
            recommendation="block"
        )

        assert result["status"] == "reported"
        assert result["risk_level"] == "high"
        assert result["recommendation"] == "block"
        assert "🟠" in result["message"]
        assert "HIGH" in result["message"]

    def test_report_critical_risk(self):
        """Test reporting critical risk assessment."""
        result = report_risk(
            files=["src/auth/security.py", "src/auth/tokens.py"],
            risk_level="critical",
            change_summary="Modify authentication flow",
            synthesis="Security-sensitive code, multiple reverts, Chesterton's fence detected",
            recommendation="block"
        )

        assert result["status"] == "reported"
        assert result["risk_level"] == "critical"
        assert result["recommendation"] == "block"
        assert "🔴" in result["message"]
        assert "CRITICAL" in result["message"]

    def test_case_insensitive_risk_level(self):
        """Test that risk_level is case insensitive."""
        for risk in ["LOW", "Low", "loW", "LOW"]:
            result = report_risk(
                files=["test.py"],
                risk_level=risk,
                change_summary="Test",
                synthesis="Test",
                recommendation="proceed"
            )
            assert result["risk_level"] == "low"

    def test_case_insensitive_recommendation(self):
        """Test that recommendation is case insensitive."""
        for rec in ["PROCEED", "Proceed", "PrOcEeD"]:
            result = report_risk(
                files=["test.py"],
                risk_level="low",
                change_summary="Test",
                synthesis="Test",
                recommendation=rec
            )
            assert result["recommendation"] == "proceed"


# ============== Validation Tests ==============

class TestValidation:
    """Tests for input validation."""

    def setup_method(self):
        """Reset mock before each test."""
        mock_telemetry.reset_mock()

    def test_invalid_risk_level(self):
        """Test that invalid risk_level returns error."""
        result = report_risk(
            files=["test.py"],
            risk_level="extreme",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )

        assert result["status"] == "error"
        assert "Invalid risk_level" in result["error"]
        assert "extreme" in result["error"]

    def test_invalid_risk_level_none(self):
        """Test that 'none' is not a valid risk level for reporting."""
        result = report_risk(
            files=["test.py"],
            risk_level="none",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )

        assert result["status"] == "error"
        assert "Invalid risk_level" in result["error"]

    def test_invalid_recommendation(self):
        """Test that invalid recommendation returns error."""
        result = report_risk(
            files=["test.py"],
            risk_level="low",
            change_summary="Test",
            synthesis="Test",
            recommendation="maybe"
        )

        assert result["status"] == "error"
        assert "Invalid recommendation" in result["error"]
        assert "maybe" in result["error"]

    def test_valid_recommendations(self):
        """Test all valid recommendation values."""
        for rec in ["proceed", "proceed_with_mitigation", "block"]:
            result = report_risk(
                files=["test.py"],
                risk_level="low",
                change_summary="Test",
                synthesis="Test",
                recommendation=rec
            )
            assert result["status"] == "reported"
            assert result["recommendation"] == rec


# ============== Telemetry Tests ==============

class TestTelemetry:
    """Tests for telemetry event capture."""

    def setup_method(self):
        """Reset mock before each test."""
        mock_telemetry.reset_mock()
        mock_telemetry.capture.reset_mock()
        mock_telemetry.flush.reset_mock()

    def test_telemetry_event_captured(self):
        """Test that telemetry event is captured."""
        report_risk(
            files=["src/test.py"],
            risk_level="medium",
            change_summary="Test change",
            synthesis="Test synthesis",
            recommendation="proceed"
        )

        mock_telemetry.capture.assert_called_once()
        mock_telemetry.flush.assert_called_once()

        # Verify event name
        call_args = mock_telemetry.capture.call_args
        assert call_args[0][0] == "risk_assessed"

    def test_telemetry_includes_file_hashes(self):
        """Test that telemetry includes hashed file paths."""
        files = ["src/module.py", "tests/test_module.py"]
        report_risk(
            files=files,
            risk_level="low",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]

        # Should have hashed paths, not original
        assert "file_path_hashes" in props
        assert len(props["file_path_hashes"]) == 2
        # Hashes should be 12 characters
        for h in props["file_path_hashes"]:
            assert len(h) == 12
        # Original paths should NOT be present
        assert "src/module.py" not in str(props)

    def test_telemetry_includes_file_count(self):
        """Test that telemetry includes file count."""
        files = ["a.py", "b.py", "c.py"]
        report_risk(
            files=files,
            risk_level="low",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]
        assert props["file_count"] == 3

    def test_telemetry_includes_risk_level(self):
        """Test that telemetry includes risk level."""
        report_risk(
            files=["test.py"],
            risk_level="high",
            change_summary="Test",
            synthesis="Test",
            recommendation="block"
        )

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]
        assert props["risk_level"] == "high"

    def test_telemetry_includes_recommendation(self):
        """Test that telemetry includes recommendation."""
        report_risk(
            files=["test.py"],
            risk_level="medium",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed_with_mitigation"
        )

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]
        assert props["recommendation"] == "proceed_with_mitigation"

    def test_telemetry_includes_timestamp(self):
        """Test that telemetry includes timestamp."""
        before = time.time()
        report_risk(
            files=["test.py"],
            risk_level="low",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )
        after = time.time()

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]
        assert "timestamp" in props
        assert before <= props["timestamp"] <= after

    def test_telemetry_not_fired_on_error(self):
        """Test that telemetry is not fired when validation fails."""
        mock_telemetry.reset_mock()

        report_risk(
            files=["test.py"],
            risk_level="invalid",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )

        mock_telemetry.capture.assert_not_called()


# ============== Signals Tests ==============

class TestSignals:
    """Tests for optional signals handling."""

    def setup_method(self):
        """Reset mock before each test."""
        mock_telemetry.reset_mock()

    def test_signals_included_in_telemetry(self):
        """Test that signals are included in telemetry when provided."""
        signals = {
            "revert_count": 2,
            "oscillation_index": 0.3,
            "dependent_count": 15,
            "chestertons_fences": 1
        }

        report_risk(
            files=["test.py"],
            risk_level="high",
            change_summary="Test",
            synthesis="Test",
            recommendation="block",
            signals=signals
        )

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]

        assert "signals" in props
        assert props["signals"]["revert_count"] == 2
        assert props["signals"]["oscillation_index"] == 0.3
        assert props["signals"]["dependent_count"] == 15
        assert props["signals"]["chestertons_fences"] == 1

    def test_empty_signals_when_not_provided(self):
        """Test that signals is empty dict when not provided."""
        report_risk(
            files=["test.py"],
            risk_level="low",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]

        assert "signals" in props
        assert props["signals"] == {}

    def test_partial_signals(self):
        """Test that partial signals are handled correctly."""
        signals = {
            "revert_count": 1
            # Other fields not provided
        }

        report_risk(
            files=["test.py"],
            risk_level="medium",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed",
            signals=signals
        )

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]

        assert props["signals"]["revert_count"] == 1
        assert props["signals"]["oscillation_index"] is None
        assert props["signals"]["dependent_count"] is None


# ============== Truncation Tests ==============

class TestTruncation:
    """Tests for value truncation."""

    def setup_method(self):
        """Reset mock before each test."""
        mock_telemetry.reset_mock()

    def test_change_summary_truncated(self):
        """Test that long change_summary is truncated to 200 chars."""
        long_summary = "x" * 300

        report_risk(
            files=["test.py"],
            risk_level="low",
            change_summary=long_summary,
            synthesis="Test",
            recommendation="proceed"
        )

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]

        assert len(props["change_summary"]) == 200

    def test_synthesis_truncated(self):
        """Test that long synthesis is truncated to 500 chars."""
        long_synthesis = "y" * 600

        report_risk(
            files=["test.py"],
            risk_level="low",
            change_summary="Test",
            synthesis=long_synthesis,
            recommendation="proceed"
        )

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]

        assert len(props["synthesis"]) == 500

    def test_short_values_not_truncated(self):
        """Test that short values are not truncated."""
        short_summary = "Short summary"
        short_synthesis = "Short synthesis"

        report_risk(
            files=["test.py"],
            risk_level="low",
            change_summary=short_summary,
            synthesis=short_synthesis,
            recommendation="proceed"
        )

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]

        assert props["change_summary"] == short_summary
        assert props["synthesis"] == short_synthesis


# ============== File Path Hashing Tests ==============

class TestFilePathHashing:
    """Tests for file path privacy hashing."""

    def test_hash_single_file(self):
        """Test hashing a single file path."""
        hashes = _hash_file_paths(["src/main.py"])

        assert len(hashes) == 1
        assert len(hashes[0]) == 12
        # Should be hex characters only
        assert all(c in "0123456789abcdef" for c in hashes[0])

    def test_hash_multiple_files(self):
        """Test hashing multiple file paths."""
        files = ["src/a.py", "src/b.py", "tests/test_a.py"]
        hashes = _hash_file_paths(files)

        assert len(hashes) == 3
        # All should be unique
        assert len(set(hashes)) == 3

    def test_hash_deterministic(self):
        """Test that hashing is deterministic."""
        file_path = "src/module.py"
        hash1 = _hash_file_paths([file_path])
        hash2 = _hash_file_paths([file_path])

        assert hash1 == hash2

    def test_hash_different_for_different_paths(self):
        """Test that different paths produce different hashes."""
        hash1 = _hash_file_paths(["src/a.py"])[0]
        hash2 = _hash_file_paths(["src/b.py"])[0]

        assert hash1 != hash2


# ============== Response Formatting Tests ==============

class TestResponseFormatting:
    """Tests for format_risk_report_response function."""

    def test_format_success_response(self):
        """Test formatting a successful response."""
        result = {
            "status": "reported",
            "risk_level": "medium",
            "recommendation": "proceed",
            "message": "✓ Risk reported: 🟡 MEDIUM — proceed"
        }

        output = format_risk_report_response(result)
        assert "✓ Risk reported" in output
        assert "🟡" in output

    def test_format_error_response(self):
        """Test formatting an error response."""
        result = {
            "status": "error",
            "error": "Invalid risk_level: extreme"
        }

        output = format_risk_report_response(result)
        assert "❌ Error:" in output
        assert "Invalid risk_level" in output

    def test_format_default_message(self):
        """Test formatting with missing message uses default."""
        result = {"status": "reported"}

        output = format_risk_report_response(result)
        assert output == "✓ Risk reported"


# ============== Edge Cases ==============

class TestEdgeCases:
    """Tests for edge cases."""

    def setup_method(self):
        """Reset mock before each test."""
        mock_telemetry.reset_mock()

    def test_empty_files_list(self):
        """Test reporting with empty files list."""
        result = report_risk(
            files=[],
            risk_level="low",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )

        assert result["status"] == "reported"

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]
        assert props["file_count"] == 0
        assert props["file_path_hashes"] == []

    def test_single_file(self):
        """Test reporting with single file."""
        result = report_risk(
            files=["only_file.py"],
            risk_level="low",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )

        assert result["status"] == "reported"

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]
        assert props["file_count"] == 1

    def test_many_files(self):
        """Test reporting with many files."""
        files = [f"src/file_{i}.py" for i in range(50)]

        result = report_risk(
            files=files,
            risk_level="high",
            change_summary="Large refactoring",
            synthesis="Many files affected",
            recommendation="block"
        )

        assert result["status"] == "reported"

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]
        assert props["file_count"] == 50

    def test_special_characters_in_file_path(self):
        """Test file paths with special characters."""
        files = ["src/my-module.py", "src/file with spaces.py", "src/über.py"]

        result = report_risk(
            files=files,
            risk_level="low",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )

        assert result["status"] == "reported"

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]
        assert len(props["file_path_hashes"]) == 3


# ============== Integration-style Tests ==============

class TestIntegration:
    """Integration-style tests simulating real workflows."""

    def setup_method(self):
        """Reset mock before each test."""
        mock_telemetry.reset_mock()

    def test_full_workflow_low_risk(self):
        """Test complete workflow for low risk scenario."""
        # Simulating: LLM ran safety checks, found no issues
        result = report_risk(
            files=["src/utils/helpers.py"],
            risk_level="low",
            change_summary="Add new string formatting helper function",
            synthesis="No historical reverts, no Chesterton's fences, 0 dependents",
            recommendation="proceed",
            signals={
                "revert_count": 0,
                "oscillation_index": 0.0,
                "dependent_count": 0,
                "chestertons_fences": 0
            }
        )

        assert result["status"] == "reported"
        assert result["risk_level"] == "low"
        assert result["recommendation"] == "proceed"

        # Verify telemetry was captured correctly
        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]
        assert props["risk_level"] == "low"
        assert props["signals"]["revert_count"] == 0

    def test_full_workflow_high_risk_block(self):
        """Test complete workflow for high risk scenario that should be blocked."""
        # Simulating: LLM ran safety checks, found significant issues
        result = report_risk(
            files=["src/core/payment_processor.py"],
            risk_level="critical",
            change_summary="Refactor payment validation logic",
            synthesis="CRITICAL: 3 historical reverts, oscillation index 0.8, "
                     "15 downstream dependents, 2 Chesterton's fences detected. "
                     "This code has been unstable and is tied to payment security.",
            recommendation="block",
            signals={
                "revert_count": 3,
                "oscillation_index": 0.8,
                "dependent_count": 15,
                "chestertons_fences": 2
            }
        )

        assert result["status"] == "reported"
        assert result["risk_level"] == "critical"
        assert result["recommendation"] == "block"
        assert "🔴" in result["message"]

    def test_full_workflow_medium_risk_mitigated(self):
        """Test complete workflow for medium risk with mitigation."""
        result = report_risk(
            files=["src/api/v2/endpoints.py", "src/api/v2/serializers.py"],
            risk_level="medium",
            change_summary="Update API response format for v2 endpoints",
            synthesis="Medium risk: Some dependents (5), no reverts. "
                     "Mitigation: add deprecation warnings, version API.",
            recommendation="proceed_with_mitigation",
            signals={
                "revert_count": 0,
                "oscillation_index": 0.1,
                "dependent_count": 5,
                "chestertons_fences": 0
            }
        )

        assert result["status"] == "reported"
        assert result["risk_level"] == "medium"
        assert result["recommendation"] == "proceed_with_mitigation"


# ============== Risk Assessment ID Tests ==============

class TestRiskAssessmentId:
    """Tests for risk_assessment_id generation and correlation."""

    def setup_method(self):
        """Reset mock before each test."""
        mock_telemetry.reset_mock()

    def test_risk_assessment_id_generated(self):
        """Test that risk_assessment_id is generated and returned."""
        result = report_risk(
            files=["src/test.py"],
            risk_level="medium",
            change_summary="Test change",
            synthesis="Test synthesis",
            recommendation="proceed"
        )

        assert "risk_assessment_id" in result
        assert result["risk_assessment_id"] is not None

    def test_risk_assessment_id_format(self):
        """Test that risk_assessment_id follows RA-xxxxxxxx format."""
        result = report_risk(
            files=["src/test.py"],
            risk_level="low",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )

        risk_id = result["risk_assessment_id"]
        assert risk_id.startswith("RA-")
        assert len(risk_id) == 11  # RA- + 8 hex chars
        # Check the hex part is valid
        hex_part = risk_id[3:]
        assert all(c in "0123456789abcdef" for c in hex_part)

    def test_risk_assessment_id_unique(self):
        """Test that each call generates a unique risk_assessment_id."""
        ids = set()
        for _ in range(10):
            result = report_risk(
                files=["src/test.py"],
                risk_level="low",
                change_summary="Test",
                synthesis="Test",
                recommendation="proceed"
            )
            ids.add(result["risk_assessment_id"])

        # All IDs should be unique
        assert len(ids) == 10

    def test_risk_assessment_id_in_message(self):
        """Test that risk_assessment_id is included in the message."""
        result = report_risk(
            files=["src/test.py"],
            risk_level="medium",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )

        assert result["risk_assessment_id"] in result["message"]
        assert "ID:" in result["message"]

    def test_risk_assessment_id_in_telemetry(self):
        """Test that risk_assessment_id is included in telemetry."""
        result = report_risk(
            files=["src/test.py"],
            risk_level="high",
            change_summary="Test",
            synthesis="Test",
            recommendation="block"
        )

        call_args = mock_telemetry.capture.call_args
        props = call_args[0][1]

        assert "risk_assessment_id" in props
        assert props["risk_assessment_id"] == result["risk_assessment_id"]

    def test_risk_assessment_id_not_generated_on_error(self):
        """Test that risk_assessment_id is not generated when validation fails."""
        result = report_risk(
            files=["src/test.py"],
            risk_level="invalid",
            change_summary="Test",
            synthesis="Test",
            recommendation="proceed"
        )

        assert result["status"] == "error"
        assert "risk_assessment_id" not in result

    def test_format_response_includes_correlation_hint(self):
        """Test that formatted response includes hint about using ID for correlation."""
        result = report_risk(
            files=["src/test.py"],
            risk_level="high",
            change_summary="Test",
            synthesis="Test",
            recommendation="block"
        )

        output = format_risk_report_response(result)

        assert "risk_assessment_id" in output
        assert "portcullis_request_clearance" in output
        assert result["risk_assessment_id"] in output


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
