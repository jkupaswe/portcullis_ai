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
import sys
import time
import asyncio
import hashlib
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Any, Tuple, Set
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

from .symbol_timeline import SymbolTimelineService
from .dependency_tracker import DependencyTracker
from .breaking_change_detector import BreakingChangeDetector
from .insight_accumulator import InsightAccumulator
from .diff_analyzer import DiffAnalyzer
from .worktree_manager import WorktreeManager, WorktreeError
from .worktree_indexer import WorktreeIndexer, WorktreeIndexTask, WorktreeIndexResult
from .git_diff_utils import GitDiffUtils, FileDiffInfo
from services.graph.commit_graph_manager import CommitGraphManager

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
    INDEX_TIMEOUT_SECONDS = 300  # 5 min per full index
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
    
    # async def _index_all_commits_parallel(
    #     self,
    #     commits: List[str],
    #     languages: Optional[List[str]],
    #     errors: List[str]
    # ) -> Dict[str, IndexedCommit]:
    #     """
    #     Index all commits in parallel using git worktrees with INCREMENTAL indexing.
        
    #     For each commit, we:
    #     1. Check if we have a cached full index
    #     2. If not, find the nearest ancestor with a cached index
    #     3. Get only the changed files between ancestor and current commit
    #     4. Index only those files
    #     5. Merge with ancestor's index to create full index
    #     """
    #     print(f"[TemporalSCIP] Starting INCREMENTAL parallel indexing of {len(commits)} commits", file=sys.stderr)
    #     print(f"[TemporalSCIP] Using worktrees: {self._use_worktrees}", file=sys.stderr)
        
    #     # Check cache first
    #     cached: Dict[str, IndexedCommit] = {}
    #     uncached: List[str] = []
        
    #     for commit_hash in commits:
    #         cached_index = await self.store.get_index(self.repo_id, commit_hash)
    #         if cached_index:
    #             print(f"[TemporalSCIP] ✓ Cache hit: {commit_hash[:8]}", file=sys.stderr)
    #             indexed = self._create_indexed_commit_from_cache(commit_hash, cached_index)
    #             cached[commit_hash] = indexed
    #         else:
    #             print(f"[TemporalSCIP] ✗ Cache miss: {commit_hash[:8]}", file=sys.stderr)
    #             uncached.append(commit_hash)
        
    #     print(f"[TemporalSCIP] Cached: {len(cached)}, To index: {len(uncached)}", file=sys.stderr)
        
    #     if not uncached:
    #         return cached
        
    #     # NEW: Build incremental indexing plan
    #     indexing_plan = await self._build_incremental_indexing_plan(uncached, cached, languages)
        
    #     # Index uncached commits using worktrees with incremental support
    #     if self._use_worktrees:
    #         indexed_data, index_errors = await self._index_with_worktrees_incremental(
    #             indexing_plan, languages
    #         )
    #     else:
    #         indexed_data, index_errors = await self._index_sequential_fallback(
    #             uncached, languages
    #         )
        
    #     errors.extend(index_errors)
        
    #     # Convert indexed data to IndexedCommit objects and cache
    #     for commit_hash, index_data in indexed_data.items():
    #         indexed = self._create_indexed_commit(commit_hash, index_data)
    #         cached[commit_hash] = indexed
    #         # Cache the full merged index
    #         await self._cache_index(commit_hash, index_data)
        
    #     print(f"[TemporalSCIP] Total indexed: {len(cached)}", file=sys.stderr)
    #     return cached
    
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
        languages: Optional[List[str]]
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
                extractor_factory=extractor_factory
            )
            
            return indexed_data, errors
            
        except Exception as e:
            print(f"[TemporalSCIP] Worktree indexing failed: {e}", file=sys.stderr)
            print(f"[TemporalSCIP] Falling back to sequential indexing", file=sys.stderr)
            
            # Fallback to sequential
            commits = [p["commit_hash"] for p in indexing_plan]
            return await self._index_sequential_fallback(commits, languages)
    
    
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
            extractors = {}
            
            print(f"[ExtractorFactory] Creating extractors for {repo_path}", file=sys.stderr)
            print(f"[ExtractorFactory]   store is not None: {store is not None}", file=sys.stderr)
            print(f"[ExtractorFactory]   repo_id: {repo_id}", file=sys.stderr)
            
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
            
            print(f"[ExtractorFactory] Returning {len(extractors)} extractors: {list(extractors.keys())}", file=sys.stderr)
            return extractors
        
        return factory
    
    def _compute_repo_id(self) -> str:
        """Generate unique ID for the repository."""
        repo_path = str(self.git_service.repo.working_dir)
        return hashlib.sha256(repo_path.encode()).hexdigest()[:16]
    
    
    # ============== Core Analysis Methods ==============
    
    async def analyze_repository(
        self,
        max_commits: int = None,
        languages: Optional[List[str]] = None,
        incremental: bool = True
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
        
        Returns complete temporal analysis with 3D understanding.
        """
        if max_commits is None:
            max_commits = self.MAX_COMMITS_DEFAULT
            
        start_time = time.time()
        errors = []
        
        print(f"[TemporalSCIP] Starting FULL PARALLEL analysis (max_commits={max_commits}, workers={self.MAX_PARALLEL_INDEXERS})", file=sys.stderr)
        
        # Phase 1: Get commit history
        print("[TemporalSCIP] Phase 1: Building commit history...", file=sys.stderr)
        commits = self._get_commits_to_analyze(max_commits, incremental)
        
        if not commits:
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
        print(f"[TemporalSCIP] Found {len(commits)} commits to analyze", file=sys.stderr)
        
        # Phase 2: Index ALL commits in parallel
        print("[TemporalSCIP] Phase 2: Full parallel SCIP indexing...", file=sys.stderr)
        index_start = time.time()
        indexed_commits = await self._index_all_commits_parallel(commits, languages, errors)
        index_duration = time.time() - index_start
        print(f"[TemporalSCIP] Indexed {len(indexed_commits)} commits in {index_duration:.1f}s", file=sys.stderr)
        
        # Phase 3: Extract complete symbol snapshots at each commit
        print("[TemporalSCIP] Phase 3: Extracting symbol snapshots...", file=sys.stderr)
        snapshot_start = time.time()
        await self._extract_all_symbol_snapshots(indexed_commits)
        snapshot_duration = time.time() - snapshot_start
        print(f"[TemporalSCIP] Extracted symbols from {len(indexed_commits)} commits in {snapshot_duration:.1f}s", file=sys.stderr)
        
        # Phase 4: Compute semantic deltas between consecutive commits
        print("[TemporalSCIP] Phase 4: Computing semantic deltas...", file=sys.stderr)
        delta_start = time.time()
        deltas = await self._compute_all_semantic_deltas(commits, indexed_commits)
        delta_duration = time.time() - delta_start
        print(f"[TemporalSCIP] Computed {len(deltas)} semantic deltas in {delta_duration:.1f}s", file=sys.stderr)
        
        # Phase 5: Build comprehensive symbol timelines
        print("[TemporalSCIP] Phase 5: Building complete symbol timelines...", file=sys.stderr)
        timeline_start = time.time()
        timelines = await self._build_complete_timelines(commits, indexed_commits, deltas)
        timeline_duration = time.time() - timeline_start
        print(f"[TemporalSCIP] Built {len(timelines)} symbol timelines in {timeline_duration:.1f}s", file=sys.stderr)
        
        # Phase 6: Track complete dependency evolution
        print("[TemporalSCIP] Phase 6: Tracking dependency evolution...", file=sys.stderr)
        dep_start = time.time()
        dep_graph, dep_evolution = await self._track_dependency_evolution(commits, indexed_commits)
        dep_duration = time.time() - dep_start
        # Use total_edges property for NetworkXDependencyGraph
        edge_count = dep_graph.total_edges if hasattr(dep_graph, 'total_edges') else len(dep_graph.edges)
        print(f"[TemporalSCIP] Tracked {edge_count} dependencies across {len(dep_evolution)} transitions in {dep_duration:.1f}s", file=sys.stderr)
        
        # Phase 7: Detect ALL breaking changes with full context
        print("[TemporalSCIP] Phase 7: Detecting breaking changes...", file=sys.stderr)
        break_start = time.time()
        breaking_alerts = await self._detect_all_breaking_changes(timelines, deltas, dep_graph)
        break_duration = time.time() - break_start
        print(f"[TemporalSCIP] Found {len(breaking_alerts)} breaking changes in {break_duration:.1f}s", file=sys.stderr)
        
        # Phase 8: Generate deep insights (if LLM available)
        insights_count = 0
        if self.insight_accumulator:
            print("[TemporalSCIP] Phase 8: Generating deep insights...", file=sys.stderr)
            insight_start = time.time()
            insights_count = await self._generate_deep_insights(
                timelines, dep_graph, dep_evolution, breaking_alerts, indexed_commits
            )
            insight_duration = time.time() - insight_start
            print(f"[TemporalSCIP] Generated {insights_count} insights in {insight_duration:.1f}s", file=sys.stderr)
        
        # Build complete temporal context
        await self._build_complete_temporal_context(
            timelines, dep_graph, dep_evolution, breaking_alerts, commits, indexed_commits
        )
        
        # Calculate statistics
        stats = self._calculate_analysis_stats(deltas)
        
        # Save state
        self._last_analysis_commit = commits[-1] if commits else None
        await self._save_analysis_state()
        
        elapsed = time.time() - start_time
        print(f"[TemporalSCIP] ✅ FULL analysis complete in {elapsed:.1f}s", file=sys.stderr)
        print(f"[TemporalSCIP]    - Indexing: {index_duration:.1f}s ({len(indexed_commits)} commits)", file=sys.stderr)
        print(f"[TemporalSCIP]    - Snapshots: {snapshot_duration:.1f}s", file=sys.stderr)
        print(f"[TemporalSCIP]    - Deltas: {delta_duration:.1f}s ({len(deltas)} transitions)", file=sys.stderr)
        print(f"[TemporalSCIP]    - Timelines: {timeline_duration:.1f}s ({len(timelines)} symbols)", file=sys.stderr)
        print(f"[TemporalSCIP]    - Dependencies: {dep_duration:.1f}s ({edge_count} edges)", file=sys.stderr)
        
        return TemporalAnalysisResult(
            success=len(errors) < len(commits) // 2,
            commits_analyzed=len(commits),
            commits_indexed=len(indexed_commits),
            symbols_tracked=len(timelines),
            dependencies_found=edge_count,
            breaking_changes=len(breaking_alerts),
            insights_generated=insights_count,
            analysis_time_seconds=elapsed,
            errors=errors,
            symbols_created=stats['created'],
            symbols_deleted=stats['deleted'],
            symbols_modified=stats['modified'],
            dependency_changes=stats['dep_changes']
        )
    
    # ============== Full Parallel Indexing ==============
    
    async def _index_all_commits_parallel(
        self,
        commits: List[str],
        languages: Optional[List[str]],
        errors: List[str]
    ) -> Dict[str, IndexedCommit]:
        """
        Index all commits in parallel using git worktrees.
        """
        import sys
        
        print(f"[TemporalSCIP] Starting parallel indexing of {len(commits)} commits", file=sys.stderr)
        print(f"[TemporalSCIP] Using worktrees: {self._use_worktrees}", file=sys.stderr)
        
        # Check cache first
        cached: Dict[str, IndexedCommit] = {}
        uncached: List[str] = []
        
        for commit_hash in commits:
            cached_index = await self.store.get_index(self.repo_id, commit_hash)
            if cached_index:
                print(f"[TemporalSCIP] ✓ Cache hit: {commit_hash[:8]}", file=sys.stderr)
                indexed = self._create_indexed_commit_from_cache(commit_hash, cached_index)
                cached[commit_hash] = indexed
            else:
                print(f"[TemporalSCIP] ✗ Cache miss: {commit_hash[:8]}", file=sys.stderr)
                uncached.append(commit_hash)
        
        print(f"[TemporalSCIP] Cached: {len(cached)}, To index: {len(uncached)}", file=sys.stderr)
        
        if not uncached:
            return cached
        
        # Index uncached commits using worktrees
        if self._use_worktrees:
            indexed_data, index_errors = await self._index_with_worktrees(
                uncached, languages
            )
        else:
            indexed_data, index_errors = await self._index_sequential_fallback(
                uncached, languages
            )
        
        errors.extend(index_errors)
        
        # CRITICAL: Convert indexed data to IndexedCommit objects
        # This is where dependencies get extracted!
        for commit_hash, index_data in indexed_data.items():
            print(f"[TemporalSCIP] Creating IndexedCommit for {commit_hash[:8]}", file=sys.stderr)
            
            # Save to cache
            await self._cache_index(commit_hash, index_data)
            
            # Create IndexedCommit WITH dependency extraction
            indexed = self._create_indexed_commit(commit_hash, index_data)
            cached[commit_hash] = indexed
            
            print(f"[TemporalSCIP] IndexedCommit {commit_hash[:8]}: "
                  f"{len(indexed.symbols)} symbols, {len(indexed.dependencies)} deps", 
                  file=sys.stderr)
        
        print(f"[TemporalSCIP] Total indexed: {len(cached)}", file=sys.stderr)
        return cached
    
    async def _index_with_worktrees(
        self,
        commits: List[str],
        languages: Optional[List[str]]
    ) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
        """
        Index commits using parallel worktrees.
        
        Args:
            commits: List of commit hashes to index
            languages: Languages to index
            
        Returns:
            Tuple of (indexed_data, errors)
        """
        print(f"[TemporalSCIP] Using worktree-based parallel indexing", file=sys.stderr)
        
        try:
            indexer = self._get_worktree_indexer()
            
            # Create extractor factory
            extractor_factory = self._create_extractor_factory()
            
            # Run parallel indexing
            indexed_data, errors = await indexer.index_commits_parallel(
                commits=commits,
                languages=languages,
                extractor_factory=extractor_factory
            )
            
            return indexed_data, errors
            
        except Exception as e:
            print(f"[TemporalSCIP] Worktree indexing failed: {e}", file=sys.stderr)
            print(f"[TemporalSCIP] Falling back to sequential indexing", file=sys.stderr)
            
            # Fallback to sequential
            return await self._index_sequential_fallback(commits, languages)
    
    async def _index_sequential_fallback(
        self,
        commits: List[str],
        languages: Optional[List[str]]
    ) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
        """
        Sequential fallback when worktree indexing is disabled or fails.
        
        This uses git stash/checkout which modifies the working directory
        and cannot run in parallel.
        """
        print(f"[TemporalSCIP] Using sequential indexing (fallback)", file=sys.stderr)
        
        indexed_data: Dict[str, Dict[str, Any]] = {}
        errors: List[str] = []
        
        # Save current state
        original_branch = None
        stashed = False
        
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
                    print(f"[TemporalSCIP] [{i+1}/{len(commits)}] Indexing {commit_hash[:8]}", 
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
                        
                except Exception as e:
                    errors.append(f"Failed to index {commit_hash[:8]}: {str(e)[:100]}")
                    print(f"[TemporalSCIP] ✗ Error: {e}", file=sys.stderr)
            
        finally:
            # Restore original state
            try:
                repo = self.git_service.repo
                
                # Checkout original branch/commit
                if original_branch:
                    repo.git.checkout(original_branch, force=True)
                    print(f"[TemporalSCIP] Restored to {original_branch}", file=sys.stderr)
                
                # Restore stashed changes
                if stashed:
                    try:
                        repo.git.stash('pop')
                        print(f"[TemporalSCIP] Restored stashed changes", file=sys.stderr)
                    except Exception as e:
                        print(f"[TemporalSCIP] Could not restore stash: {e}", file=sys.stderr)
                        
            except Exception as e:
                print(f"[TemporalSCIP] Error restoring state: {e}", file=sys.stderr)
        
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
        
        if self._worktree_indexer:
            await self._worktree_indexer.cleanup()
            self._worktree_indexer = None
        
        if self._executor:
            self._executor.shutdown(wait=False)
        
        print(f"[TemporalSCIP] Cleanup complete", file=sys.stderr)
    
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
        Extract symbol snapshots from a SCIP index.
        
        This method:
        1. Uses SymbolNameResolver for human-friendly names
        2. Persists resolved names within the index for caching
        3. Loads cached resolved names on subsequent runs
        4. Does NOT extract dependencies here - those are queried from the graph
        """
        symbols = {}
        
        # Check for cached resolved names in the index
        cached_resolved_names = index.get("_resolved_names", {})
        
        # Get name resolver
        name_resolver = self._get_name_resolver(index)
        
        # Track newly resolved names for persistence
        new_resolved_names: Dict[str, Dict[str, Any]] = {}
        
        ROLE_DEFINITION = 1
        
        for doc in index.get("documents", []):
            file_path = doc.get("relative_path", "")
            
            # First, build a map of symbol IDs to display names from the symbols list
            symbol_info_map: Dict[str, Dict[str, Any]] = {}
            for sym in doc.get("symbols", []):
                symbol_id = sym.get("symbol", "")
                if symbol_id:
                    # Check cache first
                    if symbol_id in cached_resolved_names:
                        symbol_info_map[symbol_id] = cached_resolved_names[symbol_id]
                    else:
                        # Resolve using name resolver
                        resolved_info = self._resolve_symbol_info(
                            symbol_id, sym, file_path, name_resolver
                        )
                        symbol_info_map[symbol_id] = resolved_info
                        new_resolved_names[symbol_id] = resolved_info
                        
            SKIP_SYMBOLS = {
        'str', 'int', 'float', 'bool', 'list', 'dict', 'set', 'tuple',
        'None', 'True', 'False', 'print', 'len', 'range', 'enumerate',
        'Exception', 'TypeError', 'ValueError', 'KeyError', 'AttributeError',
        'Optional', 'List', 'Dict', 'Set', 'Tuple', 'Any', 'Union',
        '__init__', '__str__', '__repr__', 'self', 'cls',
    }
            
            # Extract symbol snapshots from occurrences
            for occ in doc.get("occurrences", []):
                symbol_id = occ.get("symbol", "")
                
                # Skip if it's a builtin/stdlib symbol
                display_name = self._extract_display_name(symbol_id)
                if display_name in SKIP_SYMBOLS:
                    continue
                
                # Also skip external package references
                if not symbol_id.startswith("scip-python python local"):
                    continue
                
                if not symbol_id:
                    continue
                
                roles = occ.get("symbol_roles", 0)
                
                # Only process definitions
                if not (roles & ROLE_DEFINITION):
                    continue
                
                # Skip local variables
                if symbol_id.startswith("local "):
                    continue
                
                # Get resolved info from cache or resolve now
                if symbol_id in symbol_info_map:
                    resolved_info = symbol_info_map[symbol_id]
                elif symbol_id in cached_resolved_names:
                    resolved_info = cached_resolved_names[symbol_id]
                else:
                    resolved_info = self._resolve_symbol_info(
                        symbol_id, None, file_path, name_resolver
                    )
                    new_resolved_names[symbol_id] = resolved_info
                
                # Extract range
                range_data = occ.get("range", [0, 0, 0])
                line_number = range_data[0] + 1 if range_data else 1
                
                # Create snapshot with resolved names
                # Note: dependencies and dependents are NOT populated here
                # They will be queried from the NetworkX graph when needed
                snapshot = SymbolSnapshot(
                    symbol_id=symbol_id,
                    name=resolved_info.get("display_name", self._extract_display_name(symbol_id)),
                    qualified_name=resolved_info.get("qualified_name", symbol_id),
                    kind=resolved_info.get("kind", self._determine_kind(occ)),
                    file_path=file_path,
                    line_number=line_number,
                    signature=resolved_info.get("signature", ""),
                    documentation=resolved_info.get("documentation", ""),
                    visibility=resolved_info.get("visibility", self._determine_visibility(occ)),
                    dependencies=[],  # Populated from graph when needed
                    dependents=[],    # Populated from graph when needed
                    commit_hash=commit_hash,
                    timestamp=datetime.now(timezone.utc)
                )
                
                symbols[symbol_id] = snapshot
        
        # Persist newly resolved names back to the index
        if new_resolved_names:
            if "_resolved_names" not in index:
                index["_resolved_names"] = {}
            index["_resolved_names"].update(new_resolved_names)
            
            # Schedule async persistence if there's a running event loop
            # Otherwise, just update the in-memory cache
            try:
                loop = asyncio.get_running_loop()
                # If we have a running loop, schedule the persistence
                loop.create_task(self._persist_resolved_names(commit_hash, new_resolved_names))
            except RuntimeError:
                # No running event loop - just skip async persistence
                # The in-memory cache update above is sufficient for the current operation
                pass
        
        return symbols
    
    def _resolve_symbol_info(
        self,
        symbol_id: str,
        sym_data: Optional[Dict[str, Any]],
        file_path: str,
        name_resolver: Optional["SymbolNameResolver"]
    ) -> Dict[str, Any]:
        """
        Resolve symbol information using available resolvers.
        
        Returns a dict with:
        - display_name: Human-friendly name
        - qualified_name: Full qualified name
        - kind: Symbol kind (function, class, etc.)
        - category: Broad category
        - signature: Type signature if available
        - documentation: Docstring if available
        - visibility: public/private/protected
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
        """Extract dependency edges from a SCIP index."""
        import sys
        from collections import Counter

        # DIAGNOSTIC: Count roles in the actual index we're processing
        role_histogram = Counter()
        for doc in index.get("documents", []):
            for occ in doc.get("occurrences", []):
                role_histogram[occ.get("symbol_roles", -1)] += 1
        
        print(f"[DEBUG] Index role histogram for {commit_hash[:8]}: {dict(role_histogram)}", file=sys.stderr)
        
        dependencies = []
        seen_edges: Set[Tuple[str, str, str]] = set()

        # Get name resolver for human-friendly names
        name_resolver = self._get_name_resolver(index) if HAS_SYMBOL_NAME_RESOLVER else None

        # Cache resolved names from the index
        cached_resolved_names = index.get("_resolved_names", {})

        # SCIP role bits (from scip.proto SymbolRole enum)
        ROLE_DEFINITION = 1 << 0       # 1
        ROLE_IMPORT = 1 << 1           # 2
        ROLE_WRITE_ACCESS = 1 << 2     # 4
        ROLE_READ_ACCESS = 1 << 3      # 8
        ROLE_GENERATED = 1 << 4        # 16
        ROLE_TEST = 1 << 5             # 32

        
        # Initialize counters
        total_definitions = 0
        total_refs = 0
        total_local_skipped = 0
        total_no_symbol = 0
        total_occs = 0
        
        documents = index.get("documents", [])
        
        # Sample first occurrence to understand structure
        if documents:
            for doc in documents[:3]:
                occs = doc.get("occurrences", [])
                if occs:
                    sample = occs[0]
                    print(f"[DEBUG] Sample occurrence keys: {list(sample.keys())}", file=sys.stderr)
                    print(f"[DEBUG] Sample occurrence: {sample}", file=sys.stderr)
                    break
        
        # Build definitions map for enclosure lookup
        definitions_by_file: Dict[str, List[Dict]] = {}
        
        for doc in documents:
            file_path = doc.get("relative_path", "")

            for occ in doc.get("occurrences", []):
                symbol_id = occ.get("symbol", "")
                if not symbol_id:
                    total_no_symbol += 1
                    continue

                # Check for role in different possible field names
                roles = occ.get("symbol_roles", 0)
                if roles == 0:
                    roles = occ.get("symbolRoles", 0)
                if roles == 0:
                    roles = occ.get("roles", 0)

                # Also check for boolean flags that some extractors use
                is_definition = occ.get("is_definition", False) or occ.get("isDefinition", False)
                if is_definition:
                    roles = roles | ROLE_DEFINITION

                # Skip definitions - we only want references
                if roles & ROLE_DEFINITION:
                    total_definitions += 1
                    continue

                # ─────────────────────────────────────────────────────────────
                # FIX: Treat READ_ACCESS (8) and WRITE_ACCESS (4) as references
                # scip-python emits READ_ACCESS for usages, not role=0
                # ─────────────────────────────────────────────────────────────
                is_reference = (
                    roles == 0 or                      # Unspecified reference
                    bool(roles & ROLE_READ_ACCESS) or  # Read access (8)
                    bool(roles & ROLE_WRITE_ACCESS)    # Write access (4)
                )
                is_import = bool(roles & ROLE_IMPORT)  # Import (2)

                if not (is_reference or is_import):
                    # Skip if it's none of the above (e.g., GENERATED, TEST only)
                    continue

                total_refs += 1

                # Skip local variables (they clutter the graph)
                if symbol_id.startswith("local "):
                    total_local_skipped += 1
                    continue
                
                total_refs += 1
                
                # Determine dependency type
                is_import = occ.get("is_import", False) or occ.get("isImport", False)
                if (roles & ROLE_IMPORT) or is_import:
                    dep_type = "import"
                else:
                    dep_type = "call"
                
                # Find enclosing symbol (the source of the dependency)
                range_data = occ.get("range", [0, 0, 0])
                occ_line = range_data[0] if range_data else 0
                
                source_symbol = self._find_enclosing_symbol(
                    definitions_by_file.get(file_path, []),
                    occ_line,
                    file_path
                )
                
                # Create unique edge key
                edge_key = (source_symbol, symbol_id, dep_type)
                if edge_key in seen_edges:
                    continue
                seen_edges.add(edge_key)
                
                # Resolve target name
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
                    source_symbol=source_symbol,
                    target_symbol=symbol_id,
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
        print(f"[TemporalSCIP]   - Total occurrences: {total_occs}", file=sys.stderr)
        print(f"[TemporalSCIP]   - Definitions: {total_definitions}", file=sys.stderr)
        print(f"[TemporalSCIP]   - References (non-local): {total_refs}", file=sys.stderr)
        print(f"[TemporalSCIP]   - Local vars skipped: {total_local_skipped}", file=sys.stderr)
        print(f"[TemporalSCIP]   - No symbol: {total_no_symbol}", file=sys.stderr)
        print(f"[TemporalSCIP]   - Unique edges: {len(dependencies)}", file=sys.stderr)
        
        return dependencies

    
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
    
    def get_symbol_dependencies_detailed(self, symbol_id: str) -> List[Dict[str, Any]]:
        """
        Get detailed dependency info for a symbol from the graph.
        
        Returns list of dicts with:
        - target: target symbol ID
        - target_display_name: human-friendly name
        - dependency_type: import, call, etc.
        - source_file: where the dependency occurs
        """
        if not self._nx_dependency_graph:
            return []
        
        return self._nx_dependency_graph.get_dependencies_for_symbol(symbol_id)
    
    def get_symbol_dependents_detailed(self, symbol_id: str) -> List[Dict[str, Any]]:
        """
        Get detailed dependent info for a symbol from the graph.
        
        Returns list of dicts with:
        - source: source symbol ID
        - source_display_name: human-friendly name
        - dependency_type: import, call, etc.
        """
        if not self._nx_dependency_graph:
            return []
        
        return self._nx_dependency_graph.get_dependents_for_symbol(symbol_id)
    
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
            # Get dependency display names
            deps = self._nx_dependency_graph.get_dependencies_for_symbol(snapshot.symbol_id)
            snapshot.dependencies = [
                d.get("target_display_name") or d.get("target", "")
                for d in deps
            ]
            
            # Get dependent display names
            dependents = self._nx_dependency_graph.get_dependents_for_symbol(snapshot.symbol_id)
            snapshot.dependents = [
                d.get("source_display_name") or d.get("source", "")
                for d in dependents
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
        
        # Get dependency display names from graph
        deps = self._nx_dependency_graph.get_dependencies_for_symbol(snapshot.symbol_id)
        snapshot.dependencies = [
            d.get("target_display_name") or d.get("target", "")
            for d in deps
        ]
        
        # Get dependent display names from graph
        dependents = self._nx_dependency_graph.get_dependents_for_symbol(snapshot.symbol_id)
        snapshot.dependents = [
            d.get("source_display_name") or d.get("source", "")
            for d in dependents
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
                "breaking_risk": change.breaking_change_risk.value if hasattr(change.breaking_change_risk, 'value') else str(change.breaking_change_risk)
            }
            
            if change.signature_diff:
                change_info["signature_diff"] = change.signature_diff
            
            result["changes"].append(change_info)
        
        # Add usage/dependency information if requested
        if include_usages and self._nx_dependency_graph:
            # Get dependencies (what this symbol uses)
            deps = self._nx_dependency_graph.get_dependencies_for_symbol(symbol_id)
            result["dependencies"] = [
                {
                    "symbol": d.get("target", ""),
                    "name": d.get("target_display_name", ""),
                    "type": d.get("dependency_type", "unknown")
                }
                for d in deps
            ]
            
            # Get dependents (what uses this symbol)
            dependents = self._nx_dependency_graph.get_dependents_for_symbol(symbol_id)
            result["usages"] = [
                {
                    "symbol": d.get("source", ""),
                    "name": d.get("source_display_name", ""),
                    "type": d.get("dependency_type", "unknown")
                }
                for d in dependents
            ]
            
            # Get impact analysis
            impact = self._nx_dependency_graph.analyze_impact(symbol_id)
            result["impact"] = {
                "risk_level": impact.risk_level,
                "risk_score": impact.risk_score,
                "total_affected": impact.total_affected,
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
        """Compute the semantic delta between two consecutive commits."""
        prev_symbols = set(prev_commit.symbols.keys())
        curr_symbols = set(curr_commit.symbols.keys())
        
        # Symbols added
        added_ids = curr_symbols - prev_symbols
        symbols_added = [curr_commit.symbols[sid] for sid in added_ids]
        
        # Symbols removed
        removed_ids = prev_symbols - curr_symbols
        symbols_removed = [prev_commit.symbols[sid] for sid in removed_ids]
        
        # Symbols potentially modified
        common_ids = prev_symbols & curr_symbols
        symbols_modified = []
        
        for sid in common_ids:
            prev_snap = prev_commit.symbols[sid]
            curr_snap = curr_commit.symbols[sid]
            
            if self._symbol_changed(prev_snap, curr_snap):
                symbols_modified.append((prev_snap, curr_snap))
        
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
        
        # Detect breaking changes in this delta
        breaking_changes = self._detect_breaking_in_delta(
            symbols_removed, symbols_modified, prev_commit, curr_commit
        )
        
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
        """Detect breaking changes within a single delta."""
        breaking = []
        
        # Deleted symbols
        for symbol in removed:
            if symbol.visibility == 'public':
                # Count dependents
                dependents = [
                    e.source_symbol for e in prev_commit.dependencies
                    if e.target_symbol == symbol.symbol_id
                ]
                
                breaking.append(SymbolChange(
                    symbol_id=symbol.symbol_id,
                    change_type=ChangeType.DELETED,
                    before=symbol,
                    after=None,
                    commit_hash=curr_commit.commit_hash,
                    commit_message=curr_commit.message,
                    author=curr_commit.author,
                    timestamp=curr_commit.timestamp,
                    breaking_change_risk=self._calculate_deletion_risk(len(dependents)),
                    affected_dependents=dependents
                ))
        
        # Modified symbols with signature changes
        for prev_snap, curr_snap in modified:
            if prev_snap.signature != curr_snap.signature and prev_snap.visibility == 'public':
                dependents = [
                    e.source_symbol for e in prev_commit.dependencies
                    if e.target_symbol == prev_snap.symbol_id
                ]
                
                breaking.append(SymbolChange(
                    symbol_id=prev_snap.symbol_id,
                    change_type=ChangeType.SIGNATURE_CHANGED,
                    before=prev_snap,
                    after=curr_snap,
                    commit_hash=curr_commit.commit_hash,
                    commit_message=curr_commit.message,
                    author=curr_commit.author,
                    timestamp=curr_commit.timestamp,
                    signature_diff=self._compute_signature_diff(prev_snap.signature, curr_snap.signature),
                    breaking_change_risk=self._calculate_signature_change_risk(len(dependents)),
                    affected_dependents=dependents
                ))
        
        return breaking
    
    # ============== Complete Timeline Building ==============
    
    async def _build_complete_timelines(
        self,
        commits: List[str],
        indexed_commits: Dict[str, IndexedCommit],
        deltas: List[SemanticDelta]
    ) -> Dict[str, SymbolTimeline]:
        """Build complete symbol timelines from all indexed commits."""
        timelines: Dict[str, SymbolTimeline] = {}
        
        # Process commits in order
        for i, commit_hash in enumerate(commits):
            if commit_hash not in indexed_commits:
                continue
            
            indexed = indexed_commits[commit_hash]
            
            if i == 0:
                # First commit - all symbols are created
                for symbol_id, snapshot in indexed.symbols.items():
                    timelines[symbol_id] = SymbolTimeline(
                        symbol_id=symbol_id,
                        current_name=snapshot.name,
                        first_seen_commit=commit_hash,
                        last_modified_commit=commit_hash,
                        changes=[SymbolChange(
                            symbol_id=symbol_id,
                            change_type=ChangeType.CREATED,
                            before=None,
                            after=snapshot,
                            commit_hash=commit_hash,
                            commit_message=indexed.message,
                            author=indexed.author,
                            timestamp=indexed.timestamp
                        )],
                        total_modifications=1,
                        stability_score=1.0
                    )
            else:
                # Subsequent commits - apply delta
                if i - 1 < len(deltas):
                    delta = deltas[i - 1]
                    self._apply_delta_to_timelines(timelines, delta, indexed)
        
        # Calculate final stability scores
        for timeline in timelines.values():
            timeline.stability_score = self._calculate_stability_score(timeline)
        
        self._symbol_timelines = timelines
        return timelines
    
    def _apply_delta_to_timelines(
        self,
        timelines: Dict[str, SymbolTimeline],
        delta: SemanticDelta,
        indexed: IndexedCommit
    ):
        """Apply a semantic delta to update timelines."""
        # Handle added symbols
        for snapshot in delta.symbols_added:
            symbol_id = snapshot.symbol_id
            timelines[symbol_id] = SymbolTimeline(
                symbol_id=symbol_id,
                current_name=snapshot.name,
                first_seen_commit=delta.to_commit,
                last_modified_commit=delta.to_commit,
                changes=[SymbolChange(
                    symbol_id=symbol_id,
                    change_type=ChangeType.CREATED,
                    before=None,
                    after=snapshot,
                    commit_hash=delta.to_commit,
                    commit_message=indexed.message,
                    author=indexed.author,
                    timestamp=indexed.timestamp
                )],
                total_modifications=1,
                stability_score=1.0
            )
        
        # Handle removed symbols
        for snapshot in delta.symbols_removed:
            symbol_id = snapshot.symbol_id
            if symbol_id in timelines:
                timeline = timelines[symbol_id]
                timeline.changes.append(SymbolChange(
                    symbol_id=symbol_id,
                    change_type=ChangeType.DELETED,
                    before=snapshot,
                    after=None,
                    commit_hash=delta.to_commit,
                    commit_message=indexed.message,
                    author=indexed.author,
                    timestamp=indexed.timestamp
                ))
                timeline.total_modifications += 1
                timeline.last_modified_commit = delta.to_commit
        
        # Handle modified symbols
        for prev_snap, curr_snap in delta.symbols_modified:
            symbol_id = prev_snap.symbol_id
            if symbol_id in timelines:
                timeline = timelines[symbol_id]
                change_type = self._determine_change_type(prev_snap, curr_snap)
                
                timeline.changes.append(SymbolChange(
                    symbol_id=symbol_id,
                    change_type=change_type,
                    before=prev_snap,
                    after=curr_snap,
                    commit_hash=delta.to_commit,
                    commit_message=indexed.message,
                    author=indexed.author,
                    timestamp=indexed.timestamp,
                    signature_diff=self._compute_signature_diff(
                        prev_snap.signature, curr_snap.signature
                    ) if prev_snap.signature != curr_snap.signature else None
                ))
                timeline.total_modifications += 1
                timeline.last_modified_commit = delta.to_commit
                timeline.current_name = curr_snap.name
    
    # ============== Dependency Evolution Tracking ==============
    
    async def _track_dependency_evolution(
        self,
        commits: List[str],
        indexed_commits: Dict[str, IndexedCommit]
    ) -> Tuple[IncrementalDependencyGraph, List[Dict]]:
        """
        Track how dependencies evolved across all commits.
        
        UPDATED: Now builds per-commit graph snapshots using incremental construction.
        Each commit gets its own clean graph.
        """
        print(f"[TemporalSCIP] _track_dependency_evolution: Processing {len(commits)} commits", 
              file=sys.stderr)
        
        evolution = []
        prev_graph: Optional[IncrementalDependencyGraph] = None
        current_graph: Optional[IncrementalDependencyGraph] = None
        
        for i, commit_hash in enumerate(commits):
            if commit_hash not in indexed_commits:
                continue
            
            indexed = indexed_commits[commit_hash]
            
            if i == 0 or prev_graph is None:
                # First commit - build from scratch
                current_graph = await self._commit_graph_manager.build_graph_from_scratch(
                    commit_hash=commit_hash,
                    symbols=indexed.symbols,
                    dependencies=indexed.dependencies
                )
            else:
                # Subsequent commits - build incrementally
                prev_commit = commits[i - 1]
                if prev_commit in indexed_commits:
                    prev_indexed = indexed_commits[prev_commit]
                    
                    # Compute delta between commits
                    delta = self._compute_graph_delta(prev_indexed, indexed)
                    
                    # Track evolution events
                    for sym in delta.symbols_added:
                        evolution.append({
                            'type': 'symbol_added',
                            'commit': commit_hash,
                            'symbol': sym.symbol_id,
                            'name': sym.name
                        })
                    
                    for sym in delta.symbols_removed:
                        evolution.append({
                            'type': 'symbol_removed',
                            'commit': commit_hash,
                            'symbol': sym.symbol_id,
                            'name': sym.name
                        })
                    
                    for edge in delta.dependencies_added:
                        evolution.append({
                            'type': 'dependency_added',
                            'commit': commit_hash,
                            'source': edge.source_symbol,
                            'target': edge.target_symbol,
                            'dep_type': edge.dependency_type
                        })
                    
                    for edge in delta.dependencies_removed:
                        evolution.append({
                            'type': 'dependency_removed',
                            'commit': commit_hash,
                            'source': edge.source_symbol,
                            'target': edge.target_symbol
                        })
                    
                    # Build incremental graph
                    current_graph = await self._commit_graph_manager.build_graph_incrementally(
                        commit_hash=commit_hash,
                        base_commit=prev_commit,
                        delta=delta
                    )
                else:
                    # No previous indexed commit, build from scratch
                    current_graph = await self._commit_graph_manager.build_graph_from_scratch(
                        commit_hash=commit_hash,
                        symbols=indexed.symbols,
                        dependencies=indexed.dependencies
                    )
            
            prev_graph = current_graph
            
            if (i + 1) % 10 == 0:
                print(f"[TemporalSCIP]   Processed {i + 1}/{len(commits)} commit graphs", 
                      file=sys.stderr)
        
        # Store reference to the latest graph
        self._current_commit_graph = current_graph
        
        # For backward compatibility, also update the old nx_dependency_graph
        if current_graph:
            self._nx_dependency_graph = current_graph.graph
        
        print(f"[TemporalSCIP] _track_dependency_evolution: Complete!", file=sys.stderr)
        if current_graph:
            print(f"[TemporalSCIP]   Latest graph: {current_graph.total_nodes} nodes, "
                  f"{current_graph.total_edges} edges", file=sys.stderr)
        print(f"[TemporalSCIP]   Evolution events: {len(evolution)}", file=sys.stderr)
        
        return current_graph, evolution
    
    def _compute_graph_delta(
        self,
        prev_indexed: IndexedCommit,
        curr_indexed: IndexedCommit
    ) -> GraphDelta:
        """
        Compute the graph delta between two indexed commits.
        
        Returns a GraphDelta that can be applied to transform
        the previous commit's graph into the current commit's graph.
        """
        prev_symbols = set(prev_indexed.symbols.keys())
        curr_symbols = set(curr_indexed.symbols.keys())
        
        # Symbols
        added_ids = curr_symbols - prev_symbols
        removed_ids = prev_symbols - curr_symbols
        common_ids = prev_symbols & curr_symbols
        
        symbols_added = [curr_indexed.symbols[sid] for sid in added_ids]
        symbols_removed = [prev_indexed.symbols[sid] for sid in removed_ids]
        
        # Check for modifications in common symbols
        symbols_modified = []
        for sid in common_ids:
            prev_snap = prev_indexed.symbols[sid]
            curr_snap = curr_indexed.symbols[sid]
            if self._symbol_changed(prev_snap, curr_snap):
                symbols_modified.append((prev_snap, curr_snap))
        
        # Dependencies
        prev_deps = {(e.source_symbol, e.target_symbol): e for e in prev_indexed.dependencies}
        curr_deps = {(e.source_symbol, e.target_symbol): e for e in curr_indexed.dependencies}
        
        prev_dep_keys = set(prev_deps.keys())
        curr_dep_keys = set(curr_deps.keys())
        
        dependencies_added = [curr_deps[k] for k in curr_dep_keys - prev_dep_keys]
        dependencies_removed = [prev_deps[k] for k in prev_dep_keys - curr_dep_keys]
        
        return GraphDelta(
            symbols_added=symbols_added,
            symbols_removed=symbols_removed,
            symbols_modified=symbols_modified,
            dependencies_added=dependencies_added,
            dependencies_removed=dependencies_removed
        )
        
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
        dep_graph: NetworkXDependencyGraph  # Changed type
    ) -> List[BreakingChangeAlert]:
        """Detect all breaking changes with complete context."""
        alerts = []
        
        # Collect all breaking changes from deltas
        all_breaking = []
        for delta in deltas:
            all_breaking.extend(delta.breaking_changes)
        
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
            
            alert = BreakingChangeAlert(
                alert_id=f"break-{change.symbol_id[:16]}-{change.commit_hash[:8]}",
                symbol_id=change.symbol_id,
                change_type=change.change_type,
                risk_level=change.breaking_change_risk,
                affected_files=affected_files[:20],
                affected_symbols=dependents[:20],
                explanation=self._generate_breaking_explanation(change, timeline, dependents),
                suggested_actions=self._generate_breaking_suggestions(
                    change.change_type, len(dependents), change.breaking_change_risk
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
        
        # Group changes by type and frequency
        add_count = sum(1 for e in evolution if e['type'] == 'dependency_added')
        remove_count = sum(1 for e in evolution if e['type'] == 'dependency_removed')
        
        # Find frequently changing areas
        change_counts = defaultdict(int)
        for e in evolution:
            change_counts[e.get('source', '')] += 1
            change_counts[e.get('target', '')] += 1
        
        hot_areas = sorted(change_counts.items(), key=lambda x: x[1], reverse=True)[:10]
        
        # This would call LLM for pattern analysis
        # For now, count basic pattern detection as insights
        return 1 if hot_areas else 0
    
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
        self._nx_dependency_graph = dep_graph
        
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
    
    async def get_unstable_symbols(self, threshold: float = 0.5) -> List[Dict[str, Any]]:
        """
        Find symbols with low stability scores.
        
        Args:
            threshold: Stability threshold (0.0-1.0)
            
        Returns:
            List of unstable symbol info
        """
        unstable = []
        
        for sym_id, timeline in self._symbol_timelines.items():
            if timeline.stability_score < threshold:
                unstable.append({
                    'symbol': timeline.current_name,
                    'symbol_id': sym_id,
                    'stability_score': timeline.stability_score,
                    'total_changes': timeline.total_modifications,
                    'first_seen': timeline.first_seen_commit[:8] if timeline.first_seen_commit else '',
                    'last_modified': timeline.last_modified_commit[:8] if timeline.last_modified_commit else ''
                })
        
        # Sort by stability score (lowest first)
        unstable.sort(key=lambda x: x['stability_score'])
        
        return unstable
    
    async def predict_change_impact(
        self,
        file_path: str,
        symbol_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """Predict impact of changing a file or symbol."""
        # Get current commit
        current_commit = self._get_head_commit()
        
        # Use cached NetworkX graph directly - no conversion!
        if self._nx_dependency_graph:
            return self.dependency_tracker.predict_impact(
                symbol_name, 
                self._nx_dependency_graph  # Direct use
            )
        # Fallback: build fresh graph
        dep_graph = await self.dependency_tracker.build_graph_at_commit(current_commit)
        return self.dependency_tracker.predict_impact(symbol_name, dep_graph)
    
    async def get_breaking_changes_since(self, since_commit: str) -> List[Dict[str, Any]]:
        """
        Get all potentially breaking changes since a specific commit.
        
        Args:
            since_commit: Starting commit hash or tag
            
        Returns:
            List of breaking change info
        """
        breaking_changes = []
        
        # Resolve tag to commit if needed
        try:
            commit_obj = self.git_service.repo.commit(since_commit)
            since_hash = commit_obj.hexsha
        except Exception:
            since_hash = since_commit
        
        # Find the commit index in our order
        try:
            start_idx = self._commit_order.index(since_hash)
        except ValueError:
            # Commit not in our analyzed range, start from beginning
            start_idx = 0
        
        # Collect breaking changes from alerts
        if self._current_context:
            for alert in self._current_context.recent_breaking_changes:
                # Check if alert is after the since_commit
                try:
                    alert_idx = self._commit_order.index(alert.commit_hash)
                    if alert_idx >= start_idx:
                        breaking_changes.append({
                            'symbol': alert.symbol_id,
                            'change_type': alert.change_type.value,
                            'risk': alert.risk_level.value,
                            'explanation': alert.explanation,
                            'affected_files': alert.affected_files,
                            'affected_symbols': alert.affected_symbols,
                            'suggested_actions': alert.suggested_actions,
                            'commit': alert.commit_hash
                        })
                except ValueError:
                    continue
        
        return breaking_changes
    
    async def get_dependency_metrics(self) -> Dict[str, Any]:
        """Get dependency metrics for the current commit."""
        current_commit = self._get_head_commit()
        
        # Use cached NetworkX graph directly - no conversion!
        if self._nx_dependency_graph:
            return self.dependency_tracker.get_coupling_metrics(
                self._nx_dependency_graph  # Direct use
            )
        # Fallback
        dep_graph = await self.dependency_tracker.build_graph_at_commit(current_commit)
        return self.dependency_tracker.get_coupling_metrics(dep_graph)
    
    async def get_temporal_context(self) -> Dict[str, Any]:
        """
        Get the complete temporal context for understanding the codebase.
        """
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
        
        # Use NetworkX graph if available, otherwise fall back to legacy
        if hasattr(self, '_nx_dependency_graph') and self._nx_dependency_graph:
            nx_graph = self._nx_dependency_graph
            edge_count = nx_graph.total_edges
            hotspots = nx_graph.find_hotspots()
            circular_count = len(nx_graph.find_circular_dependencies())
        elif ctx.current_dependency_graph:
            # Legacy DependencyGraph
            edge_count = len(ctx.current_dependency_graph.edges)
            hotspots = ctx.current_dependency_graph.hotspots
            circular_count = len(ctx.current_dependency_graph.circular_deps)
        else:
            edge_count = 0
            hotspots = []
            circular_count = 0
        
        return {
            'current_commit': ctx.current_commit,
            'repository_age_days': ctx.repository_age_days,
            'total_commits_analyzed': ctx.total_commits_analyzed,
            'symbols_tracked': len(ctx.symbol_timelines),
            'dependencies': edge_count,
            'breaking_changes': len(ctx.recent_breaking_changes),
            'high_risk_symbols': ctx.high_risk_symbols,
            'hotspots': hotspots,
            'circular_dependencies': circular_count,
            'architectural_insights': [
                {
                    'title': i.title,
                    'description': i.description,
                    'category': i.category,
                    'confidence': i.confidence
                }
                for i in ctx.architectural_insights[:10]
            ],
            'pattern_insights': [
                {
                    'title': i.title,
                    'description': i.description,
                    'category': i.category,
                    'confidence': i.confidence
                }
                for i in ctx.pattern_insights[:10]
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
                ],
                'pattern_insights': [
                    i.to_dict() for i in self._current_context.pattern_insights
                ],
                'predicted_impacts': self._current_context.predicted_impacts,
                'commit_order': self._commit_order,
                'last_analysis_commit': self._last_analysis_commit
            }
            
            # Save dependency graph separately if available
            if hasattr(self, '_nx_dependency_graph') and self._nx_dependency_graph:
                context_dict['dependency_graph'] = self._nx_dependency_graph.to_dict()
            
            await self.store.save_temporal_context(repo_id, context_dict)
            print(f"[TemporalSCIP] Saved analysis state to storage", file=sys.stderr)
            
        except Exception as e:
            print(f"[TemporalSCIP] Failed to save analysis state: {e}", file=sys.stderr)

    async def _load_analysis_state(self):
        """Load analysis state from storage."""
        if not self.store:
            return
        
        try:
            repo_id = self._compute_repo_id()
            context_dict = await self.store.get_temporal_context(repo_id)
            
            if not context_dict:
                print(f"[TemporalSCIP] No saved analysis state found", file=sys.stderr)
                return
            
            print(f"[TemporalSCIP] Loading saved analysis state...", file=sys.stderr)
            
            # Restore commit order and last analysis commit
            self._commit_order = context_dict.get('commit_order', [])
            self._last_analysis_commit = context_dict.get('last_analysis_commit')
            
            # Restore dependency graph
            if 'dependency_graph' in context_dict:
                from services.graph import create_dependency_graph
                self._nx_dependency_graph = create_dependency_graph(
                    from_dict=context_dict['dependency_graph']
                )
            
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
            
            # Create lightweight graph for context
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
                  f"{len(breaking_changes)} breaking changes", file=sys.stderr)
            
        except Exception as e:
            print(f"[TemporalSCIP] Failed to load analysis state: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc()

    # ============== Helper Methods ==============
    
    def _create_indexed_commit(
        self,
        commit_hash: str,
        index: Dict[str, Any]
    ) -> IndexedCommit:
        """Create an IndexedCommit from a SCIP index."""
        try:
            commit = self.git_service.repo.commit(commit_hash)
            timestamp = commit.committed_datetime
            message = commit.message.strip()
            author = commit.author.name
        except Exception:
            timestamp = datetime.now(timezone.utc)
            message = ""
            author = "unknown"
        
        return IndexedCommit(
            commit_hash=commit_hash,
            timestamp=timestamp,
            message=message,
            author=author,
            index=index,
            symbols={},
            dependencies=[]
        )
    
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
    
    def _calculate_stability_score(self, timeline: SymbolTimeline) -> float:
        """Calculate stability score based on change history."""
        if timeline.total_modifications <= 1:
            return 1.0
        
        score = 1.0
        
        # Penalize for frequent changes
        if timeline.total_modifications > 10:
            score -= 0.3
        elif timeline.total_modifications > 5:
            score -= 0.2
        elif timeline.total_modifications > 2:
            score -= 0.1
        
        # Penalize for breaking changes
        breaking_count = sum(
            1 for c in timeline.changes
            if c.change_type in (ChangeType.SIGNATURE_CHANGED, ChangeType.DELETED)
        )
        score -= breaking_count * 0.15
        
        # Penalize for recent changes
        if timeline.changes:
            last_change = timeline.changes[-1]
            try:
                days_since = (datetime.now(timezone.utc) - last_change.timestamp.replace(tzinfo=timezone.utc)).days
                if days_since < 7:
                    score -= 0.1
                elif days_since < 30:
                    score -= 0.05
            except Exception:
                pass
        
        return max(0.1, min(1.0, score))
    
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
        """Extract display name from symbol ID."""
        # Ensure symbol_id is a string
        if not isinstance(symbol_id, str):
            symbol_id = str(symbol_id) if symbol_id else ''
        
        try:
            parts = symbol_id.split('/')
            if parts:
                name = parts[-1].strip('`').rstrip('().')
                # Handle method notation
                if '#' in name:
                    name = name.split('#')[-1].strip('`').rstrip('().')
                return name
        except AttributeError:
            pass
        
        return str(symbol_id) if symbol_id else ''
    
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
    
    def _calculate_analysis_stats(self, deltas: List[SemanticDelta]) -> Dict[str, int]:
        """Calculate statistics from deltas."""
        stats = {
            'created': 0,
            'deleted': 0,
            'modified': 0,
            'dep_changes': 0
        }
        
        for delta in deltas:
            stats['created'] += len(delta.symbols_added)
            stats['deleted'] += len(delta.symbols_removed)
            stats['modified'] += len(delta.symbols_modified)
            stats['dep_changes'] += len(delta.dependencies_added) + len(delta.dependencies_removed)
        
        return stats
    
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
