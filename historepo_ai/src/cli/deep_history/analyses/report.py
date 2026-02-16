"""
Deep History Report Orchestrator.

Runs all analyses, collects results, computes architecture health verdict,
and produces a combined DeepHistoryReport with text formatting.
"""
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..snapshot import EdgeProvenance, GraphSnapshot

from .hotspot_velocity import compute_hotspot_velocity, HotspotVelocityResult
from .coupling_drift import compute_coupling_drift, CouplingDriftResult
from .cycle_evolution import compute_cycle_evolution, CycleEvolutionResult
from .structural_reverts import compute_structural_reverts, StructuralRevertResult
from .boundary_stability import compute_boundary_stability, BoundaryStabilityResult
from .coupling_concentration import compute_coupling_concentration, CouplingConcentrationResult
from .inheritance_impact import compute_inheritance_impact_drift, InheritanceImpactResult
from .symbol_stability import compute_symbol_stability, SymbolStabilityResult


@dataclass
class DeepHistoryReport:
    """Combined result of all deep history analyses."""
    # Analysis results (None if skipped)
    hotspot_velocity: Optional[HotspotVelocityResult] = None
    coupling_drift: Optional[CouplingDriftResult] = None
    cycle_evolution: Optional[CycleEvolutionResult] = None
    structural_reverts: Optional[StructuralRevertResult] = None
    boundary_stability: Optional[BoundaryStabilityResult] = None
    symbol_stability: Optional[SymbolStabilityResult] = None
    coupling_concentration: Optional[CouplingConcentrationResult] = None
    inheritance_impact: Optional[InheritanceImpactResult] = None

    # Meta
    snapshot_count: int = 0
    architecture_health: str = "insufficient_data"
    analysis_timings: Dict[str, float] = field(default_factory=dict)
    lightweight: bool = False
    single_analysis: Optional[str] = None


def generate_report(
    snapshots: List[GraphSnapshot],
    edge_provenance: Dict[Tuple[str, str, str], EdgeProvenance],
    graph_loader: Optional[Callable] = None,
    lightweight: bool = False,
    single_analysis: Optional[str] = None,
) -> DeepHistoryReport:
    """
    Generate a complete deep history report.

    Args:
        snapshots: Chronologically ordered list of GraphSnapshot objects.
        edge_provenance: Dict from compute_edge_provenance().
        graph_loader: Callable(commit_hash_prefix) -> graph_dict or None.
            Required for P2 analyses (coupling_concentration, inheritance_impact).
            If None, P2 analyses are skipped.
        lightweight: If True, skip P2 analyses (no graph loads).
        single_analysis: If set, run only this named analysis.

    Returns:
        DeepHistoryReport with all computed results.
    """
    report = DeepHistoryReport(
        snapshot_count=len([s for s in snapshots if not s.failed]),
        lightweight=lightweight,
        single_analysis=single_analysis,
    )

    valid = [s for s in snapshots if not s.failed and s.metrics]

    if not valid:
        return report

    # Define analysis registry
    analyses = {
        "hotspot_velocity": ("P0", False),
        "coupling_drift": ("P0", False),
        "cycle_evolution": ("P0", False),
        "structural_reverts": ("P1", False),
        "boundary_stability": ("P1", False),
        "symbol_stability": ("P1", False),
        "coupling_concentration": ("P2", True),
        "inheritance_impact": ("P2", True),
    }

    def should_run(name: str) -> bool:
        if single_analysis:
            return name == single_analysis
        priority, needs_graph = analyses[name]
        if lightweight and needs_graph:
            return False
        return True

    # P0: Hotspot Velocity
    if should_run("hotspot_velocity"):
        t0 = time.monotonic()
        report.hotspot_velocity = compute_hotspot_velocity(valid)
        report.analysis_timings["hotspot_velocity"] = time.monotonic() - t0

    # P0: Coupling Drift
    if should_run("coupling_drift"):
        t0 = time.monotonic()
        report.coupling_drift = compute_coupling_drift(valid)
        report.analysis_timings["coupling_drift"] = time.monotonic() - t0

    # P0: Cycle Evolution
    if should_run("cycle_evolution"):
        t0 = time.monotonic()
        report.cycle_evolution = compute_cycle_evolution(valid)
        report.analysis_timings["cycle_evolution"] = time.monotonic() - t0

    # P1: Structural Reverts
    if should_run("structural_reverts"):
        t0 = time.monotonic()
        report.structural_reverts = compute_structural_reverts(edge_provenance)
        report.analysis_timings["structural_reverts"] = time.monotonic() - t0

    # P1: Boundary Stability
    if should_run("boundary_stability"):
        t0 = time.monotonic()
        report.boundary_stability = compute_boundary_stability(valid, edge_provenance)
        report.analysis_timings["boundary_stability"] = time.monotonic() - t0

    # P1: Symbol Stability
    if should_run("symbol_stability"):
        t0 = time.monotonic()
        report.symbol_stability = compute_symbol_stability(valid)
        report.analysis_timings["symbol_stability"] = time.monotonic() - t0

    # P2: Coupling Concentration (requires graph loads)
    if should_run("coupling_concentration") and graph_loader:
        t0 = time.monotonic()
        report.coupling_concentration = compute_coupling_concentration(
            valid, graph_loader
        )
        report.analysis_timings["coupling_concentration"] = time.monotonic() - t0

    # P2: Inheritance Impact (requires graph loads)
    if should_run("inheritance_impact") and graph_loader:
        t0 = time.monotonic()
        report.inheritance_impact = compute_inheritance_impact_drift(
            valid, graph_loader
        )
        report.analysis_timings["inheritance_impact"] = time.monotonic() - t0

    # Compute architecture health verdict
    report.architecture_health = _compute_health_verdict(report)

    return report


def _compute_health_verdict(report: DeepHistoryReport) -> str:
    """
    Compute overall architecture health from analysis results.

    Factors:
    - Coupling density trend (from coupling_drift)
    - Cycle changes (from cycle_evolution)
    - Hotspot acceleration (from hotspot_velocity)
    """
    signals: List[str] = []

    # Coupling density signal
    if report.coupling_drift:
        cd = report.coupling_drift
        if cd.architecture_health == "improving":
            signals.append("improving")
        elif cd.architecture_health == "degrading":
            signals.append("degrading")
        else:
            signals.append("stable")

    # Cycle signal
    if report.cycle_evolution:
        ce = report.cycle_evolution
        if ce.introduced_count > ce.broken_count:
            signals.append("degrading")
        elif ce.broken_count > ce.introduced_count:
            signals.append("improving")
        else:
            signals.append("stable")

    # Hotspot signal
    if report.hotspot_velocity:
        hv = report.hotspot_velocity
        if len(hv.top_accelerating) > len(hv.top_declining) * 2:
            signals.append("degrading")
        elif len(hv.top_declining) > len(hv.top_accelerating) * 2:
            signals.append("improving")
        else:
            signals.append("stable")

    if not signals:
        return "insufficient_data"

    # Majority vote
    improving = signals.count("improving")
    degrading = signals.count("degrading")

    if improving > degrading:
        return "improving"
    elif degrading > improving:
        return "degrading"
    return "stable"


def format_report_text(report: DeepHistoryReport) -> str:
    """
    Format a DeepHistoryReport as human-readable text.

    Returns a complete text report suitable for terminal output.
    """
    lines: List[str] = []

    lines.append("")
    lines.append("=" * 90)
    lines.append("  DEEP HISTORY TEMPORAL ANALYSIS REPORT")
    lines.append(f"  {report.snapshot_count} snapshots analyzed")
    if report.lightweight:
        lines.append("  Mode: lightweight (P2 analyses skipped)")
    if report.single_analysis:
        lines.append(f"  Single analysis: {report.single_analysis}")
    lines.append("=" * 90)

    # Health verdict
    health_emoji = {
        "improving": "[+]",
        "degrading": "[-]",
        "stable": "[=]",
        "insufficient_data": "[?]",
    }
    lines.append(f"\n  Architecture Health: {health_emoji.get(report.architecture_health, '[?]')} {report.architecture_health.upper()}")

    # 1. Hotspot Velocity
    if report.hotspot_velocity:
        hv = report.hotspot_velocity
        lines.append(f"\n{'─' * 90}")
        lines.append("  1. HOTSPOT VELOCITY")
        lines.append(f"{'─' * 90}")
        lines.append(f"  Accelerating: {len(hv.top_accelerating)}, "
                     f"Declining: {len(hv.top_declining)}, "
                     f"Stable: {len(hv.stable_hotspots)}, "
                     f"New: {len(hv.new_hotspots)}")

        if hv.trajectories:
            lines.append(f"\n  {'Symbol':<55s} {'First':>6s} {'Last':>6s} {'Delta':>6s} {'Trend':<14s}")
            lines.append(f"  {'─' * 87}")
            for t in hv.trajectories[:15]:
                sym = t.symbol
                if len(sym) > 52:
                    sym = "..." + sym[-49:]
                lines.append(f"  {sym:<55s} {t.first_degree:>6d} {t.last_degree:>6d} "
                           f"{t.delta:>+6d} {t.trend:<14s}")

    # 2. Coupling Drift
    if report.coupling_drift:
        cd = report.coupling_drift
        lines.append(f"\n{'─' * 90}")
        lines.append("  2. COUPLING DRIFT")
        lines.append(f"{'─' * 90}")
        lines.append(f"  Coupling density: {cd.first_density:.3f} -> {cd.last_density:.3f} "
                     f"({cd.density_pct_change:+.1f}%)")
        lines.append(f"  Architecture health: {cd.architecture_health}")
        lines.append(f"  Growing pairs: {len(cd.growing_pairs)}, "
                     f"Shrinking: {len(cd.shrinking_pairs)}")

        if cd.pair_drifts:
            lines.append(f"\n  Top changing package pairs:")
            lines.append(f"  {'Source':<25s} {'Target':<25s} {'Type':<12s} {'Delta':>6s} {'Trend':<10s}")
            lines.append(f"  {'─' * 80}")
            for p in cd.pair_drifts[:10]:
                src = p.source_package[-24:] if len(p.source_package) > 24 else p.source_package
                tgt = p.target_package[-24:] if len(p.target_package) > 24 else p.target_package
                lines.append(f"  {src:<25s} {tgt:<25s} {p.edge_type:<12s} "
                           f"{p.delta:>+6d} {p.trend:<10s}")

    # 3. Cycle Evolution
    if report.cycle_evolution:
        ce = report.cycle_evolution
        lines.append(f"\n{'─' * 90}")
        lines.append("  3. CYCLE EVOLUTION")
        lines.append(f"{'─' * 90}")
        lines.append(f"  Persistent: {ce.persistent_count}, "
                     f"Introduced: {ce.introduced_count}, "
                     f"Broken: {ce.broken_count}, "
                     f"Transient: {ce.transient_count}")
        lines.append(f"  Cycle count timeline: {ce.cycle_count_timeline}")

        if ce.cycles:
            lines.append(f"\n  {'Cycle Edge':<60s} {'Class':<12s} {'Seen':>5s}")
            lines.append(f"  {'─' * 80}")
            for c in ce.cycles[:10]:
                edge_str = f"{c.canonical_edge[0]} <-> {c.canonical_edge[1]}"
                if len(edge_str) > 57:
                    edge_str = "..." + edge_str[-54:]
                lines.append(f"  {edge_str:<60s} {c.classification:<12s} {c.present_count:>5d}")

    # 4. Structural Reverts
    if report.structural_reverts:
        sr = report.structural_reverts
        lines.append(f"\n{'─' * 90}")
        lines.append("  4. STRUCTURAL REVERTS")
        lines.append(f"{'─' * 90}")
        lines.append(f"  Edges with gaps: {sr.edges_with_gaps}, "
                     f"Total reverts: {sr.total_revert_count}")

        if sr.reverts:
            lines.append(f"\n  {'Source':<25s} {'Target':<25s} {'Type':<12s} {'Gaps':>5s}")
            lines.append(f"  {'─' * 70}")
            for r in sr.reverts[:10]:
                lines.append(f"  {r.source_package:<25s} {r.target_package:<25s} "
                           f"{r.edge_type:<12s} {r.gap_count:>5d}")

    # 5. Boundary Stability
    if report.boundary_stability:
        bs = report.boundary_stability
        lines.append(f"\n{'─' * 90}")
        lines.append("  5. BOUNDARY STABILITY")
        lines.append(f"{'─' * 90}")
        lines.append(f"  Load-bearing: {bs.load_bearing_count}, "
                     f"Established: {bs.established_count}, "
                     f"Recent: {bs.recent_count}, "
                     f"Volatile: {bs.volatile_count}")

    # 6. Symbol Stability
    if report.symbol_stability:
        ss = report.symbol_stability
        lines.append(f"\n{'─' * 90}")
        lines.append("  6. SYMBOL STABILITY — CHESTERTON'S FENCE CANDIDATES")
        lines.append(f"{'─' * 90}")
        lines.append(f"  Load-bearing: {len(ss.load_bearing)}, "
                     f"Established: {len(ss.established)}, "
                     f"Moderate: {len(ss.moderate)}, "
                     f"Volatile: {len(ss.volatile)}")
        lines.append(f"  Chesterton's Fence candidates: {ss.chesterton_candidates} "
                     f"(touching these should trigger warnings)")

        for tier_name, tier_list, tier_desc in [
            ("LOAD_BEARING", ss.load_bearing, "stability_score >= 0.9, present in ALL snapshots"),
            ("ESTABLISHED", ss.established, "stability_score >= 0.7"),
        ]:
            if tier_list:
                lines.append(f"\n  [{tier_name}] {tier_desc}")
                lines.append(f"  {'Symbol':<50s} {'InDeg':>6s} {'Variance':>9s} {'Score':>6s} {'Snapshots':<10s}")
                lines.append(f"  {'─' * 85}")
                for p in tier_list[:15]:
                    sym = p.display_name
                    if len(sym) > 47:
                        sym = "..." + sym[-44:]
                    snap_str = f"{p.snapshots_present}/{p.total_snapshots}"
                    lines.append(f"  {sym:<50s} {p.mean_in_degree:>6.0f} "
                               f"{p.in_degree_variance:>9.1f} {p.stability_score:>6.3f} {snap_str:<10s}")

        if ss.load_bearing_by_project:
            lines.append(f"\n  Load-bearing by project:")
            for proj, count in sorted(ss.load_bearing_by_project.items(), key=lambda x: -x[1]):
                lines.append(f"    {proj}: {count}")

    # 7. Coupling Concentration
    if report.coupling_concentration:
        cc = report.coupling_concentration
        lines.append(f"\n{'─' * 90}")
        lines.append("  7. COUPLING CONCENTRATION (God-Object Detection)")
        lines.append(f"{'─' * 90}")
        lines.append(f"  Candidates: {cc.total_candidates}")

        if cc.candidates:
            lines.append(f"\n  {'Symbol':<45s} {'InDeg':>6s} {'Delta':>6s} {'Contains':>9s} {'Ratio':>6s} {'Trend':<10s}")
            lines.append(f"  {'─' * 85}")
            for c in cc.candidates[:10]:
                sym = c.symbol
                if len(sym) > 42:
                    sym = "..." + sym[-39:]
                lines.append(f"  {sym:<45s} {c.in_degree_last:>6d} {c.in_degree_delta:>+6d} "
                           f"{c.contains_count:>9d} {c.concentration_ratio:>5.1%} {c.trend:<10s}")

    # 8. Inheritance Impact
    if report.inheritance_impact:
        ii = report.inheritance_impact
        lines.append(f"\n{'─' * 90}")
        lines.append("  8. INHERITANCE IMPACT (Python-only)")
        lines.append(f"{'─' * 90}")
        lines.append(f"  Override methods: {ii.total_override_methods_first} -> {ii.total_override_methods_last}")
        lines.append(f"  Max multiplier: {ii.max_multiplier:.1f}x, "
                     f"Avg multiplier: {ii.avg_multiplier:.1f}x")

        if ii.chains:
            lines.append(f"\n  {'Base Method':<45s} {'First':>6s} {'Last':>6s} {'Mult':>6s} {'Trend':<10s}")
            lines.append(f"  {'─' * 75}")
            for c in ii.chains[:10]:
                method = c.base_method
                if len(method) > 42:
                    method = "..." + method[-39:]
                lines.append(f"  {method:<45s} {c.override_count_first:>6d} {c.override_count_last:>6d} "
                           f"{c.multiplier:>5.1f}x {c.trend:<10s}")

    # Timings
    if report.analysis_timings:
        lines.append(f"\n{'─' * 90}")
        lines.append("  ANALYSIS TIMINGS")
        lines.append(f"{'─' * 90}")
        total_time = sum(report.analysis_timings.values())
        for name, elapsed in sorted(report.analysis_timings.items()):
            lines.append(f"  {name:<30s} {elapsed:.3f}s")
        lines.append(f"  {'Total':<30s} {total_time:.3f}s")

    lines.append(f"\n{'=' * 90}")
    lines.append("  END OF DEEP HISTORY TEMPORAL ANALYSIS REPORT")
    lines.append(f"{'=' * 90}")
    lines.append("")

    return "\n".join(lines)
