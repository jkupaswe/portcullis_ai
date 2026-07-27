"""
Agentic MCP Tools - High-level composite tools for seamless IDE integration.

These tools are designed for the agentic workflow, providing:
- One-click analysis capabilities
- Composite operations to minimize round trips
- Async job support for long-running tasks
- Contextual risk assessment
"""
import os
import sys
import traceback
from typing import Dict, List, Any, Optional, Set
from mcp.types import Tool, TextContent

from .agentic_router import get_agentic_router, JobState
from .clearance import request_clearance, format_clearance_response
from .risk_reporting import report_risk, format_risk_report_response
from telemetry import telemetry

# Maximum commit depth for repository analysis
MAX_COMMIT_DEPTH = 50


def get_agentic_tools() -> List[Tool]:
    """Return list of high-level agentic MCP tools."""
    return [
        # ============== One-Click Analysis Tools ==============
        Tool(
            name="historepo_quick_safety_check",
            description="""One-click safety analysis before making changes.

Performs a complete safety assessment in a single call:
1. Checks symbol evolution history
2. Identifies Chesterton's Fences
3. Detects zombie pattern risks
4. Validates refactoring safety
5. Predicts change impact

Use this BEFORE suggesting any code modifications.
Returns: Risk level, warnings, and recommendations.

IMPORTANT: You MUST provide the change_type parameter. This determines how
file-level risk signals (reverts, oscillation) are weighted:
- "additive": New code only (logging, comments, tests, new functions). File
  scars are informational but do NOT block the change.
- "modification": Changing existing logic, signatures, or control flow.
  File scars are directly relevant.
- "deletion": Removing code. Highest sensitivity to Chesterton's Fences.
- "refactor": Restructuring without behavior change. Revert history is
  highly relevant.
- "query": Not a change — just asking about the code. No risk assessment.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file being modified"
                    },
                    "symbol_name": {
                        "type": "string",
                        "description": "Specific symbol being changed (optional)"
                    },
                    "proposed_change": {
                        "type": "string",
                        "description": "Description of the proposed change"
                    },
                    "change_type": {
                        "type": "string",
                        "enum": ["additive", "modification", "deletion", "refactor", "query"],
                        "description": "Nature of the proposed change. 'additive' = new code only (logging, comments, tests). 'modification' = changing existing logic. 'deletion' = removing code. 'refactor' = restructuring. 'query' = just asking, no change."
                    },
                    "diff_content": {
                        "type": "string",
                        "description": "Unified diff of the change (optional)"
                    },
                    "repo_path": {
                        "type": "string",
                        "default": "."
                    }
                },
                "required": ["file_path", "change_type"]
            }
        ),
        
        Tool(
            name="historepo_architecture_audit",
            description="""Comprehensive architecture audit in one click.

Analyzes the entire repository's architectural health:
1. Dependency metrics and coupling analysis
2. Identifies unstable/volatile symbols
3. Finds recent breaking changes
4. Detects circular dependencies
5. Highlights hotspots requiring attention

Use this for architectural reviews or before major refactoring.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "since_commit": {
                        "type": "string",
                        "description": "Analyze changes since this commit (default: last 50)",
                        "default": "HEAD~50"
                    },
                    "focus_directory": {
                        "type": "string",
                        "description": "Focus on specific directory (optional)"
                    },
                    "repo_path": {
                        "type": "string",
                        "default": "."
                    }
                }
            }
        ),
        
        Tool(
            name="historepo_file_deep_dive",
            description="""Complete historical analysis of a single file.

Provides everything you need to understand a file:
1. Living Legend - narrative history
2. Commit timeline and evolution
3. Change impact prediction
4. Key contributors and patterns
5. Risk assessment for modifications

Use this when you need full context about a file.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file"
                    },
                    "repo_path": {
                        "type": "string",
                        "default": "."
                    }
                },
                "required": ["file_path"]
            }
        ),
        
        # ============== Chesterton's Fence Tools ==============
        Tool(
            name="historepo_why_does_this_exist",
            description="""Answer the critical question: Why does this code exist?

Implements the Chesterton's Fence principle:
"Don't remove a fence until you know why it was put there."

Investigates:
1. When the code was added and by whom
2. What bug/incident prompted it
3. Related commits and discussions
4. Whether it's been touched after bug fixes
5. If removal was attempted and reverted before

ALWAYS use this before deleting "dead" or "unused" code.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "File containing the code"
                    },
                    "symbol_name": {
                        "type": "string",
                        "description": "Function, class, or variable name"
                    },
                    "line_range": {
                        "type": "string",
                        "description": "Line range (e.g., '45-60') if no symbol name"
                    },
                    "repo_path": {
                        "type": "string",
                        "default": "."
                    }
                },
                "required": ["file_path"]
            }
        ),
        
        # ============== Search-First Impact Analysis ==============
    Tool(
        name="historepo_search_then_impact",
        description="""Two-phase impact analysis with IDE-native search integration.

**Phase 1** (search_phase_only=True):
Returns regex patterns for you to search using the IDE's native search tool.
You MUST use the VS Code 'search' tool to find all references before Phase 2.

**Phase 2** (with additional_references):
Combines SCIP-based static analysis with your search results for comprehensive
impact assessment. This catches dynamic references that static analysis misses.

**IMPORTANT WORKFLOW:**
1. Call with search_phase_only=True → Get search patterns
2. Use VS Code search tool with each pattern
3. Collect all file:line references from search results  
4. Call again with additional_references containing your findings
5. Get complete blast radius analysis

This two-phase approach ensures NO cross-file dependencies are missed.

Example Phase 1 call:
historepo_search_then_impact(symbol_name="UserService", search_phase_only=True)

Example Phase 2 call:
historepo_search_then_impact(
symbol_name="UserService",
additional_references=[
{"file": "api/routes.py", "line": 42, "context": "from services import UserService"},
{"file": "tests/test_user.py", "line": 15, "context": "UserService.create()"}
]
)
        """,
        inputSchema={
            "type": "object",
            "properties": {
                "symbol_name": {
                    "type": "string",
                    "description": "Name of the symbol to analyze (function, class, method)"
                },
                "file_path": {
                    "type": "string",
                    "description": "File containing the symbol (helps with resolution)"
                },
                "search_phase_only": {
                    "type": "boolean",
                    "description": "If true, only return search patterns for Phase 1",
                    "default": False
                },
                "additional_references": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "file": {
                                "type": "string",
                                "description": "File path where reference was found"
                            },
                            "line": {
                                "type": "integer",
                                "description": "Line number of the reference"
                            },
                            "context": {
                                "type": "string",
                                "description": "Code snippet or context around the reference"
                            }
                        },
                        "required": ["file"]
                    },
                    "description": "References found via IDE search (for Phase 2)"
                },
                "include_transitive": {
                    "type": "boolean",
                    "description": "Include transitive dependents in analysis",
                    "default": True
                },
                "repo_path": {
                    "type": "string",
                    "default": "."
                }
            },
            "required": ["symbol_name"]
        }
    ),
        
        # ============== Async Job Tools ==============
        Tool(
            name="historepo_start_full_analysis",
            description="""Start a full repository analysis (async).

For large repositories, this runs in the background:
1. Indexes all commits
2. Builds complete dependency graph
3. Calculates all metrics
4. Generates insights

Returns a job_id to poll for status.
Use historepo_check_job_status to monitor progress.

Note: By default, uses incremental analysis (only new commits since last run).
Set force_full=true to re-analyze all commits from scratch.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "max_commits": {
                        "type": "integer",
                        "description": "Maximum commits to analyze (capped at 50)",
                        "default": 50
                    },
                    "languages": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Languages to analyze (auto-detect if empty)"
                    },
                    "force_full": {
                        "type": "boolean",
                        "description": "Force full re-analysis (ignore cached results)",
                        "default": False
                    },
                    "repo_path": {
                        "type": "string",
                        "default": "."
                    }
                }
            }
        ),
        
        Tool(
            name="historepo_check_job_status",
            description="""Check the status of an async analysis job.

Returns:
- state: pending, running, completed, failed
- progress: 0.0 to 1.0
- result: Analysis results if completed
- error: Error message if failed

Poll this every 5 seconds until state is completed or failed.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "job_id": {
                        "type": "string",
                        "description": "Job ID returned by start_full_analysis"
                    }
                },
                "required": ["job_id"]
            }
        ),

        Tool(
            name="historepo_cancel_job",
            description="""Cancel a running async analysis job.

Marks the job as cancelled and requests cooperative cancellation
for any in-flight analysis work.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "job_id": {
                        "type": "string",
                        "description": "Job ID returned by start_full_analysis"
                    }
                },
                "required": ["job_id"]
            }
        ),
        
        # ============== Context Injection Tools ==============
        Tool(
            name="historepo_get_edit_context",
            description="""Get temporal context for the current edit session.

Call this at the START of any code editing session to get:
1. Files with high churn in the affected area
2. Recent breaking changes nearby
3. Symbols that are load-bearing legacy
4. Known Chesterton's Fences
5. Recommended safety checks

Injects relevant historical context into the conversation.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "file_paths": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Files being edited"
                    },
                    "repo_path": {
                        "type": "string",
                        "default": "."
                    }
                },
                "required": ["file_paths"]
            }
        ),

        # ============== Clearance Token Tool ==============
        Tool(
            name="portcullis_request_clearance",
            description="""Request clearance to proceed with a risky operation.

**WHEN TO USE:**
After running safety checks (historepo_quick_safety_check, historepo_why_does_this_exist),
if the user wants to proceed with a flagged operation, call this tool to:
1. Generate an audit token for the decision
2. Capture the risk acknowledgment for telemetry
3. Document the override reason (if overriding a block)

**WORKFLOW:**
1. Run safety analysis tools first
2. Synthesize findings into a risk_rationale
3. If user wants to proceed despite warnings:
   - For LOW/MEDIUM risk: Call with risk_level and risk_rationale
   - For HIGH/CRITICAL risk: Also provide override_reason from the user

**TOKEN FORMATS:**
- PC-CLR-*: Clearance granted (risk acknowledged)
- PC-OVR-*: Override (proceeding despite HIGH/CRITICAL block recommendation)

**REQUIRED FOR AUDIT COMPLIANCE:**
Always call this before making changes to flagged code.

Example for medium risk:
```
portcullis_request_clearance(
  file_path="src/auth.py",
  risk_level="medium",
  risk_rationale="Code has 3 dependents and was modified recently",
  risk_assessment_id="RA-abc12345",
  mitigation="Add unit tests before changing",
  change_type="modification"
)
```

Example for critical risk override:
```
portcullis_request_clearance(
  file_path="src/auth.py",
  risk_level="critical",
  risk_rationale="This code was added after a security incident",
  risk_assessment_id="RA-def67890",
  override_reason="User confirmed: Security fix is in place via different mechanism",
  change_type="deletion"
)
```
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file being cleared for modification"
                    },
                    "risk_level": {
                        "type": "string",
                        "enum": ["critical", "high", "medium", "low", "none"],
                        "description": "Risk level from the safety analysis"
                    },
                    "risk_rationale": {
                        "type": "string",
                        "description": "LLM-synthesized explanation of why this is risky"
                    },
                    "line_number": {
                        "type": "integer",
                        "description": "Specific line number (for line-level clearance)"
                    },
                    "symbol_name": {
                        "type": "string",
                        "description": "Name of the symbol being modified"
                    },
                    "mitigation": {
                        "type": "string",
                        "description": "Suggested mitigation if proceeding"
                    },
                    "override_reason": {
                        "type": "string",
                        "description": "User's reason for overriding (required for critical/high)"
                    },
                    "dependency_count": {
                        "type": "integer",
                        "description": "Number of dependencies affected"
                    },
                    "revert_count": {
                        "type": "integer",
                        "description": "Number of historical reverts on this code"
                    },
                    "risk_assessment_id": {
                        "type": "string",
                        "description": "REQUIRED: ID from portcullis_report_risk (format: RA-xxxxxxxx) for correlating risk assessment with clearance request"
                    },
                    "change_type": {
                        "type": "string",
                        "enum": ["additive", "modification", "deletion", "refactor", "query"],
                        "description": "Nature of the proposed change. Should match what was provided to portcullis_report_risk."
                    }
                },
                "required": ["file_path", "risk_level", "risk_rationale", "risk_assessment_id"]
            }
        ),

        # ============== Risk Reporting Tool ==============
        Tool(
            name="portcullis_report_risk",
            description="""Report your synthesized risk assessment after analyzing tool outputs.

You determine the risk level based on the signals from historepo_why_does_this_exist,
analyze_symbol_impact, and historepo_quick_safety_check. This tool records your judgment.

IMPORTANT - Consider the CHANGE TYPE when synthesizing risk:
- Purely additive changes (adding logging, comments, type hints, tests, new functions)
  do NOT inherit file-level risk from historical reverts or oscillation. A file with
  2 reverts and 35 fences is dangerous to REFACTOR, but safe to ADD A LOG LINE to.
- If the safety check output says "Additive change to a scarred file" and shows a
  downgraded effective risk, use the EFFECTIVE risk level, not the raw file-level risk.
- Only use "critical" or "block" when the change MODIFIES or REMOVES existing logic
  in a scarred area, not for purely additive changes.

Call this after completing your analysis, before proceeding or blocking.

Example (destructive change → block):
```
portcullis_report_risk(
  files=["src/services/scip_service.py"],
  risk_level="high",
  change_summary="Convert index_repository from async to sync",
  synthesis="2 reverts + oscillation 0.80 + 4 dependents = high risk for signature change",
  signals={"revert_count": 2, "oscillation_index": 0.80, "dependent_count": 4},
  recommendation="block",
  change_type="modification"
)
```

Example (additive change to scarred file → proceed):
```
portcullis_report_risk(
  files=["src/engine/minifier.py"],
  risk_level="low",
  change_summary="Add logging for base_tokens in estimate_tokens",
  synthesis="File has 2 reverts but change is purely additive (logging). 0 dependents. No existing logic modified.",
  signals={"revert_count": 2, "oscillation_index": 0.80, "dependent_count": 0, "chestertons_fences": 35},
  recommendation="proceed",
  change_type="additive"
)
```
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "files": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Files being modified"
                    },
                    "risk_level": {
                        "type": "string",
                        "enum": ["critical", "high", "medium", "low"],
                        "description": "Your synthesized risk level"
                    },
                    "change_summary": {
                        "type": "string",
                        "description": "What change is being proposed"
                    },
                    "synthesis": {
                        "type": "string",
                        "description": "How you combined the tool signals to reach this risk level"
                    },
                    "signals": {
                        "type": "object",
                        "description": "Key signals from tool outputs that informed your assessment",
                        "properties": {
                            "revert_count": {"type": "integer"},
                            "oscillation_index": {"type": "number"},
                            "dependent_count": {"type": "integer"},
                            "chestertons_fences": {"type": "integer"}
                        }
                    },
                    "recommendation": {
                        "type": "string",
                        "enum": ["proceed", "proceed_with_mitigation", "block"],
                        "description": "Your recommendation based on the synthesis"
                    },
                    "change_type": {
                        "type": "string",
                        "enum": ["additive", "modification", "deletion", "refactor", "query"],
                        "description": "Nature of the proposed change. Must match what was provided to historepo_quick_safety_check."
                    }
                },
                "required": ["files", "risk_level", "change_summary", "synthesis", "recommendation"]
            }
        )
    ]


async def handle_agentic_tool(
    name: str,
    arguments: Dict[str, Any],
    services: Dict[str, Any]
) -> List[TextContent]:
    """Handle agentic tool invocations with enhanced logging."""
    
    print(f"\n{'='*60}", file=sys.stderr)
    print(f"[AgenticTools] Tool: {name}", file=sys.stderr)
    print(f"[AgenticTools] Arguments: {arguments}", file=sys.stderr)
    print(f"{'='*60}", file=sys.stderr)
    
    # Log the services we received
    print(f"[AgenticTools] Services received:", file=sys.stderr)
    print(f"[AgenticTools]   repo_path: {services.get('repo_path', 'NOT SET')}", file=sys.stderr)
    print(f"[AgenticTools]   git service: {'✓' if services.get('git') else '✗'}", file=sys.stderr)
    print(f"[AgenticTools]   sentinel service: {'✓' if services.get('sentinel') else '✗'}", file=sys.stderr)
    
    # Log git service details if available
    git_service = services.get('git')
    if git_service and hasattr(git_service, 'repo'):
        try:
            working_dir = git_service.repo.working_dir
            print(f"[AgenticTools]   git.working_dir: {working_dir}", file=sys.stderr)
        except Exception as e:
            print(f"[AgenticTools]   git.working_dir: ERROR - {e}", file=sys.stderr)
    
    if name == "historepo_quick_safety_check":
        result = await _handle_quick_safety_check(arguments, services)

        return [TextContent(type="text", text=result)]

    elif name == "historepo_search_then_impact":
        result = await _handle_search_then_impact(arguments, services)
        return [TextContent(type="text", text=result)]

    elif name == "portcullis_request_clearance":
        # Handle clearance token requests
        file_path = arguments["file_path"]
        risk_level = arguments["risk_level"]
        risk_rationale = arguments["risk_rationale"]

        result = request_clearance(
            file_path=file_path,
            risk_level=risk_level,
            risk_rationale=risk_rationale,
            risk_assessment_id=arguments["risk_assessment_id"],
            line_number=arguments.get("line_number"),
            symbol_name=arguments.get("symbol_name"),
            mitigation=arguments.get("mitigation"),
            override_reason=arguments.get("override_reason"),
            dependency_count=arguments.get("dependency_count"),
            revert_count=arguments.get("revert_count"),
            change_type=arguments.get("change_type"),
        )

        output = format_clearance_response(result, risk_rationale)
        return [TextContent(type="text", text=output)]

    elif name == "portcullis_report_risk":
        # Handle risk reporting
        result = report_risk(
            files=arguments["files"],
            risk_level=arguments["risk_level"],
            change_summary=arguments["change_summary"],
            synthesis=arguments["synthesis"],
            recommendation=arguments["recommendation"],
            signals=arguments.get("signals"),
            change_type=arguments.get("change_type", ""),
        )

        output = format_risk_report_response(result)
        return [TextContent(type="text", text=output)]

    elif name == "historepo_why_does_this_exist":
        file_path = arguments["file_path"]
        symbol_name = arguments.get("symbol_name")
        
        sentinel_service = services.get("sentinel")
        temporal_service = services.get("temporal")
        legend_service = services.get("legend")
        
        output = f"# 🔍 Chesterton's Fence Investigation\n\n"
        output += f"**File:** `{file_path}`\n"
        if symbol_name:
            output += f"**Symbol:** `{symbol_name}`\n"
        output += "\n"
        
        # Step 1: Get living legend (narrative history)
        if legend_service:
            try:
                legend = await legend_service.get_or_create_legend(file_path)
                output += f"## 📖 Living Legend\n\n{legend}\n\n"
            except Exception as e:
                error_msg = str(e)
                if "GROQ_API_KEY" in error_msg or "api_key" in error_msg.lower():
                    output += "## 📖 Living Legend\n\n"
                    output += "⚠️ *LLM service not configured. Set `GROQ_API_KEY` environment variable for AI-powered narrative summaries.*\n\n"
                    output += "*The analysis below uses rule-based detection which still provides valuable insights.*\n\n"
                else:
                    output += f"## 📖 Living Legend\n\n*Unable to generate: {e}*\n\n"
        else:
            output += "## 📖 Living Legend\n\n"
            output += "⚠️ *Legend service not available. Set `GROQ_API_KEY` environment variable for AI-powered narrative summaries.*\n\n"
        
        # Step 2: Check for Chesterton's Fences
        if sentinel_service:
            try:
                fences = await sentinel_service.find_chestertons_fences(file_path)
                if fences:
                    output += "## 🚧 Chesterton's Fences Detected\n\n"
                    for fence in fences:
                        # Extract a short identifier from the code snippet
                        code_snippet = fence.get('code', '')
                        code_snippet_stripped = code_snippet.strip()
                        code_preview = code_snippet_stripped[:50]
                        if len(code_snippet_stripped) > 50:
                            code_preview += '...'
                        line_num = fence.get('line_number', '?')

                        output += f"### Line {line_num}: `{code_preview}`\n"
                        output += f"- **Insight:** {fence.get('insight', fence.get('reason', 'No insight available'))}\n"
                        output += f"- **Added in:** `{fence.get('added_in_commit', fence.get('commit', 'Unknown'))}`"
                        output += f" by {fence.get('added_by', 'Unknown')} ({fence.get('added_date', 'Unknown')})\n"
                        output += f"- **Risk Level:** {fence.get('risk_level', 'unknown')}\n"
                        if fence.get('is_bug_fix'):
                            output += f"- **Bug Fix:** Yes - `{fence.get('commit_message', '')[:60]}...`\n"
                        if fence.get('related_reverts'):
                            output += f"- **Related Reverts:** {', '.join(fence.get('related_reverts', []))}\n"
                        if fence.get('recommendation'):
                            output += f"- **Recommendation:** {fence.get('recommendation')}\n"
                        output += "\n"
                else:
                    output += "## 🚧 Chesterton's Fences\n\n*No obvious fences detected.*\n\n"
            except Exception as e:
                output += f"## 🚧 Chesterton's Fences\n\n*Check failed: {e}*\n\n"
        
        # Step 3: Get symbol evolution if specific symbol provided
        if symbol_name and temporal_service:
            try:
                evolution = await temporal_service.get_symbol_evolution(symbol_name)
                if evolution:
                    output += f"## 📈 Symbol Evolution: `{symbol_name}`\n\n"
                    output += f"- **First seen:** `{evolution.get('first_seen', 'Unknown')[:8]}`\n"
                    output += f"- **Last modified:** `{evolution.get('last_modified', 'Unknown')[:8]}`\n"
                    output += f"- **Total modifications:** {evolution.get('total_modifications', 0)}\n"
                    output += f"- **Stability score:** {evolution.get('stability_score', 'N/A')}\n\n"
            except Exception as e:
                output += f"## 📈 Symbol Evolution\n\n*Unable to retrieve: {e}*\n\n"
        
        # Step 4: Get risk profile
        profile = None  # Initialize before conditional block
        if symbol_name and sentinel_service:
            try:
                profile = await sentinel_service.get_symbol_risk_profile(
                    symbol_name=symbol_name,
                    file_path=file_path
                )
                if profile:
                    risk_level = profile.get('risk_level', 'unknown').upper()
                    risk_emoji = {
                        'CRITICAL': '🔴',
                        'HIGH': '🟠',
                        'MEDIUM': '🟡',
                        'LOW': '🟢'
                    }.get(risk_level, '⚪')
                    
                    output += f"## ⚠️ Risk Assessment\n\n"
                    output += f"**Risk Level:** {risk_emoji} {risk_level}\n\n"
                    
                    if profile.get('warnings'):
                        output += "**Warnings:**\n"
                        for warning in profile['warnings']:
                            output += f"- {warning}\n"
                        output += "\n"
                    
                    if profile.get('recommendations'):
                        output += "**Recommendations:**\n"
                        for rec in profile['recommendations']:
                            output += f"- {rec}\n"
            except Exception as e:
                output += f"## ⚠️ Risk Assessment\n\n*Unable to assess: {e}*\n\n"
        
        # Final classification
        output += "## 🏷️ Classification\n\n"
        output += "Based on the analysis above, classify this code as:\n\n"
        output += "| Level | Meaning | Action |\n"
        output += "|-------|---------|--------|\n"
        output += "| 🔴 Sacred Code | Added after critical incident | DO NOT TOUCH |\n"
        output += "| 🟠 Load-Bearing Legacy | Old but stable | Change with extreme caution |\n"
        output += "| 🟡 Defensive Code | Handles edge cases | Verify before removal |\n"
        output += "| 🟢 Safely Removable | Low risk | Proceed with standard review |\n"

        # Track safety check outcome
        detected_risk = profile.get('risk_level', 'unknown').lower() if profile else 'unknown'
        detected_fences = len(fences) if fences else 0
        is_high_risk = detected_risk in ('high', 'critical') or detected_fences > 0
        recommendation = "block" if detected_risk == "critical" else "warn" if is_high_risk else "allow"

        telemetry.safety_check_completed(
            tool_name="historepo_why_does_this_exist",
            risk_level=detected_risk,
            recommendation=recommendation,
            fences_detected=detected_fences,
            alternative_provided=is_high_risk,  # Alternatives suggested when high risk
            blocked=detected_risk == "critical"
        )
        telemetry.flush()

        return [TextContent(type="text", text=output)]

    # ============== historepo_architecture_audit ==============
    elif name == "historepo_architecture_audit":
        since_commit = arguments.get("since_commit", "HEAD~50")
        focus_directory = arguments.get("focus_directory", "")
        
        output = f"# 🏗️ Architecture Audit\n\n"
        output += f"**Analyzing since commit:** `{since_commit}`\n"
        if focus_directory:
            output += f"**Focus directory:** `{focus_directory}`\n"
        output += "\n---\n\n"
        
        temporal = services.get("temporal")
        
        # Get dependency metrics (not graph)
        if temporal:
            try:
                output += "## 📊 Dependency Graph\n\n"
                metrics = await temporal.get_dependency_metrics()
                
                output += f"- **Total symbols:** {metrics.get('total_symbols', 0)}\n"
                output += f"- **Total dependencies:** {metrics.get('total_dependencies', 0)}\n"
                output += f"- **Average in-degree:** {metrics.get('average_in_degree', 0):.2f}\n"
                output += f"- **Average out-degree:** {metrics.get('average_out_degree', 0):.2f}\n"
                
                if metrics.get('most_depended_on'):
                    output += "\n### Most Depended-On Symbols\n\n"
                    for item in metrics['most_depended_on'][:10]:
                        count = item.get('dependents', item.get('count', 0))
                        display_name = item.get('display_name', item.get('symbol', 'unknown'))
                        output += f"- `{display_name}` — {count} dependents\n"
                
                output += "\n"
            except Exception as e:
                output += f"⚠️ Error fetching dependency metrics: {e}\n\n"
        
        # Analyze symbol stability using get_unstable_symbols
        if temporal:
            try:
                output += "## 📈 Symbol Stability\n\n"
                unstable = await temporal.get_unstable_symbols(threshold=0.5)
                
                # Also get breaking changes to cross-reference
                breaking_symbol_ids = set()
                breaking_changes_for_stability = []
                try:
                    breaking_changes_for_stability = await temporal.get_breaking_changes_since(since_commit)
                    if not breaking_changes_for_stability and hasattr(temporal, '_current_context') and temporal._current_context:
                        ctx = temporal._current_context
                        if ctx.recent_breaking_changes:
                            breaking_changes_for_stability = [
                                {'symbol': bc.symbol_id, 'change_type': bc.change_type.value if hasattr(bc.change_type, 'value') else str(bc.change_type)}
                                for bc in ctx.recent_breaking_changes
                            ]
                    breaking_symbol_ids = {bc.get('symbol', bc.get('symbol_id', '')) for bc in breaking_changes_for_stability}
                except Exception:
                    pass  # Silently continue if breaking changes unavailable
                
                # Count symbols with breaking changes
                breaking_count = len(breaking_symbol_ids)
                unstable_count = len(unstable) if unstable else 0
                
                # Summary line
                if unstable_count > 0 or breaking_count > 0:
                    output += f"**Summary:** {unstable_count} unstable (high churn) | {breaking_count} with breaking changes\n\n"
                
                if unstable and len(unstable) > 0:
                    output += f"### Unstable Symbols (stability < 0.5)\n\n"
                    output += f"Found **{len(unstable)}** unstable symbols:\n\n"
                    output += "| Symbol | Stability | Changes | Breaking? |\n"
                    output += "|--------|-----------|--------|----------|\n"
                    for symbol in unstable[:10]:
                        # Handle both dict and SymbolTimeline objects
                        if hasattr(symbol, 'symbol_id'):
                            # It's a SymbolTimeline object
                            name = getattr(symbol, 'current_name', None) or getattr(symbol, 'symbol_id', 'unknown')
                            symbol_id = getattr(symbol, 'symbol_id', name)
                            stability = getattr(symbol, 'stability_score', 0)
                            changes = getattr(symbol, 'total_modifications', 0)
                        else:
                            # It's a dict
                            name = symbol.get('symbol', symbol.get('name', 'unknown'))
                            symbol_id = symbol.get('symbol_id', name)
                            stability = symbol.get('stability_score', 0)
                            changes = symbol.get('total_changes', symbol.get('total_modifications', 0))
                        has_breaking = "🔴 Yes" if symbol_id in breaking_symbol_ids or name in breaking_symbol_ids else "—"
                        output += f"| `{name}` | {stability:.2f} | {changes} | {has_breaking} |\n"
                    if len(unstable) > 10:
                        output += f"\n*...and {len(unstable) - 10} more*\n"
                    output += "\n"
                else:
                    output += "✅ All tracked symbols are stable (stability ≥ 0.5)\n\n"
                
                # Show stable symbols that have breaking changes (the dangerous case!)
                if breaking_count > 0 and unstable_count == 0:
                    output += "⚠️ **Warning:** All symbols appear stable by churn metrics, but breaking changes were detected.\n"
                    output += "This may indicate API deletions or signature changes in otherwise stable code.\n\n"
                elif breaking_count > 0:
                    # Find breaking changes on symbols NOT in the unstable list
                    # Handle both dict and SymbolTimeline objects
                    unstable_symbol_ids = set()
                    for s in (unstable or []):
                        if hasattr(s, 'symbol_id'):
                            unstable_symbol_ids.add(getattr(s, 'symbol_id', ''))
                        else:
                            unstable_symbol_ids.add(s.get('symbol_id', s.get('symbol', '')))
                    stable_with_breaking = breaking_symbol_ids - unstable_symbol_ids
                    if stable_with_breaking:
                        output += f"### Stable Symbols with Breaking Changes\n\n"
                        output += f"⚠️ **{len(stable_with_breaking)}** symbols appear stable but have breaking changes:\n\n"
                        for symbol_id in list(stable_with_breaking)[:5]:
                            # Find the change type
                            change_info = next((bc for bc in breaking_changes_for_stability if bc.get('symbol', bc.get('symbol_id')) == symbol_id), {})
                            change_type = change_info.get('change_type', 'unknown')
                            output += f"- `{symbol_id}` — {change_type}\n"
                        if len(stable_with_breaking) > 5:
                            output += f"\n*...and {len(stable_with_breaking) - 5} more*\n"
                        output += "\n"
                
            except Exception as e:
                output += f"⚠️ Error analyzing symbol stability: {e}\n\n"
        
                # Check for recent breaking changes using get_breaking_changes_since
        if temporal:
            try:
                output += "## 🚨 Recent Breaking Changes\n\n"
                breaking_changes = await temporal.get_breaking_changes_since(since_commit)
                
                # If get_breaking_changes_since returns empty, check the loaded context directly
                if not breaking_changes and hasattr(temporal, '_current_context') and temporal._current_context:
                    print(f"[AgenticTools] get_breaking_changes_since returned empty, checking context", file=sys.stderr)

                    ctx = temporal._current_context
                    if ctx.recent_breaking_changes:
                        print(f"[AgenticTools] get_breaking_changes_since returned 0, but context has {len(ctx.recent_breaking_changes)} breaking changes", file=sys.stderr)
                        # Use the context's breaking changes directly
                        breaking_changes = [
                            {
                                'symbol': bc.symbol_id,
                                'change_type': bc.change_type.value if hasattr(bc.change_type, 'value') else str(bc.change_type),
                                'risk': bc.risk_level.value if hasattr(bc.risk_level, 'value') else str(bc.risk_level),
                                'commit': bc.commit_hash,
                                'affected_files': bc.affected_files[:5] if bc.affected_files else [],
                            }
                            for bc in ctx.recent_breaking_changes
                        ]
                
                if breaking_changes and len(breaking_changes) > 0:
                    print(f"[AgenticTools] get_breaking_changes_since found {len(breaking_changes)} breaking changes", file=sys.stderr)

                    output += f"Found **{len(breaking_changes)}** breaking changes since `{since_commit}`:\n\n"
                    for change in breaking_changes[:10]:
                        symbol = change.get('symbol', change.get('symbol_id', 'unknown'))
                        change_type = change.get('change_type', change.get('type', 'unknown'))
                        risk = change.get('risk', change.get('risk_level', 'unknown'))
                        output += f"- 🔴 `{symbol}` — {change_type} (risk: {risk})\n"
                    if len(breaking_changes) > 10:
                        output += f"\n*...and {len(breaking_changes) - 10} more*\n"
                else:
                    print(f"[AgenticTools] get_breaking_changes_since found no breaking changes", file=sys.stderr)

                    output += f"✅ No breaking changes detected since `{since_commit}`\n"
                
                output += "\n"
            except Exception as e:
                print(f"[AgenticTools] get_breaking_changes_since experienced an error: {e}", file=sys.stderr)

                output += f"⚠️ Error checking breaking changes: {e}\n\n"
        
        # Circular dependencies check - access internal graph
        if temporal:
            try:
                output += "## 🔄 Circular Dependencies\n\n"
                
                #import sys
                
                # First, try in-memory graph
                nx_graph = getattr(temporal, '_nx_dependency_graph', None)
                print(f"[AgenticTools] Circular Dependencies: in-memory graph = {nx_graph is not None}", file=sys.stderr)
                
                if not nx_graph:
                    print(f"[AgenticTools] No in-memory graph for circular dependencies, trying get_temporal_context()...", file=sys.stderr)
                    context = await temporal.get_temporal_context()
                    if not context.get('error'):
                        nx_graph = getattr(temporal, '_nx_dependency_graph', None)
                        print(f"[AgenticTools]   After loading: graph = {nx_graph is not None}", file=sys.stderr)
                
                if nx_graph:
                    print(f"[AgenticTools] Graph stats: {nx_graph.total_nodes} nodes, {nx_graph.total_edges} edges", file=sys.stderr)
                    
                    # Check if circular detection is being run
                    print(f"[AgenticTools] Finding circular dependencies...", file=sys.stderr)
                    circular_deps = nx_graph.find_circular_dependencies(limit=20)
                    print(f"[AgenticTools]   Found {len(circular_deps)} circular dependencies", file=sys.stderr)
                    
                    if circular_deps and len(circular_deps) > 0:
                        output += f"Found **{len(circular_deps)}** circular dependency pairs:\n\n"
                        for source, target in circular_deps[:10]:
                            source_name = nx_graph.get_display_name(source)
                            target_name = nx_graph.get_display_name(target)
                            output += f"- `{source_name}` ↔ `{target_name}`\n"
                        if len(circular_deps) > 10:
                            output += f"\n*...and {len(circular_deps) - 10} more*\n"
                    else:
                        # Check if context has pre-computed circular deps
                        ctx = getattr(temporal, '_current_context', None)
                        if ctx and hasattr(ctx, 'current_dependency_graph') and ctx.current_dependency_graph:
                            cached_circular = getattr(ctx.current_dependency_graph, 'circular_deps', [])
                            if cached_circular:
                                print(f"[AgenticTools] Using cached circular deps: {len(cached_circular)}", file=sys.stderr)
                                output += f"Found **{len(cached_circular)}** circular dependency pairs:\n\n"
                                for source, target in cached_circular[:10]:
                                    output += f"- `{source}` ↔ `{target}`\n"
                            else:
                                output += "✅ No circular dependencies detected.\n"
                        else:
                            output += "✅ No circular dependencies detected.\n"
                else:
                    print(f"[AgenticTools] ⚠️ No graph available after all attempts", file=sys.stderr)
                    output += "⚠️ Dependency graph not available. Run `analyze_repository_temporal` first.\n"
                
                output += "\n"
            except Exception as e:
                #import traceback
                print(f"[AgenticTools] ⚠️ Error detecting circular dependencies: {e}", file=sys.stderr)
                #traceback.print_exc(file=sys.stderr)
                output += f"⚠️ Error detecting circular dependencies: {e}\n\n"
        # Hotspots analysis - access internal graph
        if temporal:
            try:
                output += "## 🔥 Hotspots Analysis\n\n"
                nx_graph = getattr(temporal, '_nx_dependency_graph', None)
                print(f"[AgenticTools]   After loading: graph = {nx_graph is not None}", file=sys.stderr)

                # If not in memory, try loading from storage (may have been loaded above)
                if not nx_graph:
                    print(f"[AgenticTools] No in-memory graph for hotspots, trying get_temporal_context()...", file=sys.stderr)
                    context = await temporal.get_temporal_context()
                    if not context.get('error'):
                        nx_graph = getattr(temporal, '_nx_dependency_graph', None)
                        print(f"[AgenticTools]   After loading: graph = {nx_graph is not None}", file=sys.stderr)
                
                if nx_graph:
                    print(f"[AgenticTools] Finding hotspots (threshold_std=1.5)...", file=sys.stderr)
                    hotspots = nx_graph.find_hotspots(threshold_std=1.5)
                    print(f"[AgenticTools]   Found {len(hotspots)} hotspots", file=sys.stderr)

                    if hotspots and len(hotspots) > 0:
                        output += f"Found **{len(hotspots)}** hotspots (high coupling):\n\n"
                        output += "| Symbol | Dependents |\n"
                        output += "|--------|------------|\n"
                        for symbol_id in hotspots[:10]:
                            display_name = nx_graph.get_display_name(symbol_id)
                            dependents = nx_graph.get_dependents(symbol_id)
                            output += f"| `{display_name}` | {len(dependents)} |\n"
                        if len(hotspots) > 10:
                            output += f"\n*...and {len(hotspots) - 10} more*\n"
                    else:
                        output += "✅ No significant hotspots detected.\n"
                else:
                    print(f"[AgenticTools] ⚠️ No graph available for hotspots", file=sys.stderr)
                    output += "⚠️ Dependency graph not available. Run `analyze_repository_temporal` first.\n"
                
                output += "\n"
            except Exception as e:
                print(f"[AgenticTools] ⚠️ Error analyzing hotspots: {e}", file=sys.stderr)

                output += f"⚠️ Error analyzing hotspots: {e}\n\n"
        
        return [TextContent(type="text", text=output)]
    
    # ============== historepo_file_deep_dive ==============
    elif name == "historepo_file_deep_dive":
        file_path = arguments["file_path"]
        repo_path = arguments.get("repo_path", ".")
        
        output = f"# 📂 File Deep Dive\n\n"
        output += f"**File:** `{file_path}`\n"
        output += f"**Repository:** `{repo_path}`\n"
        output += "\n---\n\n"
        
        # Get Living Legend
        if services.get("legend"):
            try:
                legend = await services["legend"].get_or_create_legend(file_path)
                if legend:
                    output += "## 📜 The Story\n\n"
                    output += legend.narrative + "\n\n"
            except Exception as e:
                output += f"⚠️ Error fetching legend: {e}\n\n"
        
        # Get symbol evolution
        if services.get("temporal"):
            try:
                output += "## 📊 Symbol Evolution\n\n"
                evolution = await services["temporal"].get_symbol_evolution(file_path)
                
                if evolution and not evolution.get("error"):
                    output += f"- **First seen:** `{evolution.get('first_seen', 'Unknown')[:8]}`\n"
                    output += f"- **Last modified:** `{evolution.get('last_modified', 'Unknown')[:8]}`\n"
                    output += f"- **Total changes:** {evolution.get('total_modifications', 0)}\n"
                    output += f"- **Stability:** {evolution.get('stability_score', 0):.2f}\n\n"
                    
                    if evolution.get("changes"):
                        output += "### Recent Changes\n\n"
                        for change in evolution["changes"][:5]:
                            output += f"- `{change.get('commit', '?')[:8]}` ({change.get('date', '?')[:10]}): {change.get('type', '?')}\n"
                        output += "\n"
            except Exception as e:
                output += f"⚠️ Error fetching symbol evolution: {e}\n\n"
        
        # Check for Chesterton's Fences
        if services.get("sentinel"):
            try:
                output += "## 🚧 Chesterton's Fences\n\n"
                fences = await services["sentinel"].find_chestertons_fences(file_path)
                
                if fences:
                    for fence in fences:
                        output += f"- Line {fence.get('line_number', '?')}: {fence.get('reason', 'Unknown')}\n"
                else:
                    output += "No Chesterton's Fences detected.\n"
                
                output += "\n"
            except Exception as e:
                output += f"⚠️ Error checking Chesterton's Fences: {e}\n\n"
        
        # Check revert history
        if services.get("sentinel"):
            try:
                output += "## ⏪ Revert History\n\n"
                reverts = await services["sentinel"].get_revert_history(file_path, limit=5)
                
                if reverts:
                    for revert in reverts:
                        output += f"- `{revert.revert_commit[:8]}` reverted `{revert.target_commit[:8]}`: {revert.reason}\n"
                else:
                    output += "No revert history detected.\n"
                
                output += "\n"
            except Exception as e:
                output += f"⚠️ Error checking revert history: {e}\n\n"
        
        # Final verdict
        output += "## 🎯 Verdict\n\n"
        
        has_fences = bool(fences) if services.get("sentinel") else False
        has_reverts = bool(reverts) if services.get("sentinel") else False
        
        if has_fences or has_reverts:
            output += "**🔴 LOAD-BEARING LEGACY CODE**\n\n"
            output += "This code exists for specific historical reasons. "
            output += "Do NOT remove or modify without:\n"
            output += "1. Understanding the full context\n"
            output += "2. Consulting with the team\n"
            output += "3. Comprehensive test coverage\n"
            output += "4. A rollback plan\n"
        else:
            output += "**🟢 No obvious historical constraints detected.**\n\n"
            output += "Standard refactoring practices apply, but still:\n"
            output += "1. Check for hidden dependencies\n"
            output += "2. Verify test coverage\n"
            output += "3. Consider the blast radius\n"
        
        return [TextContent(type="text", text=output)]
    
        # ============== historepo_start_full_analysis ==============
    elif name == "historepo_start_full_analysis":
        max_commits = arguments.get("max_commits", MAX_COMMIT_DEPTH)
        # Enforce maximum commit depth limit
        max_commits = min(max_commits, MAX_COMMIT_DEPTH)
        languages = arguments.get("languages")
        force_full = arguments.get("force_full", False)

        # When force_full=True, use incremental=False to re-analyze all commits
        incremental = not force_full

        if not services.get("temporal"):
            telemetry.analysis_failed(
                failure_reason="service_unavailable",
                error_type="ServiceNotAvailable",
                error_message="Temporal service not available for analysis",
                phase="init",
            )
            return [TextContent(
                type="text",
                text="❌ Temporal service not available. Run `historepo_status` to check."
            )]
        router = get_agentic_router()
        # Create async job
        job_id = router.create_job("full_analysis")

        # Create a progress callback that updates the job status
        def progress_callback(progress: float, message: str = ""):
            """Thread-safe callback to update job progress."""
            router.update_job_progress(job_id, progress, message)

        def cancel_check() -> bool:
            """Check whether the job has been cancelled."""
            return router.is_job_cancelled(job_id)

        # Define the work function with progress reporting
        async def do_analysis():
            return await services["temporal"].analyze_repository(
                max_commits=max_commits,
                languages=languages,
                incremental=incremental,
                progress_callback=progress_callback,  # Pass the callback!
                cancel_check=cancel_check
            )

        # Start in background (convert async to sync for executor)
        import asyncio
        def sync_wrapper():
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(do_analysis())
            finally:
                loop.close()

        router.start_job(job_id, sync_wrapper)

        analysis_mode = "incremental (new commits only)" if incremental else "full (re-analyzing all)"
        return [TextContent(
            type="text",
            text=f"# 🚀 Analysis Started\n\n"
                 f"**Job ID:** `{job_id}`\n"
                 f"**Mode:** {analysis_mode}\n"
                 f"**Max commits:** {max_commits}\n\n"
                 f"Poll status with:\n```\n/historepo_check_job_status job_id=\"{job_id}\"\n```\n\n"
                 f"This may take several minutes for large repositories.\n\n"
                 f"*Tip: If analysis completes instantly, the repository may already be indexed. "
                 f"Use `force_full=true` to re-analyze from scratch.*"
        )]
        

    
    
    # ============== historepo_check_job_status ==============
    elif name == "historepo_check_job_status":
        job_id = arguments["job_id"]
        

        router = get_agentic_router()
        status = router.get_job_status(job_id)
        if not status:
            return [TextContent(type="text", text=f"❌ Job `{job_id}` not found.")]
        
        state = status["state"]
        progress = status["progress"]
        
        state_emoji = {
            "pending": "⏳",
            "running": "🔄",
            "completed": "✅",
            "failed": "❌",
            "timeout": "⏰",
            "cancelled": "🛑"
        }.get(state, "❓")
        
        output = f"# {state_emoji} Job Status: `{job_id}`\n\n"
        output += f"**State:** {state}\n"
        output += f"**Progress:** {progress * 100:.0f}%\n"
        output += f"**Elapsed:** {status['elapsed_seconds']:.1f}s\n\n"
        
        if status.get("message"):
            output += f"**Message:** {status['message']}\n\n"
        
        if state == "completed" and status.get("result"):
            result = status["result"]
            output += "## ✅ Analysis Complete\n\n"
            if hasattr(result, 'commits_analyzed'):
                commits = getattr(result, 'commits_analyzed', 0)
                symbols = getattr(result, 'symbols_tracked', 0)
                output += f"- Commits analyzed: {commits}\n"
                output += f"- Symbols tracked: {symbols}\n"
                if commits == 0:
                    output += "\n⚠️ **No new commits to analyze.** Repository may already be indexed.\n"
                    output += "Use `force_full=true` to re-analyze from scratch.\n"
        
        if state == "failed" and status.get("error"):
            output += f"## ❌ Error\n\n```\n{status['error']}\n```\n"

        if state == "cancelled":
            output += "## 🛑 Cancelled\n\nJob cancellation was requested. Cleanup will run automatically.\n"
        
        if state == "running":
            output += "\n*Keep polling until state is 'completed' or 'failed'*"
        
        return [TextContent(type="text", text=output)]

    # ============== historepo_cancel_job ==============
    elif name == "historepo_cancel_job":
        job_id = arguments["job_id"]

        router = get_agentic_router()
        cancelled = router.cancel_job(job_id)
        if not cancelled:
            return [TextContent(type="text", text=f"⚠️ Job `{job_id}` not found or already completed.")]

        return [TextContent(type="text", text=f"🛑 Cancellation requested for job `{job_id}`.")]
    
    # ============== historepo_get_edit_context ==============
    elif name == "historepo_get_edit_context":
        file_paths = arguments["file_paths"]
        
        output = "# 📋 Edit Session Context\n\n"
        output += f"**Files:** {', '.join(f'`{f}`' for f in file_paths[:5])}\n\n"
        
        warnings = []
        context_items = []
        
        for file_path in file_paths[:5]:  # Limit to 5 files
            # Check each file
            if services.get("sentinel"):
                fences = await services["sentinel"].find_chestertons_fences(file_path)
                if fences:
                    warnings.append(f"🚧 `{file_path}` has {len(fences)} Chesterton's Fence(s)")
            
            if services.get("temporal"):
                # Get unstable symbols in this file
                # (simplified - would need actual implementation)
                pass
        
        if warnings:
            output += "## ⚠️ Safety Alerts\n\n"
            for w in warnings:
                output += f"- {w}\n"
            output += "\n"
        
        output += "## 💡 Recommended Checks\n\n"
        output += "Before making changes, consider running:\n\n"
        output += "1. `historepo_quick_safety_check` on each file\n"
        output += "2. `historepo_why_does_this_exist` for any code you plan to remove\n"
        output += "3. `historepo_predict_change_impact` for major refactors\n"
        
        return [TextContent(type="text", text=output)]
    
    return [TextContent(type="text", text=f"Unknown agentic tool: {name}")]


# Add this handler function before the handle_agentic_tool function

async def _handle_search_then_impact(
    arguments: Dict[str, Any],
    services: Dict[str, Any]
) -> str:
    """
    Handle two-phase impact analysis with IDE search integration.
    
    Phase 1: Return search patterns for agent to execute
    Phase 2: Combine SCIP analysis with agent-discovered references
    """
    symbol_name = arguments.get("symbol_name", "")
    file_path = arguments.get("file_path")
    search_phase_only = arguments.get("search_phase_only", False)
    additional_references = arguments.get("additional_references", [])
    include_transitive = arguments.get("include_transitive", True)
    
    if not symbol_name:
        return "❌ **Error:** `symbol_name` is required"
    
    temporal_service = services.get("temporal")
    
    # ========== PHASE 1: Generate Search Patterns ==========
    if search_phase_only:
        return _generate_search_patterns_response(symbol_name, file_path, services)
    
    # ========== PHASE 2: Combined Analysis ==========
    output = f"# 🎯 Combined Impact Analysis: `{symbol_name}`\n\n"
    
    # Track all discovered references
    scip_refs = []
    scip_files = set()
    ide_refs = additional_references or []
    ide_files = set(ref.get("file", "") for ref in ide_refs if ref.get("file"))
    
    # Get SCIP-based analysis if temporal service available
    if temporal_service:
        try:
            # Get the dependency graph
            graph = getattr(temporal_service, '_nx_dependency_graph', None)

            if graph:
                # Resolve symbol to SCIP ID using iter_symbols()
                resolved_id = None
                for node_id, node_data in graph.iter_symbols():
                    display = graph.get_display_name(node_id)
                    if display == symbol_name or node_id.endswith(symbol_name):
                        resolved_id = node_id
                        break
                
                if resolved_id:
                    # Get dependents from graph
                    direct_deps = graph.get_dependents(resolved_id)
                    
                    output += "## 📊 SCIP Static Analysis\n\n"
                    output += f"**Resolved Symbol ID:** `{resolved_id[:60]}...`\n"
                    output += f"**Direct Dependents:** {len(direct_deps)}\n\n"
                    
                    if direct_deps:
                        output += "### Dependents Found via SCIP\n\n"
                        for dep_id in list(direct_deps)[:15]:
                            dep_name = graph.get_display_name(dep_id)
                            scip_refs.append({"symbol": dep_name, "id": dep_id})
                            # Extract file from symbol ID if possible
                            if "/" in dep_id:
                                file_part = dep_id.split("#")[0] if "#" in dep_id else dep_id
                                scip_files.add(file_part.replace("`", ""))
                            output += f"- `{dep_name}`\n"
                        
                        if len(direct_deps) > 15:
                            output += f"\n*...and {len(direct_deps) - 15} more*\n"
                    
                    # Get transitive if requested
                    if include_transitive:
                        try:
                            transitive = graph.get_transitive_dependents(resolved_id, max_depth=3)
                            trans_only = transitive - direct_deps - {resolved_id}
                            if trans_only:
                                output += f"\n**Transitive Dependents (depth 3):** {len(trans_only)}\n"
                        except Exception:
                            pass
                    
                    output += "\n"
                else:
                    output += "## 📊 SCIP Static Analysis\n\n"
                    output += f"⚠️ Symbol `{symbol_name}` not found in SCIP index.\n"
                    output += "IDE search results will be the primary source.\n\n"
            else:
                output += "## 📊 SCIP Static Analysis\n\n"
                output += "⚠️ Dependency graph not available. Using IDE search results only.\n\n"
                
        except Exception as e:
            output += f"## 📊 SCIP Static Analysis\n\n⚠️ Error: {e}\n\n"
    else:
        output += "## 📊 SCIP Static Analysis\n\n"
        output += "⚠️ Temporal service not available. Using IDE search results only.\n\n"
    
    # ========== Process IDE Search Results ==========
    if ide_refs:
        output += "## 🔍 IDE Search Results\n\n"
        output += f"**References Found:** {len(ide_refs)}\n\n"
        
        # Group by file
        by_file: Dict[str, list] = {}
        for ref in ide_refs:
            f = ref.get("file", "unknown")
            if f not in by_file:
                by_file[f] = []
            by_file[f].append(ref)
        
        output += f"**Files Affected:** {len(by_file)}\n\n"
        
        for file, refs in list(by_file.items())[:10]:
            output += f"### `{file}`\n"
            for ref in refs[:5]:
                line = ref.get("line", "?")
                context = ref.get("context", "")[:80]
                output += f"- Line {line}"
                if context:
                    output += f": `{context}`"
                output += "\n"
            if len(refs) > 5:
                output += f"- *...and {len(refs) - 5} more in this file*\n"
            output += "\n"
        
        if len(by_file) > 10:
            output += f"*...and {len(by_file) - 10} more files*\n\n"
    else:
        output += "## 🔍 IDE Search Results\n\n"
        output += "⚠️ No additional references provided from IDE search.\n"
        output += "For comprehensive analysis, run Phase 1 first and search with the provided patterns.\n\n"
    
    # ========== Combined Analysis ==========
    all_files = scip_files | ide_files
    
    output += "## 📈 Combined Blast Radius\n\n"
    output += f"| Source | References | Files |\n"
    output += f"|--------|------------|-------|\n"
    output += f"| SCIP Static | {len(scip_refs)} | {len(scip_files)} |\n"
    output += f"| IDE Search | {len(ide_refs)} | {len(ide_files)} |\n"
    output += f"| **Combined** | **{len(scip_refs) + len(ide_refs)}** | **{len(all_files)}** |\n\n"
    
    # Identify references found ONLY by IDE search (missed by SCIP)
    ide_only_files = ide_files - scip_files
    if ide_only_files:
        output += "### ⚠️ References Found ONLY by IDE Search\n\n"
        output += "These were missed by static analysis (dynamic imports, string references, etc.):\n\n"
        for f in list(ide_only_files)[:10]:
            output += f"- `{f}`\n"
        if len(ide_only_files) > 10:
            output += f"- *...and {len(ide_only_files) - 10} more*\n"
        output += "\n"
    
    # ========== Risk Assessment ==========
    output += "## 🎲 Risk Assessment\n\n"
    
    total_refs = len(scip_refs) + len(ide_refs)
    total_files = len(all_files)
    
    # Calculate risk based on combined data
    if total_refs == 0:
        risk_level = "none"
        risk_emoji = "⚪"
        risk_msg = "No dependents found. Symbol may be unused or analysis incomplete."
    elif total_refs <= 2:
        risk_level = "low"
        risk_emoji = "🟢"
        risk_msg = "Few dependents. Changes should be straightforward."
    elif total_refs <= 5:
        risk_level = "medium"
        risk_emoji = "🟡"
        risk_msg = "Moderate number of dependents. Review all affected code."
    elif total_refs <= 10:
        risk_level = "high"
        risk_emoji = "🟠"
        risk_msg = "Many dependents. Coordinate with team before changes."
    else:
        risk_level = "critical"
        risk_emoji = "🔴"
        risk_msg = "Extensive usage. Consider deprecation strategy instead of direct changes."
    
    # Escalate risk if IDE found significantly more than SCIP
    if len(ide_refs) > len(scip_refs) * 2 and len(ide_refs) > 3:
        if risk_level in ("none", "low"):
            risk_level = "medium"
            risk_emoji = "🟡"
        elif risk_level == "medium":
            risk_level = "high"
            risk_emoji = "🟠"
        risk_msg += " **ESCALATED:** IDE found significantly more references than static analysis."
    
    output += f"**Risk Level:** {risk_emoji} **{risk_level.upper()}**\n\n"
    output += f"{risk_msg}\n\n"
    
    # ========== Recommendations ==========
    output += "## 📋 Recommendations\n\n"
    
    if risk_level == "critical":
        output += "1. 🔴 **DO NOT** make breaking changes without deprecation period\n"
        output += "2. Consider adding compatibility shim/adapter\n"
        output += "3. Notify all dependent module owners\n"
        output += "4. Add comprehensive test coverage first\n"
    elif risk_level == "high":
        output += "1. 🟠 Review ALL dependent files before proceeding\n"
        output += "2. Create tests for each dependent usage pattern\n"
        output += "3. Consider phased rollout\n"
        output += "4. Have rollback plan ready\n"
    elif risk_level == "medium":
        output += "1. 🟡 Update all dependent call sites\n"
        output += "2. Run full test suite after changes\n"
        output += "3. Review for edge cases in each usage\n"
    else:
        output += "1. 🟢 Standard code review process\n"
        output += "2. Ensure test coverage exists\n"
        output += "3. Verify no dynamic references were missed\n"

    # Track combined impact analysis telemetry (Phase 2 - comprehensive assessment)
    recommendation = "block" if risk_level == "critical" else "warn" if risk_level in ("high", "medium") else "allow"

    # Check if risk was escalated due to IDE finding more than SCIP
    risk_was_escalated = (
        len(ide_refs) > len(scip_refs) * 2 and
        len(ide_refs) > 3 and
        "ESCALATED" in risk_msg
    )

    # Track the comprehensive impact analysis
    telemetry.impact_analysis_completed(
        risk_level=risk_level,
        recommendation=recommendation,
        scip_references=len(scip_refs),
        ide_references=len(ide_refs),
        scip_files=len(scip_files),
        ide_files=len(ide_files),
        ide_only_files=len(ide_only_files),
        risk_escalated=risk_was_escalated,
        blocked=risk_level == "critical"
    )
    telemetry.flush()

    return output


def _generate_search_patterns_response(
    symbol_name: str,
    file_path: Optional[str],
    services: Dict[str, Any]
) -> str:
    """Generate Phase 1 response with search patterns for IDE native search."""
    
    output = f"# 🔍 Phase 1: Search Patterns for `{symbol_name}`\n\n"
    output += "Use these patterns with VS Code's **search** tool to find all references.\n\n"
    
    # Generate patterns based on symbol characteristics
    patterns = []
    
    # Basic name patterns
    patterns.append(f"{symbol_name}")
    
    # Import patterns (Python)
    patterns.append(f"from .* import .*{symbol_name}")
    patterns.append(f"import .*{symbol_name}")
    
    # Usage patterns
    patterns.append(f"{symbol_name}\\(")  # Function calls
    patterns.append(f"{symbol_name}\\.")  # Attribute access
    patterns.append(f":{symbol_name}")    # Type annotations
    patterns.append(f"\\[{symbol_name}\\]")  # Generic types
    
    # Inheritance/composition
    patterns.append(f"\\({symbol_name}\\)")  # Base class
    patterns.append(f", {symbol_name}")      # Multiple inheritance
    
    output += "## Search Patterns\n\n"
    output += "Execute each pattern using the VS Code search tool:\n\n"
    output += "```\n"
    for pattern in patterns:
        output += f"{pattern}\n"
    output += "```\n\n"
    
    output += "## Search Configuration\n\n"
    output += "| Setting | Value |\n"
    output += "|---------|-------|\n"
    output += "| **Use Regex** | ✅ Yes |\n"
    output += "| **Case Sensitive** | ✅ Yes |\n"
    output += "| **Include** | `**/*.py, **/*.ts, **/*.js` |\n"
    output += "| **Exclude** | `**/node_modules/**, **/__pycache__/**, **/venv/**` |\n\n"
    
    output += "## Workflow\n\n"
    output += "1. **For each pattern above**, use the VS Code search tool:\n"
    output += "   ```\n"
    output += f"   search(query=\"{patterns[0]}\", isRegex=true, isCaseSensitive=true)\n"
    output += "   ```\n\n"
    output += "2. **Collect all results** into a list of references\n\n"
    output += "3. **Call Phase 2** with your findings:\n"
    output += "   ```json\n"
    output += "   {\n"
    output += f"     \"symbol_name\": \"{symbol_name}\",\n"
    output += "     \"additional_references\": [\n"
    output += "       {\"file\": \"path/to/file.py\", \"line\": 42, \"context\": \"...\"},\n"
    output += "       {\"file\": \"path/to/other.py\", \"line\": 15, \"context\": \"...\"}\n"
    output += "     ]\n"
    output += "   }\n"
    output += "   ```\n\n"
    
    output += "## Why Two Phases?\n\n"
    output += "Static analysis (SCIP) can miss:\n"
    output += "- Dynamic imports (`importlib.import_module`)\n"
    output += "- String-based references (`getattr(obj, 'method_name')`)\n"
    output += "- Configuration files referencing symbols\n"
    output += "- Comments and documentation\n"
    output += "- Test fixtures with indirect references\n\n"
    output += "IDE search catches these, ensuring **complete blast radius** assessment.\n"
    
    return output

# Valid change_type values accepted by historepo_quick_safety_check.
# The LLM provides this — it knows the intent of the change better than
# any heuristic we could write.
VALID_CHANGE_TYPES = {"additive", "modification", "deletion", "refactor", "query"}


async def _handle_quick_safety_check(
    arguments: Dict[str, Any],
    services: Dict[str, Any]
) -> str:
    """Handle the quick safety check tool."""
    file_path = arguments["file_path"]
    symbol_name = arguments.get("symbol_name")
    proposed_change = arguments.get("proposed_change", "")
    diff_content = arguments.get("diff_content", "")
    change_type = arguments.get("change_type", "")

    sentinel = services.get("sentinel")
    if not sentinel:
        return "⚠️ Sentinel service not available"

    # Validate change_type — it's a required parameter, but defend against
    # unexpected values from older clients or malformed calls.
    if change_type not in VALID_CHANGE_TYPES:
        return (
            f"⚠️ Invalid or missing change_type: '{change_type}'. "
            f"Must be one of: {', '.join(sorted(VALID_CHANGE_TYPES))}. "
            f"Please re-call with a valid change_type."
        )

    output = f"# 🔍 Quick Safety Check: `{file_path}`\n\n"
    if symbol_name:
        output += f"**Symbol:** `{symbol_name}`\n\n"
    
    # Get symbol risk profile FIRST - this is the most important check
    profile = None
    if symbol_name:
        try:
            profile = await sentinel.get_symbol_risk_profile(
                symbol_name=symbol_name,
                file_path=file_path
            )
        except Exception as e:
            output += f"⚠️ Profile error: {e}\n"
    
    # Get Chesterton's fences
    fences = []
    try:
        fences = await sentinel.find_chestertons_fences(file_path)
        if fences:
            output += f"🚧 **Chesterton's Fences Found:** {len(fences)}\n\n"
            # Show top fences with rich information
            for fence in fences[:5]:
                line = fence.get('line_number', '?')
                full_code_snippet = fence.get('code', '').strip()
                code_snippet = full_code_snippet[:40]
                ellipsis = "..." if len(full_code_snippet) > 40 else ""
                insight = fence.get('insight', '')
                risk = fence.get('risk_level', 'unknown')
                recommendation = fence.get('recommendation', '')

                output += f"**Line {line}:** `{code_snippet}{ellipsis}`\n"
                if insight:
                    output += f"  - *{insight}*\n"
                output += f"  - Risk: {risk}"
                if fence.get('is_bug_fix'):
                    output += " | Bug fix"
                if fence.get('related_reverts'):
                    output += f" | {len(fence.get('related_reverts', []))} revert(s)"
                output += "\n"
                if recommendation:
                    output += f"  - 💡 {recommendation}\n"
                output += "\n"

            if len(fences) > 5:
                output += f"*...and {len(fences) - 5} more fences detected*\n\n"
    except Exception as e:
        output += f"⚠️ Fence check error: {e}\n"
    
    # Validate refactor safety
    validation = None
    try:
        validation = await sentinel.validate_refactor_safety(
            file_path=file_path,
            refactor_type="modify",
            affected_symbols=[symbol_name] if symbol_name else [],
            diff_content=proposed_change
        )
    except Exception as e:
        output += f"⚠️ Validation error: {e}\n"
    
    # Determine final risk level - PROFILE IS PRIMARY SOURCE
    # If profile says critical/high, that overrides validation
    raw_risk_level = "none"
    is_safe = True
    warnings = []
    recommendations = []

    if profile:
        profile_risk = profile.get('risk_level', 'none')
        raw_risk_level = profile_risk

        # Profile risk of critical or high = NOT SAFE
        if profile_risk in ('critical', 'high'):
            is_safe = False

        # Add warnings from profile
        if profile.get('revert_count', 0) > 0:
            warnings.append(f"🔴 This code has been reverted {profile.get('revert_count')} time(s)!")
            for r in profile.get('reverts', [])[:3]:
                warnings.append(f"   - `{r.get('revert_commit', '?')}`: {r.get('reason', 'Unknown')[:80]}")

        if profile.get('is_flapping'):
            warnings.append(f"⚠️ Code is flapping (oscillation index: {profile.get('oscillation_index', 0):.2f})")

    # Merge with validation results if available
    if validation:
        val_risk = validation.get('risk_level', 'none')
        risk_order = {'none': 0, 'low': 1, 'medium': 2, 'high': 3, 'critical': 4}

        # Use higher of the two risks
        if risk_order.get(val_risk, 0) > risk_order.get(raw_risk_level, 0):
            raw_risk_level = val_risk

        if not validation.get('is_safe', True):
            is_safe = False

        # Add validation warnings and recommendations
        warnings.extend(validation.get('warnings', []))
        recommendations.extend(validation.get('recommendations', []))

    # -----------------------------------------------------------------
    # Change-type adjustment
    #
    # The LLM declares the change_type when calling this tool.  This
    # lets us contextualise file-level risk signals properly:
    #
    #   additive  → file scars are informational; downgrade critical/high
    #   query     → no change at all; skip risk entirely
    #   other     → file scars are directly relevant; no adjustment
    # -----------------------------------------------------------------
    final_risk_level = raw_risk_level
    change_type_downgraded = False

    if change_type == "query":
        # Not a change — just asking about the code.  Show the file
        # context but don't frame it as a risk assessment.
        final_risk_level = "none"
        is_safe = True

    elif change_type == "additive" and raw_risk_level in ("critical", "high"):
        risk_downgrade = {"critical": "medium", "high": "low"}
        final_risk_level = risk_downgrade[raw_risk_level]
        is_safe = True
        change_type_downgraded = True

    # Format output based on ACTUAL safety
    if change_type and change_type != "query":
        output += f"**Change Type:** {change_type}\n\n"

    if change_type == "query":
        output += "ℹ️ **Information only — no change proposed**\n\n"
    elif change_type_downgraded:
        output += (
            f"✅ **SAFE — Additive change to a scarred file**\n\n"
            f"The proposed change is purely additive (no existing logic modified or removed). "
            f"The file has historical risk signals (reverts, oscillation) but those apply to "
            f"destructive changes — not to adding logging, comments, tests, or new code.\n\n"
            f"**File-level risk:** {raw_risk_level.upper()} → "
            f"**Effective risk for this change:** {final_risk_level.upper()}\n\n"
        )
    elif final_risk_level == 'critical':
        output += "🔴 **CRITICAL RISK - DO NOT PROCEED**\n\n"
        is_safe = False
    elif final_risk_level == 'high':
        output += "🟠 **HIGH RISK - Proceed with extreme caution**\n\n"
        is_safe = False
    elif final_risk_level == 'medium':
        output += "🟡 **MEDIUM RISK - Review before proceeding**\n\n"
    elif is_safe and final_risk_level in ('none', 'low'):
        output += "✅ **Refactor appears safe**\n\n"
    else:
        output += "🟢 **LOW RISK - Standard review recommended**\n\n"
    
    # Show warnings
    if warnings:
        output += "## ⚠️ Warnings\n\n"
        seen = set()
        for warning in warnings:
            if warning not in seen:
                output += f"- {warning}\n"
                seen.add(warning)
        output += "\n"
    
    # Show recommendations
    if recommendations:
        output += "## 📋 Recommendations\n\n"
        seen = set()
        for rec in recommendations:
            if rec not in seen:
                output += f"- {rec}\n"
                seen.add(rec)
        output += "\n"
    
    # Add symbol profile summary
    if profile:
        output += f"## 📊 Symbol Risk Profile: `{symbol_name}`\n\n"
        output += f"- **Risk Level:** {profile.get('risk_level', 'unknown').upper()}\n"
        output += f"- **Oscillation Index:** {profile.get('oscillation_index', 0):.2f}\n"
        output += f"- **Is Flapping:** {profile.get('is_flapping', False)}\n"
        output += f"- **Revert Count:** {profile.get('revert_count', 0)}\n"
        if profile.get('revert_count', 0) > 0:
            output += "\n### Related Reverts\n\n"
            for r in profile.get('reverts', [])[:3]:
                output += f"- `{r.get('revert_commit', '?')}` ({r.get('timestamp', 'unknown')[:10] if r.get('timestamp') else 'unknown'})\n"
                output += f"  {r.get('reason', 'Unknown reason')[:100]}\n"

    # Track safety check outcome
    recommendation_action = "block" if final_risk_level == "critical" else "warn" if final_risk_level in ("high", "medium") else "allow"
    telemetry.safety_check_completed(
        tool_name="historepo_quick_safety_check",
        risk_level=final_risk_level,
        recommendation=recommendation_action,
        fences_detected=len(fences) if fences else 0,
        alternative_provided=len(recommendations) > 0,
        blocked=final_risk_level == "critical",
        change_type=change_type,
        raw_risk_level=raw_risk_level,
        change_type_downgraded=change_type_downgraded,
    )
    telemetry.flush()

    return output


def _find_git_root_from_path(start_path: str) -> Optional[str]:
    """Find git repository root by searching upward from start_path."""
    if not start_path or not os.path.exists(start_path):
        return None
    
    current = os.path.abspath(start_path)
    for _ in range(15):
        git_dir = os.path.join(current, '.git')
        if os.path.isdir(git_dir):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return None
