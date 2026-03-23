# Portcullis API

REST API service that triggers the Portcullis code analysis engine. Designed for **GCP Cloud Run** and called by GitHub Actions on merge events.

## Endpoints

### `POST /analyze`

Runs the full Portcullis engine pipeline on a repository and uploads artifacts to GCS.

**Request body:**

| Field          | Type     | Required | Description                                                     |
|----------------|----------|----------|-----------------------------------------------------------------|
| `repository`   | `string` | Yes      | GitHub repo in `owner/repo` format                              |
| `github_token` | `string` | Yes      | GitHub token for cloning                                        |
| `branch`       | `string` | No       | Branch to analyze (default: repo's default branch)              |
| `commit_sha`   | `string` | No       | Specific commit to check out after clone                        |
| `is_public`    | `bool`   | No       | If `true`, clones without token auth (default: `false`)         |

**Response (200):**

```json
{
  "status": "success",
  "repository": "owner/repo",
  "branch": "main"
}
```

In local dev mode, the response also includes `output_dir` with the path to artifacts on disk.

Artifact upload details (GCS prefix, filenames) are logged server-side but not exposed in the response.

**Errors:** `401` (bad/missing token), `422` (invalid body), `500` (engine or GCS failure).

**Authentication:** Bearer token in the `Authorization` header, validated against the `API_BEARER_TOKEN` env var.

### `GET /health`

Returns `{"status": "ok"}`. Used as a Cloud Run liveness probe.

## Output Artifacts

The engine may produce the following files, all uploaded to GCS under `{repository}/{commit_sha_or_branch}/`:

| File                          | Description                          |
|-------------------------------|--------------------------------------|
| `portcullis_report.md`        | Graph analysis report                |
| `nodes.csv`                   | All graph nodes                      |
| `edges.csv`                   | All graph edges                      |
| `ontology_report.json`        | Rule evaluation results              |
| `dashboard_payload.json`      | Frontend-ready governance payload    |
| `portcullis_llm_report.md`    | LLM-synthesized report (if enabled)  |

## Environment Variables

| Variable             | Required             | Description                                      |
|----------------------|----------------------|--------------------------------------------------|
| `API_BEARER_TOKEN`   | Yes (production)     | Shared secret for request authentication         |
| `GCS_BUCKET`         | Yes (production)     | GCS bucket name for artifact uploads             |
| `LOCAL_DEV`          | No                   | Set to `1` to skip auth and GCS upload           |
| `ANTHROPIC_API_KEY`  | No                   | Enables LLM-powered engine features              |
| `MEMGRAPH_PORT`      | No                   | Memgraph Bolt port (default: `7687`)             |
| `PORT`               | No                   | Server listen port (default: `8080`)             |

## Local Development

```bash
./run_local.sh
```

This sets `LOCAL_DEV=1` and starts uvicorn with hot-reload on port 8080. Auth is skipped and artifacts are written to a temp directory (path returned in the response `output_dir` field) instead of GCS.

Example request:

```bash
curl -X POST http://localhost:8080/analyze \
  -H "Content-Type: application/json" \
  -d '{"repository": "owner/repo", "github_token": "ghp_..."}'
```

## Production Deployment (Cloud Run)

The build context must be set to `graphical-approach/` (parent directory) so the engine code is accessible:

```bash
cd graphical-approach/

# Build and push
docker build -f API/Dockerfile -t gcr.io/PROJECT/portcullis-api .
docker push gcr.io/PROJECT/portcullis-api

# Deploy with Memgraph sidecar
gcloud run deploy portcullis-api \
  --image gcr.io/PROJECT/portcullis-api \
  --set-env-vars API_BEARER_TOKEN=secret,GCS_BUCKET=my-bucket
```

The engine detects a running Memgraph on `localhost:7687` and reuses it. On Cloud Run, deploy `memgraph/memgraph-mage` as a sidecar container. For local Docker, mount the Docker socket so the engine can start Memgraph itself:

```bash
docker run -v /var/run/docker.sock:/var/run/docker.sock \
  -e LOCAL_DEV=1 -p 8080:8080 portcullis-api
```

## Project Structure

```
API/
├── server/
│   ├── main.py      # FastAPI app and /analyze endpoint
│   ├── config.py    # Settings from environment variables
│   ├── auth.py      # Bearer token verification
│   ├── gcs.py       # GCS upload utility
│   └── models.py    # Request/response Pydantic models
├── tests/
│   ├── test_analyze.py     # Endpoint logic tests
│   ├── test_auth.py        # Auth tests
│   ├── test_gcs.py         # GCS upload tests
│   ├── test_health.py      # Health endpoint test
│   └── test_local_dev.py   # Local dev mode tests
├── Dockerfile
├── run_local.sh
├── pyproject.toml
└── requirements.txt
```

## Tests

```bash
pip install -e ../engine
pip install -e ".[dev]"
pytest tests/ -v
```
