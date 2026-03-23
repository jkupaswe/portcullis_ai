"""Git utilities for repo detection, cloning, and branch checkout."""

from __future__ import annotations

import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


def detect_current_repo() -> Optional[Path]:
    """Walk up from cwd to find a .git directory."""
    candidate = Path.cwd()
    while candidate != candidate.parent:
        if (candidate / ".git").exists():
            return candidate
        candidate = candidate.parent
    return None


def clone_repo(
    github_repo: str,
    branch: Optional[str] = None,
    github_token: Optional[str] = None,
) -> Path:
    """Clone a GitHub repository into a temporary directory.

    Parameters
    ----------
    github_repo:
        owner/name format, e.g. ``"pallets/flask"``.
    branch:
        Branch to checkout after clone.  ``None`` = default branch.
    github_token:
        If provided, use token-based authentication for private repos.
        The URL becomes ``https://x-access-token:<token>@github.com/owner/repo.git``.

    Returns
    -------
    Path to the cloned repository root.
    """
    if github_token:
        url = f"https://x-access-token:{github_token}@github.com/{github_repo}.git"
    else:
        url = f"https://github.com/{github_repo}.git"
    dest = Path(tempfile.mkdtemp(prefix="portcullis_clone_"))
    cmd = ["git", "clone", "--depth", "1"]
    if branch:
        cmd += ["--branch", branch]
    cmd += [url, str(dest)]

    # Log without token for security
    log_url = f"https://github.com/{github_repo}.git"
    logger.info("Cloning %s (branch=%s) → %s", log_url, branch or "default", dest)
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        # Strip token from error output
        stderr = result.stderr.strip()
        if github_token:
            stderr = stderr.replace(github_token, "***")
        raise RuntimeError(f"git clone failed:\n{stderr}")
    return dest


def checkout_branch(repo_path: Path, branch: str) -> None:
    """Checkout the specified branch in an existing local repository."""
    result = subprocess.run(
        ["git", "checkout", branch],
        cwd=str(repo_path),
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"git checkout {branch} failed:\n{result.stderr.strip()}"
        )
    logger.info("Checked out branch: %s", branch)


def get_current_branch(repo_path: Path) -> str:
    """Return the currently checked-out branch name."""
    result = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=str(repo_path),
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.returncode == 0:
        return result.stdout.strip()
    return "unknown"


def get_repo_name(repo_path: Path) -> str:
    """Derive a human-readable repository name from the remote or directory name."""
    result = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=str(repo_path),
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.returncode == 0:
        url = result.stdout.strip()
        # "https://github.com/owner/name.git" or "git@github.com:owner/name.git"
        name = url.rstrip("/").rsplit("/", 1)[-1]
        if name.endswith(".git"):
            name = name[:-4]
        # Include owner
        parts = url.replace(":", "/").rstrip("/").rsplit("/", 2)
        if len(parts) >= 2:
            owner = parts[-2].split("/")[-1]
            return f"{owner}/{name}"
        return name
    return repo_path.name


def resolve_branch(repo_path: Path, requested: Optional[str]) -> str:
    """Determine the branch to analyse.

    If *requested* is given, use it.  Otherwise use the currently checked-out
    branch.  Falls back to ``main`` then ``master`` only when HEAD is detached.
    """
    if requested:
        return requested

    # Prefer the branch the repo already has checked out
    current = get_current_branch(repo_path)
    if current and current not in ("HEAD", "unknown"):
        return current

    # Detached HEAD — fall back to main/master
    for candidate in ("main", "master"):
        result = subprocess.run(
            ["git", "rev-parse", "--verify", candidate],
            cwd=str(repo_path),
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            return candidate

    return current or "main"
