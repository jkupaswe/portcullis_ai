#!/usr/bin/env python3
"""
E2E smoke test: run analyze_repository_temporal with depth=10.

Prints the full TemporalAnalysisResult plus per-commit graph edge-type
distributions so we can verify the new AST-enriched classification shows
parameter_type, return_type, etc. across both Python and TypeScript files.
"""

import asyncio
import json
import logging
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPT_DIR / "src"))
REPO_ROOT = SCRIPT_DIR.parent

logging.basicConfig(
    level=logging.WARNING,
    stream=sys.stderr,
    format="%(levelname)s %(name)s: %(message)s",
)
# Let dependency_tracker info through so we see enrichment telemetry
logging.getLogger("services.temporal.dependency_tracker").setLevel(logging.INFO)
logging.getLogger("services.graph.enrichment_telemetry").setLevel(logging.INFO)
# Suppress noisy loggers
for noisy in ("urllib3", "posthog", "urllib3.connectionpool", "git.cmd"):
    logging.getLogger(noisy).setLevel(logging.CRITICAL)

BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"
GREEN = "\033[32m"
RED = "\033[31m"
CYAN = "\033[36m"
YELLOW = "\033[33m"


async def main():
    repo_path = str(REPO_ROOT)
    max_commits = int(sys.argv[1]) if len(sys.argv) > 1 else 10

    print(f"\n{BOLD}{'═' * 90}{RESET}")
    print(f"{BOLD} E2E TEMPORAL ANALYSIS — depth={max_commits}{RESET}")
    print(f"{BOLD} repo: {repo_path}{RESET}")
    print(f"{BOLD}{'═' * 90}{RESET}\n")

    from services.git_service import GitService
    from services.scip_service import SCIPService
    from storage.scip_store import SCIPStore
    from services.temporal.temporal_scip_service import TemporalSCIPService

    git_service = GitService(repo_path)
    store = SCIPStore()
    scip_service = SCIPService(git_service, store)

    temporal_service = TemporalSCIPService(
        repo_path=repo_path,
        git_service=git_service,
        scip_service=scip_service,
        llm_service=None,
        store=store,
        use_worktrees=True,
    )

    t0 = time.time()

    def progress(pct, msg):
        bar_w = 40
        filled = int(pct * bar_w)
        bar = "█" * filled + "░" * (bar_w - filled)
        print(f"\r  [{bar}] {pct*100:5.1f}%  {msg[:60]:<60}", end="", flush=True, file=sys.stderr)

    result = await temporal_service.analyze_repository(
        max_commits=max_commits,
        languages=None,   # auto-detect both Python and TypeScript
        incremental=False, # fresh run to exercise full pipeline
        progress_callback=progress,
    )
    elapsed = time.time() - t0

    print(f"\n", file=sys.stderr)

    # ── Summary ──
    status = f"{GREEN}SUCCESS{RESET}" if result.success else f"{RED}FAILED{RESET}"
    print(f"\n{BOLD}{'─' * 90}{RESET}")
    print(f"  Status:              {status}")
    print(f"  Commits analyzed:    {result.commits_analyzed}")
    print(f"  Symbols tracked:     {result.symbols_tracked}")
    print(f"  Dependencies found:  {result.dependencies_found}")
    print(f"  Breaking changes:    {result.breaking_changes}")
    print(f"  Insights generated:  {result.insights_generated}")
    print(f"  Time:                {elapsed:.1f}s")
    if result.errors:
        print(f"\n  {RED}Errors:{RESET}")
        for e in result.errors[:10]:
            print(f"    - {e[:120]}")
    print(f"{BOLD}{'─' * 90}{RESET}")

    # ── HEAD graph edge-type breakdown (live, enriched by tree-sitter) ──
    head_graph = temporal_service._nx_dependency_graph
    overall_edge_totals = defaultdict(int)
    overall_total = 0

    if head_graph is None:
        print(f"\n  {YELLOW}(no HEAD graph available){RESET}")
    else:
        print(f"\n{BOLD} HEAD GRAPH (live, built by dependency_tracker with tree-sitter enrichment){RESET}")
        print(f"  Nodes: {head_graph.total_nodes}   Edges: {head_graph.total_edges}")
        print(f"{BOLD}{'─' * 90}{RESET}")

        for src, tgt, data in head_graph.iter_dependencies():
            dep_type = data.get("dependency_type", "unknown")
            overall_edge_totals[dep_type] += 1
            overall_total += 1

    # ── Per-commit stored graphs (for comparison) ──
    mgr = temporal_service._commit_graph_manager
    if mgr is not None:
        commits = temporal_service._commit_order or []
        stored_edge_totals = defaultdict(int)
        stored_total = 0

        print(f"\n{BOLD} PER-COMMIT STORED GRAPHS (via CommitGraphManager){RESET}")
        print(f"{BOLD}{'─' * 90}{RESET}")

        for commit_hash in commits[:max_commits]:
            graph = await mgr.get_graph_at_commit(commit_hash)
            if graph is None:
                continue

            edge_counts = defaultdict(int)
            total = 0
            for src, tgt, data in graph.iter_dependencies():
                dep_type = data.get("dependency_type", "unknown")
                edge_counts[dep_type] += 1
                total += 1

            if total == 0:
                continue

            stored_total += total
            for k, v in edge_counts.items():
                stored_edge_totals[k] += v

            short = commit_hash[:8]
            sorted_types = sorted(edge_counts.items(), key=lambda x: -x[1])
            top = ", ".join(f"{t}={c}" for t, c in sorted_types[:6])
            print(f"  {CYAN}{short}{RESET}  {total:>4} edges  {DIM}{top}{RESET}")

        if stored_total > 0 and len(stored_edge_totals) == 1 and "call" in stored_edge_totals:
            print(f"\n  {YELLOW}NOTE: Stored per-commit graphs show all edges as 'call'.{RESET}")
            print(f"  {YELLOW}This is a known serialization gap in CommitGraphManager.{RESET}")
            print(f"  {YELLOW}The live HEAD graph (above) has the enriched types.{RESET}")

    # ── Report on HEAD graph (source of truth for enrichment) ──
    if overall_total > 0:
        print(f"\n{BOLD} HEAD GRAPH EDGE TYPE DISTRIBUTION ({overall_total} edges){RESET}")
        print(f"{'─' * 70}")
        max_count = max(overall_edge_totals.values())
        for etype, count in sorted(overall_edge_totals.items(), key=lambda x: -x[1]):
            bar_len = int(count / max_count * 35)
            pct = count / overall_total * 100
            marker = " ◄ contract surface" if etype in ("parameter_type", "return_type") else ""
            print(f"  {etype:<20} {count:>5} ({pct:>5.1f}%)  {'█' * bar_len}{marker}")
        print(f"  {'─'*20} {'─'*5}")
        print(f"  {'TOTAL':<20} {overall_total:>5}")

        # ── Validation checks ──
        print(f"\n{BOLD} VALIDATION CHECKS{RESET}")
        print(f"{'─' * 70}")

        checks_passed = 0
        checks_total = 0

        def check(name, condition):
            nonlocal checks_passed, checks_total
            checks_total += 1
            if condition:
                checks_passed += 1
                print(f"  {GREEN}PASS{RESET}  {name}")
            else:
                print(f"  {RED}FAIL{RESET}  {name}")

        check("analysis succeeded", result.success)
        check("call edges exist", overall_edge_totals.get("call", 0) > 0)
        check("instantiation edges exist", overall_edge_totals.get("instantiation", 0) > 0)
        check("type_reference edges exist", overall_edge_totals.get("type_reference", 0) > 0)
        check("parameter_type edges exist (contract surface)", overall_edge_totals.get("parameter_type", 0) > 0)
        check("return_type edges exist (contract surface)", overall_edge_totals.get("return_type", 0) > 0)
        check("attribute_access edges exist", overall_edge_totals.get("attribute_access", 0) > 0)
        check("import edges exist", overall_edge_totals.get("import", 0) > 0)
        check("no unknown edges", overall_edge_totals.get("unknown", 0) == 0)
        check("reference < 30% of total (enrichment working)",
              overall_edge_totals.get("reference", 0) / overall_total < 0.30)
        check("parameter_type + return_type > 5% (contract surface detected)",
              (overall_edge_totals.get("parameter_type", 0) + overall_edge_totals.get("return_type", 0)) / overall_total > 0.05)

        print(f"\n  {BOLD}{checks_passed}/{checks_total} checks passed{RESET}")

    print()


if __name__ == "__main__":
    asyncio.run(main())
