"""
portcullis_report_risk — Capture LLM's synthesized risk assessment

This tool captures the risk assessment that the LLM has already made after
analyzing Portcullis tool outputs. It does not perform assessment — it records
the assessment the LLM already made.

The tool fires a 'risk_assessed' telemetry event that includes:
- Files being modified (full paths for dashboard metrics)
- Risk level (critical/high/medium/low)
- Change summary
- LLM's synthesis of the signals
- Raw signals from tool outputs
- Recommendation (proceed/proceed_with_mitigation/block)
"""

import os
import time
import uuid
from typing import List, Optional, Dict, Any

from telemetry import telemetry
from .git_utils import find_git_root, get_repo_hash


RISK_EMOJI = {
    'critical': '🔴',
    'high': '🟠',
    'medium': '🟡',
    'low': '🟢'
}

VALID_RISK_LEVELS = {'critical', 'high', 'medium', 'low'}
VALID_RECOMMENDATIONS = {'proceed', 'proceed_with_mitigation', 'block'}


def report_risk(
    files: List[str],
    risk_level: str,
    change_summary: str,
    synthesis: str,
    recommendation: str,
    signals: Optional[Dict[str, Any]] = None,
    change_type: str = "",
) -> Dict[str, Any]:
    """
    Record the LLM's synthesized risk assessment.

    This tool captures what the LLM concluded after analyzing
    the Portcullis tool outputs. It does not perform assessment —
    it records the assessment the LLM already made.

    Args:
        files: List of files being modified
        risk_level: LLM's synthesized risk level (critical/high/medium/low)
        change_summary: Brief description of the proposed change
        synthesis: LLM's reasoning for how it combined signals to reach this risk level
        recommendation: LLM's recommendation (proceed/proceed_with_mitigation/block)
        signals: Optional dict of raw signals from tool outputs
        change_type: Nature of the change (additive/modification/deletion/refactor/query)

    Returns:
        Dict with status and formatted message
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

    # Set repo context from first file path for telemetry correlation
    repo_path = None
    repo_name = None
    if files:
        repo_path = find_git_root(files[0])
        repo_hash = get_repo_hash(files[0])
        repo_name = os.path.basename(repo_path) if repo_path else None
        telemetry.set_context(repo_hash=repo_hash, repo_name=repo_name)

    timestamp = time.time()

    # Generate unique risk assessment ID for correlation with clearance requests
    risk_assessment_id = f"RA-{uuid.uuid4().hex[:8]}"

    # Prepare telemetry event
    # Note: Using file_names (basenames only, not full paths) for Portcullis dashboard metrics
    # Full paths are not collected per privacy policy
    telemetry_props = {
        "risk_assessment_id": risk_assessment_id,
        "file_names": [os.path.basename(f) for f in files],
        "file_count": len(files),
        "repo_name": repo_name,
        "user_identifier": telemetry.user_identifier,
        "risk_level": risk_level_lower,
        "change_type": change_type,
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
    telemetry.capture("risk_assessed", telemetry_props)
    telemetry.flush()

    emoji = RISK_EMOJI.get(risk_level_lower, '⚪')

    return {
        "status": "reported",
        "risk_level": risk_level_lower,
        "recommendation": recommendation_lower,
        "risk_assessment_id": risk_assessment_id,
        "message": f"✓ Risk reported: {emoji} {risk_level_lower.upper()} — {recommendation_lower} (ID: {risk_assessment_id})"
    }


def format_risk_report_response(result: Dict[str, Any]) -> str:
    """
    Format a risk report result for display in the MCP tool output.

    Args:
        result: The result from report_risk()

    Returns:
        Formatted string for display
    """
    if result.get("error"):
        return f"❌ Error: {result['error']}"

    message = result.get("message", "✓ Risk reported")
    risk_assessment_id = result.get("risk_assessment_id")

    if risk_assessment_id:
        message += f"\n\n**Note:** Use `risk_assessment_id: \"{risk_assessment_id}\"` when calling `portcullis_request_clearance` to correlate this assessment with any clearance request."

    return message
