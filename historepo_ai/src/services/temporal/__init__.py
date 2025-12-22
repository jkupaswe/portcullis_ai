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
    HAS_WORKTREE_SUPPORT = True
except ImportError:
    WorktreeManager = None
    WorktreeError = None
    Worktree = None
    WorktreeIndexer = None
    WorktreeIndexTask = None
    WorktreeIndexResult = None
    HAS_WORKTREE_SUPPORT = False

# Worktree Garbage Collector (NEW)
try:
    from .worktree_gc import (
        WorktreeGarbageCollector,
        CleanupStats,
        cleanup_stale_worktrees
    )
    HAS_WORKTREE_GC = True
except ImportError:
    WorktreeGarbageCollector = None
    CleanupStats = None
    cleanup_stale_worktrees = None
    HAS_WORKTREE_GC = False

# Cross-file pattern generator
try:
    from .cross_file_pattern_generator import (
        CrossFilePatternGenerator,
        get_pattern_generator,
    )
    HAS_CROSS_FILE_PATTERNS = True
except ImportError:
    HAS_CROSS_FILE_PATTERNS = False
    CrossFilePatternGenerator = None
    get_pattern_generator = None

# SCIP confidence assessment
try:
    from .scip_confidence import (
        assess_scip_confidence,
        calculate_preliminary_risk,
        build_reassessment_guidance,
    )
    HAS_SCIP_CONFIDENCE = True
except ImportError:
    HAS_SCIP_CONFIDENCE = False
    assess_scip_confidence = None
    calculate_preliminary_risk = None
    build_reassessment_guidance = None


def create_temporal_service(
    repo_path: str,
    git_service,
    scip_service,
    llm_service=None,
    store=None,
    use_worktrees: bool = True
) -> TemporalSCIPService:
    """Factory function to create TemporalSCIPService."""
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
    "create_temporal_service",
    
    # Symbol name resolution
    "SymbolNameResolver",
    "ResolvedSymbolInfo",
    "SymbolCategory",
    "HAS_SYMBOL_NAME_RESOLVER",
    
    # Architectural filtering
    "ARCHITECTURAL_CATEGORIES",
    "is_architectural_symbol",
    
    # Worktree support
    "WorktreeManager",
    "WorktreeError",
    "Worktree",
    "WorktreeIndexer",
    "WorktreeIndexTask",
    "WorktreeIndexResult",
    "HAS_WORKTREE_SUPPORT",
    
    # Worktree GC (NEW)
    "WorktreeGarbageCollector",
    "CleanupStats",
    "cleanup_stale_worktrees",
    "HAS_WORKTREE_GC",
    
    # Cross-file patterns
    "CrossFilePatternGenerator",
    "get_pattern_generator",
    "HAS_CROSS_FILE_PATTERNS",
    
    # SCIP confidence
    "assess_scip_confidence",
    "calculate_preliminary_risk", 
    "build_reassessment_guidance",
    "HAS_SCIP_CONFIDENCE",
]