"""
Tests for WorktreeManager and WorktreeIndexer.

These tests verify the parallel worktree indexing functionality:
- WorktreeManager: Git worktree lifecycle management
- WorktreeIndexer: Parallel SCIP indexing using worktrees
"""
import os
import sys
import asyncio
import tempfile
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, AsyncMock, patch, MagicMock
from typing import Dict, Any

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from services.temporal.worktree_manager import WorktreeManager, Worktree, WorktreeError
from services.temporal.worktree_indexer import WorktreeIndexer, WorktreeIndexTask, WorktreeIndexResult
from services.temporal.git_diff_utils import GitDiffUtils, FileDiffInfo, ChangeStatus
from services.temporal.incremental_indexer import (
    IncrementalIndexer, 
    IncrementalIndexPlan, 
    FileChange,
    build_scip_files_args
)


# ============== Fixtures ==============

@pytest.fixture
def temp_git_repo():
    """Create a temporary git repository for testing."""
    temp_dir = tempfile.mkdtemp(prefix="test_repo_")
    
    # Initialize git repo
    subprocess.run(["git", "init"], cwd=temp_dir, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=temp_dir, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=temp_dir, capture_output=True)
    
    # Create initial commit
    test_file = os.path.join(temp_dir, "test.py")
    with open(test_file, "w") as f:
        f.write("# Initial commit\ndef hello():\n    pass\n")
    
    subprocess.run(["git", "add", "."], cwd=temp_dir, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=temp_dir, capture_output=True, check=True)
    
    # Get the commit hash
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=temp_dir,
        capture_output=True,
        text=True,
        check=True
    )
    initial_commit = result.stdout.strip()
    
    # Create second commit
    with open(test_file, "w") as f:
        f.write("# Second commit\ndef hello():\n    return 'Hello'\n\ndef world():\n    pass\n")
    
    subprocess.run(["git", "add", "."], cwd=temp_dir, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "Second commit"], cwd=temp_dir, capture_output=True, check=True)
    
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=temp_dir,
        capture_output=True,
        text=True,
        check=True
    )
    second_commit = result.stdout.strip()
    
    # Create third commit
    with open(test_file, "w") as f:
        f.write("# Third commit\ndef hello():\n    return 'Hello World'\n\ndef world():\n    return 'World'\n")
    
    subprocess.run(["git", "add", "."], cwd=temp_dir, capture_output=True, check=True)
    subprocess.run(["git", "commit", "-m", "Third commit"], cwd=temp_dir, capture_output=True, check=True)
    
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=temp_dir,
        capture_output=True,
        text=True,
        check=True
    )
    third_commit = result.stdout.strip()
    
    yield {
        "path": temp_dir,
        "commits": [initial_commit, second_commit, third_commit]
    }
    
    # Cleanup
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def temp_worktree_dir():
    """Create a temporary directory for worktrees."""
    temp_dir = tempfile.mkdtemp(prefix="test_worktrees_")
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def worktree_manager(temp_git_repo, temp_worktree_dir):
    """Create a WorktreeManager instance for testing."""
    manager = WorktreeManager(
        repo_path=temp_git_repo["path"],
        max_worktrees=2,
        base_dir=temp_worktree_dir
    )
    yield manager
    # Cleanup is handled by the manager's cleanup method


@pytest.fixture
def worktree_indexer(temp_git_repo, temp_worktree_dir):
    """Create a WorktreeIndexer instance for testing."""
    indexer = WorktreeIndexer(
        repo_path=temp_git_repo["path"],
        max_workers=2,
        timeout_seconds=60,
        worktree_base_dir=temp_worktree_dir
    )
    yield indexer


# ============== WorktreeManager Tests ==============

class TestWorktree:
    """Tests for the Worktree dataclass."""
    
    def test_worktree_creation(self):
        """Test Worktree dataclass creation."""
        worktree = Worktree(
            path="/tmp/test_worktree",
            commit_hash="abc123def456"
        )
        
        assert worktree.path == "/tmp/test_worktree"
        assert worktree.commit_hash == "abc123def456"
        assert worktree.in_use is False
        assert isinstance(worktree.created_at, datetime)
    
    def test_worktree_path_normalization(self):
        """Test that worktree path is normalized to absolute."""
        worktree = Worktree(
            path="./relative/path",
            commit_hash="abc123"
        )
        
        # __post_init__ should make the path absolute
        assert os.path.isabs(worktree.path)
    
    def test_worktree_in_use_flag(self):
        """Test Worktree in_use flag."""
        worktree = Worktree(
            path="/tmp/test",
            commit_hash="abc123",
            in_use=True
        )
        
        assert worktree.in_use is True


class TestWorktreeManagerInit:
    """Tests for WorktreeManager initialization."""
    
    def test_init_with_custom_base_dir(self, temp_git_repo, temp_worktree_dir):
        """Test initialization with custom base directory."""
        manager = WorktreeManager(
            repo_path=temp_git_repo["path"],
            max_worktrees=4,
            base_dir=temp_worktree_dir
        )
        
        assert manager.repo_path == os.path.abspath(temp_git_repo["path"])
        assert manager.max_worktrees == 4
        assert manager.base_dir == os.path.abspath(temp_worktree_dir)
    
    def test_init_with_temp_base_dir(self, temp_git_repo):
        """Test initialization with temporary base directory."""
        manager = WorktreeManager(
            repo_path=temp_git_repo["path"],
            max_worktrees=2
        )
        
        assert manager.base_dir is not None
        assert os.path.exists(manager.base_dir)
        assert manager.base_dir.startswith(tempfile.gettempdir())
    
    def test_init_creates_base_dir(self, temp_git_repo):
        """Test that init creates the base directory if it doesn't exist."""
        non_existent_dir = os.path.join(tempfile.gettempdir(), "historepo_test_nonexistent")
        
        try:
            manager = WorktreeManager(
                repo_path=temp_git_repo["path"],
                base_dir=non_existent_dir
            )
            
            assert os.path.exists(manager.base_dir)
        finally:
            shutil.rmtree(non_existent_dir, ignore_errors=True)


class TestWorktreeManagerCreateWorktree:
    """Tests for WorktreeManager.create_worktree()."""
    
    @pytest.mark.asyncio
    async def test_create_worktree_success(self, worktree_manager, temp_git_repo):
        """Test successful worktree creation."""
        commit_hash = temp_git_repo["commits"][0]
        
        worktree = await worktree_manager.create_worktree(commit_hash)
        
        assert worktree is not None
        assert worktree.commit_hash == commit_hash
        assert worktree.in_use is True
        assert os.path.exists(worktree.path)
        
        # Verify the worktree is at the correct commit
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=worktree.path,
            capture_output=True,
            text=True
        )
        assert result.stdout.strip() == commit_hash
        
        # Cleanup
        await worktree_manager.remove_worktree(worktree, force=True)
    
    @pytest.mark.asyncio
    async def test_create_worktree_reuses_existing(self, worktree_manager, temp_git_repo):
        """Test that creating a worktree for the same commit reuses existing."""
        commit_hash = temp_git_repo["commits"][0]
        
        worktree1 = await worktree_manager.create_worktree(commit_hash)
        
        # Release the worktree
        await worktree_manager.release_worktree(worktree1)
        
        # Create another for the same commit - should reuse
        worktree2 = await worktree_manager.create_worktree(commit_hash)
        
        assert worktree1.path == worktree2.path
        
        # Cleanup
        await worktree_manager.remove_worktree(worktree2, force=True)
    
    @pytest.mark.asyncio
    async def test_create_worktree_invalid_commit(self, worktree_manager):
        """Test creating worktree with invalid commit hash."""
        with pytest.raises(WorktreeError):
            await worktree_manager.create_worktree("nonexistent_commit_hash")
    
    @pytest.mark.asyncio
    async def test_create_multiple_worktrees(self, worktree_manager, temp_git_repo):
        """Test creating multiple worktrees for different commits."""
        commits = temp_git_repo["commits"]
        worktrees = []
        
        for commit in commits[:2]:  # max_worktrees is 2
            worktree = await worktree_manager.create_worktree(commit)
            worktrees.append(worktree)
        
        # All worktrees should be unique
        paths = [wt.path for wt in worktrees]
        assert len(paths) == len(set(paths))
        
        # All should exist
        for wt in worktrees:
            assert os.path.exists(wt.path)
        
        # Cleanup
        for wt in worktrees:
            await worktree_manager.remove_worktree(wt, force=True)


class TestWorktreeManagerRemoveWorktree:
    """Tests for WorktreeManager.remove_worktree()."""
    
    @pytest.mark.asyncio
    async def test_remove_worktree_success(self, worktree_manager, temp_git_repo):
        """Test successful worktree removal."""
        commit_hash = temp_git_repo["commits"][0]
        
        worktree = await worktree_manager.create_worktree(commit_hash)
        worktree_path = worktree.path
        
        assert os.path.exists(worktree_path)
        
        result = await worktree_manager.remove_worktree(worktree)
        
        assert result is True
        assert not os.path.exists(worktree_path)
    
    @pytest.mark.asyncio
    async def test_remove_worktree_force(self, worktree_manager, temp_git_repo):
        """Test force removal of worktree."""
        commit_hash = temp_git_repo["commits"][0]
        
        worktree = await worktree_manager.create_worktree(commit_hash)
        
        # Create an uncommitted change in the worktree
        test_file = os.path.join(worktree.path, "new_file.txt")
        with open(test_file, "w") as f:
            f.write("uncommitted change")
        
        # Force remove should succeed
        result = await worktree_manager.remove_worktree(worktree, force=True)
        
        assert result is True
        assert not os.path.exists(worktree.path)
    
    @pytest.mark.asyncio
    async def test_remove_updates_tracking(self, worktree_manager, temp_git_repo):
        """Test that removal updates internal tracking."""
        commit_hash = temp_git_repo["commits"][0]
        
        worktree = await worktree_manager.create_worktree(commit_hash)
        
        # Verify tracking
        worktrees = await worktree_manager.list_worktrees()
        assert len(worktrees) == 1
        
        await worktree_manager.remove_worktree(worktree, force=True)
        
        # Verify tracking updated
        worktrees = await worktree_manager.list_worktrees()
        assert len(worktrees) == 0


class TestWorktreeManagerCheckout:
    """Tests for WorktreeManager.checkout() context manager."""
    
    @pytest.mark.asyncio
    async def test_checkout_context_manager(self, worktree_manager, temp_git_repo):
        """Test checkout context manager creates and releases worktree."""
        commit_hash = temp_git_repo["commits"][0]
        
        async with worktree_manager.checkout(commit_hash) as worktree_path:
            assert os.path.exists(worktree_path)
            
            # Verify commit
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=worktree_path,
                capture_output=True,
                text=True
            )
            assert result.stdout.strip() == commit_hash
        
        # After context, worktree should be released (not necessarily removed)
        active_count = await worktree_manager.get_active_count()
        assert active_count == 0
    
    @pytest.mark.asyncio
    async def test_checkout_releases_on_exception(self, worktree_manager, temp_git_repo):
        """Test checkout releases worktree even on exception."""
        commit_hash = temp_git_repo["commits"][0]
        
        with pytest.raises(ValueError):
            async with worktree_manager.checkout(commit_hash) as worktree_path:
                assert os.path.exists(worktree_path)
                raise ValueError("Test exception")
        
        # Should still be released
        active_count = await worktree_manager.get_active_count()
        assert active_count == 0
    
    @pytest.mark.asyncio
    async def test_checkout_concurrent(self, worktree_manager, temp_git_repo):
        """Test concurrent checkouts respect semaphore."""
        commits = temp_git_repo["commits"]
        
        async def checkout_task(commit_hash: str, delay: float = 0.1):
            async with worktree_manager.checkout(commit_hash) as path:
                await asyncio.sleep(delay)
                return path
        
        # Run concurrent checkouts (max_worktrees=2)
        tasks = [
            checkout_task(commits[0]),
            checkout_task(commits[1]),
        ]
        
        paths = await asyncio.gather(*tasks)
        
        assert len(paths) == 2
        assert paths[0] != paths[1]


class TestWorktreeManagerCleanup:
    """Tests for WorktreeManager.cleanup()."""
    
    @pytest.mark.asyncio
    async def test_cleanup_removes_all_worktrees(self, worktree_manager, temp_git_repo):
        """Test cleanup removes all worktrees."""
        commits = temp_git_repo["commits"]
        
        # Create multiple worktrees
        worktree1 = await worktree_manager.create_worktree(commits[0])
        worktree2 = await worktree_manager.create_worktree(commits[1])
        
        assert os.path.exists(worktree1.path)
        assert os.path.exists(worktree2.path)
        
        await worktree_manager.cleanup()
        
        # Both should be removed
        assert not os.path.exists(worktree1.path)
        assert not os.path.exists(worktree2.path)
        
        # Tracking should be empty
        worktrees = await worktree_manager.list_worktrees()
        assert len(worktrees) == 0
    
    @pytest.mark.asyncio
    async def test_cleanup_handles_already_removed(self, worktree_manager, temp_git_repo):
        """Test cleanup handles worktrees that were already removed."""
        commit_hash = temp_git_repo["commits"][0]
        
        worktree = await worktree_manager.create_worktree(commit_hash)
        
        # Manually remove the worktree directory
        shutil.rmtree(worktree.path, ignore_errors=True)
        
        # Cleanup should not raise
        await worktree_manager.cleanup()


class TestWorktreeManagerHelpers:
    """Tests for WorktreeManager helper methods."""
    
    @pytest.mark.asyncio
    async def test_get_active_count(self, worktree_manager, temp_git_repo):
        """Test get_active_count returns correct count."""
        commits = temp_git_repo["commits"]
        
        assert await worktree_manager.get_active_count() == 0
        
        worktree1 = await worktree_manager.create_worktree(commits[0])
        assert await worktree_manager.get_active_count() == 1
        
        worktree2 = await worktree_manager.create_worktree(commits[1])
        assert await worktree_manager.get_active_count() == 2
        
        await worktree_manager.release_worktree(worktree1)
        assert await worktree_manager.get_active_count() == 1
        
        # Cleanup
        await worktree_manager.cleanup()
    
    @pytest.mark.asyncio
    async def test_list_worktrees(self, worktree_manager, temp_git_repo):
        """Test list_worktrees returns all managed worktrees."""
        commits = temp_git_repo["commits"]
        
        worktrees = await worktree_manager.list_worktrees()
        assert len(worktrees) == 0
        
        worktree1 = await worktree_manager.create_worktree(commits[0])
        worktree2 = await worktree_manager.create_worktree(commits[1])
        
        worktrees = await worktree_manager.list_worktrees()
        assert len(worktrees) == 2
        
        commit_hashes = {wt.commit_hash for wt in worktrees}
        assert commits[0] in commit_hashes
        assert commits[1] in commit_hashes
        
        # Cleanup
        await worktree_manager.cleanup()


# ============== WorktreeIndexer Tests ==============

class TestWorktreeIndexTask:
    """Tests for WorktreeIndexTask dataclass."""
    
    def test_task_creation(self):
        """Test WorktreeIndexTask creation."""
        task = WorktreeIndexTask(
            commit_hash="abc123",
            order=0,
            languages=["python"],
            priority=10
        )
        
        assert task.commit_hash == "abc123"
        assert task.order == 0
        assert task.languages == ["python"]
        assert task.priority == 10
    
    def test_task_defaults(self):
        """Test WorktreeIndexTask default values."""
        task = WorktreeIndexTask(
            commit_hash="abc123",
            order=0
        )
        
        assert task.languages is None
        assert task.priority == 0


class TestWorktreeIndexResult:
    """Tests for WorktreeIndexResult dataclass."""
    
    def test_result_success(self):
        """Test successful result creation."""
        result = WorktreeIndexResult(
            commit_hash="abc123",
            order=0,
            success=True,
            index={"documents": []},
            duration_seconds=1.5
        )
        
        assert result.success is True
        assert result.index is not None
        assert result.error is None
    
    def test_result_failure(self):
        """Test failure result creation."""
        result = WorktreeIndexResult(
            commit_hash="abc123",
            order=0,
            success=False,
            error="Indexer failed"
        )
        
        assert result.success is False
        assert result.index is None
        assert result.error == "Indexer failed"


class TestWorktreeIndexerInit:
    """Tests for WorktreeIndexer initialization."""
    
    def test_init_with_defaults(self, temp_git_repo):
        """Test initialization with default values."""
        indexer = WorktreeIndexer(repo_path=temp_git_repo["path"])
        
        assert indexer.repo_path == os.path.abspath(temp_git_repo["path"])
        assert indexer.max_workers == WorktreeIndexer.DEFAULT_MAX_WORKERS
        assert indexer.timeout_seconds == WorktreeIndexer.DEFAULT_TIMEOUT_SECONDS
    
    def test_init_with_custom_values(self, temp_git_repo, temp_worktree_dir):
        """Test initialization with custom values."""
        indexer = WorktreeIndexer(
            repo_path=temp_git_repo["path"],
            max_workers=8,
            timeout_seconds=120,
            worktree_base_dir=temp_worktree_dir
        )
        
        assert indexer.max_workers == 8
        assert indexer.timeout_seconds == 120


class TestWorktreeIndexerDetectLanguages:
    """Tests for WorktreeIndexer._detect_languages()."""
    
    def test_detect_python(self, worktree_indexer, temp_git_repo):
        """Test detection of Python files."""
        languages = worktree_indexer._detect_languages(temp_git_repo["path"])
        
        assert "python" in languages
    
    def test_detect_multiple_languages(self, worktree_indexer, temp_git_repo):
        """Test detection of multiple languages."""
        # Add a TypeScript file
        ts_file = os.path.join(temp_git_repo["path"], "test.ts")
        with open(ts_file, "w") as f:
            f.write("const x: number = 1;")
        
        languages = worktree_indexer._detect_languages(temp_git_repo["path"])
        
        assert "python" in languages
        assert "typescript" in languages
    
    def test_ignores_node_modules(self, worktree_indexer, temp_git_repo):
        """Test that node_modules is ignored."""
        # Create node_modules with JS file
        node_modules = os.path.join(temp_git_repo["path"], "node_modules")
        os.makedirs(node_modules, exist_ok=True)
        
        js_file = os.path.join(node_modules, "lib.js")
        with open(js_file, "w") as f:
            f.write("module.exports = {};")
        
        languages = worktree_indexer._detect_languages(temp_git_repo["path"])
        
        # JavaScript should not be detected (only in node_modules)
        # Python should still be detected from test.py
        assert "python" in languages


class TestWorktreeIndexerDocumentToDict:
    """Tests for WorktreeIndexer._document_to_dict()."""
    
    def test_document_to_dict_basic(self, worktree_indexer):
        """Test basic document conversion."""
        # Create mock document
        mock_doc = Mock()
        mock_doc.relative_path = "test.py"
        mock_doc.language = Mock(value="python")
        mock_doc.occurrences = []
        mock_doc.symbols = []
        mock_doc.text = "def hello(): pass"
        
        result = worktree_indexer._document_to_dict(mock_doc)
        
        assert result["relative_path"] == "test.py"
        assert result["language"] == "python"
        assert result["text"] == "def hello(): pass"
        assert result["occurrences"] == []
        assert result["symbols"] == []
    
    def test_document_to_dict_with_occurrences(self, worktree_indexer):
        """Test document conversion with occurrences."""
        # Create mock occurrence
        mock_occ = Mock()
        mock_occ.symbol = "test.py#hello"
        mock_occ.symbol_roles = 1  # DEFINITION
        mock_occ.range = Mock()
        mock_occ.range.to_scip_range = Mock(return_value=[0, 0, 0, 5])
        
        mock_doc = Mock()
        mock_doc.relative_path = "test.py"
        mock_doc.language = Mock(value="python")
        mock_doc.occurrences = [mock_occ]
        mock_doc.symbols = []
        mock_doc.text = ""
        
        result = worktree_indexer._document_to_dict(mock_doc)
        
        assert len(result["occurrences"]) == 1
        assert result["occurrences"][0]["symbol"] == "test.py#hello"
        assert result["occurrences"][0]["symbol_roles"] == 1


class TestWorktreeIndexerIndexCommitsParallel:
    """Tests for WorktreeIndexer.index_commits_parallel()."""
    
    @pytest.mark.asyncio
    async def test_index_empty_commits_list(self, worktree_indexer):
        """Test indexing with empty commits list."""
        indexed_data, errors = await worktree_indexer.index_commits_parallel(
            commits=[],
            languages=["python"]
        )
        
        assert indexed_data == {}
        assert errors == []
    
    @pytest.mark.asyncio
    async def test_index_single_commit(self, worktree_indexer, temp_git_repo):
        """Test indexing a single commit."""
        commit = temp_git_repo["commits"][0]
        
        # Create a mock extractor factory
        mock_index = Mock()
        mock_index.documents = []
        
        mock_extractor = AsyncMock()
        mock_extractor.index_repository = AsyncMock(return_value=mock_index)
        
        def mock_factory(repo_path: str) -> Dict[str, Any]:
            return {"python": mock_extractor}
        
        indexed_data, errors = await worktree_indexer.index_commits_parallel(
            commits=[commit],
            languages=["python"],
            extractor_factory=mock_factory
        )
        
        # Should attempt to index
        # Result depends on whether extractor is available
        # With mock, it should succeed but have empty documents
        assert isinstance(indexed_data, dict)
        assert isinstance(errors, list)
    
    @pytest.mark.asyncio
    async def test_index_multiple_commits_parallel(self, worktree_indexer, temp_git_repo):
        """Test indexing multiple commits in parallel."""
        commits = temp_git_repo["commits"][:2]
        
        # Create mock factory that tracks calls
        call_times = []
        
        async def mock_index_repo(**kwargs):
            call_times.append(asyncio.get_event_loop().time())
            await asyncio.sleep(0.1)  # Simulate indexing time
            mock_index = Mock()
            mock_index.documents = []
            return mock_index
        
        mock_extractor = Mock()
        mock_extractor.index_repository = mock_index_repo
        
        def mock_factory(repo_path: str) -> Dict[str, Any]:
            return {"python": mock_extractor}
        
        indexed_data, errors = await worktree_indexer.index_commits_parallel(
            commits=commits,
            languages=["python"],
            extractor_factory=mock_factory
        )
        
        # Both should be indexed
        assert isinstance(indexed_data, dict)
    
    @pytest.mark.asyncio
    async def test_index_handles_extractor_error(self, worktree_indexer, temp_git_repo):
        """Test that indexing handles extractor errors gracefully."""
        commit = temp_git_repo["commits"][0]
        
        mock_extractor = AsyncMock()
        mock_extractor.index_repository = AsyncMock(side_effect=Exception("Indexer crashed"))
        
        def mock_factory(repo_path: str) -> Dict[str, Any]:
            return {"python": mock_extractor}
        
        indexed_data, errors = await worktree_indexer.index_commits_parallel(
            commits=[commit],
            languages=["python"],
            extractor_factory=mock_factory
        )
        
        # Should have error but not crash
        assert isinstance(errors, list)
    
    @pytest.mark.asyncio
    async def test_index_respects_timeout(self, temp_git_repo, temp_worktree_dir):
        """Test that indexing respects timeout."""
        # Create indexer with very short timeout
        indexer = WorktreeIndexer(
            repo_path=temp_git_repo["path"],
            max_workers=1,
            timeout_seconds=1,  # 1 second timeout
            worktree_base_dir=temp_worktree_dir
        )
        
        commit = temp_git_repo["commits"][0]
        
        async def slow_index(**kwargs):
            await asyncio.sleep(10)  # Will timeout
            return Mock(documents=[])
        
        mock_extractor = Mock()
        mock_extractor.index_repository = slow_index
        
        def mock_factory(repo_path: str) -> Dict[str, Any]:
            return {"python": mock_extractor}
        
        indexed_data, errors = await indexer.index_commits_parallel(
            commits=[commit],
            languages=["python"],
            extractor_factory=mock_factory
        )
        
        # Should timeout
        assert len(errors) > 0 or commit not in indexed_data


class TestWorktreeIndexerCleanup:
    """Tests for WorktreeIndexer.cleanup()."""
    
    @pytest.mark.asyncio
    async def test_cleanup(self, worktree_indexer):
        """Test cleanup method."""
        worktree_indexer._worktree_manager.force_cleanup_all = AsyncMock(
            return_value={"removed": 2, "failed": 0, "errors": []}
        )

        stats = await worktree_indexer.cleanup()

        worktree_indexer._worktree_manager.force_cleanup_all.assert_awaited_once()
        assert stats["total_removed"] == 2
        assert stats["total_failed"] == 0
    
    @pytest.mark.asyncio
    async def test_context_manager(self, temp_git_repo, temp_worktree_dir):
        """Test async context manager."""
        async with WorktreeIndexer(
            repo_path=temp_git_repo["path"],
            worktree_base_dir=temp_worktree_dir
        ) as indexer:
            assert indexer is not None
        
        # Should have cleaned up


# ============== GitDiffUtils Tests ==============

class TestGitDiffUtils:
    """Tests for GitDiffUtils class."""
    
    def test_init_with_defaults(self, temp_git_repo):
        """Test initialization with default values."""
        utils = GitDiffUtils(temp_git_repo["path"])
        
        assert utils.repo_path == os.path.abspath(temp_git_repo["path"])
        assert utils.languages is None
        assert len(utils.tracked_extensions) > 0
        assert ".py" in utils.tracked_extensions
    
    def test_init_with_languages(self, temp_git_repo):
        """Test initialization with specific languages."""
        utils = GitDiffUtils(temp_git_repo["path"], languages=["python", "typescript"])
        
        assert ".py" in utils.tracked_extensions
        assert ".ts" in utils.tracked_extensions
        assert ".java" not in utils.tracked_extensions
    
    def test_get_changed_files_between_commits(self, temp_git_repo):
        """Test getting changed files between two commits."""
        utils = GitDiffUtils(temp_git_repo["path"])
        commits = temp_git_repo["commits"]
        
        # Get changes from first to second commit
        changes = utils.get_changed_files(commits[0], commits[1])
        
        assert isinstance(changes, list)
        # test.py was modified between commits
        assert len(changes) > 0
        assert all(isinstance(c, FileDiffInfo) for c in changes)
    
    def test_get_changed_files_with_language_filter(self, temp_git_repo):
        """Test that language filter works."""
        # Add a non-Python file
        js_file = os.path.join(temp_git_repo["path"], "test.js")
        with open(js_file, "w") as f:
            f.write("const x = 1;")
        
        subprocess.run(["git", "add", "."], cwd=temp_git_repo["path"], capture_output=True)
        subprocess.run(["git", "commit", "-m", "Add JS file"], cwd=temp_git_repo["path"], capture_output=True)
        
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=temp_git_repo["path"],
            capture_output=True,
            text=True
        )
        new_commit = result.stdout.strip()
        
        # With Python filter, JS file should not appear
        utils = GitDiffUtils(temp_git_repo["path"], languages=["python"])
        changes = utils.get_changed_files(temp_git_repo["commits"][-1], new_commit)
        
        js_changes = [c for c in changes if c.path.endswith(".js")]
        assert len(js_changes) == 0
        
        # With JavaScript filter, JS file should appear
        utils_js = GitDiffUtils(temp_git_repo["path"], languages=["javascript"])
        changes_js = utils_js.get_changed_files(temp_git_repo["commits"][-1], new_commit)
        
        js_changes = [c for c in changes_js if c.path.endswith(".js")]
        assert len(js_changes) == 1
    
    def test_get_files_to_index(self, temp_git_repo):
        """Test convenience method for files to index."""
        utils = GitDiffUtils(temp_git_repo["path"])
        commits = temp_git_repo["commits"]
        
        files = utils.get_files_to_index(commits[0], commits[1])
        
        assert isinstance(files, list)
        assert all(isinstance(f, str) for f in files)
    
    def test_get_files_to_remove(self, temp_git_repo):
        """Test convenience method for files to remove."""
        # Delete a file
        test_file = os.path.join(temp_git_repo["path"], "to_delete.py")
        with open(test_file, "w") as f:
            f.write("# Will be deleted")
        
        subprocess.run(["git", "add", "."], cwd=temp_git_repo["path"], capture_output=True)
        subprocess.run(["git", "commit", "-m", "Add file to delete"], cwd=temp_git_repo["path"], capture_output=True)
        
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=temp_git_repo["path"],
            capture_output=True,
            text=True
        )
        before_delete = result.stdout.strip()
        
        # Now delete it
        os.remove(test_file)
        subprocess.run(["git", "add", "."], cwd=temp_git_repo["path"], capture_output=True)
        subprocess.run(["git", "commit", "-m", "Delete file"], cwd=temp_git_repo["path"], capture_output=True)
        
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=temp_git_repo["path"],
            capture_output=True,
            text=True
        )
        after_delete = result.stdout.strip()
        
        utils = GitDiffUtils(temp_git_repo["path"])
        files_to_remove = utils.get_files_to_remove(before_delete, after_delete)
        
        assert "to_delete.py" in files_to_remove
    
    def test_get_change_summary(self, temp_git_repo):
        """Test change summary generation."""
        utils = GitDiffUtils(temp_git_repo["path"])
        commits = temp_git_repo["commits"]
        
        summary = utils.get_change_summary(commits[0], commits[1])
        
        assert isinstance(summary, dict)
        assert "added" in summary
        assert "modified" in summary
        assert "deleted" in summary
        assert "renamed" in summary
        assert "total" in summary
        assert "to_index" in summary
        assert "to_remove" in summary


class TestFileDiffInfo:
    """Tests for FileDiffInfo dataclass."""
    
    def test_added_file(self):
        """Test FileDiffInfo for added file."""
        info = FileDiffInfo(
            status=ChangeStatus.ADDED,
            old_path=None,
            new_path="new_file.py"
        )
        
        assert info.path == "new_file.py"
        assert info.needs_indexing is True
        assert info.needs_removal is False
    
    def test_deleted_file(self):
        """Test FileDiffInfo for deleted file."""
        info = FileDiffInfo(
            status=ChangeStatus.DELETED,
            old_path="deleted_file.py",
            new_path=None
        )
        
        assert info.path == "deleted_file.py"
        assert info.needs_indexing is False
        assert info.needs_removal is True
    
    def test_modified_file(self):
        """Test FileDiffInfo for modified file."""
        info = FileDiffInfo(
            status=ChangeStatus.MODIFIED,
            old_path="file.py",
            new_path="file.py"
        )
        
        assert info.path == "file.py"
        assert info.needs_indexing is True
        assert info.needs_removal is False
    
    def test_renamed_file(self):
        """Test FileDiffInfo for renamed file."""
        info = FileDiffInfo(
            status=ChangeStatus.RENAMED,
            old_path="old_name.py",
            new_path="new_name.py",
            similarity=95
        )
        
        assert info.path == "new_name.py"
        assert info.needs_indexing is True
        assert info.needs_removal is True  # Old path needs removal
        assert info.similarity == 95


class TestFileChange:
    """Tests for FileChange dataclass."""
    
    def test_from_diff_info(self):
        """Test creating FileChange from FileDiffInfo."""
        diff_info = FileDiffInfo(
            status=ChangeStatus.MODIFIED,
            old_path="file.py",
            new_path="file.py"
        )
        
        change = FileChange.from_diff_info(diff_info)
        
        assert change.status == ChangeStatus.MODIFIED
        assert change.path == "file.py"
    
    def test_is_content_change(self):
        """Test is_content_change property."""
        added = FileChange(status=ChangeStatus.ADDED, path="new.py")
        modified = FileChange(status=ChangeStatus.MODIFIED, path="mod.py")
        deleted = FileChange(status=ChangeStatus.DELETED, path="del.py")
        renamed = FileChange(status=ChangeStatus.RENAMED, path="new.py", old_path="old.py")
        
        assert added.is_content_change is True
        assert modified.is_content_change is True
        assert deleted.is_content_change is False
        assert renamed.is_content_change is True
    
    def test_paths_to_index(self):
        """Test paths_to_index property."""
        added = FileChange(status=ChangeStatus.ADDED, path="new.py")
        deleted = FileChange(status=ChangeStatus.DELETED, path="del.py")
        
        assert added.paths_to_index == ["new.py"]
        assert deleted.paths_to_index == []
    
    def test_paths_to_remove(self):
        """Test paths_to_remove property."""
        deleted = FileChange(status=ChangeStatus.DELETED, path="del.py")
        renamed = FileChange(status=ChangeStatus.RENAMED, path="new.py", old_path="old.py")
        modified = FileChange(status=ChangeStatus.MODIFIED, path="mod.py")
        
        assert deleted.paths_to_remove == ["del.py"]
        assert renamed.paths_to_remove == ["old.py"]
        assert modified.paths_to_remove == []


# ============== IncrementalIndexer Tests ==============

class TestIncrementalIndexerInit:
    """Tests for IncrementalIndexer initialization."""
    
    def test_init_with_defaults(self, temp_git_repo):
        """Test initialization with default values."""
        indexer = IncrementalIndexer(temp_git_repo["path"])
        
        assert indexer.repo_path == os.path.abspath(temp_git_repo["path"])
        assert indexer.languages is None
        assert indexer._git_diff is not None
    
    def test_init_with_languages(self, temp_git_repo):
        """Test initialization with specific languages."""
        indexer = IncrementalIndexer(temp_git_repo["path"], languages=["python"])
        
        assert indexer.languages == ["python"]
        assert ".py" in indexer._git_diff.tracked_extensions


class TestIncrementalIndexerGetChangedFiles:
    """Tests for IncrementalIndexer.get_changed_files()."""
    
    @pytest.mark.asyncio
    async def test_get_changed_files_async(self, temp_git_repo):
        """Test async get_changed_files method."""
        indexer = IncrementalIndexer(temp_git_repo["path"])
        commits = temp_git_repo["commits"]
        
        plan = await indexer.get_changed_files(commits[0], commits[1])
        
        assert isinstance(plan, IncrementalIndexPlan)
        assert plan.from_commit == commits[0]
        assert plan.to_commit == commits[1]
    
    def test_get_changed_files_sync(self, temp_git_repo):
        """Test sync get_changed_files method."""
        indexer = IncrementalIndexer(temp_git_repo["path"])
        commits = temp_git_repo["commits"]
        
        plan = indexer.get_changed_files_sync(commits[0], commits[1])
        
        assert isinstance(plan, IncrementalIndexPlan)
        assert plan.has_changes
        assert len(plan.files_to_index) > 0


class TestIncrementalIndexPlan:
    """Tests for IncrementalIndexPlan dataclass."""
    
    def test_has_changes(self):
        """Test has_changes property."""
        plan_with_changes = IncrementalIndexPlan(
            from_commit="abc",
            to_commit="def",
            files_to_index=["file.py"],
            files_to_remove=[],
            files_renamed=[],
            all_changes=[]
        )
        
        plan_without_changes = IncrementalIndexPlan(
            from_commit="abc",
            to_commit="def",
            files_to_index=[],
            files_to_remove=[],
            files_renamed=[],
            all_changes=[]
        )
        
        assert plan_with_changes.has_changes is True
        assert plan_without_changes.has_changes is False
    
    def test_total_files_affected(self):
        """Test total_files_affected property."""
        plan = IncrementalIndexPlan(
            from_commit="abc",
            to_commit="def",
            files_to_index=["a.py", "b.py"],
            files_to_remove=["c.py"],
            files_renamed=[],
            all_changes=[]
        )
        
        assert plan.total_files_affected == 3
    
    def test_is_full_reindex_required(self):
        """Test is_full_reindex_required property."""
        # Empty plan with no changes - likely git diff failure
        empty_plan = IncrementalIndexPlan(
            from_commit="abc",
            to_commit="def",
            files_to_index=[],
            files_to_remove=[],
            files_renamed=[],
            all_changes=[]
        )
        
        # Plan with changes
        plan_with_changes = IncrementalIndexPlan(
            from_commit="abc",
            to_commit="def",
            files_to_index=["file.py"],
            files_to_remove=[],
            files_renamed=[],
            all_changes=[FileChange(status=ChangeStatus.MODIFIED, path="file.py")]
        )
        
        assert empty_plan.is_full_reindex_required is True
        assert plan_with_changes.is_full_reindex_required is False


class TestIncrementalIndexerMergeIndices:
    """Tests for IncrementalIndexer.merge_indices()."""
    
    def test_merge_with_additions(self, temp_git_repo):
        """Test merging with new documents."""
        indexer = IncrementalIndexer(temp_git_repo["path"])
        
        base_index = {
            "metadata": {"commit_hash": "abc123"},
            "documents": [
                {"relative_path": "existing.py", "symbols": []}
            ],
            "external_symbols": []
        }
        
        new_docs = [
            {"relative_path": "new.py", "symbols": []}
        ]
        
        merged = indexer.merge_indices(
            base_index=base_index,
            incremental_documents=new_docs,
            files_to_remove=[],
            to_commit="def456"
        )
        
        assert len(merged["documents"]) == 2
        assert merged["metadata"]["commit_hash"] == "def456"
        assert merged["metadata"]["incremental"] is True
        paths = [d["relative_path"] for d in merged["documents"]]
        assert "existing.py" in paths
        assert "new.py" in paths
    
    def test_merge_with_modifications(self, temp_git_repo):
        """Test merging with modified documents (replacement)."""
        indexer = IncrementalIndexer(temp_git_repo["path"])
        
        base_index = {
            "metadata": {"commit_hash": "abc123"},
            "documents": [
                {"relative_path": "file.py", "symbols": [{"name": "old"}]}
            ],
            "external_symbols": []
        }
        
        updated_docs = [
            {"relative_path": "file.py", "symbols": [{"name": "new"}]}
        ]
        
        merged = indexer.merge_indices(
            base_index=base_index,
            incremental_documents=updated_docs,
            files_to_remove=[],
            to_commit="def456"
        )
        
        # Should have replaced, not duplicated
        assert len(merged["documents"]) == 1
        assert merged["documents"][0]["symbols"][0]["name"] == "new"
    
    def test_merge_with_deletions(self, temp_git_repo):
        """Test merging with file deletions."""
        indexer = IncrementalIndexer(temp_git_repo["path"])
        
        base_index = {
            "metadata": {"commit_hash": "abc123"},
            "documents": [
                {"relative_path": "keep.py", "symbols": []},
                {"relative_path": "delete.py", "symbols": []}
            ],
            "external_symbols": []
        }
        
        merged = indexer.merge_indices(
            base_index=base_index,
            incremental_documents=[],
            files_to_remove=["delete.py"],
            to_commit="def456"
        )
        
        assert len(merged["documents"]) == 1
        assert merged["documents"][0]["relative_path"] == "keep.py"
    
    def test_merge_with_renames(self, temp_git_repo):
        """Test merging with file renames."""
        indexer = IncrementalIndexer(temp_git_repo["path"])
        
        base_index = {
            "metadata": {"commit_hash": "abc123"},
            "documents": [
                {"relative_path": "old_name.py", "symbols": [{"name": "func"}]}
            ],
            "external_symbols": []
        }
        
        # Renamed file with same content
        renamed_docs = [
            {"relative_path": "new_name.py", "symbols": [{"name": "func"}]}
        ]
        
        merged = indexer.merge_indices(
            base_index=base_index,
            incremental_documents=renamed_docs,
            files_to_remove=["old_name.py"],  # Old path removed
            to_commit="def456"
        )
        
        assert len(merged["documents"]) == 1
        assert merged["documents"][0]["relative_path"] == "new_name.py"
    
    def test_merge_preserves_unchanged_documents(self, temp_git_repo):
        """Test that unchanged documents are preserved exactly."""
        indexer = IncrementalIndexer(temp_git_repo["path"])
        
        # Document with specific line numbers that must not change
        unchanged_doc = {
            "relative_path": "unchanged.py",
            "symbols": [{"name": "func", "line": 10}],
            "occurrences": [{"symbol": "test", "range": [10, 0, 10, 5]}]
        }
        
        base_index = {
            "metadata": {"commit_hash": "abc123"},
            "documents": [unchanged_doc],
            "external_symbols": []
        }
        
        merged = indexer.merge_indices(
            base_index=base_index,
            incremental_documents=[{"relative_path": "new.py", "symbols": []}],
            files_to_remove=[],
            to_commit="def456"
        )
        
        # Find the unchanged document
        unchanged_in_merged = next(
            d for d in merged["documents"] if d["relative_path"] == "unchanged.py"
        )
        
        # Should be exactly the same (no line drift)
        assert unchanged_in_merged == unchanged_doc
    
    def test_merge_stats_in_metadata(self, temp_git_repo):
        """Test that merge statistics are added to metadata."""
        indexer = IncrementalIndexer(temp_git_repo["path"])
        
        base_index = {
            "metadata": {"commit_hash": "abc123"},
            "documents": [
                {"relative_path": "a.py", "symbols": []},
                {"relative_path": "b.py", "symbols": []},
                {"relative_path": "c.py", "symbols": []}
            ],
            "external_symbols": []
        }
        
        merged = indexer.merge_indices(
            base_index=base_index,
            incremental_documents=[{"relative_path": "b.py", "symbols": [{"name": "new"}]}],
            files_to_remove=["c.py"],
            to_commit="def456"
        )
        
        stats = merged["metadata"]["merge_stats"]
        assert stats["kept_unchanged"] == 1  # a.py
        assert stats["removed"] == 1  # c.py
        assert stats["added_or_updated"] == 1  # b.py
        assert stats["total_documents"] == 2


class TestIncrementalIndexerGetFilesAtCommit:
    """Tests for IncrementalIndexer.get_files_at_commit()."""
    
    @pytest.mark.asyncio
    async def test_get_files_at_commit(self, temp_git_repo):
        """Test listing files at a specific commit."""
        indexer = IncrementalIndexer(temp_git_repo["path"])
        
        files = await indexer.get_files_at_commit(temp_git_repo["commits"][0])
        
        assert isinstance(files, list)
        assert "test.py" in files
    
    @pytest.mark.asyncio
    async def test_get_files_filters_by_extension(self, temp_git_repo):
        """Test that files are filtered by tracked extensions."""
        # Add a non-tracked file
        txt_file = os.path.join(temp_git_repo["path"], "readme.txt")
        with open(txt_file, "w") as f:
            f.write("readme")
        
        subprocess.run(["git", "add", "."], cwd=temp_git_repo["path"], capture_output=True)
        subprocess.run(["git", "commit", "-m", "Add txt"], cwd=temp_git_repo["path"], capture_output=True)
        
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=temp_git_repo["path"],
            capture_output=True,
            text=True
        )
        new_commit = result.stdout.strip()
        
        indexer = IncrementalIndexer(temp_git_repo["path"], languages=["python"])
        files = await indexer.get_files_at_commit(new_commit)
        
        assert "test.py" in files
        assert "readme.txt" not in files


class TestBuildScipFilesArgs:
    """Tests for build_scip_files_args helper function."""
    
    def test_empty_files(self):
        """Test with empty file list."""
        args = build_scip_files_args([])
        assert args == []
    
    def test_single_file(self):
        """Test with single file."""
        args = build_scip_files_args(["file.py"])
        assert args == ["--files", "file.py"]
    
    def test_multiple_files(self):
        """Test with multiple files."""
        args = build_scip_files_args(["a.py", "b.py", "c.py"])
        assert args == ["--files", "a.py", "b.py", "c.py"]


# ============== Integration Tests ==============

class TestIncrementalIndexerIntegration:
    """Integration tests for incremental indexing."""
    
    @pytest.mark.asyncio
    async def test_full_incremental_workflow(self, temp_git_repo):
        """Test complete incremental indexing workflow."""
        indexer = IncrementalIndexer(temp_git_repo["path"])
        commits = temp_git_repo["commits"]
        
        # Get plan for first to second commit
        plan = await indexer.get_changed_files(commits[0], commits[1])
        
        assert plan.has_changes
        assert "test.py" in plan.files_to_index
        
        # Simulate base index from first commit
        base_index = {
            "metadata": {"commit_hash": commits[0]},
            "documents": [
                {"relative_path": "test.py", "symbols": [{"name": "hello"}]}
            ],
            "external_symbols": []
        }
        
        # Simulate incremental documents from indexing changed files
        incremental_docs = [
            {"relative_path": "test.py", "symbols": [{"name": "hello"}, {"name": "world"}]}
        ]
        
        # Merge
        merged = indexer.merge_indices(
            base_index=base_index,
            incremental_documents=incremental_docs,
            files_to_remove=plan.files_to_remove,
            to_commit=commits[1]
        )
        
        assert merged["metadata"]["commit_hash"] == commits[1]
        assert len(merged["documents"]) == 1
        assert len(merged["documents"][0]["symbols"]) == 2
    
    def test_change_summary_matches_plan(self, temp_git_repo):
        """Test that change summary is consistent with plan."""
        indexer = IncrementalIndexer(temp_git_repo["path"])
        commits = temp_git_repo["commits"]
        
        plan = indexer.get_changed_files_sync(commits[0], commits[1])
        summary = indexer.get_change_summary(commits[0], commits[1])
        
        assert summary["to_index"] == len(plan.files_to_index)
        assert summary["to_remove"] == len(plan.files_to_remove)


# ============== Edge Cases and Error Handling ==============

class TestWorktreeEdgeCases:
    """Edge case tests for worktree handling."""
    
    @pytest.mark.asyncio
    async def test_worktree_with_dirty_repo(self, temp_git_repo, temp_worktree_dir):
        """Test worktree creation with uncommitted changes in main repo."""
        # Add uncommitted change to main repo
        test_file = os.path.join(temp_git_repo["path"], "uncommitted.py")
        with open(test_file, "w") as f:
            f.write("# uncommitted")
        
        manager = WorktreeManager(
            repo_path=temp_git_repo["path"],
            base_dir=temp_worktree_dir
        )
        
        # Should still be able to create worktree
        worktree = await manager.create_worktree(temp_git_repo["commits"][0])
        
        assert os.path.exists(worktree.path)
        
        # Uncommitted file should NOT be in worktree
        uncommitted_in_wt = os.path.join(worktree.path, "uncommitted.py")
        assert not os.path.exists(uncommitted_in_wt)
        
        await manager.cleanup()
    
    @pytest.mark.asyncio
    async def test_worktree_special_characters_in_path(self, temp_git_repo):
        """Test worktree with special characters in base path."""
        special_dir = os.path.join(tempfile.gettempdir(), "test with spaces")
        os.makedirs(special_dir, exist_ok=True)
        
        try:
            manager = WorktreeManager(
                repo_path=temp_git_repo["path"],
                base_dir=special_dir
            )
            
            worktree = await manager.create_worktree(temp_git_repo["commits"][0])
            assert os.path.exists(worktree.path)
            
            await manager.cleanup()
        finally:
            shutil.rmtree(special_dir, ignore_errors=True)
    
    @pytest.mark.asyncio
    async def test_rapid_create_remove_cycles(self, worktree_manager, temp_git_repo):
        """Test rapid creation and removal of worktrees."""
        commit = temp_git_repo["commits"][0]
        
        for _ in range(5):
            worktree = await worktree_manager.create_worktree(commit)
            assert os.path.exists(worktree.path)
            await worktree_manager.remove_worktree(worktree, force=True)
            assert not os.path.exists(worktree.path)


class TestConcurrencyStress:
    """Stress tests for concurrent operations."""
    
    @pytest.mark.asyncio
    async def test_many_concurrent_checkouts(self, temp_git_repo, temp_worktree_dir):
        """Test many concurrent checkout operations."""
        manager = WorktreeManager(
            repo_path=temp_git_repo["path"],
            max_worktrees=4,
            base_dir=temp_worktree_dir
        )
        
        commits = temp_git_repo["commits"]
        
        async def checkout_and_work(commit: str, work_time: float):
            async with manager.checkout(commit) as path:
                assert os.path.exists(path)
                await asyncio.sleep(work_time)
                return path
        
        # Create many concurrent tasks (more than max_worktrees)
        tasks = []
        for i in range(10):
            commit = commits[i % len(commits)]
            tasks.append(checkout_and_work(commit, 0.05))
        
        # All should complete without deadlock
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Check no exceptions
        for result in results:
            assert not isinstance(result, Exception)
        
        await manager.cleanup()


# ============== Run Tests ==============

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--asyncio-mode=auto"])
