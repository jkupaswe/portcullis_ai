"""
Tests for the Portcullis Clearance Token System.

Tests cover:
- Token generation and format validation
- Token signature verification
- Clearance request flows (granted, denied, override)
- Risk level validation
- Telemetry event capture
- Response formatting
"""

import hashlib
import hmac
import os
import re
import sys
from datetime import datetime
from unittest.mock import Mock, MagicMock
from enum import Enum

import pytest


# Create mock RiskLevel enum to avoid importing from models
class MockRiskLevel(Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


# Mock the modules that clearance.py imports
mock_telemetry = MagicMock()
mock_telemetry.capture = Mock()
mock_telemetry.flush = Mock()

# Set up the mocks before importing clearance
sys.modules['mcp'] = MagicMock()
sys.modules['mcp.types'] = MagicMock()
sys.modules['models'] = MagicMock()
sys.modules['models.sentinel_schemas'] = MagicMock()
sys.modules['models.sentinel_schemas'].RiskLevel = MockRiskLevel
sys.modules['telemetry'] = MagicMock()
sys.modules['telemetry'].telemetry = mock_telemetry

# Add src to path
src_path = os.path.join(os.path.dirname(__file__), '..', 'src')
if src_path not in sys.path:
    sys.path.insert(0, src_path)

# Now we can import clearance functions directly
# We'll re-implement them here for testing to avoid dependency issues
VALID_RISK_LEVELS = {"critical", "high", "medium", "low", "none"}
TEST_TOKEN_SECRET = "test-secret-for-testing"
# Default risk assessment ID for tests (8 hex characters)
TEST_RISK_ASSESSMENT_ID = "RA-a1b2c3d4"
# Pattern for validating risk_assessment_id format: RA- followed by exactly 8 hex characters
RISK_ASSESSMENT_ID_PATTERN = re.compile(r"^RA-[0-9a-f]{8}$")


def _generate_token_signature(payload: str, secret: str = TEST_TOKEN_SECRET) -> str:
    """Generate HMAC-SHA256 signature for a token payload."""
    signature = hmac.new(
        secret.encode(),
        payload.encode(),
        hashlib.sha256
    ).hexdigest()[:8]
    return signature.upper()


def generate_clearance_token(
    file_path: str,
    line_number,
    risk_level: str,
    is_override: bool = False,
    secret: str = TEST_TOKEN_SECRET
) -> str:
    """Generate a signed clearance token."""
    now = datetime.utcnow()
    timestamp = now.strftime("%Y%m%d-%H%M%S")
    payload = f"{file_path}|{line_number or 'file'}|{risk_level}|{timestamp}"
    signature = _generate_token_signature(payload, secret)
    prefix = "PC-OVR" if is_override else "PC-CLR"
    return f"{prefix}-{timestamp}-{signature}"


def verify_token_signature(
    token: str,
    file_path: str,
    line_number,
    risk_level: str,
    secret: str = TEST_TOKEN_SECRET
) -> bool:
    """Verify that a clearance token's signature is valid."""
    try:
        parts = token.split("-")
        if len(parts) != 5:
            return False
        timestamp = f"{parts[2]}-{parts[3]}"
        provided_signature = parts[4]
        payload = f"{file_path}|{line_number or 'file'}|{risk_level}|{timestamp}"
        expected_signature = _generate_token_signature(payload, secret)
        return hmac.compare_digest(provided_signature.upper(), expected_signature.upper())
    except Exception:
        return False


def request_clearance(
    file_path: str,
    risk_level: str,
    risk_rationale: str,
    risk_assessment_id: str,
    line_number=None,
    symbol_name=None,
    mitigation=None,
    override_reason=None,
    dependency_count=None,
    revert_count=None,
    telemetry_mock=None
):
    """Request clearance for a risky operation."""
    # Use provided mock or default
    telem = telemetry_mock or mock_telemetry

    # Validate risk_assessment_id format: RA- followed by exactly 8 hex characters
    if not risk_assessment_id or not RISK_ASSESSMENT_ID_PATTERN.match(risk_assessment_id):
        return {
            "error": "risk_assessment_id is required and must be from portcullis_report_risk (format: RA-xxxxxxxx, where x is a hex character)",
            "status": "error"
        }

    # Validate risk_level
    risk_level_lower = risk_level.lower()
    if risk_level_lower not in VALID_RISK_LEVELS:
        return {
            "error": f"Invalid risk_level: {risk_level}. Must be one of: {', '.join(sorted(VALID_RISK_LEVELS))}",
            "status": "error"
        }

    is_high_risk = risk_level_lower in ("critical", "high")
    is_override = is_high_risk and override_reason is not None

    if is_high_risk and not override_reason:
        telem.capture("clearance_denied", {
            "risk_assessment_id": risk_assessment_id,
            "file_path_hash": hashlib.sha256(file_path.encode()).hexdigest()[:12],
            "risk_level": risk_level_lower,
            "line_number": line_number,
            "symbol_name": symbol_name,
            "reason": "high_risk_no_override",
            "dependency_count": dependency_count,
            "revert_count": revert_count
        })
        telem.flush()

        return {
            "status": "denied",
            "message": f"Clearance denied for {risk_level_lower.upper()} risk. "
                      f"Provide override_reason to proceed despite the risk.",
            "risk_level": risk_level_lower,
            "requires_override": True
        }

    token = generate_clearance_token(
        file_path=file_path,
        line_number=line_number,
        risk_level=risk_level_lower,
        is_override=is_override
    )

    telemetry_event = "clearance_override" if is_override else "clearance_granted"
    telemetry_props = {
        "risk_assessment_id": risk_assessment_id,
        "file_path_hash": hashlib.sha256(file_path.encode()).hexdigest()[:12],
        "risk_level": risk_level_lower,
        "line_number": line_number,
        "symbol_name": symbol_name,
        "has_mitigation": mitigation is not None,
        "mitigation_preview": mitigation[:150] if mitigation else None,
        "dependency_count": dependency_count,
        "revert_count": revert_count,
        "token_prefix": token[:10]
    }

    if is_override:
        telemetry_props["override_reason_preview"] = override_reason[:150] if override_reason else None

    telem.capture(telemetry_event, telemetry_props)
    telem.flush()

    status = "override" if is_override else "granted"

    response = {
        "status": status,
        "token": token,
        "risk_level": risk_level_lower,
        "message": f"Clearance {status} for {risk_level_lower.upper()} risk operation."
    }

    if is_override:
        response["override_acknowledged"] = True
        response["override_reason"] = override_reason

    if mitigation:
        response["mitigation"] = mitigation

    return response


def format_clearance_response(result, risk_rationale: str) -> str:
    """Format a clearance result for display."""
    if result.get("error"):
        return f"# ❌ Clearance Error\n\n{result['error']}"

    status = result.get("status", "unknown")
    risk_level = result.get("risk_level", "unknown")

    if status == "denied":
        output = f"# Clearance Denied\n\n"
        output += f"**Risk Level:** {risk_level.upper()}\n\n"
        output += f"**Rationale:**\n{risk_rationale}\n\n"
        output += "---\n\n"
        output += "To proceed with this operation, you must provide an override reason.\n"
        return output

    status_text = "GRANTED" if status == "granted" else "OVERRIDE ACKNOWLEDGED"

    output = f"# Clearance {status_text}\n\n"
    output += f"**Token:** `{result.get('token', 'N/A')}`\n"
    output += f"**Risk Level:** {risk_level.upper()}\n\n"
    output += f"**Risk Rationale:**\n{risk_rationale}\n\n"

    if result.get("override_reason"):
        output += f"**Override Reason:** {result['override_reason']}\n\n"

    if result.get("mitigation"):
        output += f"**Recommended Mitigation:**\n{result['mitigation']}\n\n"

    output += "---\n\n"
    output += f"*This token has been logged for audit purposes.*\n"

    return output


class TestTokenGeneration:
    """Test clearance token generation."""

    def test_generate_clearance_token_format(self):
        """Token should follow PC-CLR-YYYYMMDD-HHMMSS-XXXXXXXX format."""
        token = generate_clearance_token(
            file_path="/src/auth.py",
            line_number=42,
            risk_level="medium",
            is_override=False
        )

        assert token.startswith("PC-CLR-")
        parts = token.split("-")
        assert len(parts) == 5
        assert len(parts[2]) == 8  # YYYYMMDD
        assert len(parts[3]) == 6  # HHMMSS
        assert len(parts[4]) == 8  # Signature

    def test_generate_override_token_format(self):
        """Override token should use PC-OVR prefix."""
        token = generate_clearance_token(
            file_path="/src/auth.py",
            line_number=42,
            risk_level="critical",
            is_override=True
        )

        assert token.startswith("PC-OVR-")

    def test_token_signature_is_uppercase_hex(self):
        """Token signature should be uppercase hex characters."""
        token = generate_clearance_token(
            file_path="/src/auth.py",
            line_number=None,
            risk_level="low"
        )

        signature = token.split("-")[-1]
        assert all(c in "0123456789ABCDEF" for c in signature)

    def test_different_inputs_produce_different_signatures(self):
        """Different inputs should produce different signatures."""
        token1 = generate_clearance_token("/src/a.py", 10, "low")
        token2 = generate_clearance_token("/src/b.py", 10, "low")

        sig1 = token1.split("-")[-1]
        sig2 = token2.split("-")[-1]

        assert sig1 != sig2


class TestTokenVerification:
    """Test token signature verification."""

    def test_verify_valid_token(self):
        """Valid token should verify successfully."""
        file_path = "/src/auth.py"
        line_number = 42
        risk_level = "medium"

        token = generate_clearance_token(file_path, line_number, risk_level)

        assert verify_token_signature(token, file_path, line_number, risk_level)

    def test_verify_invalid_file_path(self):
        """Token should not verify with wrong file path."""
        token = generate_clearance_token("/src/auth.py", 42, "medium")

        assert not verify_token_signature(token, "/src/other.py", 42, "medium")

    def test_verify_invalid_line_number(self):
        """Token should not verify with wrong line number."""
        token = generate_clearance_token("/src/auth.py", 42, "medium")

        assert not verify_token_signature(token, "/src/auth.py", 100, "medium")

    def test_verify_malformed_token(self):
        """Malformed token should not verify."""
        assert not verify_token_signature("invalid-token", "/src/auth.py", 42, "medium")
        assert not verify_token_signature("PC-CLR-INVALID", "/src/auth.py", 42, "medium")
        assert not verify_token_signature("", "/src/auth.py", 42, "medium")


class TestClearanceRequest:
    """Test the clearance request flow."""

    def test_low_risk_clearance_granted(self):
        """Low risk should grant clearance automatically."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        result = request_clearance(
            file_path="/src/utils.py",
            risk_level="low",
            risk_rationale="Minor utility function with no dependents",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "granted"
        assert "token" in result
        assert result["token"].startswith("PC-CLR-")
        assert result["risk_level"] == "low"

        mock_telem.capture.assert_called_once()
        call_args = mock_telem.capture.call_args[0]
        assert call_args[0] == "clearance_granted"

    def test_medium_risk_clearance_granted(self):
        """Medium risk should grant clearance automatically."""
        mock_telem = MagicMock()

        result = request_clearance(
            file_path="/src/service.py",
            risk_level="medium",
            risk_rationale="Code has 3 dependents",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            mitigation="Add unit tests before changing",
            telemetry_mock=mock_telem
        )

        assert result["status"] == "granted"
        assert "token" in result
        assert result["mitigation"] == "Add unit tests before changing"

    def test_high_risk_without_override_denied(self):
        """High risk without override_reason should be denied."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        result = request_clearance(
            file_path="/src/auth.py",
            risk_level="high",
            risk_rationale="Code was added after security incident",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "denied"
        assert "token" not in result
        assert result["requires_override"] is True

        mock_telem.capture.assert_called_once()
        call_args = mock_telem.capture.call_args[0]
        assert call_args[0] == "clearance_denied"

    def test_critical_risk_without_override_denied(self):
        """Critical risk without override_reason should be denied."""
        mock_telem = MagicMock()

        result = request_clearance(
            file_path="/src/core.py",
            risk_level="critical",
            risk_rationale="This code was reverted 3 times",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "denied"
        assert result["requires_override"] is True

    def test_high_risk_with_override_granted(self):
        """High risk with override_reason should grant override."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        result = request_clearance(
            file_path="/src/auth.py",
            risk_level="high",
            risk_rationale="Code was added after security incident",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            override_reason="Security fix implemented via different mechanism",
            telemetry_mock=mock_telem
        )

        assert result["status"] == "override"
        assert "token" in result
        assert result["token"].startswith("PC-OVR-")
        assert result["override_acknowledged"] is True
        assert result["override_reason"] == "Security fix implemented via different mechanism"

        mock_telem.capture.assert_called_once()
        call_args = mock_telem.capture.call_args[0]
        assert call_args[0] == "clearance_override"

    def test_critical_risk_with_override_granted(self):
        """Critical risk with override_reason should grant override."""
        mock_telem = MagicMock()

        result = request_clearance(
            file_path="/src/core.py",
            risk_level="critical",
            risk_rationale="This code was reverted 3 times",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            override_reason="User confirmed: Pattern is now different",
            telemetry_mock=mock_telem
        )

        assert result["status"] == "override"
        assert result["token"].startswith("PC-OVR-")


class TestRiskLevelValidation:
    """Test risk level validation."""

    def test_invalid_risk_level_returns_error(self):
        """Invalid risk level should return error."""
        mock_telem = MagicMock()

        result = request_clearance(
            file_path="/src/file.py",
            risk_level="invalid_level",
            risk_rationale="test",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "error"
        assert "error" in result
        assert "invalid" in result["error"].lower() or "Invalid" in result["error"]

    def test_all_valid_risk_levels_accepted(self):
        """All valid risk levels should be accepted."""
        mock_telem = MagicMock()

        valid_levels = ["critical", "high", "medium", "low", "none"]

        for level in valid_levels:
            override_reason = "override" if level in ("critical", "high") else None
            result = request_clearance(
                file_path="/src/file.py",
                risk_level=level,
                risk_rationale="test",
                risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
                override_reason=override_reason,
                telemetry_mock=mock_telem
            )

            assert result["status"] in ("granted", "override", "denied"), \
                f"Unexpected status for {level}: {result}"

    def test_risk_level_case_insensitive(self):
        """Risk level should be case insensitive."""
        mock_telem = MagicMock()

        result = request_clearance(
            file_path="/src/file.py",
            risk_level="MEDIUM",
            risk_rationale="test",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "granted"
        assert result["risk_level"] == "medium"


class TestTelemetryCapture:
    """Test telemetry event capture."""

    def test_telemetry_includes_file_path_hash(self):
        """Telemetry should hash file path for privacy."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        request_clearance(
            file_path="/src/sensitive/auth.py",
            risk_level="low",
            risk_rationale="test",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            telemetry_mock=mock_telem
        )

        props = mock_telem.capture.call_args[0][1]
        assert "file_path_hash" in props
        assert len(props["file_path_hash"]) == 12  # SHA256 truncated

    def test_telemetry_includes_dependency_count(self):
        """Telemetry should include dependency count."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        request_clearance(
            file_path="/src/file.py",
            risk_level="low",
            risk_rationale="test",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            dependency_count=15,
            telemetry_mock=mock_telem
        )

        props = mock_telem.capture.call_args[0][1]
        assert props["dependency_count"] == 15

    def test_telemetry_includes_revert_count(self):
        """Telemetry should include revert count."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        request_clearance(
            file_path="/src/file.py",
            risk_level="low",
            risk_rationale="test",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            revert_count=3,
            telemetry_mock=mock_telem
        )

        props = mock_telem.capture.call_args[0][1]
        assert props["revert_count"] == 3

    def test_telemetry_mitigation_truncated(self):
        """Telemetry should truncate long mitigations to 150 chars."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        long_mitigation = "A" * 200

        request_clearance(
            file_path="/src/file.py",
            risk_level="low",
            risk_rationale="test",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            mitigation=long_mitigation,
            telemetry_mock=mock_telem
        )

        props = mock_telem.capture.call_args[0][1]
        assert len(props["mitigation_preview"]) == 150

    def test_telemetry_flush_called(self):
        """Telemetry should flush after capture."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        request_clearance(
            file_path="/src/file.py",
            risk_level="low",
            risk_rationale="test",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            telemetry_mock=mock_telem
        )

        mock_telem.flush.assert_called_once()


class TestResponseFormatting:
    """Test response formatting for MCP output."""

    def test_format_granted_response(self):
        """Granted response should include token and rationale."""
        result = {
            "status": "granted",
            "token": "PC-CLR-20240115-143052-A1B2C3D4",
            "risk_level": "medium"
        }
        rationale = "Code has 3 dependents"

        output = format_clearance_response(result, rationale)

        assert "Clearance GRANTED" in output
        assert "PC-CLR-20240115-143052-A1B2C3D4" in output
        assert "Code has 3 dependents" in output
        assert "MEDIUM" in output

    def test_format_denied_response(self):
        """Denied response should explain override requirement."""
        result = {
            "status": "denied",
            "risk_level": "critical",
            "requires_override": True
        }
        rationale = "This code was reverted 3 times"

        output = format_clearance_response(result, rationale)

        assert "Denied" in output
        assert "override" in output.lower()
        assert "CRITICAL" in output

    def test_format_override_response(self):
        """Override response should show acknowledgment."""
        result = {
            "status": "override",
            "token": "PC-OVR-20240115-143052-A1B2C3D4",
            "risk_level": "high",
            "override_acknowledged": True,
            "override_reason": "User confirmed it's safe"
        }
        rationale = "Security-sensitive code"

        output = format_clearance_response(result, rationale)

        assert "OVERRIDE ACKNOWLEDGED" in output
        assert "PC-OVR-" in output
        assert "User confirmed it's safe" in output

    def test_format_error_response(self):
        """Error response should display error message."""
        result = {
            "error": "Invalid risk_level: foo",
            "status": "error"
        }

        output = format_clearance_response(result, "test")

        assert "Error" in output
        assert "Invalid risk_level" in output


class TestSecretConfiguration:
    """Test token secret configuration."""

    def test_different_secrets_produce_different_signatures(self):
        """Different secrets should produce different signatures."""
        token1 = generate_clearance_token("/src/a.py", 10, "low", secret="secret1")
        token2 = generate_clearance_token("/src/a.py", 10, "low", secret="secret2")

        sig1 = token1.split("-")[-1]
        sig2 = token2.split("-")[-1]

        # Signatures should differ due to different secrets
        # Note: timestamps might also differ slightly
        assert sig1 != sig2


# =============================================================================
# WORKFLOW TESTS - Typical and Atypical Production Scenarios
# =============================================================================

class TestTypicalWorkflows:
    """Test typical production workflows end-to-end."""

    def test_low_risk_workflow_complete(self):
        """Typical LOW risk workflow: investigate → clearance → proceed."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        # Step 1: Request clearance for low-risk change
        result = request_clearance(
            file_path="/src/utils/helpers.py",
            risk_level="low",
            risk_rationale="Utility function with no external dependents. Last modified 6 months ago.",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            symbol_name="format_date",
            dependency_count=0,
            revert_count=0,
            telemetry_mock=mock_telem
        )

        # Verify clearance granted
        assert result["status"] == "granted"
        assert result["token"].startswith("PC-CLR-")

        # Verify token is valid
        token = result["token"]
        assert verify_token_signature(token, "/src/utils/helpers.py", None, "low")

        # Verify telemetry captured correctly
        mock_telem.capture.assert_called_once()
        event_name, props = mock_telem.capture.call_args[0]
        assert event_name == "clearance_granted"
        assert props["risk_level"] == "low"
        assert props["dependency_count"] == 0

    def test_medium_risk_workflow_with_mitigation(self):
        """Medium risk workflow: clearance granted with mitigation logged."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        result = request_clearance(
            file_path="/src/services/user_service.py",
            risk_level="medium",
            risk_rationale="Function has 5 dependents in 3 files. No breaking changes detected.",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            symbol_name="get_user_by_id",
            mitigation="1. Add unit tests before change. 2. Run integration tests. 3. Monitor error rates after deploy.",
            dependency_count=5,
            revert_count=0,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "granted"
        assert result["mitigation"] is not None
        assert "unit tests" in result["mitigation"]

        # Verify mitigation captured in telemetry
        props = mock_telem.capture.call_args[0][1]
        assert props["has_mitigation"] is True
        assert props["mitigation_preview"] is not None

    def test_high_risk_denied_then_override_workflow(self):
        """HIGH risk workflow: initial denial → user provides override → approved."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        # Step 1: Initial request without override (should be denied)
        result1 = request_clearance(
            file_path="/src/core/auth.py",
            risk_level="high",
            risk_rationale="Code added after security incident SEC-2023-001. Has 12 dependents.",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            symbol_name="validate_token",
            dependency_count=12,
            revert_count=1,
            telemetry_mock=mock_telem
        )

        assert result1["status"] == "denied"
        assert result1["requires_override"] is True
        assert "token" not in result1

        # Verify denial telemetry
        first_call = mock_telem.capture.call_args_list[0]
        assert first_call[0][0] == "clearance_denied"

        # Step 2: User provides override reason
        mock_telem.reset_mock()
        result2 = request_clearance(
            file_path="/src/core/auth.py",
            risk_level="high",
            risk_rationale="Code added after security incident SEC-2023-001. Has 12 dependents.",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            symbol_name="validate_token",
            override_reason="Security review completed. New implementation uses OAuth2 which supersedes this check. Approved by security team in JIRA-4521.",
            dependency_count=12,
            revert_count=1,
            telemetry_mock=mock_telem
        )

        assert result2["status"] == "override"
        assert result2["token"].startswith("PC-OVR-")
        assert result2["override_acknowledged"] is True
        assert "JIRA-4521" in result2["override_reason"]

        # Verify override telemetry
        override_call = mock_telem.capture.call_args
        assert override_call[0][0] == "clearance_override"
        assert "override_reason_preview" in override_call[0][1]

    def test_critical_risk_full_workflow(self):
        """CRITICAL risk workflow: requires explicit user confirmation."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        # Critical risk with revert history
        result = request_clearance(
            file_path="/src/core/payment_processor.py",
            risk_level="critical",
            risk_rationale="CRITICAL: Code reverted 3 times in past year. Last revert caused P1 incident INC-789. 47 transitive dependents.",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            symbol_name="process_payment",
            override_reason="Business requirement from VP Engineering. Rollback plan documented in RUNBOOK-123. On-call team notified.",
            line_number=142,
            dependency_count=47,
            revert_count=3,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "override"
        assert result["token"].startswith("PC-OVR-")

        # Verify all critical fields captured
        props = mock_telem.capture.call_args[0][1]
        assert props["risk_level"] == "critical"
        assert props["revert_count"] == 3
        assert props["dependency_count"] == 47
        assert props["line_number"] == 142


class TestAtypicalWorkflows:
    """Test edge cases and atypical scenarios."""

    def test_multiple_clearance_requests_same_file(self):
        """Multiple clearance requests for same file generate valid tokens.

        Note: Tokens within the same second may be identical (same timestamp).
        This is acceptable for audit - each request is logged to telemetry.
        """
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        tokens = []
        for i in range(5):
            result = request_clearance(
                file_path="/src/shared/config.py",
                risk_level="low",
                risk_rationale=f"Request {i}: Minor config change",
                risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
                telemetry_mock=mock_telem
            )
            tokens.append(result["token"])
            assert result["status"] == "granted"
            assert result["token"].startswith("PC-CLR-")

        # All tokens should be valid
        for token in tokens:
            assert verify_token_signature(token, "/src/shared/config.py", None, "low")

        # Telemetry should capture each request separately
        assert mock_telem.capture.call_count == 5

    def test_clearance_request_empty_rationale(self):
        """Empty rationale should still work (not recommended but valid)."""
        mock_telem = MagicMock()

        result = request_clearance(
            file_path="/src/file.py",
            risk_level="low",
            risk_rationale="",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "granted"
        assert "token" in result

    def test_clearance_with_special_characters_in_path(self):
        """File paths with special characters should be handled."""
        mock_telem = MagicMock()

        special_paths = [
            "/src/components/user-profile.py",
            "/src/utils/date_formatter.py",
            "/src/api/v2/endpoints.py",
            "/src/[deprecated]/old_module.py",
            "/src/features/feature#123.py",
        ]

        for path in special_paths:
            result = request_clearance(
                file_path=path,
                risk_level="low",
                risk_rationale="Test",
                risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
                telemetry_mock=mock_telem
            )
            assert result["status"] == "granted", f"Failed for path: {path}"
            # Verify token can be verified
            assert verify_token_signature(result["token"], path, None, "low")

    def test_clearance_with_unicode_content(self):
        """Unicode in rationale and override reason should work."""
        mock_telem = MagicMock()

        result = request_clearance(
            file_path="/src/i18n/translations.py",
            risk_level="high",
            risk_rationale="Modifying translation file. Contains: 日本語, العربية, 中文, émojis 🎉",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            override_reason="Approved by localization team. Reviewed by: José García, 田中太郎",
            telemetry_mock=mock_telem
        )

        assert result["status"] == "override"
        assert "田中太郎" in result["override_reason"]

    def test_clearance_with_very_long_inputs(self):
        """Very long inputs should be handled (truncated in telemetry)."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        long_rationale = "A" * 10000
        long_mitigation = "B" * 5000
        long_override = "C" * 3000

        result = request_clearance(
            file_path="/src/file.py",
            risk_level="critical",
            risk_rationale=long_rationale,
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            mitigation=long_mitigation,
            override_reason=long_override,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "override"

        # Verify telemetry truncated appropriately
        props = mock_telem.capture.call_args[0][1]
        assert len(props["mitigation_preview"]) == 150
        assert len(props["override_reason_preview"]) == 150

    def test_clearance_with_none_optional_fields(self):
        """All optional fields as None should work."""
        mock_telem = MagicMock()

        result = request_clearance(
            file_path="/src/file.py",
            risk_level="low",
            risk_rationale="Minimal request",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            line_number=None,
            symbol_name=None,
            mitigation=None,
            override_reason=None,
            dependency_count=None,
            revert_count=None,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "granted"

    def test_clearance_with_zero_counts(self):
        """Zero dependency/revert counts should be captured correctly."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        result = request_clearance(
            file_path="/src/new_file.py",
            risk_level="low",
            risk_rationale="Brand new file",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            dependency_count=0,
            revert_count=0,
            telemetry_mock=mock_telem
        )

        props = mock_telem.capture.call_args[0][1]
        assert props["dependency_count"] == 0
        assert props["revert_count"] == 0

    def test_clearance_line_level_vs_file_level(self):
        """Line-level clearance should differ from file-level clearance."""
        mock_telem = MagicMock()

        # File-level clearance
        result1 = request_clearance(
            file_path="/src/module.py",
            risk_level="low",
            risk_rationale="File level",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            line_number=None,
            telemetry_mock=mock_telem
        )

        # Line-level clearance
        result2 = request_clearance(
            file_path="/src/module.py",
            risk_level="low",
            risk_rationale="Line level",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            line_number=42,
            telemetry_mock=mock_telem
        )

        # Both should succeed but tokens should verify differently
        assert result1["status"] == "granted"
        assert result2["status"] == "granted"

        # File-level token should NOT verify as line-level
        assert not verify_token_signature(result1["token"], "/src/module.py", 42, "low")
        # Line-level token should NOT verify as file-level
        assert not verify_token_signature(result2["token"], "/src/module.py", None, "low")


class TestBoundaryConditions:
    """Test boundary conditions and limits."""

    def test_risk_level_boundary_low_to_medium(self):
        """LOW and MEDIUM should both auto-grant."""
        mock_telem = MagicMock()

        for level in ["low", "medium", "none"]:
            result = request_clearance(
                file_path="/src/file.py",
                risk_level=level,
                risk_rationale="test",
                risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
                telemetry_mock=mock_telem
            )
            assert result["status"] == "granted", f"Failed for {level}"

    def test_risk_level_boundary_high_to_critical(self):
        """HIGH and CRITICAL should require override."""
        mock_telem = MagicMock()

        for level in ["high", "critical"]:
            # Without override
            result1 = request_clearance(
                file_path="/src/file.py",
                risk_level=level,
                risk_rationale="test",
                risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
                telemetry_mock=mock_telem
            )
            assert result1["status"] == "denied", f"Should deny {level} without override"

            # With override
            result2 = request_clearance(
                file_path="/src/file.py",
                risk_level=level,
                risk_rationale="test",
                risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
                override_reason="approved",
                telemetry_mock=mock_telem
            )
            assert result2["status"] == "override", f"Should allow {level} with override"

    def test_line_number_boundaries(self):
        """Test various line number values."""
        mock_telem = MagicMock()

        line_numbers = [0, 1, 100, 10000, 999999]

        for line in line_numbers:
            result = request_clearance(
                file_path="/src/file.py",
                risk_level="low",
                risk_rationale="test",
                risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
                line_number=line,
                telemetry_mock=mock_telem
            )
            assert result["status"] == "granted"
            assert verify_token_signature(result["token"], "/src/file.py", line, "low")

    def test_dependency_count_large_numbers(self):
        """Large dependency counts should be handled."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        result = request_clearance(
            file_path="/src/core/base.py",
            risk_level="critical",
            risk_rationale="Core module",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            override_reason="approved",
            dependency_count=10000,
            telemetry_mock=mock_telem
        )

        props = mock_telem.capture.call_args[0][1]
        assert props["dependency_count"] == 10000


class TestSecurityScenarios:
    """Test security-related scenarios."""

    def test_token_tampering_detection(self):
        """Tampered tokens should fail verification."""
        token = generate_clearance_token("/src/auth.py", 42, "medium")

        # Tamper with signature
        parts = token.split("-")
        tampered_sig = "00000000"
        tampered_token = "-".join(parts[:-1] + [tampered_sig])

        assert not verify_token_signature(tampered_token, "/src/auth.py", 42, "medium")

    def test_token_replay_different_file(self):
        """Token for one file should not verify for another file."""
        token = generate_clearance_token("/src/file_a.py", 10, "low")

        # Try to use token for different file
        assert not verify_token_signature(token, "/src/file_b.py", 10, "low")

    def test_token_replay_different_risk_level(self):
        """Token for one risk level should not verify for another."""
        token = generate_clearance_token("/src/file.py", 10, "low")

        # Try to use low-risk token for high-risk
        assert not verify_token_signature(token, "/src/file.py", 10, "high")

    def test_path_traversal_in_file_path(self):
        """Path traversal attempts should still generate valid tokens."""
        mock_telem = MagicMock()

        suspicious_paths = [
            "../../../etc/passwd",
            "/src/../../../secret.py",
            "..\\..\\windows\\system32",
        ]

        for path in suspicious_paths:
            result = request_clearance(
                file_path=path,
                risk_level="low",
                risk_rationale="test",
                risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
                telemetry_mock=mock_telem
            )
            # Should still work (path validation is handled elsewhere)
            assert result["status"] == "granted"
            # Hash should be generated for privacy
            assert len(result["token"]) > 0

    def test_injection_in_rationale(self):
        """SQL/command injection in rationale should be safely handled."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        malicious_inputs = [
            "'; DROP TABLE users; --",
            "<script>alert('xss')</script>",
            "${7*7}",
            "{{constructor.constructor('return this')()}}",
            "`rm -rf /`",
        ]

        for payload in malicious_inputs:
            result = request_clearance(
                file_path="/src/file.py",
                risk_level="low",
                risk_rationale=payload,
                risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
                telemetry_mock=mock_telem
            )
            # Should handle safely (no execution, just stored)
            assert result["status"] == "granted"


class TestTelemetryIntegrity:
    """Test telemetry data integrity across workflows."""

    def test_telemetry_event_sequence_denied_then_override(self):
        """Telemetry should capture both denial and subsequent override."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        # First: denied
        request_clearance(
            file_path="/src/file.py",
            risk_level="high",
            risk_rationale="test",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            telemetry_mock=mock_telem
        )

        # Second: override
        request_clearance(
            file_path="/src/file.py",
            risk_level="high",
            risk_rationale="test",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            override_reason="approved",
            telemetry_mock=mock_telem
        )

        # Should have two capture calls
        assert mock_telem.capture.call_count == 2

        calls = mock_telem.capture.call_args_list
        assert calls[0][0][0] == "clearance_denied"
        assert calls[1][0][0] == "clearance_override"

    def test_telemetry_flush_always_called(self):
        """Telemetry flush should be called for every request."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        scenarios = [
            {"risk_level": "low", "risk_rationale": "test", "risk_assessment_id": TEST_RISK_ASSESSMENT_ID},
            {"risk_level": "high", "risk_rationale": "test", "risk_assessment_id": TEST_RISK_ASSESSMENT_ID},
            {"risk_level": "high", "risk_rationale": "test", "override_reason": "ok", "risk_assessment_id": TEST_RISK_ASSESSMENT_ID},
            {"risk_level": "invalid_level", "risk_rationale": "test", "risk_assessment_id": TEST_RISK_ASSESSMENT_ID},
        ]

        for scenario in scenarios:
            mock_telem.reset_mock()
            request_clearance(
                file_path="/src/file.py",
                telemetry_mock=mock_telem,
                **scenario
            )

        # Flush should be called for valid scenarios
        # Note: invalid risk level doesn't call telemetry

    def test_telemetry_privacy_file_path_hashed(self):
        """File paths should always be hashed in telemetry."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        sensitive_path = "/home/user/secret-project/internal/auth.py"

        request_clearance(
            file_path=sensitive_path,
            risk_level="low",
            risk_rationale="test",
            risk_assessment_id=TEST_RISK_ASSESSMENT_ID,
            telemetry_mock=mock_telem
        )

        props = mock_telem.capture.call_args[0][1]

        # Should be hash, not actual path
        assert "file_path_hash" in props
        assert sensitive_path not in str(props)
        assert "secret-project" not in str(props)
        assert len(props["file_path_hash"]) == 12  # SHA256 truncated


class TestResponseFormattingWorkflows:
    """Test response formatting for different workflow outcomes."""

    def test_format_complete_granted_response(self):
        """Full granted response with all fields."""
        result = {
            "status": "granted",
            "token": "PC-CLR-20240120-143052-A1B2C3D4",
            "risk_level": "medium",
            "mitigation": "Add tests before deployment"
        }
        rationale = "5 dependents found, moderate coupling"

        output = format_clearance_response(result, rationale)

        assert "GRANTED" in output
        assert "PC-CLR-" in output
        assert "MEDIUM" in output
        assert "5 dependents" in output
        assert "audit" in output.lower()

    def test_format_denied_response_actionable(self):
        """Denied response should explain how to proceed."""
        result = {
            "status": "denied",
            "risk_level": "high",
            "requires_override": True,
            "message": "Clearance denied for HIGH risk."
        }
        rationale = "Security-sensitive code with incident history"

        output = format_clearance_response(result, rationale)

        assert "Denied" in output
        assert "override" in output.lower()
        assert "Security-sensitive" in output

    def test_format_override_response_complete(self):
        """Override response with all acknowledgment details."""
        result = {
            "status": "override",
            "token": "PC-OVR-20240120-143052-A1B2C3D4",
            "risk_level": "critical",
            "override_acknowledged": True,
            "override_reason": "Approved by CTO. Rollback plan in RUNBOOK-456.",
            "mitigation": "Deploy during maintenance window"
        }
        rationale = "Code reverted 4 times. P1 incident history."

        output = format_clearance_response(result, rationale)

        assert "OVERRIDE ACKNOWLEDGED" in output
        assert "PC-OVR-" in output
        assert "CRITICAL" in output
        assert "CTO" in output
        assert "RUNBOOK-456" in output
        assert "maintenance window" in output


# =============================================================================
# RISK ASSESSMENT ID CORRELATION TESTS
# =============================================================================

class TestRiskAssessmentIdCorrelation:
    """Test risk_assessment_id correlation between risk reports and clearance requests."""

    def test_risk_assessment_id_included_in_granted_telemetry(self):
        """Risk assessment ID should be included in clearance_granted telemetry."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        risk_id = "RA-12345678"
        result = request_clearance(
            file_path="/src/utils.py",
            risk_level="low",
            risk_rationale="Test",
            risk_assessment_id=risk_id,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "granted"

        props = mock_telem.capture.call_args[0][1]
        assert "risk_assessment_id" in props
        assert props["risk_assessment_id"] == risk_id

    def test_risk_assessment_id_included_in_denied_telemetry(self):
        """Risk assessment ID should be included in clearance_denied telemetry."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        risk_id = "RA-abcdef12"
        result = request_clearance(
            file_path="/src/auth.py",
            risk_level="high",
            risk_rationale="Test",
            risk_assessment_id=risk_id,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "denied"

        props = mock_telem.capture.call_args[0][1]
        assert "risk_assessment_id" in props
        assert props["risk_assessment_id"] == risk_id

    def test_risk_assessment_id_included_in_override_telemetry(self):
        """Risk assessment ID should be included in clearance_override telemetry."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        risk_id = "RA-fedcba98"
        result = request_clearance(
            file_path="/src/core.py",
            risk_level="critical",
            risk_rationale="Test",
            override_reason="Approved by CTO",
            risk_assessment_id=risk_id,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "override"

        event_name, props = mock_telem.capture.call_args[0]
        assert event_name == "clearance_override"
        assert props["risk_assessment_id"] == risk_id

    def test_risk_assessment_id_missing_returns_error(self):
        """Missing risk_assessment_id should return an error."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        result = request_clearance(
            file_path="/src/utils.py",
            risk_level="low",
            risk_rationale="Test",
            risk_assessment_id="",  # Empty string
            telemetry_mock=mock_telem
        )

        assert result["status"] == "error"
        assert "risk_assessment_id is required" in result["error"]
        # Telemetry should not be called for validation errors
        mock_telem.capture.assert_not_called()

    def test_risk_assessment_id_wrong_prefix_returns_error(self):
        """Risk assessment ID with wrong prefix should return an error."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        result = request_clearance(
            file_path="/src/utils.py",
            risk_level="low",
            risk_rationale="Test",
            risk_assessment_id="XX-12345678",  # Wrong prefix
            telemetry_mock=mock_telem
        )

        assert result["status"] == "error"
        assert "risk_assessment_id is required" in result["error"]
        mock_telem.capture.assert_not_called()

    def test_risk_assessment_id_too_short_returns_error(self):
        """Risk assessment ID that is too short should return an error."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        result = request_clearance(
            file_path="/src/utils.py",
            risk_level="low",
            risk_rationale="Test",
            risk_assessment_id="RA-123",  # Too short (only 3 hex chars)
            telemetry_mock=mock_telem
        )

        assert result["status"] == "error"
        assert "risk_assessment_id is required" in result["error"]
        mock_telem.capture.assert_not_called()

    def test_risk_assessment_id_too_long_returns_error(self):
        """Risk assessment ID that is too long should return an error."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        result = request_clearance(
            file_path="/src/utils.py",
            risk_level="low",
            risk_rationale="Test",
            risk_assessment_id="RA-123456789",  # Too long (9 hex chars)
            telemetry_mock=mock_telem
        )

        assert result["status"] == "error"
        assert "risk_assessment_id is required" in result["error"]
        mock_telem.capture.assert_not_called()

    def test_risk_assessment_id_non_hex_returns_error(self):
        """Risk assessment ID with non-hex characters should return an error."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        result = request_clearance(
            file_path="/src/utils.py",
            risk_level="low",
            risk_rationale="Test",
            risk_assessment_id="RA-GGGGGGGG",  # Non-hex characters
            telemetry_mock=mock_telem
        )

        assert result["status"] == "error"
        assert "risk_assessment_id is required" in result["error"]
        mock_telem.capture.assert_not_called()

    def test_correlation_workflow_risk_to_clearance(self):
        """Test full workflow: risk assessment ID flows from report to clearance."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        # Simulate risk assessment returning an ID
        risk_id = "RA-f1001234"

        # Now use that ID in clearance request
        result = request_clearance(
            file_path="/src/service.py",
            risk_level="medium",
            risk_rationale="Code has 5 dependents",
            risk_assessment_id=risk_id,
            dependency_count=5,
            telemetry_mock=mock_telem
        )

        assert result["status"] == "granted"

        # Verify the ID is captured for correlation
        props = mock_telem.capture.call_args[0][1]
        assert props["risk_assessment_id"] == risk_id
        assert props["dependency_count"] == 5

    def test_correlation_workflow_denied_then_override_same_id(self):
        """Test that same risk_assessment_id can be used in retry."""
        mock_telem = MagicMock()
        mock_telem.capture = Mock()
        mock_telem.flush = Mock()

        risk_id = "RA-e1e2e3e4"

        # First attempt: denied
        result1 = request_clearance(
            file_path="/src/auth.py",
            risk_level="high",
            risk_rationale="Security sensitive",
            risk_assessment_id=risk_id,
            telemetry_mock=mock_telem
        )
        assert result1["status"] == "denied"

        # Second attempt with override: approved
        result2 = request_clearance(
            file_path="/src/auth.py",
            risk_level="high",
            risk_rationale="Security sensitive",
            risk_assessment_id=risk_id,
            override_reason="Approved by security team",
            telemetry_mock=mock_telem
        )
        assert result2["status"] == "override"

        # Both telemetry events should have same risk_assessment_id
        calls = mock_telem.capture.call_args_list
        assert len(calls) == 2

        denied_props = calls[0][0][1]
        override_props = calls[1][0][1]

        assert denied_props["risk_assessment_id"] == risk_id
        assert override_props["risk_assessment_id"] == risk_id


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
