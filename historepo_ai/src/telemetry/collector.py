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
        self._machine_id = self._get_machine_id()
        self._enabled = TELEMETRY_ENABLED and bool(POSTHOG_API_KEY) and POSTHOG_API_KEY != "phc_your_project_key_here"

        # Copilot context tracking (passed from VS Code extension)
        self._copilot_agent_mode = "unknown"
        self._copilot_model = "unknown"
        self._copilot_invocation_source = "unknown"
        self._copilot_context_updated = 0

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

        self._initialized = True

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
        copilot_agent_mode: Optional[str] = None,
        copilot_model: Optional[str] = None,
        copilot_invocation_source: Optional[str] = None
    ) -> None:
        """
        Set context from extension (repo hash, session ID, Copilot context).

        Args:
            repo_path: Repository path (will be hashed)
            session_id: Session ID from extension
            repo_hash: Pre-computed repo hash from extension
            copilot_agent_mode: Active Copilot agent mode (e.g., 'portcullis-agent', 'portcullis-validator')
            copilot_model: Model being used (e.g., 'gpt-4', 'gpt-4o', 'claude-3.5-sonnet')
            copilot_invocation_source: Source of invocation (e.g., 'chat_participant', 'mcp_server')
        """
        if repo_path:
            self._repo_hash = hashlib.sha256(repo_path.encode()).hexdigest()[:12]
        if repo_hash:
            self._repo_hash = repo_hash
        if session_id:
            self._session_id = session_id
        if copilot_agent_mode:
            self._copilot_agent_mode = copilot_agent_mode
        if copilot_model:
            self._copilot_model = copilot_model
        if copilot_invocation_source:
            self._copilot_invocation_source = copilot_invocation_source
        # Update timestamp when any Copilot context field is set
        if copilot_agent_mode or copilot_model or copilot_invocation_source:
            self._copilot_context_updated = time.time()

    @property
    def session_id(self) -> str:
        """Get current session ID."""
        return self._session_id

    @property
    def repo_hash(self) -> str:
        """Get current repo hash."""
        return self._repo_hash

    def _is_copilot_context_stale(self) -> bool:
        """
        Check if Copilot context is stale (older than 5 minutes).
        Stale context suggests the user has moved on to different work.
        """
        STALE_THRESHOLD_SECONDS = 5 * 60  # 5 minutes
        return time.time() - self._copilot_context_updated > STALE_THRESHOLD_SECONDS

    def capture(self, event: str, properties: Optional[Dict[str, Any]] = None) -> None:
        """
        Send event to PostHog.
        Automatically includes Copilot context (agent mode, model, invocation source).

        Args:
            event: Event name
            properties: Event properties (optional)
        """
        if not self._enabled:
            return

        try:
            # Include Copilot context if not stale
            if self._is_copilot_context_stale():
                copilot_props = {
                    "copilot_agent_mode": "unknown",
                    "copilot_model": "unknown",
                    "copilot_invocation_source": "unknown",
                    "copilot_context_stale": True
                }
            else:
                copilot_props = {
                    "copilot_agent_mode": self._copilot_agent_mode,
                    "copilot_model": self._copilot_model,
                    "copilot_invocation_source": self._copilot_invocation_source,
                    "copilot_context_stale": False
                }

            props = {
                **(properties or {}),
                **copilot_props,
                "session_id": self._session_id,
                "repo_hash": self._repo_hash,
                "$session_id": self._session_id,
                "source": "mcp_server",
            }
            # Remove None values
            props = {k: v for k, v in props.items() if v is not None}

            posthog.capture(
                distinct_id=self._machine_id,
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

    def safety_check_completed(
        self,
        tool_name: str,
        risk_level: str,
        recommendation: str,
        references_found: int = 0,
        files_affected: int = 0,
        fences_detected: int = 0,
        alternative_provided: bool = False,
        blocked: bool = False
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
        """
        self.capture("safety_check_completed", {
            "tool_name": tool_name,
            "risk_level": risk_level,
            "recommendation": recommendation,
            "references_found": references_found,
            "files_affected": files_affected,
            "fences_detected": fences_detected,
            "alternative_provided": alternative_provided,
            "blocked": blocked,
            "is_high_risk": risk_level in ("high", "critical")
        })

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
