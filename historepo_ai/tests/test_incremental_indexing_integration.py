"""
Tests for incremental indexing integration.

Validates that the incremental indexing plan is properly built and used
when indexing commits.
"""
import pytest
from unittest.mock import Mock, AsyncMock, patch, MagicMock
from services.temporal.temporal_scip_service import TemporalSCIPService


@pytest.mark.asyncio
async def test_incremental_plan_is_built_when_worktrees_enabled():
    """Test that incremental plan is built when use_worktrees=True."""
    
    # Mock dependencies
    git_service = Mock()
    git_service.repo.working_dir = "/test/repo"
    
    scip_service = Mock()
    llm_service = Mock()
    store = Mock()
    store.get_index = AsyncMock(return_value=None)
    store.save_index = AsyncMock(return_value=True)
    
    # Create service with worktrees enabled
    service = TemporalSCIPService(
        repo_path="/test/repo",
        git_service=git_service,
        scip_service=scip_service,
        llm_service=llm_service,
        store=store,
        use_worktrees=True
    )
    
    # Mock the incremental methods
    mock_plan = [
        {
            "commit_hash": "abc123",
            "base_commit": None,
            "base_index": None,
            "changed_files": [],
            "is_incremental": False
        }
    ]
    
    with patch.object(service, '_build_incremental_indexing_plan', new_callable=AsyncMock) as mock_build_plan, \
         patch.object(service, '_index_with_worktrees_incremental', new_callable=AsyncMock) as mock_index_incremental:
        
        mock_build_plan.return_value = mock_plan
        mock_index_incremental.return_value = ({"abc123": {"documents": []}}, [])
        
        # Call _index_all_commits_parallel with uncached commits
        result = await service._index_all_commits_parallel(
            commits=["abc123"],
            languages=["python"],
            errors=[],
            progress_callback=None
        )
        
        # Verify incremental plan was built
        mock_build_plan.assert_called_once()
        
        # Verify incremental indexer was called with the plan
        mock_index_incremental.assert_called_once()
        call_args = mock_index_incremental.call_args
        # The first positional arg is indexing_plan
        assert call_args[0][0] == mock_plan  # indexing_plan
        assert call_args[0][1] == ["python"]  # languages


@pytest.mark.asyncio
async def test_nearest_cached_ancestor_detection():
    """Test that _find_nearest_cached_ancestor finds the closest cached commit."""
    
    git_service = Mock()
    git_service.repo.working_dir = "/test/repo"
    
    service = TemporalSCIPService(
        repo_path="/test/repo",
        git_service=git_service,
        scip_service=Mock(),
        llm_service=Mock(),
        store=Mock(),
        use_worktrees=True
    )
    
    # Mock git rev-list to return ancestors in reverse chronological order
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = Mock(
            returncode=0,
            stdout=b"parent1\nparent2\nparent3\n"
        )
        
        cached_set = {"parent2", "parent4"}
        
        result = service._find_nearest_cached_ancestor("child", cached_set)
        
        # Should return parent2 (first match in ancestor list)
        assert result == "parent2"
        
        # Verify git rev-list was called correctly
        mock_run.assert_called_once()
        call_args = mock_run.call_args[0][0]
        assert "git" in call_args
        assert "rev-list" in call_args


@pytest.mark.asyncio
async def test_incremental_plan_includes_base_commit_info():
    """Test that incremental plan includes base commit and changed files."""
    
    git_service = Mock()
    git_service.repo.working_dir = "/test/repo"
    
    scip_service = Mock()
    store = Mock()
    
    service = TemporalSCIPService(
        repo_path="/test/repo",
        git_service=git_service,
        scip_service=scip_service,
        llm_service=Mock(),
        store=store,
        use_worktrees=True
    )
    
    # Mock cached commits
    cached_commits = {
        "base123": Mock(index={"documents": []})
    }
    
    uncached_commits = ["new456"]
    
    # Mock the helper methods
    with patch.object(service, '_find_nearest_cached_ancestor') as mock_find, \
         patch.object(service._git_diff_utils, 'get_changed_files') as mock_get_changed:
        
        mock_find.return_value = "base123"
        mock_get_changed.return_value = [
            Mock(path="file1.py", status="MODIFIED"),
            Mock(path="file2.py", status="ADDED")
        ]
        
        plan = await service._build_incremental_indexing_plan(
            uncached_commits, cached_commits, ["python"]
        )
        
        # Verify plan structure
        assert len(plan) == 1
        assert plan[0]["commit_hash"] == "new456"
        assert plan[0]["base_commit"] == "base123"
        assert plan[0]["is_incremental"] is True
        assert len(plan[0]["changed_files"]) == 2


@pytest.mark.asyncio
async def test_fallback_to_sequential_when_no_cached_ancestor():
    """Test that full indexing is used when no cached ancestor is found."""
    
    git_service = Mock()
    git_service.repo.working_dir = "/test/repo"
    
    service = TemporalSCIPService(
        repo_path="/test/repo",
        git_service=git_service,
        scip_service=Mock(),
        llm_service=Mock(),
        store=Mock(),
        use_worktrees=True
    )
    
    cached_commits = {}
    uncached_commits = ["new456"]
    
    with patch.object(service, '_find_nearest_cached_ancestor') as mock_find:
        mock_find.return_value = None  # No cached ancestor found
        
        plan = await service._build_incremental_indexing_plan(
            uncached_commits, cached_commits, ["python"]
        )
        
        # Verify full indexing is planned
        assert len(plan) == 1
        assert plan[0]["commit_hash"] == "new456"
        assert plan[0]["base_commit"] is None
        assert plan[0]["is_incremental"] is False
        assert plan[0]["changed_files"] == []


@pytest.mark.asyncio
async def test_worktrees_disabled_uses_sequential_fallback():
    """Test that incremental methods are not called when worktrees disabled."""
    
    git_service = Mock()
    git_service.repo.working_dir = "/test/repo"
    
    store = Mock()
    store.get_index = AsyncMock(return_value=None)
    
    # Create service with worktrees DISABLED
    service = TemporalSCIPService(
        repo_path="/test/repo",
        git_service=git_service,
        scip_service=Mock(),
        llm_service=Mock(),
        store=store,
        use_worktrees=False  # Disabled
    )
    
    with patch.object(service, '_build_incremental_indexing_plan', new_callable=AsyncMock) as mock_build_plan, \
         patch.object(service, '_index_with_worktrees_incremental', new_callable=AsyncMock) as mock_index_incremental, \
         patch.object(service, '_index_sequential_fallback', new_callable=AsyncMock) as mock_sequential:
        
        mock_sequential.return_value = ({}, [])
        
        await service._index_all_commits_parallel(
            commits=["abc123"],
            languages=["python"],
            errors=[],
            progress_callback=None
        )
        
        # Verify incremental methods were NOT called
        mock_build_plan.assert_not_called()
        mock_index_incremental.assert_not_called()
        
        # Verify sequential fallback was called
        mock_sequential.assert_called_once()
