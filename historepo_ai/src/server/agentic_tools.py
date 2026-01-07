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


# =============================================================================
# Git-Based Risk Verdict Helper (for graceful degradation during indexing)
# =============================================================================

async def _get_git_risk_verdict(file_path: str, git_service) -> Dict[str, Any]:
    """
    Returns a VERDICT with supporting evidence, not raw stats.
    Used for graceful degradation when SCIP index isn't ready.

    Returns:
        {
            "risk": "low" | "medium" | "high" | "critical",
            "evidence": ["signal 1", "signal 2", ...],
            "commit_count": int,
            "author_count": int,
            "revert_count": int
        }
    """
    from datetime import datetime, timedelta, timezone
    from collections import Counter

    if not git_service:
        return {"risk": "unknown", "evidence": ["Git service unavailable"], "commit_count": 0, "author_count": 0, "revert_count": 0}

    try:
        commits = git_service.get_file_commits(file_path, limit=50)
    except Exception as e:
        return {"risk": "unknown", "evidence": [f"Git error: {e}"], "commit_count": 0, "author_count": 0, "revert_count": 0}

    if not commits:
        return {"risk": "unknown", "evidence": ["No git history found"], "commit_count": 0, "author_count": 0, "revert_count": 0}

    now = datetime.now(timezone.utc)
    authors = Counter(c.author.name for c in commits)
    recent = [c for c in commits if c.committed_datetime.replace(tzinfo=timezone.utc) > now - timedelta(days=30)]
    reverts = [c for c in commits if 'revert' in c.message.lower()]
    age_days = (now - commits[-1].committed_datetime.replace(tzinfo=timezone.utc)).days

    # Compute verdict
    evidence = []
    risk_score = 0

    if reverts:
        risk_score += 3
        for r in reverts[:2]:  # Only show top 2 reverts
            msg = r.message.split('\n')[0][:50]
            evidence.append(f"Revert `{r.hexsha[:7]}`: {msg}")

    if len(recent) > 5:
        risk_score += 2
        evidence.append(f"Hotspot: {len(recent)} changes in 30 days")

    if len(authors) == 1:
        risk_score += 1
        evidence.append(f"Single author: {list(authors.keys())[0]}")

    if age_days > 730:
        risk_score += 1
        evidence.append(f"Legacy: {age_days // 365}+ years old")

    # Map to verdict
    if risk_score >= 4:
        risk = "critical"
    elif risk_score >= 3:
        risk = "high"
    elif risk_score >= 2:
        risk = "medium"
    else:
        risk = "low"

    return {
        "risk": risk,
        "evidence": evidence,
        "commit_count": len(commits),
        "author_count": len(authors),
        "revert_count": len(reverts)
    }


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
                    "diff_content": {
                        "type": "string",
                        "description": "Unified diff of the change (optional)"
                    },
                    "repo_path": {
                        "type": "string",
                        "default": "."
                    }
                },
                "required": ["file_path"]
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
                        "description": "Maximum commits to analyze",
                        "default": 100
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
- state: pending, running, completed, failed, cancelled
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
            description="""Cancel a running analysis job.

Stops the analysis gracefully at the next checkpoint.
The job state will change to 'cancelled'.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "job_id": {
                        "type": "string",
                        "description": "Job ID to cancel"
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

    elif name == "historepo_why_does_this_exist":
        file_path = arguments["file_path"]
        symbol_name = arguments.get("symbol_name")

        git_service = services.get("git")
        sentinel_service = services.get("sentinel")
        temporal_service = services.get("temporal")
        legend_service = services.get("legend")

        # Import indexing status
        from services.indexing_status import get_indexing_status
        status = get_indexing_status()

        # ALWAYS get git-based verdict first (instant)
        verdict = await _get_git_risk_verdict(file_path, git_service)
        risk_emoji = {"low": "🟢", "medium": "🟡", "high": "🟠", "critical": "🔴"}.get(verdict["risk"], "⚪")

        # ========== QUICK MODE (indexing not ready) ==========
        if not status.is_ready:
            output = f"# 🔍 `{file_path}` — Quick Analysis\n\n"
            # Can't reliably detect if analysis is running from Python side
            # (TypeScript extension manages jobs separately), so just say "Analyzing..."
            if status.message:
                output += f"> ⏳ {status.message}\n\n"
            else:
                output += "> ⏳ Analyzing...\n\n"
            output += f"## Risk: {risk_emoji} {verdict['risk'].upper()}\n\n"

            if verdict["evidence"]:
                # Lead with primary signal
                output += f"**{verdict['evidence'][0]}**"
                if len(verdict["evidence"]) > 1:
                    output += f" + {len(verdict['evidence'])-1} more signal(s)"
                output += "\n\n"

                output += "### Evidence\n"
                for e in verdict["evidence"]:
                    output += f"- {e}\n"
                output += "\n"
            else:
                output += f"*{verdict['commit_count']} commits, {verdict['author_count']} authors*\n\n"

            output += "### Recommendation\n"
            if verdict["risk"] in ("high", "critical"):
                output += "Treat as Chesterton's Fence. Review revert history before any changes.\n"
            elif verdict["risk"] == "medium":
                output += "Proceed with caution. Add tests before modifying.\n"
            elif verdict["risk"] == "unknown":
                output += "Unable to assess risk — manual review required.\n"
            else:
                output += "Standard review process.\n"

            output += "\n---\n*Full dependency analysis available after indexing.*"
            return [TextContent(type="text", text=output)]

        # ========== FULL MODE (indexing ready) ==========
        output = f"# 🔍 `{file_path}` — Full Analysis\n\n"
        output += f"## Risk: {risk_emoji} {verdict['risk'].upper()}\n\n"

        # Collect additional signals from full analysis
        additional_signals = []
        fences = []

        # Get Chesterton's Fences
        if sentinel_service:
            try:
                fences = await sentinel_service.find_chestertons_fences(file_path)
                if fences:
                    additional_signals.append(f"{len(fences)} Chesterton's Fence(s)")
            except Exception:
                pass  # Sentinel failures are non-fatal; continue with available signals

        # Get dependent count if temporal service available
        dependent_count = 0
        if temporal_service and symbol_name:
            try:
                graph = getattr(temporal_service, '_nx_dependency_graph', None)
                if not graph and hasattr(temporal_service, '_load_analysis_state'):
                    await temporal_service._load_analysis_state()
                    graph = getattr(temporal_service, '_nx_dependency_graph', None)
                if graph:
                    # Try to find dependents
                    for sym_id, _ in graph.iter_symbols():
                        if symbol_name.lower() in sym_id.lower():
                            deps = graph.get_dependents(sym_id)
                            dependent_count = len(deps)
                            break
                    if dependent_count > 0:
                        additional_signals.append(f"{dependent_count} dependents")
            except Exception:
                pass  # Graph query failures are non-fatal; continue with available signals

        # Lead with combined verdict
        summary_parts = []
        if verdict["revert_count"]:
            summary_parts.append(f"{verdict['revert_count']} revert(s)")
        summary_parts.extend(additional_signals)

        if summary_parts:
            output += f"**{' + '.join(summary_parts)}** — proceed with caution.\n\n"

        # Evidence section (condensed)
        if verdict["evidence"]:
            output += "### Evidence\n"
            for e in verdict["evidence"][:3]:
                output += f"- {e}\n"
            output += "\n"

        # Chesterton's Fences (condensed - top 2 only)
        if fences:
            output += "### Chesterton's Fences\n"
            for fence in fences[:2]:
                line_num = fence.get('line_number', '?')
                insight = fence.get('insight', fence.get('reason', 'Unknown'))[:80]
                output += f"- Line {line_num}: {insight}\n"
            if len(fences) > 2:
                output += f"- ... and {len(fences) - 2} more\n"
            output += "\n"

        # Living legend (condensed - just the narrative if available)
        if legend_service:
            try:
                legend = await legend_service.get_or_create_legend(file_path)
                if legend and hasattr(legend, 'narrative') and legend.narrative:
                    # Just first 200 chars
                    narrative = legend.narrative[:200]
                    if len(legend.narrative) > 200:
                        narrative += "..."
                    output += f"### Story\n{narrative}\n\n"
            except Exception:
                pass  # Legend service failures are non-fatal; continue without narrative

        # Recommendation
        output += "### Recommendation\n"
        if verdict["risk"] in ("high", "critical"):
            if verdict["revert_count"]:
                output += "**DO NOT MODIFY** without reviewing revert commits. "
            output += "This is load-bearing code.\n"
        elif verdict["risk"] == "medium":
            output += "Add tests before modifying. Check impact with `predict_change_impact`.\n"
        else:
            output += "Standard review process.\n"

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
        max_commits = arguments.get("max_commits", 100)
        languages = arguments.get("languages")
        force_full = arguments.get("force_full", False)

        # When force_full=True, use incremental=False to re-analyze all commits
        incremental = not force_full

        if not services.get("temporal"):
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

        # Create a cancellation checker
        def is_cancelled() -> bool:
            """Check if the job has been cancelled."""
            return router.is_job_cancelled(job_id)

        # Define the work function with progress reporting
        async def do_analysis():
            result = await services["temporal"].analyze_repository(
                max_commits=max_commits,
                languages=languages,
                incremental=incremental,
                progress_callback=progress_callback,
                cancellation_check=is_cancelled  # Pass cancellation checker
            )

            # If we got here without exception, semantic artifacts should be usable.
            # Mark system READY so tools don't keep falling back to "cached/loading" mode.
            try:
                from services.indexing_status import mark_ready
                mark_ready()
                print("[IndexingStatus] mark_ready() called after analyze_repository() completion", file=sys.stderr)
            except Exception:
                # Never fail the job due to readiness bookkeeping
                pass

            return result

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
        
        if state == "running":
            output += "\n*Keep polling until state is 'completed' or 'failed'*"

        return [TextContent(type="text", text=output)]

    # ============== historepo_cancel_job ==============
    elif name == "historepo_cancel_job":
        job_id = arguments["job_id"]

        router = get_agentic_router()
        cancelled = router.cancel_job(job_id)

        if cancelled:
            output = f"# 🛑 Job Cancelled\n\n"
            output += f"**Job ID:** `{job_id}`\n\n"
            output += "The analysis will stop at the next checkpoint.\n"
        else:
            status = router.get_job_status(job_id)
            if not status:
                output = f"❌ Job `{job_id}` not found."
            else:
                output = f"⚠️ Job `{job_id}` cannot be cancelled (state: {status['state']})."

        return [TextContent(type="text", text=output)]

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
                # Resolve symbol to SCIP ID
                resolved_id = None
                for node_id in graph.graph.nodes():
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
                            pass  # Transitive query can fail on large graphs; direct deps suffice
                    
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

async def _handle_quick_safety_check(
    arguments: Dict[str, Any],
    services: Dict[str, Any]
) -> str:
    """
    Handle the quick safety check tool with graceful degradation.

    - If indexing not ready: return git-based quick analysis
    - If ready: full sentinel analysis
    """
    from services.indexing_status import get_indexing_status

    file_path = arguments["file_path"]
    symbol_name = arguments.get("symbol_name")
    proposed_change = arguments.get("proposed_change", "")

    git_service = services.get("git")
    sentinel = services.get("sentinel")
    status = get_indexing_status()

    # ALWAYS get git-based verdict first (instant)
    verdict = await _get_git_risk_verdict(file_path, git_service)
    risk_emoji = {"low": "🟢", "medium": "🟡", "high": "🟠", "critical": "🔴"}.get(verdict["risk"], "⚪")

    # ========== QUICK MODE (indexing not ready OR no sentinel) ==========
    if not status.is_ready or not sentinel:
        output = f"# 🔍 Safety Check: `{file_path}`\n\n"
        if not status.is_ready:
            if status.message:
                output += f"> ⏳ Quick mode ({status.message})\n\n"
            else:
                output += "> ⏳ Quick mode (analyzing...)\n\n"
        output += f"## Verdict: {risk_emoji} {verdict['risk'].upper()} RISK\n\n"

        if verdict["evidence"]:
            for e in verdict["evidence"]:
                output += f"- {e}\n"
            output += "\n"
        else:
            output += f"*{verdict['commit_count']} commits, {verdict['author_count']} authors*\n\n"

        output += "### Action Required\n"
        if verdict["risk"] in ("high", "critical"):
            output += "Review revert history before proceeding.\n"
        elif verdict["risk"] == "medium":
            output += "Add tests before modifying.\n"
        elif verdict["risk"] == "unknown":
            output += "Unable to assess risk — manual review required.\n"
        else:
            output += "Standard review.\n"

        output += "\n---\n*Full sentinel analysis available after indexing.*"
        return output

    # ========== FULL MODE (indexing ready + sentinel available) ==========
    output = f"# 🔍 Safety Check: `{file_path}`\n\n"

    # Collect all signals
    warnings = list(verdict["evidence"])  # Start with git signals
    fences = []
    profile = None

    # Get symbol risk profile
    if symbol_name:
        try:
            profile = await sentinel.get_symbol_risk_profile(
                symbol_name=symbol_name,
                file_path=file_path
            )
            if profile and profile.get('revert_count', 0) > 0:
                warnings.insert(0, f"🔴 Reverted {profile.get('revert_count')} time(s)")
        except Exception:
            pass  # Risk profile query failures are non-fatal; continue with git signals

    # Get Chesterton's fences
    try:
        fences = await sentinel.find_chestertons_fences(file_path)
        if fences:
            warnings.append(f"🚧 {len(fences)} Chesterton's Fence(s)")
    except Exception:
        pass  # Fence query failures are non-fatal; continue with available warnings

    # Validate refactor safety
    validation = None
    try:
        validation = await sentinel.validate_refactor_safety(
            file_path=file_path,
            refactor_type="modify",
            affected_symbols=[symbol_name] if symbol_name else [],
            diff_content=proposed_change
        )
    except Exception:
        pass  # Validation failures are non-fatal; proceed with git-based verdict

    # Determine final risk level
    final_risk = verdict["risk"]
    risk_order = {'unknown': 0, 'low': 1, 'medium': 2, 'high': 3, 'critical': 4}

    if profile:
        profile_risk = profile.get('risk_level', 'low')
        if risk_order.get(profile_risk, 0) > risk_order.get(final_risk, 0):
            final_risk = profile_risk

    if validation:
        val_risk = validation.get('risk_level', 'low')
        if risk_order.get(val_risk, 0) > risk_order.get(final_risk, 0):
            final_risk = val_risk
        warnings.extend(validation.get('warnings', []))

    risk_emoji = {"low": "🟢", "medium": "🟡", "high": "🟠", "critical": "🔴"}.get(final_risk, "⚪")

    # Lead with verdict
    output += f"## Verdict: {risk_emoji} {final_risk.upper()} RISK\n\n"

    # Condensed signals
    if warnings:
        unique_warnings = list(dict.fromkeys(warnings))[:5]  # Dedupe, limit to 5
        for w in unique_warnings:
            output += f"- {w}\n"
        output += "\n"

    # Fences (condensed)
    if fences:
        output += "### Chesterton's Fences\n"
        for fence in fences[:2]:
            line = fence.get('line_number', '?')
            insight = fence.get('insight', fence.get('reason', 'Unknown'))[:60]
            output += f"- Line {line}: {insight}\n"
        if len(fences) > 2:
            output += f"- ... and {len(fences) - 2} more\n"
        output += "\n"

    # Recommendation
    output += "### Recommendation\n"
    if final_risk == "critical":
        output += "**DO NOT PROCEED.** This code has been reverted multiple times.\n"
    elif final_risk == "high":
        output += "Review all reverts and fences before making changes.\n"
    elif final_risk == "medium":
        output += "Add tests before modifying. Run `historepo_why_does_this_exist` for context.\n"
    else:
        output += "Standard review process.\n"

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