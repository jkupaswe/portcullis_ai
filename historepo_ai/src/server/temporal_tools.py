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
        symbol_name = arguments.get("symbol_name")
        change_type_str = arguments.get("change_type", "modified")
        
        # Import risk engine
        try:
            from services.breaking_change.risk_engine import BreakingChangeRiskEngine
            from services.breaking_change.zombie_detector import ZombieDetector
            from models.temporal_schemas import ChangeType
            HAS_RISK_ENGINE = True
        except ImportError:
            HAS_RISK_ENGINE = False
        
        # Map string to ChangeType
        change_type_map = {
            "delete": ChangeType.DELETED,
            "deleted": ChangeType.DELETED,
            "signature": ChangeType.SIGNATURE_CHANGED,
            "signature_changed": ChangeType.SIGNATURE_CHANGED,
            "rename": ChangeType.RENAMED,
            "renamed": ChangeType.RENAMED,
            "modify": ChangeType.MODIFIED,
            "modified": ChangeType.MODIFIED,
            "move": ChangeType.MOVED,
            "moved": ChangeType.MOVED,
            "visibility": ChangeType.VISIBILITY_CHANGED,
            "visibility_changed": ChangeType.VISIBILITY_CHANGED,
        }
        change_type = change_type_map.get(
            change_type_str.lower(), ChangeType.MODIFIED
        )
        
        # Get the graph
        graph = temporal_service._nx_dependency_graph
        if not graph or graph.total_nodes == 0:
            return [TextContent(
                type="text",
                text='{"error": "No dependency graph available. Run analyze_repository_temporal first."}'
            )]
        
        # Use new risk engine if available
        if HAS_RISK_ENGINE:
            # Resolve symbol name to ID
            symbol_id = await _resolve_symbol_name(symbol_name, graph)
            if not symbol_id:
                return [TextContent(
                    type="text",
                    text=f'{{"error": "Symbol \'{symbol_name}\' not found in dependency graph"}}'
                )]
            
            # DEBUG: Check what edges exist for this symbol
            import json
            debug_info = {
                "symbol_id": symbol_id,
                "symbol_in_graph": graph.has_symbol(symbol_id),
            }
            
            # Check edge counts by type for this symbol
            try:
                edge_counts = graph.count_edges_by_type(symbol_id)
                debug_info["edge_counts_for_symbol"] = edge_counts
            except Exception as e:
                debug_info["edge_counts_error"] = str(e)
            
            # Sample some edges to see the format
            edge_samples = []
            for src, tgt, data in graph.iter_dependencies():
                if symbol_name.lower() in src.lower() or symbol_name.lower() in tgt.lower():
                    edge_samples.append({
                        "source": src[:100],
                        "target": tgt[:100],
                        "type": data.get("dependency_type", "unknown")
                    })
                if len(edge_samples) >= 5:
                    break
            debug_info["matching_edges"] = edge_samples
            
            # Check if symbol exists with slightly different ID
            similar_symbols = []
            for sid, data in graph.iter_symbols():
                if symbol_name.lower() in data.get("display_name", "").lower():
                    similar_symbols.append({
                        "id": sid[:100],
                        "display_name": data.get("display_name"),
                        "kind": data.get("kind")
                    })
                if len(similar_symbols) >= 5:
                    break
            debug_info["similar_symbols"] = similar_symbols
            
            # Create risk engine with zombie detector
            zombie_detector = ZombieDetector()
            
            # Try to load reverted hashes from sentinel
            sentinel = getattr(temporal_service, '_sentinel_service', None)
            
            engine = BreakingChangeRiskEngine(
                graph=graph,
                zombie_detector=zombie_detector,
                sentinel_service=sentinel
            )
            
            # Assess risk
            assessment = await engine.assess_change(symbol_id, change_type)
            
            # Add graph diagnostics to help debug
            result = assessment.to_json()
            result["_debug"]["graph_stats"] = {
                "total_nodes": graph.total_nodes,
                "total_edges": graph.total_edges,
            }
            
            # Add info about what dependencies exist for this symbol
            all_dependents = list(graph.get_dependents(symbol_id))
            all_dependencies = list(graph.get_dependencies(symbol_id))
            result["_debug"]["symbol_connections"] = {
                "dependents": all_dependents[:10],  # Who calls this symbol
                "dependencies": all_dependencies[:10],  # What this symbol calls
            }
            result["_debug"]["edge_diagnosis"] = debug_info

            
            # Return strict JSON
            import json
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        else:
            # Fallback to legacy implementation
            symbol_id = await _resolve_symbol_name(symbol_name, graph)
            if not symbol_id:
                # Try partial match
                for sid, data in graph.iter_symbols():
                    if symbol_name.lower() in data.get("display_name", "").lower():
                        symbol_id = sid
                        break
            
            if not symbol_id:
                return [TextContent(
                    type="text",
                    text=f"❌ Symbol `{symbol_name}` not found in dependency graph."
                )]
            
            # Use legacy analyze_impact
            impact = graph.analyze_impact(symbol_id)
            
            output = f"# 🔍 Impact Analysis: `{impact.display_name}`\n\n"
            output += f"**Change Type:** {change_type_str}\n\n"
            output += "## Impact Summary\n\n"
            output += f"- **Direct Dependents:** {impact.direct_dependents}\n"
            output += f"- **Transitive Dependents:** {impact.transitive_dependents}\n"
            output += f"- **Risk Level:** {impact.risk_level.upper()}\n"
            output += f"- **Risk Score:** {impact.risk_score:.2f}\n\n"
            
            if impact.affected_files:
                output += "## Affected Files\n\n"
                for f in impact.affected_files[:10]:
                    output += f"- `{f}`\n"
            
            if impact.recommendations:
                output += "\n## Recommendations\n\n"
                for r in impact.recommendations:
                    output += f"- {r}\n"
            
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
