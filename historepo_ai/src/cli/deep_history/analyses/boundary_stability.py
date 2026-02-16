"""
Boundary Stability Analysis (P1).

Classifies package boundaries by age and stability:
- load_bearing: present since first snapshot, high edge count
- established: present since first snapshot
- recent: appeared in later snapshots
- volatile: appeared and disappeared (has gaps)

Uses SnapshotMetrics and EdgeProvenance. No graph loads required.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple

from ..snapshot import EdgeProvenance, GraphSnapshot


@dataclass
class BoundaryAge:
    """Age and stability classification of a package boundary."""
    source_package: str
    target_package: str
    first_seen_commit: str
    last_seen_commit: str
    lifespan_commits: int
    total_edge_types: int  # number of distinct edge types on this boundary
    total_edge_count: int  # sum of edges across all types at latest snapshot
    classification: str  # "load_bearing", "established", "recent", "volatile"
    is_current: bool


@dataclass
class BoundaryStabilityResult:
    """Result of boundary stability analysis."""
    boundaries: List[BoundaryAge]
    load_bearing_count: int
    established_count: int
    recent_count: int
    volatile_count: int
    snapshot_count: int


def compute_boundary_stability(
    snapshots: List[GraphSnapshot],
    edge_provenance: Dict[Tuple[str, str, str], EdgeProvenance],
    load_bearing_threshold: int = 5,
) -> BoundaryStabilityResult:
    """
    Classify package boundaries by age and stability.

    A "boundary" is a unique (src_pkg, tgt_pkg) pair that has at least
    one cross-package edge. Boundaries are classified by their lifespan
    and stability across the snapshot timeline.

    Args:
        snapshots: Chronologically ordered list of GraphSnapshot objects.
        edge_provenance: Dict from compute_edge_provenance().
        load_bearing_threshold: Minimum total edge count for "load_bearing".

    Returns:
        BoundaryStabilityResult with classified boundaries.
    """
    valid = [s for s in snapshots if not s.failed and s.metrics]
    n = len(valid)

    if not valid:
        return BoundaryStabilityResult(
            boundaries=[], load_bearing_count=0, established_count=0,
            recent_count=0, volatile_count=0, snapshot_count=0,
        )

    # Aggregate provenance by boundary (src_pkg, tgt_pkg)
    boundary_data: Dict[Tuple[str, str], dict] = {}

    for (src, tgt, etype), prov in edge_provenance.items():
        key = (src, tgt)
        if key not in boundary_data:
            boundary_data[key] = {
                "first_seen_commit": prov.first_seen_commit,
                "last_seen_commit": prov.last_seen_commit,
                "max_lifespan": prov.lifespan_commits,
                "edge_types": set(),
                "has_gaps": False,
                "is_current": False,
                "total_edge_count": 0,
            }

        bd = boundary_data[key]
        bd["edge_types"].add(etype)
        bd["max_lifespan"] = max(bd["max_lifespan"], prov.lifespan_commits)
        if prov.gaps:
            bd["has_gaps"] = True
        if prov.is_current:
            bd["is_current"] = True

    # Compute total edge count at latest snapshot for each boundary
    if valid:
        last_snap = valid[-1]
        for entry in last_snap.metrics.typed_edge_matrix:
            src, tgt, etype, count = entry
            key = (src, tgt)
            if key in boundary_data:
                boundary_data[key]["total_edge_count"] += count

    # Determine which commits are first/last in timeline
    first_commit = valid[0].commit_hash if valid else ""

    # Classify boundaries
    boundaries: List[BoundaryAge] = []
    for (src, tgt), bd in boundary_data.items():
        classification = _classify_boundary(
            first_seen_commit=bd["first_seen_commit"],
            first_timeline_commit=first_commit,
            lifespan=bd["max_lifespan"],
            total_snapshots=n,
            has_gaps=bd["has_gaps"],
            total_edge_count=bd["total_edge_count"],
            load_bearing_threshold=load_bearing_threshold,
        )

        boundaries.append(BoundaryAge(
            source_package=src,
            target_package=tgt,
            first_seen_commit=bd["first_seen_commit"],
            last_seen_commit=bd["last_seen_commit"],
            lifespan_commits=bd["max_lifespan"],
            total_edge_types=len(bd["edge_types"]),
            total_edge_count=bd["total_edge_count"],
            classification=classification,
            is_current=bd["is_current"],
        ))

    boundaries.sort(key=lambda b: (-b.lifespan_commits, b.source_package))

    load_bearing = sum(1 for b in boundaries if b.classification == "load_bearing")
    established = sum(1 for b in boundaries if b.classification == "established")
    recent = sum(1 for b in boundaries if b.classification == "recent")
    volatile = sum(1 for b in boundaries if b.classification == "volatile")

    return BoundaryStabilityResult(
        boundaries=boundaries,
        load_bearing_count=load_bearing,
        established_count=established,
        recent_count=recent,
        volatile_count=volatile,
        snapshot_count=n,
    )


def _classify_boundary(
    first_seen_commit: str,
    first_timeline_commit: str,
    lifespan: int,
    total_snapshots: int,
    has_gaps: bool,
    total_edge_count: int,
    load_bearing_threshold: int,
) -> str:
    """Classify a boundary by age and stability."""
    if has_gaps:
        return "volatile"

    present_since_first = first_seen_commit == first_timeline_commit

    if present_since_first and total_edge_count >= load_bearing_threshold:
        return "load_bearing"
    elif present_since_first:
        return "established"
    else:
        return "recent"
