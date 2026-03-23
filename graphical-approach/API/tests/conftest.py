"""Shared test fixtures for the server test suite."""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

# Set required env vars BEFORE importing the app
TEST_BEARER_TOKEN = "test-secret-token"
TEST_GCS_BUCKET = "test-bucket"


@pytest.fixture(autouse=True)
def _set_env_vars():
    """Ensure required env vars are set for every test."""
    with patch.dict(os.environ, {
        "API_BEARER_TOKEN": TEST_BEARER_TOKEN,
        "GCS_BUCKET": TEST_GCS_BUCKET,
    }):
        yield


@pytest.fixture()
def client(_set_env_vars):
    """FastAPI TestClient with valid env vars."""
    from server.main import app
    return TestClient(app)


@pytest.fixture()
def auth_headers() -> dict[str, str]:
    """Valid authorization headers."""
    return {"Authorization": f"Bearer {TEST_BEARER_TOKEN}"}
