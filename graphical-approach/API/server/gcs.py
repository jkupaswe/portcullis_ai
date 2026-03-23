"""Google Cloud Storage upload utilities."""

from __future__ import annotations

import logging
from pathlib import Path

from google.cloud import storage

logger = logging.getLogger(__name__)


def upload_artifacts(
    bucket_name: str,
    files: list[Path],
    gcs_prefix: str,
) -> list[str]:
    """Upload a list of files to a GCS bucket under the given prefix.

    Parameters
    ----------
    bucket_name:
        Name of the GCS bucket.
    files:
        Local file paths to upload.
    gcs_prefix:
        Object name prefix (e.g. ``"owner/repo/abc123/"``).

    Returns
    -------
    List of uploaded blob names.
    """
    client = storage.Client()
    bucket = client.bucket(bucket_name)

    uploaded: list[str] = []
    for file_path in files:
        blob_name = f"{gcs_prefix}{file_path.name}"
        blob = bucket.blob(blob_name)
        blob.upload_from_filename(str(file_path))
        logger.info("Uploaded %s → gs://%s/%s", file_path.name, bucket_name, blob_name)
        uploaded.append(file_path.name)

    return uploaded
