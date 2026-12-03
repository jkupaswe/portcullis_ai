"""Tests for POST /analyze endpoint."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient


class TestAnalyzeValidation:
    """Request-body validation."""

    def test_missing_repository(self, client: TestClient):
        resp = client.post(
            "/analyze",
            json={"github_token": "ghp_fake"},
        )
        assert resp.status_code == 422  # Unprocessable Entity

    def test_missing_github_token(self, client: TestClient):
        resp = client.post(
            "/analyze",
            json={"repository": "owner/repo"},
        )
        assert resp.status_code == 422

    def test_invalid_repo_format(self, client: TestClient):
        resp = client.post(
            "/analyze",
            json={"repository": "no-slash", "github_token": "ghp_fake"},
        )
        assert resp.status_code == 400
        assert "owner/repo" in resp.json()["detail"]

    def test_repo_with_extra_segments_rejected(self, client: TestClient):
        resp = client.post(
            "/analyze",
            json={"repository": "a/b/c", "github_token": "ghp_fake"},
        )
        assert resp.status_code == 400


class TestAnalyzeLocal:
    """Local-mode behaviour (engine runs inline)."""

    @patch("portcullis_engine.orchestrator.EngineOrchestrator")
    def test_returns_202_with_execution_id(
        self, mock_orchestrator_cls: MagicMock, client: TestClient
    ):
        mock_instance = MagicMock()
        mock_instance.run.return_value = "/tmp/portcullis_report.md"
        mock_instance.output_files = []
        mock_orchestrator_cls.return_value = mock_instance

        resp = client.post(
            "/analyze",
            json={
                "repository": "owner/repo",
                "github_token": "ghp_fake",
                "branch": "main",
                "is_public": True,
            },
        )
        assert resp.status_code == 202
        body = resp.json()
        assert body["execution_id"].startswith("local-")
        assert "message" in body

        # Verify the orchestrator was called with correct params
        mock_orchestrator_cls.assert_called_once()
        call_kwargs = mock_orchestrator_cls.call_args.kwargs
        assert call_kwargs["github_repo"] == "owner/repo"
        assert call_kwargs["branch"] == "main"
        assert call_kwargs["github_token"] == "ghp_fake"
        assert call_kwargs["is_public"] is True

    @patch("portcullis_engine.orchestrator.EngineOrchestrator")
    def test_engine_failure_returns_500(
        self, mock_orchestrator_cls: MagicMock, client: TestClient
    ):
        mock_instance = MagicMock()
        mock_instance.run.side_effect = RuntimeError("boom")
        mock_orchestrator_cls.return_value = mock_instance

        resp = client.post(
            "/analyze",
            json={"repository": "owner/repo", "github_token": "ghp_fake"},
        )
        assert resp.status_code == 500
        assert "failed" in resp.json()["detail"].lower()

    def test_optional_fields_default(self, client: TestClient):
        """branch, commit_sha, is_public should be optional."""
        with patch("portcullis_engine.orchestrator.EngineOrchestrator") as mock_cls:
            mock_inst = MagicMock()
            mock_inst.run.return_value = "/tmp/report.md"
            mock_inst.output_files = []
            mock_cls.return_value = mock_inst

            resp = client.post(
                "/analyze",
                json={"repository": "owner/repo", "github_token": "ghp_fake"},
            )
            assert resp.status_code == 202
            call_kwargs = mock_cls.call_args.kwargs
            assert call_kwargs["branch"] is None
            assert call_kwargs["commit_sha"] is None
            assert call_kwargs["is_public"] is False


class TestAnalyzeProduction:
    """Production-mode behaviour (triggers Cloud Run Job)."""

    @patch("app.services.cloud_run.trigger_job", return_value="exec-abc123")
    def test_triggers_cloud_run_job(
        self,
        mock_trigger: MagicMock,
        client: TestClient,
        production_env,
        auth_header,
    ):
        resp = client.post(
            "/analyze",
            json={
                "repository": "owner/repo",
                "github_token": "ghp_fake",
                "branch": "develop",
            },
            headers=auth_header,
        )
        assert resp.status_code == 202
        body = resp.json()
        assert body["execution_id"] == "exec-abc123"

        mock_trigger.assert_called_once()
        call_kwargs = mock_trigger.call_args.kwargs
        assert call_kwargs["repository"] == "owner/repo"
        assert call_kwargs["branch"] == "develop"

    @patch(
        "app.services.cloud_run.trigger_job",
        side_effect=RuntimeError("Cloud Run API error"),
    )
    def test_cloud_run_failure_returns_500(
        self,
        mock_trigger: MagicMock,
        client: TestClient,
        production_env,
        auth_header,
    ):
        resp = client.post(
            "/analyze",
            json={"repository": "owner/repo", "github_token": "ghp_fake"},
            headers=auth_header,
        )
        assert resp.status_code == 500
