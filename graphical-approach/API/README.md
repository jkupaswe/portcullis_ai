# Portcullis API

REST API service for triggering Portcullis code analysis jobs, designed to run on GCP Cloud Run.

## Architecture

```
┌─────────────────────────────┐       ┌──────────────────────────────────────┐
│  GitHub Action (on merge)   │       │  Cloud Run Job                       │
│                             │       │  ┌────────────────┐ ┌──────────────┐ │
│  POST /analyze ────────────────────▶│  │ portcullis     │ │  memgraph    │ │
│  GET  /status  ◀───────────────────▶│  │ engine         │ │  (sidecar)   │ │
│                             │       │  └───────┬────────┘ └──────────────┘ │
└─────────────────────────────┘       │          │                           │
                                      │          ▼                           │
                                      │    Upload to GCS                     │
                                      └──────────────────────────────────────┘
```

- **API Service** (`app/`): FastAPI application on Cloud Run *Service*. Accepts requests, triggers Cloud Run *Jobs*, and returns execution IDs for polling.
- **Job Runner** (`job/`): Entry point for the Cloud Run *Job*. Runs the portcullis_engine, then uploads outputs (reports, CSVs) to GCS.
- **Memgraph Sidecar**: Cloud Run does not support Docker-in-Docker, so Memgraph must be configured as a sidecar container in the Cloud Run Job definition.

## Endpoints

| Method | Path       | Auth   | Description                                        |
|--------|------------|--------|----------------------------------------------------|
| POST   | `/analyze` | Bearer | Trigger an analysis job. Returns `202 Accepted`.   |
| GET    | `/status`  | Bearer | Poll job status by `execution_id`.                 |
| GET    | `/health`  | None   | Health check.                                      |

### POST /analyze

```json
{
  "repository": "owner/repo",
  "github_token": "ghp_...",
  "branch": "main",
  "commit_sha": "abc123",
  "is_public": false
}
```

Response (202):
```json
{
  "execution_id": "exec-abc123",
  "message": "Analysis job accepted."
}
```

### GET /status?execution_id=exec-abc123

Response (200):
```json
{
  "execution_id": "exec-abc123",
  "status": "SUCCEEDED",
  "message": null
}
```

Status values: `PENDING`, `RUNNING`, `SUCCEEDED`, `FAILED`, `UNKNOWN`.

## Environment Variables

### API Service

| Variable                | Required    | Default        | Description                          |
|-------------------------|-------------|----------------|--------------------------------------|
| `PORTCULLIS_ENV`        | No          | `production`   | `production` or `local`              |
| `PORTCULLIS_API_TOKEN`  | Production  | —              | Expected bearer token                |
| `GCP_PROJECT_ID`        | Production  | —              | GCP project ID                       |
| `GCP_REGION`            | No          | `us-central1`  | GCP region                           |
| `CLOUD_RUN_JOB_NAME`   | No          | `portcullis-engine-job` | Cloud Run Job name            |
| `GCS_BUCKET`            | Production  | —              | GCS bucket for outputs               |
| `GCS_OUTPUT_PREFIX`     | No          | `portcullis-reports` | Prefix in GCS bucket            |

### Cloud Run Job

| Variable            | Required | Default     | Description                              |
|---------------------|----------|-------------|------------------------------------------|
| `GITHUB_REPO`       | Yes      | —           | `owner/repo` to analyse                  |
| `GITHUB_TOKEN`      | Yes      | —           | GitHub token for cloning                 |
| `BRANCH`            | No       | default     | Branch to analyse                        |
| `COMMIT_SHA`        | No       | HEAD        | Specific commit to check out             |
| `IS_PUBLIC`         | No       | `false`     | Skip authenticated clone for public repos|
| `GCS_BUCKET`        | Yes      | —           | GCS bucket for uploads                   |
| `GCS_OUTPUT_PREFIX` | No       | `portcullis-reports` | Path prefix in bucket           |
| `MEMGRAPH_HOST`     | No       | `localhost` | Memgraph sidecar hostname                |
| `MEMGRAPH_PORT`     | No       | `7687`      | Memgraph Bolt port                       |

## Local Development

```bash
# Install in dev mode
pip install -e ".[dev]" -e ../engine

# Run the API server locally (set PORTCULLIS_ENV=local to skip auth & GCS)
PORTCULLIS_ENV=local uvicorn app.main:app --reload

# Or use the dev script (installs deps + starts server)
./dev.sh

# Run tests
pytest tests/ -v
```

The default mode is **production** (auth required, Cloud Run job dispatch).
Set `PORTCULLIS_ENV=local` for local development, which:
- Skips bearer-token authentication.
- Runs the engine synchronously in-process instead of triggering a Cloud Run Job.
- Skips GCS upload.

## Docker

```bash
# Build the API service image
docker build -t portcullis-api .

# Build the job image (requires engine directory as build context)
docker build -f Dockerfile.job -t portcullis-engine-job ..
```
