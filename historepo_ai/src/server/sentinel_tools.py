"""
History Sentinel MCP Tools - AI Suggestion Guardrail Interface.

Exposes the History Sentinel capabilities to AI agents via MCP protocol:
- analyze_patch_risk: Check if a proposed change has been reverted before
- get_symbol_risk_profile: Get historical volatility of a symbol
- check_zombie_pattern: Detect if a change reintroduces previously reverted logic
"""
from typing import Dict, List, Any, Optional
from mcp.types import Tool, TextContent
from datetime import datetime

from telemetry import telemetry

# Import sentinel services
from models.sentinel_schemas import RevertType
from services.sentinel import (
    HistoricalSentinelService,
    RevertEvent,
    OscillationMetrics,
    RiskAssessment,
    RiskLevel
)


def get_sentinel_tools() -> List[Tool]:
    """Return list of History Sentinel MCP tools."""
    return [
        # ============== Core Risk Analysis Tools ==============
        Tool(
            name="analyze_patch_risk",
            description="""Analyze a proposed code change for historical risk patterns.

This is the primary guardrail tool. It checks:
- Has this exact change been reverted before? (Zombie Detection)
- Does this modify high-oscillation code? (Volatility Warning)
- Are there similar past reverts? (Pattern Matching)
- What is the historical context from commit messages?

Use BEFORE applying any code suggestion to prevent reintroducing bugs.

Returns a risk assessment with:
- Risk level (CRITICAL, HIGH, MEDIUM, LOW, NONE)
- Historical reverts affecting this code
- Oscillation index for modified symbols
- LLM-generated insight about the change
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file being modified"
                    },
                    "diff_content": {
                        "type": "string",
                        "description": "Unified diff of the proposed change"
                    },
                    "symbol_name": {
                        "type": "string",
                        "description": "Specific symbol being modified (optional)"
                    },
                    "commit_message": {
                        "type": "string",
                        "description": "Proposed commit message (optional, helps context)"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Repository path",
                        "default": "."
                    }
                },
                "required": ["file_path", "diff_content"]
            }
        ),
        
        Tool(
            name="get_symbol_risk_profile",
            description="""Get the complete risk profile for a specific symbol.

Shows:
- Oscillation index (how frequently it changes)
- Revert history (times it was reverted and why)
- Stability score (based on temporal analysis)
- Last modification context
- Dependents that would be affected

Use to understand if a symbol is "safe" to modify.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol_name": {
                        "type": "string",
                        "description": "Name of the symbol (function, class, method)"
                    },
                    "file_path": {
                        "type": "string",
                        "description": "File containing the symbol (optional)"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Repository path",
                        "default": "."
                    }
                },
                "required": ["symbol_name"]
            }
        ),
        
        Tool(
            name="check_zombie_pattern",
            description="""Check if a proposed change reintroduces previously reverted code.
            
            Detects "zombie code" - patterns that were removed/reverted in the past
            but are being reintroduced. This helps prevent repeating past mistakes.
            
            Accepts either a unified diff (diff_content) or the new code content (new_code).
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file being modified"
                    },
                    "diff_content": {
                        "type": "string",
                        "description": "The proposed unified diff content"
                    },
                    "new_code": {
                        "type": "string",
                        "description": "The new code content (alternative to diff_content)"
                    }
                },
                "required": ["file_path"]
            }
        ),

        Tool(
            name="get_revert_history",
            description="""Get the complete revert history for a file or symbol.

Shows all reverts that affected the specified code, including:
- When the revert happened
- What was the original commit
- Why it was reverted (from commit message)
- Who authored the revert
- Whether the revert was itself reverted

Use to understand the "trauma history" of code before modifying it.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file"
                    },
                    "symbol_name": {
                        "type": "string",
                        "description": "Specific symbol (optional)"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum reverts to return",
                        "default": 20
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Repository path",
                        "default": "."
                    }
                },
                "required": ["file_path"]
            }
        ),
        
        Tool(
            name="get_chestertons_fences",
            description="""Identify potential "Chesterton's Fences" in the codebase.

A Chesterton's Fence is code that appears unnecessary but exists for
a specific historical reason (often to prevent a past bug).

Identifies code that:
- Was added after a bug fix or revert
- Has comments mentioning bugs/issues
- Has unusually defensive patterns
- Was touched during incident response

Use before removing or simplifying "redundant" code.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file to analyze"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Repository path",
                        "default": "."
                    }
                },
                "required": ["file_path"]
            }
        ),
        
        Tool(
            name="validate_refactor_safety",
            description="""Validate if a refactoring is safe based on historical patterns.

Checks:
- Has similar refactoring been attempted and reverted?
- Are the affected symbols stable or volatile?
- What is the blast radius (dependents)?
- Are there any Chesterton's Fences being removed?

Use before any significant refactoring operation.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "File being refactored"
                    },
                    "refactor_type": {
                        "type": "string",
                        "enum": ["rename", "move", "extract", "inline", "simplify", "other"],
                        "description": "Type of refactoring"
                    },
                    "affected_symbols": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Symbols affected by the refactor"
                    },
                    "diff_content": {
                        "type": "string",
                        "description": "Proposed diff (optional)"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Repository path",
                        "default": "."
                    }
                },
                "required": ["file_path", "refactor_type"]
            }
        )
    ]


async def handle_sentinel_tool(
    name: str,
    arguments: Dict[str, Any],
    sentinel_service: HistoricalSentinelService
) -> List[TextContent]:
    """Handle History Sentinel tool invocations."""
    
    # ============== analyze_patch_risk ==============
    if name == "analyze_patch_risk":
        file_path = arguments["file_path"]
        diff_content = arguments["diff_content"]
        symbol_name = arguments.get("symbol_name")
        commit_message = arguments.get("commit_message", "")

        # Get risk assessment
        assessment = await sentinel_service.analyze_patch_risk(
            file_path=file_path,
            diff_content=diff_content,
            symbol_name=symbol_name,
            proposed_message=commit_message
        )

        # Track risk assessment via telemetry
        signal_scores = {sig.name: sig.value for sig in assessment.signals} if assessment.signals else {}
        telemetry.risk_assessed(
            risk_level=assessment.risk_level.name.lower(),
            risk_score=assessment.risk_score,
            action="block" if assessment.risk_level.name in ("CRITICAL", "HIGH") else "warn" if assessment.risk_level.name == "MEDIUM" else "allow",
            signals=signal_scores,
            dependency_count=assessment.graph_context.get("direct_dependents") if assessment.graph_context else None,
            revert_count=len(assessment.historical_reverts) if assessment.historical_reverts else 0
        )
        telemetry.flush()  # Ensure risk assessment is sent immediately

        # Format output based on risk level
        output = _format_risk_assessment(assessment)

        return [TextContent(type="text", text=output)]
    
    # ============== get_symbol_risk_profile ==============
    elif name == "get_symbol_risk_profile":
        symbol_name = arguments["symbol_name"]
        file_path = arguments.get("file_path")
        
        profile = await sentinel_service.get_symbol_risk_profile(
            symbol_name=symbol_name,
            file_path=file_path
        )
        
        if not profile:
            return [TextContent(
                type="text",
                text=f"No risk profile found for symbol `{symbol_name}`.\n\n"
                     f"The symbol may not be tracked or doesn't exist in the analyzed commits."
            )]
        
        output = _format_symbol_risk_profile(profile)
        return [TextContent(type="text", text=output)]
    
    # ============== check_zombie_pattern ==============
    elif name == "check_zombie_pattern":
        file_path = arguments.get("file_path", "")
        # Handle both "new_code" and "diff_content" as input
        diff_content = arguments.get("diff_content") or arguments.get("new_code", "")
        
        result = await sentinel_service.check_zombie_pattern(
            file_path=file_path,
            diff_content=diff_content
        )
        
        return [TextContent(
            type="text",
            text=_format_zombie_check(result)
        )]
    
    # ============== get_revert_history ==============
    elif name == "get_revert_history":
        file_path = arguments["file_path"]
        symbol_name = arguments.get("symbol_name")
        limit = arguments.get("limit", 20)
        
        reverts = await sentinel_service.get_revert_history(
            file_path=file_path,
            symbol_name=symbol_name,
            limit=limit
        )
        
        if not reverts:
            target = f"`{symbol_name}` in " if symbol_name else ""
            return [TextContent(
                type="text",
                text=f"✅ No reverts found for {target}`{file_path}`.\n\n"
                     f"This code has a clean history with no recorded reverts."
            )]
        
        output = _format_revert_history(reverts, file_path, symbol_name)
        return [TextContent(type="text", text=output)]
    
    # ============== get_chestertons_fences ==============
    elif name == "get_chestertons_fences":
        file_path = arguments["file_path"]
        
        fences = await sentinel_service.find_chestertons_fences(file_path)
        
        if not fences:
            return [TextContent(
                type="text",
                text=f"No obvious Chesterton's Fences detected in `{file_path}`.\n\n"
                     f"This doesn't mean the code is safe to remove—always check "
                     f"commit history and tests before simplifying."
            )]
        
        output = _format_chestertons_fences(fences, file_path)
        return [TextContent(type="text", text=output)]
    
    # ============== validate_refactor_safety ==============
    elif name == "validate_refactor_safety":
        file_path = arguments["file_path"]
        refactor_type = arguments["refactor_type"]
        affected_symbols = arguments.get("affected_symbols", [])
        diff_content = arguments.get("diff_content")
        
        validation = await sentinel_service.validate_refactor_safety(
            file_path=file_path,
            refactor_type=refactor_type,
            affected_symbols=affected_symbols,
            diff_content=diff_content
        )
        
        output = _format_refactor_validation(validation)
        return [TextContent(type="text", text=output)]
    
    return [TextContent(type="text", text=f"Unknown sentinel tool: {name}")]


# ============== Formatting Helpers ==============

def _format_risk_assessment(assessment: RiskAssessment) -> str:
    """Format a risk assessment for display."""
    
    # Risk level emoji and header
    risk_headers = {
        RiskLevel.CRITICAL: "# 🚨 CRITICAL RISK DETECTED",
        RiskLevel.HIGH: "# ⚠️ HIGH RISK WARNING",
        RiskLevel.MEDIUM: "# 🟡 MEDIUM RISK",
        RiskLevel.LOW: "# 🟢 LOW RISK",
        RiskLevel.NONE: "# ✅ NO RISK DETECTED"
    }
    
    output = f"{risk_headers.get(assessment.risk_level, '# Risk Assessment')}\n\n"
    output += f"**Risk Score:** {assessment.risk_score:.2f}/1.00\n"
    output += f"**File:** `{assessment.file_path}`\n"
    
    if assessment.symbol_name:
        output += f"**Symbol:** `{assessment.symbol_name}`\n"
    
    output += "\n---\n\n"
    
    # Historical context
    if assessment.historical_reverts:
        output += "## 📜 Historical Reverts\n\n"
        output += "This code has been reverted before:\n\n"
        
        for revert in assessment.historical_reverts[:5]:
            output += f"### Revert: `{revert.revert_commit[:8]}`\n"
            output += f"- **Original commit:** `{revert.original_commit[:8]}`\n"
            output += f"- **Date:** {revert.timestamp.strftime('%Y-%m-%d')}\n"
            output += f"- **Reason:** {revert.reason or 'Not specified'}\n"
            if revert.keywords:
                output += f"- **Keywords:** {', '.join(revert.keywords)}\n"
            output += "\n"
    
    # Zombie detection
    if assessment.zombie_detected:
        output += "## 🧟 ZOMBIE PATTERN DETECTED\n\n"
        output += "**This change reintroduces previously reverted logic!**\n\n"
        output += f"- **Original reverted commit:** `{assessment.zombie_source_commit[:8]}`\n"
        output += f"- **Structural similarity:** {assessment.zombie_similarity:.0%}\n"
        output += "\n⚠️ **Action Required:** Verify this change doesn't reintroduce the original bug.\n\n"
    
    # Oscillation warning
    if assessment.oscillation_index > 0.5:
        output += "## 📊 High Oscillation Warning\n\n"
        output += f"**Oscillation Index:** {assessment.oscillation_index:.2f}\n\n"
        output += "This code changes frequently, suggesting:\n"
        output += "- Unclear requirements\n"
        output += "- Ongoing debugging\n"
        output += "- Technical debt\n\n"
    
    # LLM insight
    if assessment.llm_insight:
        output += "## 💡 AI Analysis\n\n"
        output += f"{assessment.llm_insight}\n\n"
    
    # Recommendations
    if assessment.recommendations:
        output += "## 📋 Recommendations\n\n"
        for rec in assessment.recommendations:
            output += f"- {rec}\n"
        output += "\n"
    
    # Graph context
    if assessment.graph_context:
        output += "## 🔗 Dependency Context\n\n"
        output += f"- **Direct dependents:** {assessment.graph_context.get('direct_dependents', 0)}\n"
        output += f"- **Transitive impact:** {assessment.graph_context.get('transitive_impact', 0)} symbols\n"
        
        if assessment.graph_context.get('affected_files'):
            output += f"- **Affected files:** {', '.join(assessment.graph_context['affected_files'][:5])}\n"
    
    return output


def _format_symbol_risk_profile(profile: Dict[str, Any]) -> str:
    """Format a symbol risk profile."""
    
    output = f"# 📊 Risk Profile: `{profile['symbol_name']}`\n\n"
    output += f"**File:** `{profile.get('file_path', 'Unknown')}`\n\n"
    
    # Risk metrics
    output += "## Metrics\n\n"
    output += f"| Metric | Value | Status |\n"
    output += f"|--------|-------|--------|\n"
    
    osc = profile.get('oscillation_index', 0)
    osc_status = "🔴 High" if osc > 0.7 else "🟡 Medium" if osc > 0.4 else "🟢 Low"
    output += f"| Oscillation Index | {osc:.2f} | {osc_status} |\n"
    
    stab = profile.get('stability_score', 1.0)
    stab_status = "🟢 Stable" if stab > 0.7 else "🟡 Moderate" if stab > 0.4 else "🔴 Volatile"
    output += f"| Stability Score | {stab:.2f} | {stab_status} |\n"
    
    reverts = profile.get('revert_count', 0)
    rev_status = "🔴 Multiple" if reverts > 2 else "🟡 Some" if reverts > 0 else "🟢 None"
    output += f"| Reverts | {reverts} | {rev_status} |\n"
    
    mods = profile.get('modification_count', 0)
    output += f"| Total Modifications | {mods} | - |\n"
    
    output += "\n"
    
    # Revert history summary
    if profile.get('reverts'):
        output += "## Revert History\n\n"
        for rev in profile['reverts'][:3]:
            output += f"- `{rev['revert_commit']}`: {rev.get('reason', 'No reason specified')}\n"
        output += "\n"
    
    # Dependents
    if profile.get('dependents'):
        output += f"## Dependents ({len(profile['dependents'])})\n\n"
        for dep in profile['dependents'][:10]:
            output += f"- `{dep}`\n"
        if len(profile['dependents']) > 10:
            output += f"- ... and {len(profile['dependents']) - 10} more\n"
        output += "\n"
    
    return output


def _format_zombie_check(result: Dict[str, Any]) -> str:
    """Format zombie pattern check result."""
    reverts_checked = result.get("reverts_checked", 0)
    deletions_scanned = result.get("deletions_scanned", False)
    
    if result.get("is_zombie"):
        output = f"# ⚠️ Zombie Pattern Detected!\n\n"
        output += f"**Risk Level:** {result.get('risk_level', 'unknown').upper()}\n\n"
        output += result.get("message", "") + "\n\n"
        
        patterns = result.get("patterns", [])
        if patterns:
            output += "## Matching Patterns\n\n"
            for i, pattern in enumerate(patterns, 1):
                output += f"### Pattern {i}\n"
                output += f"- **Similarity:** {pattern.get('similarity_score', 0):.0%}\n"
                output += f"- **Explanation:** {pattern.get('explanation', 'N/A')}\n"
                
                detection_method = pattern.get("detection_method", "revert_match")
                output += f"- **Detection Method:** {detection_method}\n"
                
                revert = pattern.get("original_revert")
                if revert:
                    output += f"- **Original Revert:** `{revert.get('revert_commit', '')[:8]}`\n"
                    output += f"- **Reason:** {revert.get('reason', 'Unknown')}\n"
                output += "\n"
        
        output += f"\n---\n"
        output += f"*Checked against {reverts_checked} formal revert(s)*\n"
        if deletions_scanned:
            output += f"*Also scanned recent commit history for similar deleted code*\n"
        return output
    else:
        output = "# ✅ No Zombie Pattern Detected\n\n"
        output += "The proposed code does not match any previously deleted or reverted logic.\n\n"
        
        output += "## What Was Checked\n\n"
        output += f"- **Formal reverts in history:** {reverts_checked}\n"
        if deletions_scanned:
            output += f"- **Recent deletions scanned:** Yes (looking for similar code)\n"
        
        if reverts_checked > 0:
            # Show which files were affected by reverts
            note = result.get("note", "")
            if note:
                output += f"\n**Note:** {note}\n"
            
            output += "\n### Why No Match?\n\n"
            output += "Possible reasons:\n"
            output += "- The file you're modifying wasn't affected by any known reverts\n"
            output += "- The code you're adding is structurally different from reverted code\n"
            output += "- Similarity score was below the 60% threshold\n"
        else:
            output += "\n⚠️ **Note:** No reverts were found in this repository's history.\n"
        
        output += "\n**Reminder:** This check uses structural hashing and similarity analysis. "
        output += "The code may still be problematic for other reasons—always review historical context.\n"
        return output

def _format_oscillation_report(report: Dict[str, Any]) -> str:
    """Format oscillation report."""
    
    output = f"# 📊 Oscillation Report\n\n"
    output += f"**Time Window:** Last {report.get('time_window_days', 30)} days\n"
    output += f"**Threshold:** {report.get('threshold', 0.5)}\n\n"
    
    # High oscillation files
    if report.get('oscillating_files'):
        output += "## 🔥 High-Oscillation Files\n\n"
        output += "| File | Oscillation | Changes | Authors |\n"
        output += "|------|-------------|---------|----------|\n"
        
        for file in report['oscillating_files'][:15]:
            output += f"| `{file['path']}` | {file['oscillation']:.2f} | "
            output += f"{file['change_count']} | {file['author_count']} |\n"
        output += "\n"
    
    # High oscillation symbols
    if report.get('oscillating_symbols'):
        output += "## ⚡ High-Oscillation Symbols\n\n"
        output += "| Symbol | File | Oscillation | Changes |\n"
        output += "|--------|------|-------------|----------|\n"
        
        for sym in report['oscillating_symbols'][:15]:
            output += f"| `{sym['name']}` | `{sym['file']}` | "
            output += f"{sym['oscillation']:.2f} | {sym['change_count']} |\n"
        output += "\n"
    
    # Revert wars
    if report.get('revert_wars'):
        output += "## ⚔️ Revert Wars\n\n"
        output += "Code that has been reverted and un-reverted:\n\n"
        
        for war in report['revert_wars'][:5]:
            output += f"### `{war['file']}`\n"
            output += f"- Reverted {war['revert_count']} times\n"
            output += f"- Participants: {', '.join(war['authors'])}\n\n"
    
    if not any([report.get('oscillating_files'), 
                report.get('oscillating_symbols'),
                report.get('revert_wars')]):
        output += "✅ No significant oscillation detected in the specified time window.\n"
    
    return output


def _format_revert_history(reverts: List[RevertEvent], file_path: str, symbol_name: Optional[str]) -> str:
    """Format revert history."""
    
    target = f"`{symbol_name}` in " if symbol_name else ""
    output = f"# 📜 Revert History for {target}`{file_path}`\n\n"
    output += f"Found **{len(reverts)}** reverts affecting this code:\n\n"
    
    for i, revert in enumerate(reverts, 1):
        status_emoji = "🔄" if revert.revert_type == RevertType.REVERT_OF_REVERT else "↩️"
        output += f"## {status_emoji} {i}. Revert `{revert.revert_commit[:8]}`\n\n"
        output += f"- **Date:** {revert.timestamp.strftime('%Y-%m-%d %H:%M')}\n"
        output += f"- **Author:** {revert.author}\n"
        output += f"- **Target commit:** `{revert.target_commit[:8]}`\n"
        
        if revert.reason:
            output += f"- **Reason:** {revert.reason}\n"
        
        if revert.affected_files:
            output += f"- **Affected files:** {len(revert.affected_files)}\n"
        
        if revert.affected_symbols:
            output += f"- **Affected symbols:** {len(revert.affected_symbols)}\n"
        
        if revert.similarity_score < 1.0:
            output += f"- **Similarity:** {revert.similarity_score:.0%}\n"
        
        output += "\n"
    
    return output


def _format_chestertons_fences(fences: List[Dict[str, Any]], file_path: str) -> str:
    """Format Chesterton's Fences report."""

    output = f"# 🚧 Chesterton's Fences in `{file_path}`\n\n"
    output += "The following code may exist for non-obvious historical reasons:\n\n"

    for fence in fences:
        # Get code snippet - service returns 'code' key
        code = fence.get('code', '')
        if not code:
            code_preview = "(no code available)"
        elif not code.strip():
            code_preview = "(whitespace only)"
        else:
            code_preview = code[:50] + "..." if len(code) > 50 else code
        output += f"## Line {fence['line_number']}: `{code_preview}`\n\n"

        # Risk level
        risk_level = fence.get('risk_level', 'unknown')
        risk_emoji = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}.get(risk_level, "⚪")
        output += f"**Risk Level:** {risk_emoji} {risk_level.upper()}\n\n"

        # Detection reasons
        reasons = fence.get('detection_reasons', [])
        if reasons:
            output += f"**Why flagged:** {', '.join(str(r) for r in reasons)}\n\n"

        # Commit context
        if fence.get('added_in_commit'):
            output += f"- **Added in commit:** `{fence['added_in_commit']}`\n"
        if fence.get('added_by'):
            output += f"- **Author:** {fence['added_by']}\n"
        if fence.get('added_date'):
            output += f"- **Date:** {fence['added_date']}\n"
        if fence.get('commit_message'):
            msg = fence['commit_message'][:100]
            output += f"- **Commit message:** {msg}{'...' if len(fence['commit_message']) > 100 else ''}\n"

        # Bug fix indicators
        if fence.get('is_bug_fix'):
            output += f"- ⚠️ **This was a bug fix commit**\n"
        if fence.get('is_post_revert_fix'):
            output += f"- ⚠️ **Added after a revert**\n"
        if fence.get('related_reverts'):
            output += f"- **Related reverts:** {', '.join(str(r) for r in fence['related_reverts'])}\n"

        # Insight and recommendation
        if fence.get('insight'):
            output += f"\n**Analysis:** {fence['insight']}\n"
        if fence.get('recommendation'):
            output += f"\n**Recommendation:** {fence['recommendation']}\n"

        output += "\n---\n\n"

    return output


def _format_refactor_validation(validation: Dict[str, Any]) -> str:
    """Format refactor safety validation."""
    
    if validation.get('is_safe'):
        output = "# ✅ Refactor Appears Safe\n\n"
        output += f"**Refactor type:** {validation['refactor_type']}\n"
        output += f"**Affected symbols:** {len(validation.get('affected_symbols', []))}\n\n"
        
        if validation.get('notes'):
            output += "## Notes\n\n"
            for note in validation['notes']:
                output += f"- {note}\n"
        
        return output
    
    # Unsafe refactor
    risk_emoji = "🚨" if validation.get('risk_level') == 'CRITICAL' else "⚠️"
    output = f"# {risk_emoji} Refactor Risk Detected\n\n"
    output += f"**Refactor type:** {validation['refactor_type']}\n"
    output += f"**Risk level:** {validation.get('risk_level', 'HIGH')}\n\n"
    
    if validation.get('blockers'):
        output += "## 🛑 Blockers\n\n"
        for blocker in validation['blockers']:
            output += f"- {blocker}\n"
        output += "\n"
    
    if validation.get('warnings'):
        output += "## ⚠️ Warnings\n\n"
        for warning in validation['warnings']:
            output += f"- {warning}\n"
        output += "\n"
    
    if validation.get('affected_fences'):
        output += "## 🚧 Chesterton's Fences at Risk\n\n"
        for fence in validation['affected_fences']:
            output += f"- Line {fence['line']}: {fence['reason']}\n"
        output += "\n"
    
    if validation.get('similar_failed_refactors'):
        output += "## 📜 Similar Failed Refactors\n\n"
        for refactor in validation['similar_failed_refactors']:
            output += f"- `{refactor['commit'][:8]}`: {refactor['reason']}\n"
        output += "\n"
    
    if validation.get('recommendations'):
        output += "## 📋 Recommendations\n\n"
        for rec in validation['recommendations']:
            output += f"- {rec}\n"
    
    return output