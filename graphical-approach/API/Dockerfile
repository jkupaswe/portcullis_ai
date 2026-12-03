FROM python:3.12-slim

# System dependencies:
#   git          – clone target repositories
#   docker.io    – engine starts Memgraph container (requires Docker socket mount)
#   nodejs, npm  – SCIP indexers (scip-python, scip-typescript)
#   curl         – Node.js install
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    git \
    docker.io \
    curl \
    ca-certificates \
    gnupg && \
    # Install Node.js 20.x LTS (needed for SCIP indexers)
    curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*

# Install SCIP indexers (optional but recommended for cross-file analysis)
RUN npm install -g @sourcegraph/scip-python @sourcegraph/scip-typescript

WORKDIR /app

# Install engine (copy from build context: graphical-approach/)
COPY engine/ /app/engine/
RUN pip install --no-cache-dir /app/engine

# Install server dependencies
COPY API/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy server code
COPY API/server/ /app/server/

# Cloud Run uses PORT env var (default 8080)
ENV PORT=8080
EXPOSE ${PORT}

# Note: For local/VM usage, mount the Docker socket:
#   docker run -v /var/run/docker.sock:/var/run/docker.sock ...
#
# For Cloud Run, deploy Memgraph as a sidecar container on the same
# port (7687). The engine detects an existing Memgraph and reuses it.
CMD ["sh", "-c", "uvicorn server.main:app --host 0.0.0.0 --port ${PORT}"]
