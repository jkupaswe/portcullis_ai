"""
Worktree Garbage Collector - Cleans up orphaned worktree directories.

Handles:
- Post-analysis cleanup (automatic)
- Startup cleanup (catch orphans from crashes)
- Manual cleanup via MCP tool
- Stale directory detection and removal
"""
import os
import sys
import shutil
import tempfile
import asyncio
import subprocess
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field


@dataclass
class CleanupStats:
    """Statistics from a cleanup operation."""
    found: int = 0
    removed: int = 0
    failed: int = 0
    bytes_freed: int = 0
    errors: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "found": self.found,
            "removed": self.removed,
            "failed": self.failed,
            "bytes_freed": self.bytes_freed,
            "bytes_freed_mb": round(self.bytes_freed / (1024 * 1024), 2),
            "errors": self.errors
        }


class WorktreeGarbageCollector:
    """
    System-wide garbage collector for orphaned historepo worktrees.
    
    Worktrees are created in temp directories with prefix 'historepo_worktrees_'.
    This collector finds and removes:
    - Stale worktrees older than a threshold
    - Orphaned directories from crashed sessions
    - All worktrees for a specific repository
    
    Usage:
        gc = WorktreeGarbageCollector()
        stats = await gc.collect_garbage(max_age_hours=2)
        print(f"Removed {stats.removed} directories, freed {stats.bytes_freed_mb}MB")
    """
    
    # Prefix used by WorktreeManager for temp directories
    TEMP_PREFIX = "historepo_worktrees_"
    
    # Individual worktree prefix
    WORKTREE_PREFIX = "wt_"
    
    def __init__(self, temp_root: Optional[str] = None):
        """
        Initialize garbage collector.
        
        Args:
            temp_root: Base temp directory to scan (default: system temp)
        """
        self.temp_root = temp_root or tempfile.gettempdir()
    
    async def collect_garbage(
        self,
        max_age_hours: int = 2,
        dry_run: bool = False
    ) -> CleanupStats:
        """
        Find and remove stale historepo worktree directories.

        Args:
            max_age_hours: Remove directories older than this (0 = remove all)
            dry_run: If True, just report what would be removed
            
        Returns:
            CleanupStats with details of what was cleaned
        """
        stats = CleanupStats()
        cutoff_time = datetime.now() - timedelta(hours=max_age_hours) if max_age_hours > 0 else None
        
        print(f"[WorktreeGC] Scanning {self.temp_root} for stale worktrees...", file=sys.stderr)
        
        # Handle case where temp_root doesn't exist
        if not os.path.exists(self.temp_root):
            print(f"[WorktreeGC] Temp root does not exist: {self.temp_root}", file=sys.stderr)
            return stats
        
        # Find all historepo worktree base directories
        try:
            entries = os.listdir(self.temp_root)
        except PermissionError as e:
            stats.errors.append(f"Cannot access temp directory: {e}")
            return stats
        except FileNotFoundError:
            # Directory was removed between exists check and listdir
            return stats
        
        for entry in entries:
            if not entry.startswith(self.TEMP_PREFIX):
                continue
            
            base_path = os.path.join(self.temp_root, entry)
            
            if not os.path.isdir(base_path):
                continue
            
            stats.found += 1
            
            # Check age if cutoff specified
            if cutoff_time:
                try:
                    mtime = datetime.fromtimestamp(os.path.getmtime(base_path))
                    if mtime > cutoff_time:
                        print(f"[WorktreeGC] Skipping recent: {entry} (modified {mtime})", file=sys.stderr)
                        continue
                except OSError:
                    pass  # If we can't get mtime, try to remove anyway
            
            # Calculate size before removal
            dir_size = self._get_dir_size(base_path)
            
            if dry_run:
                print(f"[WorktreeGC] Would remove: {base_path} ({dir_size / 1024 / 1024:.2f}MB)", file=sys.stderr)
                stats.removed += 1
                stats.bytes_freed += dir_size
            else:
                success = await self._remove_directory(base_path)
                if success:
                    stats.removed += 1
                    stats.bytes_freed += dir_size
                    print(f"[WorktreeGC] ✓ Removed: {entry}", file=sys.stderr)
                else:
                    stats.failed += 1
                    stats.errors.append(f"Failed to remove: {base_path}")
        
        print(f"[WorktreeGC] Complete: found={stats.found}, removed={stats.removed}, "
              f"failed={stats.failed}, freed={stats.bytes_freed / 1024 / 1024:.2f}MB", file=sys.stderr)
        
        return stats
    
    async def collect_for_repo(
        self,
        repo_path: str,
        dry_run: bool = False
    ) -> CleanupStats:
        """
        Clean up worktrees for a specific repository.
        
        This is more targeted - it only removes worktrees that were
        created for the specified repository (based on path hash).
        
        Args:
            repo_path: Path to the git repository
            dry_run: If True, just report what would be removed
            
        Returns:
            CleanupStats with details of what was cleaned
        """
        stats = CleanupStats()
        repo_path = os.path.abspath(repo_path)
        
        # Generate the hash that WorktreeManager uses
        import hashlib
        repo_hash = hashlib.sha256(repo_path.encode()).hexdigest()[:12]
        target_prefix = f"{self.TEMP_PREFIX}{repo_hash}"
        
        print(f"[WorktreeGC] Cleaning worktrees for repo: {repo_path}", file=sys.stderr)
        print(f"[WorktreeGC] Looking for prefix: {target_prefix}", file=sys.stderr)
        
        # Handle case where temp_root doesn't exist
        if not os.path.exists(self.temp_root):
            print(f"[WorktreeGC] Temp root does not exist: {self.temp_root}", file=sys.stderr)
            return stats
        
        try:
            entries = os.listdir(self.temp_root)
        except PermissionError as e:
            stats.errors.append(f"Cannot access temp directory: {e}")
            return stats
        except FileNotFoundError:
            # Directory was removed between exists check and listdir
            return stats
        
        for entry in entries:
            if not entry.startswith(target_prefix):
                continue
            
            base_path = os.path.join(self.temp_root, entry)
            
            if not os.path.isdir(base_path):
                continue
            
            stats.found += 1
            dir_size = self._get_dir_size(base_path)
            
            if dry_run:
                print(f"[WorktreeGC] Would remove: {base_path}", file=sys.stderr)
                stats.removed += 1
                stats.bytes_freed += dir_size
            else:
                # First try git worktree prune on the repo
                await self._prune_git_worktrees(repo_path)
                
                success = await self._remove_directory(base_path)
                if success:
                    stats.removed += 1
                    stats.bytes_freed += dir_size
                    print(f"[WorktreeGC] ✓ Removed: {entry}", file=sys.stderr)
                else:
                    stats.failed += 1
                    stats.errors.append(f"Failed to remove: {base_path}")
        
        return stats
    
    async def find_stale_worktrees(
        self,
        max_age_hours: int = 2
    ) -> List[Dict[str, Any]]:
        """
        Find worktrees older than max_age_hours without removing them.
        
        Args:
            max_age_hours: Age threshold in hours
            
        Returns:
            List of dicts with path, age, and size info
        """
        stale = []
        cutoff_time = datetime.now() - timedelta(hours=max_age_hours)
        
        try:
            entries = os.listdir(self.temp_root)
        except PermissionError:
            return stale
        
        for entry in entries:
            if not entry.startswith(self.TEMP_PREFIX):
                continue
            
            base_path = os.path.join(self.temp_root, entry)
            
            if not os.path.isdir(base_path):
                continue
            
            try:
                mtime = datetime.fromtimestamp(os.path.getmtime(base_path))
                if mtime < cutoff_time:
                    age_hours = (datetime.now() - mtime).total_seconds() / 3600
                    stale.append({
                        "path": base_path,
                        "name": entry,
                        "modified": mtime.isoformat(),
                        "age_hours": round(age_hours, 1),
                        "size_mb": round(self._get_dir_size(base_path) / 1024 / 1024, 2)
                    })
            except OSError:
                # Include entries we can't stat
                stale.append({
                    "path": base_path,
                    "name": entry,
                    "modified": "unknown",
                    "age_hours": -1,
                    "size_mb": 0
                })
        
        return stale
    
    @staticmethod
    def _unlink_symlinked_node_modules(base_path: str):
        """
        Remove any symlinked node_modules in worktree subdirectories
        before rmtree, to prevent traversing into HEAD's node_modules.
        """
        try:
            for entry in os.listdir(base_path):
                entry_path = os.path.join(base_path, entry)
                if os.path.isdir(entry_path) or os.path.islink(entry_path):
                    nm = os.path.join(entry_path, "node_modules")
                    if os.path.islink(nm):
                        try:
                            os.unlink(nm)
                        except OSError:
                            pass
        except OSError:
            pass

    async def _remove_directory(self, path: str) -> bool:
        """
        Remove a directory and all its contents.

        Uses multiple strategies:
        1. shutil.rmtree (fast)
        2. git worktree remove if it's a worktree
        3. Force remove with error handling

        Args:
            path: Directory path to remove

        Returns:
            True if successfully removed
        """
        # Protect HEAD's node_modules from symlink traversal
        self._unlink_symlinked_node_modules(path)

        # Strategy 1: Simple rmtree
        try:
            shutil.rmtree(path, ignore_errors=False)
            return True
        except PermissionError:
            pass
        except Exception as e:
            print(f"[WorktreeGC] rmtree failed: {e}", file=sys.stderr)
        
        # Strategy 2: Try force rmtree with error handler
        def handle_error(func, path, exc_info):
            """Handle errors during rmtree by trying to fix permissions."""
            try:
                os.chmod(path, 0o777)
                func(path)
            except Exception:
                pass
        
        try:
            shutil.rmtree(path, onerror=handle_error)
            return not os.path.exists(path)
        except Exception as e:
            print(f"[WorktreeGC] Force rmtree failed: {e}", file=sys.stderr)
        
        # Strategy 3: Use rm -rf on Unix
        if sys.platform != 'win32':
            try:
                result = subprocess.run(
                    ['rm', '-rf', path],
                    capture_output=True,
                    timeout=30
                )
                return result.returncode == 0 and not os.path.exists(path)
            except Exception as e:
                print(f"[WorktreeGC] rm -rf failed: {e}", file=sys.stderr)
        
        return False
    
    async def _prune_git_worktrees(self, repo_path: str) -> bool:
        """
        Run git worktree prune on a repository.
        
        This cleans up git's internal worktree references for
        worktrees that no longer exist.
        
        Args:
            repo_path: Path to the git repository
            
        Returns:
            True if prune succeeded
        """
        try:
            process = await asyncio.create_subprocess_exec(
                'git', 'worktree', 'prune',
                cwd=repo_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            await process.communicate()
            return process.returncode == 0
        except Exception as e:
            print(f"[WorktreeGC] git worktree prune failed: {e}", file=sys.stderr)
            return False
    
    def _get_dir_size(self, path: str) -> int:
        """Get total size of a directory in bytes."""
        total = 0
        try:
            for dirpath, dirnames, filenames in os.walk(path):
                for filename in filenames:
                    filepath = os.path.join(dirpath, filename)
                    try:
                        total += os.path.getsize(filepath)
                    except OSError:
                        pass
        except Exception:
            pass
        return total


# Convenience function for quick cleanup
async def cleanup_stale_worktrees(
    max_age_hours: int = 2,
    dry_run: bool = False
) -> Dict[str, Any]:
    """
    Convenience function to clean up stale worktrees.
    
    Args:
        max_age_hours: Remove worktrees older than this
        dry_run: If True, just report what would be removed
        
    Returns:
        Dict with cleanup statistics
    """
    gc = WorktreeGarbageCollector()
    stats = await gc.collect_garbage(max_age_hours=max_age_hours, dry_run=dry_run)
    return stats.to_dict()