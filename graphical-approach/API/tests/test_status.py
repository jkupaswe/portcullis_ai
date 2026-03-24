"""Tests for GET /status endpoint."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient


class TestStatusLocal:
    """Local-mode status checks."""

    def test_local_execution_id_returns_succeeded(self, client: TestClient):
        resp = client.get("/status", params={"execution_id": "local-abc123"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "SUCCEEDED"
        assert body["execution_id"] == "local-abc123"

    def test_unknown_execution_id(self, client: TestClient):
        resp = client.get("/status", params={"execution_id": "cloud-xyz"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "UNKNOWN"

    def test_missing_execution_id(self, client: TestClient):
        resp = client.get("/status")
        assert resp.status_code == 422


class TestStatusProduction:
    """Production-mode status checks against Cloud Run API."""

    @patch(
        "app.services.cloud_run.get_execution_status",
        return_value=("RUNNING", None),
    )
    def test_running_status(
        self,
        mock_status: MagicMock,
        client: TestClient,
        production_env,
        auth_header,
    ):
        resp = client.get(
            "/status",
            params={"execution_id": "exec-abc123"},
            headers=auth_header,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "RUNNING"
        assert body["execution_id"] == "exec-abc123"

    @patch(
        "app.services.cloud_run.get_execution_status",
        return_value=("SUCCEEDED", None),
    )
    def test_succeeded_status(
        self,
        mock_status: MagicMock,
        client: TestClient,
        production_env,
        auth_header,
    ):
        resp = client.get(
            "/status",
            params={"execution_id": "exec-abc123"},
            headers=auth_header,
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "SUCCEEDED"

    @patch(
        "app.services.cloud_run.get_execution_status",
        return_value=("FAILED", "Out of memory"),
    )
    def test_failed_status_with_message(
        self,
        mock_status: MagicMock,
        client: TestClient,
        production_env,
        auth_header,
    ):
        resp = client.get(
            "/status",
            params={"execution_id": "exec-abc123"},
            headers=auth_header,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "FAILED"
        assert body["message"] == "Out of memory"

    @patch(
        "app.services.cloud_run.get_execution_status",
        side_effect=RuntimeError("API unavailable"),
    )
    def test_cloud_run_api_failure_returns_500(
        self,
        mock_status: MagicMock,
        client: TestClient,
        production_env,
        auth_header,
    ):
        resp = client.get(
            "/status",
            params={"execution_id": "exec-abc123"},
            headers=auth_header,
        )
        assert resp.status_code == 500
