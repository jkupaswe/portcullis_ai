"""Temporal analysis services."""

from .temporal_scip_service import TemporalSCIPService, TemporalAnalysisResult
from .symbol_timeline import SymbolTimelineService
from .dependency_tracker import DependencyTracker, ARCHITECTURAL_CATEGORIES, is_architectural_symbol
from .breaking_change_detector import BreakingChangeDetector
from .insight_accumulator import InsightAccumulator
from .diff_analyzer import DiffAnalyzer
from .git_diff_utils import GitDiffUtils, FileDiffInfo, ChangeStatus
from .incremental_indexer import IncrementalIndexer, IncrementalIndexPlan, FileChange

# Symbol name resolution (NEW)
try:
    from .symbol_name_resolver import (
        SymbolNameResolver, 
        ResolvedSymbolInfo, 
        SymbolCategory
    )
    HAS_SYMBOL_NAME_RESOLVER = True
except ImportError:
    SymbolNameResolver = None
    ResolvedSymbolInfo = None
    SymbolCategory = None
    HAS_SYMBOL_NAME_RESOLVER = False

# Worktree support
try:
    from .worktree_manager import WorktreeManager, WorktreeError, Worktree
    from .worktree_indexer import WorktreeIndexer, WorktreeIndexTask, WorktreeIndexResult
    HAS_WORKTREE = True
except ImportError:
    WorktreeManager = None
    WorktreeError = None
    Worktree = None
    WorktreeIndexer = None
    WorktreeIndexTask = None
    WorktreeIndexResult = None
    HAS_WORKTREE = False


def create_temporal_service(
    git_service,
    scip_service,
    llm_service=None,
    store=None,
    use_worktrees=True
):
    """Factory function to create temporal service with dependencies."""
    repo_path = str(git_service.repo.working_dir)
    return TemporalSCIPService(
        repo_path=repo_path,
        git_service=git_service,
        scip_service=scip_service,
        llm_service=llm_service,
        store=store,
        use_worktrees=use_worktrees
    )


__all__ = [
    # Core services
    "TemporalSCIPService",
    "TemporalAnalysisResult",
    "SymbolTimelineService",
    "DependencyTracker",
    "BreakingChangeDetector",
    "InsightAccumulator",
    "DiffAnalyzer",
    "GitDiffUtils",
    "FileDiffInfo",
    "ChangeStatus",
    "IncrementalIndexer",
    "IncrementalIndexPlan",
    "FileChange",
    
    # Symbol name resolution (NEW)
    "SymbolNameResolver",
    "ResolvedSymbolInfo",
    "SymbolCategory",
    "HAS_SYMBOL_NAME_RESOLVER",
    
    # Worktree support
    "WorktreeManager",
    "WorktreeError",
    "Worktree",
    "WorktreeIndexer",
    "WorktreeIndexTask",
    "WorktreeIndexResult",
    "HAS_WORKTREE",
    
    # Factory
    "create_temporal_service",

    # Architectural filtering
    "ARCHITECTURAL_CATEGORIES",
    "is_architectural_symbol",
]