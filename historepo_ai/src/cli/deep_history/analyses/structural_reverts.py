"""
Structural Reverts Analysis (P1).

Detects cross-package edges that appeared, disappeared, then reappeared —
a signal of design oscillation or incomplete refactoring.

Uses pre-computed EdgeProvenance gap data. No graph loads required.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from ..snapshot import EdgeProvenance


@dataclass
class StructuralRevert:
    """A single structural revert: an edge that showed gap-and-return."""
    source_package: str
    target_package: str
    edge_type: str
    gap_count: int  # number of gaps (present -> absent -> present)
    gaps: List[Tuple[str, str]]  # (gap_start_commit, gap_end_commit)
    lifespan_commits: int
    is_current: bool


@dataclass
class StructuralRevertResult:
    """Result of structural revert analysis."""
    reverts: List[StructuralRevert]
    total_revert_count: int
    edges_with_gaps: int


def compute_structural_reverts(
    edge_provenance: Dict[Tuple[str, str, str], EdgeProvenance],
) -> StructuralRevertResult:
    """
    Detect structural reverts from edge provenance gap data.

    A structural revert is an edge that was present, then absent for one
    or more snapshots, then present again. This pattern suggests design
    oscillation or incomplete refactoring.

    Args:
        edge_provenance: Dict of (src_pkg, tgt_pkg, edge_type) -> EdgeProvenance,
            as returned by compute_edge_provenance().

    Returns:
        StructuralRevertResult with detected reverts.
    """
    reverts: List[StructuralRevert] = []

    for (src, tgt, etype), prov in edge_provenance.items():
        if not prov.gaps:
            continue

        reverts.append(StructuralRevert(
            source_package=src,
            target_package=tgt,
            edge_type=etype,
            gap_count=len(prov.gaps),
            gaps=list(prov.gaps),
            lifespan_commits=prov.lifespan_commits,
            is_current=prov.is_current,
        ))

    reverts.sort(key=lambda r: (-r.gap_count, r.source_package))

    return StructuralRevertResult(
        reverts=reverts,
        total_revert_count=sum(r.gap_count for r in reverts),
        edges_with_gaps=len(reverts),
    )
