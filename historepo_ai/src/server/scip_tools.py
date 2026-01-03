"""SCIP-powered tools for MCP server."""
from typing import Dict, List, Any, Optional
from mcp.types import Tool, TextContent

# Use absolute imports instead of relative
from services.scip_service import SCIPService


def get_scip_tools() -> List[Tool]:
    """Return list of SCIP-powered MCP tools."""
    return [
        Tool(
            name="find_symbol_definition",
            description="""Find the definition of a symbol as it existed at a specific commit.
            
            Use this to answer questions like:
            - "Show me the User.validate() method as it was in v2.0"
            - "What did the process_payment function look like before the refactor?"
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol_name": {
                        "type": "string",
                        "description": "Name of the symbol to find (e.g., 'User.validate', 'process_payment')"
                    },
                    "commit_hash": {
                        "type": "string",
                        "description": "Git commit hash or tag (e.g., 'abc123', 'v2.0')"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository",
                        "default": "."
                    }
                },
                "required": ["symbol_name"]
            }
        ),
        Tool(
            name="find_symbol_usages",
            description="""Find all usages of a symbol at a specific point in history.
            
            Enables queries like:
            - "Show me all usages of User.validate() as they existed in v2.0"
            - "Where was this function called before the migration?"
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "symbol_name": {
                        "type": "string",
                        "description": "Name of the symbol to find usages for"
                    },
                    "commit_hash": {
                        "type": "string",
                        "description": "Git commit hash or tag"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository",
                        "default": "."
                    }
                },
                "required": ["symbol_name"]
            }
        ),
        Tool(
            name="index_repository",
            description="""Generate SCIP indices for the repository.
            
            Run this to enable advanced code intelligence features.
            Supports: Python, TypeScript, Java, Go, Rust, C#
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "languages": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Languages to index (auto-detect if not specified)"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository",
                        "default": "."
                    }
                }
            }
        ),
        Tool(
            name="get_scip_status",
            description="""Get status of SCIP indexing for the repository.
            
            Shows available languages, indexed commits, and statistics.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository",
                        "default": "."
                    }
                }
            }
        )
    ]


async def handle_scip_tool(
    name: str, 
    arguments: Dict[str, Any],
    scip_service: SCIPService
) -> List[TextContent]:
    """Handle SCIP tool invocations."""
    
    if name == "find_symbol_definition":
        symbol_name = arguments["symbol_name"]
        commit_hash = arguments.get("commit_hash")
        
        if not commit_hash:
            commit_hash = scip_service.git_service.repo.head.commit.hexsha
        
        definitions = await scip_service.find_symbol_at_commit(
            symbol_name, 
            commit_hash
        )
        
        if not definitions:
            return [TextContent(
                type="text",
                text=f"No definition found for `{symbol_name}` at commit `{commit_hash[:8]}`.\n\n"
                     f"Make sure the repository is indexed with `index_repository`."
            )]
        
        result = f"# Definition of `{symbol_name}`\n\n"
        result += f"**Commit:** `{commit_hash[:8]}`\n\n"
        
        for defn in definitions:
            result += f"## {defn.qualified_name}\n\n"
            result += f"- **File:** `{defn.file_path}`\n"
            result += f"- **Line:** {defn.line}\n"
            result += f"- **Kind:** {defn.kind}\n"
            if defn.documentation:
                result += f"\n**Documentation:**\n```\n{defn.documentation}\n```\n"
            result += "\n"
        
        return [TextContent(type="text", text=result)]
    
    elif name == "find_symbol_usages":
        symbol_name = arguments["symbol_name"]
        commit_hash = arguments.get("commit_hash")
        
        if not commit_hash:
            commit_hash = scip_service.git_service.repo.head.commit.hexsha
        
        usages = await scip_service.find_all_usages_at_commit(
            symbol_name,
            commit_hash
        )
        
        if not usages:
            return [TextContent(
                type="text",
                text=f"No usages found for `{symbol_name}` at commit `{commit_hash[:8]}`."
            )]
        
        result = f"# Usages of `{symbol_name}`\n\n"
        result += f"**Commit:** `{commit_hash[:8]}`\n"
        result += f"**Total usages:** {len(usages)}\n\n"
        
        # Group by file
        by_file: Dict[str, List] = {}
        for usage in usages:
            file_path = usage.get("file", "unknown")
            if file_path not in by_file:
                by_file[file_path] = []
            by_file[file_path].append(usage)
        
        for file_path, file_usages in by_file.items():
            result += f"## `{file_path}`\n\n"
            for usage in file_usages:
                is_def = "📍 Definition" if usage.get("is_definition") else "📎 Reference"
                result += f"- Line {usage.get('line')}: {is_def}\n"
            result += "\n"
        
        return [TextContent(type="text", text=result)]
    
    elif name == "index_repository":
        languages = arguments.get("languages")
        
        result = "# Indexing Repository\n\n"
        result += f"**Available indexers:** {', '.join(scip_service.get_available_languages())}\n\n"
        
        detected = scip_service.detect_project_languages()
        result += "**Detected languages:**\n"
        for lang, count in detected.items():
            indexer_status = "✅" if lang in scip_service.get_available_languages() else "❌"
            result += f"- {lang}: {count} files {indexer_status}\n"
        
        result += "\n**Indexing...**\n\n"
        
        try:
            indices = await scip_service.index_current_commit(languages)
            
            for lang, index_result in indices.items():
                result += f"### {lang}\n"
                
                # index_result is a dict with status info, not an Index object
                if isinstance(index_result, dict):
                    status = index_result.get("status", "unknown")
                    if status == "success":
                        result += f"✅ **Success**\n"
                        result += f"- Files indexed: {index_result.get('files', 0)}\n"
                        result += f"- Symbols found: {index_result.get('symbols', 0)}\n"
                        result += f"- Commit: `{index_result.get('commit', 'unknown')[:8]}`\n"
                    elif status == "warning":
                        result += f"⚠️ **Warning:** {index_result.get('message', 'Unknown warning')}\n"
                    elif status == "error":
                        result += f"❌ **Error:** {index_result.get('message', 'Unknown error')}\n"
                    else:
                        result += f"- Status: {status}\n"
                else:
                    # Fallback for Index objects (shouldn't happen but handle it)
                    docs = getattr(index_result, 'documents', [])
                    result += f"- Files indexed: {len(docs)}\n"
                    result += f"- Symbols found: {sum(len(getattr(d, 'symbols', [])) for d in docs)}\n"
                    result += f"- References found: {sum(len(getattr(d, 'occurrences', [])) for d in docs)}\n"
                
                result += "\n"
            
            result += "✅ **Indexing complete!**\n"
        except Exception as e:
            import traceback
            traceback.print_exc()
            result += f"❌ **Error:** {str(e)}\n"
        
        return [TextContent(type="text", text=result)]
    
    elif name == "get_scip_status":
        result = "# SCIP Index Status\n\n"
        
        result += "## Available Indexers\n\n"
        for lang in scip_service.get_available_languages():
            result += f"- ✅ {lang}\n"
        
        missing = set(scip_service.LANGUAGE_EXTENSIONS.keys()) - set(scip_service.get_available_languages())
        for lang in missing:
            result += f"- ❌ {lang} (indexer not installed)\n"
        
        result += "\n## Indexed Commits\n\n"
        available = await scip_service.store.get_available_commits(scip_service.repo_id)
        
        if available:
            result += f"Total indexed commits: {len(available)}\n\n"
            result += "Recent indices:\n"
            for commit in available[:10]:
                result += f"- `{commit}`\n"
        else:
            result += "*No commits indexed yet. Run `index_repository` to get started.*\n"
        
        return [TextContent(type="text", text=result)]
    
    return [TextContent(type="text", text=f"Unknown SCIP tool: {name}")]