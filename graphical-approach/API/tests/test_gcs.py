"""Tests for GCS upload utilities."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch


def test_upload_artifacts(tmp_path):
    """upload_artifacts should upload each file and return filenames."""
    # Create test files
    f1 = tmp_path / "report.md"
    f1.write_text("# Report")
    f2 = tmp_path / "nodes.csv"
    f2.write_text("id,name")

    mock_blob = MagicMock()
    mock_bucket = MagicMock()
    mock_bucket.blob.return_value = mock_blob
    mock_client = MagicMock()
    mock_client.bucket.return_value = mock_bucket

    with patch("server.gcs.storage.Client", return_value=mock_client):
        from server.gcs import upload_artifacts

        result = upload_artifacts(
            bucket_name="my-bucket",
            files=[f1, f2],
            gcs_prefix="owner/repo/main/",
        )

    assert result == ["report.md", "nodes.csv"]
    assert mock_bucket.blob.call_count == 2
    mock_bucket.blob.assert_any_call("owner/repo/main/report.md")
    mock_bucket.blob.assert_any_call("owner/repo/main/nodes.csv")
    assert mock_blob.upload_from_filename.call_count == 2


def test_upload_artifacts_empty_list(tmp_path):
    """Uploading no files should return empty list."""
    mock_client = MagicMock()

    with patch("server.gcs.storage.Client", return_value=mock_client):
        from server.gcs import upload_artifacts

        result = upload_artifacts(
            bucket_name="my-bucket",
            files=[],
            gcs_prefix="prefix/",
        )

    assert result == []
