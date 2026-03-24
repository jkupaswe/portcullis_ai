"""Tests for the Cloud Run Job runner."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


class TestJobRunner:
    """Test the job runner entry point."""

    def test_missing_github_repo_returns_1(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("GITHUB_REPO", raising=False)
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_fake")

        from job.runner import main
        assert main() == 1

    def test_missing_github_token_returns_1(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)

        from job.runner import main
        assert main() == 1

    @patch("portcullis_engine.orchestrator.EngineOrchestrator")
    def test_successful_run_without_gcs(
        self,
        mock_orchestrator_cls: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
    ):
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_fake")
        monkeypatch.delenv("GCS_BUCKET", raising=False)

        mock_instance = MagicMock()
        mock_instance.run.return_value = Path("/tmp/portcullis_report.md")
        mock_instance.output_files = [Path("/tmp/portcullis_report.md")]
        mock_orchestrator_cls.return_value = mock_instance

        from job.runner import main
        assert main() == 0

        mock_orchestrator_cls.assert_called_once()
        call_kwargs = mock_orchestrator_cls.call_args.kwargs
        assert call_kwargs["github_repo"] == "owner/repo"
        assert call_kwargs["sidecar_mode"] is True

    @patch("job.gcs_upload.upload_outputs", return_value=["gs://bucket/file.md"])
    @patch("portcullis_engine.orchestrator.EngineOrchestrator")
    def test_successful_run_with_gcs(
        self,
        mock_orchestrator_cls: MagicMock,
        mock_upload: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
    ):
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_fake")
        monkeypatch.setenv("GCS_BUCKET", "my-bucket")
        monkeypatch.setenv("GCS_OUTPUT_PREFIX", "reports")

        mock_instance = MagicMock()
        mock_instance.run.return_value = Path("/tmp/portcullis_report.md")
        mock_instance.output_files = [Path("/tmp/portcullis_report.md")]
        mock_orchestrator_cls.return_value = mock_instance

        from job.runner import main
        assert main() == 0
        mock_upload.assert_called_once()

    @patch("portcullis_engine.orchestrator.EngineOrchestrator")
    def test_engine_failure_returns_1(
        self,
        mock_orchestrator_cls: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
    ):
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_fake")

        mock_instance = MagicMock()
        mock_instance.run.side_effect = RuntimeError("engine crash")
        mock_orchestrator_cls.return_value = mock_instance

        from job.runner import main
        assert main() == 1

    @patch("job.gcs_upload.upload_outputs", side_effect=RuntimeError("GCS error"))
    @patch("portcullis_engine.orchestrator.EngineOrchestrator")
    def test_gcs_failure_returns_1(
        self,
        mock_orchestrator_cls: MagicMock,
        mock_upload: MagicMock,
        monkeypatch: pytest.MonkeyPatch,
    ):
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_fake")
        monkeypatch.setenv("GCS_BUCKET", "my-bucket")

        mock_instance = MagicMock()
        mock_instance.run.return_value = Path("/tmp/report.md")
        mock_instance.output_files = [Path("/tmp/report.md")]
        mock_orchestrator_cls.return_value = mock_instance

        from job.runner import main
        assert main() == 1

    def test_is_public_parsing(self, monkeypatch: pytest.MonkeyPatch):
        """Verify IS_PUBLIC env var is parsed correctly."""
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_fake")
        monkeypatch.setenv("IS_PUBLIC", "true")

        with patch("portcullis_engine.orchestrator.EngineOrchestrator") as mock_cls:
            mock_inst = MagicMock()
            mock_inst.run.return_value = Path("/tmp/r.md")
            mock_inst.output_files = []
            mock_cls.return_value = mock_inst

            from job.runner import main
            main()
            assert mock_cls.call_args.kwargs["is_public"] is True
