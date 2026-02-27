"""
Temporal SCIP Service - Orchestrates temporal code intelligence.

FULL PARALLEL INDEXING APPROACH:
- Index ALL commits with full SCIP semantic analysis
- Run multiple indexers concurrently for performance
- Build complete 3D understanding: code structure × time × intent
- Track symbol evolution with full semantic context at each point
- Detect breaking changes with complete dependency information
"""

import os
import re
import sys
import time
import asyncio
import hashlib
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Any, Tuple, Set, Callable
import traceback
from dataclasses import dataclass, asdict, field
from collections import defaultdict

from models.temporal_schemas import (
    SymbolSnapshot, SymbolChange, SymbolTimeline,
    DependencyEdge, BreakingChangeAlert,
    TemporalInsight, TemporalContext, ChangeType, BreakingChangeRisk
)
from services.git_service import GitService
from services.scip_service import SCIPService
from services.llm_service import LLMService
from storage.scip_store import SCIPStore, SCIPIndexMetadata
from services.graph import (
    NetworkXDependencyGraph, 
    create_dependency_graph,
    IncrementalDependencyGraph,
    GraphDelta,
    create_incremental_graph
)

from .cancellation import AnalysisCancelled
from .symbol_timeline import SymbolTimelineService
from .dependency_tracker import DependencyTracker, ARCHITECTURAL_CATEGORIES, is_architectural_symbol
from .breaking_change_detector import BreakingChangeDetector
from .insight_accumulator import InsightAccumulator
from .diff_analyzer import DiffAnalyzer
from .worktree_manager import WorktreeManager, WorktreeError
from .worktree_indexer import WorktreeIndexer, WorktreeIndexTask, WorktreeIndexResult
from .git_diff_utils import GitDiffUtils, FileDiffInfo
from services.graph.commit_graph_manager import CommitGraphManager
from services.graph.syntactic_context_classifier import (
    FileASTCache,
    classify_syntactic_context,
    resolve_edge_type,
)
from services.graph.enrichment_telemetry import EnrichmentTelemetry
from telemetry import telemetry

try:
    from .symbol_name_resolver import SymbolNameResolver, ResolvedSymbolInfo, SymbolCategory
    HAS_SYMBOL_NAME_RESOLVER = True
except ImportError:
    HAS_SYMBOL_NAME_RESOLVER = False
    SymbolNameResolver = None
    ResolvedSymbolInfo = None
    SymbolCategory = None
    

@dataclass
class TemporalAnalysisResult:
    """Result of a temporal analysis operation."""
    success: bool
    commits_analyzed: int
    commits_indexed: int
    symbols_tracked: int
    dependencies_found: int
    breaking_changes: int
    insights_generated: int
    analysis_time_seconds: float
    errors: List[str]
    # New: detailed metrics
    symbols_created: int = 0
    symbols_deleted: int = 0
    symbols_modified: int = 0
    dependency_changes: int = 0


@dataclass
class IndexedCommit:
    """A commit with full SCIP index and extracted semantics."""
    commit_hash: str
    timestamp: datetime
    message: str
    author: str
    index: Dict[str, Any]
    symbols: Dict[str, SymbolSnapshot]
    dependencies: List[DependencyEdge]
    # Computed from previous commit
    changes_from_previous: List[SymbolChange] = field(default_factory=list)


@dataclass
class IndexTask:
    """Task for parallel indexing."""
    commit_hash: str
    repo_path: str
    languages: Optional[List[str]]
    order: int  # Position in commit history (0 = oldest)


@dataclass
class IndexResult:
    """Result from parallel indexing."""
    commit_hash: str
    order: int
    success: bool
    index: Optional[Dict[str, Any]]
    error: Optional[str]
    duration_seconds: float


@dataclass
class SemanticDelta:
    """Semantic changes between two commits."""
    from_commit: str
    to_commit: str
    symbols_added: List[SymbolSnapshot]
    symbols_removed: List[SymbolSnapshot]
    symbols_modified: List[Tuple[SymbolSnapshot, SymbolSnapshot]]  # (before, after)
    dependencies_added: List[DependencyEdge]
    dependencies_removed: List[DependencyEdge]
    breaking_changes: List[SymbolChange]


class TemporalSCIPService:
    """
    Main orchestrator for temporal code intelligence.
    
    FULL PARALLEL INDEXING STRATEGY (using worktrees):
    1. Get commit history (configurable depth)
    2. Check cache for already-indexed commits
    3. Create worktrees for uncached commits
    4. Index ALL uncached commits in PARALLEL using separate worktrees
    5. Build complete symbol snapshots at each commit
    6. Compute semantic deltas between consecutive commits
    7. Build comprehensive timelines with full context
    8. Track dependency evolution across all commits
    9. Detect breaking changes with complete information
    10. Generate LLM insights about patterns and intent
    """
    
    # Configuration
    MAX_PARALLEL_INDEXERS = 4  # Concurrent SCIP indexers (= max worktrees)
    INDEX_TIMEOUT_SECONDS = 1800  # 30 min per full index
    MAX_COMMITS_DEFAULT = 100  # Analyze more commits with full indexing
    BATCH_SIZE = 10  # Process commits in batches
    USE_WORKTREES = True  # Enable worktree-based parallel indexing
    
    def __init__(
        self,
        repo_path: str,
        git_service: GitService,
        scip_service: SCIPService,
        llm_service: Optional[LLMService] = None,
        store: Optional[SCIPStore] = None,
        use_worktrees: bool = True
    ):
        self.git_service = git_service
        self.scip_service = scip_service
        self.llm_service = llm_service
        self.store = store or SCIPStore()
        self.repo_id = self._compute_repo_id()
        self._use_worktrees = use_worktrees
        self.repo_path = str(git_service.repo.working_dir)
        
        # Initialize sub-services
        self.timeline_service = SymbolTimelineService(self.store, self.repo_id)
        self.dependency_tracker = DependencyTracker(git_service, scip_service)
        self.breaking_detector = BreakingChangeDetector(self.store, self.repo_id)
        self.insight_accumulator = InsightAccumulator(llm_service, self.store, self.repo_id)
        self.diff_analyzer = DiffAnalyzer(git_service)
        self._git_diff_utils = GitDiffUtils(self.repo_path)

        
        # Unified symbol name resolver
        self._name_resolver: Optional[SymbolNameResolver] = None
        
        # State
        self._temporal_context: Optional[TemporalContext] = None
        self._current_context: Optional[TemporalContext] = None
        self._worktree_indexer: Optional[WorktreeIndexer] = None
        self._executor: Optional[ThreadPoolExecutor] = None
        self._symbol_timelines: Dict[str, SymbolTimeline] = {}
        self._dependency_evolution: List[SemanticDelta] = []
        self._commit_order: List[str] = []
        self._last_analysis_commit: Optional[str] = None
        self._nx_dependency_graph: Optional[NetworkXDependencyGraph] = None
        self._breaking_change_alerts: List = []  # Initialize to empty list
        
        # Per-commit graph manager (NEW)
        self._commit_graph_manager: Optional[CommitGraphManager] = None
        if self.store:
            self._commit_graph_manager = CommitGraphManager(
                repo_id=self._compute_repo_id(),
                store=self.store
            )
        
        # Keep reference to current (HEAD) graph for quick access
        self._current_commit_graph: Optional[IncrementalDependencyGraph] = None
    
        
        print(f"[TemporalSCIP] Initialized with worktrees={use_worktrees}, incremental=True", file=sys.stderr)
    
    async def _build_incremental_indexing_plan(
        self,
        uncached_commits: List[str],
        cached_commits: Dict[str, IndexedCommit],
        languages: Optional[List[str]]
    ) -> List[Dict[str, Any]]:
        """
        Build a plan for incremental indexing.
        
        For each uncached commit, find:
        1. The nearest ancestor with a cached index (base commit)
        2. The files changed between base and current commit
        3. Handle renames/moves correctly
        
        Returns:
            List of indexing tasks with base_commit, changed_files, etc.
        """
        print(f"[TemporalSCIP] Building incremental indexing plan for {len(uncached_commits)} commits", file=sys.stderr)
        
        plan = []
        cached_set = set(cached_commits.keys())
        
        for commit_hash in uncached_commits:
            # Find nearest cached ancestor
            base_commit = self._find_nearest_cached_ancestor(commit_hash, cached_set)
            
            if base_commit:
                # Get changed files between base and current
                changed_files = self._git_diff_utils.get_changed_files(
                    base_commit, commit_hash, languages
                )
                
                # Get the base index to merge with
                base_index = cached_commits[base_commit].index if base_commit in cached_commits else None
                
                print(f"[TemporalSCIP] {commit_hash[:8]}: {len(changed_files)} files changed since {base_commit[:8]}", 
                      file=sys.stderr)
                
                plan.append({
                    "commit_hash": commit_hash,
                    "base_commit": base_commit,
                    "base_index": base_index,
                    "changed_files": changed_files,
                    "is_incremental": True
                })
            else:
                # No cached ancestor - full index required
                print(f"[TemporalSCIP] {commit_hash[:8]}: Full index required (no cached ancestor)", 
                      file=sys.stderr)
                
                plan.append({
                    "commit_hash": commit_hash,
                    "base_commit": None,
                    "base_index": None,
                    "changed_files": [],
                    "is_incremental": False
                })
        
        # Stats
        incremental_count = sum(1 for p in plan if p["is_incremental"])
        full_count = len(plan) - incremental_count
        total_changed_files = sum(len(p["changed_files"]) for p in plan)
        
        print(f"[TemporalSCIP] Indexing plan:", file=sys.stderr)
        print(f"[TemporalSCIP]   - Incremental: {incremental_count} commits", file=sys.stderr)
        print(f"[TemporalSCIP]   - Full index: {full_count} commits", file=sys.stderr)
        print(f"[TemporalSCIP]   - Total changed files: {total_changed_files}", file=sys.stderr)
        
        return plan
    
    def _find_nearest_cached_ancestor(
        self,
        commit_hash: str,
        cached_commits: Set[str]
    ) -> Optional[str]:
        """
        Find the nearest ancestor commit that has a cached index.
        
        Uses git rev-list to walk backwards through history.
        """
        if not cached_commits:
            return None
        
        try:
            # Get ancestors in reverse chronological order (most recent first)
            result = subprocess.run(
                ["git", "rev-list", "--max-count=50", f"{commit_hash}^"],
                capture_output=True,
                cwd=self.repo_path,
                timeout=10
            )
            
            if result.returncode != 0:
                return None
            
            ancestors = result.stdout.decode().strip().split("\n")
            
            for ancestor in ancestors:
                if ancestor and ancestor in cached_commits:
                    return ancestor
            
            return None
            
        except Exception as e:
            print(f"[TemporalSCIP] Error finding cached ancestor: {e}", file=sys.stderr)
            return None
    
    async def _index_with_worktrees_incremental(
        self,
        indexing_plan: List[Dict[str, Any]],
        languages: Optional[List[str]],
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
        """
        Index commits using parallel worktrees with INCREMENTAL indexing.
        
        For each commit in the plan:
        - If incremental: index only changed files, merge with base
        - If full: index all files
        """
        print(f"[TemporalSCIP] Using worktree-based INCREMENTAL parallel indexing", file=sys.stderr)
        
        try:
            indexer = self._get_worktree_indexer()
            
            # Create extractor factory
            extractor_factory = self._create_extractor_factory()
            
            # Run parallel indexing with incremental support
            indexed_data, errors = await indexer.index_commits_parallel_incremental(
                indexing_plan=indexing_plan,
                languages=languages,
                extractor_factory=extractor_factory,
                cancel_check=cancel_check
            )
            
            return indexed_data, errors
            
        except AnalysisCancelled:
            raise
        except Exception as e:
            print(f"[TemporalSCIP] Worktree indexing failed: {e}", file=sys.stderr)
            print(f"[TemporalSCIP] Falling back to sequential indexing", file=sys.stderr)
            
            # Fallback to sequential
            commits = [p["commit_hash"] for p in indexing_plan]
            return await self._index_sequential_fallback(commits, languages, cancel_check=cancel_check)
    
    def _get_name_resolver(self, index: Optional[Dict[str, Any]] = None) -> Optional[SymbolNameResolver]:
        """Get or create unified symbol name resolver."""
        if not HAS_SYMBOL_NAME_RESOLVER:
            return None
        
        if self._name_resolver is None and index:
            repo_path = str(self.git_service.repo.working_dir)
            self._name_resolver = SymbolNameResolver(index, repo_path)
        elif index and self._name_resolver:
            self._name_resolver.update_index(index)
        
        return self._name_resolver
    
    def _get_worktree_indexer(self) -> WorktreeIndexer:
        """Get or create worktree indexer."""
        if self._worktree_indexer is None:
            self._worktree_indexer = WorktreeIndexer(
                repo_path=self.repo_path,
                max_workers=self.MAX_PARALLEL_INDEXERS,
                timeout_seconds=self.INDEX_TIMEOUT_SECONDS,
                store=self.store,      # CRITICAL: Pass the store
                repo_id=self.repo_id   # CRITICAL: Pass the repo_id
            )
        return self._worktree_indexer
    
    def _create_extractor_factory(self):
        """Create a factory function for SCIP extractors."""
        # Capture store and repo_id in closure
        store = self.store
        repo_id = self.repo_id

        def factory(repo_path: str) -> Dict[str, Any]:
            """Factory that creates extractors with store configured."""
            import sys
            from telemetry import telemetry
            extractors = {}

            print(f"[ExtractorFactory] Creating extractors for {repo_path}", file=sys.stderr)
            print(f"[ExtractorFactory]   store is not None: {store is not None}", file=sys.stderr)
            print(f"[ExtractorFactory]   repo_id: {repo_id}", file=sys.stderr)

            # Add Python extractor
            try:
                from services.scip.python_scip_extractor import PythonSCIPExtractorWithFallback
                extractor = PythonSCIPExtractorWithFallback(repo_path)

                # CRITICAL: Configure store for persistent caching
                if store is not None and repo_id is not None:
                    extractor.set_store(store, repo_id)
                    print(f"[ExtractorFactory] ✓ Configured store on python extractor", file=sys.stderr)
                else:
                    print(f"[ExtractorFactory] ⚠ No store - extractor won't find cached parents!", file=sys.stderr)

                extractors['python'] = extractor
            except ImportError as e:
                print(f"[ExtractorFactory] Could not import PythonSCIPExtractor: {e}", file=sys.stderr)
            except Exception as e:
                print(f"[ExtractorFactory] Error creating python extractor: {e}", file=sys.stderr)

            # Add TypeScript/JavaScript extractor
            try:
                from services.scip.typescript_scip_extractor import TypeScriptSCIPExtractorWithFallback
                ts_extractor = TypeScriptSCIPExtractorWithFallback(repo_path)
                ts_available = ts_extractor.is_available()

                # Track TypeScript indexer selection
                telemetry.indexer_selected(
                    language="typescript",
                    indexer_type="scip" if ts_available else "tree-sitter",
                    scip_available=ts_available,
                    fallback_reason=None if ts_available else "scip-typescript not installed - using fallback"
                )

                # Configure store for persistent caching
                if store is not None and repo_id is not None:
                    ts_extractor.set_store(store, repo_id)
                    print(f"[ExtractorFactory] ✓ Configured store on typescript extractor", file=sys.stderr)

                # Always add the extractor - it handles fallback internally
                extractors['typescript'] = ts_extractor
                extractors['javascript'] = ts_extractor  # Same extractor handles both

                if ts_available:
                    print(f"[ExtractorFactory] ✓ Added typescript/javascript extractor (scip-typescript available)", file=sys.stderr)
                else:
                    print(f"[ExtractorFactory] ✓ Added typescript/javascript extractor (using tree-sitter fallback)", file=sys.stderr)
            except ImportError as e:
                print(f"[ExtractorFactory] Could not import TypeScriptSCIPExtractor: {e}", file=sys.stderr)
                telemetry.indexer_selected(
                    language="typescript",
                    indexer_type="none",
                    scip_available=False,
                    fallback_reason=f"ImportError: {str(e)[:100]}"
                )
            except Exception as e:
                print(f"[ExtractorFactory] Error creating typescript extractor: {e}", file=sys.stderr)
                traceback.print_exc()
                telemetry.indexer_selected(
                    language="typescript",
                    indexer_type="none",
                    scip_available=False,
                    fallback_reason=f"Error: {str(e)[:100]}"
                )

            print(f"[ExtractorFactory] Returning {len(extractors)} extractors: {list(extractors.keys())}", file=sys.stderr)
            return extractors

        return factory
    
    def _compute_repo_id(self) -> str:
        """Generate unique ID for the repository."""
        raw_path = str(self.git_service.repo.working_dir)
        real_path = os.path.realpath(raw_path)
        norm_path = os.path.normpath(real_path)
        repo_id = hashlib.sha256(norm_path.encode()).hexdigest()[:16]

        telemetry.capture("scip_repo_id_computation", {
            "caller": "temporal_scip_service",
            "raw_working_dir": raw_path,
            "realpath": real_path,
            "normpath": norm_path,
            "repo_id": repo_id,
            "paths_differ": raw_path != real_path or real_path != norm_path,
            "platform": sys.platform,
        })
        return repo_id
    
    
    # ============== Core Analysis Methods ==============
    
    async def analyze_repository(
        self,
        max_commits: int = None,
        languages: Optional[List[str]] = None,
        incremental: bool = True,
        cleanup_worktrees: bool = True,
        progress_callback: Optional[Callable[[float, str], None]] = None,  # NEW PARAMETER
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> TemporalAnalysisResult:
        """
        Perform FULL temporal analysis with PARALLEL SCIP indexing.
        
        This indexes EVERY commit to build complete semantic understanding:
        1. Get commit history
        2. Check cache for already-indexed commits
        3. Index uncached commits in PARALLEL batches
        4. Build complete symbol snapshots at each commit
        5. Compute semantic deltas between all consecutive commits
        6. Build comprehensive symbol timelines
        7. Track complete dependency evolution
        8. Detect all breaking changes with full context
        9. Generate deep insights about patterns and intent
        
        Args:
            max_commits: Maximum number of commits to analyze
            languages: Languages to index (None = auto-detect)
            incremental: Whether to skip already-indexed commits
            cleanup_worktrees: Whether to cleanup worktrees after indexing
            progress_callback: Optional callback for progress updates (progress: 0.0-1.0, message: str)
        
        Returns complete temporal analysis with 3D understanding.
        """
        if max_commits is None:
            max_commits = self.MAX_COMMITS_DEFAULT
            
        start_time = time.time()
        errors = []
        
        # Helper function to report progress
        def report_progress(progress: float, message: str):
            """Report progress to callback and stderr."""
            if cancel_check and cancel_check():
                raise AnalysisCancelled("Temporal analysis cancelled")
            print(f"[TemporalSCIP] {message}", file=sys.stderr)
            if progress_callback:
                try:
                    progress_callback(progress, message)
                except Exception as e:
                    print(f"[TemporalSCIP] Progress callback error: {e}", file=sys.stderr)
        
        report_progress(0.0, f"Starting FULL PARALLEL analysis (max_commits={max_commits}, workers={self.MAX_PARALLEL_INDEXERS})")

        # Constants for phase tracking
        TOTAL_PHASES = 8

        try:
            # Phase 1: Get commit history (0% - 5%)
            phase1_start = time.time()
            telemetry.analysis_phase_started(
                phase_name="commit_history",
                phase_number=1,
                total_phases=TOTAL_PHASES,
                context={"max_commits": max_commits, "incremental": incremental}
            )
            report_progress(0.02, "Phase 1: Building commit history...")

            try:
                commits = self._get_commits_to_analyze(max_commits, incremental)
                phase1_duration_ms = (time.time() - phase1_start) * 1000

                if not commits:
                    telemetry.analysis_phase_completed(
                        phase_name="commit_history",
                        phase_number=1,
                        total_phases=TOTAL_PHASES,
                        duration_ms=phase1_duration_ms,
                        success=True,
                        items_output=0,
                        context={"early_exit": True, "reason": "no_commits_to_analyze"}
                    )
                    report_progress(1.0, "No commits to analyze")
                    return TemporalAnalysisResult(
                        success=True,
                        commits_analyzed=0,
                        commits_indexed=0,
                        symbols_tracked=0,
                        dependencies_found=0,
                        breaking_changes=0,
                        insights_generated=0,
                        analysis_time_seconds=time.time() - start_time,
                        errors=[]
                    )

                self._commit_order = commits
                telemetry.analysis_phase_completed(
                    phase_name="commit_history",
                    phase_number=1,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase1_duration_ms,
                    success=True,
                    items_output=len(commits)
                )
            except Exception as e:
                phase1_duration_ms = (time.time() - phase1_start) * 1000
                telemetry.analysis_phase_completed(
                    phase_name="commit_history",
                    phase_number=1,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase1_duration_ms,
                    success=False,
                    error_type=type(e).__name__,
                    error_message=str(e)
                )
                raise

            report_progress(0.05, f"Found {len(commits)} commits to analyze")
            
            # Phase 2: Index ALL commits in parallel (5% - 50%)
            phase2_start = time.time()
            telemetry.analysis_phase_started(
                phase_name="parallel_indexing",
                phase_number=2,
                total_phases=TOTAL_PHASES,
                context={"commits_to_index": len(commits), "workers": self.MAX_PARALLEL_INDEXERS}
            )
            report_progress(0.05, "Phase 2: Full parallel SCIP indexing...")

            # Create a sub-progress callback for the indexing phase
            def index_progress_callback(sub_progress: float, sub_message: str):
                # Map sub_progress (0-1) to overall progress (0.05-0.50)
                overall_progress = 0.05 + (sub_progress * 0.45)
                report_progress(overall_progress, sub_message)

            try:
                indexed_commits = await self._index_all_commits_parallel(
                    commits, languages, errors,
                    progress_callback=index_progress_callback,  # Pass sub-progress callback
                    cancel_check=cancel_check
                )
                phase2_duration_ms = (time.time() - phase2_start) * 1000
                telemetry.analysis_phase_completed(
                    phase_name="parallel_indexing",
                    phase_number=2,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase2_duration_ms,
                    success=True,
                    items_processed=len(commits),
                    items_output=len(indexed_commits),
                    context={"indexing_errors": len(errors)}
                )
            except Exception as e:
                phase2_duration_ms = (time.time() - phase2_start) * 1000
                telemetry.analysis_phase_completed(
                    phase_name="parallel_indexing",
                    phase_number=2,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase2_duration_ms,
                    success=False,
                    error_type=type(e).__name__,
                    error_message=str(e)
                )
                raise

            report_progress(0.50, f"Indexed {len(indexed_commits)} commits in {phase2_duration_ms/1000:.1f}s")
            
            # Phase 3: Extract complete symbol snapshots (50% - 60%)
            phase3_start = time.time()
            telemetry.analysis_phase_started(
                phase_name="symbol_snapshots",
                phase_number=3,
                total_phases=TOTAL_PHASES,
                context={"commits_to_process": len(indexed_commits)}
            )
            report_progress(0.50, "Phase 3: Extracting symbol snapshots...")

            try:
                await self._extract_all_symbol_snapshots(indexed_commits)
                phase3_duration_ms = (time.time() - phase3_start) * 1000
                telemetry.analysis_phase_completed(
                    phase_name="symbol_snapshots",
                    phase_number=3,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase3_duration_ms,
                    success=True,
                    items_processed=len(indexed_commits)
                )
            except Exception as e:
                phase3_duration_ms = (time.time() - phase3_start) * 1000
                telemetry.analysis_phase_completed(
                    phase_name="symbol_snapshots",
                    phase_number=3,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase3_duration_ms,
                    success=False,
                    error_type=type(e).__name__,
                    error_message=str(e)
                )
                raise

            report_progress(0.60, f"Extracted symbols from {len(indexed_commits)} commits in {phase3_duration_ms/1000:.1f}s")

            # Phase 4: Compute semantic deltas (60% - 70%)
            phase4_start = time.time()
            telemetry.analysis_phase_started(
                phase_name="semantic_deltas",
                phase_number=4,
                total_phases=TOTAL_PHASES,
                context={"commits": len(commits), "indexed_commits": len(indexed_commits)}
            )
            report_progress(0.60, "Phase 4: Computing semantic deltas...")

            try:
                deltas = await self._compute_all_semantic_deltas(commits, indexed_commits)
                phase4_duration_ms = (time.time() - phase4_start) * 1000
                telemetry.analysis_phase_completed(
                    phase_name="semantic_deltas",
                    phase_number=4,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase4_duration_ms,
                    success=True,
                    items_processed=len(commits),
                    items_output=len(deltas)
                )
            except Exception as e:
                phase4_duration_ms = (time.time() - phase4_start) * 1000
                telemetry.analysis_phase_completed(
                    phase_name="semantic_deltas",
                    phase_number=4,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase4_duration_ms,
                    success=False,
                    error_type=type(e).__name__,
                    error_message=str(e)
                )
                raise

            report_progress(0.70, f"Computed {len(deltas)} semantic deltas in {phase4_duration_ms/1000:.1f}s")

            # Phase 5: Build comprehensive symbol timelines (70% - 75%)
            phase5_start = time.time()
            telemetry.analysis_phase_started(
                phase_name="symbol_timelines",
                phase_number=5,
                total_phases=TOTAL_PHASES,
                context={"commits": len(commits), "deltas": len(deltas)}
            )
            report_progress(0.70, "Phase 5: Building complete symbol timelines...")

            try:
                timelines = await self._build_complete_timelines(commits, indexed_commits, deltas)
                phase5_duration_ms = (time.time() - phase5_start) * 1000
                telemetry.analysis_phase_completed(
                    phase_name="symbol_timelines",
                    phase_number=5,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase5_duration_ms,
                    success=True,
                    items_processed=len(deltas),
                    items_output=len(timelines)
                )
            except Exception as e:
                phase5_duration_ms = (time.time() - phase5_start) * 1000
                telemetry.analysis_phase_completed(
                    phase_name="symbol_timelines",
                    phase_number=5,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase5_duration_ms,
                    success=False,
                    error_type=type(e).__name__,
                    error_message=str(e)
                )
                raise

            report_progress(0.75, f"Built {len(timelines)} symbol timelines in {phase5_duration_ms/1000:.1f}s")

            # Phase 6: Track complete dependency evolution (75% - 85%)
            phase6_start = time.time()
            telemetry.analysis_phase_started(
                phase_name="dependency_evolution",
                phase_number=6,
                total_phases=TOTAL_PHASES,
                context={"commits": len(commits), "indexed_commits": len(indexed_commits)}
            )
            report_progress(0.75, "Phase 6: Tracking dependency evolution...")

            try:
                dep_graph, dep_evolution = await self._track_dependency_evolution(commits, indexed_commits)

                # Handle both IncrementalDependencyGraph and RustworkxDependencyGraph
                if hasattr(dep_graph, '_graph'):
                    # It's an IncrementalDependencyGraph - get the underlying graph
                    self._nx_dependency_graph = dep_graph._graph
                else:
                    # It's already a RustworkxDependencyGraph
                    self._nx_dependency_graph = dep_graph

                phase6_duration_ms = (time.time() - phase6_start) * 1000
                node_count = self._nx_dependency_graph.total_nodes if self._nx_dependency_graph else 0
                edge_count = dep_graph.total_edges if dep_graph else 0
                telemetry.analysis_phase_completed(
                    phase_name="dependency_evolution",
                    phase_number=6,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase6_duration_ms,
                    success=True,
                    items_processed=len(indexed_commits),
                    items_output=edge_count,
                    context={"nodes": node_count, "edges": edge_count, "evolution_entries": len(dep_evolution) if dep_evolution else 0}
                )
            except Exception as e:
                phase6_duration_ms = (time.time() - phase6_start) * 1000
                telemetry.analysis_phase_completed(
                    phase_name="dependency_evolution",
                    phase_number=6,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase6_duration_ms,
                    success=False,
                    error_type=type(e).__name__,
                    error_message=str(e)
                )
                raise

            # Log graph state for debugging
            report_progress(0.85, f"Stored graph: {self._nx_dependency_graph.total_nodes} nodes, "
                  f"{self._nx_dependency_graph.total_edges} edges")
            report_progress(0.85, f"Tracked dependency evolution in {phase6_duration_ms/1000:.1f}s ({edge_count} edges)")

            # Phase 7: Detect breaking changes (85% - 90%)
            phase7_start = time.time()
            telemetry.analysis_phase_started(
                phase_name="breaking_changes",
                phase_number=7,
                total_phases=TOTAL_PHASES,
                context={"timelines": len(timelines), "deltas": len(deltas)}
            )
            report_progress(0.85, "Phase 7: Detecting breaking changes...")

            try:
                breaking_alerts = await self._detect_all_breaking_changes(timelines, deltas, dep_graph)
                phase7_duration_ms = (time.time() - phase7_start) * 1000
                telemetry.analysis_phase_completed(
                    phase_name="breaking_changes",
                    phase_number=7,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase7_duration_ms,
                    success=True,
                    items_processed=len(timelines),
                    items_output=len(breaking_alerts)
                )
            except Exception as e:
                phase7_duration_ms = (time.time() - phase7_start) * 1000
                telemetry.analysis_phase_completed(
                    phase_name="breaking_changes",
                    phase_number=7,
                    total_phases=TOTAL_PHASES,
                    duration_ms=phase7_duration_ms,
                    success=False,
                    error_type=type(e).__name__,
                    error_message=str(e)
                )
                raise

            report_progress(0.90, f"Found {len(breaking_alerts)} breaking changes in {phase7_duration_ms/1000:.1f}s")

            # Phase 8: Generate deep insights (90% - 98%)
            phase8_start = time.time()
            insights_count = 0
            if self.insight_accumulator:
                telemetry.analysis_phase_started(
                    phase_name="deep_insights",
                    phase_number=8,
                    total_phases=TOTAL_PHASES,
                    context={"timelines": len(timelines), "breaking_alerts": len(breaking_alerts)}
                )
                report_progress(0.90, "Phase 8: Generating deep insights...")

                try:
                    insights_count = await self._generate_deep_insights(
                        timelines, dep_graph, dep_evolution, breaking_alerts, indexed_commits
                    )
                    phase8_duration_ms = (time.time() - phase8_start) * 1000
                    telemetry.analysis_phase_completed(
                        phase_name="deep_insights",
                        phase_number=8,
                        total_phases=TOTAL_PHASES,
                        duration_ms=phase8_duration_ms,
                        success=True,
                        items_processed=len(timelines),
                        items_output=insights_count
                    )
                except Exception as e:
                    phase8_duration_ms = (time.time() - phase8_start) * 1000
                    telemetry.analysis_phase_completed(
                        phase_name="deep_insights",
                        phase_number=8,
                        total_phases=TOTAL_PHASES,
                        duration_ms=phase8_duration_ms,
                        success=False,
                        error_type=type(e).__name__,
                        error_message=str(e)
                    )
                    raise

                report_progress(0.98, f"Generated {insights_count} insights in {phase8_duration_ms/1000:.1f}s")
            else:
                # No insight accumulator - mark phase as skipped
                telemetry.analysis_phase_completed(
                    phase_name="deep_insights",
                    phase_number=8,
                    total_phases=TOTAL_PHASES,
                    duration_ms=0,
                    success=True,
                    context={"skipped": True, "reason": "no_insight_accumulator"}
                )
            
            # Build complete temporal context
            report_progress(0.98, "Finalizing temporal context...")
            await self._build_complete_temporal_context(
                timelines, dep_graph, dep_evolution, breaking_alerts, commits, indexed_commits
            )
            
            # Calculate statistics - use architectural counts only
            stats = self._calculate_analysis_stats(deltas)
            
            # Count ONLY architectural symbols for reporting
            arch_symbol_count = self._count_architectural_symbols(timelines)
            
            # Save state
            self._last_analysis_commit = commits[-1] if commits else None
            await self._save_analysis_state()
        
            # -------------------------------------------------------------------------
            # FIX: Ensure in-memory state is set so get_temporal_context works immediately
            # -------------------------------------------------------------------------
            try:
                # Get insights from accumulator if available
                accumulated_insights = []
                if self.insight_accumulator:
                    accumulated_insights = self.insight_accumulator.get_insights()
                
                # If _current_context wasn't set by _build_complete_temporal_context,
                # set a minimal dict that get_temporal_context can use
                if not self._current_context:
                    # Calculate repository age
                    repo_age_days = 0
                    if commits:
                        try:
                            first_commit = self.git_service.repo.commit(commits[0])
                            last_commit = self.git_service.repo.commit(commits[-1])
                            repo_age_days = (last_commit.committed_datetime - first_commit.committed_datetime).days
                        except Exception:
                            pass
                    
                    self._current_context = TemporalContext(
                        current_commit=commits[-1] if commits else "",
                        repository_age_days=repo_age_days,
                        total_commits_analyzed=len(commits) if commits else 0,
                        symbol_timelines=timelines if timelines else {},
                        current_dependency_graph=dep_graph.to_dependency_graph() if dep_graph and hasattr(dep_graph, 'to_dependency_graph') else None,
                        dependency_evolution=dep_evolution if dep_evolution else [],
                        recent_breaking_changes=breaking_alerts if breaking_alerts else [],
                        high_risk_symbols=[],
                        architectural_insights=accumulated_insights,
                        pattern_insights=[],
                        predicted_impacts={}
                    )
                
                # Log the graph state for debugging
                print(f"[TemporalSCIP] Graph state before context setup: "
                      f"{self._nx_dependency_graph.total_nodes if self._nx_dependency_graph else 0} nodes, "
                      f"{self._nx_dependency_graph.total_edges if self._nx_dependency_graph else 0} edges", 
                      file=sys.stderr)
                
                print(f"[TemporalSCIP] Context set: graph={self._nx_dependency_graph is not None}, "
                      f"context={self._current_context is not None}", file=sys.stderr)
            except Exception as e:
                print(f"[TemporalSCIP] Error setting up context: {e}", file=sys.stderr)
                errors.append(f"Context setup error: {str(e)}")
            
            total_time = time.time() - start_time
            report_progress(1.0, f"Analysis complete in {total_time:.1f}s")
            
            return TemporalAnalysisResult(
                success=True,
                commits_analyzed=len(commits),
                commits_indexed=len(indexed_commits),
                symbols_tracked=arch_symbol_count,
                dependencies_found=edge_count,
                breaking_changes=len(breaking_alerts),
                insights_generated=insights_count,
                analysis_time_seconds=total_time,
                errors=errors,
                symbols_created=stats.get('created', 0),
                symbols_deleted=stats.get('deleted', 0),
                symbols_modified=stats.get('modified', 0),
                dependency_changes=stats.get('dep_changes', 0)
            )
            
        except AnalysisCancelled:
            print("[TemporalSCIP] Analysis cancelled", file=sys.stderr)
            raise
        except Exception as e:
            error_msg = f"Analysis failed: {str(e)}"
            print(f"[TemporalSCIP] {error_msg}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            report_progress(0.0, f"Analysis failed: {str(e)[:100]}")
            
            return TemporalAnalysisResult(
                success=False,
                commits_analyzed=0,
                commits_indexed=0,
                symbols_tracked=0,
                dependencies_found=0,
                breaking_changes=0,
                insights_generated=0,
                analysis_time_seconds=time.time() - start_time,
                errors=[error_msg]
            )
            
        finally:
            # Phase 9: Cleanup worktrees
            if cleanup_worktrees:
                cleanup_stats = await self._cleanup_worktrees()
                if cleanup_stats.get("total_removed", 0) > 0:
                    print(f"[TemporalSCIP] Cleanup: removed {cleanup_stats['total_removed']} worktrees", 
                          file=sys.stderr)

    def _count_architectural_symbols(self, timelines: Dict[str, SymbolTimeline]) -> int:
        """Count all tracked symbols in the timelines."""
        return len(timelines)

    def _calculate_analysis_stats(self, deltas: List[SemanticDelta]) -> Dict[str, int]:
        """
        Calculate statistics from deltas.
        
        Only counts architectural symbols (class, function, method, module).
        """
        stats = {
            'created': 0,
            'deleted': 0,
            'modified': 0,
            'dep_changes': 0
        }
        
        for delta in deltas:
            # Count only architectural symbols
            arch_added = [
                s for s in delta.symbols_added
                if s.kind in ('class', 'function', 'method', 'module')
            ]
            arch_removed = [
                s for s in delta.symbols_removed
                if s.kind in ('class', 'function', 'method', 'module')
            ]
            arch_modified = [
                (old, new) for old, new in delta.symbols_modified
                if old.kind in ('class', 'function', 'method', 'module')
            ]
            
            stats['created'] += len(arch_added)
            stats['deleted'] += len(arch_removed)
            stats['modified'] += len(arch_modified)
            stats['dep_changes'] += len(delta.dependencies_added) + len(delta.dependencies_removed)
        
        return stats
                    
                    
    async def _cleanup_worktrees(self) -> Dict[str, Any]:
        """
        Clean up all worktrees created during analysis.
        
        Returns:
            Stats about what was cleaned up
        """
        stats = {
            "total_removed": 0,
            "total_failed": 0,
            "bytes_freed": 0,
            "errors": []
        }
        
        # Clean up via indexer if available
        if hasattr(self, '_worktree_indexer') and self._worktree_indexer:
            try:
                indexer_stats = await self._worktree_indexer.cleanup()
                stats["total_removed"] += indexer_stats.get("total_removed", 0)
                stats["total_failed"] += indexer_stats.get("total_failed", 0)
                stats["errors"].extend(indexer_stats.get("errors", []))
            except Exception as e:
                stats["errors"].append(f"Indexer cleanup failed: {e}")
                
        if self._executor:
            self._executor.shutdown(wait=False)
        
        # Also run global GC for any orphans
        try:
            from .worktree_gc import WorktreeGarbageCollector
            gc = WorktreeGarbageCollector()
            gc_stats = await gc.collect_for_repo(self.repo_path)
            stats["total_removed"] += gc_stats.removed
            stats["total_failed"] += gc_stats.failed
            stats["bytes_freed"] = gc_stats.bytes_freed
            stats["errors"].extend(gc_stats.errors)
        except Exception as e:
            stats["errors"].append(f"GC cleanup failed: {e}")
        
        print(f"[TemporalSCIP] Cleanup complete", file=sys.stderr)
        return stats
    
    # ============== Full Parallel Indexing ==============
    async def _index_all_commits_parallel(
        self,
        commits: List[str],
        languages: Optional[List[str]],
        errors: List[str],
        progress_callback: Optional[Callable[[float, str], None]] = None,  # NEW PARAMETER
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> Dict[str, IndexedCommit]:
        """
        Index all commits in parallel using git worktrees.
        
        Args:
            commits: List of commit hashes to index
            languages: Languages to index
            errors: List to append errors to
            progress_callback: Optional callback for progress updates
        """
        import sys
        
        def report_progress(progress: float, message: str):
            """Report indexing progress."""
            if cancel_check and cancel_check():
                raise AnalysisCancelled("Temporal analysis cancelled")
            print(f"[TemporalSCIP] {message}", file=sys.stderr)
            if progress_callback:
                try:
                    progress_callback(progress, message)
                except Exception as e:
                    print(f"[TemporalSCIP] Progress callback error: {e}", file=sys.stderr)
        
        report_progress(0.0, f"Starting parallel indexing of {len(commits)} commits")
        print(f"[TemporalSCIP] Using worktrees: {self._use_worktrees}", file=sys.stderr)
        
        # Check cache first
        cached: Dict[str, IndexedCommit] = {}
        uncached: List[str] = []
        
        total_commits = len(commits)
        for i, commit_hash in enumerate(commits):
            if cancel_check and cancel_check():
                raise AnalysisCancelled("Temporal analysis cancelled")
            cache_check_start = time.time()
            cached_index = await self.store.get_index(self.repo_id, commit_hash)
            cache_check_duration_ms = (time.time() - cache_check_start) * 1000

            if cached_index:
                print(f"[TemporalSCIP] ✓ Cache hit: {commit_hash[:8]}", file=sys.stderr)
                indexed = self._create_indexed_commit_from_cache(commit_hash, cached_index)
                cached[commit_hash] = indexed

                # Track cache hit telemetry
                telemetry.commit_cache_checked(
                    cache_hit=True,
                    duration_ms=cache_check_duration_ms,
                    commit_hash_prefix=commit_hash[:8]
                )
                # Track cache load (distinct from actual indexing)
                telemetry.commit_cache_loaded(
                    duration_ms=cache_check_duration_ms,
                    documents_loaded=len(cached_index.get("documents", [])),
                    commit_hash_prefix=commit_hash[:8]
                )
            else:
                print(f"[TemporalSCIP] ✗ Cache miss: {commit_hash[:8]}", file=sys.stderr)
                uncached.append(commit_hash)

                # Track cache miss telemetry
                telemetry.commit_cache_checked(
                    cache_hit=False,
                    duration_ms=cache_check_duration_ms,
                    commit_hash_prefix=commit_hash[:8]
                )

            # Report cache checking progress (0-10% of indexing phase)
            cache_progress = ((i + 1) / total_commits) * 0.10
            if (i + 1) % 10 == 0 or i == total_commits - 1:
                report_progress(cache_progress, f"Checking cache: {i + 1}/{total_commits} commits")
        
        report_progress(0.10, f"Cached: {len(cached)}, To index: {len(uncached)}")
        
        if not uncached:
            report_progress(1.0, f"All {len(cached)} commits found in cache")
            return cached
        
        # Create a progress callback for the actual indexing (10-100% of indexing phase)
        def indexing_progress_callback(sub_progress: float, sub_message: str):
            # Map sub_progress (0-1) to indexing phase progress (0.10-1.0)
            overall_progress = 0.10 + (sub_progress * 0.90)
            report_progress(overall_progress, sub_message)
        
        # Index uncached commits using worktrees
        if self._use_worktrees:
            indexed_data, index_errors = await self._index_with_worktrees(
                uncached, languages, 
                progress_callback=indexing_progress_callback,  # Pass progress callback
                cancel_check=cancel_check
            )
        else:
            indexed_data, index_errors = await self._index_sequential_fallback(
                uncached, languages,
                progress_callback=indexing_progress_callback,  # Pass progress callback
                cancel_check=cancel_check
            )
        
        errors.extend(index_errors)
        
        # CRITICAL: Convert indexed data to IndexedCommit objects
        # This is where dependencies get extracted!
        total_to_convert = len(indexed_data)
        for i, (commit_hash, index_data) in enumerate(indexed_data.items()):
            print(f"[TemporalSCIP] Creating IndexedCommit for {commit_hash[:8]}", file=sys.stderr)
            
            # Save to cache
            await self._cache_index(commit_hash, index_data)
            
            # Create IndexedCommit WITH dependency extraction
            indexed = self._create_indexed_commit(commit_hash, index_data)
            cached[commit_hash] = indexed
            
            print(f"[TemporalSCIP] IndexedCommit {commit_hash[:8]}: "
                  f"{len(indexed.symbols)} symbols, {len(indexed.dependencies)} deps", 
                  file=sys.stderr)
        
        report_progress(1.0, f"Total indexed: {len(cached)}")
        return cached
    
    async def _index_with_worktrees(
        self,
        commits: List[str],
        languages: Optional[List[str]],
        progress_callback: Optional[Callable[[float, str], None]] = None,  # NEW PARAMETER
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
        """
        Index commits using parallel worktrees.
        
        Args:
            commits: List of commit hashes to index
            languages: Languages to index
            progress_callback: Optional callback for progress updates
            
        Returns:
            Tuple of (indexed_data, errors)
        """
        print(f"[TemporalSCIP] Using worktree-based parallel indexing", file=sys.stderr)
        
        try:
            indexer = self._get_worktree_indexer()
            
            # Create extractor factory
            extractor_factory = self._create_extractor_factory()
            
            # Run parallel indexing with progress callback
            indexed_data, errors = await indexer.index_commits_parallel(
                commits=commits,
                languages=languages,
                extractor_factory=extractor_factory,
                progress_callback=progress_callback,  # Pass through to indexer
                cancel_check=cancel_check
            )
            
            return indexed_data, errors
            
        except AnalysisCancelled:
            raise
        except Exception as e:
            print(f"[TemporalSCIP] Worktree indexing failed: {e}", file=sys.stderr)
            print(f"[TemporalSCIP] Falling back to sequential indexing", file=sys.stderr)
            
            # Fallback to sequential
            return await self._index_sequential_fallback(
                commits,
                languages,
                progress_callback=progress_callback,
                cancel_check=cancel_check
            )
        
    async def _index_sequential_fallback(
        self,
        commits: List[str],
        languages: Optional[List[str]],
        progress_callback: Optional[Callable[[float, str], None]] = None,  # NEW PARAMETER
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
        """
        Sequential fallback when worktree indexing is disabled or fails.
        
        This uses git stash/checkout which modifies the working directory
        and cannot run in parallel.
        """
        print(f"[TemporalSCIP] Using sequential indexing (fallback)", file=sys.stderr)
        
        def report_progress(progress: float, message: str):
            """Report indexing progress."""
            if cancel_check and cancel_check():
                raise AnalysisCancelled("Temporal analysis cancelled")
            if progress_callback:
                try:
                    progress_callback(progress, message)
                except Exception as e:
                    print(f"[TemporalSCIP] Progress callback error: {e}", file=sys.stderr)
        
        indexed_data: Dict[str, Dict[str, Any]] = {}
        errors: List[str] = []
        
        # Save current state
        original_branch = None
        stashed = False
        total_commits = len(commits)
        
        try:
            repo = self.git_service.repo
            
            # Get current state
            try:
                original_branch = repo.active_branch.name
            except TypeError:
                # Detached HEAD
                original_branch = repo.head.commit.hexsha
            
            # Stash any changes
            if repo.is_dirty():
                print(f"[TemporalSCIP] Stashing uncommitted changes", file=sys.stderr)
                repo.git.stash('push', '-m', 'historepo-temporal-analysis')
                stashed = True
            
            # Index each commit sequentially
            for i, commit_hash in enumerate(commits):
                try:
                    if cancel_check and cancel_check():
                        raise AnalysisCancelled("Temporal analysis cancelled")
                    # Report progress
                    progress = i / total_commits
                    report_progress(progress, f"Indexing commit {i+1}/{total_commits}: {commit_hash[:8]}")
                    
                    print(f"[TemporalSCIP] [{i+1}/{total_commits}] Indexing {commit_hash[:8]}", 
                          file=sys.stderr)
                    
                    # Checkout the commit
                    repo.git.checkout(commit_hash, force=True)
                    
                    # Run indexer
                    index_data = await self._index_at_commit(commit_hash, languages)
                    
                    if index_data:
                        indexed_data[commit_hash] = index_data
                        print(f"[TemporalSCIP] ✓ Indexed {commit_hash[:8]}", file=sys.stderr)
                    else:
                        errors.append(f"Empty index for {commit_hash[:8]}")
                        
                except AnalysisCancelled:
                    raise
                except Exception as e:
                    errors.append(f"Failed to index {commit_hash[:8]}: {str(e)[:100]}")
            
            report_progress(1.0, f"Sequential indexing complete: {len(indexed_data)} commits")
            
        finally:
            # Restore original state
            try:
                if original_branch:
                    repo.git.checkout(original_branch, force=True)
                if stashed:
                    repo.git.stash('pop')
            except Exception as e:
                print(f"[TemporalSCIP] Failed to restore state: {e}", file=sys.stderr)
        
        return indexed_data, errors
    
    def _create_indexed_commit(
        self,
        commit_hash: str,
        index: Dict[str, Any]
    ) -> IndexedCommit:
        """Create an IndexedCommit from a SCIP index."""
        import sys
        from datetime import datetime, timezone
        
        print(f"[TemporalSCIP] _create_indexed_commit called for {commit_hash[:8]}", file=sys.stderr)

        
        # Get commit info
        try:
            commit = self.git_service.repo.commit(commit_hash)
            timestamp = commit.committed_datetime
            message = commit.message.strip()
            author = commit.author.name
        except Exception:
            timestamp = datetime.now(timezone.utc)
            message = ""
            author = "unknown"
        
        # Extract symbols
        symbols = self._extract_symbols_from_index(index, commit_hash)
        print(f"[DEBUG] Extracted {len(symbols)} symbols for {commit_hash[:8]}", file=sys.stderr)

        
        # Extract dependencies - THIS IS THE KEY
        dependencies = self._extract_dependencies_from_index(index, commit_hash)
        print(f"[DEBUG] Extracted {len(dependencies)} dependencies for {commit_hash[:8]}", file=sys.stderr)

        
        print(f"[TemporalSCIP] Created IndexedCommit {commit_hash[:8]}: "
            f"{len(symbols)} symbols, {len(dependencies)} dependencies", file=sys.stderr)
        
        return IndexedCommit(
            commit_hash=commit_hash,
            timestamp=timestamp,
            message=message,
            author=author,
            index=index,
            symbols=symbols,
            dependencies=dependencies
        )
    
    def _create_indexed_commit_from_cache(
        self,
        commit_hash: str,
        cached_index: Dict[str, Any]
    ) -> IndexedCommit:
        """Create an IndexedCommit from cached index data."""
        
        print(f"[TemporalSCIP] _create_indexed_commit_from_cache called for {commit_hash[:8]}", file=sys.stderr)

        
        # Get commit info
        try:
            commit = self.git_service.repo.commit(commit_hash)
            timestamp = commit.committed_datetime
            message = commit.message.strip()
            author = commit.author.name if commit.author else "Unknown"
        except Exception:
            timestamp = datetime.now(timezone.utc)
            message = ""
            author = "Unknown"
        
        # Extract symbols and dependencies from cached index
        symbols = self._extract_symbols_from_index(cached_index, commit_hash)
        print(f"[TemporalSCIP]   Symbols from cache: {len(symbols)}", file=sys.stderr)

        dependencies = self._extract_dependencies_from_index(cached_index, commit_hash)
        print(f"[TemporalSCIP]   Dependencies from cache: {len(dependencies)}", file=sys.stderr)

        return IndexedCommit(
            commit_hash=commit_hash,
            timestamp=timestamp,
            message=message,
            author=author,
            index=cached_index,
            symbols=symbols,
            dependencies=dependencies
        )
    
    async def cleanup(self):
        """Clean up resources including worktrees."""
        print(f"[TemporalSCIP] Cleaning up resources...", file=sys.stderr)
        
        return await self._cleanup_worktrees()

    async def __aenter__(self):
        """Async context manager entry."""
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit - cleanup."""
        await self.cleanup()
        return False
    
    
    # ============== Symbol Snapshot Extraction ==============
    
    def _extract_symbols_from_index(
        self,
        index: Dict[str, Any],
        commit_hash: str
    ) -> Dict[str, SymbolSnapshot]:
        """
        Extract symbols with correct kind classification.
        
        ARCHITECTURAL FOCUS: Only extracts architectural symbols
        (class, function, method, module) - filters out parameters/variables.
        """
        import sys
        from collections import Counter
        from datetime import datetime, timezone
        
        symbols: Dict[str, SymbolSnapshot] = {}
        
        # Check for cached resolved names in the index
        cached_resolved_names = index.get("_resolved_names", {})
        
        # Get name resolver
        name_resolver = self._get_name_resolver(index)
        
        # Track newly resolved names for persistence
        new_resolved_names: Dict[str, Dict[str, Any]] = {}
        
        ROLE_DEFINITION = 1
        
        SKIP_SYMBOLS = {
            'str', 'int', 'float', 'bool', 'list', 'dict', 'set', 'tuple',
            'None', 'True', 'False', 'print', 'len', 'range', 'enumerate',
            'Exception', 'TypeError', 'ValueError', 'KeyError', 'AttributeError',
            'Optional', 'List', 'Dict', 'Set', 'Tuple', 'Any', 'Union',
            '__init__', '__str__', '__repr__', 'self', 'cls',
        }
        
        # DIAGNOSTIC counters (per-commit)
        diag = Counter()
        
        for doc in index.get("documents", []):
            file_path = doc.get("relative_path", "")
            
            if diag["docs_seen"] < 3:
                print(
                    f"[TemporalSCIP][diag] doc={file_path} occs={len(doc.get('occurrences', []))} "
                    f"syms={len(doc.get('symbols', []))}",
                    file=sys.stderr,
                )
            diag["docs_seen"] += 1
            
            # First, build a map of symbol IDs to resolved info from the symbols list
            symbol_info_map: Dict[str, Dict[str, Any]] = {}
            for sym in doc.get("symbols", []):
                symbol_id = sym.get("symbol", "")
                if not symbol_id or symbol_id.startswith("local "):
                    continue
                # Skip bare-name symbols — no namespace qualification
                if '`' not in symbol_id:
                    continue
                
                # Determine kind from SCIP ID pattern FIRST
                kind = self._determine_kind_from_scip_id(symbol_id)
                
                if symbol_id in cached_resolved_names:
                    cached_info = cached_resolved_names[symbol_id]
                    # Override kind with our determination
                    cached_info["kind"] = kind
                    symbol_info_map[symbol_id] = cached_info
                else:
                    # Resolve using name resolver
                    resolved_info = self._resolve_symbol_info(
                        symbol_id, sym, file_path, name_resolver
                    )
                    if resolved_info is None:
                        continue
                    display_name = resolved_info.get("display_name", "")
                    if display_name.startswith("local "):
                        continue
                    # Override kind with our determination
                    resolved_info["kind"] = kind
                    symbol_info_map[symbol_id] = resolved_info
                    new_resolved_names[symbol_id] = resolved_info
            
            # Extract symbol snapshots from occurrences
            for occ in doc.get("occurrences", []):
                symbol_id = occ.get("symbol", "")

                if not symbol_id:
                    diag["skip_empty_symbol_id"] += 1
                    continue

                # Skip local variables entirely
                if symbol_id.startswith("local "):
                    diag["skip_local_symbol_id"] += 1
                    continue

                # Skip bare-name symbols (no backtick qualifier).
                # These are local variables that SCIP indexers (especially
                # scip-typescript) emit without `local` prefix. They have
                # no namespace qualification, so bare names like `match`,
                # `config`, `message` from different files collide and
                # create false cross-file edges.
                if '`' not in symbol_id:
                    diag["skip_bare_name"] += 1
                    continue

                diag["occ_seen"] += 1

                # Skip if it's a builtin/stdlib symbol
                display_name = self._extract_display_name(symbol_id)
                if display_name in SKIP_SYMBOLS:
                    diag["skip_builtin"] += 1
                    continue

                # Definition-role filter
                roles = occ.get("symbol_roles", 0)
                if not (roles & ROLE_DEFINITION):
                    diag["skip_not_definition_role"] += 1
                    continue

                diag["definitions_seen"] += 1
                
                # Determine kind from SCIP ID pattern
                kind = self._determine_kind_from_scip_id(symbol_id)

                diag["accepted_symbols"] += 1
                
                # Get resolved info from cache or resolve now
                if symbol_id in symbol_info_map:
                    resolved_info = symbol_info_map[symbol_id]
                elif symbol_id in cached_resolved_names:
                    cached_info = cached_resolved_names[symbol_id]
                    # Validate cached info
                    cached_display = cached_info.get("display_name", "")
                    if cached_display.startswith("local "):
                        continue
                    # Override kind
                    cached_info["kind"] = kind
                    resolved_info = cached_info
                else:
                    resolved_info = self._resolve_symbol_info(
                        symbol_id, occ, file_path, name_resolver
                    )
                    if resolved_info is None:
                        continue
                    resolved_display = resolved_info.get("display_name", "")
                    if resolved_display.startswith("local "):
                        continue
                    # Override kind
                    resolved_info["kind"] = kind
                    new_resolved_names[symbol_id] = resolved_info
                
                # Final validation
                final_display_name = resolved_info.get("display_name", "")
                if final_display_name.startswith("local "):
                    continue
                
                # Extract range
                range_data = occ.get("range", [0, 0, 0])
                line_number = range_data[0] + 1 if range_data else 1
                
                # Create snapshot with correct kind
                snapshot = SymbolSnapshot(
                    symbol_id=symbol_id,
                    name=resolved_info.get("display_name", self._extract_display_name(symbol_id)),
                    qualified_name=resolved_info.get("qualified_name", symbol_id),
                    kind=kind,  # Use our determined kind
                    file_path=file_path,
                    line_number=line_number,
                    signature=resolved_info.get("signature", ""),
                    documentation=resolved_info.get("documentation", ""),
                    visibility=self._determine_visibility_from_name(
                        resolved_info.get("display_name", self._extract_display_name(symbol_id))
                    ),
                    dependencies=[],
                    dependents=[],
                    commit_hash=commit_hash,
                    timestamp=datetime.now(timezone.utc)
                )
                
                symbols[symbol_id] = snapshot
        
        # Log diagnostics
        print(f"[TemporalSCIP] Symbol extraction for {commit_hash[:8]}:", file=sys.stderr)
        print(f"[TemporalSCIP]   Documents: {diag['docs_seen']}", file=sys.stderr)
        print(f"[TemporalSCIP]   Occurrences seen: {diag['occ_seen']}", file=sys.stderr)
        print(f"[TemporalSCIP]   Bare names skipped: {diag['skip_bare_name']}", file=sys.stderr)
        print(f"[TemporalSCIP]   Definitions: {diag['definitions_seen']}", file=sys.stderr)
        print(f"[TemporalSCIP]   Accepted symbols: {diag['accepted_symbols']}", file=sys.stderr)
        print(f"[TemporalSCIP]   Final symbols extracted: {len(symbols)}", file=sys.stderr)
        
        # Persist newly resolved names back to the index
        filtered_resolved_names = {
            k: v for k, v in new_resolved_names.items()
            if not v.get("display_name", "").startswith("local ")
        }
        
        if filtered_resolved_names:
            if "_resolved_names" not in index:
                index["_resolved_names"] = {}
            index["_resolved_names"].update(filtered_resolved_names)
            
            # Schedule async persistence if there's a running event loop
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self._persist_resolved_names(commit_hash, filtered_resolved_names))
            except RuntimeError:
                pass
        
        return symbols

    def _determine_kind_from_scip_id(self, symbol_id: str) -> str:
        """
        Determine symbol kind from SCIP ID pattern.
        
        SCIP Symbol Patterns (check in order - most specific first):
        - Parameter: ends with ().(name)  e.g., #method().(self)
        - Method: has # followed by name()  e.g., #method().
        - Class: ends with #  e.g., /ClassName#
        - Function: has () but no #  e.g., /func_name().
        - Module: ends with /  e.g., `module.path`/
        - Property: has # but no ()  e.g., #property_name.
        - Variable: everything else
        """
        import re
        
        # 1. Parameter: ().(name) at end - CHECK FIRST
        if re.search(r'\.\([^)]+\)$', symbol_id):
            return 'parameter'
        
        # 2. Method: #name(). pattern
        if re.search(r'#[^#(]+\(\)\.?$', symbol_id):
            return 'method'
        
        # 3. Class: ends with # (after stripping trailing .)
        stripped = symbol_id.rstrip('.')
        if stripped.endswith('#'):
            return 'class'
        
        # 4. Function: has () but no # (standalone function)
        if '()' in symbol_id and '#' not in symbol_id:
            return 'function'
        
        # 5. Module: ends with /
        if symbol_id.endswith('/'):
            return 'module'
        
        # 6. Property: has # but no ()
        if '#' in symbol_id and '()' not in symbol_id:
            return 'property'
        
        # 7. Default to variable
        return 'variable'
    
    def _determine_visibility_from_name(self, display_name: str) -> str:
        """
        Determine visibility from a display name using Python conventions.
        
        Args:
            display_name: The human-readable symbol name
            
        Returns:
            'public' or 'private'
        """
        if not display_name:
            return 'public'
        
        # __name__ (dunder methods) are public
        if display_name.startswith('__') and display_name.endswith('__'):
            return 'public'
        
        # __name (name-mangled) are private
        if display_name.startswith('__'):
            return 'private'
        
        # _name (single underscore) are conventionally private
        if display_name.startswith('_'):
            return 'private'
        
        return 'public'
    
    def _resolve_symbol_info(
        self,
        symbol_id: str,
        sym_data: Optional[Dict[str, Any]],
        file_path: str,
        name_resolver: Optional["SymbolNameResolver"]
    ) -> Dict[str, Any]:
        """
        Resolve symbol information using available resolvers.
        """
        result = {
            "display_name": "",
            "qualified_name": "",
            "kind": "unknown",
            "category": "unknown",
            "signature": "",
            "documentation": "",
            "visibility": "public"
        }
        
        # IMPORTANT: Don't resolve unresolved local symbols - they shouldn't be cached
        if symbol_id.startswith("local "):
            # Check if sym_data has a resolved_name from source resolver
            if sym_data and sym_data.get("resolved_name"):
                resolved_name = sym_data["resolved_name"]
                result["display_name"] = resolved_name
                result["qualified_name"] = self._build_qualified_name(resolved_name, file_path)
                result["kind"] = "variable"
                result["category"] = "local"
                return result
            else:
                # Return None to indicate this shouldn't be cached
                return None
        
        # Try SymbolNameResolver first
        if name_resolver and HAS_SYMBOL_NAME_RESOLVER:
            try:
                resolved = name_resolver.resolve(symbol_id)
                if resolved:
                    result["display_name"] = resolved.display_name
                    result["qualified_name"] = resolved.qualified_name
                    result["kind"] = resolved.kind.value if hasattr(resolved.kind, 'value') else str(resolved.kind)
                    result["category"] = resolved.category.value if hasattr(resolved.category, 'value') else str(resolved.category)
                    return result
            except Exception as e:
                print(f"[TemporalSCIP] Name resolver failed for {symbol_id}: {e}", file=sys.stderr)
        
        # Fallback to sym_data if available
        if sym_data:
            result["display_name"] = sym_data.get("display_name", "")
            doc_list = sym_data.get("documentation", [])
            if isinstance(doc_list, list):
                result["documentation"] = "\n".join(doc_list)
            else:
                result["documentation"] = str(doc_list) if doc_list else ""
            result["signature"] = sym_data.get("signature_documentation", "")
        
        # Final fallback: extract from symbol ID
        if not result["display_name"]:
            result["display_name"] = self._extract_display_name(symbol_id)
        
        if not result["qualified_name"]:
            result["qualified_name"] = self._build_qualified_name(symbol_id, file_path)
        
        if result["kind"] == "unknown":
            result["kind"] = self._determine_kind_from_symbol(symbol_id)
        
        return result
    
    def _build_qualified_name(self, symbol_id: str, file_path: str) -> str:
        """Build a qualified name from symbol ID and file path."""
        # Convert file path to module-like name
        module = file_path.replace("/", ".").replace(".py", "").replace(".ts", "").replace(".js", "")
        display_name = self._extract_display_name(symbol_id)
        
        if module and display_name:
            return f"{module}.{display_name}"
        return display_name or symbol_id
    
    def _determine_kind_from_symbol(self, symbol_id: str) -> str:
        """Determine symbol kind from SCIP symbol string."""
        if "()" in symbol_id or "()." in symbol_id:
            if "#" in symbol_id:
                return "method"
            return "function"
        elif "#" in symbol_id:
            return "class"
        elif symbol_id.endswith("/"):
            return "module"
        return "variable"
    
    async def _persist_resolved_names(self, commit_hash: str, resolved_names: Dict[str, Dict[str, Any]]):
        """Persist resolved names to storage for caching."""
        try:
            if self.store:
                # Use the new resolved names storage methods
                await self.store.save_resolved_names(self.repo_id, commit_hash, resolved_names)
        except Exception as e:
            print(f"[TemporalSCIP] Failed to persist resolved names: {e}", file=sys.stderr)
            
    async def _extract_all_symbol_snapshots(
        self,
        indexed_commits: Dict[str, IndexedCommit]
    ):
        """
        Extract complete symbol snapshots from all indexed commits.
        
        This populates the symbols dict in each IndexedCommit with
        SymbolSnapshot objects extracted from the SCIP index.
        """
        for commit_hash, indexed_commit in indexed_commits.items():
            # Symbols are already extracted during IndexedCommit creation
            # via _extract_symbols_from_index, so this is a no-op unless
            # we need additional processing
            
            if not indexed_commit.symbols and indexed_commit.index:
                # Re-extract if symbols weren't populated
                indexed_commit.symbols = self._extract_symbols_from_index(
                    indexed_commit.index,
                    commit_hash
                )
            
            # Also ensure dependencies are extracted
            if not indexed_commit.dependencies and indexed_commit.index:
                indexed_commit.dependencies = self._extract_dependencies_from_index(
                    indexed_commit.index,
                    commit_hash
                )
        
        print(f"[TemporalSCIP] Extracted symbols from {len(indexed_commits)} indexed commits", file=sys.stderr)

    def _extract_dependencies_from_index(
        self,
        index: Dict[str, Any],
        commit_hash: str
    ) -> List[DependencyEdge]:
        """Extract dependency edges from a SCIP index with tree-sitter enrichment."""
        import sys
        from collections import Counter

        dependencies = []
        seen_edges: Set[Tuple[str, str, str]] = set()

        # Get name resolver for human-friendly names
        name_resolver = self._get_name_resolver(index) if HAS_SYMBOL_NAME_RESOLVER else None

        # Cache resolved names from the index
        cached_resolved_names = index.get("_resolved_names", {})

        # Initialize tree-sitter AST cache for syntactic context classification
        enrichment_telemetry = EnrichmentTelemetry()
        ast_cache = FileASTCache(max_size=8, telemetry=enrichment_telemetry)
        repo_root = self.repo_path

        # SCIP role bits
        ROLE_DEFINITION = 1 << 0       # 1
        ROLE_IMPORT = 1 << 1           # 2
        ROLE_WRITE_ACCESS = 1 << 2     # 4
        ROLE_READ_ACCESS = 1 << 3      # 8

        # =========================================================================
        # Build a map of (file_path) -> list of definitions with FULL SCIP IDs
        # =========================================================================
        definitions_by_file: Dict[str, List[Dict[str, Any]]] = {}
        
        for doc in index.get("documents", []):
            file_path = doc.get("relative_path", "")
            file_defs = []
            
            for occ in doc.get("occurrences", []):
                symbol_id = occ.get("symbol", "")
                if not symbol_id:
                    continue
                
                # Skip local variables - they're not architectural
                if symbol_id.startswith("local "):
                    continue

                # Skip bare-name symbols — no namespace qualification
                if '`' not in symbol_id:
                    continue

                roles = occ.get("symbol_roles", 0)
                is_definition = (roles & ROLE_DEFINITION) != 0

                if is_definition:
                    range_data = occ.get("range", [0, 0, 0])
                    start_line = range_data[0] if range_data else 0
                    # For end_line, use enclosing_range if available, else estimate
                    enclosing = occ.get("enclosing_range", [])
                    if enclosing and len(enclosing) >= 3:
                        end_line = enclosing[2]
                    else:
                        end_line = start_line + 100  # Rough estimate
                    
                    file_defs.append({
                        "symbol": symbol_id,  # FULL SCIP ID
                        "start_line": start_line,
                        "end_line": end_line
                    })
            
            # Sort by start line DESCENDING so we find most specific enclosing symbol first
            file_defs.sort(key=lambda d: d["start_line"], reverse=True)
            definitions_by_file[file_path] = file_defs

        # DEBUG: Log what we built
        total_defs = sum(len(defs) for defs in definitions_by_file.values())
        print(f"[DepExtract] Built definitions_by_file: {len(definitions_by_file)} files, {total_defs} definitions", 
              file=sys.stderr)
        
        # Sample some definitions to see their format
        for file_path, defs in list(definitions_by_file.items())[:2]:
            if defs:
                print(f"[DepExtract] Sample def from {file_path}: {defs[0]['symbol'][:80]}...", file=sys.stderr)

        # Initialize counters
        stats = Counter()
        previous_file_path = None

        documents = index.get("documents", [])

        for doc in documents:
            file_path = doc.get("relative_path", "")
            file_definitions = definitions_by_file.get(file_path, [])

            # Evict previous file from AST cache when moving to next document
            if previous_file_path and previous_file_path != file_path:
                ast_cache.evict(previous_file_path)
            previous_file_path = file_path
            
            for occ in doc.get("occurrences", []):
                stats['total_occs'] += 1
                symbol_id = occ.get("symbol", "")

                if not symbol_id:
                    stats['no_symbol'] += 1
                    continue

                # Skip local variables
                if symbol_id.startswith("local "):
                    stats['local_skipped'] += 1
                    continue

                # Skip bare-name symbols (no backtick qualifier).
                # These are local variables that SCIP indexers emit without
                # `local` prefix. Bare names like `match`, `config` cause
                # false cross-file edges when they collide with identically-
                # named symbols in other files (especially cross-language).
                if '`' not in symbol_id:
                    stats['bare_name_skipped'] += 1
                    continue

                roles = occ.get("symbol_roles", 0)
                is_definition = (roles & ROLE_DEFINITION) != 0

                if is_definition:
                    stats['definitions'] += 1
                    continue  # Skip definitions, we want references

                # Check for reference roles
                is_reference = (
                    roles == 0 or
                    bool(roles & ROLE_READ_ACCESS) or
                    bool(roles & ROLE_WRITE_ACCESS)
                )
                is_import = bool(roles & ROLE_IMPORT)

                if not (is_reference or is_import):
                    stats['not_reference'] += 1
                    continue

                stats['references'] += 1

                # =========================================================================
                # Find enclosing symbol using FULL SCIP ID
                # =========================================================================
                range_data = occ.get("range", [0, 0, 0])
                occ_line = range_data[0] if range_data else 0
                occ_col = range_data[1] if isinstance(range_data, list) and len(range_data) >= 2 else None

                # Determine dependency type via tree-sitter AST context
                if is_import:
                    dep_type = "import"
                elif occ_col is not None:
                    parsed_file = ast_cache.get_or_parse(file_path, repo_root)
                    if parsed_file is not None:
                        ctx = classify_syntactic_context(
                            parsed_file, occ_line, occ_col,
                            telemetry=enrichment_telemetry,
                        )
                        dep_type = resolve_edge_type(ctx, symbol_id, roles)
                    else:
                        dep_type = "call"
                else:
                    dep_type = "call"
                
                source_symbol = self._find_enclosing_symbol_scip_id(
                    file_definitions,
                    occ_line,
                    file_path
                )
                
                if not source_symbol:
                    # Fallback to module-level SCIP ID
                    source_symbol = self._make_module_symbol_id(file_path)
                    stats['fallback_to_module'] += 1
                
                # Cross-language safety net: skip edges where source file
                # and target symbol belong to different language families.
                # E.g., a TypeScript file should not reference Python symbols.
                _src_is_ts = file_path.endswith(('.ts', '.tsx', '.js', '.jsx'))
                _src_is_py = file_path.endswith('.py')
                _tgt_is_ts = symbol_id.startswith('scip-typescript ')
                _tgt_is_py = symbol_id.startswith('scip-python ')
                if (_src_is_ts and _tgt_is_py) or (_src_is_py and _tgt_is_ts):
                    stats['cross_lang_skipped'] += 1
                    continue

                # Create unique edge key using SCIP IDs
                edge_key = (source_symbol, symbol_id, dep_type)
                if edge_key in seen_edges:
                    stats['duplicate_edges'] += 1
                    continue
                seen_edges.add(edge_key)

                # Resolve target name for display
                target_resolved = cached_resolved_names.get(symbol_id, {})
                if not target_resolved and name_resolver and HAS_SYMBOL_NAME_RESOLVER:
                    try:
                        resolved = name_resolver.resolve(symbol_id)
                        if resolved:
                            target_resolved = {
                                "display_name": resolved.display_name,
                                "qualified_name": resolved.qualified_name,
                                "category": resolved.category.value if hasattr(resolved.category, 'value') else str(resolved.category)
                            }
                    except Exception:
                        pass
                
                edge = DependencyEdge(
                    source_symbol=source_symbol,  # FULL SCIP ID
                    target_symbol=symbol_id,      # FULL SCIP ID
                    dependency_type=dep_type,
                    first_seen=commit_hash,
                    last_seen=commit_hash,
                    is_active=True,
                    source_file=file_path,
                    target_display_name=target_resolved.get("display_name", ""),
                    target_qualified_name=target_resolved.get("qualified_name", ""),
                    target_category=target_resolved.get("category", "")
                )
                
                dependencies.append(edge)
        
        print(f"[TemporalSCIP] _extract_dependencies for {commit_hash[:8]}:", file=sys.stderr)
        print(f"[TemporalSCIP]   - Total occurrences: {stats['total_occs']}", file=sys.stderr)
        print(f"[TemporalSCIP]   - Definitions: {stats['definitions']}", file=sys.stderr)
        print(f"[TemporalSCIP]   - References: {stats['references']}", file=sys.stderr)
        print(f"[TemporalSCIP]   - Local vars skipped: {stats['local_skipped']}", file=sys.stderr)
        print(f"[TemporalSCIP]   - Bare names skipped: {stats['bare_name_skipped']}", file=sys.stderr)
        print(f"[TemporalSCIP]   - Cross-lang skipped: {stats['cross_lang_skipped']}", file=sys.stderr)
        print(f"[TemporalSCIP]   - Fallback to module: {stats['fallback_to_module']}", file=sys.stderr)
        print(f"[TemporalSCIP]   - Unique edges: {len(dependencies)}", file=sys.stderr)

        # Log edge type distribution from tree-sitter enrichment
        edge_type_counts = Counter(e.dependency_type for e in dependencies)
        print(f"[TemporalSCIP]   - Edge type distribution:", file=sys.stderr)
        for etype, count in edge_type_counts.most_common():
            print(f"[TemporalSCIP]       {etype}: {count}", file=sys.stderr)

        # Cleanup AST cache
        ast_cache.clear()

        # DEBUG: Sample some edge source symbols to verify format
        if dependencies:
            sample_sources = [e.source_symbol for e in dependencies[:5]]
            print(f"[TemporalSCIP]   - Sample source symbols:", file=sys.stderr)
            for src in sample_sources:
                print(f"[TemporalSCIP]       {src[:70]}...", file=sys.stderr)

        return dependencies
    
    async def _track_dependency_evolution(
        self,
        commits: List[str],
        indexed_commits: Dict[str, IndexedCommit]
    ) -> Tuple[IncrementalDependencyGraph, List[Dict]]:
        """
        Track how dependencies evolved across all commits.

        For N=1 commit, this builds a single snapshot graph (no deltas),
        because dependencies exist within a single commit.
        
        For N>=2 commits, builds snapshots + deltas (incremental evolution).
        
        Returns:
            Tuple of (latest graph, evolution events list)
        """
        print(
            f"[TemporalSCIP] _track_dependency_evolution: Processing {len(commits)} commits",
            file=sys.stderr
        )

        evolution: List[Dict] = []
        current_graph: Optional[IncrementalDependencyGraph] = None

        if not commits:
            # Return an empty snapshot
            current_graph = create_incremental_graph(commit_hash="")
            return current_graph, evolution

        # -----------------------------
        # Single-commit snapshot path
        # -----------------------------
        if len(commits) == 1:
            commit_hash = commits[0]
            indexed = indexed_commits.get(commit_hash)

            current_graph = create_incremental_graph(commit_hash=commit_hash, base_graph=None)

            if indexed:
                filtered_symbols, filtered_deps = self._filter_symbols_and_dependencies(
                    indexed.symbols,
                    indexed.dependencies
                )

                # If we have a graph manager, use the standardized builder (and persistence)
                if self._commit_graph_manager:
                    current_graph = await self._commit_graph_manager.build_graph_from_scratch(
                        commit_hash=commit_hash,
                        symbols=filtered_symbols,
                        dependencies=filtered_deps
                    )
                else:
                    # In-memory build
                    for sym_id, snap in filtered_symbols.items():
                        current_graph._graph.add_symbol(
                            symbol_id=sym_id,
                            name=snap.name,
                            kind=snap.kind,
                            file_path=snap.file_path,
                            line_number=snap.line_number,
                            category=snap.kind,
                            visibility=snap.visibility,
                            documentation=snap.documentation or "",
                            qualified_name=snap.qualified_name or "",
                            module_path=getattr(snap, "module_path", "") or ""
                        )

                    for edge in filtered_deps:
                        source_file = getattr(edge, "source_file", "") or ""
                        source_line = getattr(edge, "source_line", 0) or 0
                        current_graph._graph.add_dependency(
                            source_symbol=edge.source_symbol,
                            target_symbol=edge.target_symbol,
                            dependency_type=edge.dependency_type,
                            source_file=source_file,
                            source_line=source_line
                        )

            evolution.append({
                "commit": commit_hash,
                "nodes": current_graph.total_nodes,
                "edges": current_graph.total_edges,
            })

            # Store references for downstream queries
            self._current_commit_graph = current_graph
            self._nx_dependency_graph = current_graph._graph

            print(
                f"[TemporalSCIP] _track_dependency_evolution: Single commit snapshot: "
                f"{current_graph.total_nodes} nodes, {current_graph.total_edges} edges",
                file=sys.stderr
            )
            return current_graph, evolution

        # -----------------------------
        # Multi-commit path
        # -----------------------------
        prev_graph: Optional[IncrementalDependencyGraph] = None

        for i, commit_hash in enumerate(commits):
            indexed = indexed_commits.get(commit_hash)
            if not indexed:
                continue

            filtered_symbols, filtered_deps = self._filter_symbols_and_dependencies(
                indexed.symbols,
                indexed.dependencies
            )

            if i == 0:
                # First commit - build from scratch
                if self._commit_graph_manager:
                    current_graph = await self._commit_graph_manager.build_graph_from_scratch(
                        commit_hash=commit_hash,
                        symbols=filtered_symbols,
                        dependencies=filtered_deps
                    )
                else:
                    current_graph = create_incremental_graph(commit_hash=commit_hash, base_graph=None)
                    for sym_id, snap in filtered_symbols.items():
                        current_graph._graph.add_symbol(
                            symbol_id=sym_id,
                            name=snap.name,
                            kind=snap.kind,
                            file_path=snap.file_path,
                            line_number=snap.line_number,
                            category=snap.kind,
                            visibility=snap.visibility,
                            documentation=snap.documentation or "",
                            qualified_name=snap.qualified_name or "",
                            module_path=getattr(snap, "module_path", "") or ""
                        )
                    for edge in filtered_deps:
                        source_file = getattr(edge, "source_file", "") or ""
                        source_line = getattr(edge, "source_line", 0) or 0
                        current_graph._graph.add_dependency(
                            source_symbol=edge.source_symbol,
                            target_symbol=edge.target_symbol,
                            dependency_type=edge.dependency_type,
                            source_file=source_file,
                            source_line=source_line
                        )
            else:
                # Subsequent commits - build incrementally
                prev_commit = commits[i - 1]
                prev_indexed = indexed_commits.get(prev_commit)

                if prev_indexed:
                    prev_symbols, prev_deps = self._filter_symbols_and_dependencies(
                        prev_indexed.symbols,
                        prev_indexed.dependencies
                    )

                    delta = self._compute_graph_delta_from_filtered(
                        prev_commit=prev_commit,
                        prev_symbols=prev_symbols,
                        prev_deps=prev_deps,
                        curr_commit=commit_hash,
                        curr_symbols=filtered_symbols,
                        curr_deps=filtered_deps
                    )

                    if self._commit_graph_manager:
                        current_graph = await self._commit_graph_manager.build_graph_incrementally(
                            commit_hash=commit_hash,
                            base_commit=prev_commit,
                            delta=delta
                        )
                    else:
                        # In-memory incremental fallback
                        base = prev_graph._graph if prev_graph else None
                        current_graph = create_incremental_graph(commit_hash=commit_hash, base_graph=base)
                        if delta.has_changes:
                            current_graph.apply_delta(delta)
                else:
                    # No previous indexed commit - build from scratch
                    if self._commit_graph_manager:
                        current_graph = await self._commit_graph_manager.build_graph_from_scratch(
                            commit_hash=commit_hash,
                            symbols=filtered_symbols,
                            dependencies=filtered_deps
                        )
                    else:
                        current_graph = create_incremental_graph(commit_hash=commit_hash, base_graph=None)
                        for sym_id, snap in filtered_symbols.items():
                            current_graph._graph.add_symbol(
                                symbol_id=sym_id,
                                name=snap.name,
                                kind=snap.kind,
                                file_path=snap.file_path,
                                line_number=snap.line_number,
                                category=snap.kind,
                                visibility=snap.visibility,
                                documentation=snap.documentation or "",
                                qualified_name=snap.qualified_name or "",
                                module_path=getattr(snap, "module_path", "") or ""
                            )
                        for edge in filtered_deps:
                            source_file = getattr(edge, "source_file", "") or ""
                            source_line = getattr(edge, "source_line", 0) or 0
                            current_graph._graph.add_dependency(
                                source_symbol=edge.source_symbol,
                                target_symbol=edge.target_symbol,
                                dependency_type=edge.dependency_type,
                                source_file=source_file,
                                source_line=source_line
                            )

            if current_graph:
                evolution.append({
                    "commit": commit_hash,
                    "nodes": current_graph.total_nodes,
                    "edges": current_graph.total_edges,
                })

            prev_graph = current_graph

        # Store references for downstream queries
        self._current_commit_graph = current_graph
        if current_graph:
            self._nx_dependency_graph = current_graph._graph

        # ── Package Discovery ──────────────────────────────────────────
        # Build the package-level graph on top of the final symbol graph.
        # This is done once on the latest commit's graph, not per-commit.
        if current_graph and self._nx_dependency_graph:
            try:
                from services.graph.package_discovery import discover_packages_and_build_graph_data
                repo_root = self.repo_path
                if repo_root and os.path.isdir(repo_root):
                    package_data = discover_packages_and_build_graph_data(
                        graph=self._nx_dependency_graph,
                        source_root=repo_root,
                    )
                    self._nx_dependency_graph.build_package_graph(package_data)
                    print(
                        f"[TemporalSCIP] Package discovery: "
                        f"{self._nx_dependency_graph.package_count} packages, "
                        f"{self._nx_dependency_graph.package_edge_count} cross-package edges",
                        file=sys.stderr
                    )
            except Exception as e:
                print(f"[TemporalSCIP] Package discovery failed: {e}", file=sys.stderr)

        print(
            f"[TemporalSCIP] _track_dependency_evolution: Complete!",
            file=sys.stderr
        )
        if current_graph:
            print(
                f"[TemporalSCIP]   Latest graph: {current_graph.total_nodes} nodes, "
                f"{current_graph.total_edges} edges",
                file=sys.stderr
            )
        print(f"[TemporalSCIP]   Evolution events: {len(evolution)}", file=sys.stderr)

        return current_graph, evolution

    def _find_enclosing_symbol_scip_id(
        self,
        definitions: List[Dict],
        line: int,
        file_path: str
    ) -> Optional[str]:
        """
        Find the enclosing symbol's FULL SCIP ID for a given line.
        
        Args:
            definitions: List of dicts with 'symbol' (FULL SCIP ID), 'start_line', 'end_line'
            line: The line number to find enclosing symbol for
            file_path: File path for debugging
            
        Returns:
            Full SCIP symbol ID of the enclosing definition, or None
        """
        # definitions should be sorted by start_line descending
        for defn in definitions:
            if defn["start_line"] <= line:
                symbol_id = defn["symbol"]
                
                # Skip parameters - they have ().(paramName) at end
                if "().(" in symbol_id:
                    continue
                    
                # Skip variables - they end with . but have no () or #
                # Pattern: /varName. without () or #
                if symbol_id.endswith(".") and "#" not in symbol_id and "()" not in symbol_id:
                    # But allow modules which end with /
                    if not symbol_id.rstrip().endswith("/"):
                        continue
                
                # This should be a class, function, method, or module
                return symbol_id
        
        return None

    def _make_module_symbol_id(self, file_path: str) -> str:
        """
        Create a SCIP-style module symbol ID from a file path.

        Args:
            file_path: e.g., "src/utils/helper.py" or "src/mcp/protocol.ts"

        Returns:
            e.g., "scip-python python . 1.0.0 `src.utils.helper`/"
        """
        _TS_EXTENSIONS = ('.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs')

        # Convert file path to module path
        module_path = file_path.replace("/", ".").replace("\\", ".")
        if module_path.endswith(".py"):
            module_path = module_path[:-3]
        else:
            for ext in _TS_EXTENSIONS:
                if module_path.endswith(ext):
                    module_path = module_path[:-len(ext)]
                    break

        # Remove leading dots
        module_path = module_path.lstrip(".")

        # Detect language from file extension
        if any(file_path.endswith(ext) for ext in _TS_EXTENSIONS):
            return f"scip-typescript npm . 0.0.0 `{module_path}`/"

        return f"scip-python python . 1.0.0 `{module_path}`/"

    
    def _find_enclosing_symbol(
        self,
        definitions: List[Dict],
        line: int,
        file_path: str
    ) -> str:
        """Find the enclosing symbol for a given line."""
        for defn in definitions:
            if defn["start_line"] <= line:
                return defn["symbol"]
        
        # Fallback: use file as module
        module = file_path.replace("/", ".").replace(".py", "")
        return f"{module}.<module>"
    
    # ============== Query Dependencies from Graph ==============
    
    def get_symbol_dependencies(self, symbol_id: str) -> List[str]:
        """
        Get dependencies for a symbol by querying the NetworkX graph.
        
        This replaces the old _extract_symbol_dependencies method.
        Dependencies are now stored in the graph, not in each snapshot.
        """
        if not self._nx_dependency_graph:
            return []
        
        return self._nx_dependency_graph.get_dependencies(symbol_id)
    
    def get_symbol_dependents(self, symbol_id: str) -> List[str]:
        """
        Get dependents for a symbol by querying the NetworkX graph.
        
        This replaces storing dependents in each snapshot.
        """
        if not self._nx_dependency_graph:
            return []
        
        return self._nx_dependency_graph.get_dependents(symbol_id)
    
    def get_symbol_dependencies_detailed(self, symbol_id: str) -> List[str]:
        """
        Get dependencies for a symbol from the graph.

        Returns list of symbol IDs that this symbol depends on.
        """
        if not self._nx_dependency_graph:
            return []

        return self._nx_dependency_graph.get_dependencies(symbol_id)

    def get_symbol_dependents_detailed(self, symbol_id: str) -> List[str]:
        """
        Get dependents for a symbol from the graph.

        Returns list of symbol IDs that depend on this symbol.
        """
        if not self._nx_dependency_graph:
            return []

        return self._nx_dependency_graph.get_dependents(symbol_id)
    
    def enrich_snapshot_with_dependencies(
        self,
        snapshot: SymbolSnapshot
    ) -> SymbolSnapshot:
        """
        Enrich a snapshot with dependency information from the graph.
        
        This is called on-demand when dependency info is needed,
        rather than storing it redundantly in every snapshot.
        """
        if self._nx_dependency_graph:
            # Get dependency display names (get_dependencies returns list of symbol IDs)
            dep_ids = self._nx_dependency_graph.get_dependencies(snapshot.symbol_id)
            snapshot.dependencies = [
                self._nx_dependency_graph.get_display_name(dep_id) or dep_id
                for dep_id in dep_ids
            ]

            # Get dependent display names (get_dependents returns list of symbol IDs)
            dependent_ids = self._nx_dependency_graph.get_dependents(snapshot.symbol_id)
            snapshot.dependents = [
                self._nx_dependency_graph.get_display_name(dep_id) or dep_id
                for dep_id in dependent_ids
            ]
        
        return snapshot
    
    # ============== On-Demand Dependency Enrichment ==============
    
    def get_symbol_snapshot_with_dependencies(
        self,
        symbol_id: str,
        commit_hash: Optional[str] = None
    ) -> Optional[SymbolSnapshot]:
        """
        Get a symbol snapshot with dependencies populated from the graph.
        
        This is the primary method to use when you need dependency info.
        It queries the NetworkX graph on-demand rather than storing
        redundant data in every snapshot.
        
        Args:
            symbol_id: The symbol to look up
            commit_hash: Optional commit (uses latest if not specified)
            
        Returns:
            SymbolSnapshot with dependencies/dependents populated, or None
        """
        # Find the snapshot
        snapshot = None
        
        if commit_hash and commit_hash in self._indexed_commits:
            indexed = self._indexed_commits.get(commit_hash)
            if indexed and symbol_id in indexed.symbols:
                snapshot = indexed.symbols[symbol_id]
        else:
            # Search in timelines for current state
            timeline = self._symbol_timelines.get(symbol_id)
            if timeline and timeline.changes:
                last_change = timeline.changes[-1]
                snapshot = last_change.after or last_change.before
        
        if not snapshot:
            return None
        
        # Enrich with dependencies from graph
        return self.enrich_snapshot_with_dependencies(snapshot)
    
    def enrich_snapshot_with_dependencies(
        self,
        snapshot: SymbolSnapshot
    ) -> SymbolSnapshot:
        """
        Enrich a snapshot with dependency information from the graph.
        
        This is called on-demand when dependency info is needed,
        rather than storing it redundantly in every snapshot.
        
        Args:
            snapshot: The snapshot to enrich
            
        Returns:
            The same snapshot with dependencies/dependents populated
        """
        if not self._nx_dependency_graph:
            return snapshot

        # Get dependency display names from graph (get_dependencies returns list of symbol IDs)
        dep_ids = self._nx_dependency_graph.get_dependencies(snapshot.symbol_id)
        snapshot.dependencies = [
            self._nx_dependency_graph.get_display_name(dep_id) or dep_id
            for dep_id in dep_ids
        ]

        # Get dependent display names from graph (get_dependents returns list of symbol IDs)
        dependent_ids = self._nx_dependency_graph.get_dependents(snapshot.symbol_id)
        snapshot.dependents = [
            self._nx_dependency_graph.get_display_name(dep_id) or dep_id
            for dep_id in dependent_ids
        ]

        return snapshot
    
    def get_enriched_timeline(
        self,
        symbol_id: str
    ) -> Optional[SymbolTimeline]:
        """
        Get a timeline with all snapshots enriched with dependencies.
        
        Args:
            symbol_id: The symbol to look up
            
        Returns:
            SymbolTimeline with enriched snapshots, or None
        """
        timeline = self._symbol_timelines.get(symbol_id)
        if not timeline:
            return None
        
        # Enrich each change's before/after snapshots
        for change in timeline.changes:
            if change.before:
                self.enrich_snapshot_with_dependencies(change.before)
            if change.after:
                self.enrich_snapshot_with_dependencies(change.after)
        
        return timeline
        
    async def get_symbol_evolution(
        self,
        symbol_name: str,
        include_usages: bool = True
    ) -> Optional[Dict[str, Any]]:
        """
        Get the evolution history of a symbol by name.
        
        This method searches for a symbol by display name and returns
        its complete timeline with optional dependency information.
        
        Args:
            symbol_name: The human-friendly name of the symbol to look up
            include_usages: Whether to include dependency/usage information
            
        Returns:
            Dictionary with evolution data, or None if symbol not found
        """
        # Load from storage if timelines are empty
        if not self._symbol_timelines and self.store:
            await self._load_analysis_state()
    
        # Find symbol by name in timelines
        symbol_id = None
        timeline = None
        
        for sym_id, tl in self._symbol_timelines.items():
            if tl.current_name == symbol_name or symbol_name in sym_id:
                symbol_id = sym_id
                timeline = tl
                break
        
        if not timeline:
            return None
        
        # Build evolution result
        result = {
            "symbol_id": symbol_id,
            "name": timeline.current_name,
            "first_seen": timeline.first_seen_commit,
            "last_modified": timeline.last_modified_commit,
            "total_modifications": timeline.total_modifications,
            "stability_score": timeline.stability_score,
            "purpose": timeline.purpose_summary,
            "evolution_narrative": timeline.evolution_narrative,
            "changes": []
        }
        
        # Add change history
        for change in timeline.changes:
            change_info = {
                "commit": change.commit_hash,
                "type": change.change_type.value if hasattr(change.change_type, 'value') else str(change.change_type),
                "message": change.commit_message,
                "author": change.author,
                "timestamp": change.timestamp.isoformat() if change.timestamp else None,
                "breaking_risk": change.risk_level.value if hasattr(change.risk_level, 'value') else str(change.risk_level)
            }
            
            if change.signature_diff:
                change_info["signature_diff"] = change.signature_diff
            
            result["changes"].append(change_info)
        
        # Add usage/dependency information if requested
        if include_usages and self._nx_dependency_graph:
            # Get dependencies (what this symbol uses) - returns list of symbol IDs
            dep_ids = self._nx_dependency_graph.get_dependencies(symbol_id)
            result["dependencies"] = [
                {
                    "symbol": dep_id,
                    "name": self._nx_dependency_graph.get_display_name(dep_id) or dep_id,
                    "type": "dependency"
                }
                for dep_id in dep_ids
            ]

            # Get dependents (what uses this symbol) - returns list of symbol IDs
            dependent_ids = self._nx_dependency_graph.get_dependents(symbol_id)
            result["usages"] = [
                {
                    "symbol": dep_id,
                    "name": self._nx_dependency_graph.get_display_name(dep_id) or dep_id,
                    "type": "usage"
                }
                for dep_id in dependent_ids
            ]
            
            # Get impact analysis
            impact = self._nx_dependency_graph.analyze_impact(symbol_id)
            # Note: transitive_dependents already includes direct dependents (BFS from root)
            result["impact"] = {
                "risk_level": impact.risk_level,
                "risk_score": impact.risk_score,
                "total_affected": impact.transitive_dependents,
                "direct_dependents": impact.direct_dependents,
                "affected_files": impact.affected_files[:10]  # Limit for output
            }
        
        return result
    
    # ============== LLM-Friendly Output Methods ==============
    
    def get_symbol_summary_for_llm(self, symbol_name: str) -> str:
        """
        Generate an LLM-friendly summary of a symbol with dependencies.
        
        This queries the NetworkX graph and formats for LLM consumption.
        """
        # Find symbol
        symbol_id = None
        timeline = None
        
        for sym_id, tl in self._symbol_timelines.items():
            if tl.current_name == symbol_name or symbol_name in sym_id:
                symbol_id = sym_id
                timeline = tl
                break
        
        if not symbol_id:
            return f"Symbol `{symbol_name}` not found in the codebase."
        
        # Get latest snapshot and enrich
        snapshot = None
        if timeline and timeline.changes:
            last_change = timeline.changes[-1]
            snapshot = last_change.after or last_change.before
            if snapshot:
                snapshot = self.enrich_snapshot_with_dependencies(snapshot)
        
        # Build summary
        lines = [f"# Symbol: `{timeline.current_name}`\n"]
        
        if snapshot:
            lines.append(f"- **Kind:** {snapshot.kind}")
            lines.append(f"- **File:** `{snapshot.file_path}:{snapshot.line_number}`")
            lines.append(f"- **Visibility:** {snapshot.visibility}")
            if snapshot.signature:
                lines.append(f"- **Signature:** `{snapshot.signature}`")
        
        lines.append(f"- **Stability Score:** {timeline.stability_score:.2f}")
        lines.append(f"- **Total Modifications:** {timeline.total_modifications}")
        lines.append("")
        
        # Dependencies from enriched snapshot
        if snapshot and snapshot.dependencies:
            lines.append("## Dependencies (uses)")
            for dep in snapshot.dependencies[:10]:
                lines.append(f"- `{dep}`")
            if len(snapshot.dependencies) > 10:
                lines.append(f"- ... and {len(snapshot.dependencies) - 10} more")
            lines.append("")
        
        # Dependents from enriched snapshot
        if snapshot and snapshot.dependents:
            lines.append("## Dependents (used by)")
            for dep in snapshot.dependents[:10]:
                lines.append(f"- `{dep}`")
            if len(snapshot.dependents) > 10:
                lines.append(f"- ... and {len(snapshot.dependents) - 10} more")
            lines.append("")
        
        # Also delegate to graph for detailed output
        if self._nx_dependency_graph:
            lines.append("## Detailed Dependency Analysis")
            lines.append(self._nx_dependency_graph.to_llm_dependency_list(symbol_id))
        
        return "\n".join(lines)
    
    def get_dependency_summary_for_llm(self, symbol_id: str) -> str:
        """
        Generate an LLM-friendly summary of a symbol's dependencies.
        
        Delegates to NetworkX graph for the actual output.
        """
        if not self._nx_dependency_graph:
            return f"No dependency graph available for symbol `{symbol_id}`."
        
        return self._nx_dependency_graph.to_llm_dependency_list(symbol_id)
    
    def get_impact_summary_for_llm(self, symbol_id: str) -> str:
        """
        Generate an LLM-friendly impact analysis for a symbol.
        
        Delegates to NetworkX graph for the actual analysis.
        """
        if not self._nx_dependency_graph:
            return f"No dependency graph available for impact analysis of `{symbol_id}`."
        
        return self._nx_dependency_graph.to_llm_impact_summary(symbol_id)
    
    def get_graph_summary_for_llm(self, max_symbols: int = 20, max_deps: int = 30) -> str:
        """
        Generate an LLM-friendly summary of the entire dependency graph.
        """
        if not self._nx_dependency_graph:
            return "No dependency graph available."
        
        return self._nx_dependency_graph.to_llm_summary(max_symbols, max_deps)

    
    # ============== Semantic Delta Computation ==============
    
    async def _compute_all_semantic_deltas(
        self,
        commits: List[str],
        indexed_commits: Dict[str, IndexedCommit]
    ) -> List[SemanticDelta]:
        """Compute semantic deltas between all consecutive commits."""
        deltas = []
        
        for i in range(1, len(commits)):
            prev_commit = commits[i - 1]
            curr_commit = commits[i]
            
            if prev_commit in indexed_commits and curr_commit in indexed_commits:
                delta = self._compute_semantic_delta(
                    indexed_commits[prev_commit],
                    indexed_commits[curr_commit]
                )
                deltas.append(delta)
                self._dependency_evolution.append(delta)
        
        return deltas
    
    def _compute_semantic_delta(
        self,
        prev_commit: IndexedCommit,
        curr_commit: IndexedCommit
    ) -> SemanticDelta:
        """
        Compute the semantic delta between two consecutive commits.
        
        ARCHITECTURAL FOCUS: Only considers architectural symbols
        (class, function, method, module) - not parameters/variables.
        """
        import sys
        
        # Use all symbols — no architectural category restriction
        prev_arch_symbols = dict(prev_commit.symbols) if prev_commit.symbols else {}
        curr_arch_symbols = dict(curr_commit.symbols) if curr_commit.symbols else {}

        prev_ids = set(prev_arch_symbols.keys())
        curr_ids = set(curr_arch_symbols.keys())

        # DIAGNOSTIC: Log symbol set comparison
        print(f"[SemanticDelta] {prev_commit.commit_hash[:8]} -> {curr_commit.commit_hash[:8]}", file=sys.stderr)
        print(f"[SemanticDelta]   Prev symbols: {len(prev_commit.symbols)} total, {len(prev_ids)} included", file=sys.stderr)
        print(f"[SemanticDelta]   Curr symbols: {len(curr_commit.symbols)} total, {len(curr_ids)} architectural", file=sys.stderr)
        
        # Symbols added (new in current, not in previous)
        added_ids = curr_ids - prev_ids
        symbols_added = [curr_arch_symbols[sid] for sid in added_ids]
        print(f"[SemanticDelta]   Added: {len(added_ids)}", file=sys.stderr)
        
        # Symbols removed (in previous, not in current)
        removed_ids = prev_ids - curr_ids
        symbols_removed = [prev_arch_symbols[sid] for sid in removed_ids]
        print(f"[SemanticDelta]   Removed: {len(removed_ids)}", file=sys.stderr)
        
        # Symbols potentially modified (exist in both)
        common_ids = prev_ids & curr_ids
        symbols_modified: List[Tuple[SymbolSnapshot, SymbolSnapshot]] = []
        
        # DIAGNOSTIC: Count actual changes by type
        signature_changes = 0
        visibility_changes = 0
        file_changes = 0
        name_changes = 0
        doc_changes = 0
        
        for sid in common_ids:
            prev_snap = prev_arch_symbols[sid]
            curr_snap = curr_arch_symbols[sid]
            
            if self._symbol_changed(prev_snap, curr_snap):
                symbols_modified.append((prev_snap, curr_snap))
                
                # Track what changed for diagnostics
                if prev_snap.signature != curr_snap.signature:
                    signature_changes += 1
                if prev_snap.visibility != curr_snap.visibility:
                    visibility_changes += 1
                if prev_snap.file_path != curr_snap.file_path:
                    file_changes += 1
                if prev_snap.name != curr_snap.name:
                    name_changes += 1
                if prev_snap.documentation != curr_snap.documentation:
                    doc_changes += 1
        
        print(f"[SemanticDelta]   Common symbols: {len(common_ids)}", file=sys.stderr)
        print(f"[SemanticDelta]   Modified: {len(symbols_modified)}", file=sys.stderr)
        if symbols_modified:
            print(f"[SemanticDelta]     Signature: {signature_changes}, Visibility: {visibility_changes}", file=sys.stderr)
            print(f"[SemanticDelta]     File: {file_changes}, Name: {name_changes}, Doc: {doc_changes}", file=sys.stderr)
        
        # Sample a few symbols for debugging (but don't add to modified again!)
        if len(common_ids) > 0 and len(symbols_modified) == 0:
            sample_ids = list(common_ids)[:3]
            for sid in sample_ids:
                prev_snap = prev_arch_symbols[sid]
                curr_snap = curr_arch_symbols[sid]
                changed = self._symbol_changed(prev_snap, curr_snap)
                print(f"[SemanticDelta]   Sample '{prev_snap.name}': changed={changed}", file=sys.stderr)
                if prev_snap.signature != curr_snap.signature:
                    print(f"[SemanticDelta]     Sig: '{prev_snap.signature[:50]}' vs '{curr_snap.signature[:50]}'", file=sys.stderr)
        
        # Dependency changes
        prev_deps = {(e.source_symbol, e.target_symbol) for e in prev_commit.dependencies}
        curr_deps = {(e.source_symbol, e.target_symbol) for e in curr_commit.dependencies}
        
        deps_added = []
        for source, target in curr_deps - prev_deps:
            deps_added.append(DependencyEdge(
                source_symbol=source,
                target_symbol=target,
                dependency_type='reference',
                first_seen=curr_commit.commit_hash,
                last_seen=curr_commit.commit_hash
            ))
        
        deps_removed = []
        for source, target in prev_deps - curr_deps:
            deps_removed.append(DependencyEdge(
                source_symbol=source,
                target_symbol=target,
                dependency_type='reference',
                first_seen=prev_commit.commit_hash,
                last_seen=prev_commit.commit_hash,
                is_active=False
            ))
        
        # Detect breaking changes in this delta - only for architectural symbols
        breaking_changes = self._detect_breaking_in_delta(
            symbols_removed, symbols_modified, prev_commit, curr_commit
        )
        
        print(f"[SemanticDelta]   Breaking changes detected: {len(breaking_changes)}", file=sys.stderr)
        
        return SemanticDelta(
            from_commit=prev_commit.commit_hash,
            to_commit=curr_commit.commit_hash,
            symbols_added=symbols_added,
            symbols_removed=symbols_removed,
            symbols_modified=symbols_modified,
            dependencies_added=deps_added,
            dependencies_removed=deps_removed,
            breaking_changes=breaking_changes
        )
    
    def _detect_breaking_in_delta(
        self,
        removed: List[SymbolSnapshot],
        modified: List[Tuple[SymbolSnapshot, SymbolSnapshot]],
        prev_commit: IndexedCommit,
        curr_commit: IndexedCommit
    ) -> List[SymbolChange]:
        """
        Detect breaking changes within a single delta.
        
        Delegates to BreakingChangeDetector for consistent detection logic.
        """
        # Delegate to the breaking change detector
        return self.breaking_detector._detect_breaking_in_delta(
            removed=removed,
            modified=modified,
            prev_commit=prev_commit,
            curr_commit=curr_commit
        )
        
    # ============== Complete Timeline Building ==============
    
    async def _build_complete_timelines(
        self,
        commits: List[str],
        indexed_commits: Dict[str, "IndexedCommit"],
        deltas: List["SemanticDelta"]
    ) -> Dict[str, SymbolTimeline]:
        """
        Build complete symbol timelines from indexed commits.
        
        Args:
            commits: Ordered list of commits (oldest first)
            indexed_commits: Map of commit_hash -> IndexedCommit
            deltas: Semantic deltas between consecutive commits
            
        Returns:
            Map of symbol_id -> SymbolTimeline
        """
        timelines: Dict[str, SymbolTimeline] = {}
        previous_symbols: Dict[str, SymbolSnapshot] = {}
        
        for i, commit_hash in enumerate(commits):
            indexed = indexed_commits.get(commit_hash)
            if not indexed:
                continue
            
            current_symbols = indexed.symbols
            
            # For first commit (or when no previous symbols), initialize timelines
            if not previous_symbols:
                for sym_id, snapshot in current_symbols.items():
                    # Create initial CREATED change
                    initial_change = SymbolChange(
                        symbol_id=sym_id,
                        name=snapshot.name,
                        kind=snapshot.kind,
                        change_type=ChangeType.CREATED,
                        file_path=snapshot.file_path,
                        new_line=snapshot.line_number,
                        new_signature=snapshot.signature,
                        new_visibility=snapshot.visibility,
                        commit_hash=commit_hash,
                        before=None,
                        after=snapshot
                    )
                    
                    timelines[sym_id] = SymbolTimeline(
                        symbol_id=sym_id,
                        current_name=snapshot.name,
                        kind=snapshot.kind,
                        first_seen_commit=commit_hash,
                        last_modified_commit=commit_hash,
                        snapshots=[snapshot],
                        changes=[initial_change],
                        stability_score=1.0
                    )
                previous_symbols = current_symbols.copy()
                continue
            
            # For subsequent commits, use delta if available
            delta_index = i - 1
            delta = deltas[delta_index] if delta_index >= 0 and delta_index < len(deltas) else None
            
            if delta and delta.breaking_changes:
                # Apply delta-based changes
                self._apply_delta_to_timelines(timelines, delta, commit_hash)
                
                # Also update last_seen and add snapshots for symbols that still exist
                for sym_id, snapshot in current_symbols.items():
                    if sym_id in timelines:
                        timelines[sym_id].last_seen = commit_hash
                        # Only add snapshot if it's not already the last one
                        if not timelines[sym_id].snapshots or timelines[sym_id].snapshots[-1].commit_hash != commit_hash:
                            timelines[sym_id].snapshots.append(snapshot)
            else:
                # No delta available - compute changes manually
                self._compute_and_apply_changes(
                    timelines, 
                    previous_symbols, 
                    current_symbols, 
                    commit_hash
                )
            
            previous_symbols = current_symbols.copy()
        
        # Calculate stability scores
        for timeline in timelines.values():
            timeline.stability_score = self._calculate_stability_score(timeline)
        
        return timelines

    def _compute_and_apply_changes(
        self,
        timelines: Dict[str, SymbolTimeline],
        previous_symbols: Dict[str, SymbolSnapshot],
        current_symbols: Dict[str, SymbolSnapshot],
        commit_hash: str
    ) -> None:
        """
        Compute changes between previous and current symbols and apply to timelines.
        
        Used when no delta is available.
        """
        prev_ids = set(previous_symbols.keys())
        curr_ids = set(current_symbols.keys())
        
        # Deleted symbols
        for sym_id in prev_ids - curr_ids:
            prev_snap = previous_symbols[sym_id]
            if sym_id in timelines:
                change = SymbolChange(
                    symbol_id=sym_id,
                    name=prev_snap.name,
                    kind=prev_snap.kind,
                    change_type=ChangeType.DELETED,
                    file_path=prev_snap.file_path,
                    old_line=prev_snap.line_number,
                    old_signature=prev_snap.signature,
                    old_visibility=prev_snap.visibility,
                    commit_hash=commit_hash,
                    before=prev_snap,
                    after=None
                )
                timelines[sym_id].changes.append(change)
        
        # New symbols
        for sym_id in curr_ids - prev_ids:
            curr_snap = current_symbols[sym_id]
            change = SymbolChange(
                symbol_id=sym_id,
                name=curr_snap.name,
                kind=curr_snap.kind,
                change_type=ChangeType.CREATED,
                file_path=curr_snap.file_path,
                new_line=curr_snap.line_number,
                new_signature=curr_snap.signature,
                new_visibility=curr_snap.visibility,
                commit_hash=commit_hash,
                before=None,
                after=curr_snap
            )
            
            timelines[sym_id] = SymbolTimeline(
                symbol_id=sym_id,
                current_name=curr_snap.name,
                kind=curr_snap.kind,
                first_seen_commit=commit_hash,
                last_modified_commit=commit_hash,
                snapshots=[curr_snap],
                changes=[change],
                stability_score=1.0
            )
        
        # Modified symbols
        for sym_id in prev_ids & curr_ids:
            prev_snap = previous_symbols[sym_id]
            curr_snap = current_symbols[sym_id]
            
            if sym_id not in timelines:
                timelines[sym_id] = SymbolTimeline(
                    symbol_id=sym_id,
                    current_name=curr_snap.name,
                    kind=curr_snap.kind,
                    first_seen_commit=commit_hash,
                    last_modified_commit=commit_hash,
                    snapshots=[],
                    changes=[],
                    stability_score=1.0
                )
            
            timelines[sym_id].last_modified_commit = commit_hash
            timelines[sym_id].snapshots.append(curr_snap)
            
            # Detect changes
            change = self._detect_symbol_change(prev_snap, curr_snap, commit_hash)
            if change:
                timelines[sym_id].changes.append(change)

    def _detect_symbol_change(
        self,
        prev_snap: SymbolSnapshot,
        curr_snap: SymbolSnapshot,
        commit_hash: str
    ) -> Optional[SymbolChange]:
        """Detect what type of change occurred between two snapshots."""
        if prev_snap.signature != curr_snap.signature:
            return SymbolChange(
                symbol_id=curr_snap.symbol_id,
                name=curr_snap.name,
                kind=curr_snap.kind,
                change_type=ChangeType.SIGNATURE_CHANGED,
                file_path=curr_snap.file_path,
                old_line=prev_snap.line_number,
                new_line=curr_snap.line_number,
                old_signature=prev_snap.signature,
                new_signature=curr_snap.signature,
                commit_hash=commit_hash,
                before=prev_snap,
                after=curr_snap
            )
        elif prev_snap.visibility != curr_snap.visibility:
            return SymbolChange(
                symbol_id=curr_snap.symbol_id,
                name=curr_snap.name,
                kind=curr_snap.kind,
                change_type=ChangeType.VISIBILITY_CHANGED,
                file_path=curr_snap.file_path,
                old_line=prev_snap.line_number,
                new_line=curr_snap.line_number,
                old_visibility=prev_snap.visibility,
                new_visibility=curr_snap.visibility,
                commit_hash=commit_hash,
                before=prev_snap,
                after=curr_snap
            )
        elif prev_snap.file_path != curr_snap.file_path:
            return SymbolChange(
                symbol_id=curr_snap.symbol_id,
                name=curr_snap.name,
                kind=curr_snap.kind,
                change_type=ChangeType.MOVED,
                file_path=curr_snap.file_path,
                old_line=prev_snap.line_number,
                new_line=curr_snap.line_number,
                commit_hash=commit_hash,
                before=prev_snap,
                after=curr_snap
            )
        return None

    def _apply_delta_to_timelines(
        self,
        timelines: Dict[str, SymbolTimeline],
        delta: "SemanticDelta",
        commit_hash: str
    ) -> None:
        """
        Apply a semantic delta to existing timelines.
        
        Args:
            timelines: Existing timelines to update (modified in place)
            delta: Changes from previous commit
            commit_hash: Current commit hash
        """
        # Handle deleted symbols
        for snapshot in delta.symbols_removed:
            sym_id = snapshot.symbol_id
            if sym_id in timelines:
                change = SymbolChange(
                    symbol_id=sym_id,
                    name=snapshot.name,
                    kind=snapshot.kind,
                    change_type=ChangeType.DELETED,
                    file_path=snapshot.file_path,
                    old_line=snapshot.line_number,
                    old_signature=snapshot.signature,
                    old_visibility=snapshot.visibility,
                    commit_hash=commit_hash,
                    before=snapshot,
                    after=None
                )
                timelines[sym_id].changes.append(change)
        
        # Handle new symbols
        for snapshot in delta.symbols_added:
            sym_id = snapshot.symbol_id
            change = SymbolChange(
                symbol_id=sym_id,
                name=snapshot.name,
                kind=snapshot.kind,
                change_type=ChangeType.CREATED,
                file_path=snapshot.file_path,
                new_line=snapshot.line_number,
                new_signature=snapshot.signature,
                new_visibility=snapshot.visibility,
                commit_hash=commit_hash,
                before=None,
                after=snapshot
            )
            
            if sym_id not in timelines:
                timelines[sym_id] = SymbolTimeline(
                    symbol_id=sym_id,
                    current_name=snapshot.name,
                    kind=snapshot.kind,
                    first_seen_commit=commit_hash,
                    last_modified_commit=commit_hash,
                    snapshots=[snapshot],
                    changes=[change],
                    stability_score=1.0
                )
            else:
                timelines[sym_id].changes.append(change)
                timelines[sym_id].snapshots.append(snapshot)
                timelines[sym_id].last_modified_commit = commit_hash
        
        # Handle modified symbols
        for before, after in delta.symbols_modified:
            sym_id = before.symbol_id
            
            # Determine change type
            if before.signature != after.signature:
                change_type = ChangeType.SIGNATURE_CHANGED
            elif before.visibility != after.visibility:
                change_type = ChangeType.VISIBILITY_CHANGED
            elif before.file_path != after.file_path:
                change_type = ChangeType.MOVED
            else:
                change_type = ChangeType.MODIFIED
            
            change = SymbolChange(
                symbol_id=sym_id,
                name=after.name,
                kind=after.kind,
                change_type=change_type,
                file_path=after.file_path,
                old_line=before.line_number,
                new_line=after.line_number,
                old_signature=before.signature,
                new_signature=after.signature,
                old_visibility=before.visibility,
                new_visibility=after.visibility,
                commit_hash=commit_hash,
                before=before,
                after=after
            )
            
            if sym_id not in timelines:
                timelines[sym_id] = SymbolTimeline(
                    symbol_id=sym_id,
                    current_name=after.name,
                    kind=after.kind,
                    first_seen_commit=commit_hash,
                    last_modified_commit=commit_hash,
                    snapshots=[after],
                    changes=[change],
                    stability_score=1.0
                )
            else:
                timelines[sym_id].changes.append(change)
                timelines[sym_id].snapshots.append(after)
                timelines[sym_id].last_modified_commit = commit_hash

    def _calculate_stability_score(self, timeline: SymbolTimeline) -> float:
        """Calculate stability score for a timeline."""
        if not timeline.changes:
            return 1.0
        
        # Filter out CREATED changes - they don't indicate instability
        significant_changes = [
            c for c in timeline.changes 
            if c.change_type != ChangeType.CREATED
        ]
        
        if not significant_changes:
            return 1.0
        
        # More changes = less stable
        change_count = len(significant_changes)
        snapshot_count = max(len(timeline.snapshots), 1)
        
        # Weighted by change type severity
        severity_weights = {
            ChangeType.DELETED: 1.0,
            ChangeType.SIGNATURE_CHANGED: 0.8,
            ChangeType.RENAMED: 0.6,
            ChangeType.MOVED: 0.5,
            ChangeType.VISIBILITY_CHANGED: 0.4,
            ChangeType.MODIFIED: 0.2,
            ChangeType.CREATED: 0.0,  # Creation doesn't count as instability
            ChangeType.DEPRECATED: 0.3,
        }
        
        total_severity = sum(
            severity_weights.get(c.change_type, 0.1) 
            for c in significant_changes
        )
        
        # Normalize: fewer changes and lower severity = higher stability
        raw_score = 1.0 - (total_severity / (snapshot_count + change_count))
        return max(0.0, min(1.0, raw_score))
    
    # ============== Dependency Evolution Tracking ==============
    
    def _is_valid_project_symbol(self, snap: "SymbolSnapshot") -> bool:
        """
        Check that a symbol belongs to the local project (not stdlib/external).

        With tree-sitter AST enrichment, we no longer restrict to
        architectural categories — all symbol kinds (property, parameter,
        variable, constant, etc.) carry useful type-flow information.

        Locality is enforced by file_path: symbols must come from a real
        repo file (not <stdlib>, site-packages, etc.).  The old
        scip-python-only prefix check has been removed so that TypeScript
        symbols (scip-typescript npm ...) also flow into the graph.
        External runtime symbols (e.g. scip-typescript npm typescript)
        are already excluded upstream by the definition-role filter —
        they only appear as references, never definitions.
        """
        if not snap:
            return False

        file_path = getattr(snap, "file_path", "") or ""

        # Must come from a real repo document path
        if not file_path or file_path.startswith("<"):
            return False

        # Extra hardening against env/site-packages noise if it leaks in
        if "site-packages" in file_path or "dist-packages" in file_path:
            return False

        return True

    def _filter_symbols_and_dependencies(
        self,
        symbols: Dict[str, "SymbolSnapshot"],
        dependencies: List["DependencyEdge"],
    ) -> Tuple[Dict[str, "SymbolSnapshot"], List["DependencyEdge"]]:
        """Filter symbols and dependencies to local project symbols only."""
        import sys

        # Filter to local project symbols (no architectural category restriction)
        filtered_symbols = {
            sid: snap for sid, snap in (symbols or {}).items()
            if self._is_valid_project_symbol(snap)
        }
        allowed_symbol_ids = set(filtered_symbols.keys())
        
        original_sym_count = len(symbols) if symbols else 0
        original_dep_count = len(dependencies) if dependencies else 0
        
        # Filter dependencies - BOTH endpoints must be in allowed set
        filtered_deps = []
        stats = {
            'source_missing': 0,
            'target_missing': 0,
            'both_missing': 0,
            'kept': 0
        }
        
        for e in (dependencies or []):
            source = getattr(e, "source_symbol", None)
            target = getattr(e, "target_symbol", None)
            
            if not source or not target:
                continue
            
            source_ok = source in allowed_symbol_ids
            target_ok = target in allowed_symbol_ids
            
            if source_ok and target_ok:
                filtered_deps.append(e)
                stats['kept'] += 1
            elif not source_ok and not target_ok:
                stats['both_missing'] += 1
            elif not source_ok:
                stats['source_missing'] += 1
            else:
                stats['target_missing'] += 1
        
        print(f"[ArchFilter] Filtered symbols: {original_sym_count} -> {len(filtered_symbols)}", file=sys.stderr)
        print(f"[ArchFilter] Filtered deps: {original_dep_count} -> {len(filtered_deps)}", file=sys.stderr)
        print(f"[ArchFilter]   kept={stats['kept']}, source_missing={stats['source_missing']}, "
              f"target_missing={stats['target_missing']}, both_missing={stats['both_missing']}", file=sys.stderr)
        
        if original_dep_count > 0 and len(filtered_deps) == 0:
            # Debug: Show format comparison
            print(f"[ArchFilter] WARNING: All deps filtered! Checking format match...", file=sys.stderr)
            
            # Get sample source from dependencies
            sample_deps = list(dependencies)[:3]
            sample_symbols = list(allowed_symbol_ids)[:3]
            
            print(f"[ArchFilter]   Sample dependency sources:", file=sys.stderr)
            for e in sample_deps:
                src = getattr(e, "source_symbol", "N/A")
                print(f"[ArchFilter]     {src[:80]}", file=sys.stderr)
            
            print(f"[ArchFilter]   Sample symbol IDs in allowed set:", file=sys.stderr)
            for sid in sample_symbols:
                print(f"[ArchFilter]     {sid[:80]}", file=sys.stderr)
        
        return filtered_symbols, filtered_deps
    
    async def _analyze_evolution_patterns(
        self,
        evolution: List[Dict],
        timelines: Dict[str, SymbolTimeline]
    ) -> int:
        """Analyze patterns in how the codebase evolved."""
        if not self.llm_service:
            return 0

        if not evolution:
            return 0

        # ---------------------------------------------------------------------
        # FIX: Support both evolution formats:
        #   (A) event format: {'type': 'dependency_added'/'dependency_removed', ...}
        #   (B) snapshot format (current): {'commit': ..., 'nodes': ..., 'edges': ...}
        # ---------------------------------------------------------------------
        try:
            has_type = any(isinstance(e, dict) and "type" in e for e in evolution)

            if has_type:
                # Legacy/event-based logic
                add_count = sum(1 for e in evolution if e.get("type") == "dependency_added")
                remove_count = sum(1 for e in evolution if e.get("type") == "dependency_removed")

                change_counts = defaultdict(int)
                for e in evolution:
                    # tolerate missing keys
                    src = e.get("source", "")
                    tgt = e.get("target", "")
                    if src:
                        change_counts[src] += 1
                    if tgt:
                        change_counts[tgt] += 1

                hot_areas = sorted(change_counts.items(), key=lambda x: x[1], reverse=True)[:10]
                return 1 if (add_count or remove_count or hot_areas) else 0

            # Snapshot-based evolution (nodes/edges per commit graph)
            # We can still derive a basic "churn" signal from edge deltas.
            edge_deltas = []
            prev = None
            for e in evolution:
                if not isinstance(e, dict):
                    continue
                if prev is not None:
                    de = int(e.get("edges", 0) or 0) - int(prev.get("edges", 0) or 0)
                    edge_deltas.append(de)
                prev = e

            adds = sum(d for d in edge_deltas if d > 0)
            removes = sum(-d for d in edge_deltas if d < 0)

            print(
                f"[TemporalSCIP] Pattern analysis (snapshot evolution): "
                f"{len(evolution)} snapshots, edge_adds={adds}, edge_removes={removes}",
                file=sys.stderr,
            )

            # Count this as "an insight" only if there was meaningful movement
            return 1 if (adds or removes) else 0

        except Exception as e:
            # Never fail the overall temporal analysis due to pattern analysis
            print(f"[TemporalSCIP] Pattern analysis failed: {e}", file=sys.stderr)
            return 0

    def _compute_graph_delta_from_filtered(
        self,
        prev_commit: str,
        prev_symbols: Dict[str, SymbolSnapshot],
        prev_deps: List[DependencyEdge],
        curr_commit: str,
        curr_symbols: Dict[str, SymbolSnapshot],
        curr_deps: List[DependencyEdge]
    ) -> GraphDelta:
        """
        Compute the graph delta between two filtered symbol/dependency sets.
        
        This avoids the need to create full IndexedCommit objects.
        """
        prev_symbol_ids = set(prev_symbols.keys())
        curr_symbol_ids = set(curr_symbols.keys())
        
        # Symbols
        added_ids = curr_symbol_ids - prev_symbol_ids
        removed_ids = prev_symbol_ids - curr_symbol_ids
        common_ids = prev_symbol_ids & curr_symbol_ids
        
        symbols_added = [curr_symbols[sid] for sid in added_ids]
        symbols_removed = [prev_symbols[sid] for sid in removed_ids]
        
        # Check for modifications in common symbols
        symbols_modified = []
        for sid in common_ids:
            prev_snap = prev_symbols[sid]
            curr_snap = curr_symbols[sid]
            if self._symbol_changed(prev_snap, curr_snap):
                symbols_modified.append((prev_snap, curr_snap))
        
        # Dependencies
        prev_dep_keys = {(e.source_symbol, e.target_symbol): e for e in prev_deps}
        curr_dep_keys = {(e.source_symbol, e.target_symbol): e for e in curr_deps}
        
        prev_dep_set = set(prev_dep_keys.keys())
        curr_dep_set = set(curr_dep_keys.keys())
        
        dependencies_added = [curr_dep_keys[k] for k in curr_dep_set - prev_dep_set]
        dependencies_removed = [prev_dep_keys[k] for k in prev_dep_set - curr_dep_set]
        
        return GraphDelta(
            symbols_added=symbols_added,
            symbols_removed=symbols_removed,
            symbols_modified=symbols_modified,
            dependencies_added=dependencies_added,
            dependencies_removed=dependencies_removed
        )
        
    def _diagnose_dependency_filtering(
        self,
        symbols: Dict[str, SymbolSnapshot],
        dependencies: List[DependencyEdge]
    ):
        """Diagnose why dependencies might be getting filtered out."""
        import sys
        from collections import Counter
        
        symbol_ids = set(symbols.keys())
        
        # Analyze what's in the dependencies
        source_prefixes = Counter()
        target_prefixes = Counter()
        source_in_symbols = 0
        target_in_symbols = 0
        
        for e in (dependencies or [])[:1000]:  # Sample first 1000
            source = getattr(e, "source_symbol", "")
            target = getattr(e, "target_symbol", "")
            
            # Get prefix (first 30 chars or up to first `/`)
            source_prefix = source[:30] if source else "EMPTY"
            target_prefix = target[:30] if target else "EMPTY"
            source_prefixes[source_prefix] += 1
            target_prefixes[target_prefix] += 1
            
            if source in symbol_ids:
                source_in_symbols += 1
            if target in symbol_ids:
                target_in_symbols += 1
        
        print(f"[DiagDeps] Sample of {min(1000, len(dependencies or []))} dependencies:", file=sys.stderr)
        print(f"[DiagDeps]   Sources in symbols: {source_in_symbols}", file=sys.stderr)
        print(f"[DiagDeps]   Targets in symbols: {target_in_symbols}", file=sys.stderr)
        print(f"[DiagDeps]   Top source prefixes: {source_prefixes.most_common(5)}", file=sys.stderr)
        print(f"[DiagDeps]   Top target prefixes: {target_prefixes.most_common(5)}", file=sys.stderr)
        
        # Sample some symbol IDs
        sample_symbol_ids = list(symbol_ids)[:3]
        print(f"[DiagDeps]   Sample symbol IDs: {sample_symbol_ids}", file=sys.stderr)
        
        
    # ============== New Per-Commit Query Methods ==============
    
    async def get_graph_at_commit(
        self, 
        commit_hash: str
    ) -> Optional[IncrementalDependencyGraph]:
        """
        Get the dependency graph snapshot at a specific commit.
        
        This gives you the exact state of dependencies at that point
        in history, enabling accurate historical analysis.
        """
        if not self._commit_graph_manager:
            return None
        return await self._commit_graph_manager.get_graph_at_commit(commit_hash)
    
    async def get_hotspots_at_commit(
        self,
        commit_hash: str,
        threshold_std: float = 2.0
    ) -> List[str]:
        """Get hotspots at a specific point in history."""
        if not self._commit_graph_manager:
            return []
        return await self._commit_graph_manager.get_hotspots_at_commit(
            commit_hash, threshold_std
        )
    
    async def get_circular_deps_at_commit(
        self,
        commit_hash: str,
        limit: int = 50
    ) -> List[Tuple[str, str]]:
        """Get circular dependencies at a specific point in history."""
        if not self._commit_graph_manager:
            return []
        return await self._commit_graph_manager.get_circular_deps_at_commit(
            commit_hash, limit
        )
    
    async def analyze_impact_at_commit(
        self,
        commit_hash: str,
        symbol_id: str
    ) -> Optional[Any]:
        """
        Analyze what would break if a symbol was changed at a specific commit.
        
        This uses the exact graph state at that commit, so you see only
        the dependents that actually existed at that time.
        """
        if not self._commit_graph_manager:
            return None
        return await self._commit_graph_manager.analyze_impact_at_commit(
            commit_hash, symbol_id
        )
    
    async def find_when_issue_appeared(
        self,
        issue_type: str,
        source: str,
        target: Optional[str] = None
    ) -> Optional[str]:
        """
        Find when a specific issue (circular dep, hotspot) first appeared.
        
        Uses binary search over commit history for efficiency.
        """
        if not self._commit_graph_manager:
            return None
        
        if issue_type == "circular_dependency" and target:
            return await self._commit_graph_manager.find_when_circular_dep_appeared(
                source, target, self._commit_order
            )
        
        # Add more issue types as needed
        return None
    
    async def compare_graphs_between_commits(
        self,
        commit_a: str,
        commit_b: str
    ) -> Dict[str, Any]:
        """Compare dependency graphs between two commits."""
        if not self._commit_graph_manager:
            return {"error": "Graph manager not initialized"}
        return await self._commit_graph_manager.compare_graphs(commit_a, commit_b)
    
    
    # ============== Breaking Change Detection ==============
    
    async def _detect_all_breaking_changes(
        self,
        timelines: Dict[str, SymbolTimeline],
        deltas: List[SemanticDelta],
        dep_graph: NetworkXDependencyGraph
    ) -> List[BreakingChangeAlert]:
        """
        Detect all breaking changes with complete context.
        
        Also stores the alerts in self._breaking_change_alerts for later retrieval
        by get_breaking_changes_since() and get_temporal_context().
        """
        alerts = []
        
        # Collect all breaking changes from deltas
        all_breaking = []
        for delta in deltas:
            all_breaking.extend(delta.breaking_changes)
        
        print(f"[TemporalSCIP] Processing {len(all_breaking)} breaking changes from deltas", 
              file=sys.stderr)
        
        # Track risk level distribution
        risk_distribution = {
            BreakingChangeRisk.CRITICAL: 0,
            BreakingChangeRisk.HIGH: 0,
            BreakingChangeRisk.MEDIUM: 0,
            BreakingChangeRisk.LOW: 0,
            BreakingChangeRisk.NONE: 0
        }
        
        # Create alerts with full context
        for change in all_breaking:
            timeline = timelines.get(change.symbol_id)
            
            # Use NetworkX method instead of iterating edges
            dependents = dep_graph.get_dependents(change.symbol_id)
            
            affected_files = []
            for d in dependents:
                sym_data = dep_graph.get_symbol(d)
                if sym_data:
                    affected_files.append(sym_data.get('file_path', ''))
            affected_files = list(set(affected_files))
            
            # Convert risk_level to BreakingChangeRisk enum if it's a string
            risk_level = change.risk_level
            original_risk = risk_level  # Keep original for logging
            if isinstance(risk_level, str):
                try:
                    risk_level = BreakingChangeRisk(risk_level)
                except ValueError:
                    print(f"[RiskLevel] WARNING: Invalid risk_level '{risk_level}' for {change.symbol_id[:40]}, defaulting to MEDIUM", 
                          file=sys.stderr)
                    risk_level = BreakingChangeRisk.MEDIUM
            elif risk_level is None:
                print(f"[RiskLevel] WARNING: None risk_level for {change.symbol_id[:40]} ({change.change_type.value}), defaulting to MEDIUM", 
                      file=sys.stderr)
                risk_level = BreakingChangeRisk.MEDIUM
            
            # Track distribution
            risk_distribution[risk_level] = risk_distribution.get(risk_level, 0) + 1
            
            # Log each breaking change with its risk categorization
            if risk_level in (BreakingChangeRisk.CRITICAL, BreakingChangeRisk.HIGH):
                display_name = dep_graph.get_display_name(change.symbol_id) if dep_graph else change.symbol_id[:40]
                print(f"[BreakingChange] {risk_level.value.upper()}: {display_name} | "
                      f"type={change.change_type.value} | dependents={len(dependents)} | "
                      f"file={change.file_path}", file=sys.stderr)
            
            alert = BreakingChangeAlert(
                alert_id=f"break-{change.symbol_id[:16]}-{change.commit_hash[:8] if change.commit_hash else 'unknown'}",
                symbol_id=change.symbol_id,
                change_type=change.change_type,
                risk_level=risk_level,
                affected_files=affected_files[:20],
                affected_symbols=dependents[:20],
                explanation=self._generate_breaking_explanation(change, timeline, dependents),
                suggested_actions=self._generate_breaking_suggestions(
                    change.change_type, len(dependents), risk_level
                ),
                historical_context=self._generate_historical_context(timeline) if timeline else "",
                commit_hash=change.commit_hash,
                timestamp=change.timestamp
            )
            alerts.append(alert)
        
        # Sort by risk level
        risk_order = {
            BreakingChangeRisk.CRITICAL: 0,
            BreakingChangeRisk.HIGH: 1,
            BreakingChangeRisk.MEDIUM: 2,
            BreakingChangeRisk.LOW: 3,
            BreakingChangeRisk.NONE: 4
        }
        alerts.sort(key=lambda a: risk_order.get(a.risk_level, 4))
        
        # Store for later retrieval by get_breaking_changes_since() and context building
        self._breaking_change_alerts = alerts
        
        # Log risk level distribution summary
        print(f"[TemporalSCIP] ========== Breaking Change Risk Distribution ==========", file=sys.stderr)
        print(f"[TemporalSCIP]   CRITICAL: {risk_distribution.get(BreakingChangeRisk.CRITICAL, 0)}", file=sys.stderr)
        print(f"[TemporalSCIP]   HIGH:     {risk_distribution.get(BreakingChangeRisk.HIGH, 0)}", file=sys.stderr)
        print(f"[TemporalSCIP]   MEDIUM:   {risk_distribution.get(BreakingChangeRisk.MEDIUM, 0)}", file=sys.stderr)
        print(f"[TemporalSCIP]   LOW:      {risk_distribution.get(BreakingChangeRisk.LOW, 0)}", file=sys.stderr)
        print(f"[TemporalSCIP]   NONE:     {risk_distribution.get(BreakingChangeRisk.NONE, 0)}", file=sys.stderr)
        print(f"[TemporalSCIP] ======================================================", file=sys.stderr)
        print(f"[TemporalSCIP] Created and stored {len(alerts)} breaking change alerts", 
              file=sys.stderr)
        
        return alerts
    
    # ============== Deep Insights Generation ==============

    async def _generate_deep_insights(
        self,
        timelines: Dict[str, SymbolTimeline],
        dep_graph: NetworkXDependencyGraph,
        dep_evolution: List[Dict],
        breaking_alerts: List[BreakingChangeAlert],
        indexed_commits: Dict[str, IndexedCommit]
    ) -> int:
        """Generate deep LLM-powered insights from complete temporal data."""
        insights_count = 0
        
        # LIMIT 1: Cap significant symbols to analyze
        significant_symbols = self._identify_significant_symbols(
            timelines, dep_graph, breaking_alerts
        )[:15]  # Cap at 15 instead of 20
        
        print(f"[TemporalSCIP] Generating insights for {len(significant_symbols)} significant symbols", file=sys.stderr)
        
        # Generate insights for significant symbols
        for timeline in significant_symbols:
            try:
                insight = await self.insight_accumulator.generate_symbol_insight(
                    timeline.symbol_id,
                    timeline,
                    dep_graph
                )
                if insight:
                    insights_count += 1
            except Exception as e:
                print(f"[TemporalSCIP] Insight error for {timeline.current_name}: {e}", file=sys.stderr)
        
        # LIMIT 2: Skip pattern analysis if too many events
        if len(dep_evolution) < 100000:
            pattern_insights = await self._analyze_evolution_patterns(
                dep_evolution, timelines
            )
            insights_count += pattern_insights
        else:
            print(f"[TemporalSCIP] Skipping pattern analysis (too many events: {len(dep_evolution)})", file=sys.stderr)
        
        # Generate batch insights from accumulated evidence
        batch_insights = await self.insight_accumulator.generate_insights()
        insights_count += len(batch_insights)
        
        # =========================================================================
        # FIX: Persist ALL insights at the end (including those generated inline)
        # =========================================================================
        await self.insight_accumulator._persist_all_insights()
        
        print(f"[TemporalSCIP] Total insights generated and persisted: {insights_count}", file=sys.stderr)
        
        return insights_count
    
    def _identify_significant_symbols(
        self,
        timelines: Dict[str, SymbolTimeline],
        dep_graph: NetworkXDependencyGraph,  # Changed type
        breaking_alerts: List[BreakingChangeAlert]
    ) -> List[SymbolTimeline]:
        """Identify symbols most worthy of deep analysis."""
        scored_timelines = []
        
        # Use NetworkX centrality for dependency counts
        centrality = dep_graph.get_centrality("in_degree")
        
        # Breaking change symbols
        breaking_symbols = {a.symbol_id for a in breaking_alerts}
        
        for timeline in timelines.values():
            score = 0
            
            # Modification frequency
            score += timeline.total_modifications * 2
            
            # Dependency count from centrality
            score += centrality.get(timeline.symbol_id, 0) * 3
            
            # Breaking change involvement
            if timeline.symbol_id in breaking_symbols:
                score += 20
            
            # Low stability (high churn)
            if timeline.stability_score < 0.5:
                score += 10
            
            scored_timelines.append((score, timeline))
        
        # Return top scorers
        scored_timelines.sort(key=lambda x: x[0], reverse=True)
        return [t for _, t in scored_timelines[:20]]
    
    async def _analyze_evolution_patterns(
        self,
        evolution: List[Dict],
        timelines: Dict[str, SymbolTimeline]
    ) -> int:
        """Analyze patterns in how the codebase evolved."""
        if not self.llm_service:
            return 0

        if not evolution:
            return 0

        # ---------------------------------------------------------------------
        # FIX: Support both evolution formats:
        #   (A) event format: {'type': 'dependency_added'/'dependency_removed', ...}
        #   (B) snapshot format (current): {'commit': ..., 'nodes': ..., 'edges': ...}
        # ---------------------------------------------------------------------
        try:
            has_type = any(isinstance(e, dict) and "type" in e for e in evolution)

            if has_type:
                # Legacy/event-based logic
                add_count = sum(1 for e in evolution if e.get("type") == "dependency_added")
                remove_count = sum(1 for e in evolution if e.get("type") == "dependency_removed")

                change_counts = defaultdict(int)
                for e in evolution:
                    # tolerate missing keys
                    src = e.get("source", "")
                    tgt = e.get("target", "")
                    if src:
                        change_counts[src] += 1
                    if tgt:
                        change_counts[tgt] += 1

                hot_areas = sorted(change_counts.items(), key=lambda x: x[1], reverse=True)[:10]
                return 1 if (add_count or remove_count or hot_areas) else 0

            # Snapshot-based evolution (nodes/edges per commit graph)
            # We can still derive a basic "churn" signal from edge deltas.
            edge_deltas = []
            prev = None
            for e in evolution:
                if not isinstance(e, dict):
                    continue
                if prev is not None:
                    de = int(e.get("edges", 0) or 0) - int(prev.get("edges", 0) or 0)
                    edge_deltas.append(de)
                prev = e

            adds = sum(d for d in edge_deltas if d > 0)
            removes = sum(-d for d in edge_deltas if d < 0)

            print(
                f"[TemporalSCIP] Pattern analysis (snapshot evolution): "
                f"{len(evolution)} snapshots, edge_adds={adds}, edge_removes={removes}",
                file=sys.stderr,
            )

            # Count this as "an insight" only if there was meaningful movement
            return 1 if (adds or removes) else 0

        except Exception as e:
            # Never fail the overall temporal analysis due to pattern analysis
            print(f"[TemporalSCIP] Pattern analysis failed: {e}", file=sys.stderr)
            return 0

    
    async def get_dependency_metrics(self) -> Dict[str, Any]:
        """
        Get dependency metrics for the current commit.
        
        Falls back to loading from storage or building the graph if not in memory.
        """
        # Step 1: Try in-memory graph first
        if self._nx_dependency_graph and self._nx_dependency_graph.total_nodes > 0:
            return self._extract_metrics_from_graph(self._nx_dependency_graph)
        
        # Step 2: Try loading from storage
        print(f"[TemporalSCIP] No in-memory graph, attempting to load from storage...", file=sys.stderr)
        
        try:
            # Get temporal context - this will attempt to load cached analysis
            context = await self.get_temporal_context()
            
            if not context.get('error') and self._nx_dependency_graph:
                print(f"[TemporalSCIP] Loaded graph from storage: {self._nx_dependency_graph.total_nodes} nodes", file=sys.stderr)
                return self._extract_metrics_from_graph(self._nx_dependency_graph)
        except Exception as e:
            print(f"[TemporalSCIP] Failed to load from storage: {e}", file=sys.stderr)
        
        # Step 3: Try building graph from current HEAD
        print(f"[TemporalSCIP] Attempting to build graph from HEAD...", file=sys.stderr)
        
        try:
            head_commit = self.git_service.get_current_commit()
            
            # Check if we have a cached index for HEAD
            cached_index = await self.store.get_index(self.repo_id, head_commit) if self.store else None
            
            if cached_index:
                print(f"[TemporalSCIP] Building graph from cached index at {head_commit[:8]}", file=sys.stderr)
                graph = await self._dependency_tracker.build_graph_at_commit(head_commit)
                self._nx_dependency_graph = graph
                return self._extract_metrics_from_graph(graph)
            
            # Step 4: Run minimal analysis to build the graph
            print(f"[TemporalSCIP] No cached index, running minimal analysis...", file=sys.stderr)
            await self.analyze_repository(max_commits=1, incremental=True)
            
            if self._nx_dependency_graph:
                return self._extract_metrics_from_graph(self._nx_dependency_graph)
                
        except Exception as e:
            print(f"[TemporalSCIP] Failed to build graph: {e}", file=sys.stderr)
        
        # Step 5: Return empty metrics if all else fails
        print(f"[TemporalSCIP] Returning empty metrics - no graph available", file=sys.stderr)
        return {
            "total_symbols": 0,
            "total_dependencies": 0,
            "average_in_degree": 0.0,
            "average_out_degree": 0.0,
            "max_in_degree": 0,
            "max_out_degree": 0,
            "hotspot_count": 0,
            "circular_dependency_count": 0,
            "most_depended_on": [],
            "most_dependent": [],
            "hotspots": [],
            "error": "No dependency graph available. Run `analyze_repository_temporal` first."
        }
    
    def _extract_metrics_from_graph(self, graph: NetworkXDependencyGraph) -> Dict[str, Any]:
        """Extract metrics dictionary from a RustworkxDependencyGraph."""
        metrics = graph.get_coupling_metrics()
        
        # Find hotspots and circular deps for the response
        hotspots = graph.find_hotspots(threshold_std=1.5)
        circular_deps = graph.find_circular_dependencies(limit=20)
        
        return {
            "total_symbols": metrics.total_symbols,
            "total_dependencies": metrics.total_dependencies,
            "average_in_degree": metrics.average_in_degree,
            "average_out_degree": metrics.average_out_degree,
            "max_in_degree": metrics.max_in_degree,
            "max_out_degree": metrics.max_out_degree,
            "hotspot_count": len(hotspots),
            "circular_dependency_count": len(circular_deps),
            # most_depended_on and most_dependent are already formatted dicts from get_coupling_metrics
            "most_depended_on": metrics.most_depended_on[:10] if isinstance(metrics.most_depended_on, list) else [],
            "most_dependent": metrics.most_dependent[:10] if isinstance(metrics.most_dependent, list) else [],
            "hotspots": [
                {"symbol": s, "display_name": graph.get_display_name(s), "dependents": len(graph.get_dependents(s))}
                for s in hotspots[:10]
            ]
        }
    
    # ============== Complete Temporal Context ==============

    async def _build_complete_temporal_context(
    self,
    timelines: Dict[str, SymbolTimeline],
    dep_graph: NetworkXDependencyGraph,
    dep_evolution: List[Dict],
    breaking_alerts: List[BreakingChangeAlert],
    commits: List[str],
    indexed_commits: Dict[str, IndexedCommit]
    ):
        """Build the complete 3D temporal context - OPTIMIZED for large repos."""
        import sys
        import time
        
        start = time.time()
        print(f"[TemporalSCIP] Building temporal context...", file=sys.stderr)
        
        repo_info = self._get_repo_info(commits)
        
        # Store NetworkX graph for on-demand queries (fast)
        if not self._nx_dependency_graph or self._nx_dependency_graph.total_nodes == 0:
            self._nx_dependency_graph = dep_graph
        else:
            print(f"[TemporalSCIP]   Keeping existing graph: {self._nx_dependency_graph.total_nodes} nodes", file=sys.stderr)
        
        # OPTIMIZATION: Skip expensive graph analysis for large graphs
        is_large_graph = dep_graph.total_edges > 25000 or dep_graph.total_nodes > 20000
        
        print(f"[TemporalSCIP]   Graph size: {dep_graph.total_nodes} nodes, {dep_graph.total_edges} edges (large={is_large_graph})", file=sys.stderr)
        
        # Get hotspots (relatively cheap - just in-degree calculation)
        print(f"[TemporalSCIP]   Finding hotspots...", file=sys.stderr)
        hotspot_start = time.time()
        hotspots = dep_graph.find_hotspots()[:50]
        print(f"[TemporalSCIP]   Found {len(hotspots)} hotspots in {time.time() - hotspot_start:.2f}s", file=sys.stderr)
        
        # SKIP circular dependency detection for large graphs - it's O(n!) complexity
        if is_large_graph:
            print(f"[TemporalSCIP]   Skipping circular dependency detection (graph too large)", file=sys.stderr)
            circular_deps = []
        else:
            print(f"[TemporalSCIP]   Finding circular dependencies...", file=sys.stderr)
            circular_start = time.time()
            circular_deps = dep_graph.find_circular_dependencies(limit=20)
            print(f"[TemporalSCIP]   Found {len(circular_deps)} circular deps in {time.time() - circular_start:.2f}s", file=sys.stderr)
        
        # Create minimal DependencyGraph for TemporalContext
        from models.temporal_schemas import DependencyGraph as LegacyDependencyGraph
        
        lightweight_graph = LegacyDependencyGraph(
            commit_hash=commits[-1] if commits else "",
            edges=[],  # Empty - query NetworkX graph on demand
            nodes={},  # Empty - query NetworkX graph on demand  
            hotspots=[dep_graph.get_display_name(h) for h in hotspots],
            circular_deps=circular_deps
        )
        
        # OPTIMIZATION: Pre-compute centrality ONCE, not per-timeline
        print(f"[TemporalSCIP]   Computing centrality...", file=sys.stderr)
        centrality_start = time.time()
        
        # Use the graph's built-in method instead of direct rustworkx API
        centrality = dep_graph.get_centrality("in_degree")
        
        print(f"[TemporalSCIP]   Centrality computed in {time.time() - centrality_start:.2f}s", file=sys.stderr)
        
        # OPTIMIZATION: Limit timelines stored in context
        if len(timelines) > 1000:
            # Only keep most significant timelines
            print(f"[TemporalSCIP]   Limiting timelines from {len(timelines)} to 1000...", file=sys.stderr)
            scored_timelines = []
            for sym_id, timeline in timelines.items():
                score = (
                    timeline.total_modifications * 2 +
                    centrality.get(sym_id, 0) * 10 +
                    (10 if timeline.stability_score < 0.5 else 0)
                )
                scored_timelines.append((score, sym_id, timeline))
            
            scored_timelines.sort(key=lambda x: x[0], reverse=True)
            limited_timelines = {sym_id: t for _, sym_id, t in scored_timelines[:1000]}
        else:
            # Original logic for smaller sets
            scored_timelines = []
            for sym_id, timeline in timelines.items():
                score = (
                    timeline.total_modifications * 2 +
                    centrality.get(sym_id, 0) * 10 +
                    (10 if timeline.stability_score < 0.5 else 0)
                )
                scored_timelines.append((score, sym_id, timeline))
            
            scored_timelines.sort(key=lambda x: x[0], reverse=True)
            limited_timelines = timelines
        
        # Filter breaking alerts
        high_risk_alerts = []
        for alert in breaking_alerts:
            if alert.risk_level in (BreakingChangeRisk.CRITICAL, BreakingChangeRisk.HIGH):
                high_risk_alerts.append(alert)
                if len(high_risk_alerts) >= 100:
                    break
        
        # High-risk symbols - quick iteration with early exit
        high_risk_symbols = []
        for sym_id, t in timelines.items():
            if t.stability_score < 0.5 and t.total_modifications > 3:
                high_risk_symbols.append(sym_id)
                if len(high_risk_symbols) >= 50:
                    break
        
        # OPTIMIZATION: Limit dependency evolution
        limited_evolution = dep_evolution[-500:] if len(dep_evolution) > 500 else dep_evolution
        
        # OPTIMIZATION: Skip predicted impacts for very large graphs
        print(f"[TemporalSCIP]   Building predicted impacts...", file=sys.stderr)
        impact_start = time.time()
        
        if is_large_graph:
            # Just use hotspot file paths, skip dependent lookup
            predicted_impacts = {}
            for h in hotspots[:10]:  # Only top 10
                sym_data = dep_graph.get_symbol(h)
                if sym_data:
                    file_path = sym_data.get("file_path", "")
                    if file_path:
                        # Don't lookup dependents - too slow
                        predicted_impacts[file_path] = ["<dependents available on-demand>"]
        else:
            predicted_impacts = {}
            for h in hotspots[:20]:
                sym_data = dep_graph.get_symbol(h)
                if sym_data:
                    file_path = sym_data.get("file_path", "")
                    if file_path:
                        dependents = dep_graph.get_dependents(h)[:10]
                        if dependents:
                            affected = set()
                            for d in dependents:
                                d_data = dep_graph.get_symbol(d)
                                if d_data:
                                    affected.add(d_data.get("file_path", ""))
                            if affected:
                                predicted_impacts[file_path] = list(affected)[:10]
        
        print(f"[TemporalSCIP]   Impacts computed in {time.time() - impact_start:.2f}s", file=sys.stderr)
        
        print(f"[TemporalSCIP]   Creating TemporalContext...", file=sys.stderr)
        
        self._current_context = TemporalContext(
            current_commit=commits[-1] if commits else "",
            repository_age_days=repo_info.get('age_days', 0),
            total_commits_analyzed=len(commits),
            symbol_timelines=limited_timelines,
            current_dependency_graph=lightweight_graph,
            dependency_evolution=limited_evolution,
            recent_breaking_changes=high_risk_alerts,
            high_risk_symbols=high_risk_symbols,
            architectural_insights=[],
            pattern_insights=[],
            predicted_impacts=predicted_impacts
        )
        
        total_time = time.time() - start
        print(f"[TemporalSCIP]   Context built in {total_time:.2f}s: {len(limited_timelines)} timelines, {len(high_risk_alerts)} breaking changes", file=sys.stderr)
        
    async def find_symbol_renames(self, symbol_name: str) -> List[Dict[str, Any]]:
        """
        Find all renames of a symbol over time.
        
        Args:
            symbol_name: Current or historical name of the symbol
            
        Returns:
            List of rename events
        """
        renames = []
        
        for sym_id, timeline in self._symbol_timelines.items():
            # Check if this timeline involves the symbol
            if (timeline.current_name == symbol_name or 
                symbol_name in timeline.current_name or
                sym_id.endswith(symbol_name)):
                
                # Look for RENAMED changes
                for change in timeline.changes:
                    if change.change_type == ChangeType.RENAMED:
                        old_name = change.before.name if change.before else "unknown"
                        new_name = change.after.name if change.after else "unknown"
                        
                        renames.append({
                            'old_name': old_name,
                            'new_name': new_name,
                            'commit': change.commit_hash,
                            'date': change.timestamp.isoformat() if change.timestamp else '',
                            'author': change.author
                        })
        
        return renames
    
    async def get_unstable_symbols(self, threshold: float = 0.5) -> List[SymbolTimeline]:
        """
        Get symbols with stability score below threshold.

        Returns all local project symbols regardless of kind — with AST
        enrichment, properties and variables carry meaningful type-flow info.
        """
        # Try multiple sources for timelines
        timelines = self._symbol_timelines

        # Fallback to current context if direct attribute is empty
        if not timelines and self._current_context and hasattr(self._current_context, 'symbol_timelines'):
            timelines = self._current_context.symbol_timelines or {}

        if not timelines:
            return []

        unstable = []
        for timeline in timelines.values():
            # Check stability threshold
            if timeline.stability_score >= threshold:
                continue

            unstable.append(timeline)

        return sorted(unstable, key=lambda t: t.stability_score)

    def _determine_kind_from_id(self, symbol_id: str) -> str:
        """Determine symbol kind from SCIP ID if not stored in timeline."""
        if '#' in symbol_id and '()' in symbol_id:
            return 'method'
        elif '#' in symbol_id:
            return 'class'
        elif '()' in symbol_id:
            return 'function'
        elif symbol_id.endswith('/'):
            return 'module'
        return 'unknown'
    
    
    async def get_breaking_changes_since(self, since_commit: str) -> List[Dict[str, Any]]:
        """
        Get all potentially breaking changes since a specific commit.
        
        Args:
            since_commit: Starting commit hash or tag
            
        Returns:
            List of breaking change info
        """
        import sys
        
        breaking_changes = []
        
        # Ensure we have loaded the context
        if not self._current_context:
            await self._load_analysis_state()
        
        if not self._current_context:
            print(f"[TemporalSCIP] get_breaking_changes_since: No context available", file=sys.stderr)
            return []
        
        # Log what we have
        total_alerts = len(self._current_context.recent_breaking_changes)
        print(f"[TemporalSCIP] get_breaking_changes_since: {total_alerts} alerts in context", file=sys.stderr)
        
        if total_alerts == 0:
            return []
        
        # Resolve tag to commit if needed
        since_hash = None
        since_timestamp = None
        try:
            commit_obj = self.git_service.repo.commit(since_commit)
            since_hash = commit_obj.hexsha
            since_timestamp = commit_obj.committed_datetime
            print(f"[TemporalSCIP] Resolved '{since_commit}' to {since_hash[:8]} @ {since_timestamp}", file=sys.stderr)
        except Exception as e:
            print(f"[TemporalSCIP] Could not resolve '{since_commit}': {e}", file=sys.stderr)
            # Can't filter, return all breaking changes
            for alert in self._current_context.recent_breaking_changes:
                breaking_changes.append({
                    'symbol': alert.symbol_id,
                    'change_type': alert.change_type.value if hasattr(alert.change_type, 'value') else str(alert.change_type),
                    'risk': alert.risk_level.value if hasattr(alert.risk_level, 'value') else str(alert.risk_level),
                    'explanation': alert.explanation,
                    'affected_files': alert.affected_files,
                    'affected_symbols': alert.affected_symbols,
                    'suggested_actions': alert.suggested_actions,
                    'commit': alert.commit_hash
                })
            print(f"[TemporalSCIP] Returning all {len(breaking_changes)} breaking changes (no filter)", file=sys.stderr)
            return breaking_changes
        
        # Try commit order first, but fall back to timestamp comparison
        start_idx = None
        if self._commit_order:
            try:
                start_idx = self._commit_order.index(since_hash)
                print(f"[TemporalSCIP] Found since_commit at index {start_idx} in _commit_order (len={len(self._commit_order)})", file=sys.stderr)
            except ValueError:
                print(f"[TemporalSCIP] since_commit not in _commit_order, using timestamp comparison", file=sys.stderr)
                start_idx = None
        else:
            print(f"[TemporalSCIP] _commit_order is empty, using timestamp comparison", file=sys.stderr)
        
        # Collect breaking changes from alerts
        for alert in self._current_context.recent_breaking_changes:
            include = False
            
            if start_idx is not None and self._commit_order:
                # Use commit order if available
                try:
                    alert_idx = self._commit_order.index(alert.commit_hash)
                    include = alert_idx >= start_idx
                except ValueError:
                    # Alert commit not in order, fall back to timestamp
                    if since_timestamp and hasattr(alert, 'timestamp') and alert.timestamp:
                        include = alert.timestamp >= since_timestamp
                    else:
                        # Can't determine, include it
                        include = True
            else:
                # Use timestamp comparison
                if since_timestamp and hasattr(alert, 'timestamp') and alert.timestamp:
                    include = alert.timestamp >= since_timestamp
                else:
                    # Can't determine ordering, include all
                    include = True
            
            if include:
                breaking_changes.append({
                    'symbol': alert.symbol_id,
                    'change_type': alert.change_type.value if hasattr(alert.change_type, 'value') else str(alert.change_type),
                    'risk': alert.risk_level.value if hasattr(alert.risk_level, 'value') else str(alert.risk_level),
                    'explanation': alert.explanation,
                    'affected_files': alert.affected_files,
                    'affected_symbols': alert.affected_symbols,
                    'suggested_actions': alert.suggested_actions,
                    'commit': alert.commit_hash
                })
        
        print(f"[TemporalSCIP] Returning {len(breaking_changes)} breaking changes since {since_commit}", file=sys.stderr)
        return breaking_changes
       
    async def get_temporal_context(self) -> Dict[str, Any]:
        """
        Get the complete temporal context for understanding the codebase.
        """
        # Debug: Log graph state at entry
        print(f"[TemporalContext] Entry - _nx_dependency_graph exists: {self._nx_dependency_graph is not None}", 
              file=sys.stderr)
        if self._nx_dependency_graph:
            print(f"[TemporalContext] Entry - Graph has {self._nx_dependency_graph.total_nodes} nodes, "
                  f"{self._nx_dependency_graph.total_edges} edges", file=sys.stderr)
        
        # Try to load from storage if not in memory
        if not self._current_context and self.store:
            await self._load_analysis_state()
        
        if not self._current_context:
            return {
                'error': 'No temporal analysis available. Run analyze_repository_temporal first.',
                'current_commit': self._get_head_commit() if hasattr(self, '_get_head_commit') else '',
                'repository_age_days': 0,
                'total_commits_analyzed': 0,
                'symbols_tracked': 0,
                'dependencies': 0,
                'breaking_changes': 0,
                'high_risk_symbols': [],
                'insights': []
            }
        
        ctx = self._current_context
        
        # Get breaking changes - check stored alerts first, then context
        breaking_change_alerts = getattr(self, '_breaking_change_alerts', None) or []
        if not breaking_change_alerts and hasattr(ctx, 'recent_breaking_changes'):
            breaking_change_alerts = ctx.recent_breaking_changes or []
        
        breaking_change_count = len(breaking_change_alerts)
        
        print(f"[TemporalContext] Breaking changes available: {breaking_change_count}", file=sys.stderr)
        
        # Get graph metrics - prioritize in-memory graph from analysis
        edge_count = 0
        hotspots = []
        hotspot_names = []
        circular_count = 0
        insights = {}
        
        # Try in-memory graph first (built during analyze_repository)
        nx_graph = getattr(self, '_nx_dependency_graph', None)
        
        if nx_graph and nx_graph.total_nodes > 0:
            print(f"[TemporalContext] Using in-memory graph: {nx_graph.total_nodes} nodes, {nx_graph.total_edges} edges", file=sys.stderr)
            edge_count = nx_graph.total_edges
            
            # Get hotspots - graph is already filtered to architectural symbols
            try:
                hotspots = nx_graph.find_hotspots()[:10]
                hotspot_names = [nx_graph.get_display_name(h) for h in hotspots]
            except Exception as e:
                print(f"[TemporalContext] Hotspot detection failed: {e}", file=sys.stderr)
                hotspots = []
                hotspot_names = []
            
            # Get circular dependencies
            try:
                circular_deps = nx_graph.find_circular_dependencies(limit=20)
                circular_count = len(circular_deps)
            except Exception as e:
                print(f"[TemporalContext] Circular dep detection failed: {e}", file=sys.stderr)
                circular_count = 0
            
            # Get dependency insights
            try:
                insights = nx_graph.get_dependency_insights()
            except Exception as e:
                print(f"[TemporalContext] Dependency insights failed: {e}", file=sys.stderr)
                insights = {}
                
        elif ctx.current_dependency_graph:
            # DEPRECATED FALLBACK: Legacy DependencyGraph from context
            # WARNING: This path uses unfiltered data and may include builtins
            print(f"[TemporalContext] WARNING: Using legacy graph from context (may contain unfiltered builtins)", 
                  file=sys.stderr)
            try:
                edge_count = len(ctx.current_dependency_graph.edges)
                hotspot_names = []  # Return empty to avoid showing builtins
                circular_count = len(ctx.current_dependency_graph.circular_deps)
            except Exception as e:
                print(f"[TemporalContext] Legacy graph access failed: {e}", file=sys.stderr)
        else:
            print(f"[TemporalContext] No graph available!", file=sys.stderr)
        
        # Build high-risk symbols from breaking changes
        high_risk_symbols = []
        if breaking_change_alerts:
            # Extract unique symbols from breaking change alerts
            seen_symbols = set()
            for alert in breaking_change_alerts:
                symbol_id = alert.symbol_id if hasattr(alert, 'symbol_id') else alert.get('symbol_id', '')
                if symbol_id and symbol_id not in seen_symbols:
                    seen_symbols.add(symbol_id)
                    # Get display name if possible
                    display_name = symbol_id
                    if nx_graph:
                        display_name = nx_graph.get_display_name(symbol_id)
                    high_risk_symbols.append(display_name)
                if len(high_risk_symbols) >= 10:
                    break
        
        # Fall back to context high_risk_symbols if no breaking changes
        if not high_risk_symbols and hasattr(ctx, 'high_risk_symbols') and ctx.high_risk_symbols:
            high_risk_symbols = ctx.high_risk_symbols[:10]
        
        return {
            'current_commit': ctx.current_commit,
            'repository_age_days': ctx.repository_age_days,
            'total_commits_analyzed': ctx.total_commits_analyzed,
            'symbols_tracked': len(ctx.symbol_timelines),

            # Dependency metrics from graph
            'dependencies': {
                # NEW (preferred)
                'total_high_fidelity': edge_count,
                # BACK-COMPAT (older tools expect this)
                'total': edge_count,
                'total_dependencies': edge_count,

                'cross_module': insights.get('cross_module_dependencies', 0),
                'patterns': insights.get('dependency_patterns', {})
            },

            'hotspots': hotspots[:10],
            'hotspot_names': hotspot_names,
            
            # Architecture insights
            'high_fan_out': insights.get('high_fan_out_symbols', [])[:5],
            'high_fan_in': insights.get('high_fan_in_symbols', [])[:5],
            
            # Risk info
            'circular_dependencies': circular_count,
            'breaking_changes': breaking_change_count,  # Use the count from stored alerts
            'high_risk_symbols': high_risk_symbols,
            
            # Insights
            'insights': [
                {
                    'type': i.insight_type.value if hasattr(i.insight_type, 'value') else str(i.insight_type),
                    'summary': i.summary,
                    'confidence': i.confidence
                }
                for i in (ctx.architectural_insights or [])[:10]
            ]
        }
    
    def get_context_summary(self) -> str:
        """
        Get a text summary of the current temporal context.
        
        Returns:
            Human-readable summary string
        """
        # Note: This is sync, so we can't call async _load_analysis_state here
        # The caller should ensure get_temporal_context() is called first
        
        if not self._current_context:
            return "No temporal context available. Run analyze_repository_temporal first."
        
        ctx = self._current_context
        
        # Try insight accumulator if it has actual insights
        if self.insight_accumulator:
            insight_summary = self.insight_accumulator.get_context_summary()
            if "No temporal analysis" not in insight_summary and "# Temporal Analysis Insights" in insight_summary:
                return insight_summary
        
        # Get dependency info from NetworkX graph if available
        if hasattr(self, '_nx_dependency_graph') and self._nx_dependency_graph:
            nx_graph = self._nx_dependency_graph
            dep_count = nx_graph.total_edges
            hotspots = nx_graph.find_hotspots()[:10]
            hotspot_names = [nx_graph.get_display_name(h) for h in hotspots]
            circular_count = len(nx_graph.find_circular_dependencies(limit=20))
        elif ctx.current_dependency_graph:
            dep_count = len(ctx.current_dependency_graph.edges)
            hotspot_names = ctx.current_dependency_graph.hotspots[:10]
            circular_count = len(ctx.current_dependency_graph.circular_deps)
        else:
            dep_count = 0
            hotspot_names = []
            circular_count = 0
        
        summary = f"""# Temporal Codebase Understanding

## Repository State
- Current commit: {ctx.current_commit[:8] if ctx.current_commit else 'N/A'}
- Age: {ctx.repository_age_days} days
- Commits analyzed: {ctx.total_commits_analyzed}
- Symbols tracked: {len(ctx.symbol_timelines)}

## Dependency Analysis
- Total dependencies: {dep_count}
- Hotspots: {len(hotspot_names)}
- Circular dependencies: {circular_count}

## Risk Assessment
- High-risk symbols: {len(ctx.high_risk_symbols)}
- Recent breaking changes: {len(ctx.recent_breaking_changes)}
"""
        
        if hotspot_names:
            summary += "\n## Top Hotspots\n"
            for h in hotspot_names[:5]:
                summary += f"- `{h}`\n"
        
        if ctx.high_risk_symbols:
            summary += "\n## High-Risk Symbols\n"
            for sym in ctx.high_risk_symbols[:5]:
                display = self._nx_dependency_graph.get_display_name(sym) if hasattr(self, '_nx_dependency_graph') and self._nx_dependency_graph else sym
                summary += f"- `{display}`\n"
        
        return summary
    
    async def _save_analysis_state(self):
        """Persist the analysis state to storage."""
        if not self.store or not self._current_context:
            return
        
        try:
            repo_id = self._compute_repo_id()
            
            # Serialize context
            context_dict = {
                'current_commit': self._current_context.current_commit,
                'repository_age_days': self._current_context.repository_age_days,
                'total_commits_analyzed': self._current_context.total_commits_analyzed,
                'symbol_timelines': {
                    k: v.to_dict() for k, v in self._current_context.symbol_timelines.items()
                },
                'dependency_evolution': self._current_context.dependency_evolution,
                'recent_breaking_changes': [
                    a.to_dict() for a in self._current_context.recent_breaking_changes
                ],
                'high_risk_symbols': self._current_context.high_risk_symbols,
                'architectural_insights': [
                    i.to_dict() for i in self._current_context.architectural_insights
                ] if self._current_context.architectural_insights else [],
                'pattern_insights': [
                    i.to_dict() for i in self._current_context.pattern_insights
                ] if self._current_context.pattern_insights else [],
                'predicted_impacts': self._current_context.predicted_impacts,
                'commit_order': self._commit_order,
                'last_analysis_commit': self._last_analysis_commit
            }
            
            # Serialize the in-memory graph (not the legacy context graph)
            if self._nx_dependency_graph:
                graph_dict = self._nx_dependency_graph.to_dict()
                context_dict['dependency_graph'] = graph_dict
                print(f"[TemporalSCIP] Saving graph with {len(graph_dict.get('nodes', []))} nodes, "
                      f"{len(graph_dict.get('edges', []))} edges", file=sys.stderr)
            
            await self.store.save_temporal_context(repo_id, context_dict)
            print(f"[TemporalSCIP] Saved analysis state for {repo_id}", file=sys.stderr)
            
        except Exception as e:
            print(f"[TemporalSCIP] Failed to save analysis state: {e}", file=sys.stderr)

    async def _load_analysis_state(self):
        """Load analysis state from storage."""
        if not self.store:
            print(f"[TemporalSCIP] No store available for loading state", file=sys.stderr)
            return
        
        try:
            repo_id = self._compute_repo_id()
            context_dict = await self.store.get_temporal_context(repo_id)
            
            if not context_dict:
                print(f"[TemporalSCIP] No saved context found in store", file=sys.stderr)
                return
            
            print(f"[TemporalSCIP] Loading analysis state from storage...", file=sys.stderr)
            
            # Restore dependency graph FIRST - this is critical
            if 'dependency_graph' in context_dict and context_dict['dependency_graph']:
                from services.graph.dependency_graph import create_dependency_graph
                
                graph_dict = context_dict['dependency_graph']
                print(f"[TemporalSCIP] Restoring graph with {len(graph_dict.get('nodes', []))} nodes, "
                    f"{len(graph_dict.get('edges', []))} edges", file=sys.stderr)
                
                self._nx_dependency_graph = create_dependency_graph(
                    commit_hash=context_dict.get('current_commit', ''),
                    from_dict=graph_dict
                )
                
                print(f"[TemporalSCIP] Graph restored: {self._nx_dependency_graph.total_nodes} nodes, "
                    f"{self._nx_dependency_graph.total_edges} edges", file=sys.stderr)
            else:
                print(f"[TemporalSCIP] No dependency_graph in saved context", file=sys.stderr)
            
            # Restore commit order
            self._commit_order = context_dict.get('commit_order', [])
            self._last_analysis_commit = context_dict.get('last_analysis_commit')
            
            # Restore symbol timelines
            if 'symbol_timelines' in context_dict:
                from models.temporal_schemas import SymbolTimeline
                self._symbol_timelines = {
                    k: SymbolTimeline.from_dict(v) if isinstance(v, dict) else v
                    for k, v in context_dict['symbol_timelines'].items()
                }
            
            # Restore breaking change alerts
            recent_breaking_changes = context_dict.get('recent_breaking_changes')
            if recent_breaking_changes is not None:
                from models.temporal_schemas import BreakingChangeAlert
                self._breaking_change_alerts = [
                    BreakingChangeAlert.from_dict(bc) if isinstance(bc, dict) else bc
                    for bc in recent_breaking_changes
                ]
                print(f"[TemporalSCIP] Restored {len(self._breaking_change_alerts)} breaking change alerts", file=sys.stderr)
            else:
                self._breaking_change_alerts = []
                print(f"[TemporalSCIP] No breaking change alerts in context", file=sys.stderr)

            # Restore timelines
            from models.temporal_schemas import (
                SymbolTimeline, BreakingChangeAlert, TemporalInsight,
                DependencyGraph as LegacyDependencyGraph
            )
            
            timelines = {}
            for k, v in context_dict.get('symbol_timelines', {}).items():
                timelines[k] = SymbolTimeline.from_dict(v)
            
            breaking_changes = []
            for a in context_dict.get('recent_breaking_changes', []):
                breaking_changes.append(BreakingChangeAlert.from_dict(a))
            
            architectural_insights = []
            for i in context_dict.get('architectural_insights', []):
                architectural_insights.append(TemporalInsight.from_dict(i))
            
            pattern_insights = []
            for i in context_dict.get('pattern_insights', []):
                pattern_insights.append(TemporalInsight.from_dict(i))
            
            # Create lightweight graph for context (legacy compatibility)
            # Note: The real graph is in self._nx_dependency_graph
            lightweight_graph = LegacyDependencyGraph(
                commit_hash=context_dict.get('current_commit', ''),
                edges=[],
                nodes={},
                hotspots=[],
                circular_deps=[]
            )
            
            # Rebuild context
            self._current_context = TemporalContext(
                current_commit=context_dict.get('current_commit', ''),
                repository_age_days=context_dict.get('repository_age_days', 0),
                total_commits_analyzed=context_dict.get('total_commits_analyzed', 0),
                symbol_timelines=timelines,
                current_dependency_graph=lightweight_graph,
                dependency_evolution=context_dict.get('dependency_evolution', []),
                recent_breaking_changes=breaking_changes,
                high_risk_symbols=context_dict.get('high_risk_symbols', []),
                architectural_insights=architectural_insights,
                pattern_insights=pattern_insights,
                predicted_impacts=context_dict.get('predicted_impacts', {})
            )
            
            print(f"[TemporalSCIP] Restored context: {len(timelines)} timelines, "
                  f"graph: {self._nx_dependency_graph.total_nodes if self._nx_dependency_graph else 0} nodes",
                  file=sys.stderr)
            
            self._symbol_timelines = timelines
            print(f"[TemporalSCIP] Loaded analysis state for {repo_id}", file=sys.stderr)
                  
        except Exception as e:
            print(f"[TemporalSCIP] Failed to load analysis state: {e}", file=sys.stderr)
            traceback.print_exc()

    # ============== Helper Methods ==============
    
    def _symbol_changed(self, old: SymbolSnapshot, new: SymbolSnapshot) -> bool:
        """Check if a symbol has meaningfully changed."""
        return (
            old.signature != new.signature or
            old.visibility != new.visibility or
            old.file_path != new.file_path or
            old.name != new.name or
            old.documentation != new.documentation
        )
    
    def _determine_change_type(self, old: SymbolSnapshot, new: SymbolSnapshot) -> ChangeType:
        """Determine what type of change occurred."""
        if old.file_path != new.file_path:
            return ChangeType.MOVED
        if old.name != new.name:
            return ChangeType.RENAMED
        if old.signature != new.signature:
            return ChangeType.SIGNATURE_CHANGED
        if old.visibility != new.visibility:
            return ChangeType.VISIBILITY_CHANGED
        return ChangeType.MODIFIED
    
    def _calculate_deletion_risk(self, dependent_count: int) -> BreakingChangeRisk:
        """Calculate risk level for a deleted symbol."""
        if dependent_count > 10:
            return BreakingChangeRisk.CRITICAL
        elif dependent_count > 5:
            return BreakingChangeRisk.HIGH
        elif dependent_count > 0:
            return BreakingChangeRisk.MEDIUM
        return BreakingChangeRisk.LOW
    
    def _calculate_signature_change_risk(self, dependent_count: int) -> BreakingChangeRisk:
        """Calculate risk level for a signature change."""
        if dependent_count > 20:
            return BreakingChangeRisk.HIGH
        elif dependent_count > 5:
            return BreakingChangeRisk.MEDIUM
        elif dependent_count > 0:
            return BreakingChangeRisk.LOW
        return BreakingChangeRisk.NONE
    
    def _find_circular_deps(self, edges: List[DependencyEdge]) -> List[Tuple[str, str]]:
        """Find circular dependencies."""
        adj = defaultdict(list)
        for edge in edges:
            adj[edge.source_symbol].append(edge.target_symbol)
        
        cycles = []
        for source, targets in adj.items():
            for target in targets:
                if source in adj.get(target, []):
                    if (target, source) not in cycles:
                        cycles.append((source, target))
        
        return cycles[:20]
    
    def _find_enclosing_symbol_for_occurrence(
        self,
        doc: Dict[str, Any],
        occ: Dict[str, Any]
    ) -> Optional[str]:
        """Find the symbol that encloses an occurrence."""
        occ_range = occ.get('range', [])
        if not occ_range:
            return None
        
        occ_line = occ_range[0] if occ_range else 0
        
        for def_occ in doc.get('occurrences', []):
            role = def_occ.get('symbol_roles', 0)
            if bool(role & 1):  # Is definition
                enclosing_range = def_occ.get('enclosing_range', [])
                if enclosing_range and len(enclosing_range) >= 3:
                    start_line = enclosing_range[0]
                    end_line = enclosing_range[2] if len(enclosing_range) > 2 else start_line
                    if start_line <= occ_line <= end_line:
                        return def_occ.get('symbol')
        
        return doc.get('relative_path', '')
    
    def _determine_kind(self, sym: Dict) -> str:
        """Determine symbol kind from SCIP data."""
        symbol = sym.get('symbol', '') if isinstance(sym, dict) else str(sym)
        
        # Ensure symbol is a string
        if not isinstance(symbol, str):
            symbol = str(symbol) if symbol else ''
        
        if '()' in symbol:
            return 'function'
        if '#' in symbol:
            return 'class'
        return 'variable'
    
    def _determine_visibility(self, sym: Dict) -> str:
        """Determine symbol visibility."""
        symbol = sym.get('symbol', '') if isinstance(sym, dict) else str(sym)
        
        # Ensure symbol is a string
        if not isinstance(symbol, str):
            symbol = str(symbol) if symbol else ''
        
        # Extract name from symbol string
        try:
            name = symbol.split('/')[-1].strip('`').rstrip('().')
        except AttributeError:
            # Fallback if symbol is still not a string
            name = str(symbol) if symbol else ''
        
        sig = ''
        if isinstance(sym, dict):
            sig = sym.get('signature_documentation', '')
            if not isinstance(sig, str):
                sig = str(sig) if sig else ''
        sig = sig.lower()
        
        if 'private' in sig:
            return 'private'
        if 'protected' in sig:
            return 'protected'
        if name.startswith('_'):
            return 'private'
        return 'public'
    
    def _extract_display_name(self, symbol_id: str) -> str:
        """Extract display name from symbol ID using type-first parsing."""
        from services.scip.scip_symbol_parser import extract_display_name
        
        # Ensure symbol_id is a string
        if not isinstance(symbol_id, str):
            symbol_id = str(symbol_id) if symbol_id else ''
        
        if not symbol_id:
            return ''
        
        return extract_display_name(symbol_id)
    
    def _compute_signature_diff(self, old_sig: str, new_sig: str) -> str:
        """Compute a readable diff between signatures."""
        if not old_sig or not new_sig:
            return ""
        return f"- {old_sig}\n+ {new_sig}"
    
    def _generate_breaking_explanation(
        self,
        change: SymbolChange,
        timeline: Optional[SymbolTimeline],
        dependents: List[str]
    ) -> str:
        """Generate explanation for a breaking change."""
        name = timeline.current_name if timeline else change.symbol_id
        
        if change.change_type == ChangeType.DELETED:
            return (
                f"Symbol '{name}' was deleted. "
                f"This affects {len(dependents)} dependent symbol(s). "
                f"All references to this symbol will fail."
            )
        if change.change_type == ChangeType.SIGNATURE_CHANGED:
            return (
                f"Signature of '{name}' changed. "
                f"This may break {len(dependents)} caller(s) that depend on the old signature."
            )
        return f"Symbol '{name}' changed in a potentially breaking way."
    
    def _generate_breaking_suggestions(
        self,
        change_type: ChangeType,
        dependent_count: int,
        risk: BreakingChangeRisk
    ) -> List[str]:
        """Generate suggestions for handling breaking change."""
        suggestions = []
        
        if change_type == ChangeType.DELETED:
            suggestions.append("Add deprecation warning before removing")
            if dependent_count > 5:
                suggestions.append("Create a migration guide for dependent code")
            suggestions.append("Consider keeping the old symbol as an alias")
        
        if change_type == ChangeType.SIGNATURE_CHANGED:
            suggestions.append("Add overload with old signature for backward compatibility")
            suggestions.append("Update all callers if breaking change is intentional")
            suggestions.append("Consider using default parameters for new parameters")
        
        if risk in (BreakingChangeRisk.HIGH, BreakingChangeRisk.CRITICAL):
            suggestions.append("Consider phased rollout or feature flag")
            suggestions.append("Add comprehensive tests for all affected code paths")
        
        return suggestions
    
    def _generate_historical_context(self, timeline: SymbolTimeline) -> str:
        """Generate historical context for a symbol."""
        if not timeline.changes:
            return ""
        
        return (
            f"First appeared in {timeline.first_seen_commit[:8]}. "
            f"Modified {timeline.total_modifications} times. "
            f"Stability score: {timeline.stability_score:.2f}"
        )
    
    def _get_commits_to_analyze(self, max_commits: int, incremental: bool) -> List[str]:
        """Get list of commits to analyze."""
        try:
            commits = list(self.git_service.repo.iter_commits(max_count=max_commits))
            
            if not commits:
                return []
            
            # Oldest first
            commit_hashes = [c.hexsha for c in reversed(commits)]
            
            if incremental and self._last_analysis_commit:
                try:
                    last_idx = commit_hashes.index(self._last_analysis_commit)
                    commit_hashes = commit_hashes[last_idx:]
                except ValueError:
                    pass
            
            return commit_hashes[:max_commits]
            
        except Exception as e:
            print(f"[TemporalSCIP] Error getting commits: {e}", file=sys.stderr)
            return []
    
    def _get_head_commit(self) -> str:
        try:
            return self.git_service.repo.head.commit.hexsha
        except Exception:
            return ""
    
    def _get_repo_info(self, commits: List[str]) -> Dict:
        try:
            first_commit = list(self.git_service.repo.iter_commits())[-1]
            age_days = (datetime.now(timezone.utc) - first_commit.committed_datetime.replace(tzinfo=timezone.utc)).days
        except Exception:
            age_days = 0
        
        return {
            'head_commit': self._get_head_commit(),
            'commits_analyzed': len(commits),
            'age_days': age_days
        }
    
    async def _cache_index(self, commit_hash: str, index: Any):
        """Cache an index to persistent storage."""
        import sys
        
        if not index:
            print(f"[TemporalSCIP] WARNING: Not caching empty index for {commit_hash[:8]}", file=sys.stderr)
            return
        
        # Convert Index object to dict if needed
        if not isinstance(index, dict):
            index_dict = self._index_to_dict(index)
        else:
            index_dict = index
        
        # Debug: Verify documents are present
        docs = index_dict.get("documents", [])
        print(f"[TemporalSCIP] Caching index for {commit_hash[:8]}: {len(docs)} documents", file=sys.stderr)
        
        if docs:
            first_doc = docs[0]
            print(f"[TemporalSCIP]   First doc: {first_doc.get('relative_path', 'N/A')}, "
                  f"{len(first_doc.get('occurrences', []))} occurrences, "
                  f"{len(first_doc.get('symbols', []))} symbols", file=sys.stderr)
        
        # Calculate stats
        file_count = len(docs)
        symbol_count = sum(len(doc.get("symbols", [])) for doc in docs)
        reference_count = sum(len(doc.get("occurrences", [])) for doc in docs)
        
        metadata = SCIPIndexMetadata(
            commit_hash=commit_hash,
            indexed_at=datetime.now(timezone.utc),
            language="python",
            file_count=file_count,
            symbol_count=symbol_count,
            reference_count=reference_count,
            index_size_bytes=0,
            indexer_version="tree-sitter-fallback"
        )
        
        saved = await self.store.save_index(
            self.repo_id,
            commit_hash,
            index_dict,
            metadata
        )
        
        if saved:
            print(f"[TemporalSCIP]   ✓ Cached successfully", file=sys.stderr)
        else:
            print(f"[TemporalSCIP]   ✗ Failed to cache index", file=sys.stderr)
    
    def _index_to_dict(self, index) -> Dict[str, Any]:
        """Convert an Index object to a dictionary for storage."""
        import sys
        
        if isinstance(index, dict):
            return index
        
        # Handle Index object
        documents = []
        index_documents = getattr(index, 'documents', [])
        
        print(f"[TemporalSCIP] _index_to_dict: Converting {len(index_documents)} documents", file=sys.stderr)
        
        for doc in index_documents:
            doc_dict = {
                "relative_path": getattr(doc, 'relative_path', ''),
                "language": doc.language.value if hasattr(doc.language, 'value') else str(getattr(doc, 'language', '')),
                "occurrences": [],
                "symbols": [],
                "text": getattr(doc, 'text', '')
            }
            
            # Convert occurrences
            for occ in getattr(doc, 'occurrences', []):
                occ_dict = {
                    "symbol": getattr(occ, 'symbol', ''),
                    "symbol_roles": int(occ.symbol_roles) if hasattr(occ, 'symbol_roles') else 0,
                    "range": []
                }
                
                # Handle range conversion
                if hasattr(occ, 'range') and occ.range:
                    if hasattr(occ.range, 'to_scip_range'):
                        occ_dict["range"] = occ.range.to_scip_range()
                    elif hasattr(occ.range, 'start') and hasattr(occ.range, 'end'):
                        occ_dict["range"] = [
                            occ.range.start.line,
                            occ.range.start.character,
                            occ.range.end.line,
                            occ.range.end.character
                        ]
                
                # Handle enclosing_range if present
                if hasattr(occ, 'enclosing_range') and occ.enclosing_range:
                    if hasattr(occ.enclosing_range, 'to_scip_range'):
                        occ_dict["enclosing_range"] = occ.enclosing_range.to_scip_range()
                
                doc_dict["occurrences"].append(occ_dict)
            
            # Convert symbols
            for sym in getattr(doc, 'symbols', []):
                sym_dict = {
                    "symbol": getattr(sym, 'symbol', ''),
                    "display_name": getattr(sym, 'display_name', ''),
                    "documentation": list(getattr(sym, 'documentation', [])),
                    "signature_documentation": getattr(sym, 'signature_documentation', ''),
                    "enclosing_symbol": getattr(sym, 'enclosing_symbol', '')
                }
                doc_dict["symbols"].append(sym_dict)
            
            documents.append(doc_dict)
            
            print(f"[TemporalSCIP]   Converted doc {doc_dict['relative_path']}: "
                  f"{len(doc_dict['occurrences'])} occurrences, "
                  f"{len(doc_dict['symbols'])} symbols", file=sys.stderr)
        
        # Handle metadata
        metadata_dict = {}
        if hasattr(index, 'metadata') and index.metadata:
            metadata_dict = {
                "version": getattr(index.metadata, 'version', 1),
                "project_root": getattr(index.metadata, 'project_root', ''),
                "tool_info": getattr(index.metadata, 'tool_info', {})
            }
        
        result = {
            "metadata": metadata_dict,
            "documents": documents,
            "external_symbols": [],
            "commit_hash": getattr(index, 'commit_hash', ''),
            "indexed_at": getattr(index, 'indexed_at', datetime.now(timezone.utc)).isoformat()
                if hasattr(getattr(index, 'indexed_at', None), 'isoformat')
                else str(datetime.now(timezone.utc))
        }
        
        print(f"[TemporalSCIP] _index_to_dict: Result has {len(result['documents'])} documents", file=sys.stderr)
        
        return result
