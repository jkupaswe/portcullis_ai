"""Portcullis API – FastAPI application entry point."""

from __future__ import annotations

import logging

from fastapi import FastAPI

from app.config import get_settings
from app.routers import analyze, status

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)

settings = get_settings()

app = FastAPI(
    title="Portcullis API",
    description=(
        "REST API service that triggers Portcullis code analysis jobs on "
        "Cloud Run and reports their status."
    ),
    version="0.1.0",
)

app.include_router(analyze.router, tags=["Analysis"])
app.include_router(status.router, tags=["Status"])


@app.get("/health", tags=["Health"])
async def health() -> dict[str, str]:
    """Simple health-check endpoint."""
    return {"status": "ok", "env": settings.portcullis_env}
