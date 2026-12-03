"""Tests for bearer-token authentication."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


class TestAuthLocal:
    """In local mode auth is completely skipped."""

    def test_health_no_token(self, client: TestClient):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_analyze_no_token_accepted(self, client: TestClient):
        """POST /analyze should not require a token in local mode.

        We still expect a 500 because the engine won't be able to clone,
        but critically it must NOT be a 401.
        """
        resp = client.post(
            "/analyze",
            json={"repository": "owner/repo", "github_token": "ghp_fake"},
        )
        # In local mode the engine is invoked inline; it will likely fail
        # (no actual repo), but the important thing is no 401:
        assert resp.status_code != 401


class TestAuthProduction:
    """In production mode a valid bearer token is required."""

    def test_missing_token_returns_401(self, client: TestClient, production_env):
        resp = client.post(
            "/analyze",
            json={"repository": "owner/repo", "github_token": "ghp_fake"},
        )
        assert resp.status_code == 401
        assert "Missing" in resp.json()["detail"]

    def test_invalid_token_returns_401(self, client: TestClient, production_env):
        resp = client.post(
            "/analyze",
            json={"repository": "owner/repo", "github_token": "ghp_fake"},
            headers={"Authorization": "Bearer wrong-token"},
        )
        assert resp.status_code == 401
        assert "Invalid" in resp.json()["detail"]

    def test_valid_token_passes_auth(
        self, client: TestClient, production_env, auth_header
    ):
        """With a valid token the request should pass auth (may fail later
        because Cloud Run isn't available in tests).
        """
        resp = client.post(
            "/analyze",
            json={"repository": "owner/repo", "github_token": "ghp_fake"},
            headers=auth_header,
        )
        # Should not be an auth error
        assert resp.status_code != 401

    def test_status_missing_token_returns_401(self, client: TestClient, production_env):
        resp = client.get("/status", params={"execution_id": "test-123"})
        assert resp.status_code == 401

    def test_status_valid_token(
        self, client: TestClient, production_env, auth_header
    ):
        resp = client.get(
            "/status",
            params={"execution_id": "test-123"},
            headers=auth_header,
        )
        assert resp.status_code != 401
