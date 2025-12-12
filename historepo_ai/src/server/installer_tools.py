"""
MCP tools for SCIP indexer installation.

Provides frictionless setup experience for users via MCP tool interface.
"""
from typing import Dict, List, Any
from mcp.types import Tool, TextContent


def get_installer_tools() -> List[Tool]:
    """Return list of installer-related MCP tools."""
    return [
        Tool(
            name="setup_indexers",
            description="""Install SCIP indexers for enhanced code intelligence. 
            
Run once to enable advanced features like:
- Cross-file symbol navigation
- Type information
- Historical symbol queries

Tree-sitter works out of the box for basic symbol extraction.
SCIP indexers provide enhanced features when installed.
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "languages": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Languages to install indexers for (e.g., ['python', 'typescript']). Leave empty for auto-detect."
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Repository path for auto-detection",
                        "default": "."
                    }
                }
            }
        ),
        Tool(
            name="get_indexer_status",
            description="""Check the installation status of all SCIP indexers.
            
Shows:
- Which indexers are installed
- Which have missing prerequisites
- Tree-sitter fallback availability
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
            name="install_single_indexer",
            description="""Install a SCIP indexer for a specific language.
            
Supported languages: python, typescript, javascript, go, rust, java, csharp, c, cpp
            """,
            inputSchema={
                "type": "object",
                "properties": {
                    "language": {
                        "type": "string",
                        "description": "Language to install indexer for (e.g., 'python', 'typescript')"
                    }
                },
                "required": ["language"]
            }
        )
    ]


async def handle_installer_tool(
    name: str,
    arguments: Dict[str, Any],
    repo_path: str
) -> List[TextContent]:
    """Handle installer tool invocations."""
    
    from services.indexer_installer import IndexerInstaller, InstallStatus
    
    installer = IndexerInstaller()
    
    if name == "setup_indexers":
        languages = arguments.get("languages", [])
        
        result = "# 🔧 SCIP Indexer Setup\n\n"
        result += "Setting up enhanced code intelligence indexers...\n\n"
        
        if languages:
            install_results = installer.install_selected(languages)
        else:
            # Auto-detect from repository
            result += f"Auto-detecting languages in repository...\n\n"
            install_results = installer.install_all_detected(repo_path)
        
        if not install_results:
            result += "No languages detected. Specify languages manually:\n"
            result += "```\nsetup_indexers languages=['python', 'typescript']\n```\n"
        else:
            result += "## Installation Results\n\n"
            
            success_count = 0
            already_count = 0
            failed_count = 0
            skipped_count = 0
            
            for ir in install_results:
                result += f"- **{ir.language}**: {ir.message}\n"
                
                if ir.status == InstallStatus.SUCCESS:
                    success_count += 1
                elif ir.status == InstallStatus.ALREADY_INSTALLED:
                    already_count += 1
                elif ir.status == InstallStatus.FAILED:
                    failed_count += 1
                else:
                    skipped_count += 1
            
            result += f"\n## Summary\n\n"
            result += f"- ✅ Newly installed: {success_count}\n"
            result += f"- ✅ Already installed: {already_count}\n"
            result += f"- ⚠️ Skipped: {skipped_count}\n"
            result += f"- ❌ Failed: {failed_count}\n"
        
        result += "\n---\n\n"
        result += installer.get_status_report()
        result += "\n\n**Note:** Tree-sitter extraction works immediately. "
        result += "SCIP provides enhanced features when indexers are installed."
        
        return [TextContent(type="text", text=result)]
    
    elif name == "get_indexer_status":
        result = "# 📊 Indexer Installation Status\n\n"
        
        # Show Tree-sitter status first (the guaranteed fallback)
        result += "## Tree-sitter (Built-in)\n\n"
        result += "✅ **Always available** - provides basic symbol extraction\n\n"
        
        try:
            from services.extractors.extractor_factory import ExtractorFactory
            available_ts = []
            for ext in ['.py', '.ts', '.js', '.java', '.go', '.rs', '.c', '.cpp', '.cs']:
                if ExtractorFactory.get_extractor_for_extension(ext):
                    available_ts.append(ext)
            result += f"Supported extensions: {', '.join(available_ts)}\n\n"
        except Exception:
            result += "Could not determine available extensions.\n\n"
        
        result += "## SCIP Indexers (Enhanced)\n\n"
        result += "SCIP provides: cross-file navigation, type info, historical queries\n\n"
        
        result += installer.get_status_report()
        
        result += "\n---\n\n"
        result += "💡 **To install SCIP indexers:** Run `setup_indexers` tool\n"
        result += "\nTree-sitter will be used automatically when SCIP indexers are unavailable."
        
        return [TextContent(type="text", text=result)]
    
    elif name == "install_single_indexer":
        language = arguments.get("language", "").lower()
        
        if not language:
            return [TextContent(
                type="text",
                text="❌ Please specify a language. Example: `install_single_indexer language='python'`"
            )]
        
        result = f"# Installing {language.capitalize()} SCIP Indexer\n\n"
        
        install_result = installer.install_language(language)
        
        result += f"**Status:** {install_result.status.value}\n\n"
        result += f"**Message:** {install_result.message}\n\n"
        
        if install_result.command_used:
            result += f"**Command used:** `{install_result.command_used}`\n\n"
        
        if install_result.status == InstallStatus.SUCCESS:
            result += "✅ You can now use enhanced code intelligence for this language.\n"
        elif install_result.status == InstallStatus.ALREADY_INSTALLED:
            result += "ℹ️ No action needed - indexer is ready to use.\n"
        elif install_result.status == InstallStatus.SKIPPED:
            result += "💡 Tree-sitter fallback will be used for basic symbol extraction.\n"
        else:
            result += "💡 Check the error message above and try manual installation.\n"
            result += f"\nTree-sitter fallback is {'available' if installer._check_tree_sitter(language) else 'unavailable'} for {language}.\n"
        
        return [TextContent(type="text", text=result)]
    
    return [TextContent(type="text", text=f"Unknown installer tool: {name}")]