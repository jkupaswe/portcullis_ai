import pytest
from unittest.mock import Mock

from services.temporal.cancellation import AnalysisCancelled
from services.temporal.temporal_scip_service import TemporalSCIPService


@pytest.mark.asyncio
async def test_analyze_repository_respects_cancel_check():
    git_service = Mock()
    git_service.repo = Mock()
    git_service.repo.working_dir = "/tmp/repo"

    scip_service = Mock()

    service = TemporalSCIPService(
        repo_path="/tmp/repo",
        git_service=git_service,
        scip_service=scip_service,
        use_worktrees=False
    )

    with pytest.raises(AnalysisCancelled):
        await service.analyze_repository(cancel_check=lambda: True)
