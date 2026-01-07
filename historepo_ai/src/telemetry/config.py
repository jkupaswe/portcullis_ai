"""
Telemetry configuration for Portcullis MCP Server.

PostHog API keys are client-safe by design (write-only).
They can only send events, not read data or access the dashboard.
"""

import os

# PostHog project key - safe to embed (write-only token)
# Development and production use the same key for now
# TODO: Replace with actual PostHog project key before production release
POSTHOG_API_KEY = os.getenv(
    "PORTCULLIS_POSTHOG_KEY",
    "phc_your_project_key_here"
)

# PostHog host - use cloud by default
POSTHOG_HOST = os.getenv(
    "PORTCULLIS_POSTHOG_HOST",
    "https://us.i.posthog.com"
)

# Feature flag for telemetry
TELEMETRY_ENABLED = os.getenv(
    "PORTCULLIS_TELEMETRY_ENABLED",
    "true"
).lower() in ("true", "1", "yes")

# Check if we're in development mode
IS_DEVELOPMENT = os.getenv("PORTCULLIS_ENV", "production") == "development"
