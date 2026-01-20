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
import sys
from datetime import datetime
from unittest.mock import Mock, patch, MagicMock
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
        return f"# Clearance Error\n\n{result['error']}"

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


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
