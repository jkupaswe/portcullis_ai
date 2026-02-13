"""
Worktree-based parallel indexer for SCIP.

Uses git worktrees to enable true parallel indexing of multiple commits
without checkout conflicts in the main repository.
"""
import os
import sys
import time
import asyncio
import hashlib
import traceback
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any, Tuple, Callable, Set
from dataclasses import dataclass, field
from pathlib import Path

from .cancellation import AnalysisCancelled
from .worktree_manager import WorktreeManager, WorktreeError
from .incremental_indexer import IncrementalIndexer, IncrementalIndexPlan, build_scip_files_args
from telemetry import telemetry

# Import source resolver for name resolution
try:
    from .source_resolver import DocumentSourceResolver, enrich_index_with_resolved_names
    HAS_SOURCE_RESOLVER = True
except ImportError:
    HAS_SOURCE_RESOLVER = False
    DocumentSourceResolver = None
    enrich_index_with_resolved_names = None


@dataclass
class WorktreeIndexTask:
    """Task for indexing a commit in a worktree."""
    commit_hash: str
    order: int
    languages: Optional[List[str]] = None
    priority: int = 0  # Higher = more important
    # NEW: Incremental indexing fields
    parent_commit: Optional[str] = None
    parent_index: Optional[Dict[str, Any]] = None
    incremental_plan: Optional[IncrementalIndexPlan] = None


@dataclass
class WorktreeIndexResult:
    """Result of indexing a commit in a worktree."""
    commit_hash: str
    order: int
    success: bool
    index: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    duration_seconds: float = 0.0
    worktree_path: Optional[str] = None
    # NEW: Incremental indexing stats
    files_indexed: int = 0
    files_reused: int = 0
    was_incremental: bool = False


class WorktreeIndexer:
    """
    Parallel indexer using git worktrees.
    
    This enables true parallel SCIP indexing by:
    1. Creating isolated worktrees for each commit
    2. Running SCIP indexers concurrently in separate worktrees
    3. Aggregating results back into the main service
    
    NEW: Incremental indexing support:
    - Detects changed files between commits using git diff
    - Runs SCIP indexers on only changed files (--files flag)
    - Merges changed documents into previous commit's index
    - Dramatically reduces indexing time for sequential commits
    
    Benefits:
    - No checkout conflicts between parallel jobs
    - Each indexer sees a clean, consistent state
    - Main working directory is never modified
    - Can leverage multiple CPU cores effectively
    - Incremental mode: 10-100x faster for typical commit sequences
    """
    
    # Configuration
    DEFAULT_MAX_WORKERS = 4
    DEFAULT_TIMEOUT_SECONDS = 1800  # 30 minutes per commit
    BATCH_SIZE = 10
    
    # Incremental indexing thresholds
    MAX_FILES_FOR_INCREMENTAL = 100  # Fall back to full index if too many files changed
    MIN_REUSE_RATIO = 0.5  # Only use incremental if we can reuse >50% of documents
    
    def __init__(
        self,
        repo_path: str,
        max_workers: int = None,
        timeout_seconds: int = None,
        worktree_base_dir: Optional[str] = None,
        store: Optional[Any] = None,  # ADD: Store reference
        repo_id: Optional[str] = None  # ADD: Main repo ID
    ):
        """
        Initialize the worktree indexer.
        
        Args:
            repo_path: Path to the main git repository
            max_workers: Maximum concurrent indexing jobs
            timeout_seconds: Timeout per indexing job
            worktree_base_dir: Base directory for worktrees (default: temp)
            store: SCIPStore for persistent caching (enables cross-session incremental)
            repo_id: Main repository ID for store lookups
        """
        self.repo_path = os.path.abspath(repo_path)
        self.max_workers = max_workers or self.DEFAULT_MAX_WORKERS
        self.timeout_seconds = timeout_seconds or self.DEFAULT_TIMEOUT_SECONDS
        
        # NEW: Store reference for persistent caching
        self._store = store
        self._repo_id = repo_id
        
        # Initialize worktree manager
        self._worktree_manager = WorktreeManager(
            repo_path=self.repo_path,
            max_worktrees=self.max_workers,
            base_dir=worktree_base_dir
        )
        
        # Initialize incremental indexer
        self._incremental_indexer = IncrementalIndexer(self.repo_path)
        
        # Track indexing state
        self._active_tasks: Dict[str, asyncio.Task] = {}
        self._results: Dict[str, WorktreeIndexResult] = {}
        
        # Cache for parent indices (used for incremental indexing)
        self._index_cache: Dict[str, Dict[str, Any]] = {}

        # TypeScript worktree tier tracking (reset per analysis run)
        # Outcome-based tiers:
        #   scip_full    — SCIP succeeded AND node_modules was available
        #   scip_partial — SCIP succeeded WITHOUT node_modules (internal only)
        #   tree_sitter  — SCIP failed/empty, tree-sitter fallback used
        #   skip         — no TypeScript files
        self._ts_tier_counts: Dict[str, int] = {
            "scip_full": 0, "scip_partial": 0, "tree_sitter": 0, "skip": 0
        }
        
        print(f"[WorktreeIndexer] Initialized with {self.max_workers} workers", file=sys.stderr)
        print(f"[WorktreeIndexer] Repo path: {self.repo_path}", file=sys.stderr)
        print(f"[WorktreeIndexer] Store configured: {store is not None}", file=sys.stderr)
        print(f"[WorktreeIndexer] Repo ID: {repo_id}", file=sys.stderr)
        print(f"[WorktreeIndexer] Incremental indexing: ENABLED", file=sys.stderr)
    
    # ============== TypeScript Worktree Preparation ==============

    async def _prepare_typescript_worktree(
        self,
        worktree_path: str,
        repo_root: str,
        commit_hash: str,
    ) -> str:
        """
        Prepare a worktree for TypeScript SCIP indexing by resolving node_modules.

        Returns the preparation-layer result: "symlink", "no_symlink", or "skip".
        These describe what happened to node_modules, NOT what the extractor produced.
        The actual outcome tier (scip_full/scip_partial/tree_sitter) is determined
        after indexing by _determine_actual_tier().

        Strategy:
        1. No TypeScript files in worktree → "skip"
        2. No HEAD node_modules → "no_symlink"
        3. Lockfile hash matches HEAD → symlink → "symlink"
        4. Lockfile hash differs → "no_symlink"
        """
        # Step 1: Check for TypeScript files in worktree
        ts_extensions = (".ts", ".tsx", ".mts", ".cts")
        has_ts_files = False
        for root, dirs, files in os.walk(worktree_path):
            dirs[:] = [d for d in dirs if d not in {"node_modules", "dist", ".git", "build"}]
            if any(f.endswith(ts_extensions) for f in files):
                has_ts_files = True
                break

        if not has_ts_files:
            return "skip"

        head_node_modules = os.path.join(repo_root, "node_modules")
        worktree_node_modules = os.path.join(worktree_path, "node_modules")

        # Step 2: Check HEAD node_modules exists
        if not os.path.isdir(head_node_modules):
            print(f"[TSWorktree] {commit_hash[:8]}: No HEAD node_modules",
                  file=sys.stderr)
            return "no_symlink"

        # Step 3: Compare lockfile hashes
        lockfile_names = ["package-lock.json", "yarn.lock", "pnpm-lock.yaml"]
        lockfile_match = self._check_lockfile_match(
            repo_root, worktree_path, lockfile_names, commit_hash
        )

        if lockfile_match:
            try:
                os.symlink(head_node_modules, worktree_node_modules)
                print(f"[TSWorktree] {commit_hash[:8]}: Symlinked HEAD node_modules",
                      file=sys.stderr)
                return "symlink"
            except OSError as e:
                print(f"[TSWorktree] {commit_hash[:8]}: Symlink failed ({e})",
                      file=sys.stderr)
                return "no_symlink"

        # Step 4: Lockfile differs
        print(f"[TSWorktree] {commit_hash[:8]}: Lockfile drift detected",
              file=sys.stderr)
        return "no_symlink"

    def _determine_actual_tier(
        self, prep_tier: str, index_result: Optional[Dict[str, Any]]
    ) -> Tuple[str, int]:
        """
        Determine actual indexing tier based on extractor outcome.

        Args:
            prep_tier: what _prepare_typescript_worktree returned
                       ("symlink", "no_symlink", "skip")
            index_result: the merged index data returned by the extractor

        Returns:
            (tier, ts_doc_count) where tier is one of:
              "scip_full"    — SCIP succeeded with node_modules
              "scip_partial" — SCIP succeeded without node_modules
              "tree_sitter"  — SCIP produced nothing useful for TS
              "skip"         — no TS files
        """
        if prep_tier == "skip":
            return "skip", 0

        # Count TypeScript documents with real content (occurrences)
        ts_doc_count = 0
        if index_result:
            for doc in index_result.get("documents", []):
                rel_path = doc.get("relative_path", "")
                if any(rel_path.endswith(ext) for ext in (".ts", ".tsx", ".mts", ".cts")):
                    if doc.get("occurrences"):
                        ts_doc_count += 1

        if ts_doc_count == 0:
            return "tree_sitter", 0

        # SCIP produced real TS documents — was it with or without node_modules?
        if prep_tier == "symlink":
            return "scip_full", ts_doc_count
        else:
            return "scip_partial", ts_doc_count

    def _check_lockfile_match(
        self,
        repo_root: str,
        worktree_path: str,
        lockfile_names: list,
        commit_hash: str
    ) -> bool:
        """
        Compare lockfile hashes between HEAD and worktree.

        Returns True if lockfiles match (safe to symlink) or if no lockfile
        exists in either location (best-effort symlink).
        """
        for lockfile_name in lockfile_names:
            head_lock = os.path.join(repo_root, lockfile_name)
            worktree_lock = os.path.join(worktree_path, lockfile_name)

            if os.path.exists(head_lock) and os.path.exists(worktree_lock):
                if self._lockfile_hashes_match(head_lock, worktree_lock):
                    return True
                else:
                    print(f"[TSWorktree] {commit_hash[:8]}: {lockfile_name} "
                          f"differs from HEAD", file=sys.stderr)
                    return False
            elif os.path.exists(head_lock) and not os.path.exists(worktree_lock):
                # Lockfile added after this commit — deps may differ entirely
                print(f"[TSWorktree] {commit_hash[:8]}: No {lockfile_name} "
                      f"at this commit", file=sys.stderr)
                return False

        # No lockfile found anywhere — symlink is best guess
        return True

    @staticmethod
    def _lockfile_hashes_match(path_a: str, path_b: str) -> bool:
        """Compare two lockfiles by SHA-256 hash."""
        def _hash_file(path: str) -> str:
            h = hashlib.sha256()
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(8192), b""):
                    h.update(chunk)
            return h.hexdigest()
        try:
            return _hash_file(path_a) == _hash_file(path_b)
        except (OSError, IOError):
            return False

    # ============== Parallel Indexing ==============

    async def index_commits_parallel(
        self,
        commits: List[str],
        languages: Optional[List[str]] = None,
        extractor_factory: Optional[callable] = None,
        existing_indices: Optional[Dict[str, Dict[str, Any]]] = None,
        progress_callback: Optional[Callable[[float, str], None]] = None,  # NEW PARAMETER
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
        """
        Index multiple commits in parallel using worktrees.
        
        UPDATED: No longer serializes based on commit dependencies.
        Each indexer finds its own parent from the persistent store (looks back 10 commits).
        With N workers, worst case is finding parent at position N-1, well within the window.
        
        Args:
            commits: List of commit hashes to index (oldest first)
            languages: Languages to index (None = auto-detect)
            extractor_factory: Factory function to create extractors
            existing_indices: Pre-loaded indices for commits (for incremental base)
            progress_callback: Optional callback for progress updates (progress: 0.0-1.0, message: str)
        
        Returns:
            Tuple of (indexed_data, errors)
        """
        def report_progress(progress: float, message: str):
            """Report indexing progress."""
            if cancel_check and cancel_check():
                raise AnalysisCancelled("Temporal analysis cancelled")
            print(f"[WorktreeIndexer] {message}", file=sys.stderr)
            if progress_callback:
                try:
                    progress_callback(progress, message)
                except Exception as e:
                    print(f"[WorktreeIndexer] Progress callback error: {e}", file=sys.stderr)
        
        # Reset TypeScript tier tracking for this run
        self._ts_tier_counts = {
            "scip_full": 0, "scip_partial": 0, "tree_sitter": 0, "skip": 0
        }

        report_progress(0.0, f"Starting PARALLEL indexing of {len(commits)} commits")
        print(f"[WorktreeIndexer] Max workers: {self.max_workers}", file=sys.stderr)
        print(f"[WorktreeIndexer] Languages: {languages or 'auto-detect'}", file=sys.stderr)
        print(f"[WorktreeIndexer] Mode: INDEPENDENT (each finds own parent from store)", file=sys.stderr)
        
        indexed_data: Dict[str, Dict[str, Any]] = {}
        errors: List[str] = []
        
        # Pre-populate cache with existing indices
        if existing_indices:
            self._index_cache.update(existing_indices)
            print(f"[WorktreeIndexer] Pre-loaded {len(existing_indices)} existing indices", file=sys.stderr)
        
        # Create simple tasks - NO dependency tracking needed
        # Each extractor will find its own parent from the persistent store (looks back 10 commits)
        tasks = [
            WorktreeIndexTask(
                commit_hash=commit,
                order=i,
                languages=languages,
                priority=len(commits) - i
            )
            for i, commit in enumerate(commits)
        ]
        
        # Track completed count for progress reporting
        completed_count = 0
        total_tasks = len(tasks)
        completed_lock = asyncio.Lock()
        
        # Process ALL tasks in parallel with semaphore for resource control
        semaphore = asyncio.Semaphore(self.max_workers)
        
        async def index_with_semaphore(task: WorktreeIndexTask) -> WorktreeIndexResult:
            nonlocal completed_count

            if cancel_check and cancel_check():
                raise AnalysisCancelled("Temporal analysis cancelled")

            async with semaphore:
                if cancel_check and cancel_check():
                    raise AnalysisCancelled("Temporal analysis cancelled")
                result = await self._index_single_commit(task, extractor_factory)
                
                # Cache successful results (for future runs, not for other tasks in this batch)
                if result.success and result.index:
                    self._index_cache[task.commit_hash] = result.index
                
                # Update progress
                async with completed_lock:
                    completed_count += 1
                    progress = completed_count / total_tasks
                    status = "✓" if result.success else "✗"
                    report_progress(
                        progress, 
                        f"[{completed_count}/{total_tasks}] {status} {task.commit_hash[:8]}"
                    )
                
                return result
        
        # Launch ALL tasks concurrently - semaphore limits actual parallelism
        report_progress(0.0, f"Launching {len(tasks)} tasks (max {self.max_workers} concurrent)")
        
        async_tasks = [
            asyncio.wait_for(
                index_with_semaphore(task),
                timeout=self.timeout_seconds + 30
            )
            for task in tasks
        ]
        
        results = await asyncio.gather(*async_tasks, return_exceptions=True)

        for result in results:
            if isinstance(result, AnalysisCancelled):
                raise result
        
        # Process all results
        for task, result in zip(tasks, results):
            self._process_result(task, result, indexed_data, errors)
        
        # Stats
        report_progress(1.0, f"Parallel indexing complete: {len(indexed_data)}/{len(tasks)} successful")
        print(f"[WorktreeIndexer]   - Errors: {len(errors)}", file=sys.stderr)

        # TypeScript worktree tier summary (outcome-based)
        tc = self._ts_tier_counts
        total_ts = tc["scip_full"] + tc["scip_partial"] + tc["tree_sitter"] + tc["skip"]
        if total_ts > 0:
            print(f"[TSWorktree] Summary: {total_ts} commits — "
                  f"{tc['scip_full']} scip_full, "
                  f"{tc['scip_partial']} scip_partial, "
                  f"{tc['tree_sitter']} tree-sitter, "
                  f"{tc['skip']} skip (no TS)",
                  file=sys.stderr)

        return indexed_data, errors
    
    def _process_result(
        self,
        task: WorktreeIndexTask,
        result: Any,
        indexed_data: Dict[str, Dict[str, Any]],
        errors: List[str]
    ):
        """Process a single indexing result."""
        commit_hash = task.commit_hash
        
        if isinstance(result, asyncio.TimeoutError):
            error_msg = f"Timeout indexing {commit_hash[:8]} after {self.timeout_seconds}s"
            errors.append(error_msg)
            print(f"[WorktreeIndexer] ✗ {error_msg}", file=sys.stderr)
            
        elif isinstance(result, Exception):
            error_msg = f"Exception indexing {commit_hash[:8]}: {str(result)[:200]}"
            errors.append(error_msg)
            print(f"[WorktreeIndexer] ✗ {error_msg}", file=sys.stderr)
            
        elif isinstance(result, WorktreeIndexResult):
            self._results[commit_hash] = result
            
            if result.success and result.index:
                indexed_data[commit_hash] = result.index
                
                inc_status = "incremental" if result.was_incremental else "full"
                files_info = f"{result.files_indexed} indexed, {result.files_reused} reused" if result.was_incremental else ""
                
                print(f"[WorktreeIndexer] ✓ Indexed {commit_hash[:8]} ({inc_status}) "
                      f"in {result.duration_seconds:.1f}s {files_info}", file=sys.stderr)
            elif result.error:
                errors.append(result.error)
                print(f"[WorktreeIndexer] ✗ Failed {commit_hash[:8]}: {result.error[:100]}", file=sys.stderr)
        else:
            error_msg = f"Unknown result type for {commit_hash[:8]}: {type(result)}"
            errors.append(error_msg)
            print(f"[WorktreeIndexer] ✗ {error_msg}", file=sys.stderr)
    
    async def _build_incremental_tasks(
        self,
        commits: List[str],
        languages: Optional[List[str]]
    ) -> List[WorktreeIndexTask]:
        """
        Build indexing tasks with incremental plans where possible.
        
        For sequential commits, creates tasks that will use incremental
        indexing based on the previous commit's index.
        """
        tasks = []
        
        for i, commit in enumerate(commits):
            task = WorktreeIndexTask(
                commit_hash=commit,
                order=i,
                languages=languages,
                priority=len(commits) - i
            )
            
            # Check if we can do incremental indexing
            if i > 0:
                parent_commit = commits[i - 1]
                
                # Check if parent is already indexed
                if parent_commit in self._index_cache:
                    # Get incremental plan
                    plan = await self._incremental_indexer.get_changed_files(
                        parent_commit, commit
                    )
                    
                    # Decide if incremental is worth it
                    if self._should_use_incremental(plan, self._index_cache[parent_commit]):
                        task.parent_commit = parent_commit
                        task.parent_index = self._index_cache[parent_commit]
                        task.incremental_plan = plan
                        
                        print(f"[WorktreeIndexer] {commit[:8]}: incremental from {parent_commit[:8]} "
                              f"({len(plan.files_to_index)} files to index)", file=sys.stderr)
                    else:
                        print(f"[WorktreeIndexer] {commit[:8]}: full index (too many changes)", file=sys.stderr)
                else:
                    # Parent will be indexed first, mark as dependent
                    task.parent_commit = parent_commit
                    print(f"[WorktreeIndexer] {commit[:8]}: waiting for {parent_commit[:8]}", file=sys.stderr)
            else:
                print(f"[WorktreeIndexer] {commit[:8]}: full index (first commit)", file=sys.stderr)
            
            tasks.append(task)
        
        return tasks
    
    def _should_use_incremental(
        self,
        plan: IncrementalIndexPlan,
        parent_index: Dict[str, Any]
    ) -> bool:
        """Decide if incremental indexing is worthwhile."""
        if not plan.has_changes:
            # No changes detected - might be a git diff failure
            return False
        
        # Too many files changed - full index might be faster
        if len(plan.files_to_index) > self.MAX_FILES_FOR_INCREMENTAL:
            return False
        
        # Check reuse ratio
        parent_doc_count = len(parent_index.get("documents", []))
        if parent_doc_count == 0:
            return False
        
        docs_to_keep = parent_doc_count - len(plan.files_to_remove) - len(plan.files_to_index)
        reuse_ratio = docs_to_keep / parent_doc_count
        
        return reuse_ratio >= self.MIN_REUSE_RATIO
    
    async def _index_single_commit(
        self,
        task: WorktreeIndexTask,
        extractor_factory: Optional[callable]
    ) -> WorktreeIndexResult:
        """
        Index a single commit using a worktree.
        
        The extractor itself handles incremental indexing by finding
        parent indices in the persistent store.
        """
        start_time = time.time()
        commit_hash = task.commit_hash
        worktree_path = None
        
        try:
            # Create worktree for this commit
            async with self._worktree_manager.checkout(commit_hash) as wt_path:
                worktree_path = wt_path

                # Prepare TypeScript node_modules resolution
                prep_tier = await self._prepare_typescript_worktree(
                    worktree_path=wt_path,
                    repo_root=self.repo_path,
                    commit_hash=commit_hash
                )

                print(f"[WorktreeIndexer] Indexing {commit_hash[:8]} in worktree: {wt_path}",
                      file=sys.stderr)

                # Run indexer - it will find its own parent from store
                index_data = await asyncio.wait_for(
                    self._run_indexer_in_worktree(
                        worktree_path=wt_path,
                        commit_hash=commit_hash,
                        languages=task.languages,
                        extractor_factory=extractor_factory
                    ),
                    timeout=self.timeout_seconds
                )

                # Determine actual TypeScript tier from extractor outcome
                actual_tier, ts_doc_count = self._determine_actual_tier(
                    prep_tier, index_data
                )
                self._ts_tier_counts[actual_tier] += 1
                if actual_tier != "skip":
                    print(f"[TSWorktree] {commit_hash[:8]}: {actual_tier} "
                          f"({ts_doc_count} TS docs)", file=sys.stderr)

                duration = time.time() - start_time
                duration_ms = duration * 1000

                if index_data and index_data.get('documents'):
                    doc_count = len(index_data.get('documents', []))
                    is_incremental = index_data.get('metadata', {}).get('incremental', False)
                    indexing_type = "incremental" if is_incremental else "full"

                    print(f"[WorktreeIndexer] ✓ Indexed {commit_hash[:8]} "
                          f"({doc_count} docs) in {duration:.1f}s", file=sys.stderr)

                    # Track successful indexing telemetry
                    telemetry.commit_indexed(
                        indexing_type=indexing_type,
                        duration_ms=duration_ms,
                        files_indexed=doc_count,
                        success=True,
                        commit_hash_prefix=commit_hash[:8]
                    )

                    return WorktreeIndexResult(
                        commit_hash=commit_hash,
                        order=task.order,
                        success=True,
                        index=index_data,
                        duration_seconds=duration,
                        worktree_path=wt_path
                    )
                else:
                    # Track failed indexing (empty result)
                    telemetry.commit_indexed(
                        indexing_type="full",
                        duration_ms=duration_ms,
                        success=False,
                        commit_hash_prefix=commit_hash[:8],
                        error_type="empty_index"
                    )

                    return WorktreeIndexResult(
                        commit_hash=commit_hash,
                        order=task.order,
                        success=False,
                        error=f"Empty index for {commit_hash[:8]}",
                        duration_seconds=duration,
                        worktree_path=wt_path
                    )
                    
        except asyncio.TimeoutError:
            duration = time.time() - start_time
            telemetry.commit_indexed(
                indexing_type="full",
                duration_ms=duration * 1000,
                success=False,
                commit_hash_prefix=commit_hash[:8],
                error_type="timeout"
            )
            return WorktreeIndexResult(
                commit_hash=commit_hash,
                order=task.order,
                success=False,
                error=f"Timeout after {self.timeout_seconds}s",
                duration_seconds=duration,
                worktree_path=worktree_path
            )

        except WorktreeError as e:
            duration = time.time() - start_time
            telemetry.commit_indexed(
                indexing_type="full",
                duration_ms=duration * 1000,
                success=False,
                commit_hash_prefix=commit_hash[:8],
                error_type="worktree_error"
            )
            return WorktreeIndexResult(
                commit_hash=commit_hash,
                order=task.order,
                success=False,
                error=f"Worktree error: {str(e)[:200]}",
                duration_seconds=duration,
                worktree_path=worktree_path
            )

        except Exception as e:
            duration = time.time() - start_time
            traceback.print_exc()
            telemetry.commit_indexed(
                indexing_type="full",
                duration_ms=duration * 1000,
                success=False,
                commit_hash_prefix=commit_hash[:8],
                error_type=type(e).__name__
            )
            return WorktreeIndexResult(
                commit_hash=commit_hash,
                order=task.order,
                success=False,
                error=f"Exception: {str(e)[:200]}",
                duration_seconds=duration,
                worktree_path=worktree_path
            )
    
    async def _run_incremental_indexer(
        self,
        worktree_path: str,
        commit_hash: str,
        languages: Optional[List[str]],
        extractor_factory: Optional[callable],
        parent_index: Dict[str, Any],
        plan: IncrementalIndexPlan
    ) -> Optional[Dict[str, Any]]:
        """
        Run incremental SCIP indexing on only changed files.
        
        This is the core optimization:
        1. Only index files that changed (plan.files_to_index)
        2. Merge results with parent index
        3. Remove deleted/renamed files
        
        Args:
            worktree_path: Path to worktree at target commit
            commit_hash: Target commit hash
            languages: Languages to index
            extractor_factory: Factory for extractors
            parent_index: Full index from parent commit
            plan: Incremental plan with changed files
            
        Returns:
            Merged full index for target commit
        """
        if not plan.files_to_index:
            # No files to index - just update metadata and return parent
            print(f"[WorktreeIndexer] No files changed, copying parent index", file=sys.stderr)
            return self._incremental_indexer.merge_indices(
                parent_index,
                [],
                plan.files_to_remove,
                commit_hash
            )
        
        # Detect languages if not specified
        if not languages:
            languages = self._detect_languages(worktree_path)
        
        # Get extractors
        if extractor_factory:
            extractors = extractor_factory(worktree_path)
        else:
            extractors = self._get_default_extractors(worktree_path)
        
        # Index only the changed files
        incremental_documents = []
        
        for lang in languages:
            if lang not in extractors:
                continue
            
            extractor = extractors[lang]
            
            # Filter files for this language
            lang_exts = self._incremental_indexer.LANGUAGE_EXTENSIONS.get(lang, set())
            lang_files = [f for f in plan.files_to_index if Path(f).suffix.lower() in lang_exts]
            
            if not lang_files:
                continue
            
            try:
                print(f"[WorktreeIndexer] Running {lang} indexer on {len(lang_files)} files", 
                      file=sys.stderr)
                
                # Use --files flag for targeted indexing
                index = await self._run_indexer_with_files(
                    extractor, 
                    worktree_path, 
                    commit_hash, 
                    lang_files
                )
                
                if index:
                    # Convert documents to dict format
                    if hasattr(index, 'documents'):
                        for doc in index.documents:
                            doc_dict = self._document_to_dict(doc)
                            incremental_documents.append(doc_dict)
                    elif isinstance(index, dict):
                        for doc in index.get("documents", []):
                            incremental_documents.append(doc)
                            
            except Exception as e:
                print(f"[WorktreeIndexer] Error in incremental {lang} indexing: {e}", file=sys.stderr)
                traceback.print_exc()
        
        if not incremental_documents:
            print(f"[WorktreeIndexer] No documents from incremental indexing", file=sys.stderr)
            # Fall back to copying parent with removals only
            return self._incremental_indexer.merge_indices(
                parent_index,
                [],
                plan.files_to_remove,
                commit_hash
            )
        
        # Merge with parent index
        merged_index = self._incremental_indexer.merge_indices(
            parent_index,
            incremental_documents,
            plan.files_to_remove,
            commit_hash
        )
        
        # Resolve local symbols if available
        if HAS_SOURCE_RESOLVER:
            print(f"[WorktreeIndexer] Resolving local symbol names...", file=sys.stderr)
            merged_index = enrich_index_with_resolved_names(
                merged_index,
                worktree_path,
                commit_hash
            )
        
        return merged_index
    
    async def _run_indexer_with_files(
        self,
        extractor,
        worktree_path: str,
        commit_hash: str,
        files: List[str]
    ) -> Optional[Any]:
        """
        Run a SCIP extractor on specific files only.
        
        This uses the extractor's ability to index specific files,
        either through --files flag or by indexing files individually.
        """
        # Check if extractor supports file-specific indexing
        if hasattr(extractor, 'index_files'):
            # Direct file list support
            return await extractor.index_files(files, commit_hash)
        
        elif hasattr(extractor, 'index_repository_with_files'):
            # Alternative method name
            return await extractor.index_repository_with_files(commit_hash, files)
        
        else:
            # Fall back to indexing files individually
            from models.scip_schemas import Index, Metadata, Document
            
            documents = []
            for file_path in files:
                try:
                    doc = await extractor.index_file(file_path, commit_hash=commit_hash)
                    if doc:
                        documents.append(doc)
                except Exception as e:
                    print(f"[WorktreeIndexer] Error indexing {file_path}: {e}", file=sys.stderr)
            
            if documents:
                # Create a minimal Index object
                return Index(
                    metadata=Metadata(
                        version=1,
                        tool_info={"name": "incremental", "version": "1.0"},
                        project_root=worktree_path
                    ),
                    documents=documents,
                    commit_hash=commit_hash
                )
            
            return None
    
    async def _run_indexer_in_worktree(
        self,
        worktree_path: str,
        commit_hash: str,
        languages: Optional[List[str]],
        extractor_factory: Optional[callable]
    ) -> Optional[Dict[str, Any]]:
        """
        Run SCIP indexer(s) in a worktree directory.

        Args:
            worktree_path: Path to the worktree (already at correct commit)
            commit_hash: The commit hash (for metadata)
            languages: Languages to index
            extractor_factory: Factory to create extractors

        Returns:
            Combined index data from all languages, with resolved symbol names
        """
        commit_start_time = time.time()
        commit_hash_prefix = commit_hash[:8]

        # Detect languages if not specified
        if not languages:
            languages = self._detect_languages(worktree_path)
            print(f"[WorktreeIndexer] Auto-detected languages: {languages}", file=sys.stderr)

        if not languages:
            print(f"[WorktreeIndexer] No supported languages found in {worktree_path}",
                  file=sys.stderr)
            return None

        # Track indexing start with detected languages
        telemetry.commit_indexing_started(
            commit_hash_prefix=commit_hash_prefix,
            languages_detected=languages,
            is_incremental=False
        )

        # Combined index
        combined_index = {
            "metadata": {
                "commit_hash": commit_hash,
                "indexed_at": datetime.now(timezone.utc).isoformat(),
                "worktree_path": worktree_path,
                "languages": languages,
                "incremental": False
            },
            "documents": [],
            "external_symbols": []
        }

        # Get extractors for the worktree
        if extractor_factory:
            extractors = extractor_factory(worktree_path)
        else:
            extractors = self._get_default_extractors(worktree_path)

        # Track files indexed per language
        files_by_language: Dict[str, int] = {}
        languages_indexed: List[str] = []

        # Track which extractors we've already run (to avoid running same extractor twice)
        # This is important because TypeScript extractor handles both .ts and .js files
        processed_extractors: Set[int] = set()

        # Run each language's indexer
        for lang in languages:
            if lang not in extractors:
                print(f"[WorktreeIndexer] No extractor for {lang}", file=sys.stderr)
                continue

            extractor = extractors[lang]
            extractor_id = id(extractor)  # Use object id to detect same instance

            # Skip if we've already run this extractor (e.g., TypeScript handles both TS and JS)
            if extractor_id in processed_extractors:
                print(f"[WorktreeIndexer] Skipping {lang} - already processed by shared extractor", file=sys.stderr)
                # Still track in telemetry but with 0 additional files/symbols
                telemetry.language_indexing_completed(
                    language=lang,
                    commit_hash_prefix=commit_hash_prefix,
                    duration_ms=0,
                    files_indexed=0,
                    symbols_indexed=0,
                    indexer_type="scip",
                    success=True
                )
                continue

            processed_extractors.add(extractor_id)
            lang_start_time = time.time()
            docs_before = len(combined_index["documents"])

            try:
                print(f"[WorktreeIndexer] Running {lang} indexer in {worktree_path}",
                      file=sys.stderr)

                # Index the repository
                index = await extractor.index_repository(commit_hash)

                # Determine indexer type AFTER indexing (fallback may have been used)
                indexer_type = "scip"
                if hasattr(extractor, '_using_fallback') and extractor._using_fallback:
                    indexer_type = "tree-sitter"
                elif hasattr(extractor, 'is_available') and not extractor.is_available():
                    indexer_type = "tree-sitter"

                # Convert to dict if needed and count symbols
                total_symbols = 0
                if hasattr(index, 'documents'):
                    # It's an Index object
                    for doc in index.documents:
                        doc_dict = self._document_to_dict(doc)
                        combined_index["documents"].append(doc_dict)
                        # Count symbols (occurrences that are definitions)
                        total_symbols += len([o for o in doc_dict.get("occurrences", [])
                                            if o.get("symbol_roles", 0) & 1])  # 1 = Definition role
                elif isinstance(index, dict):
                    # Already a dict
                    for doc in index.get("documents", []):
                        combined_index["documents"].append(doc)
                        total_symbols += len([o for o in doc.get("occurrences", [])
                                            if o.get("symbol_roles", 0) & 1])

                # Track files indexed for this language
                docs_after = len(combined_index["documents"])
                lang_files = docs_after - docs_before
                files_by_language[lang] = lang_files
                languages_indexed.append(lang)

                lang_duration_ms = (time.time() - lang_start_time) * 1000

                # Track per-language indexing completion with symbol count
                telemetry.language_indexing_completed(
                    language=lang,
                    commit_hash_prefix=commit_hash_prefix,
                    duration_ms=lang_duration_ms,
                    files_indexed=lang_files,
                    symbols_indexed=total_symbols,
                    indexer_type=indexer_type,
                    success=True
                )

                print(f"[WorktreeIndexer] {lang} indexed: {lang_files} files, {total_symbols} symbols",
                      file=sys.stderr)

            except Exception as e:
                lang_duration_ms = (time.time() - lang_start_time) * 1000
                print(f"[WorktreeIndexer] Error indexing {lang}: {e}", file=sys.stderr)
                traceback.print_exc()

                # Track per-language indexing failure
                telemetry.language_indexing_completed(
                    language=lang,
                    commit_hash_prefix=commit_hash_prefix,
                    duration_ms=lang_duration_ms,
                    files_indexed=0,
                    symbols_indexed=0,
                    indexer_type="unknown",
                    success=False,
                    error_type=type(e).__name__
                )
        
        if not combined_index["documents"]:
            print(f"[WorktreeIndexer] No documents indexed for {commit_hash[:8]}", file=sys.stderr)
            # Track failed indexing (no documents)
            commit_duration_ms = (time.time() - commit_start_time) * 1000
            telemetry.commit_indexing_completed(
                commit_hash_prefix=commit_hash_prefix,
                duration_ms=commit_duration_ms,
                languages_indexed=languages_indexed,
                files_by_language=files_by_language,
                total_files=0,
                success=False,
                is_incremental=False,
                error_type="NoDocumentsIndexed",
                error_message="No documents were indexed for any language"
            )
            return None
        
        # ============== RESOLVE LOCAL SYMBOLS ==============
        # This is the key fix - resolve "local 0", "local 1" etc to actual names
        if HAS_SOURCE_RESOLVER:
            print(f"[WorktreeIndexer] Resolving local symbol names...", file=sys.stderr)

            # DIAGNOSTIC: how many docs refer to files that don't exist in this worktree?
            missing_on_disk = 0
            for doc in combined_index.get("documents", []):
                rel = doc.get("relative_path", "")
                if not rel:
                    continue
                # If document has embedded text, disk presence isn't required for resolution
                if doc.get("text"):
                    continue
                if not (Path(worktree_path) / rel).exists():
                    missing_on_disk += 1

            if missing_on_disk:
                print(
                    f"[WorktreeIndexer] ⚠️ {missing_on_disk}/{len(combined_index.get('documents', []))} documents "
                    f"have no embedded text and no file on disk at this commit (possible stale docs from merge)",
                    file=sys.stderr,
                )

            # IMPORTANT: In worktree mode, prefer disk and DO NOT fall back to `git show`.
            # Passing commit_hash=None prevents git-show noise for files absent at this commit.
            combined_index = enrich_index_with_resolved_names(
                combined_index,
                worktree_path,          # Use worktree path, not main repo
                commit_hash=None,       # <- key change
            )
            
            # Count how many were resolved
            resolved_count = 0
            local_count = 0
            for doc in combined_index.get("documents", []):
                for occ in doc.get("occurrences", []):
                    if occ.get("symbol", "").startswith("local "):
                        local_count += 1
                        if occ.get("resolved_name"):
                            resolved_count += 1
            
            print(f"[WorktreeIndexer] Resolved {resolved_count}/{local_count} local symbols", 
                  file=sys.stderr)
        else:
            print(f"[WorktreeIndexer] Source resolver not available, local symbols will remain unresolved", 
                  file=sys.stderr)
        
        print(f"[WorktreeIndexer] Combined index: {len(combined_index['documents'])} documents",
              file=sys.stderr)

        # Track overall commit indexing completion
        commit_duration_ms = (time.time() - commit_start_time) * 1000
        total_files = len(combined_index["documents"])

        telemetry.commit_indexing_completed(
            commit_hash_prefix=commit_hash_prefix,
            duration_ms=commit_duration_ms,
            languages_indexed=languages_indexed,
            files_by_language=files_by_language,
            total_files=total_files,
            success=True,
            is_incremental=False
        )

        return combined_index

    def _detect_languages(self, path: str) -> List[str]:
        """Detect programming languages in a directory."""
        language_extensions = {
            "python": [".py"],
            "typescript": [".ts", ".tsx"],
            "javascript": [".js", ".jsx"],
            "java": [".java"],
            "go": [".go"],
            "rust": [".rs"],
            "csharp": [".cs"],
            "c": [".c", ".h"],
            "cpp": [".cpp", ".cc", ".hpp"]
        }
        
        # Directories to ignore
        ignore_dirs = {
            'node_modules', 'venv', '.venv', '__pycache__', '.git',
            'dist', 'build', '.tox', 'vendor', 'target', 'bin', 'obj'
        }
        
        detected = set()
        root = Path(path)
        
        for file_path in root.rglob("*"):
            # Skip ignored directories
            if any(ignored in file_path.parts for ignored in ignore_dirs):
                continue
            
            if file_path.is_file():
                ext = file_path.suffix.lower()
                for lang, extensions in language_extensions.items():
                    if ext in extensions:
                        detected.add(lang)
        
        return list(detected)
    
    def _get_default_extractors(self, repo_path: str) -> Dict[str, Any]:
        """
        Get default SCIP extractors for a repository path.
        
        IMPORTANT: Configures extractors with store for cross-session caching.
        """
        import sys
        extractors = {}
        
        print(f"[WorktreeIndexer] _get_default_extractors called for {repo_path}", file=sys.stderr)
        print(f"[WorktreeIndexer]   self._store is not None: {self._store is not None}", file=sys.stderr)
        print(f"[WorktreeIndexer]   self._repo_id: {self._repo_id}", file=sys.stderr)
        
        try:
            from services.scip.python_scip_extractor import PythonSCIPExtractorWithFallback
            extractor = PythonSCIPExtractorWithFallback(repo_path)
            
            # CRITICAL: Configure store for persistent caching
            # This enables finding parent indices across sessions
            if self._store is not None and self._repo_id is not None:
                extractor.set_store(self._store, self._repo_id)
                print(f"[WorktreeIndexer] ✓ Configured store on python extractor", file=sys.stderr)
            else:
                print(f"[WorktreeIndexer] ⚠ No store/repo_id - extractor won't find cached parents!", file=sys.stderr)
            
            extractors['python'] = extractor
            print(f"[WorktreeIndexer] Added python extractor", file=sys.stderr)
            
        except ImportError as e:
            print(f"[WorktreeIndexer] Could not import PythonSCIPExtractor: {e}", file=sys.stderr)
        except Exception as e:
            print(f"[WorktreeIndexer] Error creating python extractor: {e}", file=sys.stderr)
            traceback.print_exc()
        
        # Add TypeScript extractor with fallback support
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

            # Always add the extractor - it handles fallback internally
            if self._store is not None and self._repo_id is not None:
                ts_extractor.set_store(self._store, self._repo_id)
            extractors['typescript'] = ts_extractor
            extractors['javascript'] = ts_extractor  # Same extractor handles both

            if ts_available:
                print(f"[WorktreeIndexer] Added typescript/javascript extractor (scip-typescript available)", file=sys.stderr)
            else:
                print(f"[WorktreeIndexer] Added typescript/javascript extractor (using fallback, scip-typescript not available)", file=sys.stderr)
                print(f"[WorktreeIndexer] Install scip-typescript for better indexing: npm install -g @sourcegraph/scip-typescript", file=sys.stderr)
        except ImportError as e:
            print(f"[WorktreeIndexer] Could not import TypeScriptSCIPExtractor: {e}", file=sys.stderr)
            telemetry.indexer_selected(
                language="typescript",
                indexer_type="none",
                scip_available=False,
                fallback_reason=f"ImportError: {str(e)[:100]}"
            )
        except Exception as e:
            print(f"[WorktreeIndexer] Error creating typescript extractor: {e}", file=sys.stderr)
            traceback.print_exc()
            telemetry.indexer_selected(
                language="typescript",
                indexer_type="none",
                scip_available=False,
                fallback_reason=f"Error: {str(e)[:100]}"
            )
        
        print(f"[WorktreeIndexer] Returning {len(extractors)} extractors: {list(extractors.keys())}", file=sys.stderr)
        return extractors
        
        # Add more extractors as they become available
        # Each one needs store configured!
        
        return extractors
    
    def _document_to_dict(self, doc) -> Dict[str, Any]:
        """Convert a Document object to a dictionary for storage."""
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
        
        return doc_dict
    
    async def cleanup(self) -> Dict[str, Any]:
        """
        Clean up all worktrees and return stats.
        
        Returns:
            Dict with cleanup statistics
        """
        print(f"[WorktreeIndexer] Starting cleanup...", file=sys.stderr)
        
        stats = {
            "worktree_stats": {},
            "total_removed": 0,
            "total_failed": 0,
            "errors": []
        }
        
        if self._worktree_manager:
            try:
                wt_stats = await self._worktree_manager.force_cleanup_all()
                stats["worktree_stats"] = wt_stats
                stats["total_removed"] = wt_stats.get("removed", 0)
                stats["total_failed"] = wt_stats.get("failed", 0)
                stats["errors"].extend(wt_stats.get("errors", []))
            except Exception as e:
                stats["errors"].append(f"Worktree cleanup error: {e}")
                print(f"[WorktreeIndexer] Cleanup error: {e}", file=sys.stderr)
        
        print(f"[WorktreeIndexer] ✓ Cleanup complete: removed={stats['total_removed']}", file=sys.stderr)
        return stats
    
    async def __aenter__(self):
        """Async context manager entry."""
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """
        Async context manager exit - always cleanup, even on exception.
        
        Returns:
            False to not suppress exceptions
        """
        await self.cleanup()
        return False
    
    async def index_commits_parallel_incremental(
        self,
        indexing_plan: List[Dict[str, Any]],
        languages: Optional[List[str]] = None,
        extractor_factory: Optional[callable] = None,
        cancel_check: Optional[Callable[[], bool]] = None
    ) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
        """
        Index multiple commits in parallel using INCREMENTAL indexing.
        
        Args:
            indexing_plan: List of dicts with:
                - commit_hash: The commit to index
                - base_commit: Ancestor commit with cached index (or None)
                - base_index: The cached index data to merge with (or None)
                - changed_files: List of FileDiffInfo for changed files
                - is_incremental: Whether to use incremental indexing
            languages: Languages to index (None = auto-detect)
            extractor_factory: Factory function to create extractors
        
        Returns:
            Tuple of (indexed_data, errors)
            - indexed_data: Dict[commit_hash, merged_index_data]
            - errors: List of error messages
        """
        print(f"[WorktreeIndexer] Starting INCREMENTAL parallel indexing of {len(indexing_plan)} commits", file=sys.stderr)
        
        # Count incremental vs full
        incremental_count = sum(1 for p in indexing_plan if p.get("is_incremental"))
        full_count = len(indexing_plan) - incremental_count
        
        print(f"[WorktreeIndexer]   - Incremental: {incremental_count}", file=sys.stderr)
        print(f"[WorktreeIndexer]   - Full index: {full_count}", file=sys.stderr)

        if cancel_check and cancel_check():
            raise AnalysisCancelled("Temporal analysis cancelled")
        
        indexed_data: Dict[str, Dict[str, Any]] = {}
        errors: List[str] = []
        
        # Create tasks from plan
        tasks = [
            WorktreeIndexTask(
                commit_hash=plan["commit_hash"],
                order=i,
                languages=languages,
                priority=len(indexing_plan) - i
            )
            for i, plan in enumerate(indexing_plan)
        ]
        
        # Create plan lookup
        plan_by_commit = {p["commit_hash"]: p for p in indexing_plan}
        
        # Process with semaphore for resource control
        semaphore = asyncio.Semaphore(self.max_workers)
        
        async def index_with_semaphore(task: WorktreeIndexTask) -> WorktreeIndexResult:
            if cancel_check and cancel_check():
                raise AnalysisCancelled("Temporal analysis cancelled")

            async with semaphore:
                if cancel_check and cancel_check():
                    raise AnalysisCancelled("Temporal analysis cancelled")
                plan = plan_by_commit[task.commit_hash]
                return await self._index_single_commit_incremental(
                    task, 
                    plan,
                    extractor_factory
                )
        
        # Process all tasks concurrently
        total = len(tasks)
        
        async_tasks = [
            asyncio.wait_for(
                index_with_semaphore(task),
                timeout=self.timeout_seconds + 30
            )
            for task in tasks
        ]
        
        results = await asyncio.gather(*async_tasks, return_exceptions=True)

        for result in results:
            if isinstance(result, AnalysisCancelled):
                raise result
        
        # Process results
        for task, result in zip(tasks, results):
            commit_hash = task.commit_hash
            plan = plan_by_commit[commit_hash]
            
            if isinstance(result, asyncio.TimeoutError):
                error_msg = f"Timeout indexing {commit_hash[:8]} after {self.timeout_seconds}s"
                errors.append(error_msg)
                print(f"[WorktreeIndexer] ✗ {error_msg}", file=sys.stderr)
                
            elif isinstance(result, Exception):
                error_msg = f"Exception indexing {commit_hash[:8]}: {str(result)[:200]}"
                errors.append(error_msg)
                print(f"[WorktreeIndexer] ✗ {error_msg}", file=sys.stderr)
                
            elif isinstance(result, WorktreeIndexResult):
                if result.success and result.index:
                    # For incremental: merge with base index
                    if plan.get("is_incremental") and plan.get("base_index"):
                        merged_index = self._merge_incremental_index(
                            base_index=plan["base_index"],
                            delta_index=result.index,
                            changed_files=plan.get("changed_files", []),
                            commit_hash=commit_hash
                        )
                        indexed_data[commit_hash] = merged_index
                        
                        files_changed = len(plan.get("changed_files", []))
                        print(f"[WorktreeIndexer] ✓ Incremental: {commit_hash[:8]} "
                              f"({files_changed} files) in {result.duration_seconds:.1f}s", 
                              file=sys.stderr)
                    else:
                        indexed_data[commit_hash] = result.index
                        print(f"[WorktreeIndexer] ✓ Full: {commit_hash[:8]} "
                              f"in {result.duration_seconds:.1f}s", file=sys.stderr)
                        
                elif result.error:
                    errors.append(result.error)
                    print(f"[WorktreeIndexer] ✗ Failed {commit_hash[:8]}: {result.error[:100]}", 
                          file=sys.stderr)
            else:
                error_msg = f"Unknown result type for {commit_hash[:8]}: {type(result)}"
                errors.append(error_msg)
        
        print(f"[WorktreeIndexer] Incremental indexing complete:", file=sys.stderr)
        print(f"[WorktreeIndexer]   - Successful: {len(indexed_data)}/{total}", file=sys.stderr)
        print(f"[WorktreeIndexer]   - Errors: {len(errors)}", file=sys.stderr)
        
        return indexed_data, errors
    
    async def _index_single_commit_incremental(
        self,
        task: WorktreeIndexTask,
        plan: Dict[str, Any],
        extractor_factory: Optional[callable]
    ) -> WorktreeIndexResult:
        """
        Index a single commit using incremental indexing when possible.
        
        Args:
            task: The indexing task
            plan: The indexing plan for this commit
            extractor_factory: Factory to create extractors
            
        Returns:
            WorktreeIndexResult with index data (delta or full)
        """
        start_time = time.time()
        commit_hash = task.commit_hash
        worktree_path = None
        
        is_incremental = plan.get("is_incremental", False)
        changed_files = plan.get("changed_files", [])
        
        try:
            # Create worktree for this commit
            async with self._worktree_manager.checkout(commit_hash) as wt_path:
                worktree_path = wt_path

                # Prepare TypeScript node_modules resolution
                prep_tier = await self._prepare_typescript_worktree(
                    worktree_path=wt_path,
                    repo_root=self.repo_path,
                    commit_hash=commit_hash
                )

                if is_incremental and changed_files:
                    # INCREMENTAL: Index only changed files
                    file_paths = [f.new_path if f.new_path else f.old_path for f in changed_files]
                    print(f"[WorktreeIndexer] Incremental indexing {commit_hash[:8]}: "
                          f"{len(file_paths)} files", file=sys.stderr)

                    index_data = await asyncio.wait_for(
                        self._run_indexer_in_worktree_files(
                            worktree_path=wt_path,
                            commit_hash=commit_hash,
                            file_paths=file_paths,
                            languages=task.languages,
                            extractor_factory=extractor_factory
                        ),
                        timeout=self.timeout_seconds
                    )
                else:
                    # FULL: Index everything
                    print(f"[WorktreeIndexer] Full indexing {commit_hash[:8]}", file=sys.stderr)

                    index_data = await asyncio.wait_for(
                        self._run_indexer_in_worktree(
                            worktree_path=wt_path,
                            commit_hash=commit_hash,
                            languages=task.languages,
                            extractor_factory=extractor_factory
                        ),
                        timeout=self.timeout_seconds
                    )

                # Determine actual TypeScript tier from extractor outcome
                actual_tier, ts_doc_count = self._determine_actual_tier(
                    prep_tier, index_data
                )
                self._ts_tier_counts[actual_tier] += 1
                if actual_tier != "skip":
                    print(f"[TSWorktree] {commit_hash[:8]}: {actual_tier} "
                          f"({ts_doc_count} TS docs)", file=sys.stderr)

                duration = time.time() - start_time

                if index_data:
                    return WorktreeIndexResult(
                        commit_hash=commit_hash,
                        order=task.order,
                        success=True,
                        index=index_data,
                        duration_seconds=duration,
                        worktree_path=wt_path
                    )
                else:
                    return WorktreeIndexResult(
                        commit_hash=commit_hash,
                        order=task.order,
                        success=False,
                        error=f"Empty index for {commit_hash[:8]}",
                        duration_seconds=duration,
                        worktree_path=wt_path
                    )
                    
        except asyncio.TimeoutError:
            duration = time.time() - start_time
            return WorktreeIndexResult(
                commit_hash=commit_hash,
                order=task.order,
                success=False,
                error=f"Timeout after {duration:.0f}s",
                duration_seconds=duration,
                worktree_path=worktree_path
            )
            
        except Exception as e:
            duration = time.time() - start_time
            print(f"[WorktreeIndexer] Exception for {commit_hash[:8]}: {e}", file=sys.stderr)
            traceback.print_exc()
            return WorktreeIndexResult(
                commit_hash=commit_hash,
                order=task.order,
                success=False,
                error=f"Exception: {str(e)[:200]}",
                duration_seconds=duration,
                worktree_path=worktree_path
            )
    
    async def _run_indexer_in_worktree_files(
        self,
        worktree_path: str,
        commit_hash: str,
        file_paths: List[str],
        languages: Optional[List[str]],
        extractor_factory: Optional[callable]
    ) -> Optional[Dict[str, Any]]:
        """
        Run SCIP indexer on SPECIFIC FILES only.
        
        This is the key optimization - only index changed files.
        
        Args:
            worktree_path: Path to the worktree
            commit_hash: The commit hash
            file_paths: List of file paths to index (relative to repo root)
            languages: Languages to index
            extractor_factory: Factory to create extractors
            
        Returns:
            Index data containing only the specified files
        """
        if not file_paths:
            print(f"[WorktreeIndexer] No files to index for {commit_hash[:8]}", file=sys.stderr)
            return {"metadata": {"commit_hash": commit_hash}, "documents": []}
        
        # Detect languages from file extensions if not specified
        if not languages:
            languages = self._detect_languages_from_files(file_paths)
            print(f"[WorktreeIndexer] Auto-detected languages from files: {languages}", 
                  file=sys.stderr)
        
        if not languages:
            return None
        
        # Combined index for changed files only
        combined_index = {
            "metadata": {
                "commit_hash": commit_hash,
                "indexed_at": datetime.now(timezone.utc).isoformat(),
                "worktree_path": worktree_path,
                "languages": languages,
                "incremental": True,
                "files_indexed": file_paths
            },
            "documents": [],
            "external_symbols": []
        }
        
        # Get extractors
        if extractor_factory:
            extractors = extractor_factory(worktree_path)
        else:
            extractors = self._get_default_extractors(worktree_path)
        
        # Group files by language
        files_by_lang = self._group_files_by_language(file_paths)
        
        # Run each language's indexer on its files
        for lang, lang_files in files_by_lang.items():
            if lang not in extractors:
                print(f"[WorktreeIndexer] No extractor for {lang}", file=sys.stderr)
                continue
            
            extractor = extractors[lang]
            
            try:
                print(f"[WorktreeIndexer] Indexing {len(lang_files)} {lang} files", 
                      file=sys.stderr)
                
                # Use the new files-only indexing method
                if hasattr(extractor, 'index_files'):
                    index = await extractor.index_files(lang_files, commit_hash)
                else:
                    # Fallback: index each file individually
                    index = await self._index_files_individually(
                        extractor, lang_files, worktree_path, commit_hash
                    )
                
                # Convert to dict and add to combined
                if hasattr(index, 'documents'):
                    for doc in index.documents:
                        doc_dict = self._document_to_dict(doc)
                        combined_index["documents"].append(doc_dict)
                elif isinstance(index, dict):
                    for doc in index.get("documents", []):
                        combined_index["documents"].append(doc)
                
                print(f"[WorktreeIndexer] {lang}: indexed {len(lang_files)} files", 
                      file=sys.stderr)
                          
            except Exception as e:
                print(f"[WorktreeIndexer] Error indexing {lang} files: {e}", file=sys.stderr)
                traceback.print_exc()
        
        # Resolve local symbols
        if HAS_SOURCE_RESOLVER and combined_index["documents"]:
            print(f"[WorktreeIndexer] Resolving local symbol names...", file=sys.stderr)

            missing_on_disk = 0
            for doc in combined_index.get("documents", []):
                rel = doc.get("relative_path", "")
                if not rel:
                    continue
                if doc.get("text"):
                    continue
                if not (Path(worktree_path) / rel).exists():
                    missing_on_disk += 1

            if missing_on_disk:
                print(
                    f"[WorktreeIndexer] ⚠️ {missing_on_disk}/{len(combined_index.get('documents', []))} documents "
                    f"have no embedded text and no file on disk at this commit (possible stale docs from merge)",
                    file=sys.stderr,
                )

            combined_index = enrich_index_with_resolved_names(
                combined_index,
                worktree_path,
                commit_hash=None,       # <- key change
            )
        
        print(f"[WorktreeIndexer] Incremental index: {len(combined_index['documents'])} documents", 
              file=sys.stderr)
        
        return combined_index
    
    async def _index_files_individually(
        self,
        extractor,
        file_paths: List[str],
        worktree_path: str,
        commit_hash: str
    ) -> Dict[str, Any]:
        """
        Fallback: index files one by one.
        
        Used when extractor doesn't support batch file indexing.
        """
        from models.scip_schemas import Index, Metadata
        
        documents = []
        
        for file_path in file_paths:
            try:
                full_path = os.path.join(worktree_path, file_path)
                
                if not os.path.exists(full_path):
                    continue
                
                content = None
                try:
                    with open(full_path, 'r', encoding='utf-8', errors='ignore') as f:
                        content = f.read()
                except Exception:
                    continue
                
                doc = await extractor.index_file(file_path, content, commit_hash)
                if doc:
                    documents.append(doc)
                    
            except Exception as e:
                print(f"[WorktreeIndexer] Error indexing {file_path}: {e}", file=sys.stderr)
        
        return Index(
            metadata=Metadata(version=1, tool_info={"name": "incremental"}, project_root=worktree_path),
            documents=documents,
            external_symbols=[],
            commit_hash=commit_hash,
            indexed_at=datetime.now(timezone.utc),
            parent_index_hash=""
        )
    
    def _detect_languages_from_files(self, file_paths: List[str]) -> List[str]:
        """Detect languages from file extensions."""
        language_extensions = {
            "python": [".py"],
            "typescript": [".ts", ".tsx"],
            "javascript": [".js", ".jsx"],
            "java": [".java"],
            "go": [".go"],
            "rust": [".rs"],
            "csharp": [".cs"],
            "c": [".c", ".h"],
            "cpp": [".cpp", ".cc", ".hpp"]
        }
        
        detected = set()
        
        for file_path in file_paths:
            ext = os.path.splitext(file_path)[1].lower()
            for lang, extensions in language_extensions.items():
                if ext in extensions:
                    detected.add(lang)
        
        return list(detected)
    
    def _group_files_by_language(self, file_paths: List[str]) -> Dict[str, List[str]]:
        """Group file paths by their programming language."""
        language_extensions = {
            ".py": "python",
            ".ts": "typescript",
            ".tsx": "typescript",
            ".js": "javascript",
            ".jsx": "javascript",
            ".java": "java",
            ".go": "go",
            ".rs": "rust",
            ".cs": "csharp",
            ".c": "c",
            ".h": "c",
            ".cpp": "cpp",
            ".cc": "cpp",
            ".hpp": "cpp"
        }
        
        grouped: Dict[str, List[str]] = {}
        
        for file_path in file_paths:
            ext = os.path.splitext(file_path)[1].lower()
            lang = language_extensions.get(ext)
            
            if lang:
                if lang not in grouped:
                    grouped[lang] = []
                grouped[lang].append(file_path)
        
        return grouped
    
    def _merge_incremental_index(
        self,
        base_index: Dict[str, Any],
        delta_index: Dict[str, Any],
        changed_files: List,
        commit_hash: str
    ) -> Dict[str, Any]:
        """
        Merge an incremental index with the base index.
        
        This implements the safe incremental pattern:
        1. Start with all documents from base index
        2. Remove documents for files that changed (including renames)
        3. Add new documents from delta index
        
        Handles:
        - Added files: just add new documents
        - Modified files: replace old document with new
        - Deleted files: remove old document
        - Renamed files: remove old path, add new path
        """
        print(f"[WorktreeIndexer] Merging incremental index for {commit_hash[:8]}", file=sys.stderr)
        
        # Build set of affected paths (both old and new for renames)
        affected_paths = set()
        for file_info in changed_files:
            if hasattr(file_info, 'old_path') and file_info.old_path:
                affected_paths.add(file_info.old_path)
            if hasattr(file_info, 'new_path') and file_info.new_path:
                affected_paths.add(file_info.new_path)
            # Handle dict format too
            if isinstance(file_info, dict):
                if file_info.get('old_path'):
                    affected_paths.add(file_info['old_path'])
                if file_info.get('new_path'):
                    affected_paths.add(file_info['new_path'])
        
        print(f"[WorktreeIndexer]   Base docs: {len(base_index.get('documents', []))}", file=sys.stderr)
        print(f"[WorktreeIndexer]   Delta docs: {len(delta_index.get('documents', []))}", file=sys.stderr)
        print(f"[WorktreeIndexer]   Affected paths: {len(affected_paths)}", file=sys.stderr)
        
        # Start with base documents, excluding affected paths
        merged_docs = []
        kept = 0
        removed = 0
        
        for doc in base_index.get("documents", []):
            doc_path = doc.get("relative_path", "")
            if doc_path not in affected_paths:
                # Keep unchanged documents exactly as they are
                merged_docs.append(doc)
                kept += 1
            else:
                removed += 1
        
        # Add all documents from delta (these are the new/updated versions)
        added = 0
        for doc in delta_index.get("documents", []):
            merged_docs.append(doc)
            added += 1
        
        print(f"[WorktreeIndexer]   Kept: {kept}, Removed: {removed}, Added: {added}", file=sys.stderr)
        print(f"[WorktreeIndexer]   Final docs: {len(merged_docs)}", file=sys.stderr)
        
        # Create merged index
        merged_index = {
            "metadata": {
                "commit_hash": commit_hash,
                "indexed_at": datetime.now(timezone.utc).isoformat(),
                "languages": delta_index.get("metadata", {}).get("languages", []),
                "base_commit": base_index.get("metadata", {}).get("commit_hash", ""),
                "merge_stats": {
                    "base_docs": len(base_index.get("documents", [])),
                    "delta_docs": len(delta_index.get("documents", [])),
                    "kept": kept,
                    "removed": removed,
                    "added": added,
                    "final": len(merged_docs)
                }
            },
            "documents": merged_docs,
            "external_symbols": base_index.get("external_symbols", []) + 
                               delta_index.get("external_symbols", [])
        }
        
        return merged_index
