"""
Historepo.AI MCP Server
Enhanced with Temporal Coupling, Living Legend, and Temporal SCIP features.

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

# Import SCIP tools with absolute imports
from server.scip_tools import get_scip_tools, handle_scip_tool
from services.scip_service import SCIPService

# Import installer tools
from server.installer_tools import get_installer_tools, handle_installer_tool

# Import temporal tools (NEW)
from server.temporal_tools import get_temporal_tools, handle_temporal_tool

# NEW: Import semantic tools
from server.semantic_tools import get_semantic_tools, handle_semantic_tool

from server.sentinel_tools import get_sentinel_tools, handle_sentinel_tool
from services.sentinel import create_sentinel_service

# NEW: Import agentic tools
from server.agentic_tools import get_agentic_tools, handle_agentic_tool
from server.agentic_router import get_agentic_router

# Initialize MCP Server
server = Server("historepo-ai")

# Global service instances (keyed by normalized repo path)
_services = {}

def _normalize_file_path(self, file_path: str) -> str:
        """
        Convert absolute file path to relative path for git commands.
        
        Git commands like `git show` expect paths relative to repo root,
        not absolute paths.
        
        Args:
            file_path: Absolute or relative file path
            
        Returns:
            Path relative to repository root
        """
        if not file_path:
            return file_path
            
        # If already relative, return as-is
        if not os.path.isabs(file_path):
            return file_path
        
        # Get repo root
        repo_root = self.git_service.repo.working_dir
        
        try:
            rel_path = os.path.relpath(file_path, repo_root)
            # Check if the relative path escapes the repo (starts with ..)
            if rel_path.startswith('..'):
                print(f"[Sentinel] Warning: Path {file_path} is outside repo {repo_root}", file=sys.stderr)
                return file_path
            return rel_path
        except ValueError:
            # On Windows, relpath can fail if paths are on different drives
            # Try manual extraction
            if file_path.startswith(repo_root):
                return file_path[len(repo_root):].lstrip(os.sep)
            print(f"[Sentinel] Warning: Could not convert to relative path: {file_path}", file=sys.stderr)
            return file_path

def _find_git_root(start_path: str) -> str:
    """Find git repository root by searching upward from start_path."""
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


def _resolve_repo_path(repo_path: str) -> str:
    """Resolve the actual git repository path from a given path."""
    if not repo_path or repo_path == "." or repo_path == "./":
        repo_path = os.getcwd()
    
    repo_path = os.path.abspath(repo_path)
    git_root = _find_git_root(repo_path)
    
    if git_root:
        return git_root
    
    auto_repo = os.environ.get('HISTOREPO_AUTO_REPO')
    if auto_repo and os.path.isdir(os.path.join(auto_repo, '.git')):
        return auto_repo
    
    return repo_path

async def _run_startup_cleanup():
    """Run garbage collection for stale worktrees on startup."""
    try:
        from services.temporal.worktree_gc import WorktreeGarbageCollector
        
        print("[Historepo.AI] Running startup cleanup for stale worktrees...", file=sys.stderr)
        
        gc = WorktreeGarbageCollector()
        stats = await gc.collect_garbage(max_age_hours=2)
        
        if stats.removed > 0:
            print(f"[Historepo.AI] Cleaned up {stats.removed} stale worktrees "
                  f"(freed {stats.bytes_freed / 1024 / 1024:.2f}MB)", file=sys.stderr)
        else:
            print("[Historepo.AI] No stale worktrees found", file=sys.stderr)
            
    except ImportError:
        print("[Historepo.AI] Worktree GC not available, skipping cleanup", file=sys.stderr)
    except Exception as e:
        print(f"[Historepo.AI] Startup cleanup error (non-fatal): {e}", file=sys.stderr)

def get_services(repo_path: str = None):
    """Get or create service instances for a repository."""
    resolved_path = _resolve_repo_path(repo_path)
    cache_key = os.path.normpath(resolved_path)
    
    if cache_key not in _services:
        print(f"[Historepo.AI] Initializing services for: {resolved_path}", file=sys.stderr)
        
        git_service = None
        actual_repo_path = None
        
        try:
            git_service = GitService(resolved_path)
            actual_repo_path = resolved_path
        except Exception as e:
            print(f"[Historepo.AI] GitService failed for {resolved_path}: {e}", file=sys.stderr)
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
            raise ValueError(f"No git repository found at {resolved_path}")
        
        print(f"[Historepo.AI] Using git repo: {actual_repo_path}", file=sys.stderr)
        
        store = JSONStore()
        
        # LLM service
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
        
        # Legend service
        legend_service = None
        legend_error = None
        if llm_service:
            try:
                legend_service = LegendService(git_service, llm_service, store)
            except Exception as e:
                legend_error = str(e)
        else:
            legend_error = llm_error
        
        # Build services dict
        services_dict = {
            "git": git_service,
            "store": store,
            "llm": llm_service,
            "coupling": coupling_service,
            "legend": legend_service,
            "repo_path": actual_repo_path,
            "llm_error": llm_error,
            "legend_error": legend_error,
            "scip": None,
            "temporal": None  # NEW: Temporal service
        }
        
        # Add SCIP service
        try:
            scip_service = SCIPService(git_service)
            services_dict["scip"] = scip_service
            print(f"[MCP] SCIP service initialized", file=sys.stderr)
        except Exception as e:
            print(f"[MCP] SCIP service not available: {e}", file=sys.stderr)
        
        # Add Temporal SCIP service (NEW)
        try:
            from services.temporal import create_temporal_service
            from storage.scip_store import SCIPStore
            
            scip_store = SCIPStore()
            temporal_service = create_temporal_service(
                repo_path=actual_repo_path,
                git_service=git_service,
                scip_service=services_dict.get("scip"),
                llm_service=llm_service,
                store=scip_store
            )
            services_dict["temporal"] = temporal_service
            print(f"[MCP] Temporal SCIP service initialized", file=sys.stderr)
        except Exception as e:
            print(f"[MCP] Temporal SCIP service not available: {e}", file=sys.stderr)
        
        # Add Sentinel service (NEW)
        try:
            from storage.sentinel_store import SentinelStore
            from services.sentinel import create_sentinel_service

            if not callable(create_sentinel_service):
                raise RuntimeError(
                    "create_sentinel_service is not callable (sentinel import likely failed earlier)"
                )

            sentinel_store = SentinelStore()
            sentinel_service = create_sentinel_service(
                git_service=git_service,
                temporal_service=services_dict.get("temporal"),
                llm_service=llm_service,
                store=sentinel_store,
            )
            services_dict["sentinel"] = sentinel_service
            print(f"[MCP] History Sentinel initialized", file=sys.stderr)
        except Exception as e:
            print(f"[MCP] History Sentinel not available: {e}", file=sys.stderr)
            services_dict["sentinel"] = None
        
        _services[cache_key] = services_dict
    
    return _services[cache_key]


@server.list_tools()
async def list_tools():
    """Expose available tools to GitHub Copilot."""
    tools = [
        # === Original Tools ===
        Tool(
            name="get_file_history",
            description="Returns the commit history and evolution story of a specific file.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Path to the file"},
                    "repo_path": {"type": "string", "description": "Repository path", "default": "."}
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="get_commit_intent",
            description="Analyzes a specific commit and explains the business intent.",
            inputSchema={
                "type": "object",
                "properties": {
                    "commit_hash": {"type": "string", "description": "The commit SHA"},
                    "repo_path": {"type": "string", "default": "."}
                },
                "required": ["commit_hash"]
            }
        ),
        Tool(
            name="get_recent_changes",
            description="Returns a narrative summary of recent commits.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string", "default": "."},
                    "limit": {"type": "integer", "default": 10}
                }
            }
        ),
        Tool(
            name="get_impact_analysis",
            description="Analyzes temporal coupling to identify files that frequently change together.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Path to the file"},
                    "repo_path": {"type": "string", "default": "."},
                    "threshold": {"type": "number", "default": 50}
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="get_living_legend",
            description="Returns an AI-generated narrative story of how a file evolved over time.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                    "repo_path": {"type": "string", "default": "."}
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="get_file_summary",
            description="Get a quick one-line summary of a file's history.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                    "repo_path": {"type": "string", "default": "."}
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="get_coupling_stats",
            description="Get statistics about file coupling in the repository.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string", "default": "."}
                }
            }
        ),
        Tool(
            name="historepo_status",
            description="Check the status of Historepo.AI services and configuration.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string", "default": "."}
                }
            }
        ),
        Tool(
            name="historepo_clear_cache",
            description="Clear all cached analysis data for this repository. Use this to force a fresh analysis.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string", "default": "."}
                }
            }
        ),
        Tool(
            name="historepo_clear_worktrees",
            description="Clean up orphaned git worktrees from previous analysis sessions. Frees disk space.",
            inputSchema={
                "type": "object",
                "properties": {
                    "max_age_hours": {"type": "integer", "default": 0, "description": "Remove worktrees older than this (0 = remove all)"},
                    "repo_path": {"type": "string", "default": "."}
                }
            }
        ),
        Tool(
            name="search_commits_by_author",
            description="Search for commits by a specific author name.",
            inputSchema={
                "type": "object",
                "properties": {
                    "author_name": {"type": "string", "description": "Name of the commit author"},
                    "repo_path": {"type": "string", "description": "Repository path", "default": "."},
                    "limit": {"type": "integer", "description": "Maximum number of commits to return", "default": 20}
                },
                "required": ["author_name"]
            }
        ),
        Tool(
            name="get_file_blame",
            description="Get blame/annotation information for a file, showing who last modified each line.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Path to the file"},
                    "repo_path": {"type": "string", "description": "Repository path", "default": "."}
                },
                "required": ["file_path"]
            }
        )
    ]
    
    # Add SCIP tools
    tools.extend(get_scip_tools())
    
    # Add installer tools
    tools.extend(get_installer_tools())
    
    # Add temporal tools
    tools.extend(get_temporal_tools())
    
    # Add semantic tools
    tools.extend(get_semantic_tools())
    
    # Add sentinel tools
    tools.extend(get_sentinel_tools())
    
    # NEW: Add agentic tools for one-click workflows
    tools.extend(get_agentic_tools())
    
    return tools


@server.call_tool()
async def call_tool(name: str, arguments: dict):
    """Handle tool invocations from GitHub Copilot."""
    
    # === Enhanced logging for repo resolution ===
    print(f"\n{'='*60}", file=sys.stderr)
    print(f"[Historepo.AI] call_tool: {name}", file=sys.stderr)
    print(f"[Historepo.AI] Arguments: {arguments}", file=sys.stderr)
    print(f"{'='*60}", file=sys.stderr)
    
    # Get repo_path from arguments
    requested_repo_path = arguments.get("repo_path")
    print(f"[Historepo.AI] Requested repo_path: {requested_repo_path}", file=sys.stderr)
    
    # === NEW: Infer repo_path from absolute file_path ===
    file_path = arguments.get("file_path") or arguments.get("path")
    if file_path and os.path.isabs(file_path):
        print(f"[Historepo.AI] Detected absolute file_path: {file_path}", file=sys.stderr)
        
        # If repo_path is not explicitly set (or is just "."), infer from file_path
        if not requested_repo_path or requested_repo_path in (".", "./"):
            inferred_repo = _find_git_root(os.path.dirname(file_path))
            if inferred_repo:
                print(f"[Historepo.AI] ✓ Inferred repo from file_path: {inferred_repo}", file=sys.stderr)
                requested_repo_path = inferred_repo
            else:
                print(f"[Historepo.AI] ✗ Could not infer git root from: {file_path}", file=sys.stderr)
    
    # Resolve the final repo path
    repo_path = requested_repo_path or "."
    print(f"[Historepo.AI] Final repo_path before resolution: {repo_path}", file=sys.stderr)
    
    try:
        services = get_services(repo_path)
        print(f"[Historepo.AI] Services initialized for: {services.get('repo_path')}", file=sys.stderr)
    except Exception as e:
        print(f"[Historepo.AI] ✗ Failed to get services: {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        raise
    
    # Check if it's a SCIP tool
    scip_tool_names = [t.name for t in get_scip_tools()]
    if name in scip_tool_names:
        services = get_services(repo_path)
        if services.get("scip") is None:
            return [TextContent(type="text", text="SCIP service not available.")]
        return await handle_scip_tool(name, arguments, services["scip"])
    
    # Check if it's an installer tool
    installer_tool_names = [t.name for t in get_installer_tools()]
    if name in installer_tool_names:
        services = get_services(repo_path)
        return await handle_installer_tool(name, arguments, services["repo_path"])
    
    # Check if it's a temporal tool (NEW)
    temporal_tool_names = [t.name for t in get_temporal_tools()]
    if name in temporal_tool_names:
        services = get_services(repo_path)
        if services.get("temporal") is None:
            return [TextContent(
                type="text",
                text="⚠️ **Temporal SCIP service not available**\n\n"
                     "This may be because:\n"
                     "1. SCIP service is not initialized\n"
                     "2. Required dependencies are missing\n\n"
                     "Run `historepo_status` to check service availability."
            )]
        return await handle_temporal_tool(name, arguments, services["temporal"])
    
    # Check if it's a semantic tool (NEW)
    semantic_tool_names = [t.name for t in get_semantic_tools()]
    if name in semantic_tool_names:
        services = get_services(repo_path)
        
        # Get SCIP index for semantic analysis
        scip_service = services.get("scip")
        scip_index = {}
        
        if scip_service:
            try:
                # Get the current commit's index
                current_commit = services["git"].repo.head.commit.hexsha
                
                # IMPORTANT: Use the correct repo_id for this repository
                repo_id = scip_service.repo_id
                actual_repo_path = services["repo_path"]
                
                print(f"[Historepo.AI] Semantic tool '{name}' for repo: {actual_repo_path}", file=sys.stderr)
                print(f"[Historepo.AI] repo_id={repo_id}, commit={current_commit[:8]}", file=sys.stderr)
                
                # Try to get cached index
                scip_index = await scip_service.store.get_index(
                    repo_id,
                    current_commit
                ) or {}
                
                # If no cached index, try to generate one
                if not scip_index or not scip_index.get("documents"):
                    print(f"[Historepo.AI] No cached index for {repo_id}, generating...", file=sys.stderr)
                    index_result = await scip_service.index_current_commit()
                    
                    # Get the first language's index that has documents
                    for lang, data in index_result.items():
                        if isinstance(data, dict) and data.get("documents"):
                            scip_index = data
                            break
                    
                    # CRITICAL: Verify the index matches the requested repository
                    if scip_index and scip_index.get("documents"):
                        docs = scip_index.get("documents", [])
                        if docs:
                            first_path = docs[0].get("relative_path", "")
                            print(f"[Historepo.AI] Index contains {len(docs)} documents, first: {first_path}", file=sys.stderr)
                            
                            # Validate that documents belong to the correct repository
                            # Check if any document path suggests wrong repo
                            wrong_repo_indicators = []
                            for doc in docs[:5]:  # Check first 5 docs
                                doc_path = doc.get("relative_path", "")
                                # If we're analyzing optimize_Ai but see historepo_ai paths, something is wrong
                                if "historepo_ai" in doc_path and "historepo_ai" not in actual_repo_path:
                                    wrong_repo_indicators.append(doc_path)
                                elif "optimize" in actual_repo_path.lower() and "historepo" in doc_path.lower():
                                    wrong_repo_indicators.append(doc_path)
                            
                            if wrong_repo_indicators:
                                print(f"[Historepo.AI] ⚠️ Index mismatch detected! Paths suggest wrong repo:", file=sys.stderr)
                                for p in wrong_repo_indicators:
                                    print(f"[Historepo.AI]   - {p}", file=sys.stderr)
                                
                                # Clear the bad index and regenerate
                                print(f"[Historepo.AI] Regenerating index for correct repo...", file=sys.stderr)
                                scip_index = {}
                                index_result = await scip_service.index_current_commit()
                                for lang, data in index_result.items():
                                    if isinstance(data, dict) and data.get("documents"):
                                        scip_index = data
                                        break
                                        
            except Exception as e:
                print(f"[Historepo.AI] Failed to get SCIP index: {e}", file=sys.stderr)
                traceback.print_exc()
            
        # Final validation before calling semantic tool
        if not scip_index or not scip_index.get("documents"):
            return [TextContent(
                type="text",
                text=f"❌ **No SCIP Index Available**\n\n"
                     f"No semantic index found for repository: `{services['repo_path']}`\n\n"
                     f"Run `index_repository` first to build the semantic index."
            )]
        
        return await handle_semantic_tool(name, arguments, scip_index, services["repo_path"])
    
    # Check if it's a sentinel tool (NEW)
    sentinel_tool_names = [t.name for t in get_sentinel_tools()]
    if name in sentinel_tool_names:
        services = get_services(repo_path)
        if services.get("sentinel") is None:
            return [TextContent(
                type="text",
                text="⚠️ **History Sentinel not available**\n\n"
                    "The sentinel service requires temporal analysis to be run first.\n\n"
                    "Run `analyze_repository_temporal` to enable sentinel features."
            )]
        return await handle_sentinel_tool(name, arguments, services["sentinel"])
    
    # NEW: Check if it's an agentic tool
    agentic_tool_names = [t.name for t in get_agentic_tools()]
    if name in agentic_tool_names:
        services = get_services(repo_path)
        return await handle_agentic_tool(name, arguments, services)
    
    # Handle original tools
    services = get_services(repo_path)
    git_service = services["git"]
    
    # === historepo_status ===
    if name == "historepo_status":
        status = "# 🔍 Historepo.AI Status\n\n"
        status += f"**Repository:** {services['repo_path']}\n"
        status += f"**Branch:** {git_service.get_current_branch()}\n\n"

        status += "## Services\n\n"
        status += f"- Git Service: ✅ Active\n"
        status += f"- Storage: ✅ {services['store'].base_path}\n"

        # LLM Service with proxy health check
        if services['llm']:
            info = services['llm'].get_provider_info()
            llm_service = services['llm']

            # Check if using proxy and verify health
            if llm_service.is_proxy_provider():
                try:
                    health = await llm_service.check_health()
                    if health.get("status") == "healthy":
                        status += f"- LLM Service: ✅ Proxy ({info['model']})\n"
                        status += f"  - Proxy URL: {info.get('proxy_url', 'N/A')}\n"
                    elif health.get("status") == "unhealthy":
                        status += f"- LLM Service: ⚠️ Proxy unhealthy (HTTP {health.get('status_code', '?')})\n"
                    else:
                        status += f"- LLM Service: ❌ Proxy unreachable\n"
                        status += f"  - Error: {health.get('error', 'Unknown')}\n"
                except Exception as e:
                    status += f"- LLM Service: ❌ Proxy check failed: {e}\n"
            else:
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

        if services.get('scip'):
            status += f"- Index Service: ✅ Active\n"
        else:
            status += f"- Index Service: ❌ Not available\n"

        # Temporal service status
        if services.get('temporal'):
            status += f"- Temporal Index Service: ✅ Active\n"
        else:
            status += f"- Temporal Index Service: ❌ Not available\n"

        return [TextContent(type="text", text=status)]

    # === historepo_clear_cache ===
    if name == "historepo_clear_cache":
        import shutil
        import hashlib
        from pathlib import Path
        from services.indexing_status import mark_not_started

        cleared = []
        not_found = []
        errors = []

        # Get repo_id (hash of repo path)
        repo_path_str = str(services['repo_path'])
        repo_id = hashlib.sha256(repo_path_str.encode()).hexdigest()[:16]
        legend_hash = hashlib.sha256(repo_path_str.encode()).hexdigest()[:12]

        # Define all possible cache locations
        home = Path.home()
        cache_locations = [
            # SCIP indices
            (home / ".historepo" / "scip_indices" / repo_id, "SCIP indices"),
            # Sentinel data
            (home / ".historepo" / "sentinel" / repo_id, "Sentinel data"),
            # Legend cache (uses 12-char hash)
            (home / ".historepo" / legend_hash, "Legend cache"),
            # Alternative: check if store has different base_path
        ]

        # Add store-specific paths if they differ from defaults
        scip_store = services.get('store')
        if scip_store and hasattr(scip_store, 'base_path'):
            store_path = Path(scip_store.base_path) / repo_id
            if store_path not in [loc[0] for loc in cache_locations]:
                cache_locations.append((store_path, "SCIP store (custom)"))

        # Try to clear each location
        for cache_path, cache_name in cache_locations:
            if cache_path.exists():
                try:
                    shutil.rmtree(cache_path)
                    cleared.append(f"{cache_name}: `{cache_path}`")
                except Exception as e:
                    errors.append(f"{cache_name}: {e}")
            else:
                not_found.append(f"{cache_name}: `{cache_path}`")

        # Reset in-memory state of temporal service
        temporal_service = services.get('temporal')
        if temporal_service:
            # Clear analysis progress state (critical for resetting to position 0)
            if hasattr(temporal_service, '_last_analysis_commit'):
                temporal_service._last_analysis_commit = None
            if hasattr(temporal_service, '_commit_order'):
                temporal_service._commit_order = []
            # Clear worktree indexer cache
            if hasattr(temporal_service, '_worktree_indexer') and temporal_service._worktree_indexer:
                if hasattr(temporal_service._worktree_indexer, '_index_cache'):
                    temporal_service._worktree_indexer._index_cache = {}
            # Clear in-memory caches
            if hasattr(temporal_service, '_symbol_timelines'):
                temporal_service._symbol_timelines = {}
            if hasattr(temporal_service, '_dependency_evolution'):
                temporal_service._dependency_evolution = []
            if hasattr(temporal_service, '_nx_dependency_graph'):
                temporal_service._nx_dependency_graph = None
            if hasattr(temporal_service, '_breaking_change_alerts'):
                temporal_service._breaking_change_alerts = []
            if hasattr(temporal_service, '_current_context'):
                temporal_service._current_context = None
            cleared.append("In-memory temporal state (including progress counters)")

        # Clear all jobs from the router (prevents stale job state)
        from server.agentic_router import get_agentic_router
        try:
            router = get_agentic_router()
            router.clear_all_jobs()
            cleared.append("Backend job history")
        except Exception as e:
            errors.append(f"Failed to clear job history: {e}")

        # Reset global indexing status
        mark_not_started()
        cleared.append("Indexing status reset")

        # Build response
        output = "# 🧹 Cache Cleared\n\n"
        output += f"**Repository:** `{repo_path_str}`\n"
        output += f"**Repo ID:** `{repo_id}`\n\n"

        if cleared:
            output += "## ✅ Cleared\n"
            for item in cleared:
                output += f"- {item}\n"
            output += "\n"

        if not_found:
            output += "## ℹ️ Not Found (already clean)\n"
            for item in not_found:
                output += f"- {item}\n"
            output += "\n"

        if errors:
            output += "## ❌ Errors\n"
            for item in errors:
                output += f"- {item}\n"
            output += "\n"

        # Summary
        disk_cleared = len([c for c in cleared if "In-memory" not in c and "status" not in c])
        if disk_cleared > 0:
            output += f"**Summary:** Cleared {disk_cleared} cache location(s) from disk.\n\n"
        elif not errors:
            output += "**Summary:** No disk cache found. Repository is already clean.\n\n"

        output += "Run **Start Analysis** to perform a fresh analysis.\n"

        return [TextContent(type="text", text=output)]

    # === historepo_clear_worktrees ===
    if name == "historepo_clear_worktrees":
        from services.temporal.worktree_gc import WorktreeGarbageCollector

        max_age_hours = arguments.get("max_age_hours", 0)
        gc = WorktreeGarbageCollector()

        # Run garbage collection
        stats = await gc.collect_garbage(max_age_hours=max_age_hours, dry_run=False)

        # Build response
        output = "# 🧹 Worktree Cleanup\n\n"

        if stats.removed > 0:
            output += f"## Cleaned Up\n"
            output += f"- **Directories removed:** {stats.removed}\n"
            output += f"- **Disk space freed:** {stats.bytes_freed / (1024 * 1024):.2f} MB\n\n"
        elif stats.found == 0:
            output += "No orphaned worktrees found. Your system is clean!\n\n"
        else:
            output += f"Found {stats.found} worktree(s) but none were removed.\n\n"

        if stats.failed > 0:
            output += f"## Errors\n"
            output += f"- **Failed to remove:** {stats.failed}\n"
            for error in stats.errors[:5]:  # Limit errors shown
                output += f"  - {error}\n"
            output += "\n"

        return [TextContent(type="text", text=output)]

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
        force_rebuild = arguments.get("force_rebuild", False)

        await coupling_service.build_coupling_graph(force_rebuild=force_rebuild)
        result = await coupling_service.analyze_impact(file_path)

        narrative = f"# Impact Analysis for `{file_path}`\n\n"
        narrative += f"**Repository:** {services['repo_path']}\n\n"

        # Show analysis metadata
        narrative += f"*Analysis based on {result.analyzed_commits} commits"
        if result.skipped_large_commits > 0:
            narrative += f" ({result.skipped_large_commits} bulk commits filtered out)"
        narrative += f"*\n\n"

        # Warn if file has insufficient history
        if result.insufficient_history:
            narrative += f"⚠️ **Note:** This file has only {result.total_commits} commit(s). "
            narrative += "Coupling metrics may not be meaningful for files with limited history.\n\n"

        if result.coupled_files:
            narrative += "## 🔗 Temporally Coupled Files\n\n"
            for cf in result.coupled_files:
                # coupling_strength is decimal (0.0-1.0), convert to percentage for display
                strength_pct = cf["coupling_strength"] * 100
                emoji = "🔴" if strength_pct >= 70 else "🟡" if strength_pct >= 50 else "🟢"
                commits_info = f" ({cf.get('neighbor_commits', '?')} commits)" if cf.get('neighbor_commits') else ""
                narrative += f"- {emoji} `{cf['file']}` — **{strength_pct:.1f}%** coupling{commits_info}\n"

            if result.warning_files:
                narrative += "\n## ⚠️ High Coupling Alert\n\n"
                narrative += "These files have **≥80% coupling** and should be reviewed when modifying the target file:\n\n"
                for wf in result.warning_files:
                    narrative += f"- ❗ `{wf}`\n"
        else:
            narrative += "No significant temporal coupling detected.\n"
            if result.insufficient_history:
                narrative += "\n*This may be because the file is new or has limited commit history.*\n"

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
        
    # except Exception as e:
    #     return [TextContent(
    #         type="text", 
    #         text=f"❌ **Error:** {str(e)}\n\n```\n{traceback.format_exc()}\n```"
    #     )]


async def main():
    """Run the MCP server with stdio transport."""
    await _run_startup_cleanup()

    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream, 
            write_stream, 
            server.create_initialization_options()
        )


if __name__ == "__main__":
    asyncio.run(main())