"""
Minimal indexing status tracker.

Single source of truth for "is the system ready for full semantic analysis?"
Used by tools to provide graceful degradation during indexing.
"""
import sys
from dataclasses import dataclass
from enum import Enum
from typing import Optional

_DEBUG = True  # Set to True for debugging indexing status issues

# Module identity for debugging multi-threading/import issues
_MODULE_IDENTITY = id(sys.modules.get(__name__))
if _DEBUG:
    print(f"[IndexingStatus] Module loaded: identity={_MODULE_IDENTITY}", file=sys.stderr)


class IndexingPhase(Enum):
    NOT_STARTED = "not_started"
    INDEXING = "indexing"
    READY = "ready"


@dataclass
class IndexingStatus:
    phase: IndexingPhase
    progress_percent: float = 0.0
    message: str = ""

    @property
    def is_ready(self) -> bool:
        return self.phase == IndexingPhase.READY


# Global status (updated by temporal_service during indexing)
_current_status = IndexingStatus(IndexingPhase.NOT_STARTED)


def get_indexing_status() -> IndexingStatus:
    """Get current indexing status.

    This function provides a unified view of indexing status by checking:
    1. The local _current_status global (set by temporal_service during analysis)
    2. Active analysis jobs in the agentic router
    3. Cached analysis state (if analysis was done in a prior session)

    The status returned will match what the VS Code extension shows.
    """
    import threading
    global _current_status

    # Fast path: already marked as ready
    if _current_status.phase == IndexingPhase.READY:
        if _DEBUG:
            thread_name = threading.current_thread().name
            print(f"[IndexingStatus] GET (ready): phase={_current_status.phase.value} (thread={thread_name}, module={_MODULE_IDENTITY})", file=sys.stderr)
        return _current_status

    # Fast path: indexing in progress (trust the phase, even if progress is 0)
    # The temporal service sets phase=INDEXING when analysis starts
    if _current_status.phase == IndexingPhase.INDEXING:
        if _DEBUG:
            print(f"[IndexingStatus] GET (indexing): phase={_current_status.phase.value}, progress={_current_status.progress_percent:.1f}%", file=sys.stderr)
        return _current_status

    # Fallback 1: Check the agentic router for active/recent analysis jobs
    try:
        from server.agentic_router import get_agentic_router
        router = get_agentic_router()
        if _DEBUG:
            print(f"[IndexingStatus] Router has {len(router._jobs)} jobs", file=sys.stderr)
            for jid, job in router._jobs.items():
                print(f"[IndexingStatus]   Job {jid}: state={job.state.value}, progress={job.progress}", file=sys.stderr)
        active_job = router.get_active_analysis_progress()
        if active_job:
            router_progress = active_job["progress"] * 100
            if _DEBUG:
                print(f"[IndexingStatus] GET (from router): progress={router_progress:.1f}%", file=sys.stderr)
            if router_progress >= 100:
                return IndexingStatus(IndexingPhase.READY, 100.0, "Complete")
            else:
                return IndexingStatus(IndexingPhase.INDEXING, router_progress, active_job.get("message", ""))
        elif _DEBUG:
            print(f"[IndexingStatus] No active job found in router", file=sys.stderr)
    except Exception as e:
        if _DEBUG:
            print(f"[IndexingStatus] Router fallback failed: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc()

    # Fallback 2: Check if cached temporal service exists
    # If a temporal service is available, treat the system as READY.
    # The service can load cached data on-demand when tools are called.
    try:
        from server.mcp_server import _services
        if _DEBUG:
            print(f"[IndexingStatus] Checking _services: {len(_services)} entries", file=sys.stderr)

        for repo_path, services in _services.items():
            temporal = services.get("temporal") if isinstance(services, dict) else None
            if temporal:
                if _DEBUG:
                    print(f"[IndexingStatus] Found cached temporal service for repo: {repo_path}", file=sys.stderr)
                # Mark as ready since temporal service exists and can load data on-demand
                try:
                    mark_ready()
                except Exception:
                    pass
                return IndexingStatus(IndexingPhase.READY, 100.0, "Ready (cached)")
            elif _DEBUG:
                print(f"[IndexingStatus]   No temporal service", file=sys.stderr)
    except Exception as e:
        if _DEBUG:
            print(f"[IndexingStatus] Cache check failed: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc()

    if _DEBUG:
        print(f"[IndexingStatus] GET (default): phase={_current_status.phase.value}, progress={_current_status.progress_percent:.1f}%", file=sys.stderr)
    return _current_status


def update_indexing_status(
    phase: IndexingPhase,
    progress: float = 0.0,
    message: str = ""
) -> None:
    """Update indexing status. Called by temporal_service during analysis."""
    import threading
    global _current_status
    old_id = id(_current_status)
    _current_status = IndexingStatus(phase, progress, message)
    new_id = id(_current_status)
    if _DEBUG:
        thread_name = threading.current_thread().name
        msg_preview = message[:30] if message else ""
        print(f"[IndexingStatus] SET: phase={phase.value}, progress={progress:.1f}%, msg={msg_preview}... (thread={thread_name}, module={_MODULE_IDENTITY})", file=sys.stderr)


def mark_ready() -> None:
    """Mark indexing as complete."""
    update_indexing_status(IndexingPhase.READY, 100.0, "Ready")


def mark_indexing(progress: float, message: str = "") -> None:
    """Update progress during indexing."""
    update_indexing_status(IndexingPhase.INDEXING, progress, message)


def mark_not_started() -> None:
    """Reset indexing status to NOT_STARTED (e.g., after clearing cache)."""
    update_indexing_status(IndexingPhase.NOT_STARTED, 0.0, "")
