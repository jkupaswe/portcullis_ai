# Incremental SCIP Indexing Investigation

## Summary of the current workflow

The temporal analysis pipeline uses worktrees to index commits in parallel.
The entry point is `analyze_repository`, which calls `_index_all_commits_parallel` to index
uncached commits. That method builds an incremental indexing plan and then calls
`_index_with_worktrees_incremental`, which delegates to the worktree indexer’s
`index_commits_parallel_incremental`. The incremental indexer only does a file-based
index when the plan marks a commit as incremental and includes a `base_index` with
changed files; otherwise it falls back to a full index. This means the incremental
path is only used when a cached ancestor exists in the persistent store (i.e.,
across sessions, not within the first full analysis run).【F:historepo_ai/src/services/temporal/temporal_scip_service.py†L477-L1224】【F:historepo_ai/src/services/temporal/worktree_indexer.py†L1120-L1360】

Within the worktree indexer, `_index_single_commit_incremental` uses
`_run_indexer_in_worktree_files` (files-only indexing) when `plan.is_incremental`
and `plan.changed_files` are present; otherwise it uses `_run_indexer_in_worktree`
(full index). The plan built in `_build_incremental_indexing_plan` only considers
ancestors already cached in the persistent store, so on a cold start there are no
bases and every commit is treated as full indexing. The helper `_build_incremental_tasks`,
which can chain incremental indexing using the immediately previous commit in the
current run, is never used by `index_commits_parallel`, leaving the incremental
in-run workflow effectively dormant.【F:historepo_ai/src/services/temporal/temporal_scip_service.py†L200-L360】【F:historepo_ai/src/services/temporal/worktree_indexer.py†L120-L220】【F:historepo_ai/src/services/temporal/worktree_indexer.py†L260-L360】【F:historepo_ai/src/services/temporal/worktree_indexer.py†L1287-L1360】

The SCIP extractors support incremental behavior by either (a) merging against
an existing parent index or (b) indexing specific files with `--files` when the
extractor supports it (e.g., python). However, the base extractor’s `_run_indexer`
still performs a full index even when an ancestor index is available. This means
that file-level incremental indexing only happens when the worktree indexer
explicitly invokes `index_files` via `_run_indexer_in_worktree_files` (which is
currently gated by the incremental plan).【F:historepo_ai/src/services/scip/base_scip_extractor.py†L125-L360】【F:historepo_ai/src/services/scip/python_scip_extractor.py†L121-L200】【F:historepo_ai/src/services/temporal/worktree_indexer.py†L1412-L1485】

## Root cause

**The incremental indexing plan only considers persistent cache state, not
new indices produced earlier in the same run.** During an initial full analysis,
all commits are cache misses, so `_build_incremental_indexing_plan` sets
`is_incremental=False` for every commit (no `base_commit`/`base_index`). As a
result, `_index_single_commit_incremental` always calls the full indexing path
for each commit, re-indexing the entire repository for each commit rather than
just the changed files between sequential commits. This matches the observed
behavior where PostHog shows `is_incremental=False` and `indexing_type=full` for
all commits.【F:historepo_ai/src/services/temporal/temporal_scip_service.py†L200-L360】【F:historepo_ai/src/services/temporal/worktree_indexer.py†L1287-L1360】

## Proposed plan to fix and optimize incremental indexing

1. **Enable incremental indexing within the initial full run**
   - Build a hybrid indexing plan that uses earlier commits in the *same run*
     as bases, not just previously cached commits.
   - Use the existing `_build_incremental_tasks` helper (or a new equivalent)
     to link each commit to its immediate predecessor in the analysis order,
     so later commits can index only changed files.
   - For parallelism, index commits in dependency-aware batches: each batch
     starts with a full index for the oldest commit in that batch, then runs
     incremental file-based indexing for subsequent commits once the base index
     is ready.
   - This reduces full re-indexing during the initial pass while still allowing
     parallel worktree execution where safe.

2. **Plumb in-run base indices into the incremental plan**
   - Extend `_build_incremental_indexing_plan` (or a new planner) to accept
     a mutable cache of indices produced in the current run, so it can assign
     `base_index` once a prior commit in the plan has been processed.
   - Alternatively, update `index_commits_parallel_incremental` to enqueue
     tasks with dependency checks and allow waiting for the base commit’s
     indexed result before starting incremental indexing.

3. **Ensure file-based indexing is used when available**
   - Continue using `_run_indexer_in_worktree_files` for incremental tasks,
     since the python and typescript extractors support `--files` indexing.
   - Review the base extractor comment that claims scip-python does not support
     `--files` to ensure it matches actual behavior and does not block adoption.

4. **Improve telemetry and validation**
   - Update telemetry to mark incremental work when `_run_indexer_in_worktree_files`
     is used (and not just when an incremental index merge happens) so PostHog
     accurately reflects incremental usage.
   - Add integration tests that assert incremental plans are generated during a
     cold start and that a chain of commits can use in-run bases.

## Expected impact

- **Initial full indexing becomes faster and cheaper** by avoiding full repository
  re-indexing on every commit.
- **Storage usage decreases**, since fewer full snapshots are stored for early
  commits (incremental merges reuse base documents).
- **Telemetry becomes actionable**, clearly indicating when incremental paths are
  active and effective.
