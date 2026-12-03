"""GET /status – poll Cloud Run Job execution status."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.auth import verify_token
from app.config import Settings, get_settings
from app.models import StatusResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "/status",
    response_model=StatusResponse,
    dependencies=[Depends(verify_token)],
    summary="Check the status of an analysis job",
)
async def get_status(
    execution_id: str = Query(..., description="The execution ID returned by POST /analyze."),
    settings: Settings = Depends(get_settings),
) -> StatusResponse:
    """Poll the completion status of a previously triggered analysis job.

    In **local** mode, returns ``SUCCEEDED`` for any execution ID prefixed
    with ``local-`` (the engine runs synchronously, so it's already done).

    In **production** mode, queries the Cloud Run admin API.
    """
    if not execution_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="execution_id is required.",
        )

    # ── Local mode ────────────────────────────────────────────────────
    if settings.is_local:
        if execution_id.startswith("local-"):
            return StatusResponse(
                execution_id=execution_id,
                status="SUCCEEDED",
                message="Local runs complete synchronously.",
            )
        return StatusResponse(
            execution_id=execution_id,
            status="UNKNOWN",
            message="Unrecognised execution ID for local mode.",
        )

    # ── Production: query Cloud Run ──────────────────────────────────
    from app.services.cloud_run import get_execution_status

    try:
        job_status, message = get_execution_status(settings, execution_id)
    except Exception:
        logger.exception("Failed to query execution status for %s", execution_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to query job status. Check server logs.",
        )

    return StatusResponse(
        execution_id=execution_id,
        status=job_status,
        message=message,
    )
