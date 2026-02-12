#!/usr/bin/env python3
"""
Dogfood Validation Script for Edge Type Classification Enrichment (Phase 6)

Indexes the Portcullis codebase at HEAD using SCIP, then builds the dependency
graph using the new Tree-sitter enrichment pipeline. Reports:
- Edge type distribution (enriched vs heuristic baseline)
- Telemetry metrics (coverage, cache hit rate, parse time)
- Sample edges for manual spot-checking

Usage:
    PYTHONPATH=src python scripts/dogfood_validation.py
"""

import asyncio
import logging
import os
import sys
import time
from collections import Counter
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPT_DIR / "src"))

# Git repo root is one level above historepo_ai
REPO_ROOT = SCRIPT_DIR.parent

# Set up logging to capture enrichment telemetry
logging.basicConfig(
    level=logging.INFO,
    format="%(name)s %(levelname)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("dogfood")

# Suppress noisy loggers
for noisy in ("urllib3", "posthog", "urllib3.connectionpool"):
    logging.getLogger(noisy).setLevel(logging.CRITICAL)


def _collect_edge_stats(graph):
    """Collect edge type distribution and classification sources from a graph."""
    edge_types = Counter()
    classification_sources = Counter()
    edge_count = 0
    samples_by_type = {}  # edge_type -> list of sample dicts

    for source_id, target_id, edge_data in graph.iter_dependencies():
        dep_type = edge_data.get("dependency_type", "unknown")
        cls_source = edge_data.get("classification_source", "unknown")
        edge_types[dep_type] += 1
        classification_sources[cls_source] += 1
        edge_count += 1

        # Collect up to 3 samples per edge type
        if dep_type not in samples_by_type:
            samples_by_type[dep_type] = []
        if len(samples_by_type[dep_type]) < 3:
            samples_by_type[dep_type].append({
                "source": source_id,
                "target": target_id,
                "file": edge_data.get("source_file", ""),
                "line": edge_data.get("source_line", 0),
                "column": edge_data.get("source_column", 0),
                "classified_by": cls_source,
            })

    return edge_types, classification_sources, edge_count, samples_by_type


async def run_validation():
    repo_path = str(REPO_ROOT)

    # ── Step 1: Initialize services and index HEAD ────────────────────────
    logger.info("=" * 70)
    logger.info("DOGFOOD VALIDATION: Edge Type Classification Enrichment")
    logger.info("=" * 70)

    from services.git_service import GitService
    from services.scip_service import SCIPService
    from storage.scip_store import SCIPStore

    git_service = GitService(repo_path)
    store = SCIPStore()
    scip_service = SCIPService(git_service, store)

    head_commit = git_service.repo.head.commit.hexsha
    logger.info(f"Repository: {repo_path}")
    logger.info(f"HEAD commit: {head_commit[:8]}")

    # Detect languages
    available_langs = scip_service.get_available_languages()
    detected_langs = scip_service.detect_project_languages()
    project_langs = [lang for lang in detected_langs.keys() if lang in available_langs]
    logger.info(f"Project languages: {project_langs}")
    logger.info(f"Available indexers: {available_langs}")

    # Index HEAD
    logger.info("Indexing HEAD commit with SCIP...")
    start_time = time.time()
    results = await scip_service.index_current_commit(languages=project_langs or ["python"])
    index_time = time.time() - start_time
    logger.info(f"SCIP indexing completed in {index_time:.1f}s")

    # Merge all language results into one index
    merged_index = {"documents": [], "metadata": {"commit_hash": head_commit}}
    for lang, data in results.items():
        if isinstance(data, dict) and data.get("documents"):
            merged_index["documents"].extend(data["documents"])
            doc_count = len(data["documents"])
            sym_count = sum(len(d.get("symbols", [])) for d in data["documents"])
            logger.info(f"  {lang}: {doc_count} docs, {sym_count} symbols")

    total_docs = len(merged_index["documents"])
    total_syms = sum(len(d.get("symbols", [])) for d in merged_index["documents"])
    total_occs = sum(len(d.get("occurrences", [])) for d in merged_index["documents"])
    logger.info(f"Merged index: {total_docs} docs, {total_syms} symbols, {total_occs} occurrences")

    if total_docs == 0:
        logger.error("No documents indexed! Cannot proceed with validation.")
        return

    # ── Step 2: Build BASELINE graph (heuristic only) ─────────────────────
    logger.info("")
    logger.info("=" * 70)
    logger.info("STEP 2: Building BASELINE graph (heuristic edge classification)")
    logger.info("=" * 70)

    from services.temporal.dependency_tracker import DependencyTracker

    tracker = DependencyTracker(git_service, scip_service)

    # Temporarily bypass Tree-sitter to get heuristic-only baseline:
    # We do this by passing a bogus source_root that won't match any files
    baseline_start = time.time()
    baseline_graph = tracker._build_graph_from_index(
        merged_index, head_commit, source_root="/nonexistent_path_for_baseline"
    )
    baseline_time = time.time() - baseline_start

    baseline_edge_types, _, baseline_edge_count, _ = _collect_edge_stats(baseline_graph)

    logger.info(f"Baseline graph built in {baseline_time:.1f}s")
    logger.info(f"Baseline nodes: {baseline_graph.total_nodes}")
    logger.info(f"Baseline edges: {baseline_edge_count}")
    logger.info("Baseline edge distribution:")
    for edge_type, count in baseline_edge_types.most_common():
        logger.info(f"  {edge_type}: {count}")

    # ── Step 3: Build ENRICHED graph (Tree-sitter classification) ────────
    logger.info("")
    logger.info("=" * 70)
    logger.info("STEP 3: Building ENRICHED graph (Tree-sitter edge classification)")
    logger.info("=" * 70)

    # Clear the tracker's cache to force rebuild
    tracker._graphs.clear()
    # Also reset the name resolver so it doesn't carry stale state
    tracker._name_resolver = None

    enriched_start = time.time()
    enriched_graph = tracker._build_graph_from_index(
        merged_index, head_commit, source_root=repo_path
    )
    enriched_time = time.time() - enriched_start

    enriched_edge_types, classification_sources, enriched_edge_count, samples_by_type = \
        _collect_edge_stats(enriched_graph)

    logger.info(f"Enriched graph built in {enriched_time:.1f}s")
    logger.info(f"Enriched nodes: {enriched_graph.total_nodes}")
    logger.info(f"Enriched edges: {enriched_edge_count}")
    logger.info("Enriched edge distribution:")
    for edge_type, count in enriched_edge_types.most_common():
        logger.info(f"  {edge_type}: {count}")

    logger.info(f"Classification sources: {dict(classification_sources)}")

    # ── Step 4: Compare distributions ────────────────────────────────────
    logger.info("")
    logger.info("=" * 70)
    logger.info("STEP 4: Distribution Comparison")
    logger.info("=" * 70)

    logger.info(f"{'Edge Type':<20} {'Baseline':>10} {'Enriched':>10} {'Delta':>10}")
    logger.info("-" * 50)
    all_types = sorted(set(list(baseline_edge_types.keys()) + list(enriched_edge_types.keys())))
    for edge_type in all_types:
        b = baseline_edge_types.get(edge_type, 0)
        e = enriched_edge_types.get(edge_type, 0)
        delta = e - b
        delta_str = f"+{delta}" if delta > 0 else str(delta)
        logger.info(f"  {edge_type:<20} {b:>8} {e:>8} {delta_str:>8}")
    logger.info("-" * 50)
    logger.info(f"  {'TOTAL':<20} {baseline_edge_count:>8} {enriched_edge_count:>8}")

    # Check edge count invariant
    if baseline_edge_count == enriched_edge_count:
        logger.info("EDGE COUNT INVARIANT: PASS (totals match)")
    else:
        logger.warning(
            f"EDGE COUNT INVARIANT: MISMATCH (baseline={baseline_edge_count}, "
            f"enriched={enriched_edge_count})"
        )

    # Check new edge types appeared
    new_types = set(enriched_edge_types.keys()) - set(baseline_edge_types.keys())
    if new_types:
        logger.info(f"NEW EDGE TYPES: {new_types}")
    else:
        logger.info("NEW EDGE TYPES: None (enrichment may not have reclassified any edges)")

    # ── Step 5: Spot-check sample edges ──────────────────────────────────
    logger.info("")
    logger.info("=" * 70)
    logger.info("STEP 5: Spot-Check Sample Edges")
    logger.info("=" * 70)

    for edge_type, samples in sorted(samples_by_type.items()):
        logger.info(f"\n  [{edge_type.upper()}]")
        for sample in samples:
            # Extract short display names from SCIP symbol IDs
            src_short = sample['source'].split('/')[-1].rstrip('#.()') or sample['source']
            tgt_short = sample['target'].split('/')[-1].rstrip('#.()') or sample['target']
            logger.info(f"    {src_short} -> {tgt_short}")
            logger.info(f"    File: {sample['file']}:{sample['line']}:{sample['column']}")
            logger.info(f"    Classified by: {sample['classified_by']}")

    # ── Step 6: Summary ──────────────────────────────────────────────────
    logger.info("")
    logger.info("=" * 70)
    logger.info("SUMMARY")
    logger.info("=" * 70)

    ts_count = classification_sources.get("tree_sitter", 0)
    heuristic_count = classification_sources.get("heuristic", 0)
    coverage = (ts_count / enriched_edge_count * 100) if enriched_edge_count > 0 else 0

    logger.info(f"Commit: {head_commit[:8]}")
    logger.info(f"Documents indexed: {total_docs}")
    logger.info(f"Symbols indexed: {total_syms}")
    logger.info(f"Total edges: {enriched_edge_count}")
    logger.info(f"Tree-sitter classified: {ts_count} ({coverage:.1f}%)")
    logger.info(f"Heuristic fallback: {heuristic_count}")
    logger.info(f"New edge types: {new_types or 'none'}")
    logger.info(f"Index time: {index_time:.1f}s")
    logger.info(f"Baseline graph time: {baseline_time:.1f}s")
    logger.info(f"Enriched graph time: {enriched_time:.1f}s")

    # Print results as structured output
    print("\n" + "=" * 70)
    print("DOGFOOD VALIDATION RESULTS")
    print("=" * 70)
    print(f"Commit:              {head_commit[:8]}")
    print(f"Documents:           {total_docs}")
    print(f"Symbols:             {total_syms}")
    print(f"Total edges:         {enriched_edge_count}")
    print(f"Tree-sitter:         {ts_count} ({coverage:.1f}%)")
    print(f"Heuristic fallback:  {heuristic_count}")
    print(f"Edge count match:    {'YES' if baseline_edge_count == enriched_edge_count else 'NO'}")
    print(f"New edge types:      {sorted(new_types) if new_types else 'none'}")
    print()
    print("Edge Distribution:")
    print(f"{'Type':<20} {'Baseline':>10} {'Enriched':>10}")
    print("-" * 40)
    for edge_type in all_types:
        b = baseline_edge_types.get(edge_type, 0)
        e = enriched_edge_types.get(edge_type, 0)
        print(f"{edge_type:<20} {b:>10} {e:>10}")
    print("-" * 40)
    print(f"{'TOTAL':<20} {baseline_edge_count:>10} {enriched_edge_count:>10}")


if __name__ == "__main__":
    asyncio.run(run_validation())
