"""
Stability metrics for CLI hotspot enrichment.

Computes temporal context for modified symbols using git history.
Lightweight — uses only subprocess git commands, no heavy service imports.
"""
import logging
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

REVERT_PATTERNS = [
    re.compile(r'\brevert(?:ed)?\b', re.IGNORECASE),
    re.compile(r'\bundo\b', re.IGNORECASE),
    re.compile(r'\brollback\b', re.IGNORECASE),
    re.compile(r'\bbacked?\s*out\b', re.IGNORECASE),
]


@dataclass
class StabilityMetric:
    """Temporal stability context for a symbol."""
    days_since_last_modified: int
    total_commits_since_last_touch: int
    total_modifications: int
    revert_count: int
    file_age_days: int
    oldest_blame_days: Optional[int]
    is_new: bool = False

    def format_line(self) -> str:
        """Format as a single Stability: line for CLI output."""
        if self.is_new:
            return "Stability: New symbol \u2014 no prior history."

        parts = []

        # Part 1: Recency
        if self.days_since_last_modified > 30:
            parts.append(
                f"Untouched for {self.days_since_last_modified} days "
                f"across {self.total_commits_since_last_touch} commits"
            )
        else:
            parts.append(f"Last modified {self.days_since_last_modified} days ago")

        # Part 2: Total modifications
        parts.append(f"Modified {self.total_modifications} times total")

        # Part 3: Revert history (only if > 0)
        if self.revert_count > 0:
            s = "s" if self.revert_count > 1 else ""
            parts.append(f"{self.revert_count} previous revert{s}")

        # Part 4: Oldest line age (only if available and significantly old)
        if self.oldest_blame_days and self.oldest_blame_days > 365:
            years = self.oldest_blame_days / 365
            parts.append(f"Contains code {years:.1f}+ years old")

        return "Stability: " + ". ".join(parts) + "."

    def to_dict(self) -> dict:
        """Serialize to dict for JSON output."""
        return {
            "is_new": self.is_new,
            "days_since_last_modified": self.days_since_last_modified,
            "total_commits_since_last_touch": self.total_commits_since_last_touch,
            "total_modifications": self.total_modifications,
            "revert_count": self.revert_count,
            "file_age_days": self.file_age_days,
            "oldest_blame_days": self.oldest_blame_days,
        }


def _run_git(args: list, repo_path: str, timeout: int) -> Optional[str]:
    """Run a git command and return stdout, or None on failure."""
    try:
        result = subprocess.run(
            ["git"] + args,
            capture_output=True, text=True,
            cwd=repo_path, timeout=timeout,
        )
        if result.returncode != 0:
            return None
        return result.stdout
    except (subprocess.TimeoutExpired, OSError) as e:
        logger.debug("git command failed: %s", e)
        return None


def _parse_iso_date(date_str: str) -> Optional[datetime]:
    """Parse an ISO 8601 date string from git --format=%aI."""
    try:
        # Handle timezone offset like +00:00 or -05:00
        return datetime.fromisoformat(date_str.strip())
    except (ValueError, AttributeError):
        return None


def _days_between(dt1: datetime, dt2: datetime) -> int:
    """Compute absolute days between two datetimes."""
    # Ensure both are timezone-aware for comparison
    if dt1.tzinfo is None:
        dt1 = dt1.replace(tzinfo=timezone.utc)
    if dt2.tzinfo is None:
        dt2 = dt2.replace(tzinfo=timezone.utc)
    return abs((dt1 - dt2).days)


def compute_stability(
    repo_path: str,
    file_path: str,
    parent_hash: str,
    symbol_name: str = "",
    lookback_commits: int = 500,
    timeout: int = 10,
) -> Optional[StabilityMetric]:
    """Compute stability metrics for a file at a given commit.

    Uses only git subprocess commands. Returns None if git commands fail.
    Never raises — stability is enrichment, not a blocker.
    """
    try:
        return _compute_stability_inner(
            repo_path, file_path, parent_hash, symbol_name,
            lookback_commits, timeout,
        )
    except Exception as e:
        logger.debug("Stability computation failed for %s: %s", file_path, e)
        return None


def _compute_stability_inner(
    repo_path: str,
    file_path: str,
    parent_hash: str,
    symbol_name: str,
    lookback_commits: int,
    timeout: int,
) -> Optional[StabilityMetric]:
    # ── Step 1: Get commit history for this file ──────────────────────
    log_output = _run_git(
        [
            "log", parent_hash,
            f"--max-count={lookback_commits}",
            "--format=%H %aI",
            "--follow", "--", file_path,
        ],
        repo_path, timeout,
    )

    # git command itself failed — can't determine anything
    if log_output is None:
        return None

    # Parse log lines: each is "hash iso_date"
    commits = []
    if log_output.strip():
        for line in log_output.strip().split('\n'):
            parts = line.split(' ', 1)
            if len(parts) != 2:
                continue
            commit_hash = parts[0]
            commit_date = _parse_iso_date(parts[1])
            if commit_date:
                commits.append((commit_hash, commit_date))

    # git log succeeded but returned zero commits — file is new in this diff.
    if not commits:
        return StabilityMetric(
            days_since_last_modified=0,
            total_commits_since_last_touch=0,
            total_modifications=0,
            revert_count=0,
            file_age_days=0,
            oldest_blame_days=None,
            is_new=True,
        )

    total_modifications = len(commits)
    most_recent_hash, most_recent_date = commits[0]
    _oldest_hash, oldest_date = commits[-1]

    # Get the parent commit's date for computing days_since_last_modified
    parent_date_str = _run_git(
        ["log", "-1", "--format=%aI", parent_hash],
        repo_path, timeout,
    )
    parent_date = _parse_iso_date(parent_date_str) if parent_date_str else None
    if parent_date is None:
        parent_date = datetime.now(timezone.utc)

    days_since_last_modified = _days_between(parent_date, most_recent_date)
    file_age_days = _days_between(parent_date, oldest_date)

    # ── Step 2: Commits since last touch ──────────────────────────────
    count_output = _run_git(
        ["rev-list", "--count", f"{most_recent_hash}..{parent_hash}"],
        repo_path, timeout,
    )
    total_commits_since_last_touch = 0
    if count_output and count_output.strip().isdigit():
        total_commits_since_last_touch = int(count_output.strip())

    # ── Step 3: Revert count ──────────────────────────────────────────
    subject_output = _run_git(
        [
            "log", parent_hash,
            f"--max-count={lookback_commits}",
            "--format=%H %s",
            "--follow", "--", file_path,
        ],
        repo_path, timeout,
    )
    revert_count = 0
    if subject_output:
        for line in subject_output.strip().split('\n'):
            # Skip the hash, get the subject
            parts = line.split(' ', 1)
            if len(parts) < 2:
                continue
            subject = parts[1]
            if any(pat.search(subject) for pat in REVERT_PATTERNS):
                revert_count += 1

    # ── Step 4: Blame age (best-effort) ───────────────────────────────
    oldest_blame_days = _compute_blame_age(
        repo_path, file_path, parent_hash, parent_date, timeout,
    )

    return StabilityMetric(
        days_since_last_modified=days_since_last_modified,
        total_commits_since_last_touch=total_commits_since_last_touch,
        total_modifications=total_modifications,
        revert_count=revert_count,
        file_age_days=file_age_days,
        oldest_blame_days=oldest_blame_days,
    )


def _compute_blame_age(
    repo_path: str,
    file_path: str,
    parent_hash: str,
    parent_date: datetime,
    timeout: int,
) -> Optional[int]:
    """Extract the oldest author-time from git blame porcelain output.

    Best-effort: returns None if blame fails or times out.
    """
    blame_output = _run_git(
        ["blame", "-p", parent_hash, "--", file_path],
        repo_path, timeout,
    )
    if not blame_output:
        return None

    oldest_ts = None
    for line in blame_output.split('\n'):
        if line.startswith('author-time '):
            try:
                ts = int(line.split(' ', 1)[1])
                if oldest_ts is None or ts < oldest_ts:
                    oldest_ts = ts
            except (ValueError, IndexError):
                continue

    if oldest_ts is None:
        return None

    blame_date = datetime.fromtimestamp(oldest_ts, tz=timezone.utc)
    return _days_between(parent_date, blame_date)
