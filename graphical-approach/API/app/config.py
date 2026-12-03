"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Settings for the Portcullis API service.

    All values are read from environment variables (case-insensitive).
    """

    # ── Runtime mode ──────────────────────────────────────────────────
    portcullis_env: str = "production"  # "production" | "local"

    # ── Auth ──────────────────────────────────────────────────────────
    portcullis_api_token: str = ""  # Expected bearer token; empty = no auth (local dev)

    # ── GCP / Cloud Run ──────────────────────────────────────────────
    gcp_project_id: str = ""
    gcp_region: str = "us-central1"
    cloud_run_job_name: str = "portcullis-engine-job"

    # ── GCS ───────────────────────────────────────────────────────────
    gcs_bucket: str = ""
    gcs_output_prefix: str = "portcullis-reports"

    # ── Memgraph (Cloud Run sidecar) ─────────────────────────────────
    memgraph_host: str = "localhost"
    memgraph_port: int = 7687

    @property
    def is_local(self) -> bool:
        return self.portcullis_env == "local"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
