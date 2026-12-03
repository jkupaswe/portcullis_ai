#!/usr/bin/env bash
# Start the Portcullis API server in local development mode.
#
# Usage:
#   ./dev.sh              # install deps + start server
#   ./dev.sh --skip-install  # start server only (deps already installed)

set -euo pipefail
cd "$(dirname "$0")"

if [[ "${1:-}" != "--skip-install" ]]; then
    echo "==> Installing dependencies …"
    pip install -e ".[dev]" -e ../engine --quiet
fi

export PORTCULLIS_ENV=local

echo "==> Starting Portcullis API (PORTCULLIS_ENV=local)"
echo "    Auth:  disabled"
echo "    Engine: runs in-process (no Cloud Run)"
echo "    GCS:   disabled"
echo ""
exec uvicorn app.main:app --reload --host 127.0.0.1 --port 8080
