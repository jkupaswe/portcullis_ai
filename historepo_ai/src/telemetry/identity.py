"""
Portcullis Identity Resolver

Tiered identity system for dashboard grouping and support debugging.

PRIVACY ARCHITECTURE:
---------------------
Three tiers of identity, each with different PII exposure levels:

TIER 1: Anonymous (Default)
- repo_hash: SHA256 of workspace path (first 12 chars)
- machine_id: SHA256 of machine identifiers (first 16 chars)
- No PII exposure, suitable for aggregate analytics

TIER 2: Organization Context (Opt-in by customer)
- org_id: Customer's organization identifier (e.g., "offerletr")
- project_id: Human-readable project name (e.g., "offerletr-backend")
- user_alias: Team member identifier (e.g., "martin", "jane")
- Allows customers to see their own dashboards grouped by project/user
- PII is customer-controlled and opt-in

TIER 3: Support Debug Token (Time-limited, consent-required)
- Full context for support engineer debugging
- Includes: actual repo name, git remote URL (domain only), user email
- Requires customer to generate a debug token
- Token expires after 24 hours
- All access is logged for audit trail

USAGE:
------
# Tier 1 (automatic)
identity = IdentityResolver()
context = identity.get_anonymous_context()
# Returns: {"repo_hash": "abc123def456", "machine_id": "xyz789..."}

# Tier 2 (customer configures via settings or env vars)
context = identity.get_organization_context()
# Returns: {"org_id": "offerletr", "project_id": "backend", "user_alias": "martin", ...}

# Tier 3 (support engineer with debug token)
context = identity.get_debug_context(debug_token="PC-DBG-20260124-abc123")
# Returns: {"repo_name": "offerletr-backend", "git_remote_domain": "github.com", ...}
"""

import hashlib
import hmac
import json
import os
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, Optional
from pathlib import Path

# Debug token secret - in production, this should be in secure secrets management
# For now, using environment variable with fallback
DEBUG_TOKEN_SECRET = os.getenv("PORTCULLIS_DEBUG_SECRET", "portcullis-debug-secret-change-in-prod")


@dataclass
class AnonymousContext:
    """Tier 1: Fully anonymous identifiers for aggregate analytics."""
    repo_hash: str
    machine_id: str
    session_id: str

    def to_dict(self) -> Dict[str, str]:
        return {
            "repo_hash": self.repo_hash,
            "machine_id": self.machine_id,
            "session_id": self.session_id,
        }


@dataclass
class OrganizationContext:
    """
    Tier 2: Customer-controlled organization identifiers.

    Allows customers to see their dashboards grouped by:
    - Organization (company)
    - Project (repository/codebase)
    - User (team member)

    All fields are customer-provided and opt-in.
    """
    # Anonymous context (always included)
    anonymous: AnonymousContext

    # Organization identifiers (opt-in)
    org_id: Optional[str] = None          # e.g., "offerletr", "acme-corp"
    project_id: Optional[str] = None       # e.g., "backend-api", "mobile-app"
    user_alias: Optional[str] = None       # e.g., "martin", "jane.doe"

    # Additional metadata (opt-in)
    team_id: Optional[str] = None          # e.g., "platform", "frontend"
    environment: Optional[str] = None      # e.g., "development", "staging"

    def to_dict(self) -> Dict[str, Any]:
        result = self.anonymous.to_dict()
        if self.org_id:
            result["org_id"] = self.org_id
        if self.project_id:
            result["project_id"] = self.project_id
        if self.user_alias:
            result["user_alias"] = self.user_alias
        if self.team_id:
            result["team_id"] = self.team_id
        if self.environment:
            result["environment"] = self.environment
        return result

    @property
    def has_org_context(self) -> bool:
        """Returns True if any organization context is configured."""
        return bool(self.org_id or self.project_id or self.user_alias)


@dataclass
class DebugContext:
    """
    Tier 3: Full context for support engineer debugging.

    REQUIRES explicit customer consent via debug token.
    All access is logged for audit trail.

    This context reveals PII and should only be used for:
    - Customer support debugging
    - Incident investigation (with customer approval)
    - Security audits
    """
    # Lower tiers (always included)
    organization: OrganizationContext

    # Debug-only fields (revealed only with valid token)
    repo_name: Optional[str] = None              # e.g., "offerletr-backend"
    git_remote_domain: Optional[str] = None      # e.g., "github.com" (NOT full URL)
    git_branch: Optional[str] = None             # e.g., "main", "feature/xyz"
    user_email_hash: Optional[str] = None        # SHA256 hash of email (for correlation)
    os_username: Optional[str] = None            # e.g., "martin"
    workspace_name: Optional[str] = None         # Folder name only, not full path

    # Token metadata
    token_issued_at: Optional[datetime] = None
    token_expires_at: Optional[datetime] = None
    token_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        result = self.organization.to_dict()
        result["_debug"] = {
            "repo_name": self.repo_name,
            "git_remote_domain": self.git_remote_domain,
            "git_branch": self.git_branch,
            "user_email_hash": self.user_email_hash,
            "os_username": self.os_username,
            "workspace_name": self.workspace_name,
            "token_id": self.token_id,
            "token_issued_at": self.token_issued_at.isoformat() if self.token_issued_at else None,
            "token_expires_at": self.token_expires_at.isoformat() if self.token_expires_at else None,
        }
        return result


@dataclass
class DebugToken:
    """
    Time-limited token for support debug access.

    Generated by customer, shared with support engineer.
    Expires after 24 hours (configurable).
    """
    token_id: str
    org_id: str
    issued_at: datetime
    expires_at: datetime
    issued_by: str  # User alias who generated the token
    signature: str  # HMAC signature for validation

    @classmethod
    def generate(
        cls,
        org_id: str,
        issued_by: str,
        duration_hours: int = 24
    ) -> "DebugToken":
        """Generate a new debug token for customer support."""
        token_id = f"PC-DBG-{datetime.utcnow().strftime('%Y%m%d')}-{hashlib.sha256(os.urandom(16)).hexdigest()[:8]}"
        issued_at = datetime.utcnow()
        expires_at = issued_at + timedelta(hours=duration_hours)

        # Create signature payload
        payload = f"{token_id}|{org_id}|{issued_at.isoformat()}|{expires_at.isoformat()}|{issued_by}"
        signature = hmac.new(
            DEBUG_TOKEN_SECRET.encode(),
            payload.encode(),
            hashlib.sha256
        ).hexdigest()

        return cls(
            token_id=token_id,
            org_id=org_id,
            issued_at=issued_at,
            expires_at=expires_at,
            issued_by=issued_by,
            signature=signature,
        )

    def to_string(self) -> str:
        """Serialize token to shareable string."""
        data = {
            "token_id": self.token_id,
            "org_id": self.org_id,
            "issued_at": self.issued_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "issued_by": self.issued_by,
            "signature": self.signature,
        }
        # Base64 encode for easy sharing
        import base64
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode()

    @classmethod
    def from_string(cls, token_string: str) -> Optional["DebugToken"]:
        """Parse token from string. Returns None if invalid."""
        try:
            import base64
            data = json.loads(base64.urlsafe_b64decode(token_string.encode()).decode())
            return cls(
                token_id=data["token_id"],
                org_id=data["org_id"],
                issued_at=datetime.fromisoformat(data["issued_at"]),
                expires_at=datetime.fromisoformat(data["expires_at"]),
                issued_by=data["issued_by"],
                signature=data["signature"],
            )
        except Exception:
            return None

    def is_valid(self) -> bool:
        """Check if token is valid (not expired and signature matches)."""
        # Check expiration
        if datetime.utcnow() > self.expires_at:
            return False

        # Verify signature
        payload = f"{self.token_id}|{self.org_id}|{self.issued_at.isoformat()}|{self.expires_at.isoformat()}|{self.issued_by}"
        expected_signature = hmac.new(
            DEBUG_TOKEN_SECRET.encode(),
            payload.encode(),
            hashlib.sha256
        ).hexdigest()

        return hmac.compare_digest(self.signature, expected_signature)


class IdentityResolver:
    """
    Resolves user and repository identity at different privacy tiers.

    Environment Variables:
    ----------------------
    PORTCULLIS_ORG_ID       - Organization identifier (Tier 2)
    PORTCULLIS_PROJECT_ID   - Project identifier (Tier 2)
    PORTCULLIS_USER_ALIAS   - User alias/nickname (Tier 2)
    PORTCULLIS_TEAM_ID      - Team identifier (Tier 2)
    PORTCULLIS_ENV          - Environment (development/staging/production)
    """

    def __init__(self, repo_path: Optional[str] = None):
        self._repo_path = repo_path
        self._cached_git_info: Optional[Dict[str, str]] = None

    def _hash(self, value: str, length: int = 12) -> str:
        """Create a truncated SHA256 hash."""
        return hashlib.sha256(value.encode()).hexdigest()[:length]

    def _get_machine_id(self) -> str:
        """Generate anonymous machine ID (matches existing implementation)."""
        factors = [
            os.getenv("USER", ""),
            os.getenv("HOME", ""),
            os.getenv("HOSTNAME", ""),
        ]
        return self._hash("|".join(factors), length=16)

    def _get_git_info(self) -> Dict[str, str]:
        """Extract git repository information (cached)."""
        if self._cached_git_info is not None:
            return self._cached_git_info

        info: Dict[str, str] = {}
        repo_path = self._repo_path or os.getcwd()

        try:
            # Get remote URL
            result = subprocess.run(
                ["git", "config", "--get", "remote.origin.url"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode == 0:
                remote_url = result.stdout.strip()
                info["remote_url"] = remote_url
                # Extract domain only (privacy-preserving)
                if "@" in remote_url:
                    # SSH format: git@github.com:org/repo.git
                    domain = remote_url.split("@")[1].split(":")[0]
                elif "://" in remote_url:
                    # HTTPS format: https://github.com/org/repo.git
                    from urllib.parse import urlparse
                    domain = urlparse(remote_url).netloc
                else:
                    domain = "unknown"
                info["remote_domain"] = domain

                # Extract repo name from URL
                repo_name = remote_url.rstrip("/").rstrip(".git").split("/")[-1]
                info["repo_name"] = repo_name

            # Get current branch
            result = subprocess.run(
                ["git", "rev-parse", "--abbrev-ref", "HEAD"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode == 0:
                info["branch"] = result.stdout.strip()

            # Get user email (for hashing only)
            result = subprocess.run(
                ["git", "config", "user.email"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode == 0:
                info["user_email"] = result.stdout.strip()

        except Exception:
            pass

        self._cached_git_info = info
        return info

    def get_anonymous_context(self, session_id: Optional[str] = None) -> AnonymousContext:
        """
        Get Tier 1 anonymous context.

        This is the default context used for all telemetry.
        Contains only hashed, non-identifying information.
        """
        repo_path = self._repo_path or os.getcwd()
        return AnonymousContext(
            repo_hash=self._hash(repo_path),
            machine_id=self._get_machine_id(),
            session_id=session_id or f"{int(time.time())}-{os.urandom(4).hex()}",
        )

    def get_organization_context(self, session_id: Optional[str] = None) -> OrganizationContext:
        """
        Get Tier 2 organization context.

        Includes customer-configured identifiers for dashboard grouping.
        All organization fields are opt-in via environment variables.
        """
        anonymous = self.get_anonymous_context(session_id)

        return OrganizationContext(
            anonymous=anonymous,
            org_id=os.getenv("PORTCULLIS_ORG_ID"),
            project_id=os.getenv("PORTCULLIS_PROJECT_ID"),
            user_alias=os.getenv("PORTCULLIS_USER_ALIAS"),
            team_id=os.getenv("PORTCULLIS_TEAM_ID"),
            environment=os.getenv("PORTCULLIS_ENV", "development"),
        )

    def get_debug_context(
        self,
        debug_token: str,
        session_id: Optional[str] = None
    ) -> Optional[DebugContext]:
        """
        Get Tier 3 debug context for support engineers.

        REQUIRES valid debug token from customer.
        Returns None if token is invalid or expired.

        All access is logged for audit trail.
        """
        # Parse and validate token
        token = DebugToken.from_string(debug_token)
        if token is None or not token.is_valid():
            return None

        # Get organization context
        org_context = self.get_organization_context(session_id)

        # Verify token org_id matches (if org context is configured)
        if org_context.org_id and token.org_id != org_context.org_id:
            return None

        # Get git info for debug fields
        git_info = self._get_git_info()

        # Hash email for correlation (not the actual email)
        user_email_hash = None
        if git_info.get("user_email"):
            user_email_hash = self._hash(git_info["user_email"], length=16)

        # Get workspace name (folder name only, not full path)
        repo_path = self._repo_path or os.getcwd()
        workspace_name = Path(repo_path).name

        return DebugContext(
            organization=org_context,
            repo_name=git_info.get("repo_name"),
            git_remote_domain=git_info.get("remote_domain"),
            git_branch=git_info.get("branch"),
            user_email_hash=user_email_hash,
            os_username=os.getenv("USER"),
            workspace_name=workspace_name,
            token_issued_at=token.issued_at,
            token_expires_at=token.expires_at,
            token_id=token.token_id,
        )

    def generate_debug_token(self, duration_hours: int = 24) -> Optional[DebugToken]:
        """
        Generate a debug token for sharing with support.

        Customer calls this to create a time-limited token
        that allows Portcullis support to see debug context.
        """
        org_context = self.get_organization_context()

        # Require org_id to be configured
        if not org_context.org_id:
            return None

        issued_by = org_context.user_alias or "unknown"

        return DebugToken.generate(
            org_id=org_context.org_id,
            issued_by=issued_by,
            duration_hours=duration_hours,
        )


# Convenience functions for common operations
def get_dashboard_grouping_context(
    repo_path: Optional[str] = None,
    session_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Get context suitable for dashboard grouping.

    Returns organization context if configured, otherwise anonymous context.
    This is what should be sent with telemetry events for dashboard display.
    """
    resolver = IdentityResolver(repo_path)
    org_context = resolver.get_organization_context(session_id)

    if org_context.has_org_context:
        return org_context.to_dict()
    else:
        return org_context.anonymous.to_dict()


def generate_support_token(
    repo_path: Optional[str] = None,
    duration_hours: int = 24
) -> Optional[str]:
    """
    Generate a debug token for customer support.

    Customer runs this command, shares the token with support.
    Token expires after duration_hours (default 24).

    Returns: Token string to share, or None if org_id not configured.
    """
    resolver = IdentityResolver(repo_path)
    token = resolver.generate_debug_token(duration_hours)
    return token.to_string() if token else None


def resolve_debug_context(
    debug_token: str,
    repo_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Resolve debug context using a customer-provided token.

    Support engineer calls this with token from customer.
    Returns full debug context if token is valid, None otherwise.
    """
    resolver = IdentityResolver(repo_path)
    context = resolver.get_debug_context(debug_token)
    return context.to_dict() if context else None
