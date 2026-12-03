We need to create a REST API service in python which will be run on serverless architecture (GCP Cloud Run).

## Requirements: 
- Use FastAPI
- Use modern standards, ensure the service is secure and efficient.
- ensure it's locally runnable (local runs should skip auth and gcs upload)
- add relevant tests

## Enpoint description:
A POST endpoint. It will accept requests from github actions that are triggered by a merge. The request should be authenticated with bearer auth. The JSON request body must contain the following info: The repository (owner/repo), and the github_token. The request can also optionally specify a branch, commit_sha, and an "is_public" boolean to indicate the repo is public.

The service should use the request info to trigger the portcullis_engine workflow. Modify the portcullis_engine workflow to make it callable by the API service as a cloud run job instead of only by the CLI. Also modify the git clone url in the case "is_public" is false or not provided, to use the github_token to clone the repo. The url will be in the form: https://x-access-token:<THE_GITHUB_TOKEN>@github.com/<OWNER>/<REPO>.git

The service's POST endpoint triggers the portcullis_engine cloud run job and gets the execution ID. It then responds to the request immediately with a 202 Accepted, and that execution ID.

Any outputs by produced by the cloud run job (reports, csv, etc.) should be uploaded to GCS bucket (assume that bucket address prefix or necessary info will be fed into the Cloud run job as environment variables or argument on start up - whichever is better). The job should have adequate loging and terminate once the report is done. Note: Cloud run does not support Docker-in-Docker, so the memgraph container must be configured to run as a sidecar in that job.

A GET /status endpoint. This endpoint enables the github action to poll for the completion of the cloud run job. It will accept requests that will similarly be authenticated by bearer auth. It accepts an execution_id query parameter. The cloud run service will then use the execution ID to check on the status of the job using the cloud run admin API. Respond to requests with the status, eg, Running/Succeeded/Failed.

For all endpoints, ensure there are idomatic status codes retured, eg:
- 200 if successful
- 4xx, if Bad request (eg required fields not supplied), unauthenticated (bad or no bearer token)
- 500 if there was a fatal error with the workflow.
