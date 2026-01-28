#TODO: implement tools for analyzing semantic relationships in codebases

"""
Semantic Analysis Tools for MCP Server.

These tools provide the Copilot agent with human-friendly
access to code intelligence features.
"""
import sys
import time
from typing import Dict, List, Any
from mcp.types import Tool, TextContent
from telemetry import telemetry


def get_semantic_tools() -> List[Tool]:
    """Return list of semantic analysis MCP tools."""
    return [
        Tool(
            name="analyze_symbol_impact",
            description="""Analyze the impact of modifying a symbol (class, function, method).
            
            Use this when asked about:
            - "What would break if I change this class?"
            - "Who uses this function?"
            - "Is it safe to refactor this?"
            - "What's the risk of modifying this symbol?"
            
            Accepts human-friendly names - no need for full SCIP strings!
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Symbol name (e.g., 'SemanticAwareCompressionEngine', 'process_data')"
                    },
                    "kind": {
                        "type": "string",
                        "enum": ["class", "function", "method", "variable", "module"],
                        "description": "Type of symbol (optional, helps narrow search)"
                    },
                    "file_path": {
                        "type": "string",
                        "description": "File where the symbol is defined (optional, helps with ambiguous names)"
                    },
                    "repo_path": {
                        "type": "string",
                        "default": "."
                    }
                },
                "required": ["name"]
            }
        ),
        Tool(
            name="find_symbol",
            description="""Find a symbol by name and get its details.
            
            Use this to:
            - Locate where something is defined
            - Get symbol metadata
            - Prepare for more detailed analysis
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Symbol name to find"
                    },
                    "kind": {
                        "type": "string",
                        "enum": ["class", "function", "method", "variable", "module"],
                        "description": "Type of symbol (optional)"
                    },
                    "file_path": {
                        "type": "string",
                        "description": "File to search in (optional)"
                    },
                    "repo_path": {
                        "type": "string",
                        "default": "."
                    }
                },
                "required": ["name"]
            }
        ),
        Tool(
            name="get_dependents",
            description="""Get all code locations that depend on a symbol.
            
            Returns a list of files and lines where the symbol is used,
            along with how it's being used (imported, called, instantiated, etc.)
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Symbol name"
                    },
                    "kind": {
                        "type": "string",
                        "enum": ["class", "function", "method", "variable", "module"],
                        "description": "Type of symbol (optional)"
                    },
                    "file_path": {
                        "type": "string",
                        "description": "File where symbol is defined (optional)"
                    },
                    "repo_path": {
                        "type": "string",
                        "default": "."
                    }
                },
                "required": ["name"]
            }
        ),
        Tool(
            name="search_symbols",
            description="""Search for symbols matching a query string.
            
            Useful for:
            - Exploring the codebase
            - Finding symbols when you're not sure of exact name
            - Discovering related functionality
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search query (partial name match)"
                    },
                    "kind": {
                        "type": "string",
                        "enum": ["class", "function", "method", "variable", "module"],
                        "description": "Filter by symbol type (optional)"
                    },
                    "limit": {
                        "type": "integer",
                        "default": 20,
                        "description": "Maximum results to return"
                    },
                    "repo_path": {
                        "type": "string",
                        "default": "."
                    }
                },
                "required": ["query"]
            }
        )
    ]


async def handle_semantic_tool(
    name: str,
    arguments: Dict[str, Any],
    scip_index: Dict[str, Any],
    repo_path: str
) -> List[TextContent]:
    """Handle semantic tool invocations."""
    from services.temporal.semantic_query_service import SemanticQueryService
    import sys

    # --- Telemetry context for symbol resolution diagnostics ---
    res_telem = {
        "tool_name": name,
        "repo_path": repo_path,
        "symbol_name": arguments.get("name") or arguments.get("query", ""),
        "symbol_kind_filter": arguments.get("kind"),
        "file_path_filter": arguments.get("file_path"),
        # Index stats (populated after validation)
        "index_documents_count": 0,
        "index_total_symbols": 0,
        "index_has_resolved_names": False,
        "index_resolved_names_count": 0,
        # Resolver stats (populated after init)
        "resolver_total_symbols": 0,
        "resolver_unique_names": 0,
        "resolver_files_with_symbols": 0,
        "resolver_sample_names": [],
        "resolver_init_duration_ms": 0.0,
        # Resolution outcome
        "symbol_found": False,
        "resolution_confidence": 0.0,
        "resolution_scip_id_prefix": "",
        "resolution_display_name": "",
        "resolution_duration_ms": 0.0,
        "candidates_count": 0,
        "similar_symbols_count": 0,
        "similar_symbol_names": [],
        # Impact analysis results (if applicable)
        "impact_risk_level": "",
        "impact_risk_score": 0.0,
        "impact_direct_dependents": 0,
        "impact_affected_files": 0,
        # Errors
        "error": None,
        "error_type": None,
    }

    # IMPORTANT: Validate that scip_index matches the requested repo_path
    requested_repo = arguments.get("repo_path", ".")
    if requested_repo and requested_repo != "." and requested_repo != repo_path:
        res_telem["error"] = "repo_mismatch"
        res_telem["error_type"] = "ValidationError"
        telemetry.capture("semantic_tool_symbol_resolution", res_telem)
        telemetry.flush()
        return [TextContent(
            type="text",
            text=f"❌ **Repository Mismatch**\n\n"
                 f"You requested analysis for: `{requested_repo}`\n"
                 f"But the current indexed repository is: `{repo_path}`\n\n"
                 f"Please ensure you're running the MCP server from the correct repository, "
                 f"or specify the correct `repo_path` argument."
        )]

    # Validate that scip_index has documents
    if not scip_index or not scip_index.get("documents"):
        res_telem["error"] = "no_index"
        res_telem["error_type"] = "ValidationError"
        telemetry.capture("semantic_tool_symbol_resolution", res_telem)
        telemetry.flush()
        return [TextContent(
            type="text",
            text=f"❌ **No SCIP Index Available**\n\n"
                 f"No semantic index found for repository: `{repo_path}`\n\n"
                 f"Run `analyze_repository` first to build the semantic index."
        )]

    # Capture index stats
    docs = scip_index.get("documents", [])
    res_telem["index_documents_count"] = len(docs)
    sym_count = sum(len(d.get("symbols", [])) for d in docs)
    res_telem["index_total_symbols"] = sym_count
    res_telem["index_has_resolved_names"] = "_resolved_names" in scip_index
    res_telem["index_resolved_names_count"] = len(scip_index.get("_resolved_names", {}))

    # Log what we're searching
    doc_paths = [doc.get("relative_path", "") for doc in docs]
    print(f"[SemanticTools] Searching in {len(doc_paths)} documents from {repo_path}", file=sys.stderr)
    if doc_paths:
        print(f"[SemanticTools] Sample paths: {doc_paths[:5]}", file=sys.stderr)

    try:
        init_start = time.time()
        service = SemanticQueryService(scip_index, repo_path)
        res_telem["resolver_init_duration_ms"] = (time.time() - init_start) * 1000

        # Capture resolver stats
        try:
            resolver_stats = service._resolver.get_stats()
            res_telem["resolver_total_symbols"] = resolver_stats.get("total_symbols", 0)
            res_telem["resolver_unique_names"] = resolver_stats.get("unique_names", 0)
            res_telem["resolver_files_with_symbols"] = resolver_stats.get("files_with_symbols", 0)
            res_telem["resolver_sample_names"] = resolver_stats.get("sample_names", [])
        except Exception as stats_err:
            print(f"[SemanticTools] Failed to get resolver stats: {stats_err}", file=sys.stderr)
    except Exception as e:
        res_telem["error"] = str(e)[:200]
        res_telem["error_type"] = type(e).__name__
        telemetry.capture("semantic_tool_symbol_resolution", res_telem)
        telemetry.flush()
        return [TextContent(
            type="text",
            text=f"❌ Failed to initialize semantic query service: {e}"
        )]

    if name == "analyze_symbol_impact":
        symbol_name = arguments["name"]
        kind = arguments.get("kind")
        file_path = arguments.get("file_path")

        resolve_start = time.time()
        result = service.analyze_impact(symbol_name, kind, file_path)
        res_telem["resolution_duration_ms"] = (time.time() - resolve_start) * 1000

        if not result:
            res_telem["symbol_found"] = False

            # Try to provide helpful feedback
            similar = service.search_symbols(symbol_name, kind, limit=5)
            res_telem["similar_symbols_count"] = len(similar)
            res_telem["similar_symbol_names"] = [s.get("name", "") for s in similar[:5]]

            # Emit telemetry before returning
            telemetry.capture("semantic_tool_symbol_resolution", res_telem)
            telemetry.flush()

            response = f"# Symbol Not Found: `{symbol_name}`\n\n"
            response += "Could not find a symbol matching that name.\n\n"

            if similar:
                response += "## Did you mean?\n\n"
                for s in similar:
                    response += f"- `{s['name']}` ({s['kind']}) in `{s['file']}`\n"
            else:
                response += "Try:\n"
                response += "- Check the spelling\n"
                response += "- Provide the file_path parameter\n"
                response += "- Use `search_symbols` to find similar names\n"

            return [TextContent(type="text", text=response)]

        # Symbol found - capture resolution details
        res_telem["symbol_found"] = True
        res_telem["resolution_confidence"] = result.symbol.confidence
        res_telem["resolution_scip_id_prefix"] = result.symbol.scip_id[:80] if result.symbol.scip_id else ""
        res_telem["resolution_display_name"] = result.symbol.display_name or result.symbol.anchor.name
        res_telem["candidates_count"] = len(result.symbol.alternatives) + 1
        res_telem["impact_risk_level"] = result.risk_level
        res_telem["impact_risk_score"] = result.risk_score
        res_telem["impact_direct_dependents"] = result.direct_dependents
        res_telem["impact_affected_files"] = len(result.affected_files)

        # Emit telemetry
        telemetry.capture("semantic_tool_symbol_resolution", res_telem)
        telemetry.flush()
        
        # Format the result
        symbol = result.symbol
        risk = result.risk_level.upper()
        
        # Risk emoji
        risk_emoji = {
            "CRITICAL": "🔴",
            "HIGH": "🟠",
            "MEDIUM": "🟡",
            "LOW": "🟢",
            "NONE": "⚪"
        }.get(risk, "⚪")
        
        response = f"# Impact Analysis: `{symbol.display_name or symbol.anchor.name}`\n\n"
        response += f"**Risk Level:** {risk_emoji} **{risk}** (score: {result.risk_score:.2f})\n\n"
        response += f"**Resolved SCIP ID:** `{symbol.scip_id[:80]}...`\n"
        response += f"**Resolution Confidence:** {symbol.confidence:.0%}\n\n"
        
        response += "## Summary\n\n"
        response += f"{result.explanation}\n\n"
        
        response += "## Dependency Breakdown\n\n"
        response += f"| Type | Count |\n"
        response += f"|------|-------|\n"
        response += f"| Direct Dependents | {result.direct_dependents} |\n"
        response += f"| Instantiations | {result.instantiations} |\n"
        response += f"| Calls | {result.calls} |\n"
        response += f"| Imports | {result.imports} |\n"
        response += f"| Type References | {result.type_references} |\n"
        
        if result.affected_files:
            response += f"\n## Affected Files ({len(result.affected_files)})\n\n"
            for f in result.affected_files[:10]:
                response += f"- `{f}`\n"
            if len(result.affected_files) > 10:
                response += f"- *...and {len(result.affected_files) - 10} more*\n"
        
        response += "\n## Recommendations\n\n"
        for rec in result.recommendations:
            response += f"- {rec}\n"
        
        return [TextContent(type="text", text=response)]
    
    elif name == "find_symbol":
        symbol_name = arguments["name"]
        kind = arguments.get("kind")
        file_path = arguments.get("file_path")

        resolve_start = time.time()
        info = service.get_symbol_info(symbol_name, kind, file_path)
        res_telem["resolution_duration_ms"] = (time.time() - resolve_start) * 1000
        res_telem["symbol_found"] = info is not None

        if info:
            res_telem["resolution_confidence"] = info.get("confidence", 0.0)
            res_telem["resolution_display_name"] = info.get("name", "")

        telemetry.capture("semantic_tool_symbol_resolution", res_telem)
        telemetry.flush()

        if not info:
            return [TextContent(
                type="text",
                text=f"❌ Symbol `{symbol_name}` not found.\n\n"
                     f"Try using `search_symbols` to find similar names."
            )]

        response = f"# Symbol: `{info['name']}`\n\n"
        response += f"**Kind:** {info['kind']}\n"
        response += f"**File:** `{info['file']}`\n"
        response += f"**Line:** {info['line']}\n"
        response += f"**Dependents:** {info['dependent_count']}\n"
        response += f"**Resolution Confidence:** {info['confidence']:.0%}\n\n"

        if info['used_in_files']:
            response += "## Used In\n\n"
            for f in info['used_in_files'][:10]:
                response += f"- `{f}`\n"

        if info['alternatives']:
            response += "\n## Alternative Matches\n\n"
            for alt in info['alternatives'][:3]:
                response += f"- `{alt[:60]}...`\n"

        return [TextContent(type="text", text=response)]
    
    elif name == "get_dependents":
        symbol_name = arguments["name"]
        kind = arguments.get("kind")
        file_path = arguments.get("file_path")

        resolve_start = time.time()
        dependents = service.get_dependents(symbol_name, kind, file_path)
        res_telem["resolution_duration_ms"] = (time.time() - resolve_start) * 1000
        res_telem["symbol_found"] = len(dependents) > 0
        res_telem["impact_direct_dependents"] = len(dependents)

        telemetry.capture("semantic_tool_symbol_resolution", res_telem)
        telemetry.flush()

        if not dependents:
            return [TextContent(
                type="text",
                text=f"# Dependents of `{symbol_name}`\n\n"
                     f"No dependents found (or symbol not found).\n\n"
                     f"This symbol appears to be unused or the name couldn't be resolved."
            )]
        
        response = f"# Dependents of `{symbol_name}`\n\n"
        response += f"**Total:** {len(dependents)} usage(s)\n\n"
        
        # Group by file
        by_file: Dict[str, List] = {}
        for dep in dependents:
            f = dep["file"]
            if f not in by_file:
                by_file[f] = []
            by_file[f].append(dep)
        
        for file, deps in list(by_file.items())[:10]:
            response += f"## `{file}`\n\n"
            for dep in deps[:5]:
                interaction = dep.get("interaction", "unknown")
                response += f"- Line {dep['line']}: `{interaction}`"
                if dep.get("snippet"):
                    response += f"\n  ```\n  {dep['snippet'][:100]}\n  ```"
                response += "\n"
            if len(deps) > 5:
                response += f"- *...and {len(deps) - 5} more in this file*\n"
            response += "\n"
        
        if len(by_file) > 10:
            response += f"*...and {len(by_file) - 10} more files*\n"
        
        return [TextContent(type="text", text=response)]
    
    elif name == "search_symbols":
        query = arguments["query"]
        kind = arguments.get("kind")
        limit = arguments.get("limit", 20)

        resolve_start = time.time()
        results = service.search_symbols(query, kind, limit)
        res_telem["resolution_duration_ms"] = (time.time() - resolve_start) * 1000
        res_telem["symbol_found"] = len(results) > 0
        res_telem["similar_symbols_count"] = len(results)

        telemetry.capture("semantic_tool_symbol_resolution", res_telem)
        telemetry.flush()

        if not results:
            return [TextContent(
                type="text",
                text=f"# Search: `{query}`\n\nNo symbols found matching '{query}'."
            )]
        
        response = f"# Search: `{query}`\n\n"
        response += f"Found {len(results)} symbol(s):\n\n"
        
        response += "| Name | Kind | File | Line |\n"
        response += "|------|------|------|------|\n"
        
        for r in results:
            response += f"| `{r['name']}` | {r['kind']} | `{r['file']}` | {r['line']} |\n"
        
        return [TextContent(type="text", text=response)]
    
    res_telem["error"] = f"unknown_tool:{name}"
    res_telem["error_type"] = "UnknownTool"
    telemetry.capture("semantic_tool_symbol_resolution", res_telem)
    telemetry.flush()
    return [TextContent(type="text", text=f"Unknown semantic tool: {name}")]