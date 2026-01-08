"""
Telemetry configuration for Portcullis MCP Server.

PostHog API keys are client-safe by design (write-only).
They can only send events, not read data or access the dashboard.
"""

import os

# PostHog project key - safe to embed (write-only token)
# Development and production use the same key for now
POSTHOG_API_KEY = os.getenv(
    "PORTCULLIS_POSTHOG_KEY",
    "phc_zcEhIZZrPwB4THRLrPSaL0bB6Vv8l3lFcmvVuv4YUj3"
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
