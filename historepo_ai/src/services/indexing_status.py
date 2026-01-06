"""
Minimal indexing status tracker.

Single source of truth for "is the system ready for full semantic analysis?"
Used by tools to provide graceful degradation during indexing.
"""
import sys
from dataclasses import dataclass
from enum import Enum
from typing import Optional

_DEBUG = False  # Set to True for debugging indexing status issues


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

    Falls back to checking the agentic router for active analysis jobs
    if the local status shows no progress. This handles cases where
    the status module's global wasn't updated (e.g., threading edge cases).
    """
    global _current_status

    # If we have a valid status with progress, return it
    if _current_status.phase == IndexingPhase.READY:
        if _DEBUG:
            print(f"[IndexingStatus] GET (ready): phase={_current_status.phase.value}", file=sys.stderr)
        return _current_status

    if _current_status.phase == IndexingPhase.INDEXING and _current_status.progress_percent > 0:
        if _DEBUG:
            print(f"[IndexingStatus] GET (indexing): phase={_current_status.phase.value}, progress={_current_status.progress_percent:.1f}%", file=sys.stderr)
        return _current_status

    # Fallback: Check the agentic router for active analysis jobs
    try:
        from server.agentic_router import get_agentic_router
        router = get_agentic_router()
        active_job = router.get_active_analysis_progress()
        if active_job:
            # Sync the status from the router
            router_progress = active_job["progress"] * 100  # Convert 0-1 to 0-100
            if _DEBUG:
                print(f"[IndexingStatus] GET (from router): progress={router_progress:.1f}%", file=sys.stderr)
            # Return a synthetic status based on router's job progress
            if router_progress >= 100:
                return IndexingStatus(IndexingPhase.READY, 100.0, "Complete")
            else:
                return IndexingStatus(IndexingPhase.INDEXING, router_progress, active_job.get("message", ""))
    except Exception as e:
        if _DEBUG:
            print(f"[IndexingStatus] Router fallback failed: {e}", file=sys.stderr)

    if _DEBUG:
        print(f"[IndexingStatus] GET (default): phase={_current_status.phase.value}, progress={_current_status.progress_percent:.1f}%", file=sys.stderr)
    return _current_status


def update_indexing_status(
    phase: IndexingPhase,
    progress: float = 0.0,
    message: str = ""
) -> None:
    """Update indexing status. Called by temporal_service during analysis."""
    global _current_status
    if _DEBUG:
        print(f"[IndexingStatus] SET: phase={phase.value}, progress={progress:.1f}%, msg={message[:30]}...", file=sys.stderr)
    _current_status = IndexingStatus(phase, progress, message)


def mark_ready() -> None:
    """Mark indexing as complete."""
    update_indexing_status(IndexingPhase.READY, 100.0, "Ready")


def mark_indexing(progress: float, message: str = "") -> None:
    """Update progress during indexing."""
    update_indexing_status(IndexingPhase.INDEXING, progress, message)
