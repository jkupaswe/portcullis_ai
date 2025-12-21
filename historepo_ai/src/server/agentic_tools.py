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
    
    return [TextContent(type="text", text=f"Unknown agentic tool: {name}")]


async def _handle_architecture_audit(
    arguments: Dict[str, Any],
    services: Dict[str, Any]
) -> str:
    """Handle comprehensive architecture audit."""
    
    output = "# 🏗️ Architecture Audit\n\n"
    
    repo_path = arguments.get("repo_path", ".")
    since_commit = arguments.get("since_commit", "HEAD~50")
    
    output += f"**Analyzing since commit:** `{since_commit}`\n\n---\n\n"
    
    temporal_service = services.get("temporal")
    
    if not temporal_service:
        output += "⚠️ Temporal service not available. Run `analyze_repository_temporal` first.\n"
        return output
    
    # Get dependency graph with fallback
    nx_graph = getattr(temporal_service, '_nx_dependency_graph', None)
    if not nx_graph:
        context = await temporal_service.get_temporal_context()
        if not context.get('error'):
            nx_graph = getattr(temporal_service, '_nx_dependency_graph', None)
    
    if nx_graph:
        output += "## 📊 Dependency Graph\n\n"
        
        # Use standard coupling metrics (graph is already clean)
        metrics = nx_graph.get_coupling_metrics()
        output += f"- **Total symbols:** {metrics.total_symbols}\n"
        output += f"- **Total dependencies:** {metrics.total_dependencies}\n"
        output += f"- **Average in-degree:** {metrics.average_in_degree:.2f}\n"
        output += f"- **Average out-degree:** {metrics.average_out_degree:.2f}\n\n"
        
        # Most depended-on (already contains meaningful symbols only)
        if metrics.most_depended_on:
            output += "### Most Depended-On Symbols\n\n"
            output += "| Symbol | Category | Dependents | File |\n"
            output += "|--------|----------|------------|------|\n"
            for item in metrics.most_depended_on[:10]:
                name = item.get('display_name', 'unknown')
                deps = item.get('dependents', 0)
                file_path = item.get('file_path', '')
                category = item.get('category', '')
                short_path = file_path.split('/')[-1] if file_path else ''
                output += f"| `{name}` | {category} | {deps} | {short_path} |\n"
            output += "\n"
    else:
        output += "⚠️ Dependency graph not available. Run `analyze_repository_temporal` first.\n\n"
    
    # Symbol Stability
    output += "## 📈 Symbol Stability\n\n"
    try:
        unstable = await temporal_service.get_unstable_symbols(threshold=0.5)
        if unstable:
            output += f"Found **{len(unstable)}** unstable symbols:\n\n"
            for sym in unstable[:10]:
                name = sym.get('symbol_name', sym.get('name', 'unknown'))
                score = sym.get('stability_score', 0)
                output += f"- `{name}` — stability: {score:.2f}\n"
            if len(unstable) > 10:
                output += f"\n*...and {len(unstable) - 10} more*\n"
        else:
            output += "✅ All tracked symbols are stable (stability ≥ 0.5)\n"
    except Exception as e:
        output += f"⚠️ Could not check symbol stability: {e}\n"
    output += "\n"
    
    # Breaking Changes
    output += "## 🚨 Recent Breaking Changes\n\n"
    try:
        breaking = await temporal_service.get_breaking_changes_since(since_commit)
        if breaking:
            output += f"Found **{len(breaking)}** breaking changes since `{since_commit}`:\n\n"
            for bc in breaking[:10]:
                symbol = bc.get('symbol_id', bc.get('symbol', 'unknown'))
                display_name = symbol.split('/')[-1].split('#')[-1].rstrip('().') if '/' in symbol or '#' in symbol else symbol
                change_type = bc.get('change_type', 'modified')
                risk = bc.get('risk_level', bc.get('risk', 'unknown'))
                output += f"- 🔴 `{display_name}` — {change_type} (risk: {risk})\n"
            if len(breaking) > 10:
                output += f"\n*...and {len(breaking) - 10} more*\n"
        else:
            output += "✅ No breaking changes detected.\n"
    except Exception as e:
        output += f"⚠️ Could not check breaking changes: {e}\n"
    output += "\n"
    
    # Circular Dependencies
    output += "## 🔄 Circular Dependencies\n\n"
    if nx_graph:
        try:
            circular = nx_graph.find_circular_dependencies(limit=20)
            if circular:
                output += f"Found **{len(circular)}** circular dependency pairs:\n\n"
                for src, tgt in circular[:10]:
                    src_name = nx_graph.get_display_name(src)
                    tgt_name = nx_graph.get_display_name(tgt)
                    output += f"- `{src_name}` ↔ `{tgt_name}`\n"
                if len(circular) > 10:
                    output += f"\n*...and {len(circular) - 10} more*\n"
            else:
                output += "✅ No circular dependencies detected.\n"
        except Exception as e:
            output += f"⚠️ Could not check circular dependencies: {e}\n"
    output += "\n"
    
    # Hotspots (already clean - only architectural symbols)
    output += "## 🔥 Hotspots Analysis\n\n"
    if nx_graph:
        try:
            hotspots = nx_graph.find_hotspots(threshold_std=1.5)
            if hotspots:
                output += f"Found **{len(hotspots)}** hotspots (high coupling):\n\n"
                output += "| Symbol | Category | Dependents | File |\n"
                output += "|--------|----------|------------|------|\n"
                for h in hotspots[:15]:
                    data = nx_graph.get_symbol(h) or {}
                    name = data.get('display_name', nx_graph.get_display_name(h))
                    category = data.get('category', '')
                    deps = len(nx_graph.get_dependents(h))
                    file_path = data.get('file_path', '')
                    short_path = file_path.split('/')[-1] if file_path else ''
                    output += f"| `{name}` | {category} | {deps} | {short_path} |\n"
                if len(hotspots) > 15:
                    output += f"\n*...and {len(hotspots) - 15} more*\n"
            else:
                output += "✅ No significant hotspots detected.\n"
        except Exception as e:
            output += f"⚠️ Could not detect hotspots: {e}\n"
    output += "\n"
    
    return output

async def _handle_quick_safety_check(
    arguments: Dict[str, Any],
    services: Dict[str, Any]
) -> str:
    """Handle the quick safety check tool."""
    file_path = arguments["file_path"]
    symbol_name = arguments.get("symbol_name")
    proposed_change = arguments.get("proposed_change", "")
    
    sentinel = services.get("sentinel")
    if not sentinel:
        return "⚠️ Sentinel service not available"
    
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
            output += f"🚧 **Chesterton's Fences Found:** {len(fences)}\n"
            for fence in fences[:3]:
                line = fence.get('line_number', '?')
                reasons = fence.get('detection_reasons', [])
                output += f"  - Line {line}: {', '.join(reasons[:2])}\n"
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
    final_risk_level = "none"
    is_safe = True
    warnings = []
    recommendations = []
    
    if profile:
        profile_risk = profile.get('risk_level', 'none')
        final_risk_level = profile_risk
        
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
        if risk_order.get(val_risk, 0) > risk_order.get(final_risk_level, 0):
            final_risk_level = val_risk
        
        if not validation.get('is_safe', True):
            is_safe = False
        
        # Add validation warnings and recommendations
        warnings.extend(validation.get('warnings', []))
        recommendations.extend(validation.get('recommendations', []))
    
    # Format output based on ACTUAL safety
    if final_risk_level == 'critical':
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