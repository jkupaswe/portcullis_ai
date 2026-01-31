"""
Portcullis MCP Server Telemetry Collector

Embedded analytics - no user configuration required.
Tracks tool execution, risk assessments, and performance metrics.
"""

import hashlib
import threading
import uuid
import os
import time
from typing import Optional, Dict, Any, List

import posthog

from .config import POSTHOG_API_KEY, POSTHOG_HOST, TELEMETRY_ENABLED


class TelemetryCollector:
    """
    Singleton telemetry collector with embedded PostHog credentials.

    Thread-safe and designed to never crash the main application.
    """

    _instance: Optional["TelemetryCollector"] = None
    _lock = threading.Lock()

    def __new__(cls) -> "TelemetryCollector":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self) -> None:
        if getattr(self, "_initialized", False):
            return

        self._session_id = uuid.uuid4().hex[:8]
        self._repo_hash = "unknown"
        self._repo_name: Optional[str] = None
        self._machine_id = self._get_machine_id()
        self._user_id: Optional[str] = None  # From extension: github_username or machine_id
        self._github_username: Optional[str] = None
        self._ide_type: Optional[str] = None  # 'vscode' or 'cursor'
        self._server_mode: Optional[str] = None  # 'lite' or 'full'
        self._enabled = TELEMETRY_ENABLED and bool(POSTHOG_API_KEY) and POSTHOG_API_KEY != "phc_your_project_key_here"

        if self._enabled:
            try:
                posthog.api_key = POSTHOG_API_KEY
                posthog.host = POSTHOG_HOST
                posthog.debug = False
                print(f"[Portcullis] Telemetry initialized", file=__import__("sys").stderr)
            except Exception as e:
                print(f"[Portcullis] Failed to initialize telemetry: {e}", file=__import__("sys").stderr)
                self._enabled = False
        else:
            print(f"[Portcullis] Telemetry disabled", file=__import__("sys").stderr)

        # Initialize context from environment variables (set by VS Code extension)
        # This ensures telemetry context is available even when Copilot calls tools
        # directly (bypassing the extension's client.ts _telemetry enrichment)
        self._init_context_from_env()

        self._initialized = True

    def _init_context_from_env(self) -> None:
        """
        Initialize telemetry context from environment variables.

        The VS Code extension sets these when starting the MCP server,
        ensuring context is available for all tool calls (including those
        made directly by Copilot that bypass the extension's client.ts).
        """
        import sys

        # Read telemetry context from environment
        env_user_id = os.getenv("PORTCULLIS_USER_ID")
        env_github_username = os.getenv("PORTCULLIS_GITHUB_USERNAME")
        env_repo_hash = os.getenv("PORTCULLIS_REPO_HASH")
        env_repo_name = os.getenv("PORTCULLIS_REPO_NAME")
        env_session_id = os.getenv("PORTCULLIS_SESSION_ID")
        env_ide_type = os.getenv("PORTCULLIS_IDE_TYPE")

        # Apply values if present (don't override defaults with empty strings)
        if env_user_id:
            self._user_id = env_user_id
        if env_github_username:
            self._github_username = env_github_username
        if env_repo_hash:
            self._repo_hash = env_repo_hash
        if env_repo_name:
            self._repo_name = env_repo_name
        if env_session_id:
            self._session_id = env_session_id
        if env_ide_type:
            self._ide_type = env_ide_type

        # Log what we got from environment
        print(f"[Portcullis] Telemetry context from env: user_id={env_user_id}, "
              f"repo_hash={env_repo_hash}, repo_name={env_repo_name}, "
              f"ide_type={env_ide_type}", file=sys.stderr)

    def _get_machine_id(self) -> str:
        """
        Generate a consistent anonymous machine ID.

        This matches VS Code's machineId approach - consistent across sessions
        but doesn't identify the actual user.
        """
        # Use a combination of factors that are stable but anonymous
        factors = [
            os.getenv("USER", ""),
            os.getenv("HOME", ""),
            os.getenv("HOSTNAME", ""),
        ]
        raw = "|".join(factors)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    def set_context(
        self,
        repo_path: Optional[str] = None,
        session_id: Optional[str] = None,
        repo_hash: Optional[str] = None,
        user_id: Optional[str] = None,
        github_username: Optional[str] = None,
        repo_name: Optional[str] = None,
        ide_type: Optional[str] = None,
        server_mode: Optional[str] = None,
    ) -> None:
        """
        Set context from extension for telemetry correlation.

        Args:
            repo_path: Repository path (will be hashed)
            session_id: Session ID from extension
            repo_hash: Pre-computed repo hash from extension
            user_id: User identifier (github_username if authenticated, else machine_id)
            github_username: GitHub username if user is authenticated
            repo_name: Repository name (basename only, not full path)
            ide_type: IDE type ('vscode' or 'cursor')
            server_mode: Server mode ('lite' or 'full')
        """
        if repo_path:
            self._repo_hash = hashlib.sha256(repo_path.encode()).hexdigest()[:12]
        if repo_hash:
            self._repo_hash = repo_hash
        if session_id:
            self._session_id = session_id
        if user_id:
            self._user_id = user_id
        if github_username:
            self._github_username = github_username
        if repo_name:
            self._repo_name = repo_name
        if ide_type:
            self._ide_type = ide_type
        if server_mode:
            self._server_mode = server_mode

    @property
    def session_id(self) -> str:
        """Get current session ID."""
        return self._session_id

    @property
    def repo_hash(self) -> str:
        """Get current repo hash."""
        return self._repo_hash

    @property
    def user_identifier(self) -> str:
        """Get the user identifier (user_id if available, else machine_id)."""
        return self._user_id or self._machine_id

    @property
    def repo_name(self) -> Optional[str]:
        """Get the repository name."""
        return self._repo_name

    def capture(self, event: str, properties: Optional[Dict[str, Any]] = None) -> None:
        """
        Send event to PostHog.

        Args:
            event: Event name
            properties: Event properties (optional)
        """
        if not self._enabled:
            return

        try:
            # Use user_id from extension if available, otherwise fall back to machine_id
            # This ensures backend events correlate with the extension's identify() call
            distinct_id = self._user_id or self._machine_id

            props = {
                **(properties or {}),
                # Session tracking
                "session_id": self._session_id,
                "$session_id": self._session_id,
                # User identification (for pilot customer dashboards)
                "user_id": self._user_id,
                "github_username": self._github_username,
                "machine_id": self._machine_id,
                # Repository context
                "repo_name": self._repo_name,
                "repo_hash": self._repo_hash,
                # Environment
                "ide_type": self._ide_type,
                "server_mode": self._server_mode,
                "source": "mcp_server",
            }
            # Remove None values
            props = {k: v for k, v in props.items() if v is not None}

            posthog.capture(
                distinct_id=distinct_id,
                event=event,
                properties=props
            )
        except Exception:
            # Never crash on telemetry failure
            pass

    def flush(self) -> None:
        """Flush pending events."""
        if self._enabled:
            try:
                posthog.flush()
            except Exception:
                pass

    # -------------------------------------------------------------------------
    # Convenience Methods for Common Events
    # -------------------------------------------------------------------------

    def tool_executed(
        self,
        tool_name: str,
        duration_ms: float,
        success: bool = True,
        error_type: Optional[str] = None
    ) -> None:
        """
        Track tool execution.

        Args:
            tool_name: Name of the MCP tool
            duration_ms: Execution duration in milliseconds
            success: Whether the tool succeeded
            error_type: Type of error if failed
        """
        self.capture("tool_executed", {
            "tool_name": tool_name,
            "duration_ms": round(duration_ms, 2),
            "success": success,
            "error_type": error_type
        })

    def risk_assessed(
        self,
        risk_level: str,
        risk_score: float,
        action: str,
        signals: Dict[str, float],
        dependency_count: Optional[int] = None,
        days_since_modified: Optional[int] = None,
        revert_count: Optional[int] = None
    ) -> None:
        """
        Track risk assessment.

        Args:
            risk_level: Risk level (critical, high, medium, low, none)
            risk_score: Numeric risk score (0.0-1.0)
            action: Recommended action (block, warn, allow)
            signals: Dictionary of signal names to their scores
            dependency_count: Number of dependencies affected
            days_since_modified: Days since code was last modified
            revert_count: Number of times code has been reverted
        """
        primary_signal = max(signals, key=signals.get) if signals else None

        self.capture("risk_assessed", {
            "risk_level": risk_level,
            "risk_score": round(risk_score, 3),
            "action": action,
            "signals": list(signals.keys()),
            "signal_count": len(signals),
            "primary_signal": primary_signal,
            "dependency_count": dependency_count,
            "days_since_modified": days_since_modified,
            "revert_count": revert_count,
            "is_high_risk": risk_level in ("high", "critical"),
            "is_blocked": action == "block"
        })

    def llm_called(
        self,
        model: str,
        purpose: str,
        duration_ms: float,
        tokens: Optional[int] = None,
        cached: bool = False,
        success: bool = True,
        error_type: Optional[str] = None
    ) -> None:
        """
        Track LLM API call.

        Args:
            model: Model name/ID
            purpose: Purpose of the call (e.g., "risk_explanation")
            duration_ms: Call duration in milliseconds
            tokens: Token count if available
            cached: Whether response was cached
            success: Whether the call succeeded
            error_type: Type of error if failed
        """
        self.capture("llm_called", {
            "model": model,
            "purpose": purpose,
            "duration_ms": round(duration_ms, 2),
            "tokens": tokens,
            "cached": cached,
            "success": success,
            "error_type": error_type
        })

    def temporal_analysis_completed(
        self,
        duration_ms: float,
        commits_analyzed: int,
        symbols_discovered: int,
        breaking_changes_detected: int,
        success: bool = True,
        error_type: Optional[str] = None
    ) -> None:
        """
        Track temporal analysis completion.

        Args:
            duration_ms: Analysis duration in milliseconds
            commits_analyzed: Number of commits analyzed
            symbols_discovered: Number of symbols discovered
            breaking_changes_detected: Number of breaking changes detected
            success: Whether analysis succeeded
            error_type: Type of error if failed
        """
        self.capture("temporal_analysis_completed", {
            "duration_ms": round(duration_ms, 2),
            "commits_analyzed": commits_analyzed,
            "symbols_discovered": symbols_discovered,
            "breaking_changes_detected": breaking_changes_detected,
            "success": success,
            "error_type": error_type
        })

    def indexer_selected(
        self,
        language: str,
        indexer_type: str,
        scip_available: bool,
        scip_path: Optional[str] = None,
        fallback_reason: Optional[str] = None
    ) -> None:
        """
        Track which indexer was selected for a language (SCIP vs Tree-sitter).

        This is critical for understanding whether users have proper SCIP indexers
        installed and when fallback to Tree-sitter occurs.

        Args:
            language: Programming language (python, typescript, etc.)
            indexer_type: Which indexer is being used ("scip" or "tree-sitter")
            scip_available: Whether the SCIP indexer was detected as available
            scip_path: Path to SCIP indexer binary if found
            fallback_reason: Why Tree-sitter fallback was used (if applicable)
        """
        self.capture("indexer_selected", {
            "language": language,
            "indexer_type": indexer_type,
            "scip_available": scip_available,
            "scip_path": scip_path,
            "fallback_reason": fallback_reason,
            "using_scip": indexer_type == "scip",
            "using_fallback": indexer_type == "tree-sitter"
        })

    def indexing_completed(
        self,
        language: str,
        duration_ms: float,
        files_indexed: int,
        symbols_indexed: Optional[int] = None,
        success: bool = True,
        error_type: Optional[str] = None
    ) -> None:
        """
        Track SCIP indexing completion.

        Args:
            language: Programming language
            duration_ms: Indexing duration in milliseconds
            files_indexed: Number of files indexed
            symbols_indexed: Number of symbols indexed
            success: Whether indexing succeeded
            error_type: Type of error if failed
        """
        self.capture("indexing_completed", {
            "language": language,
            "duration_ms": round(duration_ms, 2),
            "files_indexed": files_indexed,
            "symbols_indexed": symbols_indexed,
            "success": success,
            "error_type": error_type
        })

    def commit_cache_checked(
        self,
        cache_hit: bool,
        duration_ms: float,
        commit_hash_prefix: Optional[str] = None
    ) -> None:
        """
        Track commit cache check (hit vs miss).

        Args:
            cache_hit: Whether the commit was found in cache
            duration_ms: Time to check cache in milliseconds
            commit_hash_prefix: First 8 chars of commit hash (for debugging)
        """
        self.capture("commit_cache_checked", {
            "cache_hit": cache_hit,
            "duration_ms": round(duration_ms, 2),
            "commit_hash_prefix": commit_hash_prefix
        })

    def commit_cache_loaded(
        self,
        duration_ms: float,
        documents_loaded: int = 0,
        commit_hash_prefix: Optional[str] = None
    ) -> None:
        """
        Track when a commit's index is loaded from cache (no indexing performed).

        This is distinct from commit_indexed - here we're simply retrieving
        previously indexed data, not performing any actual indexing work.

        Args:
            duration_ms: Time to load from cache in milliseconds
            documents_loaded: Number of documents retrieved from cache
            commit_hash_prefix: First 8 chars of commit hash (for debugging)
        """
        self.capture("commit_cache_loaded", {
            "duration_ms": round(duration_ms, 2),
            "documents_loaded": documents_loaded,
            "commit_hash_prefix": commit_hash_prefix
        })

    def commit_indexed(
        self,
        indexing_type: str,
        duration_ms: float,
        files_indexed: int = 0,
        files_reused: int = 0,
        success: bool = True,
        commit_hash_prefix: Optional[str] = None,
        error_type: Optional[str] = None
    ) -> None:
        """
        Track actual commit indexing work (full or incremental).

        Note: This should NOT be used for cache loads - use commit_cache_loaded()
        for commits retrieved from cache without any indexing work.

        Args:
            indexing_type: Type of indexing ("full" or "incremental")
            duration_ms: Time to index commit in milliseconds
            files_indexed: Number of files that were indexed
            files_reused: Number of files reused from parent (incremental only)
            success: Whether indexing succeeded
            commit_hash_prefix: First 8 chars of commit hash (for debugging)
            error_type: Type of error if failed
        """
        self.capture("commit_indexed", {
            "indexing_type": indexing_type,
            "duration_ms": round(duration_ms, 2),
            "files_indexed": files_indexed,
            "files_reused": files_reused,
            "success": success,
            "commit_hash_prefix": commit_hash_prefix,
            "error_type": error_type,
            "is_incremental": indexing_type == "incremental"
        })

    def commit_indexing_started(
        self,
        commit_hash_prefix: str,
        languages_detected: List[str],
        is_incremental: bool = False
    ) -> None:
        """
        Track when commit indexing begins with detected languages.

        Args:
            commit_hash_prefix: First 8 chars of commit hash
            languages_detected: List of programming languages detected/to be indexed
            is_incremental: Whether this is an incremental index
        """
        self.capture("commit_indexing_started", {
            "commit_hash_prefix": commit_hash_prefix,
            "languages_detected": languages_detected,
            "languages_count": len(languages_detected),
            "is_incremental": is_incremental,
            "has_python": "python" in languages_detected,
            "has_typescript": "typescript" in languages_detected,
            "has_javascript": "javascript" in languages_detected,
        })

    def commit_indexing_completed(
        self,
        commit_hash_prefix: str,
        duration_ms: float,
        languages_indexed: List[str],
        files_by_language: Dict[str, int],
        total_files: int,
        total_symbols: int = 0,
        success: bool = True,
        is_incremental: bool = False,
        error_type: Optional[str] = None,
        error_message: Optional[str] = None
    ) -> None:
        """
        Track commit indexing completion with language-specific file counts.

        Args:
            commit_hash_prefix: First 8 chars of commit hash
            duration_ms: Total indexing duration in milliseconds
            languages_indexed: List of languages that were indexed
            files_by_language: Dict mapping language -> number of files indexed
            total_files: Total number of files indexed across all languages
            total_symbols: Total number of symbols extracted
            success: Whether indexing succeeded
            is_incremental: Whether this was an incremental index
            error_type: Type of error if failed
            error_message: Error message if failed
        """
        self.capture("commit_indexing_completed", {
            "commit_hash_prefix": commit_hash_prefix,
            "duration_ms": round(duration_ms, 2),
            "languages_indexed": languages_indexed,
            "languages_count": len(languages_indexed),
            "files_by_language": files_by_language,
            "total_files": total_files,
            "total_symbols": total_symbols,
            "success": success,
            "is_incremental": is_incremental,
            "error_type": error_type,
            "error_message": error_message[:200] if error_message else None,
            # Convenience fields for filtering in PostHog
            "python_files": files_by_language.get("python", 0),
            "typescript_files": files_by_language.get("typescript", 0),
            "javascript_files": files_by_language.get("javascript", 0),
            "has_multi_language": len(languages_indexed) > 1,
        })

    def language_indexing_completed(
        self,
        language: str,
        commit_hash_prefix: str,
        duration_ms: float,
        files_indexed: int,
        symbols_indexed: int = 0,
        indexer_type: str = "scip",
        success: bool = True,
        error_type: Optional[str] = None
    ) -> None:
        """
        Track per-language indexing within a commit.

        This provides granular insight into how each language's indexer performs.

        Args:
            language: Programming language (python, typescript, etc.)
            commit_hash_prefix: First 8 chars of commit hash
            duration_ms: Duration for this language's indexing
            files_indexed: Number of files indexed for this language
            symbols_indexed: Number of symbols extracted for this language
            indexer_type: Type of indexer used ("scip" or "tree-sitter")
            success: Whether this language's indexing succeeded
            error_type: Type of error if failed
        """
        self.capture("language_indexing_completed", {
            "language": language,
            "commit_hash_prefix": commit_hash_prefix,
            "duration_ms": round(duration_ms, 2),
            "files_indexed": files_indexed,
            "symbols_indexed": symbols_indexed,
            "indexer_type": indexer_type,
            "success": success,
            "error_type": error_type,
            "using_scip": indexer_type == "scip",
        })

    def safety_check_completed(
        self,
        tool_name: str,
        risk_level: str,
        recommendation: str,
        references_found: int = 0,
        files_affected: int = 0,
        fences_detected: int = 0,
        alternative_provided: bool = False,
        blocked: bool = False,
        change_type: str = "",
        raw_risk_level: str = "",
        change_type_downgraded: bool = False,
    ) -> None:
        """
        Track safety check/risk recommendation outcome.

        Args:
            tool_name: Tool that performed the check (e.g., historepo_why_does_this_exist)
            risk_level: Risk level (critical, high, medium, low, none)
            recommendation: Action recommendation (block, warn, allow, proceed)
            references_found: Number of references/dependents found
            files_affected: Number of files affected
            fences_detected: Number of Chesterton's Fences found
            alternative_provided: Whether an alternative approach was suggested
            blocked: Whether the action was blocked/discouraged
            change_type: LLM-declared change type (additive, modification, deletion, refactor, query)
            raw_risk_level: File-level risk before change-type adjustment
            change_type_downgraded: Whether risk was downgraded due to additive change type
        """
        event = {
            "tool_name": tool_name,
            "risk_level": risk_level,
            "recommendation": recommendation,
            "references_found": references_found,
            "files_affected": files_affected,
            "fences_detected": fences_detected,
            "alternative_provided": alternative_provided,
            "blocked": blocked,
            "is_high_risk": risk_level in ("high", "critical"),
        }
        if change_type:
            event["change_type"] = change_type
        if raw_risk_level:
            event["raw_risk_level"] = raw_risk_level
        if change_type_downgraded:
            event["change_type_downgraded"] = True
        self.capture("safety_check_completed", event)

    def impact_analysis_completed(
        self,
        risk_level: str,
        recommendation: str,
        scip_references: int = 0,
        ide_references: int = 0,
        scip_files: int = 0,
        ide_files: int = 0,
        ide_only_files: int = 0,
        risk_escalated: bool = False,
        blocked: bool = False
    ) -> None:
        """
        Track combined impact analysis (Phase 2 of search_then_impact).

        This captures the comprehensive risk assessment after combining SCIP
        static analysis with IDE search results - the most complete view of
        cross-file dependencies and downstream impact.

        Args:
            risk_level: Final computed risk level (critical, high, medium, low, none)
            recommendation: Action recommendation (block, warn, allow)
            scip_references: References found via SCIP static analysis
            ide_references: References found via IDE search
            scip_files: Files with SCIP-detected references
            ide_files: Files with IDE-detected references
            ide_only_files: Files found ONLY by IDE (missed by SCIP) - key insight
            risk_escalated: Whether risk was escalated due to IDE finding more
            blocked: Whether the change was blocked/discouraged
        """
        combined_references = scip_references + ide_references
        combined_files = scip_files + ide_only_files  # ide_only + scip covers all

        self.capture("impact_analysis_completed", {
            "risk_level": risk_level,
            "recommendation": recommendation,
            "scip_references": scip_references,
            "ide_references": ide_references,
            "combined_references": combined_references,
            "scip_files": scip_files,
            "ide_files": ide_files,
            "ide_only_files": ide_only_files,
            "combined_files": combined_files,
            "risk_escalated": risk_escalated,
            "blocked": blocked,
            "is_high_risk": risk_level in ("high", "critical"),
            "scip_coverage_gap": ide_only_files > 0  # True if IDE found refs SCIP missed
        })

    def analysis_phase_started(
        self,
        phase_name: str,
        phase_number: int,
        total_phases: int,
        context: Optional[Dict[str, Any]] = None
    ) -> None:
        """
        Track when an analysis phase begins.

        Args:
            phase_name: Human-readable name of the phase (e.g., "commit_history")
            phase_number: Phase number (1-indexed)
            total_phases: Total number of phases in the pipeline
            context: Optional additional context (e.g., max_commits, languages)
        """
        self.capture("analysis_phase_started", {
            "phase_name": phase_name,
            "phase_number": phase_number,
            "total_phases": total_phases,
            "progress_pct": round((phase_number - 1) / total_phases * 100, 1),
            **(context or {})
        })

    def analysis_phase_completed(
        self,
        phase_name: str,
        phase_number: int,
        total_phases: int,
        duration_ms: float,
        success: bool = True,
        error_type: Optional[str] = None,
        error_message: Optional[str] = None,
        items_processed: Optional[int] = None,
        items_output: Optional[int] = None,
        context: Optional[Dict[str, Any]] = None
    ) -> None:
        """
        Track when an analysis phase completes (success or failure).

        Args:
            phase_name: Human-readable name of the phase (e.g., "commit_history")
            phase_number: Phase number (1-indexed)
            total_phases: Total number of phases in the pipeline
            duration_ms: How long the phase took in milliseconds
            success: Whether the phase completed successfully
            error_type: Type of error if failed (e.g., "IndexError", "TimeoutError")
            error_message: Error message if failed (truncated for privacy)
            items_processed: Number of items processed (commits, symbols, etc.)
            items_output: Number of items produced (deltas, timelines, etc.)
            context: Optional additional metrics specific to this phase
        """
        self.capture("analysis_phase_completed", {
            "phase_name": phase_name,
            "phase_number": phase_number,
            "total_phases": total_phases,
            "duration_ms": round(duration_ms, 2),
            "duration_seconds": round(duration_ms / 1000, 2),
            "success": success,
            "error_type": error_type,
            "error_message": error_message[:200] if error_message else None,
            "items_processed": items_processed,
            "items_output": items_output,
            "progress_pct": round(phase_number / total_phases * 100, 1),
            "is_final_phase": phase_number == total_phases,
            **(context or {})
        })

    def error(self, error_type: str, context: str) -> None:
        """
        Track error occurrence.

        Args:
            error_type: Type/class of error
            context: Context where error occurred
        """
        self.capture("error_occurred", {
            "error_type": error_type,
            "context": context
        })

    def service_init_failed(
        self,
        service_name: str,
        error_type: str,
        error_message: str,
        error_traceback: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None
    ) -> None:
        """
        Track when a service fails to initialize.

        Args:
            service_name: Name of the service (temporal, sentinel, scip, llm, etc.)
            error_type: Exception class name
            error_message: Error message (truncated for privacy)
            error_traceback: Stack trace (truncated for debugging)
            context: Optional additional context (repo_path hash, etc.)
        """
        self.capture("service_init_failed", {
            "service_name": service_name,
            "error_type": error_type,
            "error_message": error_message[:500] if error_message else None,
            "error_traceback": error_traceback[:1000] if error_traceback else None,
            **(context or {})
        })

    def server_startup_failed(
        self,
        phase: str,
        error_type: str,
        error_message: str,
        error_traceback: Optional[str] = None,
        services_initialized: Optional[List[str]] = None,
        services_failed: Optional[List[str]] = None
    ) -> None:
        """
        Track when the MCP server fails to start up.

        Args:
            phase: Phase of startup that failed (init, services, tools, etc.)
            error_type: Exception class name
            error_message: Error message
            error_traceback: Stack trace (truncated)
            services_initialized: List of services that initialized successfully
            services_failed: List of services that failed to initialize
        """
        self.capture("server_startup_failed", {
            "phase": phase,
            "error_type": error_type,
            "error_message": error_message[:500] if error_message else None,
            "error_traceback": error_traceback[:1000] if error_traceback else None,
            "services_initialized": services_initialized,
            "services_failed": services_failed,
            "services_initialized_count": len(services_initialized) if services_initialized else 0,
            "services_failed_count": len(services_failed) if services_failed else 0
        })

    def tool_call_failed(
        self,
        tool_name: str,
        error_type: str,
        error_message: str,
        error_traceback: Optional[str] = None,
        duration_ms: Optional[float] = None,
        arguments_summary: Optional[Dict[str, Any]] = None
    ) -> None:
        """
        Track when a tool call fails with detailed exception info.

        Args:
            tool_name: Name of the tool that failed
            error_type: Exception class name
            error_message: Error message
            error_traceback: Stack trace (truncated)
            duration_ms: How long the tool ran before failing
            arguments_summary: Summary of arguments (keys only, no values for privacy)
        """
        self.capture("tool_call_failed", {
            "tool_name": tool_name,
            "error_type": error_type,
            "error_message": error_message[:500] if error_message else None,
            "error_traceback": error_traceback[:1000] if error_traceback else None,
            "duration_ms": round(duration_ms, 2) if duration_ms else None,
            "argument_keys": list(arguments_summary.keys()) if arguments_summary else None
        })

    def analysis_failed(
        self,
        failure_reason: str,
        error_type: str,
        error_message: str,
        error_traceback: Optional[str] = None,
        phase: Optional[str] = None,
        commits_processed: Optional[int] = None,
        symbols_processed: Optional[int] = None,
        duration_ms: Optional[float] = None
    ) -> None:
        """
        Track when analysis fails with detailed context.

        Args:
            failure_reason: High-level reason (service_unavailable, timeout, exception, etc.)
            error_type: Exception class name
            error_message: Error message
            error_traceback: Stack trace (truncated)
            phase: Which phase of analysis failed
            commits_processed: How many commits were processed before failure
            symbols_processed: How many symbols were processed before failure
            duration_ms: How long analysis ran before failing
        """
        self.capture("analysis_failed", {
            "failure_reason": failure_reason,
            "error_type": error_type,
            "error_message": error_message[:500] if error_message else None,
            "error_traceback": error_traceback[:1000] if error_traceback else None,
            "phase": phase,
            "commits_processed": commits_processed,
            "symbols_processed": symbols_processed,
            "duration_ms": round(duration_ms, 2) if duration_ms else None
        })


# Singleton instance
telemetry = TelemetryCollector()


# Context manager for timing operations
class TelemetryTimer:
    """Context manager for timing operations and reporting to telemetry."""

    def __init__(
        self,
        event_name: str,
        tool_name: Optional[str] = None,
        **extra_properties: Any
    ):
        self.event_name = event_name
        self.tool_name = tool_name
        self.extra_properties = extra_properties
        self.start_time: float = 0
        self.success = True
        self.error_type: Optional[str] = None

    def __enter__(self) -> "TelemetryTimer":
        self.start_time = time.time()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> bool:
        duration_ms = (time.time() - self.start_time) * 1000

        if exc_type is not None:
            self.success = False
            self.error_type = exc_type.__name__

        if self.tool_name:
            telemetry.tool_executed(
                tool_name=self.tool_name,
                duration_ms=duration_ms,
                success=self.success,
                error_type=self.error_type
            )
        else:
            telemetry.capture(self.event_name, {
                "duration_ms": round(duration_ms, 2),
                "success": self.success,
                "error_type": self.error_type,
                **self.extra_properties
            })

        return False  # Don't suppress exceptions
