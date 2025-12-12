"""
Git Worktree Manager for parallel commit indexing.

Manages a pool of temporary worktrees to enable parallel SCIP indexing
without checkout conflicts in the main repository.
"""
import os
import sys
import asyncio
import tempfile
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Set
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
        self.path = os.path.abspath(self.path)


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
        
        # Create base directory for worktrees
        if base_dir:
            self.base_dir = os.path.abspath(base_dir)
            os.makedirs(self.base_dir, exist_ok=True)
        else:
            self.base_dir = tempfile.mkdtemp(prefix="historepo_worktrees_")
        
        # Track active worktrees
        self._worktrees: Dict[str, Worktree] = {}  # path -> Worktree
        self._commit_worktrees: Dict[str, str] = {}  # commit_hash -> path
        self._lock = asyncio.Lock()
        self._semaphore = asyncio.Semaphore(max_worktrees)
        
        print(f"[WorktreeManager] Initialized with base_dir: {self.base_dir}", file=sys.stderr)
        print(f"[WorktreeManager] Max worktrees: {max_worktrees}", file=sys.stderr)
    
    async def _run_git(self, *args, cwd: Optional[str] = None) -> subprocess.CompletedProcess:
        """Run a git command asynchronously."""
        cmd = ["git"] + list(args)
        cwd = cwd or self.repo_path
        
        process = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()
        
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
                existing_path = self._commit_worktrees[commit_hash]
                worktree = self._worktrees[existing_path]
                if not worktree.in_use:
                    worktree.in_use = True
                    print(f"[WorktreeManager] Reusing worktree for {commit_hash[:8]}", file=sys.stderr)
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
            "--detach",  # Detached HEAD, no branch
            worktree_path,
            commit_hash
        )
        
        if result.returncode != 0:
            error_msg = result.stderr.decode().strip()
            print(f"[WorktreeManager] ✗ Failed to create worktree: {error_msg}", file=sys.stderr)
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
        
        # Remove from git
        args = ["worktree", "remove"]
        if force:
            args.append("--force")
        args.append(path)
        
        result = await self._run_git(*args)
        
        if result.returncode != 0:
            # Try force remove if normal remove failed
            if not force:
                return await self.remove_worktree(worktree, force=True)
            
            error_msg = result.stderr.decode().strip()
            print(f"[WorktreeManager] ⚠ Failed to remove worktree: {error_msg}", file=sys.stderr)
            
            # Manual cleanup as fallback
            if os.path.exists(path):
                shutil.rmtree(path, ignore_errors=True)
        
        # Update tracking
        async with self._lock:
            self._worktrees.pop(path, None)
            if self._commit_worktrees.get(commit_hash) == path:
                self._commit_worktrees.pop(commit_hash, None)
        
        print(f"[WorktreeManager] ✓ Removed worktree for {commit_hash[:8]}", file=sys.stderr)
        return True
    
    async def release_worktree(self, worktree: Worktree):
        """Mark a worktree as no longer in use (but don't remove it yet)."""
        async with self._lock:
            if worktree.path in self._worktrees:
                self._worktrees[worktree.path].in_use = False
                print(f"[WorktreeManager] Released worktree for {worktree.commit_hash[:8]}", file=sys.stderr)
    
    @asynccontextmanager
    async def checkout(self, commit_hash: str):
        """
        Context manager for temporary worktree checkout.
        
        Usage:
            async with manager.checkout("abc123") as worktree_path:
                # worktree_path is checked out to commit abc123
                await run_indexer(worktree_path)
        """
        # Acquire semaphore to limit concurrent worktrees
        async with self._semaphore:
            worktree = None
            try:
                worktree = await self.create_worktree(commit_hash)
                yield worktree.path
            finally:
                if worktree:
                    await self.release_worktree(worktree)
    
    async def cleanup(self):
        """Remove all worktrees and clean up."""
        print(f"[WorktreeManager] Cleaning up all worktrees...", file=sys.stderr)
        
        # Get list of worktrees to remove
        async with self._lock:
            worktrees = list(self._worktrees.values())
        
        # Remove each worktree
        for worktree in worktrees:
            try:
                await self.remove_worktree(worktree, force=True)
            except Exception as e:
                print(f"[WorktreeManager] ⚠ Error removing worktree: {e}", file=sys.stderr)
        
        # Prune any orphaned worktrees
        await self._run_git("worktree", "prune")
        
        # Remove base directory if it's a temp directory
        if self.base_dir.startswith(tempfile.gettempdir()):
            try:
                shutil.rmtree(self.base_dir, ignore_errors=True)
                print(f"[WorktreeManager] Removed temp directory: {self.base_dir}", file=sys.stderr)
            except Exception as e:
                print(f"[WorktreeManager] ⚠ Could not remove temp dir: {e}", file=sys.stderr)
        
        print(f"[WorktreeManager] ✓ Cleanup complete", file=sys.stderr)
    
    async def get_active_count(self) -> int:
        """Get number of currently active worktrees."""
        async with self._lock:
            return sum(1 for wt in self._worktrees.values() if wt.in_use)
    
    async def list_worktrees(self) -> List[Worktree]:
        """List all managed worktrees."""
        async with self._lock:
            return list(self._worktrees.values())
    
    def __del__(self):
        """Destructor - attempt cleanup."""
        # Note: This is a fallback. Prefer explicit cleanup() call.
        try:
            # Can't await in __del__, so use sync cleanup
            if hasattr(self, 'base_dir') and os.path.exists(self.base_dir):
                if self.base_dir.startswith(tempfile.gettempdir()):
                    shutil.rmtree(self.base_dir, ignore_errors=True)
        except Exception:
            pass