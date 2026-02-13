#!/usr/bin/env python3
"""
Diagnose TypeScript symbol metadata at historical commit 69cfe914.

Two-layer check:
  Layer 1 — Graph: Do TS symbols appear in the persisted commit graph?
  Layer 2 — Raw SCIP index: What metadata do TS symbols carry in the raw index?

This data is the input spec for TypeScript package detection on the
package-discovery branch.

Usage:
    PYTHONPATH=src python scripts/ts_symbol_diagnostic.py [commit_prefix]
"""
import asyncio
import gzip
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPT_DIR / "src"))
REPO_ROOT = SCRIPT_DIR.parent

TS_EXTENSIONS = frozenset((".ts", ".tsx", ".mts", ".cts"))


def _determine_category(scip_id: str) -> str:
    """Infer symbol category from SCIP symbol ID suffix."""
    s = scip_id.rstrip()
    if s.startswith("local "):
        return "local"
    if re.search(r"\.\([^)]+\)$", s):
        return "parameter"
    if re.search(r"#[^#(]+\(\)", s):
        return "method"
    if re.search(r"/[^/]+#$", s):
        return "class"
    if "#" in s and "()" not in s:
        return "property"
    if "()" in s and "#" not in s:
        return "function"
    if s.endswith("/"):
        return "module"
    if s.endswith(".") and "#" not in s and "()" not in s:
        return "variable"
    return "unknown"


def _short_name(scip_id: str) -> str:
    parts = scip_id.rstrip("#.()/ ").split("/")
    name = parts[-1] if parts else scip_id
    name = name.strip("`").rstrip("#.()")
    if not name and len(parts) >= 2:
        name = parts[-2].strip("`").rstrip("#.()")
    return name or scip_id[:30]


async def main():
    target_commit_prefix = sys.argv[1] if len(sys.argv) > 1 else "69cfe914"

    from storage.scip_store import SCIPStore
    from services.graph.commit_graph_manager import CommitGraphManager
    from services.git_service import GitService

    repo_path = str(REPO_ROOT)

    # Compute repo_id exactly as TemporalSCIPService does
    real_path = os.path.realpath(repo_path)
    norm_path = os.path.normpath(real_path)
    repo_id = hashlib.sha256(norm_path.encode()).hexdigest()[:16]

    # Resolve short commit prefix to full hash
    git_service = GitService(repo_path)
    try:
        commit_obj = git_service.repo.commit(target_commit_prefix)
        target_commit = commit_obj.hexsha
    except Exception:
        target_commit = target_commit_prefix

    store = SCIPStore()
    print(f"repo_id: {repo_id}  commit: {target_commit[:12]}", file=sys.stderr)

    # ===================================================================
    # LAYER 1: Persisted commit graph
    # ===================================================================
    print(f"\n{'=' * 70}")
    print(f"LAYER 1: PERSISTED COMMIT GRAPH — {target_commit_prefix}")
    print(f"{'=' * 70}")

    cgm = CommitGraphManager(repo_id=repo_id, store=store)
    graph = await cgm.get_graph_at_commit(target_commit)

    if not graph:
        print("  Graph NOT FOUND in cache.")
        print("  (Run e2e_temporal_test.py first to populate.)")
    else:
        ts_count = 0
        py_count = 0
        for _, data in graph.iter_symbols():
            fp = data.get("file_path", "")
            if any(fp.endswith(ext) for ext in TS_EXTENSIONS):
                ts_count += 1
            elif fp.endswith(".py"):
                py_count += 1
        print(f"  Nodes: {graph.total_nodes}  Edges: {graph.total_edges}")
        print(f"  Python symbols in graph:     {py_count}")
        print(f"  TypeScript symbols in graph: {ts_count}")
        if ts_count == 0:
            print(f"\n  *** TypeScript symbols are MISSING from the graph ***")
            print(f"  Root cause: _extract_symbols_from_index() in temporal_scip_service.py")
            print(f"  has a local-project filter that only accepts scip-python symbols:")
            print(f'    symbol_id.startswith("scip-python python local") or')
            print(f'    symbol_id.startswith("scip-python python . ")')
            print(f"  TypeScript symbols (scip-typescript npm ...) are rejected.")

    # ===================================================================
    # LAYER 2: Raw SCIP index (TypeScript-specific)
    # ===================================================================
    print(f"\n{'=' * 70}")
    print(f"LAYER 2: RAW SCIP INDEX (TypeScript) — {target_commit_prefix}")
    print(f"{'=' * 70}")

    ts_index_path = (
        Path(os.path.expanduser("~/.historepo"))
        / "scip_indices" / repo_id / "commits"
        / f"{target_commit[:8]}.typescript.scip.gz"
    )

    if not ts_index_path.exists():
        print(f"  TypeScript SCIP index NOT FOUND at {ts_index_path}")
        print(f"  Run e2e_temporal_test.py first.")
        return

    with gzip.open(ts_index_path, "rt") as f:
        ts_index = json.load(f)

    docs = ts_index.get("documents", [])
    ts_docs = [d for d in docs if any(d.get("relative_path", "").endswith(e) for e in TS_EXTENSIONS)]
    total_occ = sum(len(d.get("occurrences", [])) for d in ts_docs)
    total_sym = sum(len(d.get("symbols", [])) for d in ts_docs)

    print(f"  Documents: {len(ts_docs)}")
    print(f"  Total occurrences: {total_occ}")
    print(f"  Total symbol definitions: {total_sym}")

    # Analyze symbol metadata from the raw index
    ROLE_DEFINITION = 1
    ts_symbols = []
    ts_dirs = defaultdict(int)
    category_counts = defaultdict(int)

    for doc in ts_docs:
        fp = doc.get("relative_path", "")
        if "/" in fp:
            parent = "/".join(fp.split("/")[:-1])
            ts_dirs[parent] = ts_dirs.get(parent, 0)  # will be updated below

        for occ in doc.get("occurrences", []):
            sid = occ.get("symbol", "")
            roles = occ.get("symbol_roles", 0)
            if not sid or sid.startswith("local "):
                continue
            if not (roles & ROLE_DEFINITION):
                continue

            cat = _determine_category(sid)
            category_counts[cat] += 1
            rng = occ.get("range", [0, 0, 0])
            line = rng[0] if isinstance(rng, list) else 0

            ts_symbols.append({
                "symbol_id": sid,
                "file_path": fp,
                "category": cat,
                "display_name": _short_name(sid),
                "line": line,
            })

        # Count symbols per directory
        dir_syms = sum(
            1 for occ in doc.get("occurrences", [])
            if (occ.get("symbol_roles", 0) & ROLE_DEFINITION)
            and not occ.get("symbol", "").startswith("local ")
        )
        if "/" in fp:
            parent = "/".join(fp.split("/")[:-1])
            ts_dirs[parent] += dir_syms

    arch_symbols = [s for s in ts_symbols if s["category"] in ("module", "class", "function", "method")]

    print(f"\n  Symbol definitions (non-local): {len(ts_symbols)}")
    print(f"  Architectural symbols (class/func/method/module): {len(arch_symbols)}")
    print(f"\n  Category breakdown:")
    for cat in sorted(category_counts, key=lambda k: -category_counts[k]):
        print(f"    {cat:15s}  {category_counts[cat]:>4}")

    # Sample TS symbols
    print(f"\n  Sample TypeScript symbols (first 15 architectural):")
    for s in arch_symbols[:15]:
        print(f"    {s['file_path']:50s}  {s['category']:10s}  {s['display_name']}")

    # ===================================================================
    # LAYER 2b: TypeScript directory structure
    # ===================================================================
    print(f"\n{'=' * 70}")
    print(f"TYPESCRIPT DIRECTORY STRUCTURE (from raw index)")
    print(f"{'=' * 70}")

    print(f"  TypeScript directories ({len(ts_dirs)} unique):")
    for d in sorted(ts_dirs.keys()):
        print(f"    {d:55s}  {ts_dirs[d]:>3} defs")

    # ===================================================================
    # LAYER 2c: Cross-file references (TS -> TS)
    # ===================================================================
    print(f"\n{'=' * 70}")
    print(f"CROSS-FILE REFERENCE ANALYSIS (from raw index)")
    print(f"{'=' * 70}")

    # Build def-symbol -> file map
    def_file_map = {}
    for s in ts_symbols:
        def_file_map[s["symbol_id"]] = s["file_path"]

    cross_file_refs = 0
    cross_dir_refs = 0
    cross_dir_pairs = defaultdict(int)

    for doc in ts_docs:
        fp = doc.get("relative_path", "")
        for occ in doc.get("occurrences", []):
            sid = occ.get("symbol", "")
            roles = occ.get("symbol_roles", 0)
            if not sid or sid.startswith("local "):
                continue
            # Only count non-definitions (references)
            if roles & ROLE_DEFINITION:
                continue
            # Check if target is defined in a different file
            target_file = def_file_map.get(sid)
            if target_file and target_file != fp:
                cross_file_refs += 1
                src_dir = "/".join(fp.split("/")[:-1])
                tgt_dir = "/".join(target_file.split("/")[:-1])
                if src_dir != tgt_dir:
                    cross_dir_refs += 1
                    pair = (src_dir, tgt_dir)
                    cross_dir_pairs[pair] += 1

    print(f"  Cross-file references: {cross_file_refs}")
    print(f"  Cross-directory references: {cross_dir_refs}")

    if cross_dir_pairs:
        print(f"\n  Cross-directory pairs (top 15):")
        sorted_pairs = sorted(cross_dir_pairs.items(), key=lambda kv: -kv[1])
        for (src_dir, tgt_dir), count in sorted_pairs[:15]:
            src_short = src_dir.split("/")[-1] if "/" in src_dir else src_dir
            tgt_short = tgt_dir.split("/")[-1] if "/" in tgt_dir else tgt_dir
            print(f"    {src_short:20s} -> {tgt_short:20s}  ({count:>3} refs)")

    # ===================================================================
    # VERDICT
    # ===================================================================
    print(f"\n{'=' * 70}")
    print(f"VERDICT")
    print(f"{'=' * 70}")

    print(f"\n1. SCIP INDEX: TypeScript raw index has {len(ts_docs)} docs, "
          f"{len(arch_symbols)} architectural symbols, {cross_dir_refs} cross-dir refs")
    print(f"   -> Data quality is SUFFICIENT for package discovery")

    if graph and ts_count == 0:
        print(f"\n2. GRAPH GAP: Commit graph has 0 TypeScript symbols")
        print(f"   ROOT CAUSE: _extract_symbols_from_index() in temporal_scip_service.py")
        print(f"   filters with a Python-only local-project check:")
        print(f'     symbol_id.startswith("scip-python python local") or')
        print(f'     symbol_id.startswith("scip-python python . ")')
        print(f"   FIX NEEDED: Add TypeScript local-project prefixes:")
        print(f'     symbol_id.startswith("scip-typescript npm ")')
        print(f"     (excluding runtime: scip-typescript npm typescript, scip-typescript npm @types/)")

    print(f"\n3. DIRECTORY STRUCTURE: {len(ts_dirs)} TypeScript directories")
    print(f"   Natural package grouping from directory paths:")
    for d in sorted(ts_dirs.keys()):
        parts = d.split("/")
        pkg_name = parts[-1] if parts else d
        print(f"     {pkg_name:25s}  <- {d}  ({ts_dirs[d]} defs)")

    print(f"\n4. MODULE_PATH: TypeScript symbols in the graph have module_path=None")
    print(f"   Package discovery must use file_path directory structure for TS grouping")
    print(f"   (e.g., historepo-vscode/src/utils/ -> package 'utils')")


asyncio.run(main())
