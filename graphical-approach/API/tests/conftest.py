"""Shared test fixtures for the Portcullis API test suite."""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _local_env(monkeypatch: pytest.MonkeyPatch):
    """Ensure tests run in local mode by default (auth disabled)."""
    monkeypatch.setenv("PORTCULLIS_ENV", "local")
    # Clear the cached settings so each test picks up fresh env
    from app.config import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def production_env(monkeypatch: pytest.MonkeyPatch):
    """Switch to production mode (the deployment default) with a known API token."""
    monkeypatch.setenv("PORTCULLIS_ENV", "production")
    monkeypatch.setenv("PORTCULLIS_API_TOKEN", "test-secret-token")
    monkeypatch.setenv("GCP_PROJECT_ID", "test-project")
    monkeypatch.setenv("GCP_REGION", "us-central1")
    from app.config import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def client() -> TestClient:
    """Return a ``TestClient`` wired to the FastAPI app."""
    from app.main import app
    return TestClient(app)


@pytest.fixture()
def auth_header() -> dict[str, str]:
    """Return a valid Authorization header for production tests."""
    return {"Authorization": "Bearer test-secret-token"}
