"""Upload analysis output files to Google Cloud Storage."""

from __future__ import annotations

import logging
from pathlib import Path

from google.cloud import storage

logger = logging.getLogger(__name__)


def upload_outputs(
    bucket_name: str,
    prefix: str,
    file_paths: list[Path],
) -> list[str]:
    """Upload a list of local files to GCS under *prefix*.

    Parameters
    ----------
    bucket_name:
        GCS bucket name (no ``gs://`` prefix).
    prefix:
        Object-name prefix, e.g. ``"portcullis-reports/owner/repo/abc123"``.
    file_paths:
        Local file paths to upload.

    Returns
    -------
    List of GCS URIs (``gs://bucket/path``) for uploaded objects.
    """
    client = storage.Client()
    bucket = client.bucket(bucket_name)
    uploaded: list[str] = []

    for path in file_paths:
        if not path.exists():
            logger.warning("Skipping missing file: %s", path)
            continue

        blob_name = f"{prefix}/{path.name}"
        blob = bucket.blob(blob_name)
        blob.upload_from_filename(str(path))
        gcs_uri = f"gs://{bucket_name}/{blob_name}"
        logger.info("Uploaded %s → %s", path.name, gcs_uri)
        uploaded.append(gcs_uri)

    return uploaded
