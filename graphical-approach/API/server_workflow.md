We need to create a REST API service in python which will be run on serverless architecture (GCP Cloud Run).

## Requirements: 
- Use FastAPI
- Use modern standards, ensure the service is secure and efficient.
- ensure it's locally runnable
- add relevant tests

## Enpoint description:
A POST endpoint. It will accept requests from github actions that are triggered by a merge. The reqest should be authenticated with bearer auth. The JSON request body must contain the following info: The repository (owner/repo), and the github_token. The request can also optionally specify a branch, commit_sha, and an "is_public" boolean to indicate the repo is public.

The service should use the request info to trigger the portcullis_engine workflow. Modify the portcullis_engine workflow to make it callable by the REST service instead of only by the CLI. Also modify the git clone url in the case "is_public" is false or not provided, to use the github_token to clone the repo. The url will be in the form: https://x-access-token:<THE_GITHUB_TOKEN>@github.com/<OWNER>/<REPO>.git

Any outputs by produced by the workflow (reports, csv, etc.) should be uploaded to GCS bucket (assume that bucket address will be fed into the Cloud run service environment variables).

When the job portcullis_engine workflow completes, respond to the Request:
- 200 if successful
- 4xx, if Bad request (eg required fields not supplied), unauthenticated (bad or no bearer token)
- 500 if there was a fatal error with the workflow.
