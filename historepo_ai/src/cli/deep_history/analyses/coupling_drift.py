"""
Coupling Drift Analysis (P0).

Tracks how coupling between package pairs evolves over time using
the typed_edge_matrix from SnapshotMetrics. No graph loads required.

Key metric: coupling density = cross_package_edges / (package_count^2).

Delta calculations use OLS regression over the full timeline rather
than a fragile first-vs-last comparison, making results stable across
different snapshot counts.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from ..snapshot import GraphSnapshot
from .trend_utils import predicted_delta


@dataclass
class PackagePairDrift:
    """Coupling drift between a specific package pair."""
    source_package: str
    target_package: str
    edge_type: str
    counts: List[int]  # edge count at each snapshot
    first_count: int
    last_count: int
    delta: int
    trend: str  # "growing", "shrinking", "stable", "new", "removed"


@dataclass
class CouplingDriftResult:
    """Result of coupling drift analysis."""
    pair_drifts: List[PackagePairDrift]
    density_timeline: List[float]  # coupling density at each snapshot
    first_density: float
    last_density: float
    density_delta: float
    density_pct_change: float
    architecture_health: str  # "improving", "degrading", "stable", "insufficient_data"
    snapshot_count: int
    growing_pairs: List[PackagePairDrift]
    shrinking_pairs: List[PackagePairDrift]


def compute_coupling_drift(
    snapshots: List[GraphSnapshot],
    min_delta: int = 3,
) -> CouplingDriftResult:
    """
    Compute coupling drift across snapshots.

    Args:
        snapshots: Chronologically ordered list of GraphSnapshot objects.
        min_delta: Minimum absolute delta to include a pair in results.

    Returns:
        CouplingDriftResult with density timeline and per-pair drifts.
    """
    valid = [s for s in snapshots if not s.failed and s.metrics]

    if len(valid) < 2:
        return CouplingDriftResult(
            pair_drifts=[], density_timeline=[], first_density=0.0,
            last_density=0.0, density_delta=0.0, density_pct_change=0.0,
            architecture_health="insufficient_data", snapshot_count=len(valid),
            growing_pairs=[], shrinking_pairs=[],
        )

    # Compute density timeline
    density_timeline = []
    for snap in valid:
        m = snap.metrics
        pkg_count = m.package_count
        cross_edges = m.cross_package_edges
        density = cross_edges / (pkg_count * pkg_count) if pkg_count > 1 else 0.0
        density_timeline.append(density)

    first_density = density_timeline[0]
    last_density = density_timeline[-1]

    # Use OLS regression for the density delta instead of first-vs-last,
    # so the overall density trend is robust to endpoint jitter.
    density_delta = predicted_delta(density_timeline)
    density_pct_change = (density_delta / first_density * 100) if first_density > 0 else 0.0

    # Collect all (src_pkg, tgt_pkg, edge_type) across snapshots
    all_keys: Set[Tuple[str, str, str]] = set()
    for snap in valid:
        for entry in snap.metrics.typed_edge_matrix:
            src, tgt, etype, count = entry
            if count > 0:
                all_keys.add((src, tgt, etype))

    # Build per-pair timelines
    pair_drifts: List[PackagePairDrift] = []
    for key in all_keys:
        src, tgt, etype = key
        counts = []
        for snap in valid:
            # Look up count in this snapshot's matrix
            count = 0
            for entry in snap.metrics.typed_edge_matrix:
                if (entry[0], entry[1], entry[2]) == (src, tgt, etype):
                    count = entry[3]
                    break
            counts.append(count)

        first_count = counts[0]
        last_count = counts[-1]

        # Use OLS regression instead of first-vs-last
        delta = round(predicted_delta([float(c) for c in counts]))

        if abs(delta) < min_delta:
            continue

        trend = _classify_pair_trend(first_count, last_count, delta)

        pair_drifts.append(PackagePairDrift(
            source_package=src,
            target_package=tgt,
            edge_type=etype,
            counts=counts,
            first_count=first_count,
            last_count=last_count,
            delta=delta,
            trend=trend,
        ))

    pair_drifts.sort(key=lambda p: (-abs(p.delta), p.source_package))

    growing = [p for p in pair_drifts if p.trend == "growing"]
    shrinking = [p for p in pair_drifts if p.trend == "shrinking"]

    # Determine architecture health from density trend
    architecture_health = _classify_health(
        density_timeline, density_pct_change
    )

    return CouplingDriftResult(
        pair_drifts=pair_drifts,
        density_timeline=density_timeline,
        first_density=first_density,
        last_density=last_density,
        density_delta=density_delta,
        density_pct_change=density_pct_change,
        architecture_health=architecture_health,
        snapshot_count=len(valid),
        growing_pairs=growing,
        shrinking_pairs=shrinking,
    )


def _classify_pair_trend(first_count: int, last_count: int, delta: int) -> str:
    """
    Classify a package pair's coupling trend.

    Structural-break detection (new/removed) uses endpoint values.
    Growing/shrinking uses the regression-based delta.
    """
    if first_count == 0 and last_count > 0:
        return "new"
    if first_count > 0 and last_count == 0:
        return "removed"
    if delta > 0:
        return "growing"
    if delta < 0:
        return "shrinking"
    return "stable"


def _classify_health(
    density_timeline: List[float],
    density_pct_change: float,
) -> str:
    """
    Classify architecture health based on coupling density trend.

    - "improving": density decreased by >10%
    - "degrading": density increased by >10%
    - "stable": within +-10%
    """
    if density_pct_change < -10.0:
        return "improving"
    elif density_pct_change > 10.0:
        return "degrading"
    return "stable"
