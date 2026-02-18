"""
Deep history snapshot pipeline orchestrator.

Ties together: commit sampling -> worktree indexing -> graph building ->
metrics extraction -> persistence. This is the main entry point for
--deep-history mode.

Uses existing infrastructure:
- WorktreeManager: async worktree lifecycle with semaphore concurrency
- WorktreeIndexer: parallel SCIP indexing with batching, incremental mode
- DependencyTracker: enriched graph construction with emit_structural_edges
- SCIPStore: gzip JSON persistence

NEW in this file:
- DeepHistoryConfig: top-level configuration
- run_snapshot_pipeline(): the orchestrator
- auto_detect_projects(): project auto-discovery
- print_snapshot_summary(): human-readable output
"""
import asyncio
import gc
import os
import subprocess
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

from .sampler import CommitInfo, SamplingConfig, sample_commits
from .snapshot import (
    GraphSnapshot,
    ProjectConfig,
    SnapshotMetrics,
    EdgeProvenance,
    compute_edge_provenance,
    extract_metrics,
    get_snapshot_cache_dir,
    save_snapshot_metrics,
    load_snapshot_metrics,
    save_graph_atomic,
)


# ================================================================
# Configuration
# ================================================================

@dataclass
class DeepHistoryConfig:
    """Top-level configuration for deep history analysis."""
    sampling: SamplingConfig = field(default_factory=SamplingConfig)
    projects: List[ProjectConfig] = field(default_factory=list)
    cache_dir: str = ""  # defaults to .historepo/deep_history/
    parallel_worktrees: int = 4
    skip_cached: bool = True
    dry_run: bool = False
    last_n_commits: Optional[int] = None  # Only consider the last N commits
    hotspot_top_n: int = 100  # Symbols tracked in hotspot/velocity analysis


# ================================================================
# Pipeline Orchestrator
# ================================================================

async def run_snapshot_pipeline(
    repo_path: str,
    config: DeepHistoryConfig,
) -> List[GraphSnapshot]:
    """
    Phase 1 of deep history: build graph snapshots at sampled commits.

    Pipeline:
    1. Enumerate all commits (git log --format)
    2. Sample commits via sampler.py
    3. Check cache -- skip commits with existing persisted snapshots
    4. For each uncached commit:
       a. Create worktree at commit
       b. Run SCIP indexer(s)
       c. Build graph with emit_structural_edges=True
       d. Extract and store SnapshotMetrics
       e. Persist graph to disk
       f. Destroy worktree
    5. Load metrics for all snapshots (cached + newly built)
    6. Compute edge provenance across all snapshots
    7. Return snapshots in chronological order
    """
    repo_path = os.path.abspath(repo_path)
    cache_dir = get_snapshot_cache_dir(repo_path, config.cache_dir)

    print(f"\n{'=' * 70}", file=sys.stderr)
    print(f"  DEEP HISTORY: Temporal Snapshot Pipeline", file=sys.stderr)
    print(f"  Repository: {repo_path}", file=sys.stderr)
    print(f"  Cache: {cache_dir}", file=sys.stderr)
    print(f"{'=' * 70}\n", file=sys.stderr)

    # Auto-detect projects if not specified
    if not config.projects:
        config.projects = auto_detect_projects(repo_path)

    if not config.projects:
        print("[DeepHistory] No projects detected. Treating repo root as Python project.",
              file=sys.stderr)
        config.projects = [ProjectConfig(
            name=os.path.basename(repo_path),
            path=".",
            language="python",
            indexer="scip-python",
        )]

    print(f"[DeepHistory] Projects:", file=sys.stderr)
    for p in config.projects:
        print(f"  - {p.name} ({p.language}, {p.indexer})", file=sys.stderr)

    # Step 1: Enumerate all commits
    print(f"\n[DeepHistory] Enumerating commit history...", file=sys.stderr)
    all_commits = _enumerate_commits(repo_path)
    print(f"[DeepHistory] Found {len(all_commits)} commits", file=sys.stderr)

    if not all_commits:
        print("[DeepHistory] No commits found.", file=sys.stderr)
        return []

    # Truncate to last N commits if requested (keeps most recent history)
    if config.last_n_commits and config.last_n_commits < len(all_commits):
        all_commits = all_commits[-config.last_n_commits:]
        print(f"[DeepHistory] Truncated to last {config.last_n_commits} commits "
              f"({all_commits[0].timestamp:%Y-%m-%d} to {all_commits[-1].timestamp:%Y-%m-%d})",
              file=sys.stderr)

    # Step 2: Sample commits
    sampled = sample_commits(all_commits, config.sampling)
    print(f"[DeepHistory] Sampled {len(sampled)} commits "
          f"(max_snapshots={config.sampling.max_snapshots}, "
          f"min_interval={config.sampling.min_interval_days}d, "
          f"recency_bias={config.sampling.recency_bias})",
          file=sys.stderr)

    # Record pinned endpoints — these are the commits the sampler
    # guarantees at the window boundaries (oldest and HEAD).
    pinned_start_hash = sampled[0].hash if sampled else None
    pinned_head_hash = sampled[-1].hash if sampled else None

    # Step 3: Check cache
    cached_count = 0
    uncached_commits = []
    cached_snapshots = []

    for commit in sampled:
        if config.skip_cached:
            existing = load_snapshot_metrics(cache_dir, commit.hash)
            if existing and existing.metrics:
                cached_count += 1
                cached_snapshots.append(existing)
                continue
        uncached_commits.append(commit)

    print(f"[DeepHistory] Cache status: {cached_count} cached, "
          f"{len(uncached_commits)} to build", file=sys.stderr)

    # Dry-run mode: report plan and exit
    if config.dry_run:
        print(f"\n[DeepHistory] Dry run: {len(sampled)} commits sampled, "
              f"{len(uncached_commits)} uncached, {cached_count} cached",
              file=sys.stderr)
        for i, c in enumerate(sampled):
            cached_str = " [cached]" if c.hash not in {uc.hash for uc in uncached_commits} else ""
            tag_str = f" (tag: {c.tag_name})" if c.is_tagged else ""
            print(f"  {i + 1:3d}. {c.hash[:8]} {c.timestamp:%Y-%m-%d} "
                  f"+{c.files_changed} files{tag_str}{cached_str}", file=sys.stderr)
        return cached_snapshots

    # Step 4: Build uncached snapshots
    new_snapshots = []
    failures = []
    durations = []
    total = len(uncached_commits)
    snapshot_idx = cached_count  # Global index across cached + new

    for i, commit in enumerate(uncached_commits):
        snapshot_idx += 1
        start = time.time()

        try:
            snapshot = await _build_single_snapshot(
                repo_path=repo_path,
                commit=commit,
                projects=config.projects,
                cache_dir=cache_dir,
                parallel_worktrees=config.parallel_worktrees,
            )

            elapsed = time.time() - start
            snapshot.build_duration_seconds = elapsed
            durations.append(elapsed)

            # D1: Persist metrics
            save_snapshot_metrics(cache_dir, commit.hash, snapshot)

            # D1: Release graph from memory
            snapshot.graph_dict = None
            gc.collect()

            new_snapshots.append(snapshot)

            # D2: Rolling-average ETA
            avg = sum(durations) / len(durations)
            remaining = avg * (total - i - 1)
            m = snapshot.metrics
            print(f"[DeepHistory] Snapshot {snapshot_idx}/{len(sampled)}: "
                  f"{commit.hash[:8]} ({commit.timestamp:%Y-%m-%d}) — "
                  f"{m.total_nodes if m else '?'} nodes, "
                  f"{m.total_edges if m else '?'} edges "
                  f"[{elapsed:.1f}s] ETA: {remaining / 60:.0f}m {remaining % 60:.0f}s",
                  file=sys.stderr)

        except Exception as e:
            elapsed = time.time() - start
            durations.append(elapsed)

            # D3: Per-failure reason logging
            failure_reason = str(e)
            failures.append({
                "commit": commit.hash,
                "reason": failure_reason,
                "timestamp": commit.timestamp.isoformat(),
            })

            failed_snap = GraphSnapshot(
                commit_hash=commit.hash,
                timestamp=commit.timestamp,
                failed=True,
                failure_reason=failure_reason,
                build_duration_seconds=elapsed,
            )
            new_snapshots.append(failed_snap)

            print(f"[DeepHistory] Snapshot {snapshot_idx}/{len(sampled)}: "
                  f"{commit.hash[:8]} FAILED — {failure_reason} [skipped]",
                  file=sys.stderr)

            # Endpoint failure handling: HEAD failure is fatal because
            # all analyses need the current state as a reference point.
            # Start-of-window failure is a warning — the window shifts
            # forward to the next valid snapshot, which changes the
            # effective analysis range but doesn't invalidate results.
            if commit.hash == pinned_head_hash:
                raise RuntimeError(
                    f"Analysis failed: Unable to build graph for HEAD commit "
                    f"({commit.hash[:8]}). Cannot proceed with analysis."
                ) from e
            if commit.hash == pinned_start_hash:
                print(f"[DeepHistory] WARNING: Start of analysis window "
                      f"({commit.hash[:8]}) failed to build. Window will "
                      f"shift forward to next valid snapshot.",
                      file=sys.stderr)

    # Step 5: Combine cached + new snapshots
    all_snapshots = cached_snapshots + new_snapshots
    all_snapshots.sort(key=lambda s: s.timestamp or datetime.min)

    # Log effective analysis window after filtering failures.
    valid_snapshots = [s for s in all_snapshots if not s.failed and s.metrics]
    if valid_snapshots:
        print(f"[DeepHistory] Effective analysis window: "
              f"{valid_snapshots[0].commit_hash[:8]} -> "
              f"{valid_snapshots[-1].commit_hash[:8]}",
              file=sys.stderr)

    # Step 6: Build typed_edge_matrix on snapshots for provenance
    for snap in all_snapshots:
        if snap.metrics and not snap.typed_edge_matrix:
            # Convert metrics' list-form matrix to dict-form for provenance
            for entry in snap.metrics.typed_edge_matrix:
                src, tgt, etype, count = entry
                snap.typed_edge_matrix[(src, tgt, etype)] = count

    # Step 7: Compute edge provenance
    provenance = compute_edge_provenance(all_snapshots)

    # Final report
    success_count = sum(1 for s in all_snapshots if not s.failed)
    fail_count = sum(1 for s in all_snapshots if s.failed)
    total_built = len(new_snapshots) - len(failures)

    print(f"\n{'=' * 70}", file=sys.stderr)
    print(f"  DEEP HISTORY COMPLETE", file=sys.stderr)
    print(f"  Built {total_built}/{total} new snapshots "
          f"({cached_count} cached, {len(failures)} failed)", file=sys.stderr)
    print(f"  Total snapshots: {success_count} successful, {fail_count} failed", file=sys.stderr)
    print(f"  Edge provenance: {len(provenance)} cross-package typed edges tracked", file=sys.stderr)

    if failures:
        print(f"\n  Failures:", file=sys.stderr)
        for f in failures:
            print(f"    {f['commit'][:8]} ({f['timestamp'][:10]}): {f['reason']}", file=sys.stderr)

    # Summary of provenance gaps (structural reverts)
    gaps_found = sum(1 for p in provenance.values() if p.gaps)
    if gaps_found:
        print(f"  Structural revert candidates: {gaps_found} edges with gaps", file=sys.stderr)

    print(f"{'=' * 70}\n", file=sys.stderr)

    return all_snapshots


# ================================================================
# Single Snapshot Builder
# ================================================================

async def _build_single_snapshot(
    repo_path: str,
    commit: CommitInfo,
    projects: List[ProjectConfig],
    cache_dir: Path,
    parallel_worktrees: int = 4,
) -> GraphSnapshot:
    """
    Build a complete graph snapshot at a specific commit.

    Pipeline:
    1. Create worktree at commit
    2. Run SCIP indexer(s) on the worktree
    3. Build graph via DependencyTracker with emit_structural_edges=True
    4. Extract SnapshotMetrics
    5. Persist graph atomically
    6. Return GraphSnapshot (graph_dict is NOT kept in memory)
    """
    from services.temporal.worktree_manager import WorktreeManager

    wt_manager = WorktreeManager(
        repo_path=repo_path,
        max_worktrees=1,  # One worktree per snapshot
    )

    try:
        async with wt_manager.checkout(commit.hash) as worktree_path:
            # Index all projects in this worktree
            merged_index = await _index_worktree_projects(
                worktree_path, projects, commit.hash, repo_path
            )

            if not merged_index or not merged_index.get("documents"):
                raise RuntimeError("No documents indexed — all projects empty or failed")

            # Build graph with structural edges
            graph = _build_enriched_graph(
                merged_index, commit.hash, worktree_path
            )

            # Extract metrics
            metrics = extract_metrics(graph, source_root=worktree_path)

            # Persist graph atomically (D4)
            graph_dict = graph.to_dict()
            graph_path = cache_dir / "graphs" / f"{commit.hash[:12]}.graph.json.gz"
            save_graph_atomic(graph_path, graph_dict)

            # Build snapshot
            snapshot = GraphSnapshot(
                commit_hash=commit.hash,
                timestamp=commit.timestamp,
                metrics=metrics,
                structural_edges_enabled=True,
            )

            # Build typed_edge_matrix from metrics for provenance
            for entry in metrics.typed_edge_matrix:
                src, tgt, etype, count = entry
                snapshot.typed_edge_matrix[(src, tgt, etype)] = count

            # D1: Release graph memory
            del graph_dict
            del graph

            return snapshot

    finally:
        # Cleanup worktrees
        try:
            await wt_manager.force_cleanup_all()
        except Exception:
            pass


async def _index_worktree_projects(
    worktree_path: str,
    projects: List[ProjectConfig],
    commit_hash: str,
    repo_path: str,
) -> Dict[str, Any]:
    """
    Index all configured projects in a worktree.

    Returns a merged index dict with all documents prefixed by project name.
    Follows the same pattern as _dogfood_full_repo.py.
    """
    all_documents = []

    for project in projects:
        project_path = os.path.join(worktree_path, project.path) if project.path != "." else worktree_path
        if not os.path.isdir(project_path):
            continue

        try:
            index = await _run_scip_indexer(
                project_path, project.language, project.indexer
            )

            if not index or not getattr(index, "documents", None):
                continue

            # Convert Index object to dict
            index_dict = _index_to_dict(index)

            # Normalize Python symbol prefixes
            if project.language == "python":
                _detect_and_normalize_python_prefix(index_dict)

            # Prefix document paths with project name
            if project.path != ".":
                _prefix_document_paths(index_dict, project.name)

            all_documents.extend(index_dict.get("documents", []))

        except Exception as e:
            print(f"[DeepHistory] {project.name} indexing failed at {commit_hash[:8]}: {e}",
                  file=sys.stderr)
            continue

    if not all_documents:
        return {}

    return {
        "documents": all_documents,
        "external_symbols": [],
        "commit_hash": commit_hash,
    }


async def _run_scip_indexer(
    project_path: str,
    language: str,
    indexer: str,
) -> Any:
    """Run the appropriate SCIP indexer for a project."""
    if language == "python":
        from services.scip.python_scip_extractor import PythonSCIPExtractor
        extractor = PythonSCIPExtractor(project_path)
        return await extractor.index_repository()
    elif language == "typescript":
        from services.scip.typescript_scip_extractor import TypeScriptSCIPExtractorWithFallback
        extractor = TypeScriptSCIPExtractorWithFallback(project_path)
        return await extractor.index_repository()
    else:
        raise ValueError(f"Unsupported language: {language}")


def _build_enriched_graph(
    merged_index: Dict[str, Any],
    commit_hash: str,
    source_root: str,
):
    """
    Build a graph with structural edges (CONTAINS + OVERRIDES)
    using DependencyTracker.

    Follows the same pattern as _dogfood_full_repo.py Phase 3.
    """
    from services.git_service import GitService
    from services.temporal.dependency_tracker import DependencyTracker

    git_service = GitService(source_root)

    class _StubSCIP:
        pass

    tracker = DependencyTracker(
        git_service=git_service,
        scip_service=_StubSCIP(),
        emit_structural_edges=True,
    )

    graph = tracker._build_graph_from_index(
        merged_index, commit_hash, source_root=source_root
    )
    return graph


# ================================================================
# Index Utilities (from _dogfood_full_repo.py)
# ================================================================

def _index_to_dict(index) -> dict:
    """Convert an Index object to a dictionary."""
    if isinstance(index, dict):
        return index

    documents = []
    for doc in getattr(index, "documents", []):
        doc_dict = {
            "relative_path": getattr(doc, "relative_path", ""),
            "language": doc.language.value if hasattr(doc.language, "value") else str(getattr(doc, "language", "")),
            "occurrences": [],
            "symbols": [],
        }
        for occ in getattr(doc, "occurrences", []):
            occ_dict = {
                "symbol": getattr(occ, "symbol", ""),
                "symbol_roles": int(occ.symbol_roles) if hasattr(occ, "symbol_roles") else 0,
                "range": [],
            }
            if hasattr(occ, "range") and occ.range:
                if hasattr(occ.range, "to_scip_range"):
                    occ_dict["range"] = occ.range.to_scip_range()
                elif hasattr(occ.range, "start") and hasattr(occ.range, "end"):
                    occ_dict["range"] = [
                        occ.range.start.line, occ.range.start.character,
                        occ.range.end.line, occ.range.end.character,
                    ]
            if hasattr(occ, "enclosing_range") and occ.enclosing_range:
                if hasattr(occ.enclosing_range, "to_scip_range"):
                    occ_dict["enclosing_range"] = occ.enclosing_range.to_scip_range()
            doc_dict["occurrences"].append(occ_dict)

        for sym in getattr(doc, "symbols", []):
            sym_dict = {
                "symbol": getattr(sym, "symbol", ""),
                "display_name": getattr(sym, "display_name", ""),
                "documentation": list(getattr(sym, "documentation", [])),
                "signature_documentation": getattr(sym, "signature_documentation", ""),
                "enclosing_symbol": getattr(sym, "enclosing_symbol", ""),
            }
            doc_dict["symbols"].append(sym_dict)

        documents.append(doc_dict)

    return {
        "documents": documents,
        "external_symbols": [],
        "commit_hash": getattr(index, "commit_hash", ""),
    }


def _detect_and_normalize_python_prefix(index_dict: dict) -> None:
    """Rewrite non-dot Python project prefixes so _is_local_project_symbol accepts them."""
    project_prefix = None
    for doc in index_dict.get("documents", []):
        for occ in doc.get("occurrences", []):
            sym = occ.get("symbol", "")
            if sym.startswith("scip-python python ") and not sym.startswith("scip-python python . "):
                parts = sym.split(" ", 4)
                if len(parts) >= 5:
                    project_prefix = f"scip-python python {parts[2]} {parts[3]} "
                    break
        if project_prefix:
            break

    if not project_prefix:
        return

    canonical = f"scip-python python . {project_prefix.split(' ')[3]} "

    count = 0
    for doc in index_dict.get("documents", []):
        for occ in doc.get("occurrences", []):
            if occ.get("symbol", "").startswith(project_prefix):
                occ["symbol"] = occ["symbol"].replace(project_prefix, canonical, 1)
                count += 1
        for sym in doc.get("symbols", []):
            if sym.get("symbol", "").startswith(project_prefix):
                sym["symbol"] = sym["symbol"].replace(project_prefix, canonical, 1)
                count += 1
            if sym.get("enclosing_symbol", "").startswith(project_prefix):
                sym["enclosing_symbol"] = sym["enclosing_symbol"].replace(project_prefix, canonical, 1)
                count += 1


def _prefix_document_paths(index_dict: dict, prefix: str) -> None:
    """Prefix all document relative_path values with a subdirectory name."""
    for doc in index_dict.get("documents", []):
        old_path = doc.get("relative_path", "")
        if old_path and not old_path.startswith(prefix + "/"):
            doc["relative_path"] = f"{prefix}/{old_path}"


# ================================================================
# Commit Enumeration
# ================================================================

def _enumerate_commits(repo_path: str) -> List[CommitInfo]:
    """
    Enumerate all commits in the repository with metadata.

    Uses git log with a format that provides everything the sampler needs.
    Must be fast (<1s for 10K commits).
    """
    try:
        # Get all tags mapped to commits
        tag_map = _get_tag_map(repo_path)

        # git log with commit metadata
        result = subprocess.run(
            [
                "git", "log", "--format=%H|%aI|%an|%s|%p",
                "--all", "--topo-order",
            ],
            capture_output=True, text=True, cwd=repo_path, timeout=30,
        )

        if result.returncode != 0:
            print(f"[DeepHistory] git log failed: {result.stderr.strip()}", file=sys.stderr)
            return []

        commits = []
        hashes = set()

        for line in result.stdout.strip().split("\n"):
            if not line.strip():
                continue
            parts = line.split("|", 4)
            if len(parts) < 5:
                continue

            hash_val, timestamp_str, author, message, parents = parts

            if hash_val in hashes:
                continue
            hashes.add(hash_val)

            try:
                ts = datetime.fromisoformat(timestamp_str)
            except ValueError:
                continue

            is_merge = " " in parents.strip()  # Multiple parents = merge
            is_tagged = hash_val in tag_map
            tag_name = tag_map.get(hash_val)

            commits.append(CommitInfo(
                hash=hash_val,
                timestamp=ts,
                author=author,
                message=message,
                files_changed=0,  # Populated below for sampled commits
                is_tagged=is_tagged,
                is_merge=is_merge,
                tag_name=tag_name,
            ))

        # Reverse to chronological order (oldest first)
        commits.reverse()

        # Populate files_changed using git diff --stat (fast batch approach)
        _populate_files_changed(repo_path, commits)

        return commits

    except subprocess.TimeoutExpired:
        print("[DeepHistory] git log timed out", file=sys.stderr)
        return []
    except Exception as e:
        print(f"[DeepHistory] Error enumerating commits: {e}", file=sys.stderr)
        return []


def _get_tag_map(repo_path: str) -> Dict[str, str]:
    """Get mapping of commit hash -> tag name."""
    try:
        result = subprocess.run(
            ["git", "tag", "--list", "--format=%(objectname) %(refname:short)"],
            capture_output=True, text=True, cwd=repo_path, timeout=10,
        )
        tag_map = {}
        if result.returncode == 0:
            for line in result.stdout.strip().split("\n"):
                if " " in line:
                    hash_val, tag = line.split(" ", 1)
                    # Dereference tag to commit
                    deref = subprocess.run(
                        ["git", "rev-parse", f"{tag}^{{commit}}"],
                        capture_output=True, text=True, cwd=repo_path, timeout=5,
                    )
                    if deref.returncode == 0:
                        tag_map[deref.stdout.strip()] = tag
                    else:
                        tag_map[hash_val] = tag
        return tag_map
    except Exception:
        return {}


def _populate_files_changed(repo_path: str, commits: List[CommitInfo]) -> None:
    """
    Populate files_changed for each commit using git diff --stat.
    Uses numstat for batch efficiency.
    """
    for commit in commits:
        try:
            result = subprocess.run(
                ["git", "diff", "--shortstat", f"{commit.hash}^", commit.hash],
                capture_output=True, text=True, cwd=repo_path, timeout=5,
            )
            if result.returncode == 0 and result.stdout.strip():
                # Parse "N files changed, ..."
                parts = result.stdout.strip().split(",")
                if parts:
                    num_str = parts[0].strip().split()[0]
                    try:
                        commit.files_changed = int(num_str)
                    except ValueError:
                        commit.files_changed = 1
            else:
                commit.files_changed = 1  # First commit or error
        except Exception:
            commit.files_changed = 1


# ================================================================
# Project Auto-Detection
# ================================================================

def auto_detect_projects(repo_path: str) -> List[ProjectConfig]:
    """
    Auto-detect projects in a repository by scanning for language markers.

    Scans top-level and one directory deep for:
    - pyproject.toml / setup.py / __init__.py -> Python project
    - package.json / tsconfig.json -> TypeScript project

    Limitation (v1): Only scans top-level and one directory deep.
    Deeply nested monorepos may need manual ProjectConfig override.
    """
    projects = []
    seen_paths = set()

    # Scan top-level directory
    _check_directory_for_projects(repo_path, ".", projects, seen_paths)

    # Directories that are documentation sites / auxiliary tooling and
    # should NOT be treated as indexable source projects.  Their
    # tsconfig.json files typically extend external packages (e.g.
    # @tsconfig/docusaurus) that are unavailable in worktrees.
    _SKIP_DIRS = {
        "node_modules", "dist", "build", "__pycache__", "venv", ".venv",
        # Documentation / auxiliary
        "dev-docs", "docs", "website", "docusaurus",
        "storybook", ".storybook",
        # Test / CI tooling
        "e2e", "cypress",
    }

    # Scan one level deep
    try:
        for entry in sorted(os.listdir(repo_path)):
            full_path = os.path.join(repo_path, entry)
            if not os.path.isdir(full_path):
                continue
            if entry.startswith(".") or entry in _SKIP_DIRS:
                continue
            _check_directory_for_projects(repo_path, entry, projects, seen_paths)
    except OSError:
        pass

    return projects


def _check_directory_for_projects(
    repo_root: str,
    rel_path: str,
    projects: List[ProjectConfig],
    seen_paths: set,
) -> None:
    """Check a directory for Python or TypeScript project markers."""
    abs_path = os.path.join(repo_root, rel_path) if rel_path != "." else repo_root
    name = os.path.basename(abs_path) if rel_path != "." else os.path.basename(repo_root)

    if rel_path in seen_paths:
        return

    # Check for Python markers
    py_markers = ["pyproject.toml", "setup.py", "setup.cfg"]
    has_python = any(
        os.path.isfile(os.path.join(abs_path, m)) for m in py_markers
    )
    # Also check for __init__.py in src/
    src_init = os.path.join(abs_path, "src", "__init__.py")
    if not has_python and os.path.isfile(src_init):
        has_python = True

    if has_python:
        seen_paths.add(rel_path)
        projects.append(ProjectConfig(
            name=name,
            path=rel_path,
            language="python",
            indexer="scip-python",
        ))

    # Check for TypeScript markers
    ts_markers = ["tsconfig.json"]
    has_ts = any(
        os.path.isfile(os.path.join(abs_path, m)) for m in ts_markers
    )
    # package.json alone doesn't guarantee TS — check for tsconfig
    if not has_ts:
        pkg_json = os.path.join(abs_path, "package.json")
        if os.path.isfile(pkg_json):
            # Check if there are .ts files
            for root, dirs, files in os.walk(abs_path):
                dirs[:] = [d for d in dirs if d not in {"node_modules", "dist", ".git", "build"}]
                if any(f.endswith((".ts", ".tsx")) for f in files):
                    has_ts = True
                    break

    if has_ts and rel_path not in seen_paths:
        seen_paths.add(rel_path)
        projects.append(ProjectConfig(
            name=name,
            path=rel_path,
            language="typescript",
            indexer="scip-typescript",
        ))


# ================================================================
# Output
# ================================================================

def print_snapshot_summary(snapshots: List[GraphSnapshot]) -> None:
    """Print a human-readable summary of snapshot pipeline results."""
    if not snapshots:
        print("No snapshots built.")
        return

    successful = [s for s in snapshots if not s.failed and s.metrics]
    failed = [s for s in snapshots if s.failed]

    print(f"\n{'=' * 70}")
    print(f"  Deep History Snapshot Summary")
    print(f"  {len(successful)} snapshots built, {len(failed)} failed")
    print(f"{'=' * 70}")

    if successful:
        first = successful[0]
        last = successful[-1]

        print(f"\n  Time range: {first.timestamp:%Y-%m-%d} to {last.timestamp:%Y-%m-%d}")
        print(f"\n  {'Commit':<10s} {'Date':<12s} {'Nodes':>7s} {'Edges':>7s} "
              f"{'Contains':>9s} {'Overrides':>10s} {'Pkgs':>5s} {'Duration':>9s}")
        print(f"  {'─' * 65}")

        for s in successful:
            m = s.metrics
            print(f"  {s.commit_hash[:8]:<10s} {s.timestamp:%Y-%m-%d} "
                  f"{m.total_nodes:>7d} {m.total_edges:>7d} "
                  f"{m.contains_edges:>9d} {m.overrides_edges:>10d} "
                  f"{m.package_count:>5d} {s.build_duration_seconds:>8.1f}s")

        # Delta between first and last
        if len(successful) >= 2:
            fm, lm = first.metrics, last.metrics
            print(f"\n  Evolution (first -> last):")
            print(f"    Nodes: {fm.total_nodes} -> {lm.total_nodes} ({lm.total_nodes - fm.total_nodes:+d})")
            print(f"    Edges: {fm.total_edges} -> {lm.total_edges} ({lm.total_edges - fm.total_edges:+d})")
            print(f"    Packages: {fm.package_count} -> {lm.package_count} ({lm.package_count - fm.package_count:+d})")
            print(f"    Contains: {fm.contains_edges} -> {lm.contains_edges} ({lm.contains_edges - fm.contains_edges:+d})")
            print(f"    Overrides: {fm.overrides_edges} -> {lm.overrides_edges} ({lm.overrides_edges - fm.overrides_edges:+d})")

    if failed:
        print(f"\n  Failed snapshots:")
        for s in failed:
            print(f"    {s.commit_hash[:8]} ({s.timestamp:%Y-%m-%d}): {s.failure_reason}")

    print()
