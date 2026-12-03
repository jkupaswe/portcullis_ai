"""Tests for LOCAL_DEV mode — auth skipped, GCS skipped, artifacts kept on disk."""

from __future__ import annotations

import os
import tempfile
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def local_client():
    """TestClient with LOCAL_DEV=1 and no auth/GCS env vars."""
    with patch.dict(os.environ, {"LOCAL_DEV": "1"}, clear=False):
        from server.main import app
        yield TestClient(app)


def test_local_dev_skips_auth(local_client):
    """In local_dev mode, requests without auth headers should succeed (not 401)."""
    mock_orchestrator = MagicMock()
    mock_orchestrator.run.return_value = None
    mock_orchestrator.collect_output_files.return_value = []

    with patch("server.main.EngineOrchestrator", return_value=mock_orchestrator):
        response = local_client.post(
            "/analyze",
            json={"repository": "owner/repo", "github_token": "ghp_test"},
            # No Authorization header
        )

    assert response.status_code == 200


def test_local_dev_skips_gcs_upload(local_client, tmp_path):
    """In local_dev mode, GCS upload should be skipped entirely."""
    report = tmp_path / "portcullis_report.md"
    report.write_text("# Report")

    mock_orchestrator = MagicMock()
    mock_orchestrator.run.return_value = report
    mock_orchestrator.collect_output_files.return_value = [report]

    with (
        patch("server.main.EngineOrchestrator", return_value=mock_orchestrator),
        patch("server.main.upload_artifacts") as mock_upload,
    ):
        response = local_client.post(
            "/analyze",
            json={"repository": "owner/repo", "github_token": "ghp_test"},
        )

    assert response.status_code == 200
    mock_upload.assert_not_called()


def test_local_dev_returns_success(local_client, tmp_path):
    """In local_dev mode, the response should indicate success."""
    report = tmp_path / "portcullis_report.md"
    report.write_text("# Report")

    mock_orchestrator = MagicMock()
    mock_orchestrator.run.return_value = report
    mock_orchestrator.collect_output_files.return_value = [report]

    with patch("server.main.EngineOrchestrator", return_value=mock_orchestrator):
        response = local_client.post(
            "/analyze",
            json={"repository": "owner/repo", "github_token": "ghp_test"},
        )

    body = response.json()
    assert body["status"] == "success"
    assert body["repository"] == "owner/repo"
    assert body["output_dir"] is not None


def test_local_dev_preserves_output_dir(local_client, tmp_path):
    """In local_dev mode, the temp output directory should NOT be cleaned up."""
    report = tmp_path / "portcullis_report.md"
    report.write_text("# Report")

    mock_orchestrator = MagicMock()
    mock_orchestrator.run.return_value = report
    mock_orchestrator.collect_output_files.return_value = [report]

    # Track the output_dir created inside the endpoint
    created_dirs = []
    original_mkdtemp = tempfile.mkdtemp

    def tracking_mkdtemp(**kwargs):
        d = original_mkdtemp(**kwargs)
        created_dirs.append(d)
        return d

    with (
        patch("server.main.EngineOrchestrator", return_value=mock_orchestrator),
        patch("server.main.tempfile.mkdtemp", side_effect=tracking_mkdtemp),
    ):
        response = local_client.post(
            "/analyze",
            json={"repository": "owner/repo", "github_token": "ghp_test"},
        )

    assert response.status_code == 200
    # The output dir should still exist (not cleaned up)
    assert len(created_dirs) == 1
    assert os.path.isdir(created_dirs[0])
