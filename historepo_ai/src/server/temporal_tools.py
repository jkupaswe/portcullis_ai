"""
Temporal SCIP tools for MCP server.

Provides tools for understanding code evolution over time:
- Symbol timeline tracking
- Dependency evolution analysis
- Breaking change detection
- Impact prediction
- Temporal context for LLM conversations
"""
import json
from typing import Dict, List, Any, Optional
from mcp.types import Tool, TextContent

from services.temporal import TemporalSCIPService, TemporalAnalysisResult

try:
    from models.cross_file_search import (
        CrossFileSearchInstruction,
        EnhancedImpactAnalysis,
    )
    from services.temporal.cross_file_pattern_generator import (
        CrossFilePatternGenerator,
        get_pattern_generator,
    )
    from services.temporal.scip_confidence import (
        assess_scip_confidence,
        calculate_preliminary_risk,
        build_reassessment_guidance,
    )
    HAS_CROSS_FILE_SEARCH = True
except ImportError:
    HAS_CROSS_FILE_SEARCH = False

# Add import for new risk engine
try:
    from services.breaking_change.risk_engine import BreakingChangeRiskEngine
    from services.breaking_change.zombie_detector import ZombieDetector
    from services.breaking_change.schemas import DependencyType
    HAS_BREAKING_CHANGE_ENGINE = True
except ImportError:
    HAS_BREAKING_CHANGE_ENGINE = False
    BreakingChangeRiskEngine = None
    ZombieDetector = None
    
    
async def _resolve_symbol_name(
    symbol_name: str, 
    graph: "RustworkxDependencyGraph"
) -> Optional[str]:
    """Resolve a human-friendly name to SCIP ID."""
    # Try exact match on display name
    for symbol_id, data in graph.iter_symbols():
        if data.get("display_name") == symbol_name:
            return symbol_id
    
    # Try case-insensitive match
    symbol_name_lower = symbol_name.lower()
    for symbol_id, data in graph.iter_symbols():
        display = data.get("display_name", "").lower()
        if display == symbol_name_lower:
            return symbol_id
    
    # Try partial match
    for symbol_id, data in graph.iter_symbols():
        display = data.get("display_name", "").lower()
        if symbol_name_lower in display:
            return symbol_id
    
    # Try matching against qualified name
    for symbol_id, data in graph.iter_symbols():
        qualified = data.get("qualified_name", "").lower()
        if symbol_name_lower in qualified:
            return symbol_id
    
    return None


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
            description="""Predict the impact of changing a symbol using dependency analysis.

Shows:
- Direct dependents (who uses this symbol)
- Transitive dependents (cascading effects)
- Affected files
- Risk level based on blast radius

**NEW:** Accepts `additional_references` from IDE search for comprehensive analysis.
For best results, first use `historepo_search_then_impact` with search_phase_only=True
to get regex patterns, search with VS Code, then call with additional_references.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol_name": {
                        "type": "string",
                        "description": "Name of the symbol to analyze"
                    },
                    "file_path": {
                        "type": "string",
                        "description": "File containing the symbol (optional, helps resolution)"
                    },
                    "include_transitive": {
                        "type": "boolean",
                        "description": "Include transitive dependents (default: true)",
                        "default": True
                    },
                    "additional_references": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "file": {"type": "string"},
                                "line": {"type": "integer"},
                                "context": {"type": "string"}
                            }
                        },
                        "description": "Additional references found via IDE search"
                    },
                    "repo_path": {
                        "type": "string",
                        "default": "."
                    }
                },
                "required": ["symbol_name"]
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
        result = await _handle_predict_change_impact(arguments, temporal_service)
        return [TextContent(type="text", text=result)]
    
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


# Update the _handle_predict_change_impact function to accept additional_references

async def _handle_predict_change_impact(
    arguments: Dict[str, Any],
    temporal_service: TemporalSCIPService
) -> str:
    """
    Handle predict_change_impact with optional IDE search results.
    
    NEW: Supports 'additional_references' parameter for agent-discovered refs.
    """
    import sys
    
    symbol_name = arguments.get("symbol_name", "")
    file_path = arguments.get("file_path")
    include_transitive = arguments.get("include_transitive", True)
    additional_references = arguments.get("additional_references", [])
    
    if not symbol_name:
        return "Error: symbol_name is required"
    
    # Get dependency graph
    graph = getattr(temporal_service, '_nx_dependency_graph', None)
    
    if not graph:
        return _format_no_graph_response(symbol_name)
    
    # Resolve symbol name to SCIP ID
    resolved_id = await _resolve_symbol_name(symbol_name, graph)
    
    if not resolved_id:
        # Symbol not found in SCIP - check if we have IDE references
        if additional_references:
            output = f"# 🎯 Impact Analysis: `{symbol_name}`\n\n"
            output += "⚠️ Symbol not found in SCIP index. Using IDE search results only.\n\n"
            output += f"## IDE-Discovered References ({len(additional_references)})\n\n"
            
            for ref in additional_references[:20]:
                file = ref.get("file", "?")
                line = ref.get("line", "?")
                context = ref.get("context", "")[:60]
                output += f"- `{file}:{line}`"
                if context:
                    output += f" — {context}"
                output += "\n"
            
            if len(additional_references) > 20:
                output += f"\n*...and {len(additional_references) - 20} more*\n"
            
            # Risk based on IDE results
            ref_count = len(additional_references)
            if ref_count <= 2:
                risk = "low"
            elif ref_count <= 5:
                risk = "medium"
            elif ref_count <= 10:
                risk = "high"
            else:
                risk = "critical"
            
            output += f"\n## Risk Level: **{risk.upper()}** (based on {ref_count} IDE references)\n"
            return output
        else:
            return (
                f"# Symbol Not Found: `{symbol_name}`\n\n"
                f"Could not resolve symbol in the dependency graph.\n\n"
                f"**Suggestions:**\n"
                f"1. Use `historepo_search_then_impact` with `search_phase_only=True`\n"
                f"2. Search for the symbol using VS Code search tool\n"
                f"3. Check spelling or provide `file_path` for disambiguation"
            )
            
    # Get dependents from SCIP
    direct_dependents = graph.get_dependents(resolved_id)
    direct_dependents_set = set(direct_dependents)  # Convert to set once
    transitive_dependents = set()
    
    if include_transitive:
        try:
            transitive_dependents = graph.get_transitive_dependents(resolved_id, max_depth=3)
            transitive_dependents = transitive_dependents - direct_dependents_set - {resolved_id}
        except Exception:
            pass
    
    # Collect affected files from SCIP
    scip_files = set()
    for dep_id in direct_dependents_set | transitive_dependents:
        if "/" in dep_id:
            file_part = dep_id.split("#")[0] if "#" in dep_id else dep_id
            scip_files.add(file_part.replace("`", ""))
    
    # Process additional references from IDE
    ide_files = set()
    ide_ref_count = 0
    if additional_references:
        for ref in additional_references:
            ref_file = ref.get("file", "")
            if ref_file:
                ide_files.add(ref_file)
                ide_ref_count += 1
    
    # Combined files
    all_files = scip_files | ide_files
    scip_only = scip_files - ide_files
    ide_only = ide_files - scip_files
    
    # Format output
    output = f"# 🎯 Impact Analysis: `{symbol_name}`\n\n"
    output += f"**Resolved ID:** `{resolved_id[:60]}...`\n\n"
    
    output += "## SCIP Analysis\n\n"
    output += f"- **Direct dependents:** {len(direct_dependents)}\n"
    output += f"- **Transitive dependents:** {len(transitive_dependents)}\n"
    output += f"- **Files affected:** {len(scip_files)}\n\n"
    
    if additional_references:
        output += "## IDE Search Results\n\n"
        output += f"- **References found:** {ide_ref_count}\n"
        output += f"- **Files affected:** {len(ide_files)}\n"
        
        if ide_only:
            output += f"\n### Files Found ONLY by IDE Search ({len(ide_only)})\n\n"
            for f in list(ide_only)[:10]:
                output += f"- ⚠️ `{f}`\n"
            if len(ide_only) > 10:
                output += f"- *...and {len(ide_only) - 10} more*\n"
        output += "\n"
    
    output += "## Combined Blast Radius\n\n"
    output += f"- **Total affected files:** {len(all_files)}\n"
    output += f"- **Total references:** {len(direct_dependents) + ide_ref_count}\n\n"
    
    # Calculate risk
    total = len(direct_dependents) + ide_ref_count
    if total <= 2:
        risk_level = "low"
        risk_emoji = "🟢"
    elif total <= 5:
        risk_level = "medium"
        risk_emoji = "🟡"
    elif total <= 10:
        risk_level = "high"
        risk_emoji = "🟠"
    else:
        risk_level = "critical"
        risk_emoji = "🔴"
    
    # Escalate if IDE found things SCIP missed
    if len(ide_only) > len(scip_files) and len(ide_only) > 2:
        if risk_level in ("low", "none"):
            risk_level = "medium"
            risk_emoji = "🟡"
        elif risk_level == "medium":
            risk_level = "high"
            risk_emoji = "🟠"
        output += "⚠️ **Risk escalated:** IDE search found significant references missed by static analysis.\n\n"
    
    output += f"## Risk Level: {risk_emoji} **{risk_level.upper()}**\n\n"
    
    # Cross-file search instructions if no IDE refs provided
    if not additional_references:
        output += "---\n\n"
        output += "💡 **Tip:** For complete analysis, run `historepo_search_then_impact` with:\n"
        output += "- `search_phase_only=True` to get search patterns\n"
        output += "- Then provide `additional_references` from IDE search results\n"
    
    return output

def _format_no_graph_response(symbol_name: str) -> str:
    """Format response when no graph is available."""
    return f"""# Impact Analysis: `{symbol_name}`

## ⚠️ No Dependency Graph Available

The dependency graph has not been built. Please run:
analyze_repository_temporal


This will index the codebase and build the dependency graph needed for impact analysis.

**Workaround:** You can still search for references manually using:
- `from ... import {symbol_name}`
- `{symbol_name}(`
- `: {symbol_name}`
"""


def _format_symbol_not_found(symbol_name: str, graph: Any) -> str:
    """Format response when symbol is not found."""
    # Try to find similar symbols using iter_symbols() API
    similar = []
    count = 0
    for sym_id, sym_data in graph.iter_symbols():
        if count >= 100:  # Sample first 100
            break
        if symbol_name.lower() in sym_id.lower():
            display = sym_data.get("display_name", sym_id)
            similar.append(display)
            if len(similar) >= 5:
                break
        count += 1
    
    similar_text = ""
    if similar:
        similar_text = "\n\n**Similar symbols found:**\n"
        for s in similar:
            similar_text += f"- `{s}`\n"
    
    return f"""# Impact Analysis: `{symbol_name}`

## ❌ Symbol Not Found

Could not find `{symbol_name}` in the dependency graph.

**Possible reasons:**
- The symbol name is misspelled
- The symbol is not an architectural element (class, function, method, module)
- The symbol hasn't been indexed yet
{similar_text}

**Cross-File Search Fallback:**

Search the codebase directly for:
- `def {symbol_name}(`
- `class {symbol_name}`
- `{symbol_name} =`
"""

def _extract_affected_files(
    direct: List[str], 
    transitive: set, 
    graph: Any
) -> List[str]:
    """Extract unique file paths from dependents."""
    files = set()
    for sym_id in list(direct) + list(transitive):
        sym_data = graph.get_symbol(sym_id)
        if sym_data:
            file_path = sym_data.get("file_path", "")
            if file_path:
                files.add(file_path)
    return sorted(files)


def _has_external_dependents(dependents: List[str], graph: Any) -> bool:
    """Check if any dependents are in different modules."""
    if not dependents:
        return False
    
    # Get the first dependent's module for comparison
    first_module = None
    for dep in dependents:
        sym_data = graph.get_symbol(dep)
        if sym_data:
            file_path = sym_data.get("file_path", "")
            if file_path:
                first_module = file_path.rsplit("/", 1)[0] if "/" in file_path else ""
                break
    
    if not first_module:
        return False
    
    # Check if any dependent is in a different module
    for dep in dependents[1:]:
        sym_data = graph.get_symbol(dep)
        if sym_data:
            file_path = sym_data.get("file_path", "")
            module = file_path.rsplit("/", 1)[0] if "/" in file_path else ""
            if module != first_module:
                return True
    
    return False


def _format_risk_badge(risk_level: str) -> str:
    """Format risk level with visual indicator."""
    badges = {
        "critical": "🔴 CRITICAL",
        "high": "🟠 HIGH",
        "medium": "🟡 MEDIUM",
        "low": "🟢 LOW",
        "none": "⚪ NONE",
    }
    return badges.get(risk_level, risk_level.upper())


def _format_confidence_badge(confidence: str) -> str:
    """Format confidence level with visual indicator."""
    badges = {
        "high": "✅ HIGH",
        "medium": "⚠️ MEDIUM",
        "low": "❌ LOW",
    }
    return badges.get(confidence, confidence.upper())


def _format_enhanced_impact_response(analysis: EnhancedImpactAnalysis) -> str:
    """Format the enhanced impact analysis response with cross-file search."""
    output = f"""# Impact Analysis: `{analysis.symbol_name}`

## Phase 1: SCIP-Based Analysis

| Metric | Value |
|--------|-------|
| Symbol Kind | `{analysis.symbol_kind}` |
| File | `{analysis.file_path}` |
| Direct Dependents | {analysis.direct_dependents} |
| Transitive Dependents | {analysis.transitive_dependents} |
| Affected Files | {len(analysis.affected_files)} |
| Public API | {"Yes" if analysis.is_public_api else "No"} |

### Preliminary Risk Assessment

| Assessment | Value |
|------------|-------|
| **Risk Level** | {_format_risk_badge(analysis.preliminary_risk_level)} |
| **Risk Score** | {analysis.preliminary_risk_score:.2f} |
| **SCIP Confidence** | {_format_confidence_badge(analysis.scip_confidence)} |

"""
    
    # Add SCIP limitations
    if analysis.scip_limitations:
        output += "### ⚠️ Analysis Limitations\n\n"
        for limitation in analysis.scip_limitations:
            output += f"- {limitation}\n"
        output += "\n"
    
    # Add affected files
    if analysis.affected_files:
        output += "### Known Affected Files\n\n"
        for f in analysis.affected_files[:15]:
            output += f"- `{f}`\n"
        if len(analysis.affected_files) > 15:
            output += f"- ... and {len(analysis.affected_files) - 15} more\n"
        output += "\n"
    
    # Add cross-file search instructions
    if analysis.cross_file_search:
        output += "---\n"
        output += analysis.cross_file_search.to_agent_prompt()
    
    # Add reassessment guidance
    output += f"""
---

## Risk Reassessment After Cross-File Search

{analysis.reassessment_guidance}

### For Agentic Refactoring

If proceeding with changes in agentic mode:

1. ✅ Complete the cross-file search above first
2. ✅ Combine SCIP results + regex search results  
3. ✅ Update ALL identified dependent files
4. ✅ Run tests covering all dependent modules
5. ✅ Consider deprecation warnings before removal

### Quick Reference: Risk Levels

| Dependents Found | Risk Level |
|-----------------|------------|
| 0 | 🟢 LOW - Safe to modify |
| 1-5 | 🟡 MEDIUM - Review dependents |
| 6-15 | 🟠 HIGH - Careful refactoring |
| 15+ | 🔴 CRITICAL - Major impact |
"""
    
    return output


def _format_basic_impact_response(
    symbol_name: str,
    symbol_kind: str,
    direct_dependents: int,
    transitive_dependents: int,
    affected_files: List[str],
) -> str:
    """Format basic impact response without cross-file search."""
    return f"""# Impact Analysis: `{symbol_name}`

## SCIP-Based Analysis

| Metric | Value |
|--------|-------|
| Symbol Kind | `{symbol_kind}` |
| Direct Dependents | {direct_dependents} |
| Transitive Dependents | {transitive_dependents} |
| Affected Files | {len(affected_files)} |

### Affected Files

{chr(10).join(f"- `{f}`" for f in affected_files[:10])}
{"..." if len(affected_files) > 10 else ""}

---

**Note:** Cross-file search enhancement not available. 
Consider searching manually for additional references.
"""


async def _resolve_symbol_name(
    symbol_name: str, 
    graph: Any  # IncrementalDependencyGraph or RustworkxDependencyGraph
) -> Optional[str]:
    """Resolve a human-friendly name to SCIP ID."""
    # Try exact match on display name first
    for sym_id, sym_data in graph.iter_symbols():
        display = sym_data.get("display_name", sym_id)
        if display == symbol_name:
            return sym_id
    
    # Try partial match (case-insensitive)
    for sym_id, sym_data in graph.iter_symbols():
        display = sym_data.get("display_name", sym_id)
        if symbol_name.lower() in display.lower():
            return sym_id
    
    # Try matching the end of qualified names (SCIP ID patterns)
    for sym_id, sym_data in graph.iter_symbols():
        if sym_id.endswith(f"/{symbol_name}#") or sym_id.endswith(f"/{symbol_name}()."):
            return sym_id
    
    return None