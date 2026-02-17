"""
Symbol Stability Score — identifies load-bearing symbols in the codebase.

Consumes the same hotspot_symbols data as hotspot_velocity.py but asks the
opposite question: which symbols are consistently high-in-degree AND
unchanging? These are the most dangerous to modify because they're structural
load-bearing infrastructure that the rest of the codebase depends on stably.

This is a P1 metrics-only analysis. No graph loads required.

Carry-forward: The symbol stability data powers a future Chesterton's Fence
warning in the PR gate:

    WARNING: CHESTERTON'S FENCE: SymbolInfo# has been stable at 162 in-degree
    across 8 snapshots (6 weeks). It is load-bearing infrastructure.
    Modifying it affects 162 direct dependents.
    Proceed with architectural review.

This is NOT part of the current implementation. The current implementation
just identifies the candidates; the warning system consumes this data later.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional
import statistics

from ..snapshot import GraphSnapshot
from ..symbol_normalizer import (
    normalize_symbol_id,
    extract_display_name,
    extract_project_name,
)


@dataclass
class SymbolStabilityProfile:
    """Stability profile of a single symbol across the snapshot window."""
    symbol_id: str           # Canonical (version-normalized) symbol ID
    display_name: str        # Human-readable short name

    # Presence
    snapshots_present: int   # How many snapshots this symbol appeared in top-N
    total_snapshots: int     # Total snapshot count (for computing presence ratio)
    presence_ratio: float    # snapshots_present / total_snapshots (1.0 = every snapshot)

    # In-degree trajectory
    in_degrees: List[int]    # In-degree at each snapshot where symbol was present
    min_in_degree: int
    max_in_degree: int
    mean_in_degree: float
    in_degree_variance: float  # Statistical variance of in_degrees

    # Stability score: 0.0 (volatile) to 1.0 (perfectly stable)
    # Formula: presence_ratio * (1.0 - normalized_variance)
    # where normalized_variance = min(variance / mean^2, 1.0)
    stability_score: float

    # Classification (mirrors boundary_stability.py tiering)
    tier: str  # "load_bearing" | "established" | "moderate" | "volatile"

    # Chesterton's Fence candidate flag
    is_chesterton_candidate: bool


@dataclass
class SymbolStabilityResult:
    """Result of symbol stability analysis across all snapshots."""

    # Tiered lists (sorted by stability_score descending within each tier)
    load_bearing: List[SymbolStabilityProfile] = field(default_factory=list)
    established: List[SymbolStabilityProfile] = field(default_factory=list)
    moderate: List[SymbolStabilityProfile] = field(default_factory=list)
    volatile: List[SymbolStabilityProfile] = field(default_factory=list)

    # Summary stats
    total_tracked: int = 0
    median_stability_score: float = 0.0
    chesterton_candidates: int = 0

    # Per-project breakdown (project_name -> count of load_bearing symbols)
    load_bearing_by_project: Dict[str, int] = field(default_factory=dict)


def compute_symbol_stability(
    snapshots: List[GraphSnapshot],
    top_n: int = 100,
    min_chesterton_in_degree: int = 10,
) -> SymbolStabilityResult:
    """
    Compute stability scores for symbols that appear in any snapshot's
    hotspot list (top-N by in-degree).

    Args:
        snapshots: Chronologically ordered list of GraphSnapshot objects.
        top_n: Not used for filtering (we take all hotspot_symbols); kept
            for API consistency with hotspot_velocity.
        min_chesterton_in_degree: Hard floor for Chesterton candidate.
            Prevents stable-but-trivial symbols from triggering warnings.

    Returns:
        SymbolStabilityResult with tiered symbol profiles.
    """
    valid = [s for s in snapshots if not s.failed and s.metrics]

    if not valid:
        return SymbolStabilityResult()

    total_snapshots = len(valid)

    # 1. Collect hotspot_symbols from each snapshot's metrics.
    # 2. Normalize all symbol IDs using normalize_symbol_id().
    # 3. Union all canonical symbol IDs.
    # Also track: canonical_id -> project_name (from first raw ID seen)
    canonical_to_project: Dict[str, Optional[str]] = {}

    # For each snapshot, build normalized hotspot map
    normalized_maps: List[Dict[str, int]] = []
    for snap in valid:
        norm_map: Dict[str, int] = {}
        for raw_sym, deg in snap.metrics.hotspot_symbols:
            canonical = normalize_symbol_id(raw_sym)
            norm_map[canonical] = max(norm_map.get(canonical, 0), deg)
            if canonical not in canonical_to_project:
                canonical_to_project[canonical] = extract_project_name(raw_sym)
        normalized_maps.append(norm_map)

    all_canonical = set(canonical_to_project.keys())

    if not all_canonical:
        return SymbolStabilityResult()

    # 4. For each canonical symbol, build in-degree series
    profiles: List[SymbolStabilityProfile] = []

    for canonical in all_canonical:
        # Collect in-degrees only for snapshots where present
        present_degrees: List[int] = []
        for norm_map in normalized_maps:
            if canonical in norm_map:
                present_degrees.append(norm_map[canonical])

        snapshots_present = len(present_degrees)
        presence_ratio = snapshots_present / total_snapshots

        # 5. Compute stability metrics
        if not present_degrees:
            continue

        mean_deg = statistics.mean(present_degrees)
        min_deg = min(present_degrees)
        max_deg = max(present_degrees)

        if len(present_degrees) >= 2:
            variance = statistics.variance(present_degrees)
        else:
            variance = 0.0

        # Normalized variance = min(variance / mean^2, 1.0)
        if mean_deg > 0:
            normalized_variance = min(variance / (mean_deg ** 2), 1.0)
        else:
            normalized_variance = 1.0

        stability_score = presence_ratio * (1.0 - normalized_variance)

        # 6. Classify into tiers
        if stability_score >= 0.9 and snapshots_present == total_snapshots:
            tier = "load_bearing"
        elif stability_score >= 0.7 and snapshots_present > 0.75 * total_snapshots:
            tier = "established"
        elif stability_score >= 0.4:
            tier = "moderate"
        else:
            tier = "volatile"

        display = extract_display_name(canonical)

        profiles.append(SymbolStabilityProfile(
            symbol_id=canonical,
            display_name=display,
            snapshots_present=snapshots_present,
            total_snapshots=total_snapshots,
            presence_ratio=presence_ratio,
            in_degrees=present_degrees,
            min_in_degree=min_deg,
            max_in_degree=max_deg,
            mean_in_degree=mean_deg,
            in_degree_variance=variance,
            stability_score=stability_score,
            tier=tier,
            is_chesterton_candidate=False,  # set below
        ))

    # 7. Mark Chesterton candidates
    # Compute median of all tracked symbols' mean_in_degree
    all_means = [p.mean_in_degree for p in profiles]
    median_mean_in_degree = statistics.median(all_means) if all_means else 0.0

    for p in profiles:
        p.is_chesterton_candidate = (
            p.stability_score > 0.8
            and p.mean_in_degree > median_mean_in_degree
            and p.mean_in_degree >= min_chesterton_in_degree
        )

    # Sort into tier buckets
    load_bearing = sorted(
        [p for p in profiles if p.tier == "load_bearing"],
        key=lambda p: -p.stability_score,
    )
    established = sorted(
        [p for p in profiles if p.tier == "established"],
        key=lambda p: -p.stability_score,
    )
    moderate = sorted(
        [p for p in profiles if p.tier == "moderate"],
        key=lambda p: -p.stability_score,
    )
    volatile = sorted(
        [p for p in profiles if p.tier == "volatile"],
        key=lambda p: -p.stability_score,
    )

    # Per-project breakdown of load_bearing symbols
    lb_by_project: Dict[str, int] = {}
    for p in load_bearing:
        proj = canonical_to_project.get(p.symbol_id)
        if proj:
            lb_by_project[proj] = lb_by_project.get(proj, 0) + 1

    all_scores = [p.stability_score for p in profiles]
    median_score = statistics.median(all_scores) if all_scores else 0.0

    return SymbolStabilityResult(
        load_bearing=load_bearing,
        established=established,
        moderate=moderate,
        volatile=volatile,
        total_tracked=len(profiles),
        median_stability_score=median_score,
        chesterton_candidates=sum(1 for p in profiles if p.is_chesterton_candidate),
        load_bearing_by_project=lb_by_project,
    )
