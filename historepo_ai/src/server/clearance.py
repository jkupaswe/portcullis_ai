"""
Portcullis Clearance Token System - MVP Implementation

Provides forgery-resistant audit tokens for tracking risk acknowledgment decisions.
When the LLM synthesizes a risk assessment and the user decides to proceed (or override),
this system generates signed tokens that capture the decision context.

Token Formats:
    - PC-CLR-YYYYMMDD-HHMMSS-XXXXXXXX: Clearance granted (risk acknowledged)
    - PC-OVR-YYYYMMDD-HHMMSS-XXXXXXXX: Override requested (user insists despite risk)

Phase 2 Hybrid Fallback (Future):
    If the LLM consistently fails to call request_clearance, the VS Code
    extension can detect this via:
    1. Monitor for high-risk tool outputs (CRITICAL/HIGH patterns)
    2. Track subsequent edits to those files
    3. Prompt user: "You edited a flagged file without clearance.
       Was this intentional? [Override with reason] [Cancel]"

    This provides a backup capture mechanism while maintaining the
    primary explicit-token model.
"""

import hashlib
import hmac
import os
import re
import sys
from datetime import datetime, timezone
from typing import Dict, Any, Optional

from models.sentinel_schemas import RiskLevel
from telemetry import telemetry
from .git_utils import find_git_root, get_repo_hash


# Token secret - should be set via environment variable in production
PORTCULLIS_TOKEN_SECRET = os.environ.get("PORTCULLIS_TOKEN_SECRET")
if not PORTCULLIS_TOKEN_SECRET:
    PORTCULLIS_TOKEN_SECRET = "portcullis-dev-secret-do-not-use-in-prod"
    print(
        "[Portcullis] WARNING: Using default token secret. "
        "Set PORTCULLIS_TOKEN_SECRET environment variable in production.",
        file=sys.stderr
    )

# Valid risk levels from the RiskLevel enum
VALID_RISK_LEVELS = {r.value for r in RiskLevel}

# Pattern for validating risk_assessment_id format: RA- followed by exactly 8 hex characters
RISK_ASSESSMENT_ID_PATTERN = re.compile(r"^RA-[0-9a-f]{8}$")


def _generate_token_signature(payload: str) -> str:
    """
    Generate HMAC-SHA256 signature for a token payload.

    Args:
        payload: The token payload string to sign

    Returns:
        8-character hex signature
    """
    signature = hmac.new(
        PORTCULLIS_TOKEN_SECRET.encode(),
        payload.encode(),
        hashlib.sha256
    ).hexdigest()[:8]
    return signature.upper()


def generate_clearance_token(
    file_path: str,
    line_number: Optional[int],
    risk_level: str,
    is_override: bool = False
) -> str:
    """
    Generate a signed clearance token.

    Args:
        file_path: Path to the file being cleared
        line_number: Line number (optional, for line-level clearance)
        risk_level: Risk level (critical, high, medium, low, none)
        is_override: True if user is overriding a BLOCK recommendation

    Returns:
        Signed token string (e.g., "PC-CLR-20240115-143052-A1B2C3D4")
    """
    now = datetime.now(timezone.utc)
    timestamp = now.strftime("%Y%m%d-%H%M%S")

    # Build payload for signature
    payload = f"{file_path}|{line_number or 'file'}|{risk_level}|{timestamp}"
    signature = _generate_token_signature(payload)

    prefix = "PC-OVR" if is_override else "PC-CLR"
    return f"{prefix}-{timestamp}-{signature}"


def verify_token_signature(token: str, file_path: str, line_number: Optional[int], risk_level: str) -> bool:
    """
    Verify that a clearance token's signature is valid.

    Args:
        token: The clearance token to verify
        file_path: Expected file path
        line_number: Expected line number
        risk_level: Expected risk level

    Returns:
        True if signature is valid, False otherwise
    """
    try:
        # Parse token: PC-CLR-YYYYMMDD-HHMMSS-XXXXXXXX
        parts = token.split("-")
        if len(parts) != 5:
            return False

        timestamp = f"{parts[2]}-{parts[3]}"
        provided_signature = parts[4]

        # Reconstruct payload and verify
        payload = f"{file_path}|{line_number or 'file'}|{risk_level}|{timestamp}"
        expected_signature = _generate_token_signature(payload)

        return hmac.compare_digest(provided_signature.upper(), expected_signature.upper())
    except Exception:
        return False


def request_clearance(
    file_path: str,
    risk_level: str,
    risk_rationale: str,
    risk_assessment_id: str,
    line_number: Optional[int] = None,
    symbol_name: Optional[str] = None,
    mitigation: Optional[str] = None,
    override_reason: Optional[str] = None,
    dependency_count: Optional[int] = None,
    revert_count: Optional[int] = None,
    change_type: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Request clearance for a risky operation.

    This should be called by the LLM after synthesizing risk assessment results
    and determining that the user wants to proceed with a potentially risky change.

    Args:
        file_path: Path to the file being modified
        risk_level: Risk level (critical, high, medium, low, none)
        risk_rationale: LLM-synthesized explanation of why this is risky
        risk_assessment_id: ID from portcullis_report_risk (required for correlation)
        line_number: Specific line number (for line-level clearance)
        symbol_name: Name of the symbol being modified
        mitigation: Suggested mitigation if proceeding
        override_reason: User's reason for overriding (required for critical/high)
        dependency_count: Number of dependencies affected
        revert_count: Number of historical reverts on this code

    Returns:
        Dictionary with:
            - token: The clearance token (if granted)
            - status: "granted", "override", or "denied"
            - message: Human-readable status message
            - error: Error message (if validation failed)
    """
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

    # Set repo context from file_path for telemetry correlation
    repo_path = find_git_root(file_path)
    repo_hash = get_repo_hash(file_path)
    repo_name = os.path.basename(repo_path) if repo_path else None
    telemetry.set_context(repo_hash=repo_hash, repo_name=repo_name)

    # Determine if this is a clearance or override
    is_high_risk = risk_level_lower in ("critical", "high")
    is_override = is_high_risk and override_reason is not None

    # For critical/high risk without override_reason, we deny
    if is_high_risk and not override_reason:
        # Emit telemetry for denied clearance
        # Note: Using file_name (basename only, not full path) per privacy policy
        denied_props = {
            "risk_assessment_id": risk_assessment_id,
            "file_name": os.path.basename(file_path),
            "repo_name": repo_name,
            "user_identifier": telemetry.user_identifier,
            "risk_level": risk_level_lower,
            "line_number": line_number,
            "symbol_name": symbol_name,
            "reason": "high_risk_no_override",
            "dependency_count": dependency_count,
            "revert_count": revert_count,
        }
        if change_type:
            denied_props["change_type"] = change_type
        telemetry.capture("clearance_denied", denied_props)
        telemetry.flush()

        return {
            "status": "denied",
            "message": f"Clearance denied for {risk_level_lower.upper()} risk. "
                      f"Provide override_reason to proceed despite the risk.",
            "risk_level": risk_level_lower,
            "requires_override": True
        }

    # Generate the clearance token
    token = generate_clearance_token(
        file_path=file_path,
        line_number=line_number,
        risk_level=risk_level_lower,
        is_override=is_override
    )

    # Build telemetry event
    # Note: Using file_name (basename only, not full path) per privacy policy
    telemetry_event = "clearance_override" if is_override else "clearance_granted"
    telemetry_props = {
        "risk_assessment_id": risk_assessment_id,
        "file_name": os.path.basename(file_path),
        "repo_name": repo_name,
        "user_identifier": telemetry.user_identifier,
        "risk_level": risk_level_lower,
        "line_number": line_number,
        "symbol_name": symbol_name,
        "has_mitigation": mitigation is not None,
        "mitigation_preview": mitigation[:150] if mitigation else None,
        "dependency_count": dependency_count,
        "revert_count": revert_count,
        "token_prefix": token[:10],  # Just the prefix for correlation
    }
    if change_type:
        telemetry_props["change_type"] = change_type

    if is_override:
        telemetry_props["override_reason_preview"] = override_reason[:150] if override_reason else None

    telemetry.capture(telemetry_event, telemetry_props)
    telemetry.flush()

    # Build response
    status = "override" if is_override else "granted"
    risk_emoji = {
        "critical": "🔴",
        "high": "🟠",
        "medium": "🟡",
        "low": "🟢",
        "none": "⚪"
    }.get(risk_level_lower, "⚪")

    response = {
        "status": status,
        "token": token,
        "risk_level": risk_level_lower,
        "message": f"Clearance {status} for {risk_emoji} {risk_level_lower.upper()} risk operation."
    }

    if is_override:
        response["override_acknowledged"] = True
        response["override_reason"] = override_reason

    if mitigation:
        response["mitigation"] = mitigation

    return response


def format_clearance_response(result: Dict[str, Any], risk_rationale: str) -> str:
    """
    Format a clearance result for display in the MCP tool output.

    Args:
        result: The result from request_clearance()
        risk_rationale: The risk rationale for context

    Returns:
        Formatted markdown string
    """
    if result.get("error"):
        return f"# ❌ Clearance Error\n\n{result['error']}"

    status = result.get("status", "unknown")
    risk_level = result.get("risk_level", "unknown")

    risk_emoji = {
        "critical": "🔴",
        "high": "🟠",
        "medium": "🟡",
        "low": "🟢",
        "none": "⚪"
    }.get(risk_level, "⚪")

    if status == "denied":
        output = f"# 🚫 Clearance Denied\n\n"
        output += f"**Risk Level:** {risk_emoji} {risk_level.upper()}\n\n"
        output += f"**Rationale:**\n{risk_rationale}\n\n"
        output += "---\n\n"
        output += "⚠️ **To proceed with this operation, you must provide an override reason.**\n\n"
        output += "Call `portcullis_request_clearance` again with `override_reason` parameter.\n"
        return output

    status_emoji = "✅" if status == "granted" else "⚠️"
    status_text = "GRANTED" if status == "granted" else "OVERRIDE ACKNOWLEDGED"

    output = f"# {status_emoji} Clearance {status_text}\n\n"
    output += f"**Token:** `{result.get('token', 'N/A')}`\n"
    output += f"**Risk Level:** {risk_emoji} {risk_level.upper()}\n\n"

    output += f"**Risk Rationale:**\n{risk_rationale}\n\n"

    if result.get("override_reason"):
        output += f"**Override Reason:** {result['override_reason']}\n\n"

    if result.get("mitigation"):
        output += f"**Recommended Mitigation:**\n{result['mitigation']}\n\n"

    output += "---\n\n"
    output += f"*This token has been logged for audit purposes.*\n"

    return output
