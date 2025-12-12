"""
Git diff utilities for incremental indexing.

Provides simple, focused utilities for detecting file changes between commits.
This is used by TemporalSCIPService to build incremental indexing plans.

Note: For the full incremental indexing workflow (including merging indices),
use IncrementalIndexer which wraps this functionality.
"""
import os
import subprocess
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import List, Optional, Set


class ChangeStatus(Enum):
    """Type of change detected by git diff."""
    ADDED = "A"
    MODIFIED = "M"
    DELETED = "D"
    RENAMED = "R"
    COPIED = "C"
    TYPE_CHANGED = "T"


@dataclass
class FileDiffInfo:
    """Information about a changed file between commits."""
    status: ChangeStatus
    old_path: Optional[str]  # Path in the old commit (for renames/deletes)
    new_path: Optional[str]  # Path in the new commit (for renames/adds)
    similarity: int = 100    # Rename/copy similarity percentage
    
    @property
    def path(self) -> str:
        """Get the primary path (new_path for most cases, old_path for deletes)."""
        return self.new_path or self.old_path or ""
    
    @property
    def needs_indexing(self) -> bool:
        """Whether this file needs to be indexed in the new commit."""
        return self.status in (
            ChangeStatus.ADDED,
            ChangeStatus.MODIFIED,
            ChangeStatus.RENAMED,
            ChangeStatus.COPIED
        )
    
    @property
    def needs_removal(self) -> bool:
        """Whether the old version needs to be removed from the index."""
        return self.status in (ChangeStatus.DELETED, ChangeStatus.RENAMED)


class GitDiffUtils:
    """
    Utilities for detecting file changes between git commits.
    
    This class provides the foundation for incremental indexing by
    identifying exactly which files changed between two commits,
    including proper handling of renames and deletions.
    """
    
    # Language file extensions for filtering
    LANGUAGE_EXTENSIONS = {
        "python": {".py", ".pyw", ".pyi"},
        "typescript": {".ts", ".tsx", ".mts", ".cts"},
        "javascript": {".js", ".jsx", ".mjs", ".cjs"},
        "java": {".java"},
        "go": {".go"},
        "rust": {".rs"},
        "csharp": {".cs"},
        "c": {".c", ".h"},
        "cpp": {".cpp", ".cc", ".cxx", ".hpp", ".hxx", ".h"}
    }
    
    def __init__(self, repo_path: str, languages: Optional[List[str]] = None):
        """
        Initialize the git diff utilities.
        
        Args:
            repo_path: Path to the git repository
            languages: Languages to track (None = all supported)
        """
        self.repo_path = os.path.abspath(repo_path)
        self.languages = languages
        
        # Build set of tracked extensions
        if languages:
            self.tracked_extensions: Set[str] = set()
            for lang in languages:
                if lang in self.LANGUAGE_EXTENSIONS:
                    self.tracked_extensions.update(self.LANGUAGE_EXTENSIONS[lang])
        else:
            self.tracked_extensions = set()
            for exts in self.LANGUAGE_EXTENSIONS.values():
                self.tracked_extensions.update(exts)
    
    def get_changed_files(
        self,
        from_commit: str,
        to_commit: str,
        languages: Optional[List[str]] = None
    ) -> List[FileDiffInfo]:
        """
        Get list of files changed between two commits.
        
        Uses git diff --name-status with rename detection (-M) to detect:
        - Added files (A)
        - Modified files (M)
        - Deleted files (D)
        - Renamed files (R) with old and new paths
        - Copied files (C)
        
        Args:
            from_commit: Base commit hash
            to_commit: Target commit hash
            languages: Override language filter (optional)
            
        Returns:
            List of FileDiffInfo objects describing changes
        """
        # Update extensions if languages specified
        if languages:
            tracked_exts = set()
            for lang in languages:
                if lang in self.LANGUAGE_EXTENSIONS:
                    tracked_exts.update(self.LANGUAGE_EXTENSIONS[lang])
        else:
            tracked_exts = self.tracked_extensions
        
        # Run git diff with rename detection
        cmd = [
            "git", "diff", "--name-status",
            "-M",  # Enable rename detection
            "-C",  # Enable copy detection
            from_commit, to_commit
        ]
        
        try:
            result = subprocess.run(
                cmd,
                cwd=self.repo_path,
                capture_output=True,
                timeout=30
            )
            
            if result.returncode != 0:
                # Git diff failed - return empty list
                return []
            
            return self._parse_diff_output(result.stdout.decode(), tracked_exts)
            
        except subprocess.TimeoutExpired:
            return []
        except Exception:
            return []
    
    def _parse_diff_output(
        self,
        output: str,
        tracked_extensions: Set[str]
    ) -> List[FileDiffInfo]:
        """Parse git diff --name-status output into FileDiffInfo objects."""
        changes: List[FileDiffInfo] = []
        
        for line in output.strip().split('\n'):
            if not line:
                continue
            
            parts = line.split('\t')
            if len(parts) < 2:
                continue
            
            status_str = parts[0]
            
            # Handle rename/copy with similarity (e.g., "R100", "R85", "C100")
            if status_str.startswith('R') or status_str.startswith('C'):
                if len(parts) >= 3:
                    old_path = parts[1]
                    new_path = parts[2]
                    similarity = int(status_str[1:]) if len(status_str) > 1 else 100
                    
                    status = ChangeStatus.RENAMED if status_str[0] == 'R' else ChangeStatus.COPIED
                    
                    # Check if we should track this file
                    if self._should_track(new_path, tracked_extensions):
                        changes.append(FileDiffInfo(
                            status=status,
                            old_path=old_path,
                            new_path=new_path,
                            similarity=similarity
                        ))
                continue
            
            # Standard single-path changes (A, M, D, T)
            file_path = parts[1]
            
            if not self._should_track(file_path, tracked_extensions):
                continue
            
            status_map = {
                'A': ChangeStatus.ADDED,
                'M': ChangeStatus.MODIFIED,
                'D': ChangeStatus.DELETED,
                'T': ChangeStatus.TYPE_CHANGED,
            }
            
            status = status_map.get(status_str[0])
            if status is None:
                continue
            
            if status == ChangeStatus.DELETED:
                changes.append(FileDiffInfo(
                    status=status,
                    old_path=file_path,
                    new_path=None
                ))
            else:
                changes.append(FileDiffInfo(
                    status=status,
                    old_path=None if status == ChangeStatus.ADDED else file_path,
                    new_path=file_path
                ))
        
        return changes
    
    def _should_track(self, path: str, tracked_extensions: Set[str]) -> bool:
        """Check if a file should be tracked based on extension."""
        ext = Path(path).suffix.lower()
        return ext in tracked_extensions
    
    def get_files_to_index(
        self,
        from_commit: str,
        to_commit: str,
        languages: Optional[List[str]] = None
    ) -> List[str]:
        """
        Get list of file paths that need to be indexed.
        
        This is a convenience method that returns only the paths
        that need indexing (excluding deletions).
        
        Args:
            from_commit: Base commit hash
            to_commit: Target commit hash
            languages: Override language filter (optional)
            
        Returns:
            List of file paths to index
        """
        changes = self.get_changed_files(from_commit, to_commit, languages)
        return [c.new_path for c in changes if c.needs_indexing and c.new_path]
    
    def get_files_to_remove(
        self,
        from_commit: str,
        to_commit: str,
        languages: Optional[List[str]] = None
    ) -> List[str]:
        """
        Get list of file paths that need to be removed from the index.
        
        This includes deleted files and the old paths of renamed files.
        
        Args:
            from_commit: Base commit hash
            to_commit: Target commit hash
            languages: Override language filter (optional)
            
        Returns:
            List of file paths to remove from index
        """
        changes = self.get_changed_files(from_commit, to_commit, languages)
        paths = []
        for c in changes:
            if c.needs_removal and c.old_path:
                paths.append(c.old_path)
        return paths
    
    def get_change_summary(
        self,
        from_commit: str,
        to_commit: str,
        languages: Optional[List[str]] = None
    ) -> dict:
        """
        Get a summary of changes between commits.
        
        Returns:
            Dict with counts: added, modified, deleted, renamed
        """
        changes = self.get_changed_files(from_commit, to_commit, languages)
        
        return {
            "added": sum(1 for c in changes if c.status == ChangeStatus.ADDED),
            "modified": sum(1 for c in changes if c.status == ChangeStatus.MODIFIED),
            "deleted": sum(1 for c in changes if c.status == ChangeStatus.DELETED),
            "renamed": sum(1 for c in changes if c.status == ChangeStatus.RENAMED),
            "copied": sum(1 for c in changes if c.status == ChangeStatus.COPIED),
            "total": len(changes),
            "to_index": sum(1 for c in changes if c.needs_indexing),
            "to_remove": sum(1 for c in changes if c.needs_removal)
        }