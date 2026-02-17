"""
Hotspot Velocity Analysis (P0).

Tracks which symbols are accelerating or declining in dependency gravity
across snapshots. Uses only pre-computed hotspot_symbols from SnapshotMetrics.
No graph loads required.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..snapshot import GraphSnapshot
from ..symbol_normalizer import normalize_symbol_id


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
        delta = last_degree - first_degree

        trend = _classify_trend(
            degrees, first_degree, last_degree, acceleration_threshold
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
    acceleration_threshold: float,
) -> str:
    """
    Classify a symbol's trend based on its degree history.

    Uses a ratio-based formula: a symbol is "accelerating" when
    last_degree >= first_degree * acceleration_threshold (default 2.0x).

    This means Logger#info() going from 87→123 (1.41x) is "stable", not
    "accelerating" — the absolute delta doesn't matter, only the ratio.
    """
    if first_degree == 0 and last_degree == 0:
        return "disappeared"

    if first_degree == 0 and last_degree > 0:
        return "new"

    if first_degree > 0 and last_degree == 0:
        return "disappeared"

    if first_degree > 0 and last_degree >= first_degree * acceleration_threshold:
        return "accelerating"

    if last_degree < first_degree * 0.5:
        return "declining"

    return "stable"
