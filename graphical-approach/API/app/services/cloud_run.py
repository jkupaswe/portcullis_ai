"""Cloud Run Jobs API client – trigger jobs and poll execution status."""

from __future__ import annotations

import logging

from google.cloud import run_v2

from app.config import Settings

logger = logging.getLogger(__name__)


def trigger_job(
    settings: Settings,
    *,
    repository: str,
    github_token: str,
    branch: str | None = None,
    commit_sha: str | None = None,
    is_public: bool = False,
) -> str:
    """Trigger a Cloud Run Job execution and return its execution ID.

    Environment variable overrides are passed to the job container so it
    knows which repository to analyse.
    """
    client = run_v2.JobsClient()
    job_name = (
        f"projects/{settings.gcp_project_id}/"
        f"locations/{settings.gcp_region}/"
        f"jobs/{settings.cloud_run_job_name}"
    )

    env_overrides = [
        run_v2.EnvVar(name="GITHUB_REPO", value=repository),
        run_v2.EnvVar(name="GITHUB_TOKEN", value=github_token),
        run_v2.EnvVar(name="IS_PUBLIC", value=str(is_public).lower()),
    ]
    if branch:
        env_overrides.append(run_v2.EnvVar(name="BRANCH", value=branch))
    if commit_sha:
        env_overrides.append(run_v2.EnvVar(name="COMMIT_SHA", value=commit_sha))

    # GCS settings come from the job's own env but can be reinforced
    if settings.gcs_bucket:
        env_overrides.append(run_v2.EnvVar(name="GCS_BUCKET", value=settings.gcs_bucket))
    if settings.gcs_output_prefix:
        env_overrides.append(
            run_v2.EnvVar(name="GCS_OUTPUT_PREFIX", value=settings.gcs_output_prefix)
        )

    overrides = run_v2.RunJobRequest.Overrides(
        container_overrides=[
            run_v2.RunJobRequest.Overrides.ContainerOverride(
                env=env_overrides,
            ),
        ],
    )

    logger.info("Triggering Cloud Run job %s for %s", job_name, repository)
    operation = client.run_job(
        request=run_v2.RunJobRequest(name=job_name, overrides=overrides),
    )

    # The LRO metadata is an Execution proto populated on creation.
    metadata = operation.metadata
    if metadata is None or not metadata.name:
        raise RuntimeError(
            "Cloud Run run_job returned no execution metadata. "
            f"LRO operation: {operation.operation.name}"
        )

    # Execution name format:
    #   projects/{p}/locations/{l}/jobs/{j}/executions/{execution_id}
    execution_id = metadata.name.rsplit("/", 1)[-1]
    logger.info("Job execution started: %s", execution_id)
    return execution_id


def get_execution_status(settings: Settings, execution_id: str) -> tuple[str, str | None]:
    """Check the status of a Cloud Run Job execution.

    Returns
    -------
    (status, message) where status is one of:
        PENDING, RUNNING, SUCCEEDED, FAILED, UNKNOWN
    """
    client = run_v2.ExecutionsClient()
    execution_name = client.execution_path(
        settings.gcp_project_id,
        settings.gcp_region,
        settings.cloud_run_job_name,
        execution_id,
    )

    try:
        execution = client.get_execution(
            request=run_v2.GetExecutionRequest(name=execution_name),
        )
    except Exception as exc:
        logger.error("Failed to get execution status for %s: %s", execution_id, exc)
        raise

    # Map Cloud Run execution conditions to simple status strings
    # execution.reconciling means it's still in progress
    if execution.reconciling:
        return "RUNNING", None

    # Check conditions for completion
    for condition in execution.conditions:
        if condition.type_ == "Completed" and condition.state == run_v2.Condition.State.CONDITION_SUCCEEDED:
            return "SUCCEEDED", None
        if condition.type_ == "Completed" and condition.state == run_v2.Condition.State.CONDITION_FAILED:
            return "FAILED", condition.message or "Job execution failed."

    # If running tasks > 0, it's still in progress
    if execution.running_count > 0:
        return "RUNNING", None
    if execution.succeeded_count > 0:
        return "SUCCEEDED", None
    if execution.failed_count > 0:
        return "FAILED", "One or more tasks failed."

    return "PENDING", None
