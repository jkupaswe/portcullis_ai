"""
Commit sampling strategy for deep history analysis.

Selects commits that maximize information density for temporal
graph comparison. Operates on git metadata only — no SCIP indexing,
no file reads. Must be fast (<1s for 10K commits).
"""
import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional


@dataclass
class CommitInfo:
    """Lightweight commit metadata for sampling decisions."""
    hash: str
    timestamp: datetime
    author: str
    message: str
    files_changed: int
    is_tagged: bool
    is_merge: bool
    tag_name: Optional[str] = None


@dataclass
class SamplingConfig:
    """Configuration for commit sampling."""
    max_snapshots: int = 50          # Upper bound on total snapshots
    min_interval_days: int = 7       # Minimum gap between sampled commits
    always_include_tags: bool = True  # Always sample tagged releases
    always_include_merges: bool = False  # Optionally sample merge commits
    recency_bias: float = 0.6        # 0.0 = uniform, 1.0 = heavily recent


def sample_commits(
    all_commits: List[CommitInfo],
    config: SamplingConfig = None,
) -> List[CommitInfo]:
    """
    Select commits to snapshot for deep history analysis.

    Algorithm:
    1. Always include: first commit, HEAD, all tagged commits
    2. Divide remaining history into `max_snapshots` time-based buckets
    3. From each bucket, select the commit with the most file changes
       (proxy for "most architecturally significant")
    4. Apply recency bias: more buckets allocated to recent history

    Returns commits in chronological order (oldest first).

    IMPORTANT: The sampler operates on git metadata only — no SCIP
    indexing, no file reads. It must be fast (<1s for 10K commits).
    """
    if config is None:
        config = SamplingConfig()

    if not all_commits:
        return []

    # Ensure chronological order (oldest first)
    sorted_commits = sorted(all_commits, key=lambda c: c.timestamp)

    if len(sorted_commits) <= 2:
        return list(sorted_commits)

    # Step 1: Always-include set (first, HEAD, tagged, optionally merges)
    always_include = set()
    always_include.add(sorted_commits[0].hash)   # First commit
    always_include.add(sorted_commits[-1].hash)   # HEAD

    if config.always_include_tags:
        for c in sorted_commits:
            if c.is_tagged:
                always_include.add(c.hash)

    if config.always_include_merges:
        for c in sorted_commits:
            if c.is_merge:
                always_include.add(c.hash)

    # If always-include set already meets or exceeds budget, sub-sample
    # within the always-include set using the same bucket strategy to get
    # representative coverage across the full timeline (not just earliest N).
    always_commits = [c for c in sorted_commits if c.hash in always_include]
    if len(always_commits) >= config.max_snapshots:
        always_commits = _deduplicate_chronological(always_commits)
        # Guarantee first + last, then bucket-sample the middle
        pinned = {always_commits[0].hash, always_commits[-1].hash}
        middle = [c for c in always_commits if c.hash not in pinned]
        bucket_picks = _select_from_buckets(
            middle, config.max_snapshots - len(pinned), config.recency_bias
        )
        result = [c for c in always_commits if c.hash in pinned] + bucket_picks
        result = _deduplicate_chronological(result)
        if config.min_interval_days > 0:
            result = _apply_min_interval(
                result, config.min_interval_days, pinned
            )
        return result[:config.max_snapshots]

    # Step 2: Divide history into time-based buckets with recency bias
    remaining_budget = config.max_snapshots - len(always_commits)

    # Candidates: commits not already in always_include
    candidates = [c for c in sorted_commits if c.hash not in always_include]
    if not candidates:
        return _deduplicate_chronological(always_commits)

    # Step 3: Create buckets with recency bias
    bucket_selections = _select_from_buckets(
        candidates, remaining_budget, config.recency_bias
    )

    # Step 4: Apply minimum interval filter
    all_selected = always_commits + bucket_selections
    all_selected = _deduplicate_chronological(all_selected)

    if config.min_interval_days > 0:
        all_selected = _apply_min_interval(
            all_selected, config.min_interval_days, always_include
        )

    return all_selected[:config.max_snapshots]


def _select_from_buckets(
    candidates: List[CommitInfo],
    budget: int,
    recency_bias: float,
) -> List[CommitInfo]:
    """
    Divide candidates into time-weighted buckets and select the
    most architecturally significant commit from each.

    recency_bias controls bucket allocation:
    - 0.0: uniform distribution (equal-width time buckets)
    - 1.0: heavily recent (exponentially more buckets for recent history)
    """
    if not candidates or budget <= 0:
        return []

    if len(candidates) <= budget:
        return list(candidates)

    n_buckets = budget
    total = len(candidates)

    # Generate bucket boundaries using recency bias
    # Higher bias = more buckets allocated to recent commits
    boundaries = _compute_bucket_boundaries(total, n_buckets, recency_bias)

    selected = []
    for start, end in boundaries:
        bucket = candidates[start:end]
        if not bucket:
            continue
        # Select commit with most file changes (proxy for architectural significance)
        best = max(bucket, key=lambda c: c.files_changed)
        selected.append(best)

    return selected


def _compute_bucket_boundaries(
    total: int, n_buckets: int, recency_bias: float
) -> List[tuple]:
    """
    Compute bucket boundaries with recency bias.

    Returns list of (start_idx, end_idx) tuples.
    Items at higher indices are more recent.
    With recency_bias > 0, later (more recent) buckets get more items.
    """
    if n_buckets <= 0 or total <= 0:
        return []

    n_buckets = min(n_buckets, total)

    if recency_bias <= 0.0:
        # Uniform distribution
        boundaries = []
        for i in range(n_buckets):
            start = int(total * i / n_buckets)
            end = int(total * (i + 1) / n_buckets)
            boundaries.append((start, end))
        return boundaries

    # Non-uniform: use power curve to allocate more fine-grained
    # sampling to recent history (higher indices).
    # The exponent controls how aggressively we bias toward recent.
    exponent = 1.0 + recency_bias * 2.0  # bias=0.6 -> exponent=2.2

    # Generate n_buckets+1 breakpoints in [0, 1], then scale to [0, total].
    # We use 1 - (1-t)^exponent so that breakpoints are concentrated near
    # the END of the array (recent commits), giving more/smaller buckets
    # for recent history and fewer/larger buckets for old history.
    raw_breaks = []
    for i in range(n_buckets + 1):
        t = i / n_buckets
        scaled = 1.0 - math.pow(1.0 - t, exponent)
        raw_breaks.append(int(scaled * total))

    # Deduplicate and ensure boundaries are valid
    boundaries = []
    for i in range(len(raw_breaks) - 1):
        start = raw_breaks[i]
        end = raw_breaks[i + 1]
        if start < end and start < total:
            boundaries.append((start, min(end, total)))

    return boundaries


def _apply_min_interval(
    commits: List[CommitInfo],
    min_interval_days: int,
    always_include: set,
) -> List[CommitInfo]:
    """
    Filter out commits that are too close together in time.
    Always-include commits are never filtered.
    """
    if not commits:
        return []

    result = [commits[0]]  # Always keep first
    for c in commits[1:]:
        if c.hash in always_include:
            result.append(c)
            continue
        prev = result[-1]
        delta = abs((c.timestamp - prev.timestamp).total_seconds())
        if delta >= min_interval_days * 86400:
            result.append(c)

    return result


def _deduplicate_chronological(commits: List[CommitInfo]) -> List[CommitInfo]:
    """Remove duplicates while preserving chronological order."""
    seen = set()
    result = []
    for c in sorted(commits, key=lambda x: x.timestamp):
        if c.hash not in seen:
            seen.add(c.hash)
            result.append(c)
    return result
