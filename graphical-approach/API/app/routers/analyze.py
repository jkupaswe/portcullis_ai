"""POST /analyze – trigger a Portcullis analysis job."""

from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import verify_token
from app.config import Settings, get_settings
from app.models import AnalyzeRequest, AnalyzeResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/analyze",
    response_model=AnalyzeResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(verify_token)],
    summary="Trigger a Portcullis code analysis job",
)
async def analyze(
    body: AnalyzeRequest,
    settings: Settings = Depends(get_settings),
) -> AnalyzeResponse:
    """Accept a repository for analysis.

    In **production** mode the endpoint triggers a Cloud Run Job and returns
    the execution ID immediately.

    In **local** mode the engine is invoked synchronously in-process and a
    generated run ID is returned.
    """
    # ── Validate ──────────────────────────────────────────────────────
    if "/" not in body.repository or len(body.repository.split("/")) != 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="repository must be in owner/repo format.",
        )

    # ── Local mode: run engine inline ─────────────────────────────────
    if settings.is_local:
        return _run_local(body)

    # ── Production: trigger Cloud Run Job ─────────────────────────────
    return _trigger_cloud_run(body, settings)


def _run_local(body: AnalyzeRequest) -> AnalyzeResponse:
    """Run the engine synchronously for local development."""
    import tempfile
    from pathlib import Path

    from portcullis_engine.orchestrator import EngineOrchestrator

    run_id = f"local-{uuid.uuid4().hex[:12]}"
    output_dir = Path(tempfile.mkdtemp(prefix="portcullis_api_"))
    output_path = output_dir / "portcullis_report.md"

    logger.info("[local] Starting analysis for %s (run_id=%s)", body.repository, run_id)

    orchestrator = EngineOrchestrator(
        github_repo=body.repository,
        branch=body.branch,
        commit_sha=body.commit_sha,
        output_path=output_path,
        keep_container=False,
        auto_approve=True,
        github_token=body.github_token,
        is_public=body.is_public,
    )

    try:
        report_path = orchestrator.run()
        logger.info("[local] Analysis complete. Report at %s", report_path)
    except Exception:
        logger.exception("[local] Engine failed for %s", body.repository)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Analysis engine failed. Check server logs.",
        )

    return AnalyzeResponse(
        execution_id=run_id,
        message=f"Analysis complete (local mode). Output at {output_dir}",
    )


def _trigger_cloud_run(body: AnalyzeRequest, settings: Settings) -> AnalyzeResponse:
    """Trigger a Cloud Run Job execution in production."""
    from app.services.cloud_run import trigger_job

    try:
        execution_id = trigger_job(
            settings,
            repository=body.repository,
            github_token=body.github_token,
            branch=body.branch,
            commit_sha=body.commit_sha,
            is_public=body.is_public,
        )
    except Exception:
        logger.exception("Failed to trigger Cloud Run job for %s", body.repository)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to trigger analysis job. Check server logs.",
        )

    return AnalyzeResponse(
        execution_id=execution_id,
        message="Analysis job accepted.",
    )
