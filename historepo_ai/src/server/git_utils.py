"""
Git utility functions for Portcullis server modules.

Provides shared helpers for git repository detection and hashing.
"""

import hashlib
import os
import subprocess
from typing import Optional


def find_git_root(path: str) -> Optional[str]:
    """
    Find the git repository root from a file path.

    Args:
        path: A file or directory path within a git repository

    Returns:
        The absolute path to the git repository root, or None if not found
    """
    try:
        # If path is a file, use its directory
        check_path = path if os.path.isdir(path) else os.path.dirname(path)
        if not check_path:
            return None
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=check_path,
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        # Best-effort detection: on any failure (git not installed, not a repo,
        # timeout, etc.), treat as "no git root found"
        pass
    return None


def get_repo_hash(file_path: str) -> str:
    """
    Derive a privacy-preserving repo hash from a file path.

    Finds the git root containing the file and returns a truncated SHA256 hash
    of the repository path. This allows correlating telemetry events from the
    same repository without exposing the actual path.

    Args:
        file_path: Path to a file within a git repository

    Returns:
        12-character hex hash of the git root path, or "unknown" if not in a repo
    """
    git_root = find_git_root(file_path)
    if git_root:
        return hashlib.sha256(git_root.encode()).hexdigest()[:12]
    return "unknown"
