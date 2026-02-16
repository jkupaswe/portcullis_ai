#!/usr/bin/env python3
"""
Deep History Evolution Analysis v2 — per-module breakdown + temporal analysis layer.

Loads the 8 sampled snapshots from the latest dogfood run, produces:
1. Overall evolution timeline
2. Per-project node evolution with kind breakdown
3. Per-project edge evolution with type breakdown
4. Cross-project dependency matrix evolution
5. Temporal analysis layer (Step 2) per-module insights
6. Hotspot velocity mapped to modules
7. Coupling drift mapped to module pairs
8. Inheritance impact per module
"""
import gzip
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from cli.deep_history.snapshot import (
    GraphSnapshot, SnapshotMetrics, EdgeProvenance,
    compute_edge_provenance,
)
from cli.deep_history.analyses.hotspot_velocity import compute_hotspot_velocity
from cli.deep_history.analyses.coupling_drift import compute_coupling_drift
from cli.deep_history.analyses.cycle_evolution import compute_cycle_evolution
from cli.deep_history.analyses.structural_reverts import compute_structural_reverts
from cli.deep_history.analyses.boundary_stability import compute_boundary_stability
from cli.deep_history.analyses.coupling_concentration import compute_coupling_concentration
from cli.deep_history.analyses.inheritance_impact import compute_inheritance_impact_drift

CACHE_DIR = Path(__file__).parent.parent / ".historepo" / "deep_history"
METRICS_DIR = CACHE_DIR / "snapshot_metrics"
GRAPHS_DIR = CACHE_DIR / "graphs"

# The 8 commits from the latest dogfood run (sampled by the pipeline)
SAMPLED_COMMITS = [
    "fd43a7a16806",  # 2026-01-08
    "d9af5cf2",      # 2026-01-20
    "5e20e2136832",  # 2026-01-23
    "95205902eadb",  # 2026-01-25
    "fcdb9a97",      # 2026-02-12
    "3dd7dcd21979",  # 2026-02-14
    "cf71a4dc",      # 2026-02-16
    "d59c42595767",  # 2026-02-16 (HEAD)
]


def load_snapshot(commit_prefix):
    """Load a snapshot's metrics from cache."""
    for f in METRICS_DIR.glob(f"{commit_prefix}*.metrics.json.gz"):
        with gzip.open(f, "rt") as fh:
            data = json.load(fh)
        return data
    return None


def load_graph(commit_prefix):
    """Load a full graph dict from cache."""
    for f in GRAPHS_DIR.glob(f"{commit_prefix}*.graph.json.gz"):
        with gzip.open(f, "rt") as fh:
            return json.load(fh)
    return None


def build_graph_snapshots(snapshots_raw):
    """Convert raw snapshot dicts to GraphSnapshot objects for analysis functions."""
    from datetime import datetime
    graph_snapshots = []
    for raw in snapshots_raw:
        metrics = SnapshotMetrics.from_dict(raw.get("metrics", {}))
        ts = raw.get("timestamp")
        if ts and isinstance(ts, str):
            ts = datetime.fromisoformat(ts)
        gs = GraphSnapshot(
            commit_hash=raw["commit_hash"],
            timestamp=ts,
            metrics=metrics,
        )
        # Build typed_edge_matrix dict for provenance
        for entry in metrics.typed_edge_matrix:
            src, tgt, etype, count = entry
            gs.typed_edge_matrix[(src, tgt, etype)] = count
        graph_snapshots.append(gs)
    return graph_snapshots


def per_project_breakdown(graph_dict):
    """Compute per-project node counts and edge counts from a graph dict."""
    nodes = graph_dict.get("nodes", [])
    edges = graph_dict.get("edges", [])

    sym_file = {}
    for node in nodes:
        sid = node.get("id", "")
        fp = node.get("file_path", "")
        sym_file[sid] = fp

    project_nodes = defaultdict(lambda: defaultdict(int))
    for node in nodes:
        fp = node.get("file_path", "")
        project = fp.split("/")[0] if "/" in fp else "(root)"
        kind = node.get("kind", "unknown")
        project_nodes[project][kind] += 1

    project_intra_edges = defaultdict(lambda: defaultdict(int))
    cross_project = defaultdict(int)
    for edge in edges:
        src = edge.get("source", "")
        tgt = edge.get("target", "")
        etype = edge.get("dependency_type", "unknown")
        src_fp = sym_file.get(src, "")
        tgt_fp = sym_file.get(tgt, "")
        src_proj = src_fp.split("/")[0] if "/" in src_fp else "(root)"
        tgt_proj = tgt_fp.split("/")[0] if "/" in tgt_fp else "(root)"
        if src_proj == tgt_proj:
            project_intra_edges[src_proj][etype] += 1
        else:
            key = f"{src_proj} -> {tgt_proj}"
            cross_project[key] += 1

    return project_nodes, project_intra_edges, cross_project


def _sym_to_project(symbol):
    """Map a symbol ID to its project based on naming patterns."""
    if "historepo_ai" in symbol or "scip-python" in symbol:
        return "historepo_ai"
    if "historepo-vscode" in symbol or "portcullis-vscode" in symbol:
        return "historepo-vscode"
    if "portcullis-codex" in symbol:
        return "portcullis-codex"
    if "portcullis_ui" in symbol:
        return "portcullis_ui"
    if "portcullis_ai" in symbol:
        return "portcullis_ai"
    return "(unknown)"


def main():
    # Load the 8 sampled snapshots
    snapshots_raw = []
    for prefix in SAMPLED_COMMITS:
        data = load_snapshot(prefix)
        if data:
            snapshots_raw.append(data)

    snapshots_raw.sort(key=lambda s: s.get("timestamp", ""))

    if not snapshots_raw:
        print("No cached snapshots found.")
        return

    n = len(snapshots_raw)
    print()
    print("=" * 100)
    print("  DEEP HISTORY EVOLUTION + TEMPORAL ANALYSIS — PER-MODULE BREAKDOWN")
    print(f"  {n} snapshots: {snapshots_raw[0]['timestamp'][:10]} to {snapshots_raw[-1]['timestamp'][:10]}")
    print("=" * 100)

    # ================================================================
    # 1. Overall Evolution Timeline
    # ================================================================
    print(f"\n{'─' * 100}")
    print("  1. OVERALL EVOLUTION TIMELINE")
    print(f"{'─' * 100}")
    print(f"  {'Commit':<10s} {'Date':<12s} {'Nodes':>7s} {'Edges':>7s} "
          f"{'Contains':>9s} {'Overrides':>10s} {'Inherit':>8s} "
          f"{'Pkgs':>5s} {'XPkg':>5s} {'Cycles':>7s}")
    print(f"  {'─' * 95}")

    for snap in snapshots_raw:
        m = snap.get("metrics", {})
        ch = snap["commit_hash"][:8]
        dt = snap["timestamp"][:10]
        print(f"  {ch:<10s} {dt:<12s} "
              f"{m.get('total_nodes', 0):>7d} "
              f"{m.get('total_edges', 0):>7d} "
              f"{m.get('contains_edges', 0):>9d} "
              f"{m.get('overrides_edges', 0):>10d} "
              f"{m.get('inheritance_edges', 0):>8d} "
              f"{m.get('package_count', 0):>5d} "
              f"{m.get('cross_package_edges', 0):>5d} "
              f"{m.get('cycle_count', 0):>7d}")

    first_m = snapshots_raw[0]["metrics"]
    last_m = snapshots_raw[-1]["metrics"]
    print(f"\n  Delta (first -> last):")
    for key, label in [
        ("total_nodes", "Nodes"), ("total_edges", "Edges"),
        ("contains_edges", "CONTAINS"), ("overrides_edges", "OVERRIDES"),
        ("inheritance_edges", "Inheritance"), ("package_count", "Packages"),
        ("cross_package_edges", "Cross-Pkg Edges"), ("cycle_count", "Cycles"),
    ]:
        v1 = first_m.get(key, 0)
        v2 = last_m.get(key, 0)
        delta = v2 - v1
        pct = (delta / v1 * 100) if v1 else 0
        print(f"    {label:<18s}: {v1:>7d} -> {v2:>7d}  ({delta:>+6d}, {pct:>+.1f}%)")

    # ================================================================
    # 2. Per-Project NODE Evolution (from full graphs)
    # ================================================================
    print(f"\n{'─' * 100}")
    print("  2. PER-MODULE NODE EVOLUTION")
    print(f"{'─' * 100}")

    project_timelines = {}
    all_projects = set()

    for snap in snapshots_raw:
        ch = snap["commit_hash"][:12]
        graph = load_graph(ch)
        if not graph:
            continue
        proj_nodes, proj_edges, cross_proj = per_project_breakdown(graph)

        for proj, kinds in proj_nodes.items():
            all_projects.add(proj)
            total = sum(kinds.values())
            if proj not in project_timelines:
                project_timelines[proj] = []
            project_timelines[proj].append((
                snap["commit_hash"][:8], snap["timestamp"][:10],
                total, kinds, proj_edges.get(proj, {}), sum(proj_edges.get(proj, {}).values())
            ))

    for proj in sorted(all_projects):
        if proj == "(root)":
            continue
        timeline = project_timelines.get(proj, [])
        if not timeline:
            continue

        first_total = timeline[0][2]
        last_total = timeline[-1][2]
        first_edges = timeline[0][5]
        last_edges = timeline[-1][5]
        node_delta = last_total - first_total
        edge_delta = last_edges - first_edges

        print(f"\n  {'━' * 96}")
        print(f"  {proj}")
        print(f"  {'━' * 96}")
        print(f"    Nodes: {first_total} -> {last_total} ({node_delta:+d})")
        print(f"    Intra-module edges: {first_edges} -> {last_edges} ({edge_delta:+d})")

        # Node kind breakdown table
        print(f"\n    {'Commit':<10s} {'Date':<12s} {'Total':>7s}  {'Breakdown (top kinds)'}")
        print(f"    {'─' * 88}")
        for commit, date, total, kinds, _, _ in timeline:
            top = sorted(kinds.items(), key=lambda x: -x[1])[:6]
            breakdown = ", ".join(f"{k}={v}" for k, v in top)
            print(f"    {commit:<10s} {date:<12s} {total:>7d}  {breakdown}")

        # Edge type breakdown table
        print(f"\n    {'Commit':<10s} {'Date':<12s} {'Edges':>7s}  {'Top edge types'}")
        print(f"    {'─' * 88}")
        for commit, date, _, _, etypes, edge_total in timeline:
            top = sorted(etypes.items(), key=lambda x: -x[1])[:5]
            breakdown = ", ".join(f"{k}={v}" for k, v in top)
            print(f"    {commit:<10s} {date:<12s} {edge_total:>7d}  {breakdown}")

    # ================================================================
    # 3. Cross-Project Dependency Matrix at First and Last
    # ================================================================
    print(f"\n{'─' * 100}")
    print("  3. CROSS-MODULE DEPENDENCY EVOLUTION")
    print(f"{'─' * 100}")

    first_ch = snapshots_raw[0]["commit_hash"][:12]
    last_ch = snapshots_raw[-1]["commit_hash"][:12]
    first_graph = load_graph(first_ch)
    last_graph = load_graph(last_ch)

    if first_graph and last_graph:
        _, _, first_cross = per_project_breakdown(first_graph)
        _, _, last_cross = per_project_breakdown(last_graph)

        all_dep_keys = set(first_cross.keys()) | set(last_cross.keys())
        dep_rows = []
        for key in sorted(all_dep_keys):
            fc = first_cross.get(key, 0)
            lc = last_cross.get(key, 0)
            delta = lc - fc
            dep_rows.append((key, fc, lc, delta))

        dep_rows.sort(key=lambda x: -abs(x[3]))

        print(f"\n  {'Cross-Module Dependency':<48s} {'First':>6s} {'Last':>6s} {'Delta':>7s}")
        print(f"  {'─' * 70}")
        for key, fc, lc, delta in dep_rows:
            if fc > 0 or lc > 0:
                mark = " NEW" if fc == 0 else (" GONE" if lc == 0 else "")
                print(f"  {key:<48s} {fc:>6d} {lc:>6d} {delta:>+7d}{mark}")

    # ================================================================
    # 4. Temporal Analysis — Hotspot Velocity Per Module
    # ================================================================
    graph_snapshots = build_graph_snapshots(snapshots_raw)
    edge_provenance = compute_edge_provenance(graph_snapshots)

    hv = compute_hotspot_velocity(graph_snapshots)

    print(f"\n{'─' * 100}")
    print("  4. HOTSPOT VELOCITY — PER-MODULE BREAKDOWN")
    print(f"{'─' * 100}")

    # Group trajectories by project
    module_hotspots = defaultdict(list)
    for t in hv.trajectories:
        proj = _sym_to_project(t.symbol)
        module_hotspots[proj].append(t)

    for proj in sorted(module_hotspots.keys()):
        trajectories = module_hotspots[proj]
        accel = [t for t in trajectories if t.trend == "accelerating"]
        new = [t for t in trajectories if t.trend == "new"]
        stable = [t for t in trajectories if t.trend == "stable"]
        declined = [t for t in trajectories if t.trend in ("declining", "disappeared")]

        print(f"\n  {proj}: {len(accel)} accelerating, {len(new)} new, "
              f"{len(stable)} stable, {len(declined)} declining/disappeared")

        top = sorted(trajectories, key=lambda t: -abs(t.delta))[:8]
        if top:
            print(f"    {'Symbol':<52s} {'First':>6s} {'Last':>6s} {'Delta':>6s} {'Trend'}")
            print(f"    {'─' * 82}")
            for t in top:
                sym = t.symbol
                if len(sym) > 49:
                    sym = "..." + sym[-46:]
                print(f"    {sym:<52s} {t.first_degree:>6d} {t.last_degree:>6d} {t.delta:>+6d} {t.trend}")

    # ================================================================
    # 5. Coupling Drift — Per-Module Pair Analysis
    # ================================================================
    cd = compute_coupling_drift(graph_snapshots, min_delta=1)

    print(f"\n{'─' * 100}")
    print("  5. COUPLING DRIFT — PER-MODULE ANALYSIS")
    print(f"{'─' * 100}")
    print(f"\n  Overall coupling density: {cd.first_density:.3f} -> {cd.last_density:.3f} "
          f"({cd.density_pct_change:+.1f}%)")
    print(f"  Architecture health: {cd.architecture_health}")
    print(f"  Density timeline: {[f'{d:.3f}' for d in cd.density_timeline]}")

    # Group by source module
    module_pairs = defaultdict(list)
    for p in cd.pair_drifts:
        # Extract top-level project from package path
        src_proj = p.source_package.split("/")[0] if "/" in p.source_package else p.source_package
        tgt_proj = p.target_package.split("/")[0] if "/" in p.target_package else p.target_package
        module_pairs[f"{src_proj} -> {tgt_proj}"].append(p)

    print(f"\n  {'Module Coupling':<40s} {'Pairs':>6s} {'Total Delta':>12s}")
    print(f"  {'─' * 62}")
    module_pair_summary = []
    for key, pairs in module_pairs.items():
        total_delta = sum(p.delta for p in pairs)
        module_pair_summary.append((key, len(pairs), total_delta))
    module_pair_summary.sort(key=lambda x: -abs(x[2]))
    for key, count, total_delta in module_pair_summary:
        print(f"  {key:<40s} {count:>6d} {total_delta:>+12d}")

    # ================================================================
    # 6. Cycle Evolution — Per-Module Detail
    # ================================================================
    ce = compute_cycle_evolution(graph_snapshots)

    print(f"\n{'─' * 100}")
    print("  6. CYCLE EVOLUTION — DETAILED")
    print(f"{'─' * 100}")
    print(f"\n  Persistent: {ce.persistent_count}, Introduced: {ce.introduced_count}, "
          f"Broken: {ce.broken_count}, Transient: {ce.transient_count}")
    print(f"  Cycle count per snapshot: {ce.cycle_count_timeline}")

    if ce.cycles:
        print(f"\n  {'Cycle (canonical edge)':<70s} {'Class':<12s} {'First':>6s} {'Last':>6s} {'Seen':>5s}")
        print(f"  {'─' * 97}")
        for c in ce.cycles:
            edge_str = f"{c.canonical_edge[0]} <-> {c.canonical_edge[1]}"
            if len(edge_str) > 67:
                edge_str = "..." + edge_str[-64:]
            first_ch = c.first_seen_commit[:8]
            last_ch = c.last_seen_commit[:8]
            print(f"  {edge_str:<70s} {c.classification:<12s} {first_ch:>6s} {last_ch:>6s} {c.present_count:>5d}")

    # ================================================================
    # 7. Boundary Stability — Full Classification
    # ================================================================
    bs = compute_boundary_stability(graph_snapshots, edge_provenance)

    print(f"\n{'─' * 100}")
    print("  7. BOUNDARY STABILITY — FULL CLASSIFICATION")
    print(f"{'─' * 100}")
    print(f"\n  Load-bearing: {bs.load_bearing_count}, Established: {bs.established_count}, "
          f"Recent: {bs.recent_count}, Volatile: {bs.volatile_count}")

    # Group by classification
    for classification in ["load_bearing", "established", "recent", "volatile"]:
        boundaries = [b for b in bs.boundaries if b.classification == classification]
        if not boundaries:
            continue
        print(f"\n  [{classification.upper()}] ({len(boundaries)} boundaries)")
        print(f"    {'Source':<32s} {'Target':<32s} {'Types':>5s} {'Edges':>6s} {'Lifespan':>8s}")
        print(f"    {'─' * 88}")
        shown = 0
        for b in boundaries[:15]:
            src = b.source_package
            if len(src) > 30:
                src = "..." + src[-27:]
            tgt = b.target_package
            if len(tgt) > 30:
                tgt = "..." + tgt[-27:]
            print(f"    {src:<32s} {tgt:<32s} {b.total_edge_types:>5d} "
                  f"{b.total_edge_count:>6d} {b.lifespan_commits:>5d}/{n}")
            shown += 1
        if len(boundaries) > shown:
            print(f"    ... and {len(boundaries) - shown} more")

    # ================================================================
    # 8. Coupling Concentration — God-Object Candidates Per Module
    # ================================================================
    def _graph_loader(commit_prefix):
        return load_graph(commit_prefix)

    cc = compute_coupling_concentration(graph_snapshots, _graph_loader)

    print(f"\n{'─' * 100}")
    print("  8. COUPLING CONCENTRATION — GOD-OBJECT CANDIDATES")
    print(f"{'─' * 100}")
    print(f"\n  Candidates: {cc.total_candidates}")

    if cc.candidates:
        # Group by project
        by_proj = defaultdict(list)
        for c in cc.candidates:
            fp = c.file_path
            proj = fp.split("/")[0] if "/" in fp else "(root)"
            by_proj[proj].append(c)

        for proj in sorted(by_proj.keys()):
            candidates = by_proj[proj]
            print(f"\n  [{proj}]")
            print(f"    {'Symbol':<48s} {'InDeg':>6s} {'Delta':>6s} {'Contains':>9s} {'Ratio':>6s} {'Trend'}")
            print(f"    {'─' * 82}")
            for c in candidates:
                sym = c.symbol
                if len(sym) > 45:
                    sym = "..." + sym[-42:]
                print(f"    {sym:<48s} {c.in_degree_last:>6d} {c.in_degree_delta:>+6d} "
                      f"{c.contains_count:>9d} {c.concentration_ratio:>5.1%} {c.trend}")

    # ================================================================
    # 9. Inheritance Impact — Override Chains Per Module
    # ================================================================
    ii = compute_inheritance_impact_drift(graph_snapshots, _graph_loader, min_overrides=2)

    print(f"\n{'─' * 100}")
    print("  9. INHERITANCE IMPACT — OVERRIDE CHAINS (Python-only)")
    print(f"{'─' * 100}")
    print(f"\n  Override methods: {ii.total_override_methods_first} -> {ii.total_override_methods_last}")
    print(f"  Max multiplier: {ii.max_multiplier:.1f}x, Avg multiplier: {ii.avg_multiplier:.1f}x")

    if ii.chains:
        # Group by base class
        by_class = defaultdict(list)
        for c in ii.chains:
            by_class[c.base_class].append(c)

        for base_class in sorted(by_class.keys()):
            chains = by_class[base_class]
            total_overrides = sum(c.override_count_last for c in chains)
            print(f"\n  [{base_class}] — {len(chains)} methods, {total_overrides} total overrides")
            print(f"    {'Method':<48s} {'First':>6s} {'Last':>6s} {'Mult':>6s} {'Trend'}")
            print(f"    {'─' * 72}")
            for c in chains:
                method = c.base_method
                if len(method) > 45:
                    method = "..." + method[-42:]
                print(f"    {method:<48s} {c.override_count_first:>6d} {c.override_count_last:>6d} "
                      f"{c.multiplier:>5.1f}x {c.trend}")

    # ================================================================
    # 10. Structural Reverts
    # ================================================================
    sr = compute_structural_reverts(edge_provenance)

    print(f"\n{'─' * 100}")
    print("  10. STRUCTURAL REVERTS")
    print(f"{'─' * 100}")
    print(f"\n  Edges with gaps: {sr.edges_with_gaps}, Total reverts: {sr.total_revert_count}")
    if sr.reverts:
        for r in sr.reverts:
            print(f"    {r.source_package} -> {r.target_package} [{r.edge_type}]: "
                  f"{r.gap_count} gaps")

    print(f"\n{'=' * 100}")
    print("  END OF DEEP HISTORY EVOLUTION + TEMPORAL ANALYSIS")
    print(f"{'=' * 100}\n")


if __name__ == "__main__":
    main()
