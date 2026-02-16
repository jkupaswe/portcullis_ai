"""
Cycle Evolution Analysis (P0).

Tracks when dependency cycles were introduced or broken across snapshots.
Uses cycle_edges from SnapshotMetrics with canonical normalization.
No graph loads required.
"""
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional, Set, Tuple

from ..snapshot import GraphSnapshot
from ..symbol_normalizer import normalize_symbol_id


@dataclass
class CycleState:
    """State of a single cycle across the snapshot timeline."""
    canonical_edge: Tuple[str, str]  # normalized (min, max) for stable identity
    first_seen_index: int
    last_seen_index: int
    present_count: int  # number of snapshots where cycle is present
    classification: str  # "persistent", "introduced", "broken", "transient"
    first_seen_commit: str
    last_seen_commit: str


@dataclass
class CycleEvolutionResult:
    """Result of cycle evolution analysis."""
    cycles: List[CycleState]
    persistent_count: int  # present in all snapshots
    introduced_count: int  # appeared mid-timeline
    broken_count: int      # disappeared mid-timeline
    transient_count: int   # appeared and disappeared
    snapshot_count: int
    cycle_count_timeline: List[int]  # cycle count at each snapshot


def compute_cycle_evolution(
    snapshots: List[GraphSnapshot],
) -> CycleEvolutionResult:
    """
    Compute cycle evolution across snapshots.

    Normalizes cycle edges canonically (sorted tuple) for stable identity
    across snapshots. Classifies each cycle as persistent, introduced,
    broken, or transient.

    Args:
        snapshots: Chronologically ordered list of GraphSnapshot objects.

    Returns:
        CycleEvolutionResult with classified cycles.
    """
    valid = [s for s in snapshots if not s.failed and s.metrics]

    if not valid:
        return CycleEvolutionResult(
            cycles=[], persistent_count=0, introduced_count=0,
            broken_count=0, transient_count=0, snapshot_count=0,
            cycle_count_timeline=[],
        )

    # Build per-snapshot canonical cycle sets
    snapshot_cycle_sets: List[Set[Tuple[str, str]]] = []
    cycle_count_timeline: List[int] = []
    all_canonical: Set[Tuple[str, str]] = set()

    for snap in valid:
        canonical_set: Set[Tuple[str, str]] = set()
        for edge in snap.metrics.cycle_edges:
            src, tgt = edge[0], edge[1]
            # Normalize symbol IDs before canonicalization so that
            # version-rotated cycles (same symbol under 0.1.0 vs 0.1.91)
            # collapse to a single canonical edge.
            norm_src = normalize_symbol_id(src)
            norm_tgt = normalize_symbol_id(tgt)
            canonical = _canonicalize(norm_src, norm_tgt)
            canonical_set.add(canonical)
            all_canonical.add(canonical)
        snapshot_cycle_sets.append(canonical_set)
        cycle_count_timeline.append(len(canonical_set))

    # Classify each canonical cycle
    cycles: List[CycleState] = []
    n = len(valid)

    for canonical in sorted(all_canonical):
        present_indices = []
        for i, cycle_set in enumerate(snapshot_cycle_sets):
            if canonical in cycle_set:
                present_indices.append(i)

        if not present_indices:
            continue

        first_idx = present_indices[0]
        last_idx = present_indices[-1]
        present_count = len(present_indices)

        classification = _classify_cycle(
            first_idx, last_idx, present_count, n
        )

        cycles.append(CycleState(
            canonical_edge=canonical,
            first_seen_index=first_idx,
            last_seen_index=last_idx,
            present_count=present_count,
            classification=classification,
            first_seen_commit=valid[first_idx].commit_hash,
            last_seen_commit=valid[last_idx].commit_hash,
        ))

    persistent = sum(1 for c in cycles if c.classification == "persistent")
    introduced = sum(1 for c in cycles if c.classification == "introduced")
    broken = sum(1 for c in cycles if c.classification == "broken")
    transient = sum(1 for c in cycles if c.classification == "transient")

    return CycleEvolutionResult(
        cycles=cycles,
        persistent_count=persistent,
        introduced_count=introduced,
        broken_count=broken,
        transient_count=transient,
        snapshot_count=len(valid),
        cycle_count_timeline=cycle_count_timeline,
    )


def _canonicalize(src: str, tgt: str) -> Tuple[str, str]:
    """Normalize a cycle edge for stable identity: sorted tuple."""
    return (min(src, tgt), max(src, tgt))


def _classify_cycle(
    first_idx: int,
    last_idx: int,
    present_count: int,
    total_snapshots: int,
) -> str:
    """
    Classify a cycle based on its presence pattern.

    - persistent: present in first AND last snapshot
    - introduced: absent in first, present in last
    - broken: present in first, absent in last
    - transient: appeared and disappeared mid-timeline
    """
    in_first = first_idx == 0
    in_last = last_idx == total_snapshots - 1

    if in_first and in_last:
        return "persistent"
    elif not in_first and in_last:
        return "introduced"
    elif in_first and not in_last:
        return "broken"
    else:
        return "transient"
