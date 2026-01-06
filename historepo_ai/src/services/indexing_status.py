"""
Minimal indexing status tracker.

Single source of truth for "is the system ready for full semantic analysis?"
Used by tools to provide graceful degradation during indexing.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Optional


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
    """Get current indexing status."""
    return _current_status


def update_indexing_status(
    phase: IndexingPhase,
    progress: float = 0.0,
    message: str = ""
) -> None:
    """Update indexing status. Called by temporal_service during analysis."""
    global _current_status
    _current_status = IndexingStatus(phase, progress, message)


def mark_ready() -> None:
    """Mark indexing as complete."""
    update_indexing_status(IndexingPhase.READY, 100.0, "Ready")


def mark_indexing(progress: float, message: str = "") -> None:
    """Update progress during indexing."""
    update_indexing_status(IndexingPhase.INDEXING, progress, message)
