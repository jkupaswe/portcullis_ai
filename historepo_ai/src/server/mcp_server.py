"""
Historepo.AI MCP Server
Enhanced with Temporal Coupling and Living Legend features.

Auto-detects git repository from workspace - no configuration needed.
"""
import asyncio
import os
import sys
import traceback

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# Add the src directory to the path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.git_service import GitService
from services.llm_service import LLMService
from services.coupling_service import CouplingService
from services.legend_service import LegendService
from storage.json_store import JSONStore

# Initialize MCP Server
server = Server("historepo-ai")

# Global service instances (keyed by normalized repo path)
_services = {}


def _find_git_root(start_path: str) -> str:
    """Find git repository root by searching upward from start_path."""
    current = os.path.abspath(start_path)
    for _ in range(15):  # Increased search depth
        git_dir = os.path.join(current, '.git')
        if os.path.isdir(git_dir):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return None  # Return None if no git repo found


def _resolve_repo_path(repo_path: str) -> str:
    """
    Resolve the actual git repository path from a given path.
    
    This is called for EVERY request to ensure we use the correct repo.
    """
    if not repo_path or repo_path == "." or repo_path == "./":
        # Use current working directory
        repo_path = os.getcwd()
    
    repo_path = os.path.abspath(repo_path)
    
    # Find the git root from this path
    git_root = _find_git_root(repo_path)
    
    if git_root:
        return git_root
    
    # If not found, try the environment variable (set at startup)
    auto_repo = os.environ.get('HISTOREPO_AUTO_REPO')
    if auto_repo and os.path.isdir(os.path.join(auto_repo, '.git')):
        return auto_repo
    
    # Last resort: return the original path
    return repo_path


def get_services(repo_path: str = None):
    """
    Get or create service instances for a repository.
    
    IMPORTANT: This properly resolves the repo_path for each call,
    allowing the same MCP server to work with multiple repositories.
    """
    # Resolve the actual git repository path
    resolved_path = _resolve_repo_path(repo_path)
    
    # Normalize for caching
    cache_key = os.path.normpath(resolved_path)
    
    if cache_key not in _services:
        print(f"[Historepo.AI] Initializing services for: {resolved_path}", file=sys.stderr)
        
        git_service = None
        actual_repo_path = None
        
        # Try the resolved path
        try:
            git_service = GitService(resolved_path)
            actual_repo_path = resolved_path
        except Exception as e:
            print(f"[Historepo.AI] GitService failed for {resolved_path}: {e}", file=sys.stderr)
            # Try parent directories
            current = resolved_path
            for _ in range(5):
                parent = os.path.dirname(current)
                if parent == current:
                    break
                try:
                    git_service = GitService(parent)
                    actual_repo_path = parent
                    break
                except Exception:
                    current = parent
        
        if not git_service:
            raise ValueError(
                f"No git repository found.\n"
                f"Requested path: {repo_path}\n"
                f"Resolved to: {resolved_path}\n"
                f"Current working directory: {os.getcwd()}"
            )
        
        print(f"[Historepo.AI] Using git repo: {actual_repo_path}", file=sys.stderr)
        
        store = JSONStore()
        
        # LLM service - may fail if no API key configured
        llm_service = None
        llm_error = None
        try:
            llm_service = LLMService()
        except ValueError as e:
            llm_error = str(e)
        except Exception as e:
            llm_error = f"LLM initialization failed: {str(e)}"
        
        # Coupling service
        coupling_service = None
        try:
            coupling_service = CouplingService(git_service, store)
        except ImportError:
            pass
        
        # Legend service (requires LLM)
        legend_service = None
        legend_error = None
        if llm_service:
            try:
                legend_service = LegendService(git_service, llm_service, store)
            except Exception as e:
                legend_error = str(e)
        else:
            legend_error = llm_error
        
        _services[cache_key] = {
            "git": git_service,
            "store": store,
            "llm": llm_service,
            "coupling": coupling_service,
            "legend": legend_service,
            "repo_path": actual_repo_path,
            "llm_error": llm_error,
            "legend_error": legend_error
        }
    
    return _services[cache_key]


@server.list_tools()
async def list_tools():
    """Expose available tools to GitHub Copilot."""
    return [
        # === Original Tools ===
        Tool(
            name="get_file_history",
            description="Returns the commit history and evolution story of a specific file. Use when asking 'Why does this file exist?' or 'Who changed this?'",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file relative to repo root"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository. Required when analyzing files outside the default workspace.",
                        "default": "."
                    }
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="get_commit_intent",
            description="Analyzes a specific commit and explains the business intent behind the changes.",
            inputSchema={
                "type": "object",
                "properties": {
                    "commit_hash": {
                        "type": "string",
                        "description": "The commit SHA to analyze"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository",
                        "default": "."
                    }
                },
                "required": ["commit_hash"]
            }
        ),
        Tool(
            name="get_recent_changes",
            description="Returns a narrative summary of recent commits in the repository.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository",
                        "default": "."
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Number of recent commits to analyze",
                        "default": 10
                    }
                }
            }
        ),
        Tool(
            name="search_commits_by_author",
            description="Find all commits by a specific author.",
            inputSchema={
                "type": "object",
                "properties": {
                    "author_name": {
                        "type": "string",
                        "description": "Name or email of the commit author"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository",
                        "default": "."
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of commits to return",
                        "default": 20
                    }
                },
                "required": ["author_name"]
            }
        ),
        Tool(
            name="get_file_blame",
            description="Get line-by-line attribution for a file showing who wrote each section.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file relative to repo root"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository",
                        "default": "."
                    }
                },
                "required": ["file_path"]
            }
        ),
        
        # === Temporal Coupling Tool ===
        Tool(
            name="get_impact_analysis",
            description="Analyzes temporal coupling to identify files that frequently change together. Use when modifying a file to see what other files might need changes.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file you are modifying"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository",
                        "default": "."
                    },
                    "threshold": {
                        "type": "number",
                        "description": "Minimum coupling percentage to report (0-100)",
                        "default": 50
                    }
                },
                "required": ["file_path"]
            }
        ),
        
        # === Living Legend Tool ===
        Tool(
            name="get_living_legend",
            description="Returns an AI-generated narrative story of how a file evolved over time. Analyzes actual code diffs, not just commit messages. Shows snapshots before/after each epoch.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file relative to repo root"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository",
                        "default": "."
                    }
                },
                "required": ["file_path"]
            }
        ),
        
        # === Quick Summary Tool ===
        Tool(
            name="get_file_summary",
            description="Get a quick one-line summary of a file's history without full analysis.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the file relative to repo root"
                    },
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository",
                        "default": "."
                    }
                },
                "required": ["file_path"]
            }
        ),
        
        # === Coupling Stats Tool ===
        Tool(
            name="get_coupling_stats",
            description="Get statistics about file coupling in the repository.",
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
        ),
        
        # === Debug Tool ===
        Tool(
            name="historepo_status",
            description="Check the status of Historepo.AI services and configuration. Shows which repository is being analyzed.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_path": {
                        "type": "string",
                        "description": "Absolute path to the git repository to check",
                        "default": "."
                    }
                }
            }
        )
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict):
    """Handle tool invocations from GitHub Copilot."""
    repo_path = arguments.get("repo_path", ".")
    
    # Log the request for debugging
    print(f"[Historepo.AI] Tool: {name}, repo_path arg: {repo_path}", file=sys.stderr)
    
    try:
        services = get_services(repo_path)
        git_service = services["git"]
        
        # Log which repo we're actually using
        print(f"[Historepo.AI] Using repo: {services['repo_path']}", file=sys.stderr)
        
        # === Debug Status Tool ===
        if name == "historepo_status":
            status = "# 🔍 Historepo.AI Status\n\n"
            status += f"**Requested Path:** {repo_path}\n"
            status += f"**Resolved Repository:** {services['repo_path']}\n"
            status += f"**Branch:** {git_service.get_current_branch()}\n"
            status += f"**Server CWD:** {os.getcwd()}\n\n"
            
            # Show cached repos
            status += "## 🗂️ Cached Repositories\n\n"
            for cached_path in _services.keys():
                status += f"- `{cached_path}`\n"
            
            status += "\n## Services\n\n"
            status += f"- Git Service: ✅ Active\n"
            status += f"- Storage: ✅ {services['store'].base_path}\n"
            
            if services['llm']:
                info = services['llm'].get_provider_info()
                status += f"- LLM Service: ✅ {info['provider']} ({info['model']})\n"
            else:
                status += f"- LLM Service: ❌ {services.get('llm_error', 'Not configured')}\n"
            
            if services['coupling']:
                status += f"- Coupling Service: ✅ Active\n"
            else:
                status += f"- Coupling Service: ❌ NetworkX not installed\n"
            
            if services['legend']:
                status += f"- Legend Service: ✅ Active\n"
            else:
                status += f"- Legend Service: ❌ {services.get('legend_error', 'Requires LLM')}\n"
            
            # Show recent commits to verify repo
            status += "\n## 📜 Recent Commits (verification)\n\n"
            try:
                commits = git_service.get_commit_history(limit=3)
                for c in commits:
                    status += f"- `{c.hexsha[:8]}`: {c.message.strip()[:50]}\n"
            except Exception as e:
                status += f"- Error: {e}\n"
            
            return [TextContent(type="text", text=status)]
        
        # === Original Tools ===
        if name == "get_file_history":
            file_path = arguments["file_path"]
            commits = git_service.get_file_commits(file_path)
            
            if not commits:
                return [TextContent(
                    type="text", 
                    text=f"No commit history found for `{file_path}` in repository `{services['repo_path']}`.\n\nThe file may not exist or has no commits."
                )]
            
            narrative = f"# Evolution of `{file_path}`\n\n"
            narrative += f"**Repository:** {services['repo_path']}\n"
            narrative += f"**Total commits affecting this file:** {len(commits)}\n\n"
            
            for commit in commits[:20]:
                date_str = commit.committed_datetime.strftime('%Y-%m-%d %H:%M')
                narrative += f"### {commit.hexsha[:8]} — {date_str}\n"
                narrative += f"**Author:** {commit.author.name} <{commit.author.email}>\n"
                narrative += f"**Message:** {commit.message.strip()}\n\n"
            
            if len(commits) > 20:
                narrative += f"\n*...and {len(commits) - 20} more commits*\n"
            
            return [TextContent(type="text", text=narrative)]
        
        elif name == "get_commit_intent":
            commit_hash = arguments["commit_hash"]
            commit = git_service.repo.commit(commit_hash)
            
            try:
                diff = git_service.get_diff(f"{commit_hash}~1", commit_hash)
            except Exception:
                diff = "Initial commit - no parent to diff against"
            
            changed_files = list(commit.stats.files.keys())
            
            result = f"# Commit Analysis: `{commit_hash[:8]}`\n\n"
            result += f"**Repository:** {services['repo_path']}\n"
            result += f"**Author:** {commit.author.name} <{commit.author.email}>\n"
            result += f"**Date:** {commit.committed_datetime.strftime('%Y-%m-%d %H:%M:%S %Z')}\n"
            result += f"**Message:** {commit.message.strip()}\n\n"
            
            result += f"## Files Changed ({len(changed_files)})\n"
            for f in changed_files[:10]:
                stats = commit.stats.files[f]
                result += f"- `{f}` (+{stats['insertions']} / -{stats['deletions']})\n"
            
            if len(changed_files) > 10:
                result += f"- *...and {len(changed_files) - 10} more files*\n"
            
            result += f"\n## Diff Preview\n```diff\n{diff[:3000]}"
            if len(diff) > 3000:
                result += "\n... (truncated)"
            result += "\n```"
            
            return [TextContent(type="text", text=result)]
        
        elif name == "get_recent_changes":
            limit = arguments.get("limit", 10)
            commits = git_service.get_commit_history(limit=limit)
            
            narrative = f"# Recent Repository Activity\n\n"
            narrative += f"**Repository:** {services['repo_path']}\n"
            narrative += f"**Showing last {len(commits)} commits**\n\n"
            
            for commit in commits:
                date_str = commit.committed_datetime.strftime('%Y-%m-%d %H:%M')
                files_changed = len(commit.stats.files)
                
                narrative += f"### `{commit.hexsha[:8]}` — {date_str}\n"
                narrative += f"**Author:** {commit.author.name}\n"
                narrative += f"**Files Changed:** {files_changed}\n"
                narrative += f"**Message:** {commit.message.strip()}\n\n"
            
            return [TextContent(type="text", text=narrative)]
        
        elif name == "search_commits_by_author":
            author_name = arguments["author_name"]
            limit = arguments.get("limit", 20)
            commits = git_service.get_commits_by_author(author_name, limit=limit)
            
            if not commits:
                return [TextContent(
                    type="text", 
                    text=f"No commits found by author matching '{author_name}' in `{services['repo_path']}`"
                )]
            
            narrative = f"# Commits by `{author_name}`\n\n"
            narrative += f"**Repository:** {services['repo_path']}\n"
            narrative += f"**Found {len(commits)} commits**\n\n"
            
            for commit in commits:
                date_str = commit.committed_datetime.strftime('%Y-%m-%d %H:%M')
                narrative += f"- **{commit.hexsha[:8]}** ({date_str}): {commit.message.strip()}\n"
            
            return [TextContent(type="text", text=narrative)]
        
        elif name == "get_file_blame":
            file_path = arguments["file_path"]
            blame_info = git_service.get_file_blame(file_path)
            return [TextContent(type="text", text=blame_info)]
        
        # === Temporal Coupling Analysis ===
        elif name == "get_impact_analysis":
            coupling_service = services.get("coupling")
            if not coupling_service:
                return [TextContent(
                    type="text",
                    text="⚠️ Coupling analysis unavailable. Install networkx: `pip install networkx`"
                )]
            
            file_path = arguments["file_path"]
            threshold = arguments.get("threshold", 50) / 100
            
            await coupling_service.build_coupling_graph()
            result = await coupling_service.analyze_impact(file_path)
            
            narrative = f"# Impact Analysis for `{file_path}`\n\n"
            narrative += f"**Repository:** {services['repo_path']}\n\n"
            
            if result.coupled_files:
                narrative += "## 🔗 Temporally Coupled Files\n\n"
                for cf in result.coupled_files:
                    emoji = "🔴" if cf["coupling_strength"] >= 70 else "🟡" if cf["coupling_strength"] >= 50 else "🟢"
                    narrative += f"- {emoji} `{cf['file']}` — **{cf['coupling_strength']}%** coupling\n"
                
                if result.warning_files:
                    narrative += "\n## ⚠️ Warning: Unchecked Coupled Files\n\n"
                    for wf in result.warning_files:
                        narrative += f"- ❗ `{wf}`\n"
            else:
                narrative += "No significant temporal coupling detected.\n"
            
            return [TextContent(type="text", text=narrative)]
        
        # === Living Legend ===
        elif name == "get_living_legend":
            legend_service = services.get("legend")
            
            if not legend_service:
                error_msg = services.get("legend_error", "Unknown error")
                return [TextContent(
                    type="text",
                    text=f"⚠️ **Living Legend unavailable**\n\n"
                         f"**Repository:** {services['repo_path']}\n"
                         f"**Reason:** {error_msg}\n\n"
                         f"**To fix:**\n"
                         f"1. Get a free Groq API key at: https://console.groq.com/keys\n"
                         f"2. Add to your `.env` file:\n"
                         f"   ```\n"
                         f"   LLM_PROVIDER=groq\n"
                         f"   GROQ_API_KEY=gsk_your_key_here\n"
                         f"   ```\n"
                         f"3. Restart the MCP server\n\n"
                         f"**Alternative:** Use `get_file_history` for basic commit history."
                )]
            
            file_path = arguments["file_path"]
            
            try:
                # Log what we're analyzing
                print(f"[Historepo.AI] Generating legend for: {file_path} in {services['repo_path']}", file=sys.stderr)
                
                legend = await legend_service.get_or_create_legend(file_path)
                
                narrative = f"# 📜 Living Legend: `{file_path}`\n\n"
                narrative += f"**Repository:** {services['repo_path']}\n"
                narrative += f"*Last updated: {legend.last_updated.strftime('%Y-%m-%d %H:%M')} UTC*\n"
                narrative += f"*Total commits: {legend.total_commits}*\n"
                
                if legend.evolution_arc:
                    narrative += f"*Evolution: {legend.evolution_arc}*\n"
                if legend.complexity_trend:
                    narrative += f"*Complexity: {legend.complexity_trend}*\n"
                if legend.key_functions:
                    narrative += f"*Key functions: {', '.join(legend.key_functions[:5])}*\n"
                
                narrative += "\n---\n\n"
                narrative += legend.narrative
                
                if legend.epochs:
                    narrative += "\n\n---\n\n## 📅 Epoch Details\n\n"
                    for epoch in legend.epochs:
                        narrative += f"### {epoch.period}\n"
                        narrative += f"*{epoch.commit_count} commits | {epoch.net_lines:+d} lines*\n\n"
                        
                        if epoch.snapshot_before:
                            narrative += f"📍 **Before:** {epoch.snapshot_before}\n"
                        if epoch.snapshot_after:
                            narrative += f"📍 **After:** {epoch.snapshot_after}\n"
                        
                        narrative += f"\n{epoch.summary}\n"
                        
                        if epoch.functions_introduced:
                            narrative += f"\n**New Functions:** {', '.join(epoch.functions_introduced[:5])}\n"
                        if epoch.functions_retired:
                            narrative += f"**Removed Functions:** {', '.join(epoch.functions_retired[:5])}\n"
                        if epoch.major_changes:
                            narrative += f"**Major Changes:** {', '.join(epoch.major_changes)}\n"
                        
                        narrative += "\n"
                
                return [TextContent(type="text", text=narrative)]
                
            except Exception as e:
                return [TextContent(
                    type="text",
                    text=f"❌ Error generating Living Legend for `{file_path}`:\n\n"
                         f"**Repository:** {services['repo_path']}\n\n"
                         f"```\n{str(e)}\n\n{traceback.format_exc()}\n```"
                )]
        
        # === Quick Summary ===
        elif name == "get_file_summary":
            file_path = arguments["file_path"]
            
            legend_service = services.get("legend")
            if legend_service:
                try:
                    summary = await legend_service.get_quick_summary(file_path)
                    return [TextContent(type="text", text=summary)]
                except Exception:
                    pass
            
            # Fallback without LLM
            commits = git_service.get_file_commits(file_path, limit=10)
            if commits:
                summary = f"`{file_path}`: {len(commits)}+ commits, last by {commits[0].author.name}"
            else:
                summary = f"No history found for `{file_path}` in `{services['repo_path']}`"
            
            return [TextContent(type="text", text=summary)]
        
        # === Coupling Stats ===
        elif name == "get_coupling_stats":
            coupling_service = services.get("coupling")
            if not coupling_service:
                return [TextContent(
                    type="text",
                    text="⚠️ Coupling analysis unavailable. Install networkx: `pip install networkx`"
                )]
            
            await coupling_service.build_coupling_graph()
            stats = coupling_service.get_graph_stats()
            
            narrative = "# 📊 Repository Coupling Statistics\n\n"
            narrative += f"**Repository:** {services['repo_path']}\n\n"
            narrative += f"**Total Files Tracked:** {stats['total_files']}\n"
            narrative += f"**Coupling Relationships:** {stats['total_coupling_edges']}\n"
            narrative += f"**Average Coupling Strength:** {stats['average_coupling'] * 100:.1f}%\n\n"
            
            if stats.get("most_coupled_files"):
                narrative += "## 🔝 Most Connected Files\n\n"
                for file, degree in stats["most_coupled_files"]:
                    narrative += f"- `{file}` — {degree} connections\n"
            
            return [TextContent(type="text", text=narrative)]
        
        else:
            return [TextContent(type="text", text=f"Unknown tool: {name}")]
            
    except Exception as e:
        return [TextContent(
            type="text", 
            text=f"❌ **Error:** {str(e)}\n\n```\n{traceback.format_exc()}\n```"
        )]


async def main():
    """Run the MCP server with stdio transport."""
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream, 
            write_stream, 
            server.create_initialization_options()
        )


if __name__ == "__main__":
    asyncio.run(main())