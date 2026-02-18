"""
Hotspot Velocity Analysis (P0).

Tracks which symbols are accelerating or declining in dependency gravity
across snapshots. Uses only pre-computed hotspot_symbols from SnapshotMetrics.
No graph loads required.

Delta calculation uses OLS regression over the full degree timeline rather
than a fragile first-vs-last comparison, making results stable across
different snapshot counts.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..snapshot import GraphSnapshot
from ..symbol_normalizer import normalize_symbol_id
from .trend_utils import predicted_delta


@dataclass
class HotspotTrajectory:
    """Trajectory of a single symbol's in-degree across snapshots."""
    symbol: str
    degrees: List[int]  # in-degree at each snapshot (0 if absent)
    first_degree: int
    last_degree: int
    delta: int
    trend: str  # "accelerating", "declining", "stable", "new", "disappeared"


@dataclass
class HotspotVelocityResult:
    """Result of hotspot velocity analysis."""
    trajectories: List[HotspotTrajectory]
    snapshot_count: int
    top_accelerating: List[HotspotTrajectory]
    top_declining: List[HotspotTrajectory]
    stable_hotspots: List[HotspotTrajectory]
    new_hotspots: List[HotspotTrajectory]


def compute_hotspot_velocity(
    snapshots: List[GraphSnapshot],
    top_n: int = 100,
    acceleration_threshold: float = 2.0,
) -> HotspotVelocityResult:
    """
    Compute hotspot velocity across snapshots.

    Args:
        snapshots: Chronologically ordered list of GraphSnapshot objects.
        top_n: Number of top trajectories to include in results.
        acceleration_threshold: Multiplier threshold for "accelerating" classification.
            A symbol is "accelerating" if last_degree >= first_degree * threshold.

    Returns:
        HotspotVelocityResult with classified trajectories.
    """
    valid = [s for s in snapshots if not s.failed and s.metrics]

    if not valid:
        return HotspotVelocityResult(
            trajectories=[], snapshot_count=0,
            top_accelerating=[], top_declining=[],
            stable_hotspots=[], new_hotspots=[],
        )

    # Collect all symbols that appear in any snapshot's hotspot list.
    # Normalize IDs to merge symbols that differ only by version field.
    all_canonical: set = set()
    for snap in valid:
        for sym, _ in snap.metrics.hotspot_symbols:
            all_canonical.add(normalize_symbol_id(sym))

    # Build degree timeline per canonical symbol.
    # For each snapshot, build a normalized hotspot map, taking the max
    # in-degree if multiple raw IDs map to the same canonical ID.
    symbol_degrees: Dict[str, List[int]] = {}
    for canonical in all_canonical:
        degrees = []
        for snap in valid:
            normalized_map: Dict[str, int] = {}
            for raw_sym, deg in snap.metrics.hotspot_symbols:
                norm = normalize_symbol_id(raw_sym)
                normalized_map[norm] = max(normalized_map.get(norm, 0), deg)
            degrees.append(normalized_map.get(canonical, 0))
        symbol_degrees[canonical] = degrees

    # Classify trajectories
    trajectories: List[HotspotTrajectory] = []
    for sym, degrees in symbol_degrees.items():
        first_degree = degrees[0]
        last_degree = degrees[-1]

        # Use OLS regression across the full timeline instead of
        # first-vs-last, so the delta is robust to endpoint jitter.
        delta = round(predicted_delta([float(d) for d in degrees]))

        trend = _classify_trend(
            degrees, first_degree, last_degree, delta, acceleration_threshold
        )

        trajectories.append(HotspotTrajectory(
            symbol=sym,
            degrees=degrees,
            first_degree=first_degree,
            last_degree=last_degree,
            delta=delta,
            trend=trend,
        ))

    # Sort by absolute delta descending
    trajectories.sort(key=lambda t: (-abs(t.delta), -t.last_degree))

    # Classify into buckets
    accelerating = [t for t in trajectories if t.trend == "accelerating"]
    declining = [t for t in trajectories if t.trend == "declining"]
    stable = [t for t in trajectories if t.trend == "stable"]
    new = [t for t in trajectories if t.trend == "new"]

    return HotspotVelocityResult(
        trajectories=trajectories[:top_n],
        snapshot_count=len(valid),
        top_accelerating=accelerating[:top_n],
        top_declining=declining[:top_n],
        stable_hotspots=stable[:top_n],
        new_hotspots=new[:top_n],
    )


def _classify_trend(
    degrees: List[int],
    first_degree: int,
    last_degree: int,
    delta: int,
    acceleration_threshold: float,
) -> str:
    """
    Classify a symbol's trend based on its degree history.

    Structural-break detection (new/disappeared) uses the actual endpoint
    values, since a symbol that didn't exist at snapshot[0] IS new
    regardless of what the regression says. Ratio-based acceleration and
    decline thresholds use the regression-based delta to be robust to
    endpoint jitter.
    """
    # Structural-break: symbol absent from both endpoints
    if first_degree == 0 and last_degree == 0:
        return "disappeared"

    # Structural-break: symbol genuinely appeared after the start
    if first_degree == 0 and last_degree > 0:
        return "new"

    # Structural-break: symbol genuinely gone by the end
    if first_degree > 0 and last_degree == 0:
        return "disappeared"

    # For symbols present at both endpoints, use regression delta for
    # trend classification. The ratio test uses the regression-predicted
    # last value (first_degree + delta) to avoid endpoint sensitivity.
    predicted_last = first_degree + delta
    if first_degree > 0 and predicted_last >= first_degree * acceleration_threshold:
        return "accelerating"

    if predicted_last < first_degree * 0.5:
        return "declining"

    return "stable"
