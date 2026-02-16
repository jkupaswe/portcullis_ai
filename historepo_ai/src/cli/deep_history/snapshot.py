"""
Temporal provenance for graph edges.

Computes when cross-package typed edges first appeared and last appeared
across a sequence of graph snapshots. This data feeds into:
- Cycle evolution (Analysis 3): "which commit introduced this cycle edge"
- Structural reverts (Analysis 5): "these edges disappeared then reappeared"
- Boundary baselines (Analysis 9): "this boundary has existed since commit Y"
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Tuple, Any, Optional


@dataclass
class EdgeProvenance:
    """When a cross-package edge first appeared and last appeared."""
    source_package: str
    target_package: str
    edge_type: str
    first_seen_commit: str
    first_seen_timestamp: Optional[datetime]
    last_seen_commit: str
    last_seen_timestamp: Optional[datetime]
    is_current: bool              # present in most recent snapshot
    lifespan_commits: int         # snapshots where edge was present


@dataclass
class GraphSnapshot:
    """Lightweight representation of a graph at a commit."""
    commit_hash: str
    timestamp: Optional[datetime]
    typed_edge_matrix: Dict[Tuple[str, str, str], int]  # (src_pkg, tgt_pkg, edge_type) → count


def compute_edge_provenance(
    snapshots: List[GraphSnapshot],
) -> Dict[Tuple[str, str, str], EdgeProvenance]:
    """
    Compute temporal provenance for every cross-package typed edge.

    Uses typed_edge_matrix from pre-computed snapshot metrics.
    No full graph load needed.

    Algorithm:
    For each snapshot in chronological order:
      For each (src_pkg, tgt_pkg, edge_type) in typed_edge_matrix:
        If not seen before → record first_seen
        Update last_seen
        Increment lifespan_commits

    Returns dict keyed by (src_pkg, tgt_pkg, edge_type) → EdgeProvenance
    """
    provenance: Dict[Tuple[str, str, str], EdgeProvenance] = {}

    for snapshot in snapshots:
        for edge_key, count in snapshot.typed_edge_matrix.items():
            if count <= 0:
                continue

            src_pkg, tgt_pkg, edge_type = edge_key

            if edge_key not in provenance:
                provenance[edge_key] = EdgeProvenance(
                    source_package=src_pkg,
                    target_package=tgt_pkg,
                    edge_type=edge_type,
                    first_seen_commit=snapshot.commit_hash,
                    first_seen_timestamp=snapshot.timestamp,
                    last_seen_commit=snapshot.commit_hash,
                    last_seen_timestamp=snapshot.timestamp,
                    is_current=False,
                    lifespan_commits=1,
                )
            else:
                prov = provenance[edge_key]
                prov.last_seen_commit = snapshot.commit_hash
                prov.last_seen_timestamp = snapshot.timestamp
                prov.lifespan_commits += 1

    # Mark edges present in the last snapshot as current
    if snapshots:
        last_snapshot = snapshots[-1]
        for edge_key, count in last_snapshot.typed_edge_matrix.items():
            if count > 0 and edge_key in provenance:
                provenance[edge_key].is_current = True

    return provenance
