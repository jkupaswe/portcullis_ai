"""Application settings loaded from environment variables."""

from __future__ import annotations

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Server configuration backed by environment variables.

    Cloud Run injects these as env vars at runtime.
    """

    # Set to "1" or "true" to run in local development mode.
    # Skips bearer auth and GCS upload; artifacts are kept on disk.
    local_dev: bool = False

    # Bearer token that GitHub Actions must present to authenticate requests.
    # Not required when local_dev is True.
    api_bearer_token: str = ""

    # GCS bucket name for uploading analysis artifacts (e.g. "portcullis-results").
    # Not required when local_dev is True.
    gcs_bucket: str = ""

    # Optional: Anthropic API key forwarded to the engine for LLM features.
    anthropic_api_key: str = ""

    # Memgraph port to bind for analysis (default 7687).
    memgraph_port: int = 7687

    model_config = {"env_prefix": "", "case_sensitive": False}


def get_settings() -> Settings:
    """Instantiate settings from environment. Raises on missing required vars."""
    return Settings()  # type: ignore[call-arg]
