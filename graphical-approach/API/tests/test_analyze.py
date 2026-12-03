"""Tests for the POST /analyze endpoint."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch


def test_missing_repository_field(client, auth_headers):
    """Missing required 'repository' field should get 422."""
    response = client.post(
        "/analyze",
        json={"github_token": "ghp_test"},
        headers=auth_headers,
    )
    assert response.status_code == 422


def test_missing_github_token_field(client, auth_headers):
    """Missing required 'github_token' field should get 422."""
    response = client.post(
        "/analyze",
        json={"repository": "owner/repo"},
        headers=auth_headers,
    )
    assert response.status_code == 422


def test_invalid_repository_format(client, auth_headers):
    """Repository not in owner/repo format should get 422."""
    response = client.post(
        "/analyze",
        json={"repository": "invalid-format", "github_token": "ghp_test"},
        headers=auth_headers,
    )
    assert response.status_code == 422


def test_successful_analysis(client, auth_headers, tmp_path):
    """Successful engine run should return 200 with artifacts info."""
    # Create fake output files to simulate engine output
    report = tmp_path / "portcullis_report.md"
    report.write_text("# Report")
    nodes_csv = tmp_path / "nodes.csv"
    nodes_csv.write_text("node_id,name\n1,main")

    mock_orchestrator = MagicMock()
    mock_orchestrator.run.return_value = report
    mock_orchestrator.collect_output_files.return_value = [report, nodes_csv]

    with (
        patch(
            "server.main.EngineOrchestrator",
            return_value=mock_orchestrator,
        ) as mock_cls,
        patch("server.main.upload_artifacts", return_value=["portcullis_report.md", "nodes.csv"]),
    ):
        response = client.post(
            "/analyze",
            json={
                "repository": "owner/repo",
                "github_token": "ghp_test",
                "branch": "main",
            },
            headers=auth_headers,
        )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert body["repository"] == "owner/repo"
    assert body["branch"] == "main"

    # Verify orchestrator was called with correct params
    call_kwargs = mock_cls.call_args.kwargs
    assert call_kwargs["github_repo"] == "owner/repo"
    assert call_kwargs["branch"] == "main"
    assert call_kwargs["github_token"] == "ghp_test"
    assert call_kwargs["auto_approve"] is True


def test_public_repo_no_token_in_clone(client, auth_headers, tmp_path):
    """When is_public=true, github_token should NOT be passed for cloning."""
    report = tmp_path / "portcullis_report.md"
    report.write_text("# Report")

    mock_orchestrator = MagicMock()
    mock_orchestrator.run.return_value = report
    mock_orchestrator.collect_output_files.return_value = [report]

    with (
        patch(
            "server.main.EngineOrchestrator",
            return_value=mock_orchestrator,
        ) as mock_cls,
        patch("server.main.upload_artifacts", return_value=["portcullis_report.md"]),
    ):
        response = client.post(
            "/analyze",
            json={
                "repository": "owner/repo",
                "github_token": "ghp_test",
                "is_public": True,
            },
            headers=auth_headers,
        )

    assert response.status_code == 200
    # github_token should be None for public repos
    call_kwargs = mock_cls.call_args.kwargs
    assert call_kwargs["github_token"] is None


def test_engine_failure_returns_500(client, auth_headers):
    """Engine crash should return 500."""
    mock_orchestrator = MagicMock()
    mock_orchestrator.run.side_effect = RuntimeError("Engine exploded")

    with patch(
        "server.main.EngineOrchestrator",
        return_value=mock_orchestrator,
    ):
        response = client.post(
            "/analyze",
            json={"repository": "owner/repo", "github_token": "ghp_test"},
            headers=auth_headers,
        )

    assert response.status_code == 500
    assert "workflow failed" in response.json()["detail"].lower()


def test_gcs_upload_failure_returns_500(client, auth_headers, tmp_path):
    """GCS upload failure should return 500 even if engine succeeded."""
    report = tmp_path / "portcullis_report.md"
    report.write_text("# Report")

    mock_orchestrator = MagicMock()
    mock_orchestrator.run.return_value = report
    mock_orchestrator.collect_output_files.return_value = [report]

    with (
        patch(
            "server.main.EngineOrchestrator",
            return_value=mock_orchestrator,
        ),
        patch("server.main.upload_artifacts", side_effect=Exception("GCS down")),
    ):
        response = client.post(
            "/analyze",
            json={"repository": "owner/repo", "github_token": "ghp_test"},
            headers=auth_headers,
        )

    assert response.status_code == 500
    assert "gcs" in response.json()["detail"].lower()


def test_commit_sha_passed_to_orchestrator(client, auth_headers, tmp_path):
    """commit_sha should be forwarded to the orchestrator."""
    report = tmp_path / "portcullis_report.md"
    report.write_text("# Report")

    mock_orchestrator = MagicMock()
    mock_orchestrator.run.return_value = report
    mock_orchestrator.collect_output_files.return_value = [report]

    with (
        patch(
            "server.main.EngineOrchestrator",
            return_value=mock_orchestrator,
        ) as mock_cls,
        patch("server.main.upload_artifacts", return_value=["portcullis_report.md"]),
    ):
        response = client.post(
            "/analyze",
            json={
                "repository": "owner/repo",
                "github_token": "ghp_test",
                "commit_sha": "abc123",
            },
            headers=auth_headers,
        )

    assert response.status_code == 200
    call_kwargs = mock_cls.call_args.kwargs
    assert call_kwargs["commit_sha"] == "abc123"
