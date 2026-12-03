"""Cloud Run Job entry point.

This module is executed as the main process inside the Cloud Run Job
container.  It reads configuration from environment variables (set as
overrides when the API service triggers the job), runs the Portcullis
engine, uploads outputs to GCS, and exits.

Environment variables
---------------------
GITHUB_REPO        owner/repo to analyse (required).
GITHUB_TOKEN       Token for cloning private repositories (required).
BRANCH             Branch to analyse (optional, default: repo default).
COMMIT_SHA         Specific commit to check out (optional).
IS_PUBLIC          "true" if the repo is public (optional, default: "false").
GCS_BUCKET         GCS bucket for output uploads (required in production).
GCS_OUTPUT_PREFIX  Path prefix inside the bucket (default: "portcullis-reports").
MEMGRAPH_HOST      Hostname where the Memgraph sidecar is reachable (default: "localhost").
MEMGRAPH_PORT      Port for Memgraph Bolt (default: "7687").
"""

from __future__ import annotations

import logging
import os
import sys
import tempfile
import time
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("portcullis_job")


def main() -> int:
    """Run the analysis pipeline and upload results."""
    t0 = time.perf_counter()

    # ── Read config from environment ──────────────────────────────────
    github_repo = os.environ.get("GITHUB_REPO", "")
    github_token = os.environ.get("GITHUB_TOKEN", "")
    branch = os.environ.get("BRANCH") or None
    commit_sha = os.environ.get("COMMIT_SHA") or None
    is_public = os.environ.get("IS_PUBLIC", "false").lower() == "true"

    gcs_bucket = os.environ.get("GCS_BUCKET", "")
    gcs_prefix = os.environ.get("GCS_OUTPUT_PREFIX", "portcullis-reports")

    memgraph_host = os.environ.get("MEMGRAPH_HOST", "localhost")
    memgraph_port = int(os.environ.get("MEMGRAPH_PORT", "7687"))

    if not github_repo:
        logger.error("GITHUB_REPO is required but not set.")
        return 1
    if not github_token:
        logger.error("GITHUB_TOKEN is required but not set.")
        return 1

    # ── Prepare output directory ──────────────────────────────────────
    output_dir = Path(tempfile.mkdtemp(prefix="portcullis_job_"))
    output_path = output_dir / "portcullis_report.md"

    logger.info(
        "Starting Portcullis analysis: repo=%s branch=%s commit=%s is_public=%s",
        github_repo,
        branch or "(default)",
        commit_sha or "(HEAD)",
        is_public,
    )

    # ── Run the engine ────────────────────────────────────────────────
    from portcullis_engine.orchestrator import EngineOrchestrator

    orchestrator = EngineOrchestrator(
        github_repo=github_repo,
        branch=branch,
        commit_sha=commit_sha,
        output_path=output_path,
        keep_container=False,
        auto_approve=True,
        github_token=github_token,
        is_public=is_public,
        sidecar_mode=True,
        memgraph_host=memgraph_host,
        memgraph_port=memgraph_port,
    )

    try:
        report_path = orchestrator.run()
        logger.info("Engine finished. Report: %s", report_path)
    except Exception:
        logger.exception("Engine failed for %s", github_repo)
        return 1

    elapsed = time.perf_counter() - t0
    logger.info("Analysis completed in %.1fs", elapsed)

    # ── Upload to GCS ─────────────────────────────────────────────────
    if gcs_bucket:
        # Build a unique prefix: prefix/owner/repo/execution_id_or_timestamp
        repo_slug = github_repo.replace("/", "_")
        upload_prefix = f"{gcs_prefix}/{repo_slug}/{int(time.time())}"

        try:
            from job.gcs_upload import upload_outputs

            uploaded = upload_outputs(gcs_bucket, upload_prefix, orchestrator.output_files)
            logger.info("Uploaded %d files to GCS.", len(uploaded))
            for uri in uploaded:
                logger.info("  %s", uri)
        except Exception:
            logger.exception("GCS upload failed")
            return 1
    else:
        logger.warning("GCS_BUCKET not set – skipping upload. Outputs at %s", output_dir)

    logger.info("Job complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
