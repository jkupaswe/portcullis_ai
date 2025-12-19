"""
Temporal SCIP tools for MCP server.

Provides tools for understanding code evolution over time:
- Symbol timeline tracking
- Dependency evolution analysis
- Breaking change detection
- Impact prediction
- Temporal context for LLM conversations
"""
from typing import Dict, List, Any, Optional
from mcp.types import Tool, TextContent

from services.temporal import TemporalSCIPService, TemporalAnalysisResult


def get_temporal_tools() -> List[Tool]:
    """Return list of temporal analysis MCP tools."""
    return [
        # ============== Analysis Tools ==============
        Tool(
            name="analyze_repository_temporal",
            description="""Perform temporal analysis of the repository to build understanding of code evolution.

This builds:
- Symbol timelines (when functions/classes were created, modified, deleted)
- Dependency graphs (how symbols depend on each other)
- Breaking change detection
- Architectural insights

Run this once to enable all temporal features. Subsequent runs are incremental.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "max_commits": {
                        "type": "integer",
                        "description": "Maximum number of commits to analyze",
                        "default": 100
                    },
                    "languages": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Languages to analyze (auto-detect if empty)"
                    },
                    "incremental": {
                        "type": "boolean",
                        "description": "Only analyze new commits since last run",
                        "default": True
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Repository path",
                        "default": "."
                    }
                }
            }
        ),
        
        # ============== Symbol Evolution Tools ==============
        Tool(
            name="get_symbol_evolution",
            description="""Get the complete evolution history of a symbol (function, class, variable).

Shows:
- When the symbol was created
- All modifications with commit details
- Signature changes over time
- Stability score (how often it changes)
- Purpose summary (LLM-generated)

Use for questions like:
- "How has the User.validate() method evolved?"
- "When was this function last changed and why?"
- "Is this symbol stable or frequently modified?"
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol_name": {
                        "type": "string",
                        "description": "Name of the symbol (e.g., 'User.validate', 'process_payment')"
                    },
                    "include_usages": {
                        "type": "boolean",
                        "description": "Include usage locations at each commit",
                        "default": True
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
            name="find_symbol_renames",
            description="""Find all renames of a symbol over time.

Tracks when symbols were renamed, showing old and new names with commit info.
Useful for understanding naming evolution and finding historical references.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol_name": {
                        "type": "string",
                        "description": "Current or historical name of the symbol"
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
            name="get_unstable_symbols",
            description="""Find symbols with low stability scores (frequently modified).

These are potential hotspots that may need refactoring or are sources of bugs.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "threshold": {
                        "type": "number",
                        "description": "Stability threshold (0.0-1.0, lower = less stable)",
                        "default": 0.5
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Repository path",
                        "default": "."
                    }
                }
            }
        ),
        
        # ============== Impact Analysis Tools ==============
        Tool(
            name="predict_change_impact",
            description="""Predict the impact of changing a file or symbol.

Analyzes:
- Direct dependents (what calls/uses this)
- Transitive dependents (full impact chain)
- Historical co-change patterns
- Risk level assessment

Use before making changes to understand potential ripple effects.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file being changed"
                    },
                    "symbol_name": {
                        "type": "string",
                        "description": "Specific symbol being changed (optional)"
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
            name="get_breaking_changes_since",
            description="""Get all potentially breaking changes since a specific commit or tag.

Identifies:
- Deleted public APIs
- Changed function signatures
- Renamed symbols
- Visibility changes

Useful for understanding what changed between versions.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "since_commit": {
                        "type": "string",
                        "description": "Starting commit hash or tag (e.g., 'v2.0', 'abc123')"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Repository path",
                        "default": "."
                    }
                },
                "required": ["since_commit"]
            }
        ),
        
        # ============== Dependency Tools ==============
        Tool(
            name="get_dependency_metrics",
            description="""Get current dependency metrics for the repository.

Shows:
- Total dependencies and symbols
- Average coupling (in/out degree)
- Most depended-on symbols (hotspots)
- Circular dependencies
- Most dependent symbols
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_path": {
                        "type": "string",
                        "description": "Repository path",
                        "default": "."
                    }
                }
            }
        ),
        
        # ============== Context Tools ==============
        Tool(
            name="get_temporal_context",
            description="""Get the complete temporal context for understanding the codebase.

This is the accumulated understanding from temporal analysis, including:
- Repository age and commit count
- Symbol timelines summary
- Dependency structure
- High-risk symbols
- Architectural insights
- Recent breaking changes

Use this to get a holistic view of how the code evolved.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_path": {
                        "type": "string",
                        "description": "Repository path",
                        "default": "."
                    }
                }
            }
        ),
        
        Tool(
            name="query_symbol_at_commit",
            description="""Get a symbol's state at a specific commit.

Shows what the symbol looked like at a point in history.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol_name": {
                        "type": "string",
                        "description": "Name of the symbol"
                    },
                    "commit_hash": {
                        "type": "string",
                        "description": "Commit hash or tag"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Repository path",
                        "default": "."
                    }
                },
                "required": ["symbol_name", "commit_hash"]
            }
        ),
        
        # ============== Garbage Collection Tools ==============
        Tool(
            name="cleanup_worktrees",
            description="""Clean up stale worktree directories from previous analyses.

Use this to manually clean up orphaned worktree directories that may be:
- Left over from crashed analysis sessions
- Older than the specified age threshold
- Taking up disk space in temp directories

This is automatically called after analyze_repository_temporal,
but can be run manually if needed.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "max_age_hours": {
                        "type": "integer",
                        "default": 2,
                        "description": "Remove worktrees older than this (0 = remove all)"
                    },
                    "dry_run": {
                        "type": "boolean",
                        "default": False,
                        "description": "If true, just report what would be removed"
                    },
                    "repo_path": {
                        "type": "string",
                        "default": ".",
                        "description": "Clean only worktrees for this repository"
                    }
                }
            }
        ),
    ]


async def handle_temporal_tool(
    name: str,
    arguments: Dict[str, Any],
    temporal_service: TemporalSCIPService
) -> List[TextContent]:
    """Handle temporal tool invocations."""
    
    # ============== analyze_repository_temporal ==============
    if name == "analyze_repository_temporal":
        max_commits = arguments.get("max_commits", 100)
        languages = arguments.get("languages")
        incremental = arguments.get("incremental", True)
        
        result = await temporal_service.analyze_repository(
            max_commits=max_commits,
            languages=languages,
            incremental=incremental
        )
        
        output = "# 🕐 Temporal Analysis Results\n\n"
        
        if result.success:
            output += "✅ **Analysis completed successfully**\n\n"
        else:
            output += "⚠️ **Analysis completed with errors**\n\n"
        
        output += f"## Statistics\n\n"
        output += f"- **Commits analyzed:** {result.commits_analyzed}\n"
        output += f"- **Symbols tracked:** {result.symbols_tracked}\n"
        output += f"- **Dependencies found:** {result.dependencies_found}\n"
        output += f"- **Breaking changes detected:** {result.breaking_changes}\n"
        output += f"- **Insights generated:** {result.insights_generated}\n"
        output += f"- **Analysis time:** {result.analysis_time_seconds:.2f}s\n"
        
        if result.errors:
            output += f"\n## Errors\n\n"
            for error in result.errors[:5]:
                output += f"- {error}\n"
            if len(result.errors) > 5:
                output += f"\n*...and {len(result.errors) - 5} more errors*\n"
        
        output += "\n---\n\n"
        output += "💡 **Next steps:**\n"
        output += "- Use `get_symbol_evolution` to explore specific symbols\n"
        output += "- Use `predict_change_impact` before making changes\n"
        output += "- Use `get_temporal_context` for a holistic view\n"
        
        return [TextContent(type="text", text=output)]
    
# ============== get_temporal_context ==============
    elif name == "get_temporal_context":
        context = await temporal_service.get_temporal_context()
        
        if context.get('error'):
            return [TextContent(type="text", text=f"❌ {context['error']}")]
        
        # Format the output - now all data is clean by construction
        output = "# Temporal Codebase Understanding\n\n"
        output += "## Repository State\n"
        output += f"- Current commit: {context.get('current_commit', 'N/A')[:8]}\n"
        output += f"- Age: {context.get('repository_age_days', 0)} days\n"
        output += f"- Commits analyzed: {context.get('total_commits_analyzed', 0)}\n"
        output += f"- Symbols tracked: {context.get('symbols_tracked', 0)}\n\n"
        
        output += "## Dependency Analysis\n"
        deps = context.get('dependencies', {})
        output += f"- Total dependencies: {deps.get('total', 0)}\n"
        output += f"- Circular dependencies: {context.get('circular_dependencies', 0)}\n\n"
        
        # Hotspots - now all meaningful
        hotspot_names = context.get('hotspot_names', [])
        if hotspot_names:
            output += "## Top Hotspots (High Coupling)\n\n"
            for name in hotspot_names[:10]:
                output += f"- `{name}`\n"
            output += "\n"
        
        output += "## Risk Assessment\n"
        output += f"- High-risk symbols: {context.get('high_risk_symbols', 0)}\n"
        output += f"- Recent breaking changes: {context.get('breaking_changes', 0)}\n"
        output += f"- Architectural insights: {context.get('architectural_insights', 0)}\n"
        
        return [TextContent(type="text", text=output)]
    
    # ============== get_symbol_evolution ==============
    elif name == "get_symbol_evolution":
        symbol_name = arguments["symbol_name"]
        include_usages = arguments.get("include_usages", True)
        
        evolution = await temporal_service.get_symbol_evolution(symbol_name, include_usages)
        
        if not evolution:
            return [TextContent(
                type="text",
                text=f"No evolution data found for symbol `{symbol_name}`.\n\n"
                     f"The symbol may not exist or repository analysis hasn't been run yet.\n"
                     f"Try running `analyze_repository_temporal` first."
            )]
        
        # Use 'name' instead of 'current_name' - matches get_symbol_evolution return value
        display_name = evolution.get('name') or evolution.get('symbol_id') or symbol_name
        
        output = f"# 📊 Evolution of `{display_name}`\n\n"
        
        # Summary
        output += f"## Summary\n\n"
        output += f"- **First seen:** `{evolution['first_seen'][:8]}`\n"
        output += f"- **Last modified:** `{evolution['last_modified'][:8]}`\n"
        output += f"- **Total modifications:** {evolution['total_modifications']}\n"
        output += f"- **Stability score:** {evolution['stability_score']:.2f} "
        
        if evolution['stability_score'] >= 0.8:
            output += "🟢 (stable)\n"
        elif evolution['stability_score'] >= 0.5:
            output += "🟡 (moderate)\n"
        else:
            output += "🔴 (volatile)\n"
        
        # Purpose
        if evolution.get('purpose'):
            output += f"\n## Purpose\n\n{evolution['purpose']}\n"
        
        # Evolution narrative
        if evolution.get('evolution_narrative'):
            output += f"\n## Evolution Story\n\n{evolution['evolution_narrative']}\n"
        
        # Common patterns
        if evolution.get('common_patterns'):
            output += f"\n## Common Change Patterns\n\n"
            for pattern in evolution['common_patterns'][:5]:
                output += f"- {pattern}\n"
        
        # Change history
        output += f"\n## Change History\n\n"
        for change in evolution.get('changes', [])[:10]:
            risk_emoji = {
                'none': '⚪',
                'low': '🟢',
                'medium': '🟡',
                'high': '🟠',
                'critical': '🔴'
            }.get(change.get('risk', 'none'), '⚪')
            
            output += f"### `{change['commit']}` — {change['date'][:10]}\n"
            output += f"**Type:** {change['type']} {risk_emoji}\n"
            output += f"**Author:** {change['author']}\n"
            output += f"**Message:** {change['message']}\n"
            
            if change.get('signature_diff'):
                output += f"\n```diff\n{change['signature_diff']}\n```\n"
            
            if include_usages and change.get('file'):
                output += f"**Location:** `{change['file']}:{change.get('line', '?')}`\n"
            
            output += "\n"
        
        if len(evolution.get('changes', [])) > 10:
            output += f"\n*...and {len(evolution['changes']) - 10} more changes*\n"
        
        return [TextContent(type="text", text=output)]
    
    # ============== find_symbol_renames ==============
    elif name == "find_symbol_renames":
        symbol_name = arguments["symbol_name"]
        
        renames = await temporal_service.find_symbol_renames(symbol_name)
        
        if not renames:
            return [TextContent(
                type="text",
                text=f"No renames found for `{symbol_name}`.\n\n"
                     f"The symbol may never have been renamed, or isn't tracked."
            )]
        
        output = f"# 🔄 Renames for `{symbol_name}`\n\n"
        
        for rename in renames:
            output += f"- `{rename['old_name']}` → `{rename['new_name']}`\n"
            output += f"  - Commit: `{rename['commit']}`\n"
            output += f"  - Date: {rename['date'][:10]}\n\n"
        
        return [TextContent(type="text", text=output)]
    
    # ============== get_unstable_symbols ==============
    elif name == "get_unstable_symbols":
        threshold = arguments.get("threshold", 0.5)
        
        unstable = await temporal_service.get_unstable_symbols(threshold)
        
        if not unstable:
            return [TextContent(
                type="text",
                text=f"✅ No unstable symbols found (threshold: {threshold}).\n\n"
                     f"All tracked symbols have stability scores above {threshold}."
            )]
        
        output = f"# ⚠️ Unstable Symbols (stability < {threshold})\n\n"
        output += "These symbols change frequently and may need attention:\n\n"
        
        output += "| Symbol | Stability | Changes | First Seen | Last Modified |\n"
        output += "|--------|-----------|---------|------------|---------------|\n"
        
        for sym in unstable[:20]:
            output += f"| `{sym['symbol']}` | {sym['stability_score']:.2f} | "
            output += f"{sym['total_changes']} | `{sym['first_seen']}` | "
            output += f"`{sym['last_modified']}` |\n"
        
        if len(unstable) > 20:
            output += f"\n*...and {len(unstable) - 20} more*\n"
        
        output += "\n---\n\n"
        output += "💡 **Consider:**\n"
        output += "- Refactoring frequently-changed symbols\n"
        output += "- Adding tests around volatile code\n"
        output += "- Reviewing change patterns for design issues\n"
        
        return [TextContent(type="text", text=output)]
    
    # ============== predict_change_impact ==============
    elif name == "predict_change_impact":
        file_path = arguments["file_path"]
        symbol_name = arguments.get("symbol_name")
        
        impact = await temporal_service.predict_change_impact(file_path, symbol_name)
        
        # Check for error response
        if "error" in impact:
            return [TextContent(
                type="text",
                text=f"⚠️ **Impact Analysis Unavailable**\n\n{impact['error']}\n\n"
                     f"💡 Run `analyze_repository_temporal` first to enable impact prediction."
            )]
        
        output = f"# 🎯 Impact Analysis\n\n"
        output += f"**Target:** `{impact.get('symbol', file_path)}`\n"
        output += f"**Risk Level:** {impact.get('risk', 'unknown')}\n"
        output += f"**Total Impact:** {impact.get('total_impact', 0)} symbols\n\n"
        
        # Direct dependents
        direct = impact.get('direct_dependents', [])
        if direct:
            output += f"## Direct Dependents ({len(direct)})\n\n"
            for dep in direct[:10]:
                output += f"- `{dep}`\n"
            if len(direct) > 10:
                output += f"- ... and {len(direct) - 10} more\n"
            output += "\n"
        
        # Transitive dependents
        transitive = impact.get('transitive_dependents', [])
        if transitive:
            output += f"## Transitive Dependents ({len(transitive)})\n\n"
            for dep in transitive[:10]:
                output += f"- `{dep}`\n"
            if len(transitive) > 10:
                output += f"- ... and {len(transitive) - 10} more\n"
            output += "\n"
        
        # Affected files
        affected_files = impact.get('affected_files', [])
        if affected_files:
            output += f"## Affected Files ({len(affected_files)})\n\n"
            for f in affected_files[:10]:
                output += f"- `{f}`\n"
            if len(affected_files) > 10:
                output += f"- ... and {len(affected_files) - 10} more\n"
            output += "\n"
        
        # Risk explanation
        risk = impact.get('risk', 'none')
        if risk == 'critical':
            output += "⚠️ **CRITICAL RISK**: This change affects many symbols. Consider careful review.\n"
        elif risk == 'high':
            output += "⚠️ **HIGH RISK**: Significant impact expected. Test thoroughly.\n"
        elif risk == 'medium':
            output += "⚡ **MEDIUM RISK**: Some impact expected. Review dependents.\n"
        elif risk == 'low':
            output += "✅ **LOW RISK**: Limited impact expected.\n"
        else:
            output += "✅ **NO RISK**: No known dependents.\n"
        
        return [TextContent(type="text", text=output)]
    
    # ============== get_breaking_changes_since ==============
    elif name == "get_breaking_changes_since":
        since_commit = arguments["since_commit"]
        
        changes = await temporal_service.get_breaking_changes_since(since_commit)
        
        if not changes:
            return [TextContent(
                type="text",
                text=f"✅ No breaking changes detected since `{since_commit}`."
            )]
        
        output = f"# ⚠️ Breaking Changes Since `{since_commit}`\n\n"
        output += f"Found **{len(changes)}** potentially breaking changes:\n\n"
        
        # Group by risk level
        critical = [c for c in changes if c['risk'] == 'critical']
        high = [c for c in changes if c['risk'] == 'high']
        medium = [c for c in changes if c['risk'] == 'medium']
        low = [c for c in changes if c['risk'] == 'low']
        
        for group, emoji, items in [
            ("Critical", "🔴", critical),
            ("High", "🟠", high),
            ("Medium", "🟡", medium),
            ("Low", "🟢", low)
        ]:
            if items:
                output += f"## {emoji} {group} Risk ({len(items)})\n\n"
                for change in items[:5]:
                    output += f"### `{change['symbol']}`\n"
                    output += f"- **Change:** {change['change_type']}\n"
                    output += f"- **Explanation:** {change['explanation']}\n"
                    
                    if change['affected_files']:
                        output += f"- **Affected files:** {', '.join(change['affected_files'][:3])}"
                        if len(change['affected_files']) > 3:
                            output += f" (+{len(change['affected_files']) - 3} more)"
                        output += "\n"
                    
                    if change['suggested_actions']:
                        output += "- **Suggested actions:**\n"
                        for action in change['suggested_actions'][:2]:
                            output += f"  - {action}\n"
                    
                    output += "\n"
                
                if len(items) > 5:
                    output += f"*...and {len(items) - 5} more {group.lower()} risk changes*\n\n"
        
        return [TextContent(type="text", text=output)]
    
    # ============== get_dependency_metrics ==============
    elif name == "get_dependency_metrics":
        metrics = await temporal_service.get_dependency_metrics()

        output = "# 📈 Dependency Metrics\n\n"

        output += f"## Overview\n\n"
        output += f"- **Total dependencies:** {metrics.get('total_dependencies', 0)}\n"
        output += f"- **Total symbols:** {metrics.get('total_symbols', 0)}\n"
        output += f"- **Average in-degree:** {metrics.get('average_in_degree', 0):.2f}\n"
        output += f"- **Average out-degree:** {metrics.get('average_out_degree', 0):.2f}\n"
        output += f"- **Circular dependencies:** {metrics.get('circular_dependencies', 0)}\n"

        if metrics.get('most_depended_on'):
            output += f"\n## Most Depended-On Symbols (Hotspots)\n\n"
            output += "These symbols have the most dependents:\n\n"
            for item in metrics['most_depended_on'][:10]:
                # Handle both 'dependents' (from CouplingMetrics) and 'count' (legacy) keys
                count = item.get('dependents', item.get('count', 0))
                display_name = item.get('display_name', item.get('symbol', 'unknown'))
                output += f"- `{display_name}` — {count} dependents\n"

        if metrics.get('most_dependent'):
            output += f"\n## Most Dependent Symbols\n\n"
            output += "These symbols depend on the most other symbols:\n\n"
            for item in metrics['most_dependent'][:10]:
                # Handle both 'dependencies' (from CouplingMetrics) and 'count' (legacy) keys
                count = item.get('dependencies', item.get('count', 0))
                display_name = item.get('display_name', item.get('symbol', 'unknown'))
                output += f"- `{display_name}` — {count} dependencies\n"

        if metrics.get('hotspots'):
            output += f"\n## Hotspots\n\n"
            output += "Symbols with unusually high coupling:\n\n"
            for hotspot in metrics['hotspots'][:10]:
                if isinstance(hotspot, str):
                    output += f"- `{hotspot}`\n"
                else:
                    output += f"- `{hotspot.get('symbol', hotspot)}`\n"

        return [TextContent(type="text", text=output)]
    
    # ============== get_temporal_context ==============
    elif name == "get_temporal_context":
        context = await temporal_service.get_temporal_context()
        
        if context.get('error'):
            return [TextContent(type="text", text=f"❌ {context['error']}")]
        
        # Format the output
        output = "# Temporal Codebase Understanding\n\n"
        output += "## Repository State\n"
        output += f"- Current commit: {context.get('current_commit', 'N/A')[:8]}\n"
        output += f"- Age: {context.get('repository_age_days', 0)} days\n"
        output += f"- Commits analyzed: {context.get('total_commits_analyzed', 0)}\n"
        output += f"- Symbols tracked: {context.get('symbols_tracked', 0)}\n\n"
        
        output += "## Dependency Analysis (Meaningful Code Only)\n"
        deps = context.get('dependencies', {})
        output += f"- Total high-fidelity dependencies: {deps.get('total_high_fidelity', 0)}\n"
        output += f"- Cross-module dependencies: {deps.get('cross_module', 0)}\n"
        output += f"- Circular dependencies: {context.get('circular_dependencies', 0)}\n\n"
        
        # Hotspots with rich data
        hotspots = context.get('hotspots', [])
        if hotspots:
            output += "## Top Hotspots (High Coupling)\n\n"
            output += "| Symbol | Category | Dependents | File |\n"
            output += "|--------|----------|------------|------|\n"
            for h in hotspots[:10]:
                if isinstance(h, dict):
                    name = h.get('display_name', 'unknown')
                    category = h.get('category', '')
                    deps = h.get('dependent_count', 0)
                    file_path = h.get('file_path', '')
                    short_path = file_path.split('/')[-1] if file_path else ''
                    output += f"| `{name}` | {category} | {deps} | {short_path} |\n"
                else:
                    output += f"| `{h}` | - | - | - |\n"
            output += "\n"
        else:
            # Fallback to hotspot_names
            hotspot_names = context.get('hotspot_names', [])
            if hotspot_names:
                output += "## Top Hotspots\n\n"
                for name in hotspot_names[:10]:
                    output += f"- `{name}`\n"
                output += "\n"
        
        # High fan-out/fan-in
        high_fan_out = context.get('high_fan_out', [])
        high_fan_in = context.get('high_fan_in', [])
        
        if high_fan_out:
            output += "## High Fan-Out (Symbols with Many Dependencies)\n\n"
            for sym in high_fan_out[:5]:
                name = sym.get('display_name', 'unknown')
                deps = sym.get('dependencies', 0)
                output += f"- `{name}` — {deps} dependencies\n"
            output += "\n"
        
        if high_fan_in:
            output += "## High Fan-In (Most Used Symbols)\n\n"
            for sym in high_fan_in[:5]:
                name = sym.get('display_name', 'unknown')
                deps = sym.get('dependents', 0)
                output += f"- `{name}` — {deps} dependents\n"
            output += "\n"
        
        output += "## Risk Assessment\n"
        output += f"- High-risk symbols: {context.get('high_risk_symbols', 0)}\n"
        output += f"- Recent breaking changes: {context.get('breaking_changes', 0)}\n"
        output += f"- Architectural insights: {context.get('architectural_insights', 0)}\n"
        
        return [TextContent(type="text", text=output)]
    
    # ============== query_symbol_at_commit ==============
    elif name == "query_symbol_at_commit":
        symbol_name = arguments["symbol_name"]
        commit_hash = arguments["commit_hash"]
        
        snapshot = await temporal_service.query_symbol_at_commit(
            symbol_name, commit_hash
        )
        
        if not snapshot:
            return [TextContent(
                type="text",
                text=f"❌ Symbol `{symbol_name}` not found at commit `{commit_hash}`.\n\n"
                     f"The symbol may not have existed at that point in history."
            )]
        
        output = f"# 📸 `{snapshot.name}` at `{commit_hash[:8]}`\n\n"
        output += f"- **Kind:** {snapshot.kind}\n"
        output += f"- **File:** `{snapshot.file_path}:{snapshot.line_number}`\n"
        output += f"- **Visibility:** {snapshot.visibility}\n"
        
        if snapshot.signature:
            output += f"\n## Signature\n\n```\n{snapshot.signature}\n```\n"
        
        if snapshot.documentation:
            output += f"\n## Documentation\n\n{snapshot.documentation}\n"
        
        if snapshot.dependencies:
            output += f"\n## Dependencies\n\n"
            for dep in snapshot.dependencies[:10]:
                output += f"- `{dep}`\n"
        
        if snapshot.dependents:
            output += f"\n## Dependents\n\n"
            for dep in snapshot.dependents[:10]:
                output += f"- `{dep}`\n"
        
        return [TextContent(type="text", text=output)]
    
    # ============== Garbage Collection Tools ==============
    if name == "cleanup_worktrees":
        from services.temporal.worktree_gc import WorktreeGarbageCollector
        
        max_age_hours = arguments.get("max_age_hours", 2)
        dry_run = arguments.get("dry_run", False)
        repo_path = arguments.get("repo_path", ".")
        
        gc = WorktreeGarbageCollector()
        
        if repo_path and repo_path != ".":
            stats = await gc.collect_for_repo(repo_path, dry_run=dry_run)
        else:
            stats = await gc.collect_garbage(max_age_hours=max_age_hours, dry_run=dry_run)
        
        output = "# 🧹 Worktree Cleanup Results\n\n"
        
        if dry_run:
            output += "**Mode:** Dry run (no files removed)\n\n"
        
        output += f"| Metric | Value |\n"
        output += f"|--------|-------|\n"
        output += f"| Found | {stats.found} |\n"
        output += f"| Removed | {stats.removed} |\n"
        output += f"| Failed | {stats.failed} |\n"
        output += f"| Space Freed | {stats.bytes_freed / 1024 / 1024:.2f} MB |\n"
        
        if stats.errors:
            output += "\n## ⚠️ Errors\n\n"
            for error in stats.errors[:5]:
                output += f"- {error}\n"
            if len(stats.errors) > 5:
                output += f"- ... and {len(stats.errors) - 5} more\n"
        
        if stats.removed == 0 and stats.found == 0:
            output += "\n✅ No stale worktrees found.\n"
        elif stats.removed > 0:
            output += f"\n✅ Successfully cleaned up {stats.removed} worktree(s).\n"
        
        return [TextContent(type="text", text=output)]
    
    return [TextContent(type="text", text=f"Unknown temporal tool: {name}")]