#!/usr/bin/env python3
"""
Deep History Evolution Analysis — detailed per-module breakdown across snapshots.

Loads cached snapshot metrics and full graphs to produce:
1. Overall evolution timeline
2. Per-project node/edge growth
3. Edge type evolution
4. Package boundary evolution
5. Hotspot drift
6. Structural edge (CONTAINS/OVERRIDES) evolution
7. Cross-project dependency evolution
"""
import gzip
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

CACHE_DIR = Path(__file__).parent.parent / ".historepo" / "deep_history"
METRICS_DIR = CACHE_DIR / "snapshot_metrics"
GRAPHS_DIR = CACHE_DIR / "graphs"


def load_all_snapshots():
    """Load all cached snapshot metrics, sorted chronologically."""
    snapshots = []
    for f in sorted(METRICS_DIR.glob("*.metrics.json.gz")):
        with gzip.open(f, "rt") as fh:
            data = json.load(fh)
        snapshots.append(data)

    # Sort by timestamp
    snapshots.sort(key=lambda s: s.get("timestamp", ""))
    return snapshots


def load_graph(commit_hash_prefix):
    """Load a full graph dict from cache."""
    for f in GRAPHS_DIR.glob(f"{commit_hash_prefix}*.graph.json.gz"):
        with gzip.open(f, "rt") as fh:
            return json.load(fh)
    return None


def per_project_breakdown(graph_dict):
    """Compute per-project node counts and edge counts from a graph dict."""
    nodes = graph_dict.get("nodes", [])
    edges = graph_dict.get("edges", [])

    # Build symbol -> file_path mapping
    sym_file = {}
    for node in nodes:
        sid = node.get("id", "")
        fp = node.get("file_path", "")
        sym_file[sid] = fp

    # Per-project nodes
    project_nodes = defaultdict(lambda: defaultdict(int))
    for node in nodes:
        fp = node.get("file_path", "")
        project = fp.split("/")[0] if "/" in fp else "(root)"
        kind = node.get("kind", "unknown")
        project_nodes[project][kind] += 1

    # Per-project intra-edges and cross-project edges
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


def main():
    snapshots = load_all_snapshots()
    if not snapshots:
        print("No cached snapshots found.")
        return

    print()
    print("=" * 90)
    print("  DEEP HISTORY EVOLUTION ANALYSIS")
    print(f"  {len(snapshots)} snapshots across "
          f"{snapshots[0]['timestamp'][:10]} to {snapshots[-1]['timestamp'][:10]}")
    print("=" * 90)

    # ================================================================
    # 1. Overall Evolution Timeline
    # ================================================================
    print(f"\n{'─' * 90}")
    print("  1. OVERALL EVOLUTION TIMELINE")
    print(f"{'─' * 90}")
    print(f"  {'Commit':<10s} {'Date':<12s} {'Nodes':>7s} {'Edges':>7s} "
          f"{'Contains':>9s} {'Overrides':>10s} {'Inherit':>8s} "
          f"{'Pkgs':>5s} {'XPkg':>5s} {'Cycles':>7s}")
    print(f"  {'─' * 85}")

    prev_metrics = None
    for snap in snapshots:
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
        prev_metrics = m

    # Deltas
    first_m = snapshots[0]["metrics"]
    last_m = snapshots[-1]["metrics"]
    print(f"\n  Delta (first -> last):")
    for key, label in [
        ("total_nodes", "Nodes"),
        ("total_edges", "Edges"),
        ("contains_edges", "CONTAINS"),
        ("overrides_edges", "OVERRIDES"),
        ("inheritance_edges", "Inheritance"),
        ("package_count", "Packages"),
        ("cross_package_edges", "Cross-Pkg Edges"),
        ("cycle_count", "Cycles"),
    ]:
        v1 = first_m.get(key, 0)
        v2 = last_m.get(key, 0)
        delta = v2 - v1
        pct = (delta / v1 * 100) if v1 else 0
        print(f"    {label:<18s}: {v1:>7d} -> {v2:>7d}  ({delta:>+6d}, {pct:>+.1f}%)")

    # ================================================================
    # 2. Edge Type Evolution
    # ================================================================
    print(f"\n{'─' * 90}")
    print("  2. EDGE TYPE EVOLUTION")
    print(f"{'─' * 90}")

    # Collect all edge types across snapshots
    all_etypes = set()
    for snap in snapshots:
        all_etypes.update(snap["metrics"].get("edge_count_by_type", {}).keys())
    all_etypes = sorted(all_etypes)

    # Header
    header = f"  {'Edge Type':<22s}"
    for snap in snapshots:
        header += f" {snap['commit_hash'][:8]:>9s}"
    header += f" {'Delta':>8s}"
    print(header)
    print(f"  {'─' * (22 + 10 * len(snapshots) + 8)}")

    for etype in all_etypes:
        row = f"  {etype:<22s}"
        values = []
        for snap in snapshots:
            v = snap["metrics"].get("edge_count_by_type", {}).get(etype, 0)
            values.append(v)
            row += f" {v:>9d}"
        delta = values[-1] - values[0]
        row += f" {delta:>+8d}"
        print(row)

    # ================================================================
    # 3. Node Kind Evolution
    # ================================================================
    print(f"\n{'─' * 90}")
    print("  3. NODE KIND EVOLUTION")
    print(f"{'─' * 90}")

    all_kinds = set()
    for snap in snapshots:
        all_kinds.update(snap["metrics"].get("node_count_by_kind", {}).keys())
    all_kinds = sorted(all_kinds)

    header = f"  {'Kind':<15s}"
    for snap in snapshots:
        header += f" {snap['commit_hash'][:8]:>9s}"
    header += f" {'Delta':>8s}"
    print(header)
    print(f"  {'─' * (15 + 10 * len(snapshots) + 8)}")

    for kind in all_kinds:
        row = f"  {kind:<15s}"
        values = []
        for snap in snapshots:
            v = snap["metrics"].get("node_count_by_kind", {}).get(kind, 0)
            values.append(v)
            row += f" {v:>9d}"
        delta = values[-1] - values[0]
        row += f" {delta:>+8d}"
        print(row)

    # ================================================================
    # 4. Per-Project Breakdown (from full graphs)
    # ================================================================
    print(f"\n{'─' * 90}")
    print("  4. PER-PROJECT NODE EVOLUTION")
    print(f"{'─' * 90}")

    project_timelines = {}  # project -> [(commit, total_nodes)]
    all_projects = set()

    for snap in snapshots:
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
            project_timelines[proj].append((snap["commit_hash"][:8], snap["timestamp"][:10], total, kinds))

    # Print per-project node counts
    for proj in sorted(all_projects):
        if proj == "(root)":
            continue
        timeline = project_timelines.get(proj, [])
        if not timeline:
            continue

        # First and last snapshot for this project
        first_total = timeline[0][2] if timeline else 0
        last_total = timeline[-1][2] if timeline else 0
        delta = last_total - first_total

        print(f"\n  {proj}:")
        print(f"    {'Commit':<10s} {'Date':<12s} {'Total':>7s}  {'Breakdown'}")
        print(f"    {'─' * 75}")
        for commit, date, total, kinds in timeline:
            # Top kinds
            top = sorted(kinds.items(), key=lambda x: -x[1])[:5]
            breakdown = ", ".join(f"{k}={v}" for k, v in top)
            print(f"    {commit:<10s} {date:<12s} {total:>7d}  {breakdown}")
        if len(timeline) >= 2:
            print(f"    {'Growth:':<23s} {first_total} -> {last_total} ({delta:+d})")

    # ================================================================
    # 5. Per-Project EDGE Evolution
    # ================================================================
    print(f"\n{'─' * 90}")
    print("  5. PER-PROJECT INTRA-EDGE EVOLUTION")
    print(f"{'─' * 90}")

    project_edge_timelines = {}

    for snap in snapshots:
        ch = snap["commit_hash"][:12]
        graph = load_graph(ch)
        if not graph:
            continue
        _, proj_edges, _ = per_project_breakdown(graph)

        for proj, etypes in proj_edges.items():
            if proj not in project_edge_timelines:
                project_edge_timelines[proj] = []
            total = sum(etypes.values())
            project_edge_timelines[proj].append((
                snap["commit_hash"][:8], snap["timestamp"][:10], total, etypes
            ))

    for proj in sorted(all_projects):
        if proj == "(root)":
            continue
        timeline = project_edge_timelines.get(proj, [])
        if not timeline:
            continue

        first_total = timeline[0][2] if timeline else 0
        last_total = timeline[-1][2] if timeline else 0

        print(f"\n  {proj}:")
        print(f"    {'Commit':<10s} {'Date':<12s} {'Total':>7s}  {'Top Edge Types'}")
        print(f"    {'─' * 75}")
        for commit, date, total, etypes in timeline:
            top = sorted(etypes.items(), key=lambda x: -x[1])[:4]
            breakdown = ", ".join(f"{k}={v}" for k, v in top)
            print(f"    {commit:<10s} {date:<12s} {total:>7d}  {breakdown}")
        if len(timeline) >= 2:
            delta = last_total - first_total
            print(f"    {'Growth:':<23s} {first_total} -> {last_total} ({delta:+d})")

    # ================================================================
    # 6. Cross-Project Dependencies Evolution
    # ================================================================
    print(f"\n{'─' * 90}")
    print("  6. CROSS-PROJECT DEPENDENCY EVOLUTION")
    print(f"{'─' * 90}")

    # Track cross-project edges per snapshot
    cross_proj_timelines = defaultdict(list)  # "A -> B" -> [(commit, count)]

    for snap in snapshots:
        ch = snap["commit_hash"][:12]
        graph = load_graph(ch)
        if not graph:
            continue
        _, _, cross_proj = per_project_breakdown(graph)

        all_keys = set(cross_proj.keys())
        for key in all_keys:
            cross_proj_timelines[key].append((
                snap["commit_hash"][:8], cross_proj.get(key, 0)
            ))

    # Show significant cross-project dependencies (present in last snapshot)
    last_ch = snapshots[-1]["commit_hash"][:12]
    last_graph = load_graph(last_ch)
    if last_graph:
        _, _, last_cross = per_project_breakdown(last_graph)
        significant = sorted(last_cross.items(), key=lambda x: -x[1])

        print(f"\n  Cross-project edges at HEAD ({snapshots[-1]['commit_hash'][:8]}):")
        print(f"    {'Dependency':<45s} {'Count':>6s}")
        print(f"    {'─' * 55}")
        for dep, count in significant:
            if count >= 1:
                print(f"    {dep:<45s} {count:>6d}")

    # ================================================================
    # 7. Hotspot Evolution
    # ================================================================
    print(f"\n{'─' * 90}")
    print("  7. HOTSPOT EVOLUTION (Top-10 symbols by in-degree)")
    print(f"{'─' * 90}")

    for i, snap in enumerate(snapshots):
        m = snap["metrics"]
        hotspots = m.get("hotspot_symbols", [])
        ch = snap["commit_hash"][:8]
        dt = snap["timestamp"][:10]

        if i == 0 or i == len(snapshots) - 1:
            print(f"\n  {ch} ({dt}):")
            for rank, (sym, degree) in enumerate(hotspots[:10], 1):
                # Shorten symbol for display
                short = sym
                if len(sym) > 60:
                    short = "..." + sym[-57:]
                print(f"    {rank:>2d}. [{degree:>3d}] {short}")

    # ================================================================
    # 8. Structural Edge Detail
    # ================================================================
    print(f"\n{'─' * 90}")
    print("  8. STRUCTURAL EDGES (CONTAINS + OVERRIDES) EVOLUTION")
    print(f"{'─' * 90}")

    print(f"\n  {'Commit':<10s} {'Date':<12s} {'Contains':>9s} {'Overrides':>10s} "
          f"{'Inherit':>8s} {'MaxDepth':>9s} {'OvrClasses':>11s} {'OvrMethods':>11s}")
    print(f"  {'─' * 80}")

    for snap in snapshots:
        m = snap["metrics"]
        print(f"  {snap['commit_hash'][:8]:<10s} {snap['timestamp'][:10]:<12s} "
              f"{m.get('contains_edges', 0):>9d} "
              f"{m.get('overrides_edges', 0):>10d} "
              f"{m.get('inheritance_edges', 0):>8d} "
              f"{m.get('max_inheritance_depth', 0):>9d} "
              f"{m.get('classes_with_overrides', 0):>11d} "
              f"{m.get('total_override_methods', 0):>11d}")

    # ================================================================
    # 9. Edge Provenance Summary
    # ================================================================
    print(f"\n{'─' * 90}")
    print("  9. TYPED EDGE MATRIX EVOLUTION (cross-package typed edges)")
    print(f"{'─' * 90}")

    # Count typed edges per snapshot
    print(f"\n  {'Commit':<10s} {'Date':<12s} {'Typed Edges':>12s} {'Unique Pairs':>13s}")
    print(f"  {'─' * 50}")
    for snap in snapshots:
        m = snap["metrics"]
        tem = m.get("typed_edge_matrix", [])
        total_count = sum(e[3] for e in tem) if tem else 0
        unique_pairs = len(tem)
        print(f"  {snap['commit_hash'][:8]:<10s} {snap['timestamp'][:10]:<12s} "
              f"{total_count:>12d} {unique_pairs:>13d}")

    print(f"\n{'=' * 90}")
    print("  END OF DEEP HISTORY EVOLUTION ANALYSIS")
    print(f"{'=' * 90}\n")


if __name__ == "__main__":
    main()
