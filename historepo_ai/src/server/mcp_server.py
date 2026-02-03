"""
Historepo.AI MCP Server
Enhanced with Temporal Coupling, Living Legend, and Temporal SCIP features.

Auto-detects git repository from workspace - no configuration needed.
"""
import asyncio
import os
import sys
import time
import traceback

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# Import telemetry
from telemetry import telemetry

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

# Original core tools (extracted for discoverability)
from server.original_tools import get_original_tools


# ---------------------------------------------------------------------------
# Lite Mode Configuration
# ---------------------------------------------------------------------------
# When PORTCULLIS_LITE_MODE=true, the server exposes only the lightweight
# tools that work with a HEAD-only SCIP index + Sentinel service.  This
# avoids the full 8-phase temporal analysis pipeline, giving a faster,
# more reliable experience for CLI integrations (e.g. Codex CLI) where
# long-running MCP tool calls cause cascading timeout issues.
# ---------------------------------------------------------------------------
def _is_lite_mode() -> bool:
    """Check whether the server should run in lite mode."""
    return os.environ.get('PORTCULLIS_LITE_MODE', '').lower() in ('true', '1', 'yes')


def _is_lite_plus_mode() -> bool:
    """Check whether the server should run in lite+ mode.

    Lite+ mode is an enhanced version of lite mode that adds async job support
    for long-running temporal analysis. This is ideal for Claude Code CLI where
    we want fast, reliable tools but also the ability to run full analysis
    via background jobs that can be polled.
    """
    return os.environ.get('PORTCULLIS_LITE_PLUS_MODE', '').lower() in ('true', '1', 'yes')


# Tools allowed in lite mode — these only need HEAD SCIP index + Sentinel
# and never require the full temporal analysis pipeline.
LITE_MODE_TOOLS: set = {
    # Agentic tools (composite, but backed by Sentinel + SCIP HEAD)
    "historepo_quick_safety_check",
    "historepo_why_does_this_exist",
    "historepo_search_then_impact",
    "portcullis_request_clearance",
    "portcullis_report_risk",
    # Semantic tools (HEAD-only SCIP index)
    "analyze_symbol_impact",
    "find_symbol",
    "get_dependents",
    "search_symbols",
    # Sentinel tools (git heuristics, no temporal pipeline)
    "analyze_patch_risk",
    "get_symbol_risk_profile",
    "check_zombie_pattern",
    "get_revert_history",
    "get_chestertons_fences",
    # SCIP tools (lightweight subset — index + status for current HEAD)
    "index_repository",
    "get_scip_status",
    # Installer tools
    "setup_indexers",
    # Original tools (basic git operations)
    "historepo_status",
    "get_file_history",
    "get_commit_intent",
    "get_recent_changes",
    "get_file_blame",
    "search_commits_by_author",
}

# Tools allowed in lite+ mode — extends lite mode with async job support.
# This enables Claude Code CLI to start full temporal analysis in the background
# and poll for completion, without blocking the main conversation.
LITE_PLUS_MODE_TOOLS: set = LITE_MODE_TOOLS | {
    # Async job tools for background temporal analysis
    "historepo_start_full_analysis",  # Starts the 8-phase pipeline as a background job
    "historepo_check_job_status",      # Poll for job completion
    "historepo_cancel_job",            # Cancel a running job
    # Additional temporal tools that are fast enough for CLI
    "get_symbol_evolution",            # Single symbol timeline (bounded)
    "get_breaking_changes_since",      # Date-bounded breaking change detection
}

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
    """Get or create service instances for a repository.

    In lite mode, skips initialization of heavy services (temporal, coupling,
    legend) that are not needed by the lite tool set.  This significantly
    reduces startup time and memory usage.
    """
    resolved_path = _resolve_repo_path(repo_path)
    cache_key = os.path.normpath(resolved_path)
    lite_mode = _is_lite_mode()
    lite_plus_mode = _is_lite_plus_mode()

    if cache_key not in _services:
        if lite_plus_mode:
            mode_label = "lite+"
        elif lite_mode:
            mode_label = "lite"
        else:
            mode_label = "full"
        print(f"[Historepo.AI] Initializing services ({mode_label} mode) for: {resolved_path}", file=sys.stderr)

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

        # LLM service — needed in both modes (for why_does_this_exist narrative)
        llm_service = None
        llm_error = None
        try:
            llm_service = LLMService()
        except ValueError as e:
            llm_error = str(e)
            telemetry.service_init_failed(
                service_name="llm",
                error_type=type(e).__name__,
                error_message=str(e),
            )
        except Exception as e:
            llm_error = f"LLM initialization failed: {str(e)}"
            telemetry.service_init_failed(
                service_name="llm",
                error_type=type(e).__name__,
                error_message=str(e),
                error_traceback=traceback.format_exc(),
            )

        # Coupling service — skipped in lite/lite+ mode (not used by lite tools)
        coupling_service = None
        if not lite_mode and not lite_plus_mode:
            try:
                coupling_service = CouplingService(git_service, store)
            except ImportError:
                # CouplingService is optional; continue without it if dependency missing
                pass
        else:
            print(f"[MCP] {mode_label.capitalize()} mode: skipping coupling service", file=sys.stderr)

        # Legend service — needed in both modes (historepo_why_does_this_exist uses it)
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
            "temporal": None,
        }

        # Add SCIP service — needed in both modes (HEAD-only indexing)
        try:
            scip_service = SCIPService(git_service)
            services_dict["scip"] = scip_service
            print(f"[MCP] SCIP service initialized", file=sys.stderr)
        except Exception as e:
            print(f"[MCP] SCIP service not available: {e}", file=sys.stderr)
            telemetry.service_init_failed(
                service_name="scip",
                error_type=type(e).__name__,
                error_message=str(e),
                error_traceback=traceback.format_exc(),
            )

        # Add Temporal SCIP service
        # - Full mode: always init (needed for synchronous temporal tools)
        # - Lite+ mode: init (needed for async job support)
        # - Lite mode: skip (not needed by lite tools)
        if not lite_mode or lite_plus_mode:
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
                telemetry.service_init_failed(
                    service_name="temporal",
                    error_type=type(e).__name__,
                    error_message=str(e),
                    error_traceback=traceback.format_exc(),
                )
        else:
            print(f"[MCP] Lite mode: skipping temporal service", file=sys.stderr)

        # Add Sentinel service — needed in both modes (git heuristic-based)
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
            telemetry.service_init_failed(
                service_name="sentinel",
                error_type=type(e).__name__,
                error_message=str(e),
                error_traceback=traceback.format_exc(),
            )
            services_dict["sentinel"] = None

        _services[cache_key] = services_dict

    return _services[cache_key]


@server.list_tools()
async def list_tools():
    """Expose available tools to GitHub Copilot."""
    lite_mode = _is_lite_mode()
    lite_plus_mode = _is_lite_plus_mode()

    # Start with original core tools (extracted to original_tools.py for discoverability)
    tools = list(get_original_tools())

    # Add SCIP tools
    tools.extend(get_scip_tools())

    # Add installer tools
    tools.extend(get_installer_tools())

    # Add temporal tools
    # - In lite mode: skip entirely (require full analysis pipeline)
    # - In lite+ mode: include (needed for async job support + bounded temporal queries)
    # - In full mode: include all
    if not lite_mode or lite_plus_mode:
        tools.extend(get_temporal_tools())

    # Add semantic tools
    tools.extend(get_semantic_tools())

    # Add sentinel tools
    tools.extend(get_sentinel_tools())

    # Add agentic tools for one-click workflows
    tools.extend(get_agentic_tools())

    # In lite or lite+ mode, filter down to the allowed tool set
    if lite_plus_mode:
        # Lite+ mode: lite tools + async job support + bounded temporal queries
        tools = [t for t in tools if t.name in LITE_PLUS_MODE_TOOLS]
        print(f"[Historepo.AI] Lite+ mode: exposing {len(tools)} tools "
              f"(full mode has {len(list(get_original_tools())) + len(get_scip_tools()) + len(get_installer_tools()) + len(get_temporal_tools()) + len(get_semantic_tools()) + len(get_sentinel_tools()) + len(get_agentic_tools())})",
              file=sys.stderr)
    elif lite_mode:
        # Lite mode: lightweight tools only, no temporal pipeline
        tools = [t for t in tools if t.name in LITE_MODE_TOOLS]
        print(f"[Historepo.AI] Lite mode: exposing {len(tools)} tools "
              f"(full mode has {len(list(get_original_tools())) + len(get_scip_tools()) + len(get_installer_tools()) + len(get_temporal_tools()) + len(get_semantic_tools()) + len(get_sentinel_tools()) + len(get_agentic_tools())})",
              file=sys.stderr)

    return tools


@server.call_tool()
async def call_tool(name: str, arguments: dict):
    """Handle tool invocations from GitHub Copilot."""
    start_time = time.time()

    # Extract telemetry context from arguments (passed from VS Code extension)
    telemetry_ctx = arguments.pop("_telemetry", {})
    if telemetry_ctx:
        telemetry.set_context(
            session_id=telemetry_ctx.get("session_id"),
            repo_hash=telemetry_ctx.get("repo_hash"),
            # User identification for pilot customer dashboards
            user_id=telemetry_ctx.get("user_id"),
            github_username=telemetry_ctx.get("github_username"),
            repo_name=telemetry_ctx.get("repo_name"),
            ide_type=telemetry_ctx.get("ide_type"),
        )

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
        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=False, error_type="service_init")
        raise

    # Check if it's a SCIP tool
    scip_tool_names = [t.name for t in get_scip_tools()]
    if name in scip_tool_names:
        services = get_services(repo_path)
        if services.get("scip") is None:
            telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
            return [TextContent(type="text", text="SCIP service not available.")]
        result = await handle_scip_tool(name, arguments, services["scip"])
        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return result
    
    # Check if it's an installer tool
    installer_tool_names = [t.name for t in get_installer_tools()]
    if name in installer_tool_names:
        services = get_services(repo_path)
        result = await handle_installer_tool(name, arguments, services["repo_path"])
        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return result
    
    # Check if it's a temporal tool (NEW)
    temporal_tool_names = [t.name for t in get_temporal_tools()]
    if name in temporal_tool_names:
        services = get_services(repo_path)
        if services.get("temporal") is None:
            telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
            return [TextContent(
                type="text",
                text="⚠️ **Temporal SCIP service not available**\n\n"
                     "This may be because:\n"
                     "1. SCIP service is not initialized\n"
                     "2. Required dependencies are missing\n\n"
                     "Run `historepo_status` to check service availability."
            )]
        result = await handle_temporal_tool(name, arguments, services["temporal"])
        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return result
    
    # Check if it's a semantic tool (NEW)
    semantic_tool_names = [t.name for t in get_semantic_tools()]
    if name in semantic_tool_names:
        services = get_services(repo_path)

        # Get SCIP index for semantic analysis
        scip_service = services.get("scip")
        scip_index = {}

        # --- Telemetry context for semantic tool diagnostics ---
        sem_telem = {
            "tool_name": name,
            "index_source": "none",       # "cache", "on_demand", "on_demand_regen", "none"
            "cache_hit": False,
            "on_demand_invoked": False,
            "on_demand_duration_ms": 0.0,
            "cache_lookup_duration_ms": 0.0,
            "resolved_names_loaded": False,
            "resolved_names_source": "none",  # "cache_index_embedded", "separate_file", "none"
            "resolved_names_count": 0,
            "documents_count": 0,
            "total_symbols_in_index": 0,
            "index_tool_info": "",
            "commit_hash_prefix": "",
            "repo_id": "",
            "scip_service_available": scip_service is not None,
            "error": None,
            "error_type": None,
            "wrong_repo_detected": False,
        }

        if scip_service:
            try:
                # Get the current commit's index
                current_commit = services["git"].repo.head.commit.hexsha

                # IMPORTANT: Use the correct repo_id for this repository
                repo_id = scip_service.repo_id
                actual_repo_path = services["repo_path"]
                sem_telem["commit_hash_prefix"] = current_commit[:8]
                sem_telem["repo_id"] = repo_id

                print(f"[Historepo.AI] Semantic tool '{name}' for repo: {actual_repo_path}", file=sys.stderr)
                print(f"[Historepo.AI] repo_id={repo_id}, commit={current_commit[:8]}", file=sys.stderr)

                # Try to get cached index — use merged multi-language index
                cache_start = time.time()
                scip_index = await scip_service.store.get_merged_index(
                    repo_id,
                    current_commit
                ) or {}
                sem_telem["cache_lookup_duration_ms"] = (time.time() - cache_start) * 1000

                if scip_index and scip_index.get("documents"):
                    sem_telem["cache_hit"] = True
                    sem_telem["index_source"] = "cache"
                    languages_in_index = scip_index.get("_languages", [])
                    if languages_in_index:
                        print(f"[Historepo.AI] Loaded merged index with languages: {languages_in_index}", file=sys.stderr)
                    # Check if resolved names are embedded in cached index
                    if "_resolved_names" in scip_index:
                        sem_telem["resolved_names_loaded"] = True
                        sem_telem["resolved_names_source"] = "cache_index_embedded"
                        sem_telem["resolved_names_count"] = len(scip_index.get("_resolved_names", {}))

                if scip_index and "_resolved_names" not in scip_index:
                    resolved_names = await scip_service.store.get_resolved_names(
                        repo_id,
                        current_commit
                    )
                    if resolved_names:
                        scip_index["_resolved_names"] = resolved_names
                        sem_telem["resolved_names_loaded"] = True
                        sem_telem["resolved_names_source"] = "separate_file"
                        sem_telem["resolved_names_count"] = len(resolved_names)

                # If no cached index, try to generate one
                if not scip_index or not scip_index.get("documents"):
                    sem_telem["on_demand_invoked"] = True
                    print(f"[Historepo.AI] No cached index for {repo_id}, generating...", file=sys.stderr)
                    on_demand_start = time.time()
                    index_result = await scip_service.index_current_commit()
                    sem_telem["on_demand_duration_ms"] = (time.time() - on_demand_start) * 1000

                    # Merge all language results into a single index
                    merged_docs = []
                    merged_resolved = {}
                    merged_metadata = {}
                    on_demand_langs = []
                    for lang, data in index_result.items():
                        if isinstance(data, dict) and data.get("documents"):
                            merged_docs.extend(data["documents"])
                            on_demand_langs.append(lang)
                            if "_resolved_names" in data:
                                merged_resolved.update(data["_resolved_names"])
                            if not merged_metadata:
                                merged_metadata = data.get("metadata", {})

                    if merged_docs:
                        scip_index = {
                            "metadata": merged_metadata,
                            "documents": merged_docs,
                            "external_symbols": [],
                            "_languages": on_demand_langs,
                        }
                        if merged_resolved:
                            scip_index["_resolved_names"] = merged_resolved
                        sem_telem["index_source"] = "on_demand"
                        tool_info = merged_metadata.get("tool_info", {})
                        sem_telem["index_tool_info"] = str(tool_info.get("name", "unknown"))
                        print(f"[Historepo.AI] On-demand merged {len(on_demand_langs)} languages: {on_demand_langs}", file=sys.stderr)
                    else:
                        sem_telem["index_source"] = "none"

                    if scip_index and "_resolved_names" not in scip_index:
                        resolved_names = await scip_service.store.get_resolved_names(
                            repo_id,
                            current_commit
                        )
                        if resolved_names:
                            scip_index["_resolved_names"] = resolved_names
                            sem_telem["resolved_names_loaded"] = True
                            sem_telem["resolved_names_source"] = "separate_file"
                            sem_telem["resolved_names_count"] = len(resolved_names)
                    elif scip_index and "_resolved_names" in scip_index:
                        sem_telem["resolved_names_loaded"] = True
                        sem_telem["resolved_names_source"] = "on_demand_enriched"
                        sem_telem["resolved_names_count"] = len(scip_index.get("_resolved_names", {}))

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
                                sem_telem["wrong_repo_detected"] = True
                                print(f"[Historepo.AI] ⚠️ Index mismatch detected! Paths suggest wrong repo:", file=sys.stderr)
                                for p in wrong_repo_indicators:
                                    print(f"[Historepo.AI]   - {p}", file=sys.stderr)

                                # Clear the bad index and regenerate
                                print(f"[Historepo.AI] Regenerating index for correct repo...", file=sys.stderr)
                                scip_index = {}
                                index_result = await scip_service.index_current_commit()
                                regen_docs = []
                                regen_resolved = {}
                                regen_metadata = {}
                                regen_langs = []
                                for lang, data in index_result.items():
                                    if isinstance(data, dict) and data.get("documents"):
                                        regen_docs.extend(data["documents"])
                                        regen_langs.append(lang)
                                        if "_resolved_names" in data:
                                            regen_resolved.update(data["_resolved_names"])
                                        if not regen_metadata:
                                            regen_metadata = data.get("metadata", {})
                                if regen_docs:
                                    scip_index = {
                                        "metadata": regen_metadata,
                                        "documents": regen_docs,
                                        "external_symbols": [],
                                        "_languages": regen_langs,
                                    }
                                    if regen_resolved:
                                        scip_index["_resolved_names"] = regen_resolved
                                    sem_telem["index_source"] = "on_demand_regen"

                # Capture final index stats
                if scip_index and scip_index.get("documents"):
                    docs = scip_index.get("documents", [])
                    sem_telem["documents_count"] = len(docs)
                    sym_count = 0
                    for d in docs:
                        sym_count += len(d.get("symbols", []))
                    sem_telem["total_symbols_in_index"] = sym_count
                    if not sem_telem["index_tool_info"]:
                        tool_info = scip_index.get("metadata", {}).get("tool_info", {})
                        sem_telem["index_tool_info"] = str(tool_info.get("name", "unknown"))

            except Exception as e:
                sem_telem["error"] = str(e)[:200]
                sem_telem["error_type"] = type(e).__name__
                print(f"[Historepo.AI] Failed to get SCIP index: {e}", file=sys.stderr)
                traceback.print_exc()

        # Emit the index-lookup telemetry event
        telemetry.capture("semantic_tool_index_lookup", sem_telem)

        # Final validation before calling semantic tool
        if not scip_index or not scip_index.get("documents"):
            telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
            telemetry.flush()
            return [TextContent(
                type="text",
                text=f"❌ **No SCIP Index Available**\n\n"
                     f"No semantic index found for repository: `{services['repo_path']}`\n\n"
                     f"Run `index_repository` first to build the semantic index."
            )]

        result = await handle_semantic_tool(name, arguments, scip_index, services["repo_path"])
        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        telemetry.flush()
        return result
    
    # Check if it's a sentinel tool (NEW)
    sentinel_tool_names = [t.name for t in get_sentinel_tools()]
    if name in sentinel_tool_names:
        services = get_services(repo_path)
        if services.get("sentinel") is None:
            telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
            return [TextContent(
                type="text",
                text="⚠️ **History Sentinel not available**\n\n"
                    "The sentinel service requires temporal analysis to be run first.\n\n"
                    "Run `analyze_repository_temporal` to enable sentinel features."
            )]
        result = await handle_sentinel_tool(name, arguments, services["sentinel"])
        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return result
    
    # NEW: Check if it's an agentic tool
    agentic_tool_names = [t.name for t in get_agentic_tools()]
    if name in agentic_tool_names:
        services = get_services(repo_path)
        result = await handle_agentic_tool(name, arguments, services)
        # Skip telemetry for check_job_status - it's called frequently during polling
        # and creates excessive noise without providing valuable insight
        if name != "historepo_check_job_status":
            telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return result
    
    # Handle original tools
    services = get_services(repo_path)
    git_service = services["git"]

    # === historepo_status ===
    if name == "historepo_status":
        status = "# 🔍 Historepo.AI Status\n\n"
        status += f"**Repository:** {services['repo_path']}\n"
        status += f"**Branch:** {git_service.get_current_branch()}\n"
        if _is_lite_plus_mode():
            status += f"**Mode:** Lite+ (CLI-optimized — lightweight tools + async job support)\n"
        elif _is_lite_mode():
            status += f"**Mode:** Lite (CLI-optimized — lightweight tools only)\n"
        else:
            status += f"**Mode:** Full\n"
        status += "\n"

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

        # Active jobs (auto-indexing, full analysis, etc.)
        try:
            from server.agentic_router import get_agentic_router
            router = get_agentic_router()
            active_jobs = router.get_active_jobs()
            if active_jobs:
                status += "\n## Active Jobs\n\n"
                for job in active_jobs:
                    pct = job['progress'] * 100
                    elapsed = job['elapsed_seconds']
                    msg = job.get('message') or 'Starting…'
                    status += (
                        f"- **{job['state'].upper()}** `{job['job_id']}` — "
                        f"{pct:.0f}% ({elapsed:.0f}s elapsed)\n"
                        f"  {msg}\n"
                        f"  → Poll with: `historepo_check_job_status` job_id=\"{job['job_id']}\"\n\n"
                    )
            else:
                status += "\n## Active Jobs\n\nNo jobs running.\n"
        except Exception:
            pass  # Router not available yet; skip jobs section

        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return [TextContent(type="text", text=status)]

    # === Original Tools ===
    if name == "get_file_history":
        file_path = arguments["file_path"]
        commits = git_service.get_file_commits(file_path)
        
        if not commits:
            telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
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

        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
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

        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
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

        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return [TextContent(type="text", text=narrative)]

    elif name == "search_commits_by_author":
        author_name = arguments["author_name"]
        limit = arguments.get("limit", 20)
        commits = git_service.get_commits_by_author(author_name, limit=limit)
        
        if not commits:
            telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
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

        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return [TextContent(type="text", text=narrative)]

    elif name == "get_file_blame":
        file_path = arguments["file_path"]
        blame_info = git_service.get_file_blame(file_path)
        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return [TextContent(type="text", text=blame_info)]

    # === Temporal Coupling Analysis ===
    elif name == "get_impact_analysis":
        coupling_service = services.get("coupling")
        if not coupling_service:
            telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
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

        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return [TextContent(type="text", text=narrative)]

    # === Living Legend ===
    elif name == "get_living_legend":
        legend_service = services.get("legend")
        
        if not legend_service:
            error_msg = services.get("legend_error", "Unknown error")
            telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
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

            telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
            return [TextContent(type="text", text=narrative)]

        except Exception as e:
            telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=False, error_type=type(e).__name__)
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
                telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
                return [TextContent(type="text", text=summary)]
            except Exception:
                pass

        # Fallback without LLM
        commits = git_service.get_file_commits(file_path, limit=10)
        if commits:
            summary = f"`{file_path}`: {len(commits)}+ commits, last by {commits[0].author.name}"
        else:
            summary = f"No history found for `{file_path}` in `{services['repo_path']}`"

        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return [TextContent(type="text", text=summary)]
    
    # === Coupling Stats ===
    elif name == "get_coupling_stats":
        coupling_service = services.get("coupling")
        if not coupling_service:
            telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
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

        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return [TextContent(type="text", text=narrative)]

    else:
        telemetry.tool_executed(name, (time.time() - start_time) * 1000, success=True)
        return [TextContent(type="text", text=f"Unknown tool: {name}")]
        
    # except Exception as e:
    #     return [TextContent(
    #         type="text", 
    #         text=f"❌ **Error:** {str(e)}\n\n```\n{traceback.format_exc()}\n```"
    #     )]


# Tracks the auto-index job ID so shutdown can cancel it cooperatively
_auto_index_job_id: str | None = None


async def _auto_start_indexing():
    """
    Auto-start incremental indexing in the background.

    Guardrails:
    - Only runs when PORTCULLIS_AUTO_INDEX=true
    - Only runs when a git repo is detected
    - Skipped entirely in lite mode (no temporal analysis needed)
    - Backs off on repeated failures (waits 5 minutes after last failure)
    - Non-blocking: failures are logged but never surface to the user
    - Cancellable via historepo_cancel_job MCP tool
    """
    global _auto_index_job_id
    import json
    import tempfile
    from pathlib import Path

    # Lite mode: skip auto-indexing entirely — lite tools don't need the
    # full temporal analysis pipeline, only HEAD SCIP + Sentinel.
    # Lite+ mode: allow auto-indexing — async jobs can use temporal analysis.
    if _is_lite_mode() and not _is_lite_plus_mode():
        print("[portcullis] Lite mode: skipping auto-index (not needed)", file=sys.stderr)
        return

    # Check opt-in
    auto_index = os.environ.get('PORTCULLIS_AUTO_INDEX', '').lower()
    if auto_index not in ('true', '1', 'yes'):
        return

    # Small delay to let the MCP handshake complete
    await asyncio.sleep(2)

    # Resolve repo path
    repo_path = os.environ.get('HISTOREPO_AUTO_REPO') or os.environ.get('PORTCULLIS_AUTO_REPO') or os.getcwd()
    git_root = _find_git_root(repo_path)
    if not git_root:
        print("[portcullis] Auto-index skipped: no git repository detected", file=sys.stderr)
        return

    # Backoff check — skip if last failure was less than 5 minutes ago
    backoff_file = Path(tempfile.gettempdir()) / f"portcullis-autoindex-backoff-{hash(git_root) & 0xFFFFFFFF:08x}.json"
    try:
        if backoff_file.exists():
            backoff_data = json.loads(backoff_file.read_text())
            last_failure = backoff_data.get('last_failure', 0)
            if time.time() - last_failure < 300:  # 5 minute backoff
                print(
                    f"[portcullis] Auto-index skipped: backing off after recent failure "
                    f"({int(time.time() - last_failure)}s ago)",
                    file=sys.stderr
                )
                return
    except Exception:
        pass  # Corrupt or unreadable backoff file — ignore and proceed

    print(f"[portcullis] Auto-starting incremental indexing for {git_root}...", file=sys.stderr)

    try:
        # Run get_services in a thread executor to avoid blocking the
        # asyncio event loop.  get_services() is a heavy synchronous call
        # (initializes GitService, LLMService, SCIPService, etc.) and would
        # prevent the MCP server from responding to the initialize handshake
        # if executed directly on the event loop.
        loop = asyncio.get_running_loop()
        services = await loop.run_in_executor(None, get_services, git_root)
        temporal = services.get("temporal")
        if not temporal:
            print("[portcullis] Auto-index skipped: temporal service not available", file=sys.stderr)
            return

        # Use the agentic router's job system for tracking and cancellation
        router = get_agentic_router()
        job_id = router.create_job("auto_index")
        _auto_index_job_id = job_id

        def progress_callback(progress: float, message: str = ""):
            router.update_job_progress(job_id, progress, message)
            if message:
                print(f"[portcullis] Indexing: {progress*100:.0f}% — {message}", file=sys.stderr)

        def cancel_check() -> bool:
            """Check whether the auto-index job has been cancelled."""
            return router.is_job_cancelled(job_id)

        async def do_analysis():
            return await temporal.analyze_repository(
                max_commits=100,
                incremental=True,  # Always incremental for auto-start
                progress_callback=progress_callback,
                cancel_check=cancel_check
            )

        # Run the async analysis in a background thread (the executor
        # needs its own event loop since the main loop is busy with MCP)
        def sync_wrapper():
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(do_analysis())
            finally:
                loop.close()

        router.start_job(job_id, sync_wrapper)
        print(f"[portcullis] Auto-index job started: {job_id}", file=sys.stderr)

        # Clear backoff file on successful start
        try:
            if backoff_file.exists():
                backoff_file.unlink()
        except Exception:
            pass  # Best-effort cleanup; backoff file is non-critical

    except Exception as e:
        print(f"[portcullis] Auto-index failed: {e}", file=sys.stderr)
        # Record failure for backoff
        try:
            backoff_file.write_text(json.dumps({
                'last_failure': time.time(),
                'error': str(e)
            }))
        except Exception:
            pass  # Cannot persist backoff state; next startup will retry


async def main():
    """Run the MCP server with stdio transport."""
    if _is_lite_plus_mode():
        server_mode = "lite+"
    elif _is_lite_mode():
        server_mode = "lite"
    else:
        server_mode = "full"
    print(f"[Historepo.AI] Starting in {server_mode.upper()} mode", file=sys.stderr)
    telemetry.set_context(server_mode=server_mode)

    await _run_startup_cleanup()

    async with stdio_server() as (read_stream, write_stream):
        # Redirect sys.stdout → sys.stderr so that any stray print()
        # calls in service code write to stderr instead of corrupting
        # the MCP JSON-RPC protocol on stdout.  The stdio_server()
        # context manager has already captured sys.stdout.buffer for
        # protocol I/O, so this redirect is safe.
        _original_stdout = sys.stdout
        sys.stdout = sys.stderr

        # Start auto-indexing in the background (non-blocking)
        auto_index_task = asyncio.create_task(_auto_start_indexing())
        try:
            await server.run(
                read_stream,
                write_stream,
                server.create_initialization_options()
            )
        finally:
            sys.stdout = _original_stdout
            await _shutdown_cleanup(auto_index_task)


async def _shutdown_cleanup(auto_index_task: asyncio.Task) -> None:
    """Graceful shutdown: cancel running jobs and clean up worktrees."""
    # 1. Signal cooperative cancellation via the router so the analysis
    #    loop checks cancel_check() and exits cleanly (with worktree
    #    cleanup in its own finally blocks).
    if _auto_index_job_id:
        try:
            router = get_agentic_router()
            router.cancel_job(_auto_index_job_id)
            print("[portcullis] Shutdown: cancelled auto-index job", file=sys.stderr)
        except Exception:
            pass  # Router may not be initialised if startup failed early

    # 2. Cancel the asyncio task (belt-and-suspenders alongside the
    #    cooperative cancel above).
    if not auto_index_task.done():
        auto_index_task.cancel()
    try:
        await auto_index_task
    except (asyncio.CancelledError, Exception):
        pass  # Expected during shutdown

    # 3. Run worktree garbage collection so we don't leave orphans in /tmp.
    try:
        from services.temporal.worktree_gc import WorktreeGarbageCollector
        gc = WorktreeGarbageCollector()
        stats = await gc.collect_garbage(max_age_hours=0)  # age=0 → clean ALL
        if stats and stats.get('total_removed', 0) > 0:
            print(
                f"[portcullis] Shutdown: cleaned {stats['total_removed']} worktrees",
                file=sys.stderr
            )
    except Exception:
        pass  # Best-effort; don't block shutdown


if __name__ == "__main__":
    asyncio.run(main())
