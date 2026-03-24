"""Pydantic request / response models."""

from __future__ import annotations

from pydantic import BaseModel, Field


# ── POST /analyze ─────────────────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    """Request body for the POST /analyze endpoint."""

    repository: str = Field(
        ...,
        description="GitHub repository in owner/repo format.",
        examples=["pallets/flask"],
    )
    github_token: str = Field(
        ...,
        description="GitHub token with repo access for cloning.",
    )
    branch: str | None = Field(
        default=None,
        description="Branch to analyse. Defaults to the repository's default branch.",
    )
    commit_sha: str | None = Field(
        default=None,
        description="Specific commit SHA to check out after cloning.",
    )
    is_public: bool = Field(
        default=False,
        description="Whether the repository is public (skip token-authenticated clone).",
    )


class AnalyzeResponse(BaseModel):
    """202 Accepted response containing the execution ID."""

    execution_id: str = Field(
        ...,
        description="Cloud Run Job execution ID (or local run ID).",
    )
    message: str = Field(
        default="Analysis job accepted.",
    )


# ── GET /status ───────────────────────────────────────────────────────────────

class StatusResponse(BaseModel):
    """Response for the GET /status endpoint."""

    execution_id: str
    status: str = Field(
        ...,
        description="Job status: PENDING, RUNNING, SUCCEEDED, FAILED, UNKNOWN.",
    )
    message: str | None = None
