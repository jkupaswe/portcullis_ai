"""Portcullis REST API – FastAPI application."""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, status

from portcullis_engine.orchestrator import EngineOrchestrator
from server.auth import verify_bearer_token
from server.config import Settings, get_settings
from server.gcs import upload_artifacts
from server.models import AnalyzeRequest, AnalyzeResponse, ErrorResponse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("portcullis_server")

app = FastAPI(
    title="Portcullis API",
    description="REST API for triggering Portcullis code analysis workflows.",
    version="0.1.0",
)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Liveness / readiness probe for Cloud Run."""
    return {"status": "ok"}


@app.post(
    "/analyze",
    response_model=AnalyzeResponse,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def analyze(
    request: AnalyzeRequest,
    _token: str = Depends(verify_bearer_token),
    settings: Settings = Depends(get_settings),
) -> AnalyzeResponse:
    """Trigger the Portcullis engine analysis for a repository.

    Called by GitHub Actions after a merge. Clones the repo, runs analysis,
    uploads artifacts to GCS, and returns a summary.
    """
    # Forward ANTHROPIC_API_KEY to the engine if configured
    if settings.anthropic_api_key:
        os.environ["ANTHROPIC_API_KEY"] = settings.anthropic_api_key

    # Create a temporary output directory for this run
    output_dir = Path(tempfile.mkdtemp(prefix="portcullis_output_"))
    output_path = output_dir / "portcullis_report.md"

    try:
        # Determine whether to pass the token for cloning
        github_token = None if request.is_public else request.github_token

        orchestrator = EngineOrchestrator(
            github_repo=request.repository,
            branch=request.branch,
            commit_sha=request.commit_sha,
            github_token=github_token,
            memgraph_port=settings.memgraph_port,
            output_path=output_path,
            keep_container=False,
            auto_approve=True,  # Non-interactive in API mode
        )

        try:
            orchestrator.run()
        except Exception:
            logger.exception("Engine workflow failed for %s", request.repository)
            orchestrator.cleanup()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Analysis workflow failed. Check server logs for details.",
            )

        # Collect output artifacts
        output_files = orchestrator.collect_output_files()

        if not output_files:
            logger.warning("No output files produced for %s", request.repository)

        # In local_dev mode, skip GCS upload and keep artifacts on disk
        if settings.local_dev:
            logger.info(
                "LOCAL_DEV mode: skipping GCS upload. Artifacts in %s", output_dir,
            )
            return AnalyzeResponse(
                status="success",
                repository=request.repository,
                branch=request.branch,
                output_dir=str(output_dir),
            )

        # Upload to GCS
        gcs_prefix = f"{request.repository}/{request.commit_sha or request.branch or 'default'}/"
        try:
            uploaded = upload_artifacts(
                bucket_name=settings.gcs_bucket,
                files=output_files,
                gcs_prefix=gcs_prefix,
            )
        except Exception:
            logger.exception("GCS upload failed for %s", request.repository)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Analysis succeeded but artifact upload to GCS failed.",
            )

        logger.info(
            "Uploaded %d artifacts to gs://%s/%s: %s",
            len(uploaded), settings.gcs_bucket, gcs_prefix, uploaded,
        )

        return AnalyzeResponse(
            status="success",
            repository=request.repository,
            branch=request.branch,
        )

    finally:
        # Clean up the temporary output directory (skip in local_dev to preserve artifacts)
        if not settings.local_dev and output_dir.exists():
            shutil.rmtree(output_dir, ignore_errors=True)
