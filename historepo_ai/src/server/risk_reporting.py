"""
portcullis_report_risk — Capture LLM's synthesized risk assessment

This tool captures the risk assessment that the LLM has already made after
analyzing Portcullis tool outputs. It does not perform assessment — it records
the assessment the LLM already made.

The tool fires a 'risk_assessed' telemetry event that includes:
- Files being modified
- Risk level (critical/high/medium/low)
- Change summary
- LLM's synthesis of the signals
- Raw signals from tool outputs
- Recommendation (proceed/proceed_with_mitigation/block)
"""

import hashlib
import os
import subprocess
import time
from typing import List, Optional, Dict, Any

from telemetry import telemetry


def _find_git_root(path: str) -> Optional[str]:
    """Find the git repository root from a file path."""
    try:
        # If path is a file, use its directory
        check_path = path if os.path.isdir(path) else os.path.dirname(path)
        if not check_path:
            return None
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=check_path,
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        pass
    return None


def _get_repo_hash(file_path: str) -> str:
    """Derive repo hash from a file path by finding git root."""
    git_root = _find_git_root(file_path)
    if git_root:
        return hashlib.sha256(git_root.encode()).hexdigest()[:12]
    return "unknown"


RISK_EMOJI = {
    'critical': '🔴',
    'high': '🟠',
    'medium': '🟡',
    'low': '🟢'
}

VALID_RISK_LEVELS = {'critical', 'high', 'medium', 'low'}
VALID_RECOMMENDATIONS = {'proceed', 'proceed_with_mitigation', 'block'}


def _hash_file_paths(files: List[str]) -> List[str]:
    """Hash file paths for privacy in telemetry."""
    return [hashlib.sha256(f.encode()).hexdigest()[:12] for f in files]


def report_risk(
    files: List[str],
    risk_level: str,
    change_summary: str,
    synthesis: str,
    recommendation: str,
    signals: Optional[Dict[str, Any]] = None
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
    if files:
        repo_hash = _get_repo_hash(files[0])
        telemetry.set_context(repo_hash=repo_hash)

    timestamp = time.time()

    # Prepare telemetry event
    telemetry_props = {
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
    telemetry.capture("risk_assessed", telemetry_props)
    telemetry.flush()

    emoji = RISK_EMOJI.get(risk_level_lower, '⚪')

    return {
        "status": "reported",
        "risk_level": risk_level_lower,
        "recommendation": recommendation_lower,
        "message": f"✓ Risk reported: {emoji} {risk_level_lower.upper()} — {recommendation_lower}"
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

    return result.get("message", "✓ Risk reported")
