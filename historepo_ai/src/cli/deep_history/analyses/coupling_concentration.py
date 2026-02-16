"""
Coupling Concentration / God-Object Detection (P2).

Identifies symbols that concentrate a disproportionate share of incoming
dependencies — "god objects" that create coupling bottlenecks.

Requires graph loads for FIRST and LAST snapshots only (2 graph loads).
"""
import gzip
import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..snapshot import GraphSnapshot


@dataclass
class GodObjectCandidate:
    """A symbol that concentrates coupling."""
    symbol: str
    file_path: str
    in_degree_first: int
    in_degree_last: int
    in_degree_delta: int
    contains_count: int  # number of symbols it CONTAINS
    concentration_ratio: float  # in_degree / total_edges (at last snapshot)
    trend: str  # "growing", "stable", "shrinking"


@dataclass
class CouplingConcentrationResult:
    """Result of coupling concentration analysis."""
    candidates: List[GodObjectCandidate]
    total_candidates: int
    snapshot_count: int


def compute_coupling_concentration(
    snapshots: List[GraphSnapshot],
    graph_loader,
    concentration_threshold: float = 0.3,
    top_n: int = 10,
) -> CouplingConcentrationResult:
    """
    Detect god-object candidates by analyzing coupling concentration.

    Loads graphs for FIRST and LAST snapshots to compute in-degree
    per symbol and identify those with disproportionate incoming deps.

    Args:
        snapshots: Chronologically ordered list of GraphSnapshot objects.
        graph_loader: Callable that takes a commit hash prefix (str) and
            returns a graph dict or None. Can be CommitGraphManager.load()
            or any compatible function.
        concentration_threshold: Minimum in_degree / total_edges ratio
            to flag as a god-object candidate.
        top_n: Maximum candidates to return.

    Returns:
        CouplingConcentrationResult with god-object candidates.
    """
    valid = [s for s in snapshots if not s.failed and s.metrics]

    if len(valid) < 2:
        return CouplingConcentrationResult(
            candidates=[], total_candidates=0, snapshot_count=len(valid),
        )

    first_snap = valid[0]
    last_snap = valid[-1]

    # Load graphs for first and last snapshots
    first_graph = graph_loader(first_snap.commit_hash[:12])
    last_graph = graph_loader(last_snap.commit_hash[:12])

    if not last_graph:
        return CouplingConcentrationResult(
            candidates=[], total_candidates=0, snapshot_count=len(valid),
        )

    # Compute in-degrees and CONTAINS counts from last graph
    last_in_degrees, last_contains, last_file_map = _analyze_graph(last_graph)
    total_edges_last = last_snap.metrics.total_edges if last_snap.metrics else 1

    # Compute in-degrees from first graph (if available)
    first_in_degrees: Dict[str, int] = {}
    if first_graph:
        first_in_degrees, _, _ = _analyze_graph(first_graph)

    # Find candidates
    candidates: List[GodObjectCandidate] = []
    for sym, in_deg in last_in_degrees.items():
        ratio = in_deg / total_edges_last if total_edges_last > 0 else 0.0
        if ratio < concentration_threshold and in_deg < 20:
            continue

        first_deg = first_in_degrees.get(sym, 0)
        delta = in_deg - first_deg
        contains = last_contains.get(sym, 0)

        if first_deg > 0 and in_deg >= first_deg * 1.5:
            trend = "growing"
        elif first_deg > 0 and in_deg <= first_deg * 0.7:
            trend = "shrinking"
        else:
            trend = "stable"

        candidates.append(GodObjectCandidate(
            symbol=sym,
            file_path=last_file_map.get(sym, ""),
            in_degree_first=first_deg,
            in_degree_last=in_deg,
            in_degree_delta=delta,
            contains_count=contains,
            concentration_ratio=ratio,
            trend=trend,
        ))

    candidates.sort(key=lambda c: (-c.in_degree_last, -c.concentration_ratio))
    candidates = candidates[:top_n]

    return CouplingConcentrationResult(
        candidates=candidates,
        total_candidates=len(candidates),
        snapshot_count=len(valid),
    )


def _analyze_graph(
    graph_dict: Dict[str, Any],
) -> Tuple[Dict[str, int], Dict[str, int], Dict[str, str]]:
    """
    Analyze a graph dict for in-degrees, CONTAINS counts, and file mappings.

    Returns:
        (in_degrees, contains_counts, file_map)
    """
    nodes = graph_dict.get("nodes", [])
    edges = graph_dict.get("edges", [])

    # Build symbol -> file_path mapping
    file_map: Dict[str, str] = {}
    for node in nodes:
        sid = node.get("id", "")
        fp = node.get("file_path", "")
        if sid and fp:
            file_map[sid] = fp

    # Compute in-degrees (excluding CONTAINS/structural)
    in_degrees: Dict[str, int] = defaultdict(int)
    contains_counts: Dict[str, int] = defaultdict(int)

    for edge in edges:
        src = edge.get("source", "")
        tgt = edge.get("target", "")
        etype = edge.get("dependency_type", "")

        if etype == "contains":
            contains_counts[src] += 1
        else:
            in_degrees[tgt] += 1

    return dict(in_degrees), dict(contains_counts), file_map
