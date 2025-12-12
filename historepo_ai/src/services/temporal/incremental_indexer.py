"""
Incremental indexing utilities for SCIP.

Provides efficient incremental indexing by:
1. Detecting changed files between commits using git diff (via GitDiffUtils)
2. Running SCIP indexers on only changed files
3. Merging changed documents into existing indices
4. Caching per-file documents for efficiency
"""
import os
import sys
import asyncio
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple, Set
from dataclasses import dataclass, field
from datetime import datetime, timezone

# Import the shared git diff utilities
from .git_diff_utils import GitDiffUtils, FileDiffInfo, ChangeStatus


@dataclass
class FileChange:
    """
    Represents a file change between commits.
    
    This is a wrapper around FileDiffInfo that provides additional
    convenience methods for incremental indexing workflows.
    """
    status: ChangeStatus
    path: str
    old_path: Optional[str] = None
    similarity: int = 100
    
    @classmethod
    def from_diff_info(cls, diff_info: FileDiffInfo) -> "FileChange":
        """Create a FileChange from a FileDiffInfo."""
        return cls(
            status=diff_info.status,
            path=diff_info.path,
            old_path=diff_info.old_path,
            similarity=diff_info.similarity
        )
    
    @property
    def is_content_change(self) -> bool:
        """Whether this change affects file content (not just deletion)."""
        return self.status in (
            ChangeStatus.ADDED, 
            ChangeStatus.MODIFIED,
            ChangeStatus.RENAMED,
            ChangeStatus.COPIED
        )
    
    @property
    def paths_to_index(self) -> List[str]:
        """Get paths that need to be indexed for this change."""
        if self.status == ChangeStatus.DELETED:
            return []
        return [self.path]
    
    @property
    def paths_to_remove(self) -> List[str]:
        """Get paths that should be removed from the index."""
        if self.status == ChangeStatus.DELETED:
            return [self.path]
        if self.status == ChangeStatus.RENAMED and self.old_path:
            return [self.old_path]
        return []


@dataclass
class IncrementalIndexPlan:
    """Plan for incremental indexing between two commits."""
    from_commit: str
    to_commit: str
    files_to_index: List[str]
    files_to_remove: List[str]
    files_renamed: List[Tuple[str, str]]  # (old_path, new_path)
    all_changes: List[FileChange]
    
    @property
    def has_changes(self) -> bool:
        return bool(self.files_to_index or self.files_to_remove)
    
    @property
    def total_files_affected(self) -> int:
        return len(self.files_to_index) + len(self.files_to_remove)
    
    @property
    def is_full_reindex_required(self) -> bool:
        """Check if this plan indicates a full re-index is needed."""
        # Empty plan with no changes typically means git diff failed
        return not self.has_changes and not self.all_changes


class IncrementalIndexer:
    """
    Handles incremental SCIP indexing by detecting and processing only changed files.
    
    Key features:
    1. Uses GitDiffUtils to detect file changes including renames
    2. Runs SCIP indexers with --files flag for targeted indexing
    3. Merges incremental results with previous full index
    4. Handles edge cases: renames, deletions, cross-file references
    
    This class delegates git diff operations to GitDiffUtils and focuses on:
    - Building incremental indexing plans
    - Merging indices
    - Managing the incremental workflow
    """
    
    def __init__(self, repo_path: str, languages: Optional[List[str]] = None):
        """
        Initialize the incremental indexer.
        
        Args:
            repo_path: Path to the git repository
            languages: Languages to track (None = all supported)
        """
        self.repo_path = os.path.abspath(repo_path)
        self.languages = languages
        
        # Delegate to GitDiffUtils for diff detection
        self._git_diff = GitDiffUtils(repo_path, languages)
    
    async def get_changed_files(
        self, 
        from_commit: str, 
        to_commit: str
    ) -> IncrementalIndexPlan:
        """
        Get list of files changed between two commits.
        
        Delegates to GitDiffUtils for the actual git diff operation,
        then builds an IncrementalIndexPlan from the results.
        
        Args:
            from_commit: Base commit hash
            to_commit: Target commit hash
            
        Returns:
            IncrementalIndexPlan with files to index/remove
        """
        # Use GitDiffUtils (synchronous) - run in executor for async compatibility
        loop = asyncio.get_event_loop()
        diff_infos = await loop.run_in_executor(
            None,
            self._git_diff.get_changed_files,
            from_commit,
            to_commit,
            self.languages
        )
        
        return self._build_plan_from_diff(diff_infos, from_commit, to_commit)
    
    def get_changed_files_sync(
        self,
        from_commit: str,
        to_commit: str
    ) -> IncrementalIndexPlan:
        """
        Synchronous version of get_changed_files.
        
        Args:
            from_commit: Base commit hash
            to_commit: Target commit hash
            
        Returns:
            IncrementalIndexPlan with files to index/remove
        """
        diff_infos = self._git_diff.get_changed_files(from_commit, to_commit, self.languages)
        return self._build_plan_from_diff(diff_infos, from_commit, to_commit)
    
    def _build_plan_from_diff(
        self,
        diff_infos: List[FileDiffInfo],
        from_commit: str,
        to_commit: str
    ) -> IncrementalIndexPlan:
        """
        Build an IncrementalIndexPlan from GitDiffUtils results.
        
        Args:
            diff_infos: List of FileDiffInfo from GitDiffUtils
            from_commit: Base commit hash
            to_commit: Target commit hash
            
        Returns:
            IncrementalIndexPlan
        """
        files_to_index: List[str] = []
        files_to_remove: List[str] = []
        files_renamed: List[Tuple[str, str]] = []
        all_changes: List[FileChange] = []
        
        for diff_info in diff_infos:
            change = FileChange.from_diff_info(diff_info)
            all_changes.append(change)
            
            # Collect files to index
            if change.is_content_change and diff_info.new_path:
                files_to_index.append(diff_info.new_path)
            
            # Collect files to remove
            if diff_info.needs_removal and diff_info.old_path:
                files_to_remove.append(diff_info.old_path)
            
            # Track renames
            if diff_info.status == ChangeStatus.RENAMED:
                if diff_info.old_path and diff_info.new_path:
                    files_renamed.append((diff_info.old_path, diff_info.new_path))
        
        return IncrementalIndexPlan(
            from_commit=from_commit,
            to_commit=to_commit,
            files_to_index=files_to_index,
            files_to_remove=files_to_remove,
            files_renamed=files_renamed,
            all_changes=all_changes
        )
    
    def merge_indices(
        self,
        base_index: Dict[str, Any],
        incremental_documents: List[Dict[str, Any]],
        files_to_remove: List[str],
        to_commit: str
    ) -> Dict[str, Any]:
        """
        Merge incremental indexing results with base index.
        
        This is the core of incremental indexing:
        1. Start with full index from previous commit
        2. Remove documents for deleted/renamed files
        3. Replace documents for modified files
        4. Add documents for new files
        
        IMPORTANT: Unchanged documents are copied exactly as-is to preserve
        line numbers and avoid drift issues.
        
        Args:
            base_index: Full index from previous commit
            incremental_documents: New documents from changed files
            files_to_remove: Files that should be removed from index
            to_commit: Target commit hash (for metadata)
            
        Returns:
            Merged full index for the new commit
        """
        # Create merged index with updated metadata
        merged = {
            "metadata": {
                **base_index.get("metadata", {}),
                "commit_hash": to_commit,
                "indexed_at": datetime.now(timezone.utc).isoformat(),
                "incremental": True,
                "base_commit": base_index.get("metadata", {}).get("commit_hash", "")
            },
            "documents": [],
            "external_symbols": base_index.get("external_symbols", [])
        }
        
        # Build set of paths to remove/replace
        paths_to_skip = set(files_to_remove)
        new_doc_paths = {doc.get("relative_path", "") for doc in incremental_documents}
        paths_to_skip.update(new_doc_paths)
        
        # Copy unchanged documents from base index
        # IMPORTANT: Copy exactly as-is to preserve line numbers
        kept_count = 0
        for doc in base_index.get("documents", []):
            path = doc.get("relative_path", "")
            if path not in paths_to_skip:
                merged["documents"].append(doc)
                kept_count += 1
        
        # Add new/updated documents
        merged["documents"].extend(incremental_documents)
        
        # Add merge statistics to metadata
        merged["metadata"]["merge_stats"] = {
            "kept_unchanged": kept_count,
            "removed": len(files_to_remove),
            "added_or_updated": len(incremental_documents),
            "total_documents": len(merged["documents"])
        }
        
        print(f"[IncrementalIndexer] Merge complete:", file=sys.stderr)
        print(f"[IncrementalIndexer]   - Kept unchanged: {kept_count}", file=sys.stderr)
        print(f"[IncrementalIndexer]   - Removed: {len(files_to_remove)}", file=sys.stderr)
        print(f"[IncrementalIndexer]   - Added/Updated: {len(incremental_documents)}", file=sys.stderr)
        print(f"[IncrementalIndexer]   - Total documents: {len(merged['documents'])}", file=sys.stderr)
        
        return merged
    
    async def get_files_at_commit(self, commit_hash: str) -> List[str]:
        """
        Get list of all tracked files at a specific commit.
        
        Used for initial full indexing of a commit with no parent.
        
        Args:
            commit_hash: The commit to list files for
            
        Returns:
            List of file paths that should be indexed
        """
        cmd = ["git", "ls-tree", "-r", "--name-only", commit_hash]
        
        try:
            result = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=self.repo_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, _ = await result.communicate()
            
            if result.returncode != 0:
                return []
            
            # Filter by tracked extensions using GitDiffUtils
            files = []
            for line in stdout.decode().strip().split('\n'):
                if line and self._git_diff._should_track(line, self._git_diff.tracked_extensions):
                    files.append(line)
            
            return files
            
        except Exception as e:
            print(f"[IncrementalIndexer] Error listing files: {e}", file=sys.stderr)
            return []
    
    def get_change_summary(
        self,
        from_commit: str,
        to_commit: str
    ) -> Dict[str, int]:
        """
        Get a summary of changes between commits.
        
        Convenience wrapper around GitDiffUtils.get_change_summary().
        
        Args:
            from_commit: Base commit hash
            to_commit: Target commit hash
            
        Returns:
            Dict with counts: added, modified, deleted, renamed, etc.
        """
        return self._git_diff.get_change_summary(from_commit, to_commit, self.languages)


def build_scip_files_args(files: List[str]) -> List[str]:
    """
    Build command-line arguments for scip-python --files.
    
    Args:
        files: List of file paths to index
        
    Returns:
        List of command-line arguments including --files
    """
    if not files:
        return []
    
    # scip-python supports: --files file1.py file2.py ...
    return ["--files"] + files