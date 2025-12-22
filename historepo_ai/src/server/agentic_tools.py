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
from typing import Dict, List, Any, Optional
from services import graph
from mcp.types import Tool, TextContent

from .agentic_router import get_agentic_router, JobState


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
        # ============== Cross-File Search Result Tool ==============
        Tool(
            name="historepo_report_cross_file_findings",
            description="""Report cross-file search findings to adjust risk assessment.

After performing the cross-file search instructed by quick_safety_check,
use this tool to report your findings and get an adjusted risk assessment.

This completes the safety check workflow:
1. Run historepo_quick_safety_check (gets preliminary risk + search instructions)
2. Perform the cross-file search as instructed
3. Run this tool to report findings and get final risk

Returns: Adjusted risk level and safe-to-proceed determination.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol_name": {
                        "type": "string",
                        "description": "The symbol that was searched for"
                    },
                    "preliminary_risk": {
                        "type": "string",
                        "enum": ["none", "low", "medium", "high", "critical"],
                        "description": "The preliminary risk from quick_safety_check"
                    },
                    "files_found": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of files containing references"
                    },
                    "reference_count": {
                        "type": "integer",
                        "description": "Total number of references found"
                    },
                    "critical_path_files": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Files in critical paths (api/, handlers/, core/, etc.)"
                    },
                    "test_files": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Test files containing references"
                    }
                },
                "required": ["symbol_name", "preliminary_risk", "files_found", "reference_count"]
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

    if name == "historepo_why_does_this_exist":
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
                output += f"## 📖 Living Legend\n\n*Unable to generate: {e}*\n\n"
        
        # Step 2: Check for Chesterton's Fences
        if sentinel_service:
            try:
                fences = await sentinel_service.find_chestertons_fences(file_path)
                if fences:
                    output += "## 🚧 Chesterton's Fences Detected\n\n"
                    for fence in fences:
                        output += f"### `{fence.get('symbol', 'Unknown')}`\n"
                        output += f"- **Reason:** {fence.get('reason', 'Unknown')}\n"
                        output += f"- **Added in:** `{fence.get('commit', 'Unknown')[:8]}`\n"
                        output += f"- **Risk Level:** {fence.get('risk_level', 'Unknown')}\n\n"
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
        
        return [TextContent(type="text", text=output)]
    
    # ============== historepo_architecture_audit ==============
    if name == "historepo_architecture_audit":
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
        
        if not services.get("temporal"):
            return [TextContent(
                type="text",
                text="❌ Temporal service not available. Run `historepo_status` to check."
            )]
        router = get_agentic_router()
        # Create async job
        job_id = router.create_job("full_analysis")
        
        # Define the work function
        async def do_analysis():
            return await services["temporal"].analyze_repository(
                max_commits=max_commits,
                languages=languages,
                incremental=True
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
        
        return [TextContent(
            type="text",
            text=f"# 🚀 Full Analysis Started\n\n"
                 f"**Job ID:** `{job_id}`\n\n"
                 f"Analyzing up to {max_commits} commits.\n\n"
                 f"Poll status with:\n```\n/historepo_check_job_status job_id=\"{job_id}\"\n```\n\n"
                 f"This may take several minutes for large repositories."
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
            "timeout": "⏰"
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
                output += f"- Commits analyzed: {result.commits_analyzed}\n"
                output += f"- Symbols tracked: {result.symbols_tracked}\n"
        
        if state == "failed" and status.get("error"):
            output += f"## ❌ Error\n\n```\n{status['error']}\n```\n"
        
        if state == "running":
            output += "\n*Keep polling until state is 'completed' or 'failed'*"
        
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
    
    # ============== NEW: Handle cross-file search results ==============
    elif name == "historepo_report_cross_file_findings":
        result = await _handle_cross_file_findings(arguments, services)
        return [TextContent(type="text", text=result)]
    
    return [TextContent(type="text", text=f"Unknown agentic tool: {name}")]

async def _handle_cross_file_findings(
    arguments: Dict[str, Any],
    services: Dict[str, Any]
) -> str:
    """Handle cross-file search results and provide adjusted risk assessment."""
    
    symbol_name = arguments["symbol_name"]
    preliminary_risk = arguments["preliminary_risk"]
    files_found = arguments.get("files_found", [])
    reference_count = arguments.get("reference_count", 0)
    critical_path_files = arguments.get("critical_path_files", [])
    test_files = arguments.get("test_files", [])
    
    # Calculate adjusted risk
    adjusted_risk, adjustment_reason = _calculate_adjusted_risk(
        preliminary_risk=preliminary_risk,
        files_found=len(files_found),
        reference_count=reference_count,
        critical_path_count=len(critical_path_files),
        has_tests=len(test_files) > 0,
    )
    
    # Determine if safe to proceed
    is_safe = adjusted_risk in ("none", "low")
    proceed_with_caution = adjusted_risk == "medium"
    
    # Build output
    output = f"# 📊 Cross-File Search Results: `{symbol_name}`\n\n"
    
    # Summary table
    output += "## Summary\n\n"
    output += "| Metric | Value |\n"
    output += "|--------|-------|\n"
    output += f"| Files with references | {len(files_found)} |\n"
    output += f"| Total references | {reference_count} |\n"
    output += f"| Critical path hits | {len(critical_path_files)} |\n"
    output += f"| Test files | {len(test_files)} |\n"
    output += f"| Preliminary risk | {preliminary_risk.upper()} |\n"
    output += f"| **Adjusted risk** | **{adjusted_risk.upper()}** |\n\n"
    
    # Risk change visualization
    risk_order = ["none", "low", "medium", "high", "critical"]
    prelim_idx = risk_order.index(preliminary_risk) if preliminary_risk in risk_order else 0
    adj_idx = risk_order.index(adjusted_risk) if adjusted_risk in risk_order else 0
    
    if adj_idx > prelim_idx:
        output += f"⬆️ **Risk INCREASED** from {preliminary_risk.upper()} to {adjusted_risk.upper()}\n\n"
    elif adj_idx < prelim_idx:
        output += f"⬇️ **Risk DECREASED** from {preliminary_risk.upper()} to {adjusted_risk.upper()}\n\n"
    else:
        output += f"➡️ **Risk UNCHANGED** at {adjusted_risk.upper()}\n\n"
    
    output += f"**Reason:** {adjustment_reason}\n\n"
    
    # Critical path warnings
    if critical_path_files:
        output += "## ⚠️ Critical Path Files Affected\n\n"
        output += "These files are in high-impact locations:\n\n"
        for f in critical_path_files[:10]:
            output += f"- `{f}`\n"
        if len(critical_path_files) > 10:
            output += f"- *...and {len(critical_path_files) - 10} more*\n"
        output += "\n"
    
    # Test coverage note
    if test_files:
        output += "## ✅ Test Coverage Detected\n\n"
        output += f"Found {len(test_files)} test file(s) with references:\n\n"
        for f in test_files[:5]:
            output += f"- `{f}`\n"
        output += "\n"
        output += "This is good - ensure tests pass after changes.\n\n"
    else:
        output += "## ⚠️ No Test Coverage Found\n\n"
        output += "No test files reference this symbol. Consider:\n"
        output += "- Adding tests before making changes\n"
        output += "- Extra careful review of changes\n\n"
    
    # Final verdict
    output += "---\n\n"
    output += "## 🎯 Final Verdict\n\n"
    
    if adjusted_risk == "critical":
        output += """
🔴 **CRITICAL RISK - DO NOT PROCEED**

This symbol has extensive cross-file dependencies including critical path files.
Changing it will likely cause widespread breakage.

**Required Actions:**
1. Document all dependent files
2. Create comprehensive test coverage
3. Consider deprecation strategy instead of immediate change
4. Get team review before proceeding
5. Have rollback plan ready
"""
    elif adjusted_risk == "high":
        output += """
🟠 **HIGH RISK - Proceed with Extreme Caution**

Significant cross-file dependencies detected.

**Required Actions:**
1. Update ALL identified dependent files
2. Run full test suite after changes
3. Consider incremental rollout
4. Monitor for breakage after deployment

**Files to update:**
"""
        for f in files_found[:15]:
            output += f"- `{f}`\n"
        if len(files_found) > 15:
            output += f"- *...and {len(files_found) - 15} more*\n"
            
    elif adjusted_risk == "medium":
        output += """
🟡 **MEDIUM RISK - Proceed with Caution**

Some cross-file dependencies exist.

**Recommended Actions:**
1. Review each dependent file
2. Update references as needed
3. Run relevant tests
4. Verify no breaking changes

**Files to check:**
"""
        for f in files_found[:10]:
            output += f"- `{f}`\n"
            
    elif adjusted_risk == "low":
        output += """
🟢 **LOW RISK - Safe to Proceed**

Minimal cross-file dependencies.

**Standard Precautions:**
1. Update any identified dependent files
2. Run tests
3. Review changes before commit
"""
    else:
        output += """
✅ **SAFE - No Cross-File Dependencies**

No additional dependencies found beyond SCIP analysis.
Proceed with standard code review practices.
"""
    
    return output


def _calculate_adjusted_risk(
    preliminary_risk: str,
    files_found: int,
    reference_count: int,
    critical_path_count: int,
    has_tests: bool,
) -> tuple:
    """Calculate adjusted risk based on cross-file search findings."""
    
    risk_order = ["none", "low", "medium", "high", "critical"]
    current_idx = risk_order.index(preliminary_risk) if preliminary_risk in risk_order else 1
    
    adjustment = 0
    reasons = []
    
    # Adjust based on files found
    if files_found == 0:
        # No change or slight decrease
        if current_idx > 0 and reference_count == 0:
            adjustment = -1
            reasons.append("No cross-file references found")
    elif files_found <= 3:
        adjustment = 1
        reasons.append(f"{files_found} files reference this symbol")
    elif files_found <= 10:
        adjustment = 2
        reasons.append(f"{files_found} files reference this symbol - significant coupling")
    else:
        adjustment = 3
        reasons.append(f"{files_found} files reference this symbol - extensive coupling")
    
    # Critical path multiplier
    if critical_path_count > 0:
        adjustment += 1
        reasons.append(f"{critical_path_count} critical path file(s) affected")
    
    # Test coverage can slightly reduce risk
    if has_tests and adjustment > 0:
        adjustment = max(0, adjustment - 1)
        reasons.append("Test coverage exists - partial risk mitigation")
    
    # Calculate final risk
    new_idx = max(0, min(len(risk_order) - 1, current_idx + adjustment))
    adjusted_risk = risk_order[new_idx]
    
    # Build reason string
    reason = "; ".join(reasons) if reasons else "No significant findings"
    
    return adjusted_risk, reason

async def _handle_quick_safety_check(
    arguments: Dict[str, Any],
    services: Dict[str, Any]
) -> str:
    """Handle the quick safety check tool with cross-file search instructions."""
    file_path = arguments["file_path"]
    symbol_name = arguments.get("symbol_name")
    proposed_change = arguments.get("proposed_change", "")
    
    sentinel = services.get("sentinel")
    temporal = services.get("temporal")
    
    output = f"# 🔍 Quick Safety Check: `{file_path}`\n\n"
    if symbol_name:
        output += f"**Symbol:** `{symbol_name}`\n\n"
    
    # ============== Phase 1: SCIP + Sentinel Analysis ==============
    output += "## Phase 1: Static Analysis\n\n"
    
    # Get symbol risk profile
    profile = None
    if symbol_name and sentinel:
        try:
            profile = await sentinel.get_symbol_risk_profile(
                symbol_name=symbol_name,
                file_path=file_path
            )
        except Exception as e:
            output += f"⚠️ Profile error: {e}\n"
    
    # Get Chesterton's fences
    fences = []
    if sentinel:
        try:
            fences = await sentinel.find_chestertons_fences(file_path)
            if fences:
                output += f"🚧 **Chesterton's Fences Found:** {len(fences)}\n"
                for fence in fences[:3]:
                    line = fence.get('line_number', '?')
                    reasons = fence.get('detection_reasons', [])
                    output += f"  - Line {line}: {', '.join(reasons[:2])}\n"
                output += "\n"
        except Exception as e:
            output += f"⚠️ Fence check error: {e}\n"
    
    # Validate refactor safety
    validation = None
    if sentinel:
        try:
            validation = await sentinel.validate_refactor_safety(
                file_path=file_path,
                refactor_type="modify",
                affected_symbols=[symbol_name] if symbol_name else [],
                diff_content=proposed_change
            )
        except Exception as e:
            output += f"⚠️ Validation error: {e}\n"
    
    # ============== Phase 2: SCIP Dependency Analysis ==============
    scip_analysis = None
    cross_file_context = None
    
    if symbol_name and temporal:
        try:
            output += "### SCIP Dependency Analysis\n\n"
            
            # Get the dependency graph
            nx_graph = getattr(temporal, '_nx_dependency_graph', None)
            if not nx_graph:
                context = await temporal.get_temporal_context()
                nx_graph = getattr(temporal, '_nx_dependency_graph', None)
            
            if nx_graph and nx_graph.total_nodes > 0:
                # Try to resolve the symbol
                resolved_id = await _resolve_symbol_for_safety_check(symbol_name, nx_graph)
                
                if resolved_id:
                    # Get dependents
                    direct_dependents = nx_graph.get_dependents(resolved_id)
                    transitive_dependents = nx_graph.get_transitive_dependents(resolved_id)
                    
                    # Get affected files
                    affected_files = _extract_affected_files_from_graph(
                        list(direct_dependents) + list(transitive_dependents),
                        nx_graph
                    )
                    
                    # Get symbol data
                    symbol_data = nx_graph.get_symbol(resolved_id)
                    symbol_kind = symbol_data.get("kind", "unknown") if symbol_data else "unknown"
                    
                    output += f"- **Direct dependents:** {len(direct_dependents)}\n"
                    output += f"- **Transitive dependents:** {len(transitive_dependents)}\n"
                    output += f"- **Affected files:** {len(affected_files)}\n\n"
                    
                    # Assess SCIP confidence
                    scip_confidence, limitations = _assess_scip_confidence_for_safety(
                        symbol_data=symbol_data,
                        direct_dependents=len(direct_dependents),
                        file_path=file_path,
                    )
                    
                    output += f"**SCIP Confidence:** {_format_confidence_badge(scip_confidence)}\n"
                    if limitations:
                        output += "\n**Limitations:**\n"
                        for lim in limitations[:3]:
                            output += f"- {lim}\n"
                    output += "\n"
                    
                    # Build cross-file search context
                    cross_file_context = _build_cross_file_search_context(
                        symbol_name=symbol_name,
                        symbol_kind=symbol_kind,
                        source_file=file_path,
                        scip_dependents=len(direct_dependents),
                        scip_affected_files=affected_files,
                        scip_confidence=scip_confidence,
                        preliminary_risk=profile.get('risk_level', 'low') if profile else 'low',
                    )
                    
                    scip_analysis = {
                        "direct_dependents": len(direct_dependents),
                        "transitive_dependents": len(transitive_dependents),
                        "affected_files": affected_files,
                        "confidence": scip_confidence,
                    }
                else:
                    output += f"⚠️ Symbol `{symbol_name}` not found in SCIP index.\n"
                    output += "Cross-file search is **required** for accurate analysis.\n\n"
                    
                    # Build search context even without SCIP data
                    cross_file_context = _build_cross_file_search_context(
                        symbol_name=symbol_name,
                        symbol_kind="unknown",
                        source_file=file_path,
                        scip_dependents=0,
                        scip_affected_files=[],
                        scip_confidence="low",
                        preliminary_risk=profile.get('risk_level', 'medium') if profile else 'medium',
                    )
            else:
                output += "⚠️ Dependency graph not available.\n\n"
        except Exception as e:
            output += f"⚠️ SCIP analysis error: {e}\n\n"
            traceback.print_exc(file=sys.stderr)
    
    # ============== Determine Preliminary Risk ==============
    final_risk_level = "none"
    is_safe = True
    warnings = []
    recommendations = []
    
    if profile:
        profile_risk = profile.get('risk_level', 'none')
        final_risk_level = profile_risk
        
        if profile_risk in ('critical', 'high'):
            is_safe = False
        
        if profile.get('revert_count', 0) > 0:
            warnings.append(f"🔴 This code has been reverted {profile.get('revert_count')} time(s)!")
            for r in profile.get('reverts', [])[:3]:
                warnings.append(f"   - `{r.get('revert_commit', '?')}`: {r.get('reason', 'Unknown')[:80]}")
        
        if profile.get('is_flapping'):
            warnings.append(f"⚠️ Code is flapping (oscillation index: {profile.get('oscillation_index', 0):.2f})")
    
    if validation:
        val_risk = validation.get('risk_level', 'none')
        risk_order = {'none': 0, 'low': 1, 'medium': 2, 'high': 3, 'critical': 4}
        
        if risk_order.get(val_risk, 0) > risk_order.get(final_risk_level, 0):
            final_risk_level = val_risk
        
        if not validation.get('is_safe', True):
            is_safe = False
        
        warnings.extend(validation.get('warnings', []))
        recommendations.extend(validation.get('recommendations', []))
    
    # ============== Format Preliminary Risk ==============
    output += "## Preliminary Risk Assessment\n\n"
    
    if final_risk_level == 'critical':
        output += "🔴 **CRITICAL RISK - DO NOT PROCEED WITHOUT CROSS-FILE SEARCH**\n\n"
        is_safe = False
    elif final_risk_level == 'high':
        output += "🟠 **HIGH RISK - Cross-file search required before proceeding**\n\n"
        is_safe = False
    elif final_risk_level == 'medium':
        output += "🟡 **MEDIUM RISK - Cross-file search recommended**\n\n"
    elif is_safe and final_risk_level in ('none', 'low'):
        output += "🟢 **LOW RISK - But verify with cross-file search**\n\n"
    else:
        output += "🟢 **LOW RISK - Standard review recommended**\n\n"
    
    # Show warnings
    if warnings:
        output += "### ⚠️ Warnings\n\n"
        seen = set()
        for warning in warnings:
            if warning not in seen:
                output += f"- {warning}\n"
                seen.add(warning)
        output += "\n"
    
    # Show recommendations
    if recommendations:
        output += "### 📋 Recommendations\n\n"
        seen = set()
        for rec in recommendations:
            if rec not in seen:
                output += f"- {rec}\n"
                seen.add(rec)
        output += "\n"
    
    # Add symbol profile summary
    if profile:
        output += f"### 📊 Symbol Risk Profile: `{symbol_name}`\n\n"
        output += f"- **Risk Level:** {profile.get('risk_level', 'unknown').upper()}\n"
        output += f"- **Oscillation Index:** {profile.get('oscillation_index', 0):.2f}\n"
        output += f"- **Is Flapping:** {profile.get('is_flapping', False)}\n"
        output += f"- **Revert Count:** {profile.get('revert_count', 0)}\n"
        if profile.get('revert_count', 0) > 0:
            output += "\n#### Related Reverts\n\n"
            for r in profile.get('reverts', [])[:3]:
                output += f"- `{r.get('revert_commit', '?')}` ({r.get('timestamp', 'unknown')[:10] if r.get('timestamp') else 'unknown'})\n"
                output += f"  {r.get('reason', 'Unknown reason')[:100]}\n"
        output += "\n"
    
    # ============== Phase 3: Cross-File Search Instructions ==============
    output += "---\n\n"
    output += "## Phase 2: Cross-File Reference Search\n\n"
    
    if cross_file_context:
        output += cross_file_context.to_full_agent_prompt()
    elif symbol_name:
        # Fallback: Generate basic search instructions
        output += _generate_fallback_search_instructions(symbol_name, file_path)
    else:
        output += """
**No symbol specified.** To get cross-file analysis:
1. Specify the `symbol_name` parameter
2. Or manually search for key functions/classes in the file

```bash
# Find all references to functions in this file
grep -rn "from.*{file_path}.*import" . --include="*.py"
""".format(file_path=file_path.replace('/', '.').replace('.py', ''))


    # ============== Final Instructions ==============  
    output += """
    🎯 Final Safety Checklist
Before making changes:

 Completed cross-file search (see instructions above)
 Verified no critical path dependencies (API, handlers, core)
 Confirmed test coverage exists for affected code
 Risk level adjusted based on cross-file findings
 All dependent files identified for update
Decision Matrix
Preliminary Risk	Cross-File Findings	Action
LOW	0 additional refs	✅ Proceed with standard review
LOW	1-3 refs	⚠️ Review each dependent
LOW	4+ refs	🔴 Reconsider - may be load-bearing
MEDIUM	0 refs	✅ Proceed with caution
MEDIUM	Any refs	🟠 Careful review required
HIGH/CRITICAL	Any	🔴 Stop and investigate thoroughly
"""
    return output


def _generate_fallback_search_instructions(symbol_name: str, file_path: str) -> str:
    """Generate basic search instructions when full context unavailable."""
    import re
    escaped_name = re.escape(symbol_name)
    return f"""
Search for {symbol_name} References
SCIP analysis was not available. Manual cross-file search is REQUIRED.

Quick Search Commands:
# Find all imports of this symbol
grep -rn "import.*{symbol_name}" . --include="*.py" --exclude-dir=".venv" --exclude-dir="__pycache__"

# Find all usages
grep -rn "{symbol_name}" . --include="*.py" --exclude-dir=".venv" --exclude-dir="__pycache__" --exclude-dir="tests"
VS Code Search:

Search: {symbol_name}
Files to include: *.py
Files to exclude: **/test_*, **/.venv/**, **/__pycache__/**
Patterns to Look For:

from ... import {symbol_name} — Direct imports
{symbol_name}( — Function/class instantiation
.{symbol_name}( — Method calls
: {symbol_name} — Type hints
class ...({symbol_name}) — Inheritance
After searching, report:

1. Number of files with references
2. Any critical path files (api/, handlers/, core/)
3. Adjusted risk level based on findings
"""

def _build_cross_file_search_context(
symbol_name: str,
symbol_kind: str,
source_file: str,
scip_dependents: int,
scip_affected_files: List[str],
scip_confidence: str,
preliminary_risk: str,
    ) -> "AgenticSearchContext":
    """Build the complete cross-file search context for the agent."""
    # Import here to avoid circular imports
    from models.cross_file_search import AgenticSearchContext, CrossFileSearchInstruction
    from services.temporal.cross_file_pattern_generator import get_pattern_generator, SymbolCategory, ResolvedSymbolInfo
    # Map kind to category
    category_map = {
        "class": SymbolCategory.CLASS,
        "function": SymbolCategory.FUNCTION,
        "method": SymbolCategory.METHOD,
        "module": SymbolCategory.MODULE,
    }
    category = category_map.get(symbol_kind, SymbolCategory.FUNCTION)

    # Build ResolvedSymbolInfo
    symbol_info = ResolvedSymbolInfo(
        scip_id="",
        display_name=symbol_name,
        qualified_name=symbol_name,
        category=category,
        kind=symbol_kind,
        file_path=source_file,
    )

    # Generate search instruction
    generator = get_pattern_generator()
    search_instruction = generator.generate_instruction(
        symbol_info=symbol_info,
        known_dependents=scip_dependents,
        known_files=scip_affected_files,
    )

    return AgenticSearchContext(
        symbol_name=symbol_name,
        symbol_kind=symbol_kind,
        source_file=source_file,
        scip_dependents=scip_dependents,
        scip_affected_files=scip_affected_files,
        scip_confidence=scip_confidence,
        preliminary_risk=preliminary_risk,
        search_instruction=search_instruction,
    )

async def _resolve_symbol_for_safety_check(
    symbol_name: str,
    graph
) -> Optional[str]:
    """Resolve a human-friendly name to SCIP ID for safety check."""
    
    def _get_symbol_id(item) -> Optional[str]:
        """Extract symbol ID from various data formats."""
        if isinstance(item, str):
            return item
        if isinstance(item, dict):
            # Try common key names for symbol ID
            for key in ('symbol_id', 'scip_id', 'id', 'name', 'symbol'):
                if key in item and isinstance(item[key], str):
                    return item[key]
        if hasattr(item, 'symbol_id'):
            return item.symbol_id
        if hasattr(item, 'scip_id'):
            return item.scip_id
        return None
    
    def _get_display_name(graph, sym_id: str) -> str:
        """Safely get display name from graph."""
        if not isinstance(sym_id, str):
            return str(sym_id)
        try:
            if hasattr(graph, 'get_display_name'):
                return graph.get_display_name(sym_id) or sym_id
        except (TypeError, KeyError, AttributeError):
            pass
        return sym_id
    
    def _match_symbol(symbol_ids, graph, symbol_name: str) -> Optional[str]:
        """Try to match symbol name against a list of symbol IDs."""
        # First pass: exact match on display name
        for item in symbol_ids:
            sym_id = _get_symbol_id(item)
            if not sym_id:
                continue
            display = _get_display_name(graph, sym_id)
            if display == symbol_name:
                return sym_id
        
        # Second pass: case-insensitive partial match
        for item in symbol_ids:
            sym_id = _get_symbol_id(item)
            if not sym_id:
                continue
            display = _get_display_name(graph, sym_id)
            if symbol_name.lower() in display.lower():
                return sym_id
        
        # Third pass: suffix match on SCIP ID pattern
        for item in symbol_ids:
            sym_id = _get_symbol_id(item)
            if not sym_id:
                continue
            if sym_id.endswith(f"/{symbol_name}#") or sym_id.endswith(f"/{symbol_name}()."):
                return sym_id
        
        return None
    
    # Method 1: Try get_all_symbols if available
    if hasattr(graph, 'get_all_symbols'):
        try:
            all_symbols = graph.get_all_symbols()
            result = _match_symbol(all_symbols, graph, symbol_name)
            if result:
                return result
        except Exception as e:
            print(f"[AgenticTools] get_all_symbols failed: {e}", file=sys.stderr)
    
    # Method 2: Try iter_symbols if available (generator pattern)
    if hasattr(graph, 'iter_symbols'):
        try:
            # Collect symbols first to allow multiple passes
            symbols = list(graph.iter_symbols())
            result = _match_symbol(symbols, graph, symbol_name)
            if result:
                return result
        except Exception as e:
            print(f"[AgenticTools] iter_symbols failed: {e}", file=sys.stderr)
    
    # Method 3: Try symbols property if available
    if hasattr(graph, 'symbols'):
        try:
            symbols = graph.symbols
            if isinstance(symbols, dict):
                # If dict, keys might be IDs or values might contain IDs
                result = _match_symbol(symbols.keys(), graph, symbol_name)
                if result:
                    return result
                # Also try values
                result = _match_symbol(symbols.values(), graph, symbol_name)
                if result:
                    return result
            else:
                result = _match_symbol(symbols, graph, symbol_name)
                if result:
                    return result
        except Exception as e:
            print(f"[AgenticTools] symbols property failed: {e}", file=sys.stderr)
    
    # Method 4: Try _symbols internal attribute (IncrementalDependencyGraph pattern)
    if hasattr(graph, '_symbols'):
        try:
            symbols = graph._symbols
            if isinstance(symbols, dict):
                # Keys are typically the symbol IDs
                result = _match_symbol(symbols.keys(), graph, symbol_name)
                if result:
                    return result
            else:
                result = _match_symbol(symbols, graph, symbol_name)
                if result:
                    return result
        except Exception as e:
            print(f"[AgenticTools] _symbols failed: {e}", file=sys.stderr)
    
    # Method 5: Try _graph._symbols if wrapped graph
    if hasattr(graph, '_graph') and hasattr(graph._graph, '_symbols'):
        try:
            symbols = graph._graph._symbols
            if isinstance(symbols, dict):
                result = _match_symbol(symbols.keys(), graph, symbol_name)
                if result:
                    return result
        except Exception as e:
            print(f"[AgenticTools] _graph._symbols failed: {e}", file=sys.stderr)
    
    # Method 6: Try find_symbol if available
    if hasattr(graph, 'find_symbol'):
        try:
            return graph.find_symbol(symbol_name)
        except Exception as e:
            print(f"[AgenticTools] find_symbol failed: {e}", file=sys.stderr)
    
    # Method 7: Try lookup_symbol if available
    if hasattr(graph, 'lookup_symbol'):
        try:
            return graph.lookup_symbol(symbol_name)
        except Exception as e:
            print(f"[AgenticTools] lookup_symbol failed: {e}", file=sys.stderr)
    
    # Method 8: Try search_symbols if available
    if hasattr(graph, 'search_symbols'):
        try:
            results = graph.search_symbols(symbol_name)
            if results:
                return _get_symbol_id(results[0]) if isinstance(results, list) else _get_symbol_id(results)
        except Exception as e:
            print(f"[AgenticTools] search_symbols failed: {e}", file=sys.stderr)
    
    # Log what attributes are available for debugging
    print(f"[AgenticTools] Graph type: {type(graph).__name__}", file=sys.stderr)
    graph_attrs = [a for a in dir(graph) if not a.startswith('__')]
    print(f"[AgenticTools] Graph attributes: {graph_attrs}", file=sys.stderr)
    
    # Try to show sample data structure
    if hasattr(graph, '_symbols') and graph._symbols:
        sample = next(iter(graph._symbols.items() if isinstance(graph._symbols, dict) else graph._symbols), None)
        print(f"[AgenticTools] Sample _symbols item: {type(sample)} = {sample}", file=sys.stderr)
    
    return None


def _extract_affected_files_from_graph(
    symbol_ids: List[str],
    graph
) -> List[str]:
    """Extract unique file paths from symbol IDs."""
    files = set()
    for sym_id in symbol_ids:
        sym_data = None
        
        # Try get_symbol method
        if hasattr(graph, 'get_symbol'):
            sym_data = graph.get_symbol(sym_id)
        elif hasattr(graph, 'get_symbol_info'):
            sym_data = graph.get_symbol_info(sym_id)
        
        if sym_data:
            if isinstance(sym_data, dict):
                file_path = sym_data.get("file_path", "")
            else:
                file_path = getattr(sym_data, 'file_path', "")
            if file_path:
                files.add(file_path)
        else:
            # Try extracting from the symbol ID itself
            if '`' in sym_id:
                import re
                match = re.search(r'`([^`]+)`', sym_id)
                if match:
                    module_path = match.group(1)
                    file_path = module_path.replace('.', '/') + '.py'
                    files.add(file_path)
    
    return sorted(files)

def _assess_scip_confidence_for_safety(
    symbol_data: Optional[Dict[str, Any]],
    direct_dependents: int,
    file_path: Optional[str] = None,
    ) -> tuple:
    """Assess SCIP confidence for safety check context."""
    limitations = []
    confidence = "high"
    kind = ""
    visibility = "public"
    actual_file_path = file_path or ""

    if symbol_data:
        kind = symbol_data.get("kind", "")
        visibility = symbol_data.get("visibility", "public")
        actual_file_path = symbol_data.get("file_path", file_path or "")

    # Public symbols with few dependents are suspicious
    if kind in ("class", "function") and visibility == "public":
        if direct_dependents == 0:
            confidence = "low"
            limitations.append(
                "Public symbol with no detected dependents - likely has cross-file users"
            )
        elif direct_dependents < 3:
            confidence = "medium"
            limitations.append(
                "Few dependents found for public symbol - may have additional cross-file users"
            )

    # __init__.py exports
    if "__init__.py" in actual_file_path:
        if confidence == "high":
            confidence = "medium"
        limitations.append(
            "Symbol may be re-exported from package __init__.py"
        )

    # API/handler files
    api_indicators = ["api", "route", "handler", "view", "endpoint", "controller"]
    if any(ind in actual_file_path.lower() for ind in api_indicators):
        if confidence == "high":
            confidence = "medium"
        limitations.append(
            "Symbol in API/handler file may have external callers"
        )

    # Python limitation
    limitations.append(
        "Python's dynamic typing limits static cross-file analysis"
    )

    return confidence, limitations

def _format_confidence_badge(confidence: str) -> str:
    """Format confidence level with visual indicator."""
    badges = {
    "high": "✅ HIGH",
    "medium": "⚠️ MEDIUM",
    "low": "❌ LOW",
    }
    return badges.get(confidence, confidence.upper())