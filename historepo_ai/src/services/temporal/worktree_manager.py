"""
Git Worktree Manager for parallel commit indexing.

Manages a pool of temporary worktrees to enable parallel SCIP indexing
without checkout conflicts in the main repository.
"""
import os
import sys
import asyncio
import subprocess
import tempfile
import shutil
import hashlib
from pathlib import Path
from typing import Dict, List, Optional, Set, Any
from dataclasses import dataclass, field
from contextlib import asynccontextmanager
from datetime import datetime


@dataclass
class Worktree:
    """Represents a git worktree."""
    path: str
    commit_hash: str
    created_at: datetime = field(default_factory=datetime.utcnow)
    in_use: bool = False
    
    def __post_init__(self):
        if isinstance(self.created_at, str):
            self.created_at = datetime.fromisoformat(self.created_at)


class WorktreeError(Exception):
    """Error during worktree operations."""
    pass


class WorktreeManager:
    """
    Manages a pool of git worktrees for parallel indexing.
    
    Usage:
        async with worktree_manager.checkout(commit_hash) as worktree_path:
            # Run indexer in worktree_path
            await run_indexer(worktree_path)
    """
    
    def __init__(
        self,
        repo_path: str,
        max_worktrees: int = 4,
        base_dir: Optional[str] = None
    ):
        """
        Initialize worktree manager.
        
        Args:
            repo_path: Path to the main git repository
            max_worktrees: Maximum concurrent worktrees
            base_dir: Base directory for worktrees (default: temp dir)
        """
        self.repo_path = os.path.abspath(repo_path)
        self.max_worktrees = max_worktrees
        
        # Create base directory for worktrees with repo-specific hash
        if base_dir:
            self.base_dir = base_dir
        else:
            # Use repo path hash to create unique temp directory
            repo_hash = hashlib.sha256(self.repo_path.encode()).hexdigest()[:12]
            self.base_dir = os.path.join(
                tempfile.gettempdir(),
                f"historepo_worktrees_{repo_hash}"
            )
        
        os.makedirs(self.base_dir, exist_ok=True)
        
        # Track active worktrees
        self._worktrees: Dict[str, Worktree] = {}  # path -> Worktree
        self._commit_worktrees: Dict[str, str] = {}  # commit_hash -> path
        self._lock = asyncio.Lock()
        self._semaphore = asyncio.Semaphore(max_worktrees)
        
        print(f"[WorktreeManager] Initialized with base_dir: {self.base_dir}", file=sys.stderr)
        print(f"[WorktreeManager] Max worktrees: {max_worktrees}", file=sys.stderr)
    
    async def _run_git(self, *args, cwd: Optional[str] = None, timeout: int = 30) -> subprocess.CompletedProcess:
        """Run a git command asynchronously with timeout."""
        cmd = ["git"] + list(args)
        cwd = cwd or self.repo_path

        try:
            process = await asyncio.wait_for(
                asyncio.create_subprocess_exec(
                    *cmd,
                    cwd=cwd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                ),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            raise WorktreeError(f"Git command failed to start within {timeout}s: {' '.join(cmd)}")
        except FileNotFoundError as e:
            raise WorktreeError(
                "Git executable not found. Ensure Git is installed and available in PATH."
            ) from e
        except OSError as e:
            raise WorktreeError(f"Failed to start git process: {e}") from e

        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            raise WorktreeError(f"Git command timed out after {timeout}s: {' '.join(cmd)}")

        return subprocess.CompletedProcess(
            args=cmd,
            returncode=process.returncode,
            stdout=stdout,
            stderr=stderr
        )
    
    async def create_worktree(self, commit_hash: str) -> Worktree:
        """
        Create a worktree for a specific commit.
        
        Args:
            commit_hash: The commit to checkout in the worktree
            
        Returns:
            Worktree object with path to the worktree
        """
        async with self._lock:
            # Check if we already have a worktree for this commit
            if commit_hash in self._commit_worktrees:
                path = self._commit_worktrees[commit_hash]
                if path in self._worktrees:
                    worktree = self._worktrees[path]
                    worktree.in_use = True
                    return worktree
        
        # Create unique directory name
        short_hash = commit_hash[:8]
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
        worktree_name = f"wt_{short_hash}_{timestamp}"
        worktree_path = os.path.join(self.base_dir, worktree_name)
        
        print(f"[WorktreeManager] Creating worktree for {short_hash} at {worktree_path}", file=sys.stderr)
        
        # Create the worktree
        result = await self._run_git(
            "worktree", "add",
            "--detach",  # Don't create a branch
            worktree_path,
            commit_hash
        )
        
        if result.returncode != 0:
            error_msg = result.stderr.decode() if result.stderr else "Unknown error"
            raise WorktreeError(f"Failed to create worktree: {error_msg}")
        
        worktree = Worktree(
            path=worktree_path,
            commit_hash=commit_hash,
            in_use=True
        )
        
        async with self._lock:
            self._worktrees[worktree_path] = worktree
            self._commit_worktrees[commit_hash] = worktree_path
        
        print(f"[WorktreeManager] ✓ Created worktree for {short_hash}", file=sys.stderr)
        return worktree
    
    @staticmethod
    def _unlink_symlinked_node_modules(worktree_path: str):
        """
        If node_modules is a symlink (created by TSWorktree preparation),
        remove the symlink BEFORE any rmtree to prevent traversing into
        HEAD's node_modules.
        """
        node_modules = os.path.join(worktree_path, "node_modules")
        if os.path.islink(node_modules):
            try:
                os.unlink(node_modules)
            except OSError:
                pass

    async def remove_worktree(self, worktree: Worktree, force: bool = False) -> bool:
        """
        Remove a worktree.

        Args:
            worktree: The worktree to remove
            force: Force removal even if there are changes

        Returns:
            True if successfully removed
        """
        path = worktree.path
        commit_hash = worktree.commit_hash

        print(f"[WorktreeManager] Removing worktree for {commit_hash[:8]}", file=sys.stderr)

        # Unlink symlinked node_modules before removal to protect HEAD's
        self._unlink_symlinked_node_modules(path)

        # Remove from git
        args = ["worktree", "remove"]
        if force:
            args.append("--force")
        args.append(path)

        result = await self._run_git(*args)

        if result.returncode != 0:
            # Fallback: try to remove directory directly
            print(f"[WorktreeManager] git worktree remove failed, trying rmtree", file=sys.stderr)
            try:
                if os.path.exists(path):
                    shutil.rmtree(path, ignore_errors=False)  # Don't ignore errors
            except Exception as e:
                print(f"[WorktreeManager] rmtree failed: {e}", file=sys.stderr)
                # If the directory is still present, treat this as a failure and keep tracking
                if os.path.exists(path):
                    # Directory still exists - don't update tracking
                    return False

            # At this point git still tracks the worktree, but the directory may be gone.
            # Prune stale worktree metadata to keep git's state consistent.
            prune_result = await self._run_git("worktree", "prune")
            if prune_result.returncode != 0:
                print(
                    f"[WorktreeManager] git worktree prune failed after manual removal for {commit_hash[:8]}",
                    file=sys.stderr,
                )
        # Only update tracking if directory actually removed
        if result.returncode == 0 or not os.path.exists(path):
            async with self._lock:
                if path in self._worktrees:
                    del self._worktrees[path]
                if commit_hash in self._commit_worktrees:
                    if self._commit_worktrees[commit_hash] == path:
                        del self._commit_worktrees[commit_hash]

            print(f"[WorktreeManager] ✓ Removed worktree for {commit_hash[:8]}", file=sys.stderr)
            return True
        else:
            print(f"[WorktreeManager] ✗ Failed to remove worktree, directory still exists: {path}", file=sys.stderr)
            return False
    
    async def release_worktree(self, worktree: Worktree):
        """Mark a worktree as no longer in use (but don't remove it yet)."""
        async with self._lock:
            if worktree.path in self._worktrees:
                self._worktrees[worktree.path].in_use = False
    
    @asynccontextmanager
    async def checkout(self, commit_hash: str):
        """
        Context manager for checking out a commit in a worktree.
        
        Usage:
            async with manager.checkout("abc123") as path:
                # Work with files in path
                pass
            # Worktree is automatically released (not removed)
        """
        await self._semaphore.acquire()
        worktree = None
        try:
            worktree = await self.create_worktree(commit_hash)
            yield worktree.path
        finally:
            if worktree:
                await self.release_worktree(worktree)
            self._semaphore.release()
    
    async def cleanup(self, verify: bool = True) -> Dict[str, Any]:
        """
        Remove all worktrees and clean up.
        
        Args:
            verify: Verify directories are actually removed
            
        Returns:
            Stats about what was cleaned up
        """
        print(f"[WorktreeManager] Cleaning up all worktrees...", file=sys.stderr)
        
        stats = {
            "removed": 0,
            "failed": 0,
            "errors": []
        }
        
        # Get list of worktrees to remove
        async with self._lock:
            worktrees = list(self._worktrees.values())
        
        # Remove each worktree
        for worktree in worktrees:
            try:
                success = await self.remove_worktree(worktree, force=True)
                if success:
                    stats["removed"] += 1
                else:
                    stats["failed"] += 1
                    stats["errors"].append(f"Failed to remove: {worktree.path}")
            except Exception as e:
                stats["failed"] += 1
                stats["errors"].append(f"Error removing {worktree.path}: {e}")
        
        # Prune any orphaned worktrees in git
        await self._run_git("worktree", "prune")
        
        # Remove base directory if it's a temp directory and empty or we should force it
        if self.base_dir.startswith(tempfile.gettempdir()):
            try:
                if os.path.exists(self.base_dir):
                    shutil.rmtree(self.base_dir, ignore_errors=True)
                    print(f"[WorktreeManager] Removed base directory: {self.base_dir}", file=sys.stderr)
            except Exception as e:
                stats["errors"].append(f"Failed to remove base dir: {e}")
        
        # Verify cleanup if requested
        if verify and os.path.exists(self.base_dir):
            remaining = os.listdir(self.base_dir) if os.path.isdir(self.base_dir) else []
            if remaining:
                stats["errors"].append(f"Remaining items in base_dir: {remaining}")
        
        print(f"[WorktreeManager] ✓ Cleanup complete: removed={stats['removed']}, failed={stats['failed']}", 
              file=sys.stderr)
        
        return stats
    
    async def force_cleanup_all(self) -> Dict[str, Any]:
        """
        Aggressively clean up ALL worktrees and temp directories.
        
        This is more aggressive than cleanup() - it:
        1. Removes all tracked worktrees
        2. Removes the entire base directory
        3. Prunes git worktree references
        4. Verifies everything is gone
        
        Returns:
            Stats about what was cleaned up
        """
        print(f"[WorktreeManager] Force cleaning all worktrees...", file=sys.stderr)
        
        stats = {
            "removed": 0,
            "failed": 0,
            "bytes_freed": 0,
            "errors": []
        }
        
        # Calculate size before removal
        if os.path.exists(self.base_dir):
            for root, dirs, files in os.walk(self.base_dir):
                for f in files:
                    try:
                        stats["bytes_freed"] += os.path.getsize(os.path.join(root, f))
                    except OSError:
                        pass
        
        # First: try git worktree remove for each tracked worktree
        async with self._lock:
            worktrees = list(self._worktrees.values())
        
        for worktree in worktrees:
            try:
                await self._run_git("worktree", "remove", "--force", worktree.path)
                stats["removed"] += 1
            except Exception:
                pass  # We'll clean up manually below
        
        # Second: prune git worktree references
        await self._run_git("worktree", "prune")
        
        # Third: force remove the entire base directory
        # First unlink any symlinked node_modules in worktree subdirectories
        if os.path.exists(self.base_dir):
            try:
                for entry in os.listdir(self.base_dir):
                    entry_path = os.path.join(self.base_dir, entry)
                    if os.path.isdir(entry_path) and entry.startswith("wt_"):
                        self._unlink_symlinked_node_modules(entry_path)
            except OSError:
                pass

        if os.path.exists(self.base_dir):
            try:
                shutil.rmtree(self.base_dir, ignore_errors=False)
            except Exception as e:
                # Try more aggressive removal
                try:
                    if sys.platform != 'win32':
                        subprocess.run(['rm', '-rf', self.base_dir], timeout=30)
                    else:
                        shutil.rmtree(self.base_dir, ignore_errors=True)
                except Exception as e2:
                    stats["errors"].append(f"Failed to remove base_dir: {e2}")
                    stats["failed"] += 1
        
        # Clear tracking
        async with self._lock:
            self._worktrees.clear()
            self._commit_worktrees.clear()
        
        # Verify
        if os.path.exists(self.base_dir):
            stats["errors"].append(f"Base directory still exists: {self.base_dir}")
        
        print(f"[WorktreeManager] ✓ Force cleanup complete: "
              f"removed={stats['removed']}, freed={stats['bytes_freed'] / 1024 / 1024:.2f}MB", 
              file=sys.stderr)
        
        return stats
    
    async def get_active_count(self) -> int:
        """Get number of currently active worktrees."""
        async with self._lock:
            return sum(1 for w in self._worktrees.values() if w.in_use)
    
    async def list_worktrees(self) -> List[Worktree]:
        """List all managed worktrees."""
        async with self._lock:
            return list(self._worktrees.values())
    
    def __del__(self):
        """Destructor - attempt cleanup on garbage collection."""
        # Note: This is best-effort, async cleanup may not work in __del__
        if hasattr(self, 'base_dir') and os.path.exists(self.base_dir):
            try:
                shutil.rmtree(self.base_dir, ignore_errors=True)
            except Exception:
                pass