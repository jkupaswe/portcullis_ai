"""
Telemetry module for Portcullis MCP Server.

IDENTITY TIERS:
- Tier 1 (Default): Anonymous hashes only (repo_hash, machine_id)
- Tier 2 (Opt-in): Organization context (org_id, project_id, user_alias)
- Tier 3 (Debug): Full context with customer consent via debug token

See identity.py for detailed documentation.
"""

from .collector import telemetry, TelemetryCollector, TelemetryTimer
from .config import (
    POSTHOG_API_KEY,
    POSTHOG_HOST,
    TELEMETRY_ENABLED,
    IS_DEVELOPMENT,
)
from .identity import (
    IdentityResolver,
    AnonymousContext,
    OrganizationContext,
    DebugContext,
    DebugToken,
    get_dashboard_grouping_context,
    generate_support_token,
    resolve_debug_context,
)

__all__ = [
    # Collector
    "telemetry",
    "TelemetryCollector",
    "TelemetryTimer",
    # Config
    "POSTHOG_API_KEY",
    "POSTHOG_HOST",
    "TELEMETRY_ENABLED",
    "IS_DEVELOPMENT",
    # Identity (Tier 1-3)
    "IdentityResolver",
    "AnonymousContext",
    "OrganizationContext",
    "DebugContext",
    "DebugToken",
    # Convenience functions
    "get_dashboard_grouping_context",
    "generate_support_token",
    "resolve_debug_context",
]
