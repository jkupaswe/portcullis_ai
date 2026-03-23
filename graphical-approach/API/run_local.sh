#!/usr/bin/env bash
# Run the server locally for development.
# Auth and GCS upload are disabled automatically.
#
# Example:
#   ./run_local.sh

set -euo pipefail

export LOCAL_DEV=1

exec uvicorn server.main:app --host 0.0.0.0 --port "${PORT:-8080}" --reload
