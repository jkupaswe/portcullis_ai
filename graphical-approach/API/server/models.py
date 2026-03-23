"""Pydantic models for request and response payloads."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AnalyzeRequest(BaseModel):
    """Request body for the POST /analyze endpoint."""

    repository: str = Field(
        ...,
        description="GitHub repository in owner/repo format.",
        examples=["octocat/hello-world"],
        pattern=r"^[a-zA-Z0-9._-]+/[a-zA-Z0-9._-]+$",
    )
    github_token: str = Field(
        ...,
        description="GitHub token for cloning the repository.",
        min_length=1,
    )
    branch: str | None = Field(
        default=None,
        description="Branch to analyze. Defaults to the repo's default branch.",
    )
    commit_sha: str | None = Field(
        default=None,
        description="Specific commit SHA to check out after cloning.",
    )
    is_public: bool = Field(
        default=False,
        description="Whether the repository is public. If false, github_token is used for auth.",
    )


class AnalyzeResponse(BaseModel):
    """Successful response body."""

    status: str = "success"
    repository: str
    branch: str | None = None
    output_dir: str | None = Field(
        default=None,
        description="Local output directory (only set in local_dev mode).",
    )


class ErrorResponse(BaseModel):
    """Error response body."""

    detail: str
