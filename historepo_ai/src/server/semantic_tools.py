#TODO: implement tools for analyzing semantic relationships in codebases

"""
Semantic Analysis Tools for MCP Server.

These tools provide the Copilot agent with human-friendly
access to code intelligence features.
"""
import sys
from typing import Dict, List, Any
from mcp.types import Tool, TextContent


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
    
    # IMPORTANT: Validate that scip_index matches the requested repo_path
    requested_repo = arguments.get("repo_path", ".")
    if requested_repo and requested_repo != "." and requested_repo != repo_path:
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
        return [TextContent(
            type="text",
            text=f"❌ **No SCIP Index Available**\n\n"
                 f"No semantic index found for repository: `{repo_path}`\n\n"
                 f"Run `analyze_repository` first to build the semantic index."
        )]
    
    # Log what we're searching
    doc_paths = [doc.get("relative_path", "") for doc in scip_index.get("documents", [])]
    print(f"[SemanticTools] Searching in {len(doc_paths)} documents from {repo_path}", file=sys.stderr)
    if doc_paths:
        print(f"[SemanticTools] Sample paths: {doc_paths[:5]}", file=sys.stderr)
    
    try:
        service = SemanticQueryService(scip_index, repo_path)
    except Exception as e:
        return [TextContent(
            type="text",
            text=f"❌ Failed to initialize semantic query service: {e}"
        )]
    
    if name == "analyze_symbol_impact":
        symbol_name = arguments["name"]
        kind = arguments.get("kind")
        file_path = arguments.get("file_path")
        
        result = service.analyze_impact(symbol_name, kind, file_path)
        
        if not result:
            # Try to provide helpful feedback
            similar = service.search_symbols(symbol_name, kind, limit=5)
            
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
        
        info = service.get_symbol_info(symbol_name, kind, file_path)
        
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
        
        dependents = service.get_dependents(symbol_name, kind, file_path)
        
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
        
        results = service.search_symbols(query, kind, limit)
        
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
    
    return [TextContent(type="text", text=f"Unknown semantic tool: {name}")]