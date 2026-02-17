# Audit: `--temporal-review` — PR Diff x Deep History Cross-Analysis

## Executive Summary

Today Portcullis has **two isolated pipelines** that never talk to each other:

| Pipeline | Trigger | What it knows |
|----------|---------|---------------|
| **Normal mode** (`--base`, `--staged`) | PR diff | Symbols changed *right now*, current graph shape, git-blame enrichment |
| **Deep history mode** (`--deep-history`) | Full repo scan | Hotspot trajectories, coupling drift, cycle evolution, symbol stability tiers, structural reverts, boundary lifespans — across N snapshots over weeks/months |

The proposed `--temporal-review` command **bridges these two pipelines**: it loads
pre-computed deep-history data, then cross-references every symbol and package in the
current PR diff against that temporal context to produce *historically-informed* findings
that neither pipeline can produce alone.

---

## Gap Analysis: What Each Pipeline Cannot See Alone

### Normal mode blind spots (things deep-history knows)
1. **Hotspot acceleration** — A symbol's in-degree may be accelerating; normal mode only sees the current degree.
2. **Coupling drift direction** — A package pair's coupling may be trending up for months; the PR adds another edge in that direction.
3. **Cycle recurrence** — A cycle edge the PR introduces may have been *previously broken and re-introduced* (structural revert pattern).
4. **Symbol stability tier** — Normal mode computes a local `StabilityMetric` via git-blame. Deep history has the *graph-structural* stability score across snapshots (presence ratio, in-degree variance).
5. **Boundary age** — Normal mode doesn't know if a cross-package dependency is 2 days or 2 years old.
6. **God-object trajectory** — A class may be on a coupling-concentration growth path.

### Deep history blind spots (things the PR diff knows)
1. **Which symbols are actually changing** — Deep history is a passive observatory; it doesn't know what's in the current diff.
2. **Exact line-level changes** — Signature modifications, deletions, additions.
3. **Change type semantics** — Additive vs. modification vs. deletion.

### The cross-product: new insights only the combination can produce
| Insight | Requires from Deep History | Requires from PR Diff |
|---------|----------------------------|----------------------|
| "You're modifying a symbol whose in-degree has been *accelerating* — this will amplify the trend" | `HotspotVelocityResult.trajectories` | `SymbolMapping.symbols` |
| "This PR adds another edge to a package pair whose coupling has grown 40% in 3 months" | `CouplingDriftResult.pair_drifts` | `drift.packages_affected`, `boundary_violations` |
| "You're re-introducing a cycle edge that was deliberately broken 6 weeks ago" | `StructuralRevertResult.reverts` / `EdgeProvenance.gaps` | `detect_circular_deps()` findings |
| "This symbol is load-bearing (stability 0.95, 162 in-degree, present in all 12 snapshots) — your modification affects the foundation" | `SymbolStabilityResult.load_bearing` | Changed symbol IDs |
| "This cross-package boundary has existed since the project's inception (47 snapshots) — deleting it is architecturally significant" | `EdgeProvenance.lifespan_commits` + `BoundaryStabilityResult` | Deleted import/call edges |
| "The class you're adding methods to is on a god-object trajectory (concentration ratio growing)" | `CouplingConcentrationResult.candidates` | Modified class symbols |
| "This PR would push cycle count from 3→4, reversing 2 months of cycle-reduction progress" | `CycleEvolutionResult.cycle_count_timeline` | New circular deps |

---

## Architecture: How To Add `--temporal-review`

### Option A: New CLI flag on existing `main()` (Recommended)

Add `--temporal-review` as a flag that activates the bridge logic inside the existing
`main()` flow. This avoids a separate entry point and reuses the existing bootstrap.

```
portcullis analyze --base main --temporal-review [--format json|text]
```

**Flow:**

```
main()
├─ parse args (new: --temporal-review flag)
├─ bootstrap()  → git_service, scip_index, graph     # existing
├─ get_diff()   → diff_text, base_ref                # existing
├─ run_analysis()  → GateReport                       # existing (7 analyzers)
│
├─ IF --temporal-review:
│  ├─ load_deep_history_cache()                       # NEW: load pre-built snapshots
│  │   └─ reads from .historepo/deep_history/snapshot_metrics/*.metrics.json.gz
│  ├─ compute_edge_provenance(snapshots)              # existing function
│  ├─ generate_report(snapshots, edge_prov, ...)      # existing (8 analyses)
│  │   └─ returns DeepHistoryReport
│  ├─ cross_reference(GateReport, DeepHistoryReport, SymbolMapping)  # NEW
│  │   └─ returns TemporalReviewReport
│  └─ format + print
│
└─ exit
```

### Option B: Separate subcommand

```
portcullis temporal-review --base main
```

Rejected: creates import duplication, and the analysis depends on the exact same
bootstrap + diff + analyzer pipeline. Better to compose within `main()`.

---

## Detailed Implementation Plan

### File changes summary

| File | Change |
|------|--------|
| `src/cli/gate.py` | Add `--temporal-review` flag to parser; add loading + cross-reference orchestration after `run_analysis()` |
| `src/cli/deep_history/snapshot.py` | Add `load_all_cached_snapshots(cache_dir) -> List[GraphSnapshot]` |
| `src/cli/temporal_review/` | **NEW directory** — cross-reference engine |
| `src/cli/temporal_review/__init__.py` | Exports |
| `src/cli/temporal_review/cross_reference.py` | Core cross-ref logic: match PR symbols → deep history data |
| `src/cli/temporal_review/insights.py` | Insight generators (one per cross-product insight type) |
| `src/cli/temporal_review/models.py` | `TemporalReviewReport`, `TemporalInsight` dataclasses |
| `src/cli/temporal_review/formatter.py` | Text + JSON formatting for the combined report |
| `src/cli/formatters.py` | Minor: add `format_temporal_review_text()` or extend existing |

### Step 1: Cache loader (`snapshot.py` addition)

The deep-history pipeline already persists snapshots to
`.historepo/deep_history/snapshot_metrics/*.metrics.json.gz`. We need a function
that loads all of them without re-running the pipeline:

```python
# In src/cli/deep_history/snapshot.py

def load_all_cached_snapshots(cache_dir: Path) -> List[GraphSnapshot]:
    """
    Load all previously-built snapshot metrics from cache.
    Returns chronologically sorted list.
    Raises FileNotFoundError if no snapshots exist.
    """
    metrics_dir = cache_dir / "snapshot_metrics"
    if not metrics_dir.exists():
        raise FileNotFoundError(
            f"No deep history cache at {metrics_dir}. "
            "Run `portcullis analyze --deep-history` first."
        )

    snapshots = []
    for path in sorted(metrics_dir.glob("*.metrics.json.gz")):
        snap = load_snapshot_metrics(cache_dir, path.stem.split(".")[0])
        if snap and not snap.failed:
            snapshots.append(snap)

    # Sort by timestamp
    snapshots.sort(key=lambda s: s.timestamp or datetime.min)
    return snapshots
```

**Key design decision**: `--temporal-review` requires a *pre-built* deep-history cache.
It does NOT re-run the snapshot pipeline. If the cache is missing, it prints a clear
error telling the user to run `--deep-history` first. This keeps the command fast
(seconds, not minutes).

### Step 2: Data models (`temporal_review/models.py`)

```python
@dataclass
class TemporalInsight:
    """A single insight from crossing PR diff with temporal history."""
    insight_type: str
    # Types: "accelerating_hotspot", "coupling_drift_amplification",
    #        "cycle_reintroduction", "load_bearing_modification",
    #        "ancient_boundary_change", "god_object_growth",
    #        "stability_tier_violation"

    severity: str              # critical | high | medium | low | info
    title: str                 # One-line summary
    description: str           # Multi-line explanation with temporal evidence
    symbol_id: Optional[str]   # The PR symbol that triggered this
    file_path: Optional[str]
    temporal_evidence: Dict[str, Any]
    # e.g. {"trajectory": [...], "stability_score": 0.95,
    #        "snapshots_present": "12/12", "trend": "accelerating"}

    # Link back to the original GateReport finding (if any)
    related_finding_index: Optional[int] = None


@dataclass
class TemporalReviewReport:
    """Combined output of temporal PR review."""
    insights: List[TemporalInsight]
    gate_report: GateReport              # The original PR analysis
    deep_history_summary: Dict[str, Any] # snapshot_count, health, etc.
    metadata: Dict[str, Any]

    @property
    def max_severity(self) -> str: ...
    def should_fail(self, fail_on: str) -> bool: ...
```

### Step 3: Cross-reference engine (`temporal_review/cross_reference.py`)

This is the core of the new command. It takes:
- `GateReport` (from `run_analysis()`)
- `DeepHistoryReport` (from `generate_report()`)
- `SymbolMapping` (from `map_diff_to_symbols()`)
- `EdgeProvenance` dict
- The list of `GraphSnapshot` objects

And produces a `TemporalReviewReport`.

#### 3a: Symbol matching strategy

The PR diff produces `MappedSymbol` objects with SCIP symbol IDs. Deep history stores
symbols using the same SCIP IDs but potentially with different version fields (since
snapshots span multiple commits). The `normalize_symbol_id()` function in
`symbol_normalizer.py` already handles this — it strips version fields to produce
canonical IDs.

**Algorithm:**
```python
# Build lookup sets from deep history
hotspot_trajectories: Dict[str, HotspotTrajectory]  # canonical_id → trajectory
stability_profiles: Dict[str, SymbolStabilityProfile]  # canonical_id → profile
god_object_candidates: Set[str]  # canonical_ids of concentration candidates

# For each symbol in the PR diff:
for mapped_symbol in symbol_mapping.symbols:
    canonical = normalize_symbol_id(mapped_symbol.symbol_id)
    # Look up in each deep history index
    trajectory = hotspot_trajectories.get(canonical)
    stability = stability_profiles.get(canonical)
    # etc.
```

#### 3b: Package matching strategy

For coupling drift and boundary insights, matching is at the *package* level.
The PR's `drift` dict includes `packages_affected`. The deep history's
`CouplingDriftResult.pair_drifts` contains `(source_package, target_package)` pairs.

**Algorithm:**
```python
# Extract packages affected by the PR
pr_packages = set(gate_report.drift.get("packages_affected", []))

# Cross-reference with growing coupling pairs
for pair_drift in deep_history_report.coupling_drift.pair_drifts:
    if pair_drift.source_package in pr_packages or pair_drift.target_package in pr_packages:
        if pair_drift.trend == "growing":
            # → "coupling_drift_amplification" insight
```

#### 3c: Cycle reintroduction detection

```python
# From the PR's circular_dependency findings:
pr_cycle_edges = {(f.evidence.get("source"), f.evidence.get("target"))
                  for f in gate_report.findings
                  if f.finding_type == "circular_dependency"}

# From deep history's structural reverts:
for revert in deep_history_report.structural_reverts.reverts:
    edge = (revert.source_package, revert.target_package)
    if edge in pr_cycle_edges:
        # → "cycle_reintroduction" insight (critical severity)
```

### Step 4: Insight generators (`temporal_review/insights.py`)

Seven insight generator functions, one per insight type:

```python
def check_accelerating_hotspots(
    symbol_mapping: SymbolMapping,
    hotspot_velocity: HotspotVelocityResult,
) -> List[TemporalInsight]: ...

def check_coupling_drift_amplification(
    gate_report: GateReport,
    coupling_drift: CouplingDriftResult,
) -> List[TemporalInsight]: ...

def check_cycle_reintroduction(
    gate_report: GateReport,
    structural_reverts: StructuralRevertResult,
    cycle_evolution: CycleEvolutionResult,
) -> List[TemporalInsight]: ...

def check_load_bearing_modifications(
    symbol_mapping: SymbolMapping,
    symbol_stability: SymbolStabilityResult,
) -> List[TemporalInsight]: ...

def check_ancient_boundary_changes(
    gate_report: GateReport,
    edge_provenance: Dict[Tuple, EdgeProvenance],
    boundary_stability: BoundaryStabilityResult,
) -> List[TemporalInsight]: ...

def check_god_object_growth(
    symbol_mapping: SymbolMapping,
    coupling_concentration: CouplingConcentrationResult,
) -> List[TemporalInsight]: ...

def check_cycle_count_regression(
    gate_report: GateReport,
    cycle_evolution: CycleEvolutionResult,
) -> List[TemporalInsight]: ...
```

### Step 5: CLI integration (`gate.py` changes)

```python
# In build_parser():
parser.add_argument("--temporal-review", action="store_true",
    help="Cross-reference PR diff with deep history cache for temporal insights")

# In main(), after run_analysis():
if args.temporal_review:
    from cli.deep_history.snapshot import (
        load_all_cached_snapshots, compute_edge_provenance, get_snapshot_cache_dir,
    )
    from cli.deep_history.analyses.report import generate_report as generate_dh_report
    from cli.temporal_review.cross_reference import cross_reference

    cache_dir = get_snapshot_cache_dir(repo_path)
    try:
        snapshots = load_all_cached_snapshots(cache_dir)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        print("Run `portcullis analyze --deep-history` first to build temporal data.",
              file=sys.stderr)
        sys.exit(2)

    edge_provenance = compute_edge_provenance(snapshots)
    dh_report = generate_dh_report(snapshots, edge_provenance)

    temporal_report = cross_reference(
        gate_report=report,
        dh_report=dh_report,
        symbol_mapping=symbol_mapping,
        edge_provenance=edge_provenance,
        snapshots=snapshots,
    )

    # Format and print
    if args.format == 'json':
        print(format_temporal_review_json(temporal_report))
    else:
        # Print the normal gate report first, then temporal insights
        print(format_text(report))
        print(format_temporal_review_text(temporal_report))
```

### Step 6: MCP/agentic surface

Add a new MCP tool `historepo_temporal_pr_review` in `agentic_tools.py` that:
1. Accepts `base_ref` and optional `diff_content`
2. Internally runs the same cross-reference pipeline
3. Returns structured temporal insights for the AI agent to reason about

This closes the loop: AI agents that use Portcullis via MCP get temporal context
*automatically* when reviewing PRs, without needing to separately invoke deep-history.

---

## Severity mapping for temporal insights

| Insight Type | Default Severity | Escalation Conditions |
|-------------|-----------------|----------------------|
| `accelerating_hotspot` | medium | → high if delta > 20 in-degree across snapshots |
| `coupling_drift_amplification` | medium | → high if density_pct_change > 25% |
| `cycle_reintroduction` | **critical** | Always critical — deliberately broken, now reintroduced |
| `load_bearing_modification` | high | → critical if stability_score >= 0.95 AND in_degree > 50 |
| `ancient_boundary_change` | low | → medium if lifespan > 80% of total snapshots |
| `god_object_growth` | medium | → high if concentration_ratio > 15% |
| `cycle_count_regression` | high | → critical if breaks a multi-month declining trend |

---

## Key Design Decisions

1. **Pre-built cache requirement**: `--temporal-review` does NOT run the snapshot
   pipeline. It reads from cache. This keeps latency under 5 seconds instead of
   5+ minutes. Users must run `--deep-history` at least once beforehand.

2. **Symbol normalization**: Uses existing `normalize_symbol_id()` for cross-snapshot
   symbol matching. No new normalization logic needed.

3. **Additive findings, not replacement**: Temporal insights are *additional* to the
   normal GateReport findings. The normal 7-analyzer pipeline runs unchanged.
   Temporal insights are a supplementary section.

4. **No graph loads in cross-reference**: All temporal data comes from pre-computed
   `SnapshotMetrics` and `DeepHistoryReport`. The cross-reference engine never loads
   full graph JSON. This keeps it fast.

5. **JSON output compatibility**: The JSON format includes both `findings` (from
   GateReport) and `temporal_insights` (from TemporalReviewReport) as separate arrays.
   CI pipelines can use `--fail-on` with temporal insights having their own severity.

6. **Scope variable**: `symbol_mapping` needs to be accessible after `run_analysis()`
   returns. Currently it's local to `run_analysis()`. Either return it alongside
   `GateReport` or extract it before calling `run_analysis()`. The cleanest approach:
   have `run_analysis()` return `(GateReport, SymbolMapping)` as a tuple, or attach
   `symbol_mapping` to `GateReport.metadata`.

---

## Risk Assessment

| Risk | Mitigation |
|------|-----------|
| Symbol ID mismatch between HEAD graph and old snapshots | `normalize_symbol_id()` already strips versions; test with real data |
| Package name derivation differs between snapshot-time and HEAD-time | Both use `_file_to_package_name()` from same module |
| Deep history cache stale (built weeks ago) | Add `cache_age_days` to output; warn if > 14 days |
| Performance: loading all snapshots | Snapshots are gzip JSON, ~1-5KB each; 50 snapshots = ~100KB. Sub-second |
| `run_analysis()` doesn't return `SymbolMapping` | Refactor: return as part of `GateReport.metadata["symbol_mapping"]` or as a second return value |

---

## Estimated Scope

| Component | New Lines (est.) | Complexity |
|-----------|-----------------|------------|
| `snapshot.py` (cache loader) | ~30 | Low |
| `temporal_review/models.py` | ~60 | Low |
| `temporal_review/cross_reference.py` | ~80 | Medium |
| `temporal_review/insights.py` | ~350 | Medium-High (7 generators) |
| `temporal_review/formatter.py` | ~120 | Low |
| `gate.py` changes | ~50 | Low |
| MCP tool | ~40 | Low |
| **Total** | **~730** | |

---

## Prerequisite: `SymbolMapping` availability

The biggest structural change needed is making `SymbolMapping` available outside
`run_analysis()`. Today it's computed at line 566 of `gate.py`:

```python
(symbol_mapping, file_spans) = map_diff_to_symbols(...)
```

...but it's local to `run_analysis()`. Three options:

**A. Return it alongside GateReport** (cleanest):
```python
async def run_analysis(...) -> Tuple[GateReport, SymbolMapping]:
```
Requires updating all callers (main, replay_commit). Manageable.

**B. Attach to GateReport.metadata**:
```python
report.metadata["_symbol_mapping"] = symbol_mapping
```
Quick but leaks internals into the metadata dict.

**C. Compute it separately in main()**:
Duplicate the `parse_unified_diff` + `map_diff_to_symbols` calls in `main()`.
Wasteful.

**Recommendation**: Option A. It's the cleanest and most Pythonic.
