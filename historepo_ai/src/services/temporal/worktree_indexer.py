"""
Worktree-based parallel indexer for SCIP.

Uses git worktrees to enable true parallel indexing of multiple commits
without checkout conflicts in the main repository.
"""
import os
import sys
import time
import asyncio
import traceback
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from pathlib import Path

from .worktree_manager import WorktreeManager, WorktreeError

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


class WorktreeIndexer:
    """
    Parallel indexer using git worktrees.
    
    This enables true parallel SCIP indexing by:
    1. Creating isolated worktrees for each commit
    2. Running SCIP indexers concurrently in separate worktrees
    3. Aggregating results back into the main service
    
    Benefits:
    - No checkout conflicts between parallel jobs
    - Each indexer sees a clean, consistent state
    - Main working directory is never modified
    - Can leverage multiple CPU cores effectively
    """
    
    # Configuration
    DEFAULT_MAX_WORKERS = 4
    DEFAULT_TIMEOUT_SECONDS = 300  # 5 minutes per commit
    BATCH_SIZE = 10
    
    def __init__(
        self,
        repo_path: str,
        max_workers: int = None,
        timeout_seconds: int = None,
        worktree_base_dir: Optional[str] = None
    ):
        """
        Initialize the worktree indexer.
        
        Args:
            repo_path: Path to the main git repository
            max_workers: Maximum concurrent indexing jobs
            timeout_seconds: Timeout per indexing job
            worktree_base_dir: Base directory for worktrees (default: temp)
        """
        self.repo_path = os.path.abspath(repo_path)
        self.max_workers = max_workers or self.DEFAULT_MAX_WORKERS
        self.timeout_seconds = timeout_seconds or self.DEFAULT_TIMEOUT_SECONDS
        
        # Initialize worktree manager
        self._worktree_manager = WorktreeManager(
            repo_path=self.repo_path,
            max_worktrees=self.max_workers,
            base_dir=worktree_base_dir
        )
        
        # Track indexing state
        self._active_tasks: Dict[str, asyncio.Task] = {}
        self._results: Dict[str, WorktreeIndexResult] = {}
        
        print(f"[WorktreeIndexer] Initialized with {self.max_workers} workers", file=sys.stderr)
        print(f"[WorktreeIndexer] Repo path: {self.repo_path}", file=sys.stderr)
    
    async def index_commits_parallel(
        self,
        commits: List[str],
        languages: Optional[List[str]] = None,
        extractor_factory: Optional[callable] = None
    ) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
        """
        Index multiple commits in parallel using worktrees.
        
        Args:
            commits: List of commit hashes to index
            languages: Languages to index (None = auto-detect)
            extractor_factory: Factory function to create extractors
                              Signature: (repo_path: str) -> Dict[str, extractor]
        
        Returns:
            Tuple of (indexed_data, errors)
            - indexed_data: Dict[commit_hash, index_data]
            - errors: List of error messages
        """
        print(f"[WorktreeIndexer] Starting parallel indexing of {len(commits)} commits", file=sys.stderr)
        print(f"[WorktreeIndexer] Max workers: {self.max_workers}", file=sys.stderr)
        print(f"[WorktreeIndexer] Languages: {languages or 'auto-detect'}", file=sys.stderr)
        
        indexed_data: Dict[str, Dict[str, Any]] = {}
        errors: List[str] = []
        
        # Create tasks
        tasks = [
            WorktreeIndexTask(
                commit_hash=commit,
                order=i,
                languages=languages,
                priority=len(commits) - i  # Earlier commits = higher priority
            )
            for i, commit in enumerate(commits)
        ]
        
        # Process in batches with semaphore for resource control
        semaphore = asyncio.Semaphore(self.max_workers)
        
        async def index_with_semaphore(task: WorktreeIndexTask) -> WorktreeIndexResult:
            async with semaphore:
                return await self._index_single_commit(task, extractor_factory)
        
        # Process all tasks concurrently (semaphore limits actual parallelism)
        total = len(tasks)
        completed = 0
        
        # Use gather with return_exceptions for robust error handling
        async_tasks = [
            asyncio.wait_for(
                index_with_semaphore(task),
                timeout=self.timeout_seconds + 30  # Extra buffer for worktree ops
            )
            for task in tasks
        ]
        
        results = await asyncio.gather(*async_tasks, return_exceptions=True)
        
        # Process results
        for task, result in zip(tasks, results):
            completed += 1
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
                if result.success and result.index:
                    indexed_data[commit_hash] = result.index
                    print(f"[WorktreeIndexer] ✓ [{completed}/{total}] Indexed {commit_hash[:8]} "
                          f"in {result.duration_seconds:.1f}s", file=sys.stderr)
                elif result.error:
                    errors.append(result.error)
                    print(f"[WorktreeIndexer] ✗ [{completed}/{total}] Failed {commit_hash[:8]}: "
                          f"{result.error[:100]}", file=sys.stderr)
            else:
                error_msg = f"Unknown result type for {commit_hash[:8]}: {type(result)}"
                errors.append(error_msg)
                print(f"[WorktreeIndexer] ✗ {error_msg}", file=sys.stderr)
        
        print(f"[WorktreeIndexer] Parallel indexing complete:", file=sys.stderr)
        print(f"[WorktreeIndexer]   - Successful: {len(indexed_data)}/{total}", file=sys.stderr)
        print(f"[WorktreeIndexer]   - Errors: {len(errors)}", file=sys.stderr)
        
        return indexed_data, errors
    
    async def _index_single_commit(
        self,
        task: WorktreeIndexTask,
        extractor_factory: Optional[callable]
    ) -> WorktreeIndexResult:
        """
        Index a single commit using a worktree.
        
        Args:
            task: The indexing task
            extractor_factory: Factory to create extractors for the worktree
            
        Returns:
            WorktreeIndexResult with index data or error
        """
        start_time = time.time()
        commit_hash = task.commit_hash
        worktree_path = None
        
        try:
            # Create worktree for this commit
            async with self._worktree_manager.checkout(commit_hash) as wt_path:
                worktree_path = wt_path
                print(f"[WorktreeIndexer] Indexing {commit_hash[:8]} in worktree: {wt_path}", 
                      file=sys.stderr)
                
                # Run indexer in the worktree
                index_data = await asyncio.wait_for(
                    self._run_indexer_in_worktree(
                        worktree_path=wt_path,
                        commit_hash=commit_hash,
                        languages=task.languages,
                        extractor_factory=extractor_factory
                    ),
                    timeout=self.timeout_seconds
                )
                
                duration = time.time() - start_time
                
                if index_data and index_data.get('documents'):
                    doc_count = len(index_data.get('documents', []))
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
            
        except WorktreeError as e:
            duration = time.time() - start_time
            return WorktreeIndexResult(
                commit_hash=commit_hash,
                order=task.order,
                success=False,
                error=f"Worktree error: {str(e)[:200]}",
                duration_seconds=duration
            )
            
        except Exception as e:
            duration = time.time() - start_time
            print(f"[WorktreeIndexer] Exception for {commit_hash[:8]}: {e}", file=sys.stderr)
            print(f"[WorktreeIndexer] Traceback: {traceback.format_exc()}", file=sys.stderr)
            return WorktreeIndexResult(
                commit_hash=commit_hash,
                order=task.order,
                success=False,
                error=f"Exception: {str(e)[:200]}",
                duration_seconds=duration,
                worktree_path=worktree_path
            )
    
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
        # Detect languages if not specified
        if not languages:
            languages = self._detect_languages(worktree_path)
            print(f"[WorktreeIndexer] Auto-detected languages: {languages}", file=sys.stderr)
        
        if not languages:
            print(f"[WorktreeIndexer] No supported languages found in {worktree_path}", 
                  file=sys.stderr)
            return None
        
        # Combined index
        combined_index = {
            "metadata": {
                "commit_hash": commit_hash,
                "indexed_at": datetime.now(timezone.utc).isoformat(),
                "worktree_path": worktree_path,
                "languages": languages
            },
            "documents": [],
            "external_symbols": []
        }
        
        # Get extractors for the worktree
        if extractor_factory:
            extractors = extractor_factory(worktree_path)
        else:
            extractors = self._get_default_extractors(worktree_path)
        
        # Run each language's indexer
        for lang in languages:
            if lang not in extractors:
                print(f"[WorktreeIndexer] No extractor for {lang}", file=sys.stderr)
                continue
            
            extractor = extractors[lang]
            
            try:
                print(f"[WorktreeIndexer] Running {lang} indexer in {worktree_path}", 
                      file=sys.stderr)
                
                # Index the repository
                index = await extractor.index_repository(commit_hash)
                
                # Convert to dict if needed
                if hasattr(index, 'documents'):
                    # It's an Index object
                    for doc in index.documents:
                        doc_dict = self._document_to_dict(doc)
                        combined_index["documents"].append(doc_dict)
                elif isinstance(index, dict):
                    # Already a dict
                    for doc in index.get("documents", []):
                        combined_index["documents"].append(doc)
                
                print(f"[WorktreeIndexer] {lang} indexed: {len(combined_index['documents'])} documents so far", 
                      file=sys.stderr)
                          
            except Exception as e:
                print(f"[WorktreeIndexer] Error indexing {lang}: {e}", file=sys.stderr)
                traceback.print_exc()
        
        if not combined_index["documents"]:
            print(f"[WorktreeIndexer] No documents indexed for {commit_hash[:8]}", file=sys.stderr)
            return None
        
        # ============== RESOLVE LOCAL SYMBOLS ==============
        # This is the key fix - resolve "local 0", "local 1" etc to actual names
        if HAS_SOURCE_RESOLVER:
            print(f"[WorktreeIndexer] Resolving local symbol names...", file=sys.stderr)
            combined_index = enrich_index_with_resolved_names(
                combined_index, 
                worktree_path,  # Use worktree path, not main repo
                commit_hash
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
        """Get default SCIP extractors for a repository path."""
        extractors = {}
        
        try:
            from services.scip.python_scip_extractor import PythonSCIPExtractorWithFallback
            extractors['python'] = PythonSCIPExtractorWithFallback(repo_path)
        except ImportError:
            pass
        
        # Add more extractors as they become available
        # try:
        #     from services.scip.typescript_scip_extractor import TypeScriptSCIPExtractor
        #     extractors['typescript'] = TypeScriptSCIPExtractor(repo_path)
        # except ImportError:
        #     pass
        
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
    
    async def cleanup(self):
        """Clean up all worktrees and resources."""
        print(f"[WorktreeIndexer] Cleaning up...", file=sys.stderr)
        await self._worktree_manager.cleanup()
        print(f"[WorktreeIndexer] Cleanup complete", file=sys.stderr)
    
    async def __aenter__(self):
        """Async context manager entry."""
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit - cleanup."""
        await self.cleanup()
        return False