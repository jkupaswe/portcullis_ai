"""
Inheritance Impact Drift Analysis (P2).

Measures the blast radius of base method changes through override chains.
Tracks how override multipliers evolve across snapshots.

Requires graph loads for FIRST and LAST snapshots (2 graph loads).
Python-only analysis (uses OVERRIDES edges).
"""
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ..snapshot import GraphSnapshot


@dataclass
class InheritanceChainMetrics:
    """Metrics for a single base method's override chain."""
    base_method: str
    base_class: str
    file_path: str
    override_count_first: int
    override_count_last: int
    override_delta: int
    multiplier: float  # override_count / 1 (how many implementations per interface)
    trend: str  # "growing", "stable", "shrinking"


@dataclass
class InheritanceImpactResult:
    """Result of inheritance impact analysis."""
    chains: List[InheritanceChainMetrics]
    total_override_methods_first: int
    total_override_methods_last: int
    max_multiplier: float
    avg_multiplier: float
    snapshot_count: int
    python_only: bool  # Always True — this analysis uses OVERRIDES edges


def compute_inheritance_impact_drift(
    snapshots: List[GraphSnapshot],
    graph_loader,
    min_overrides: int = 4,
) -> InheritanceImpactResult:
    """
    Compute inheritance impact drift across snapshots.

    Analyzes OVERRIDES edges to find base methods with growing override
    chains. A high multiplier means a single base method change affects
    many implementations.

    Args:
        snapshots: Chronologically ordered list of GraphSnapshot objects.
        graph_loader: Callable that takes a commit hash prefix (str) and
            returns a graph dict or None.
        min_overrides: Minimum override count to include in results.

    Returns:
        InheritanceImpactResult with chain metrics.
    """
    valid = [s for s in snapshots if not s.failed and s.metrics]

    if len(valid) < 2:
        return InheritanceImpactResult(
            chains=[], total_override_methods_first=0,
            total_override_methods_last=0, max_multiplier=0.0,
            avg_multiplier=0.0, snapshot_count=len(valid),
            python_only=True,
        )

    first_snap = valid[0]
    last_snap = valid[-1]

    # Load graphs
    first_graph = graph_loader(first_snap.commit_hash[:12])
    last_graph = graph_loader(last_snap.commit_hash[:12])

    if not last_graph:
        return InheritanceImpactResult(
            chains=[], total_override_methods_first=0,
            total_override_methods_last=0, max_multiplier=0.0,
            avg_multiplier=0.0, snapshot_count=len(valid),
            python_only=True,
        )

    # Analyze override chains in both snapshots
    first_chains = _extract_override_chains(first_graph) if first_graph else {}
    last_chains = _extract_override_chains(last_graph)
    last_file_map = _build_file_map(last_graph)

    # Build chain metrics
    chains: List[InheritanceChainMetrics] = []
    all_base_methods = set(first_chains.keys()) | set(last_chains.keys())

    total_first = sum(len(v) for v in first_chains.values())
    total_last = sum(len(v) for v in last_chains.values())

    for base_method in sorted(all_base_methods):
        first_count = len(first_chains.get(base_method, []))
        last_count = len(last_chains.get(base_method, []))

        if last_count < min_overrides and first_count < min_overrides:
            continue

        delta = last_count - first_count
        multiplier = float(last_count) if last_count > 0 else 0.0

        if first_count > 0 and last_count > first_count:
            trend = "growing"
        elif first_count > 0 and last_count < first_count:
            trend = "shrinking"
        else:
            trend = "stable"

        # Extract class from method symbol
        base_class = _extract_class(base_method)

        chains.append(InheritanceChainMetrics(
            base_method=base_method,
            base_class=base_class,
            file_path=last_file_map.get(base_method, ""),
            override_count_first=first_count,
            override_count_last=last_count,
            override_delta=delta,
            multiplier=multiplier,
            trend=trend,
        ))

    chains.sort(key=lambda c: (-c.override_count_last, -c.multiplier))

    max_mult = max((c.multiplier for c in chains), default=0.0)
    avg_mult = (
        sum(c.multiplier for c in chains) / len(chains) if chains else 0.0
    )

    return InheritanceImpactResult(
        chains=chains,
        total_override_methods_first=total_first,
        total_override_methods_last=total_last,
        max_multiplier=max_mult,
        avg_multiplier=avg_mult,
        snapshot_count=len(valid),
        python_only=True,
    )


def _extract_override_chains(
    graph_dict: Dict[str, Any],
) -> Dict[str, List[str]]:
    """
    Extract override chains from a graph dict.

    Returns: base_method -> [overriding_methods]
    An OVERRIDES edge goes from child_method -> base_method.
    """
    chains: Dict[str, List[str]] = defaultdict(list)
    edges = graph_dict.get("edges", [])

    for edge in edges:
        if edge.get("dependency_type") == "overrides":
            src = edge.get("source", "")  # child method
            tgt = edge.get("target", "")  # base method
            if src and tgt:
                chains[tgt].append(src)

    return dict(chains)


def _build_file_map(graph_dict: Dict[str, Any]) -> Dict[str, str]:
    """Build symbol -> file_path mapping from graph dict."""
    file_map: Dict[str, str] = {}
    for node in graph_dict.get("nodes", []):
        sid = node.get("id", "")
        fp = node.get("file_path", "")
        if sid and fp:
            file_map[sid] = fp
    return file_map


def _extract_class(method_symbol: str) -> str:
    """Extract class name from a method symbol like 'pkg.Module#Class#method'."""
    if "#" in method_symbol:
        parts = method_symbol.split("#")
        if len(parts) >= 2:
            return "#".join(parts[:-1]) + "#"
    return method_symbol
