# CLI Architecture — Portcullis Analyze

## 1. System Diagram

> **Question answered**: What are the stages of the analysis pipeline, and what data flows between them?

```mermaid
flowchart TD
    CLI["portcullis_analyze.py<br/>asyncio.run(main())"]

    CLI --> ARGS["build_parser()<br/>argparse.Namespace"]

    ARGS -->|"--deep-history"| DH_BRANCH
    ARGS -->|"--replay COMMIT"| REPLAY_BRANCH
    ARGS -->|"default / --base / --staged"| NORMAL_BRANCH

    subgraph NORMAL_BRANCH ["Normal Mode"]
        BOOT["bootstrap()<br/>→ (GitService, Index, RustworkxDependencyGraph)"]
        CACHE_CHECK{"is_cache_valid()?"}
        BUILD_SCIP["_build_scip_index()<br/>PythonSCIPExtractor / TypeScriptSCIPExtractor<br/>→ Index (documents[], occurrences[], symbols[])"]
        BUILD_GRAPH["_build_graph_from_index()<br/>Pass 1: defs → nodes<br/>Pass 2: refs → edges<br/>→ RustworkxDependencyGraph"]
        SAVE_CACHE["_save_cache()<br/>graph.json + index.pkl + HEAD_HASH"]

        BOOT --> CACHE_CHECK
        CACHE_CHECK -->|"valid"| LOAD_CACHE["_load_cache()<br/>→ (graph, index)"]
        CACHE_CHECK -->|"stale"| BUILD_SCIP --> BUILD_GRAPH --> SAVE_CACHE

        GET_DIFF["get_diff()<br/>→ (diff_text: str, base_ref: str)"]
        PARSE_DIFF["parse_unified_diff()<br/>→ List[FileDiff]"]
        MAP_SYMS["map_diff_to_symbols()<br/>tree-sitter spans + SCIP identity<br/>→ (SymbolMapping, file_spans)"]

        ANALYZERS["7 Analyzers (parallel-safe)"]
        A1["detect_circular_deps()"]
        A2["detect_hotspot_mods()"]
        A3["detect_reverted_patterns()"]
        A4["detect_chesterton_fences()"]
        A5["detect_breaking_changes()"]
        A6["detect_boundary_violations()"]
        A7["calculate_drift()"]

        ENRICH["enrich_finding()<br/>git blame/log per finding<br/>→ TemporalContext in evidence{}"]
        STABILITY["compute_stability()<br/>git log + blame per file<br/>→ StabilityMetric in evidence{}"]
        SUPPRESS["extract_ignore_directives() +<br/>apply_suppressions()<br/>→ (active[], suppressed[])"]
        GATE_REPORT["GateReport<br/>{findings, suppressed, drift, metadata}"]

        GET_DIFF --> PARSE_DIFF --> MAP_SYMS
        MAP_SYMS --> ANALYZERS
        ANALYZERS --> A1 & A2 & A3 & A4 & A5 & A6 & A7
        A1 & A2 & A3 & A4 & A5 & A6 & A7 --> ENRICH
        ENRICH --> STABILITY --> SUPPRESS --> GATE_REPORT
    end

    subgraph DH_BRANCH ["Deep History Mode"]
        ENUM["_enumerate_commits()<br/>git log --format → List[CommitInfo]"]
        SAMPLE["sample_commits()<br/>bucket selection + recency bias<br/>→ List[CommitInfo] (sampled)"]
        CHECK_CACHE["load_snapshot_metrics() per commit"]
        BUILD_SNAP["_build_single_snapshot() per uncached<br/>worktree → SCIP → graph → extract_metrics()"]
        PERSIST["save_snapshot_metrics() + save_graph_atomic()<br/>→ .metrics.json.gz + .graph.json.gz"]
        PROV["compute_edge_provenance()<br/>→ Dict[(src,tgt,type), EdgeProvenance]"]

        ENUM --> SAMPLE --> CHECK_CACHE --> BUILD_SNAP --> PERSIST
        PERSIST --> PROV

        subgraph ANALYSES ["8 Temporal Analyses"]
            direction LR
            P0["P0: hotspot_velocity<br/>P0: coupling_drift<br/>P0: cycle_evolution"]
            P1["P1: structural_reverts<br/>P1: boundary_stability<br/>P1: symbol_stability"]
            P2["P2: coupling_concentration<br/>P2: inheritance_impact"]
        end

        PROV --> ANALYSES
        ANALYSES --> DH_REPORT["DeepHistoryReport<br/>{8 result fields, health, timings}"]
    end

    subgraph REPLAY_BRANCH ["Replay Mode"]
        WT_CREATE["git worktree add --detach"]
        WT_INDEX["_build_scip_index() on worktree"]
        WT_GRAPH["_build_graph_from_index()"]
        WT_DIFF["git diff parent..commit"]
        WT_ANALYSIS["run_analysis() → GateReport"]
        WT_CLEANUP["git worktree remove --force"]

        WT_CREATE --> WT_INDEX --> WT_GRAPH --> WT_DIFF --> WT_ANALYSIS --> WT_CLEANUP
    end

    GATE_REPORT --> FORMAT
    DH_REPORT --> FORMAT_DH["format_report_text()"]
    FORMAT["format_text() / format_json()"]
    FORMAT --> EXIT["sys.exit(0|1|2)"]
    FORMAT_DH --> EXIT
```

---

## 2. Module Dependency Diagram

> **Question answered**: Which files import what along the critical analysis path?

```mermaid
flowchart LR
    subgraph entrypoint
        PA["portcullis_analyze.py"]
    end

    subgraph cli
        GATE["cli/gate.py"]
        DP["cli/diff_parser.py"]
        SM["cli/symbol_mapper.py"]
        AN["cli/analyzers.py"]
        EN["cli/enrichment.py"]
        ST["cli/stability.py"]
        FMT["cli/formatters.py"]
        PATHS["cli/paths.py"]
    end

    subgraph deep_history
        RUN["deep_history/runner.py"]
        SAM["deep_history/sampler.py"]
        SNAP["deep_history/snapshot.py"]
        NORM["deep_history/symbol_normalizer.py"]
        REP["deep_history/analyses/report.py"]
        TU["deep_history/analyses/trend_utils.py"]
        HV["deep_history/analyses/hotspot_velocity.py"]
        CD["deep_history/analyses/coupling_drift.py"]
        CE["deep_history/analyses/cycle_evolution.py"]
        SR["deep_history/analyses/structural_reverts.py"]
        BS["deep_history/analyses/boundary_stability.py"]
        SS["deep_history/analyses/symbol_stability.py"]
        CC["deep_history/analyses/coupling_concentration.py"]
        II["deep_history/analyses/inheritance_impact.py"]
    end

    subgraph services
        GIT["services/git_service.py"]
        SCIP_PY["services/scip/python_scip_extractor.py"]
        SCIP_TS["services/scip/typescript_scip_extractor.py"]
        DEP_GRAPH["services/graph/dependency_graph.py"]
        DEP_TRACK["services/temporal/dependency_tracker.py"]
        WT_MGR["services/temporal/worktree_manager.py"]
    end

    PA --> GATE
    GATE --> DP & SM & AN & EN & ST & FMT & PATHS
    GATE --> RUN & SAM & SNAP & REP
    GATE --> GIT & SCIP_PY & SCIP_TS & DEP_GRAPH

    SM --> DP
    AN --> FMT & DP & SM

    RUN --> SAM & SNAP & SCIP_PY & SCIP_TS & DEP_TRACK & WT_MGR
    REP --> HV & CD & CE & SR & BS & SS & CC & II & SNAP

    HV --> SNAP & NORM & TU
    CD --> SNAP & TU
    CE --> SNAP & NORM
    SR --> SNAP
    BS --> SNAP
    SS --> SNAP & NORM
    CC --> SNAP
    II --> SNAP
```

---

## 3. Analysis Deep Dives

### 3.1 Hotspot Velocity (P0)

**Purpose**: Which symbols are accelerating or declining in dependency gravity across snapshots?

**File**: `cli/deep_history/analyses/hotspot_velocity.py`

#### Canonical Normalization and `max()` Collapse

SCIP embeds a package version into every symbol ID. The same function indexed at two different commits produces two different IDs:

```
Commit abc123 (v1.0.0): "scip-python python . 1.0.0 `src.services`/AuthService#validate_token()."  → in-degree 42
Commit def456 (v1.1.0): "scip-python python . 1.1.0 `src.services`/AuthService#validate_token()."  → in-degree 45
```

`normalize_symbol_id()` strips the version to merge these into one canonical ID:

```
"scip-python python . VERSION `src.services`/AuthService#validate_token()."
```

Without this, the analysis would see version 1.0.0 as "disappeared" and 1.1.0 as "new" — a false positive.

The `max()` on line 85 handles a second case: **within a single snapshot**, two raw IDs can collapse to the same canonical. This happens in monorepos where two sub-packages (each with their own version, e.g. `auth@1.0.0` and `billing@1.1.0`) both import a shared symbol. SCIP stamps the *consuming* package's version into the symbol ID, so the shared symbol gets emitted twice — once under each consumer's version. After normalization both collapse to one canonical, and `max()` keeps the highest in-degree (the most complete view) rather than an arbitrary partial count. Without this, the analysis would see duplicate trajectories for the same symbol.

The same normalization + `max()` pattern appears in `symbol_stability.py` (line 121) for the same reason.

#### Why OLS Regression (Not First-vs-Last)

Both hotspot velocity (§3.1) and coupling drift (§3.2) measure *trend* across snapshots. The naïve approach — subtract the first value from the last — is brittle: if either endpoint happens to land on an outlier commit (e.g., a snapshot sampled during a half-finished refactor), the delta is dominated by noise. **OLS (Ordinary Least Squares) regression** fits a straight line through *all* data points by minimizing the sum of squared residuals, so a single noisy endpoint is diluted by the rest of the series. Concretely, given snapshot indices `x = [0, 1, …, n−1]` and corresponding values `y` (in-degree or edge count), the slope is:

```
slope = Σ((xᵢ − x̄)(yᵢ − ȳ)) / Σ((xᵢ − x̄)²)
```

The predicted total change across the window is then `delta = slope × (n − 1)`. This gives a robust, single-number summary of whether a metric is rising, falling, or flat — even when the time-series is short (3–10 snapshots) and individual points are noisy.

#### Calculation Logic

```python
# Step 1: Collect hotspot_symbols from each snapshot's pre-computed metrics
for snap in valid_snapshots:
    for raw_sym, deg in snap.metrics.hotspot_symbols:
        canonical = normalize_symbol_id(raw_sym)  # strip SCIP version field
        # Keep max in-degree if multiple raw IDs collapse to same canonical
        normalized_map[canonical] = max(existing, deg)

# Step 2: Build per-symbol degree timeline (ordered by snapshot time)
degrees = [snapshot_i_map.get(canonical, 0) for snapshot_i_map in normalized_maps]
# e.g., [5, 8, 12, 15, 18] over 5 snapshots

# Step 3: Compute delta via OLS regression (NOT first-vs-last)
slope = calculate_slope(degrees)
#   slope = sum((i - x_mean) * (y - y_mean)) / sum((i - x_mean)^2)
#   where x = snapshot index [0..n-1], y = in-degree
delta = round(slope * (n - 1))  # predicted_delta(): total change across window

# Step 4: Classify trend
if first_degree == 0 and last_degree > 0:          → "new"
if first_degree > 0 and last_degree == 0:           → "disappeared"
if (first_degree + delta) >= first_degree * 2.0:    → "accelerating"
if (first_degree + delta) < first_degree * 0.5:     → "declining"
else:                                                → "stable"
```

#### Inputs → Outputs

| Input | Type | Source |
|-------|------|--------|
| `snapshots[].metrics.hotspot_symbols` | `List[Tuple[str, int]]` | Pre-computed by `extract_metrics()` — top 100 by in-degree |

| Output | Type |
|--------|------|
| `HotspotTrajectory` | `{symbol, degrees[], first_degree, last_degree, delta, trend}` |
| `HotspotVelocityResult` | `{trajectories[], top_accelerating[], top_declining[], stable[], new[], snapshot_count}` |

#### Thresholds and Classifications

| Trend | Condition |
|-------|-----------|
| `new` | `first_degree == 0 AND last_degree > 0` |
| `disappeared` | `first_degree > 0 AND last_degree == 0` |
| `accelerating` | `predicted_last >= first_degree * acceleration_threshold` (default `2.0`) |
| `declining` | `predicted_last < first_degree * 0.5` |
| `stable` | Everything else |

Where `predicted_last = first_degree + delta` (using OLS, not actual endpoint).

#### Concrete Example

Consider a Django project where `services/auth.py` defines `validate_token()`. Over 5 monthly snapshots, more and more modules start importing it as new features add authentication checks:

```python
# services/auth.py
def validate_token(token: str) -> User: ...

# Snapshot in-degrees over time (how many symbols reference validate_token):
#   Jan   Feb   Mar   Apr   May
#   [12,   14,   19,   25,   31]
```

The analysis computes:
```
symbol:       services.auth/validate_token()
degrees:      [12, 14, 19, 25, 31]
first_degree: 12
last_degree:  31
OLS slope:    4.7  →  delta = round(4.7 × 4) = 19
predicted_last: 12 + 19 = 31  →  31 >= 12 × 2.0  →  "accelerating"
```

**Output**: `validate_token()` shows up in `top_accelerating` — its dependency gravity more than doubled. This signals it may be becoming a bottleneck: a signature change would cascade to 31+ call sites. Compare with a utility like `format_date()` whose in-degree holds steady at `[8, 8, 9, 8, 9]` — OLS slope ≈ 0.2, delta = 1, classified `"stable"`.

#### Known Limitations

- Symbol matching across snapshots relies on `normalize_symbol_id()` stripping the version field. **Package renames** (different SCIP prefix) are treated as different symbols.
- `hotspot_symbols` is capped at top 100 by `extract_metrics()`. Symbols outside top-100 in early snapshots that later enter top-100 will appear as `first_degree=0` → classified as "new" even if they existed with moderate degree.
- Bootstrap-phase repos where the entire codebase was imported in one commit will show everything as "stable" (single-point timelines yield `delta=0`).
- The `acceleration_threshold=2.0` is a default, not repo-calibrated.

---

### 3.2 Coupling Drift (P0)

**Purpose**: Is the coupling between package pairs increasing, decreasing, or stable over time?

**File**: `cli/deep_history/analyses/coupling_drift.py`

#### Regression Method

Coupling drift uses the same OLS regression approach described in §3.1 ("Why OLS Regression") to compute trend deltas. This applies both to the global density timeline and to per-pair edge count timelines — each series is fit with a least-squares line and the slope is projected across the snapshot window to produce a single `delta` value.

#### Calculation Logic

```python
# Step 1: Compute density timeline from pre-computed metrics
for snap in valid_snapshots:
    pkg_count = snap.metrics.package_count
    cross_edges = snap.metrics.cross_package_edges
    density = cross_edges / (pkg_count ** 2) if pkg_count > 1 else 0.0
    density_timeline.append(density)

# Step 2: Compute density delta via OLS regression
density_delta = predicted_delta(density_timeline)
#   = calculate_slope(density_timeline) * (n - 1)
density_pct_change = (density_delta / first_density * 100) if first_density > 0 else 0.0

# Step 3: Per-pair drift (for each (src_pkg, tgt_pkg, edge_type)):
counts = [edge_count_in_snapshot_i for i in range(n)]
delta = round(predicted_delta([float(c) for c in counts]))
# Filter: only report pairs where abs(delta) >= min_delta (default 3)

# Step 4: Classify pair trend
if first_count == 0 and last_count > 0:    → "new"
if first_count > 0 and last_count == 0:    → "removed"
if delta > 0:                              → "growing"
if delta < 0:                              → "shrinking"
else:                                      → "stable"

# Step 5: Architecture health from density_pct_change
if density_pct_change < -10.0:    → "improving"
if density_pct_change > +10.0:    → "degrading"
else:                             → "stable"
```

#### Inputs → Outputs

| Input | Source |
|-------|--------|
| `snapshots[].metrics.package_count` | Distinct directory-level packages from `_compute_typed_edge_matrix()` |
| `snapshots[].metrics.cross_package_edges` | Count of typed-edge-matrix entries |
| `snapshots[].metrics.typed_edge_matrix` | `List[(src_pkg, tgt_pkg, edge_type, count)]` |

| Output | Type |
|--------|------|
| `PackagePairDrift` | `{source_package, target_package, edge_type, counts[], delta, trend}` |
| `CouplingDriftResult` | `{pair_drifts[], density_timeline[], first/last_density, density_pct_change, architecture_health}` |

#### Thresholds and Classifications

| Classification | Condition |
|---------------|-----------|
| Pair: `growing` | `delta > 0` (after OLS regression, filtered by `min_delta >= 3`) |
| Pair: `shrinking` | `delta < 0` |
| Pair: `new` | `first_count == 0 AND last_count > 0` |
| Health: `improving` | `density_pct_change < -10.0%` |
| Health: `degrading` | `density_pct_change > +10.0%` |
| Health: `stable` | within `[-10%, +10%]` |

#### Concrete Example

A project has 4 packages (`api`, `services`, `models`, `utils`) and the team is gradually pulling business logic out of `api/` into `services/`:

```
Snapshot layout:
  api/views.py        → imports services.orders, models.user, utils.cache
  services/orders.py  → imports models.order, models.user
  services/billing.py → imports models.invoice  (added in snapshot 3)
  models/user.py      → imports utils.validators
  utils/cache.py      → (no cross-package imports)
```

Over 4 snapshots, the team adds more service-layer calls from `api/`:

```
                       Snap1  Snap2  Snap3  Snap4
api → services edges:  [  3,     5,     8,    11 ]   ← growing
api → models edges:    [  6,     5,     4,     3 ]   ← shrinking (good — moving to services)
services → models:     [  2,     3,     4,     5 ]   ← growing

Cross-package density:
  pkg_count = 4, cross_edges = [11, 13, 16, 19]
  density = cross_edges / 4² = [0.688, 0.813, 1.0, 1.188]
```

The analysis computes:
```
density_timeline:  [0.688, 0.813, 1.0, 1.188]
OLS slope:         0.167  →  density_delta = 0.167 × 3 = 0.500
density_pct_change = 0.500 / 0.688 × 100 = 72.7%  →  "degrading"

Pair drifts (filtered by min_delta=3):
  (api, services, imports):  delta = +8  →  "growing"
  (api, models, imports):    delta = −3  →  "shrinking"
  (services, models, imports): delta = +3  →  "growing"
```

**Output**: Architecture health is `"degrading"` — total coupling density rose 73%. The per-pair view tells *why*: `api→services` coupling is growing fast (the refactor is adding new service calls faster than it's removing direct model access). This tells the team their extraction is *net additive* right now — they're wiring up services but haven't yet deleted the old direct `api→models` paths.

#### Known Limitations

- **Density formula** `cross_edges / pkg_count^2` is a graph density proxy but doesn't normalize for package size variation.
- Package identity is derived from file directory path (`_file_to_package_name()`), not language-level package declarations. Reorganizing directory structure without changing code is treated as package churn.
- The per-pair lookup does a linear scan of `typed_edge_matrix` per snapshot per pair — `O(pairs * snapshots * matrix_size)`. Works for <1000 pairs but slow for large monorepos.

---

### 3.3 Cycle Evolution (P0)

**Purpose**: Are dependency cycles being introduced or broken over time?

**File**: `cli/deep_history/analyses/cycle_evolution.py`

#### Calculation Logic

```python
# Step 1: Build canonical cycle sets per snapshot
for snap in valid_snapshots:
    for (src, tgt) in snap.metrics.cycle_edges:
        norm_src = normalize_symbol_id(src)
        norm_tgt = normalize_symbol_id(tgt)
        canonical = (min(norm_src, norm_tgt), max(norm_src, norm_tgt))
        # Sorted tuple = stable identity regardless of edge direction
    cycle_count_timeline.append(len(canonical_set))

# Step 2: For each unique canonical edge, track presence
present_indices = [i for i, cycle_set in enumerate(sets) if canonical in cycle_set]
first_idx = present_indices[0]
last_idx  = present_indices[-1]

# Step 3: Classify
in_first = (first_idx == 0)
in_last  = (last_idx == total_snapshots - 1)

if in_first and in_last:      → "persistent"
if not in_first and in_last:   → "introduced"
if in_first and not in_last:   → "broken"
else:                          → "transient"
```

#### Inputs → Outputs

| Input | Source |
|-------|--------|
| `snapshots[].metrics.cycle_edges` | `List[Tuple[str, str]]` from `graph.find_circular_dependencies(limit=100)` |

| Output | Type |
|--------|------|
| `CycleState` | `{canonical_edge, first/last_seen_index, present_count, classification, first/last_seen_commit}` |
| `CycleEvolutionResult` | `{cycles[], persistent/introduced/broken/transient counts, cycle_count_timeline[]}` |

#### Thresholds and Classifications

| Class | Condition |
|-------|-----------|
| `persistent` | Present at snapshot[0] AND snapshot[-1] |
| `introduced` | Absent at snapshot[0], present at snapshot[-1] |
| `broken` | Present at snapshot[0], absent at snapshot[-1] |
| `transient` | Appeared and disappeared mid-timeline |

No numeric thresholds — purely positional.

#### Concrete Example

A team starts with a clean layered architecture, but over time two cycles appear and one gets fixed:

```python
# Snapshot 1 (Jan) — clean, no cycles
#   api/views.py → services/orders.py → models/order.py   (one-way)

# Snapshot 2 (Feb) — developer adds a convenience import, creates cycle
#   services/orders.py  →  api/serializers.py   (new edge)
#   api/serializers.py  →  services/orders.py   (existing edge)
#   Cycle detected: (api.serializers, services.orders)

# Snapshot 3 (Mar) — second cycle introduced, first still present
#   models/user.py  →  services/auth.py     (new edge)
#   services/auth.py →  models/user.py      (existing edge)
#   Cycles: (api.serializers, services.orders), (models.user, services.auth)

# Snapshot 4 (Apr) — team fixes the first cycle via refactor
#   services/orders.py no longer imports api.serializers
#   Remaining cycle: (models.user, services.auth)
```

The analysis classifies each canonical cycle edge:

```
(api.serializers, services.orders):
  present_in: [snap2, snap3]  →  first_idx=1, last_idx=2
  in_first=False, in_last=False  →  "transient"

(models.user, services.auth):
  present_in: [snap3, snap4]  →  first_idx=2, last_idx=3
  in_first=False, in_last=True  →  "introduced"

cycle_count_timeline: [0, 1, 2, 1]
```

**Output**: One `"introduced"` cycle (`models↔services.auth`) — still present and needs attention. One `"transient"` cycle (`api↔services`) — appeared and was cleaned up mid-history. The `cycle_count_timeline` shows the team is net-breaking cycles (peak of 2, now down to 1).

#### Known Limitations

- Cycle detection is capped at `limit=100` in `graph.find_circular_dependencies()`. In highly cyclic codebases, not all cycles are tracked.
- Canonicalization uses sorted-tuple, which treats `A→B` and `B→A` as the same cycle. Multi-node cycles (`A→B→C→A`) are only represented as pairwise edges from the cycle detector output, so the full cycle topology is lost.
- Renames break cycle identity (same as hotspot velocity).

---

### 3.4 Structural Reverts (P1)

**Purpose**: Which cross-package edges were added, removed, and re-added — indicating design oscillation?

**File**: `cli/deep_history/analyses/structural_reverts.py`

#### Calculation Logic

```python
# Input: pre-computed EdgeProvenance from compute_edge_provenance()
# EdgeProvenance.gaps = List[(gap_start_commit, gap_end_commit)]
# A gap = contiguous run of absent snapshots bounded by present ones

# Algorithm: trivially simple — just filter provenance entries with gaps
for (src, tgt, etype), prov in edge_provenance.items():
    if prov.gaps:
        reverts.append(StructuralRevert(
            gap_count=len(prov.gaps),
            ...
        ))
reverts.sort(key=lambda r: (-r.gap_count, r.source_package))
```

The heavy lifting is in `compute_edge_provenance()` (in `snapshot.py`):

```python
# For each snapshot in chronological order:
#   For each (src_pkg, tgt_pkg, edge_type) with count > 0:
#     Record first_seen, update last_seen, increment lifespan
#
# Gap detection (_detect_gaps):
#   Walk history[] = [(commit_hash, present: bool), ...]
#   If !present AND was_previously_present → gap_start
#   If present AND in_gap → gap_end, record (gap_start, gap_end)
```

#### Inputs → Outputs

| Input | Source |
|-------|--------|
| `edge_provenance` | `Dict[(src_pkg, tgt_pkg, edge_type), EdgeProvenance]` from `compute_edge_provenance()` |

| Output | Type |
|--------|------|
| `StructuralRevert` | `{source_package, target_package, edge_type, gap_count, gaps[], lifespan_commits, is_current}` |
| `StructuralRevertResult` | `{reverts[], total_revert_count, edges_with_gaps}` |

#### Thresholds and Classifications

None — any edge with `len(gaps) >= 1` is a structural revert. Sorted by gap count descending.

#### Concrete Example

A team keeps flip-flopping on whether `api/` should import directly from `utils/cache.py` or go through `services/`:

```
Snapshot timeline for edge (api, utils, imports):

  Snap1(Jan)  Snap2(Feb)  Snap3(Mar)  Snap4(Apr)  Snap5(May)  Snap6(Jun)
  present     present     ABSENT      present     ABSENT      present
                          ↑ gap 1                 ↑ gap 2
```

What happened in the codebase:
```python
# Jan–Feb: api/views.py imports utils.cache directly
from utils.cache import get_cached_user

# Mar: Team refactors — removes direct import, routes through services
from services.user_service import get_user   # uses cache internally

# Apr: Deadline pressure — developer re-adds direct cache import for perf
from utils.cache import get_cached_user      # "temporary" shortcut

# May: Code review catches it, removes it again

# Jun: Different developer adds it back for a new endpoint
from utils.cache import invalidate_cache     # different function, same edge
```

The analysis detects:
```
StructuralRevert:
  source_package: "api"
  target_package: "utils"
  edge_type:      "imports"
  gap_count:      2           ← removed and re-added twice
  gaps:           [(snap2→snap3), (snap4→snap5)]
  lifespan:       6 commits
  is_current:     True        ← still present in latest snapshot
```

**Output**: This edge appears near the top of the reverts list (sorted by `gap_count` descending). Two gaps means the team tried to remove this dependency twice and it came back both times — a strong signal of design oscillation. Either the `api→utils` path needs to be formally accepted, or the team needs to enforce the `api→services→utils` layering with a lint rule.

#### Known Limitations

- Gap detection operates at package granularity (directory paths), not individual symbol pairs. A package pair that oscillates due to unrelated edges will all show gaps.
- Sampling resolution determines gap detection sensitivity. If `min_interval_days=7`, gaps shorter than 7 days are invisible.

---

### 3.5 Boundary Stability (P1)

**Purpose**: How old and stable are the cross-package dependency boundaries?

**File**: `cli/deep_history/analyses/boundary_stability.py`

#### Calculation Logic

```python
# Step 1: Aggregate EdgeProvenance by boundary (src_pkg, tgt_pkg)
# A "boundary" = unique package pair across all edge types
for (src, tgt, etype), prov in edge_provenance.items():
    boundary_data[(src, tgt)].edge_types.add(etype)
    boundary_data[(src, tgt)].max_lifespan = max(existing, prov.lifespan_commits)
    if prov.gaps:
        boundary_data[(src, tgt)].has_gaps = True

# Step 2: Compute total_edge_count from latest snapshot
for (src, tgt, etype, count) in last_snapshot.metrics.typed_edge_matrix:
    boundary_data[(src, tgt)].total_edge_count += count

# Step 3: Classify
present_since_first = (first_seen_commit == first_timeline_commit)

if has_gaps:                                                      → "volatile"
if present_since_first AND total_edge_count >= load_bearing_threshold: → "load_bearing"
if present_since_first:                                           → "established"
else:                                                             → "recent"
```

#### Inputs → Outputs

| Input | Source |
|-------|--------|
| `edge_provenance` | Same as structural reverts |
| `snapshots[0].commit_hash` | Used to determine "present since first" |
| `snapshots[-1].metrics.typed_edge_matrix` | For latest edge counts |

| Output | Type |
|--------|------|
| `BoundaryAge` | `{source/target_package, first/last_seen_commit, lifespan, edge_types, total_edge_count, classification}` |
| `BoundaryStabilityResult` | `{boundaries[], load_bearing/established/recent/volatile counts}` |

#### Thresholds and Classifications

| Tier | Condition |
|------|-----------|
| `volatile` | `has_gaps == True` (any edge on this boundary had a structural revert) |
| `load_bearing` | `present_since_first AND total_edge_count >= 5` (configurable `load_bearing_threshold`) |
| `established` | `present_since_first AND total_edge_count < 5` |
| `recent` | NOT present in first snapshot |

#### Concrete Example

A project has been sampled across 6 snapshots. Consider three package boundaries:

```python
# Boundary 1: models → utils  (core DB models import validation helpers)
#   Present in: snap1, snap2, snap3, snap4, snap5, snap6  (all 6)
#   Edge types: {imports}
#   total_edge_count in latest snapshot: 12
#   No gaps
#   → present_since_first=True, has_gaps=False, edges≥5  →  "load_bearing"

# Boundary 2: api → services  (API layer delegates to service layer)
#   Present in: snap1, snap2, snap3, snap4, snap5, snap6  (all 6)
#   Edge types: {imports, calls}
#   total_edge_count in latest snapshot: 3
#   No gaps
#   → present_since_first=True, has_gaps=False, edges<5  →  "established"

# Boundary 3: api → utils  (the flip-flopping edge from §3.4)
#   Present in: snap1, snap2, snap4, snap6  (with gaps at snap3 and snap5)
#   Edge types: {imports}
#   total_edge_count in latest snapshot: 2
#   has_gaps = True
#   → has_gaps=True  →  "volatile"  (checked first, overrides other tiers)

# Boundary 4: services → notifications  (added 2 months ago)
#   Present in: snap4, snap5, snap6 only
#   Edge types: {imports}
#   total_edge_count: 4
#   → present_since_first=False  →  "recent"
```

**Output**:
```
BoundaryStabilityResult:
  load_bearing:  1  (models→utils — core plumbing, do not break)
  established:   1  (api→services — stable but lightweight)
  recent:        1  (services→notifications — new, watch for churn)
  volatile:      1  (api→utils — design oscillation, needs resolution)
```

The `"load_bearing"` boundaries are the ones that would break the application if removed — they carry 5+ edges and have been present since the earliest snapshot. The `"volatile"` boundary is a red flag: its gaps mean the team has repeatedly added and removed this dependency.

#### Known Limitations

- `load_bearing_threshold=5` is a default, not calibrated to repo size.
- "Present since first" means first *sampled* snapshot, not necessarily the repo's true first commit. If `--last-n-commits` truncates history, the "first" shifts.
- A boundary that is volatile on one edge type but stable on others is classified as volatile for the entire boundary.

---

### 3.6 Symbol Stability (P1)

**Purpose**: Which symbols are the structural load-bearing infrastructure of the codebase?

**File**: `cli/deep_history/analyses/symbol_stability.py`

#### Calculation Logic

```python
# Step 1: Collect hotspot_symbols from all snapshots, normalize IDs
for snap in valid_snapshots:
    for raw_sym, deg in snap.metrics.hotspot_symbols:
        canonical = normalize_symbol_id(raw_sym)

# Step 2: For each canonical symbol, build presence + in-degree series
snapshots_present = len([map for map in normalized_maps if canonical in map])
presence_ratio = snapshots_present / total_snapshots

mean_deg = statistics.mean(present_degrees)
variance = statistics.variance(present_degrees) if len >= 2 else 0.0

# Step 3: Stability score formula
normalized_variance = min(variance / (mean_deg ** 2), 1.0)
stability_score = presence_ratio * (1.0 - normalized_variance)
# Range: 0.0 (volatile) to 1.0 (perfectly stable)
# = 1.0 when present in ALL snapshots with ZERO variance

# Step 4: Tier classification
if stability_score >= 0.9 AND snapshots_present == total_snapshots: → "load_bearing"
if stability_score >= 0.7 AND snapshots_present > 0.75 * total:    → "established"
if stability_score >= 0.4:                                         → "moderate"
else:                                                              → "volatile"

# Step 5: Chesterton's Fence candidates
median_mean_in_degree = statistics.median([p.mean_in_degree for all profiles])
is_chesterton_candidate = (
    stability_score > 0.8
    AND mean_in_degree > median_mean_in_degree
    AND mean_in_degree >= min_chesterton_in_degree  # default 10
)
```

#### Inputs → Outputs

| Input | Source |
|-------|--------|
| `snapshots[].metrics.hotspot_symbols` | Top-100 by in-degree at each snapshot |

| Output | Type |
|--------|------|
| `SymbolStabilityProfile` | `{symbol_id, display_name, presence_ratio, in_degrees[], stability_score, tier, is_chesterton_candidate}` |
| `SymbolStabilityResult` | `{load_bearing[], established[], moderate[], volatile[], chesterton_candidates count, load_bearing_by_project}` |

#### Thresholds and Classifications

| Tier | `stability_score` | `snapshots_present` |
|------|-------------------|---------------------|
| `load_bearing` | `>= 0.9` | `== total_snapshots` (every single one) |
| `established` | `>= 0.7` | `> 75%` of total |
| `moderate` | `>= 0.4` | any |
| `volatile` | `< 0.4` | any |

**Chesterton's Fence**: `stability_score > 0.8 AND mean_in_degree > median AND mean_in_degree >= 10`

#### Concrete Example

Consider three symbols tracked across 5 snapshots in a web application:

```python
# Symbol 1: models.base/BaseModel#save()  — core ORM method
#   Present in:  5/5 snapshots
#   In-degrees:  [28, 29, 28, 30, 29]
#   mean = 28.8,  variance = 0.7
#   normalized_variance = 0.7 / 28.8² = 0.0008
#   presence_ratio = 5/5 = 1.0
#   stability_score = 1.0 × (1.0 − 0.0008) = 0.999  →  "load_bearing"
#   mean_in_degree (28.8) > median (15.0) AND ≥ 10  →  Chesterton's Fence candidate ✓

# Symbol 2: services.email/send_notification()  — notification helper
#   Present in:  4/5 snapshots (absent in snap3 — briefly inlined)
#   In-degrees:  [8, 10, -, 14, 15]   (only when present)
#   mean = 11.75,  variance = 9.58
#   normalized_variance = 9.58 / 11.75² = 0.069
#   presence_ratio = 4/5 = 0.8
#   stability_score = 0.8 × (1.0 − 0.069) = 0.745  →  "established"
#   Not Chesterton's: stability_score < 0.8

# Symbol 3: api.experimental/beta_handler()  — experimental endpoint
#   Present in:  2/5 snapshots (appeared in snap4, present in snap5)
#   In-degrees:  [-, -, -, 3, 5]
#   mean = 4.0,  variance = 2.0
#   normalized_variance = 2.0 / 4.0² = 0.125
#   presence_ratio = 2/5 = 0.4
#   stability_score = 0.4 × (1.0 − 0.125) = 0.35  →  "volatile"
```

**Output**: `BaseModel#save()` is flagged as both `"load_bearing"` and a **Chesterton's Fence candidate** — meaning it's a highly stable, highly depended-upon symbol that should not be modified without understanding its full impact. If a PR touches this method, the analysis warns: *"this symbol has been structurally central for the entire sampled history."*

#### Known Limitations

- Docstring explicitly notes: *"symbol stability breaks on package renames"* — same `normalize_symbol_id()` limitation.
- Only symbols in any snapshot's top-100 are tracked. A symbol with in-degree 5 that is rock-solid for 2 years is invisible.
- The carry-forward note in the module docstring: *"The warning system consumes this data later — NOT part of the current implementation."*

---

### 3.7 Coupling Concentration (P2)

**Purpose**: Are there "god objects" that concentrate a disproportionate share of incoming dependencies?

**File**: `cli/deep_history/analyses/coupling_concentration.py`

#### Calculation Logic

```python
# Step 1: Load FULL GRAPHS for first and last snapshots (2 graph loads)
first_graph = graph_loader(first_snap.commit_hash[:12])
last_graph  = graph_loader(last_snap.commit_hash[:12])

# Step 2: Analyze last graph
for edge in edges:
    if edge.type == "contains":
        contains_counts[edge.source] += 1   # parent contains child
    else:
        in_degrees[edge.target] += 1        # real dependency

# Step 3: For each symbol in last graph
ratio = in_degree / total_edges_last   # concentration ratio
# Filter: ratio >= concentration_threshold (0.3) OR in_degree >= 20

# Step 4: Classify trend via first-vs-last (NOT OLS — only 2 data points)
if first_deg > 0 and last_deg >= first_deg * 1.5:  → "growing"
if first_deg > 0 and last_deg <= first_deg * 0.7:  → "shrinking"
else:                                               → "stable"
```

#### Inputs → Outputs

| Input | Source |
|-------|--------|
| `graph_loader(commit_prefix)` | Loads `*.graph.json.gz` from cache |
| Full serialized graph (nodes + edges) | Two loads: first snapshot, last snapshot |

| Output | Type |
|--------|------|
| `GodObjectCandidate` | `{symbol, file_path, in_degree_first/last, delta, contains_count, concentration_ratio, trend}` |
| `CouplingConcentrationResult` | `{candidates[], total_candidates, snapshot_count}` |

#### Thresholds and Classifications

| Criterion | Value |
|-----------|-------|
| Candidate inclusion | `concentration_ratio >= 0.3 OR in_degree >= 20` |
| Trend: `growing` | `last_deg >= first_deg * 1.5` |
| Trend: `shrinking` | `last_deg <= first_deg * 0.7` |
| Max returned | `top_n = 10` |

#### Concrete Example

A Django project has 80 total dependency edges in its latest snapshot. The full graph is loaded for the first and last snapshots:

```python
# Last snapshot — full graph edges (simplified):
#   models/user.py::User           ← imported by 28 other symbols
#   utils/http.py::make_request    ← imported by 6 other symbols
#   services/orders.py::OrderService ← imported by 5 other symbols
#   ... 41 other symbols with 1-3 edges each

# Also in the graph: "contains" edges (structural, not real deps)
#   models/__init__.py  --contains-->  models/user.py::User
#   models/__init__.py  --contains-->  models/order.py::Order
```

The analysis computes for the `User` class:

```
symbol:             models.user/User
in_degree_last:     28          (real dependency edges only, excludes "contains")
total_edges_last:   80
concentration_ratio: 28 / 80 = 0.35  →  ≥ 0.30 threshold  →  candidate!
contains_count:      0          (User is a leaf, not a container)

# Compare with first snapshot:
in_degree_first:    18
delta:              28 − 18 = +10
trend:              28 ≥ 18 × 1.5 (27)?  →  Yes  →  "growing"
```

**Output**:
```
GodObjectCandidate:
  symbol:              models.user/User
  concentration_ratio: 0.35   ← 35% of all edges point here
  in_degree:           18 → 28 (+10)
  trend:               "growing"
```

**Interpretation**: `User` concentrates 35% of all dependency edges and is *growing* — a classic god object pattern. Nearly every feature touches it. The team should consider splitting it (e.g., extract `UserProfile`, `UserPreferences`) before it becomes even harder to refactor. By contrast, `make_request` with 6/80 = 0.075 ratio doesn't meet the 0.30 threshold and is not flagged.

#### Known Limitations

- Only compares first and last snapshot (2 points). No OLS regression — a symbol that spiked mid-history then returned to baseline looks "stable".
- `concentration_ratio` uses `total_edges` including structural edges. A codebase with many `contains` edges dilutes the ratio.
- Skipped entirely in `--lightweight` mode because it requires graph loads.

---

### 3.8 Inheritance Impact (P2)

**Purpose**: How large is the blast radius of base method changes through override chains?

**File**: `cli/deep_history/analyses/inheritance_impact.py`

#### Calculation Logic

```python
# Step 1: Load FULL GRAPHS for first and last snapshots (same as coupling_concentration)
# Step 2: Extract override chains
for edge in graph.edges:
    if edge.dependency_type == "overrides":
        chains[edge.target].append(edge.source)
        # edge.target = base method, edge.source = overriding method

# Step 3: Compute metrics per base method
first_count = len(first_chains.get(base_method, []))
last_count  = len(last_chains.get(base_method, []))
delta = last_count - first_count
multiplier = float(last_count)  # how many implementations per interface

# Filter: only report where max(first_count, last_count) >= min_overrides (4)

# Step 4: Classify trend (same logic as coupling_concentration)
if first_count > 0 and last_count > first_count:  → "growing"
if first_count > 0 and last_count < first_count:  → "shrinking"
else:                                              → "stable"
```

#### Inputs → Outputs

| Input | Source |
|-------|--------|
| `graph_loader(commit_prefix)` | Same as coupling concentration |
| `overrides` edges in full graph | From `DependencyTracker` with `emit_structural_edges=True` |

| Output | Type |
|--------|------|
| `InheritanceChainMetrics` | `{base_method, base_class, file_path, override_count_first/last, delta, multiplier, trend}` |
| `InheritanceImpactResult` | `{chains[], total_override_methods_first/last, max/avg_multiplier, python_only=True}` |

#### Thresholds and Classifications

| Criterion | Value |
|-----------|-------|
| Minimum to report | `min_overrides = 4` (in either first or last snapshot) |
| Trend: `growing` | `last_count > first_count` (any increase) |
| Trend: `shrinking` | `last_count < first_count` |

#### Concrete Example

A payment processing system defines a base class with a `process()` method that various payment providers override:

```python
# payments/base.py
class PaymentProcessor:
    def process(self, amount: Decimal) -> Receipt:
        """Base method — overridden by every provider."""
        raise NotImplementedError

# First snapshot (Jan) — 3 providers:
# payments/stripe.py     class StripeProcessor(PaymentProcessor):  def process(...)
# payments/paypal.py     class PaypalProcessor(PaymentProcessor):  def process(...)
# payments/square.py     class SquareProcessor(PaymentProcessor):  def process(...)

# Last snapshot (Jun) — 2 new providers added:
# payments/crypto.py     class CryptoProcessor(PaymentProcessor):  def process(...)
# payments/invoice.py    class InvoiceProcessor(PaymentProcessor): def process(...)
```

The graph's `overrides` edges look like:
```
StripeProcessor#process  --overrides-->  PaymentProcessor#process
PaypalProcessor#process  --overrides-->  PaymentProcessor#process
SquareProcessor#process  --overrides-->  PaymentProcessor#process
CryptoProcessor#process  --overrides-->  PaymentProcessor#process   (last snapshot only)
InvoiceProcessor#process --overrides-->  PaymentProcessor#process   (last snapshot only)
```

The analysis computes:
```
InheritanceChainMetrics:
  base_method:          PaymentProcessor#process
  base_class:           PaymentProcessor
  file_path:            payments/base.py
  override_count_first: 3
  override_count_last:  5
  delta:                +2
  multiplier:           5.0   ← changing process() cascades to 5 implementations
  trend:                "growing"  (5 > 3)

# Passes min_overrides filter (max(3, 5) = 5 ≥ 4)
```

**Output**: `PaymentProcessor#process` is flagged as a `"growing"` override chain with multiplier 5.0. If someone changes the `process()` signature (e.g., adds a `currency` parameter), they must update 5 subclasses — and that number is increasing. This warns reviewers: *"this base method's blast radius is expanding; consider whether the interface is stable enough, or if the new providers should use composition instead of inheritance."*

#### Known Limitations

- **Python-only**. The `overrides` edge type is only emitted by the Python tree-sitter enrichment pass. TypeScript overrides are not tracked.
- Like coupling concentration, only compares first vs last snapshot (no OLS).
- `multiplier` is just `last_count`, not a ratio. A base method with 4 overrides has multiplier 4.0. This is a count, not a proportional metric.

---

## 4. Data Flow Sequence Diagram

> **Question answered**: What calls what during `portcullis analyze --repo . --deep-history`?

```mermaid
sequenceDiagram
    participant CLI as portcullis_analyze.py
    participant Gate as gate.py::main()
    participant Runner as runner.py
    participant Git as subprocess(git)
    participant Sampler as sampler.py
    participant Cache as snapshot_metrics/*.gz
    participant WT as WorktreeManager
    participant SCIP as PythonSCIPExtractor
    participant Track as DependencyTracker
    participant Snap as snapshot.py
    participant Report as report.py
    participant Analyses as 8 analysis modules

    CLI->>Gate: asyncio.run(main())
    Gate->>Gate: build_parser(), parse_args()
    Gate->>Gate: _find_repo_root()
    Gate->>Gate: detect_layout()

    Note over Gate: --deep-history branch

    Gate->>Runner: run_snapshot_pipeline(repo_path, config)

    Runner->>Git: git log --format=%H|%aI|%an|%s|%p --all
    Git-->>Runner: List[CommitInfo] (chronological)

    Runner->>Git: git diff --shortstat per commit
    Git-->>Runner: files_changed counts

    Runner->>Sampler: sample_commits(all_commits, SamplingConfig)
    Note over Sampler: Bucket selection with<br/>recency_bias=0.6,<br/>min_interval=7d
    Sampler-->>Runner: sampled: List[CommitInfo]

    loop For each sampled commit
        Runner->>Cache: load_snapshot_metrics(cache_dir, hash)
        alt Cache hit
            Cache-->>Runner: GraphSnapshot (metrics only)
        else Cache miss
            Runner->>WT: checkout(commit_hash)
            WT->>Git: git worktree add --detach
            Git-->>WT: worktree_path

            Runner->>SCIP: index_repository(worktree_path)
            SCIP-->>Runner: Index {documents[], occurrences[]}

            Runner->>Track: _build_graph_from_index(merged_index)
            Note over Track: emit_structural_edges=True<br/>→ CONTAINS + OVERRIDES edges
            Track-->>Runner: RustworkxDependencyGraph

            Runner->>Snap: extract_metrics(graph)
            Note over Snap: Counts, hotspots(top 100),<br/>cycles(limit 100),<br/>typed_edge_matrix,<br/>inheritance stats
            Snap-->>Runner: SnapshotMetrics

            Runner->>Snap: save_graph_atomic(graph.json.gz)
            Runner->>Snap: save_snapshot_metrics(metrics.json.gz)
            Runner->>WT: force_cleanup_all()
            Note over Runner: del graph (D1: release memory)
        end
    end

    Runner->>Snap: compute_edge_provenance(all_snapshots)
    Note over Snap: Track first/last seen,<br/>lifespan, gap detection<br/>per (src_pkg, tgt_pkg, type)
    Snap-->>Runner: Dict[..., EdgeProvenance]

    Runner-->>Gate: List[GraphSnapshot]
    Gate->>Gate: print_snapshot_summary()

    Gate->>Report: generate_report(snapshots, edge_provenance, graph_loader)

    Report->>Analyses: compute_hotspot_velocity(valid)
    Report->>Analyses: compute_coupling_drift(valid)
    Report->>Analyses: compute_cycle_evolution(valid)
    Report->>Analyses: compute_structural_reverts(edge_provenance)
    Report->>Analyses: compute_boundary_stability(valid, edge_provenance)
    Report->>Analyses: compute_symbol_stability(valid)

    alt Not --lightweight
        Report->>Analyses: compute_coupling_concentration(valid, graph_loader)
        Note over Analyses: Loads 2 graph.json.gz files
        Report->>Analyses: compute_inheritance_impact_drift(valid, graph_loader)
    end

    Report->>Report: _compute_health_verdict()
    Note over Report: Majority vote:<br/>coupling_drift + cycle_evolution + hotspot_velocity
    Report-->>Gate: DeepHistoryReport

    Gate->>Report: format_report_text(report)
    Gate->>CLI: print() + sys.exit(0)
```

---

## 5. Design Decisions

- **Epoch-based sampling over every-commit**: The sampler uses time-weighted buckets (`min_interval_days=7`) rather than analyzing every commit. A 5000-commit repo yields ~50 snapshots instead of 5000 graph builds. Each snapshot costs 10-60s of SCIP indexing + graph construction, making every-commit infeasible.

- **Recency bias (`0.6`)**: Bucket allocation uses `1 - (1-t)^exponent` where `exponent = 1 + bias * 2 = 2.2`. Recent history gets denser sampling because architectural changes that matter for PR review are more likely to be recent.

- **OLS regression over first-vs-last deltas**: Hotspot velocity and coupling drift use `calculate_slope()` across all snapshots instead of `last - first`. This is robust to endpoint jitter when the sampler picks different commits at different resolutions. Coupling concentration and inheritance impact still use first-vs-last because they only have 2 graph loads.

- **SCIP + tree-sitter hybrid instead of pure SCIP**: SCIP provides fully-qualified symbol IDs with cross-file resolution. Tree-sitter provides enclosing span information (which function owns line N). Neither alone is sufficient for mapping diff lines to symbol identities. The `symbol_mapper.py` three-tool strategy combines both.

- **Deterministic analysis over LLM-based validation**: All 7 finding analyzers and all 8 temporal analyses are deterministic (no LLM calls). The risk engine uses explicit multiplier tables. This ensures CI reproducibility — the same diff against the same graph always produces the same findings.

- **Metrics-only P0/P1 vs graph-loading P2**: P0 and P1 analyses operate on pre-computed `SnapshotMetrics` (scalars and small vectors stored in gzip JSON). P2 analyses (coupling concentration, inheritance impact) load full `graph.json.gz` files. This two-tier design lets `--lightweight` skip expensive graph loads while still providing 6 of 8 analyses.

- **Architecture health via majority vote**: The overall health verdict (`improving/degrading/stable`) is computed by polling three signals — coupling density trend, cycle balance (introduced vs broken), and hotspot acceleration ratio — then taking the majority. No single analysis can unilaterally declare "degrading".

- **Worktree-per-snapshot isolation**: Each historical snapshot is built in a dedicated git worktree, not by checking out commits in the main tree. This avoids polluting the working directory and allows (future) parallel worktree builds. Memory is explicitly released (`del graph; gc.collect()`) after each snapshot.

- **HEAD failure is fatal, start failure is a warning**: If the HEAD snapshot fails to build, analysis is aborted (`RuntimeError`). If the oldest-sampled snapshot fails, the window shifts forward and analysis proceeds. Rationale: all analyses need the current state as a reference point, but the exact start boundary is less critical.

- **Symbol normalization via version stripping**: `normalize_symbol_id()` replaces SCIP's version field (e.g., `1.0.0`, `0.1.91`) with the literal string `VERSION`. This merges symbols that are identical across commits but differ only in the package version that scip-python/scip-typescript embed.

- **Package identity from directory paths**: `_file_to_package_name()` uses the directory portion of the file path as the package name (e.g., `src/services/graph/foo.py` → `src/services/graph`). This avoids needing language-specific package resolution but means directory renames appear as package creation + deletion.

- **Cache-keyed by HEAD hash**: Normal-mode cache (`.portcullis/`) is invalidated when HEAD changes. Deep-history cache (`.historepo/deep_history/`) is per-commit and additive — new snapshots are added without invalidating old ones.

---

## 6. CLI Command Reference

**Entry point**: `historepo_ai/portcullis_analyze.py` (wraps `cli/gate.py::main()`)

### Standard Mode — Single-Diff Analysis

Runs the 7 deterministic analyzers against the current dependency graph and a diff.

```bash
# Analyze uncommitted changes against HEAD
python portcullis_analyze.py

# Analyze feature branch vs main
python portcullis_analyze.py --base main

# Analyze only staged changes (useful in pre-commit hooks)
python portcullis_analyze.py --staged

# Pipe in an external diff
cat pr-diff.patch | python portcullis_analyze.py --stdin

# Replay analysis on a historical commit (creates a temporary worktree)
python portcullis_analyze.py --replay HEAD~10
```

#### Standard Mode Flags

| Flag | Default | Description |
|------|---------|-------------|
| `--base REF` | `HEAD~1` | Base git ref for diff comparison |
| `--staged` | off | Analyze `git diff --cached` only |
| `--stdin` | off | Read diff from stdin instead of git |
| `--replay COMMIT` | — | Replay analysis at a historical commit |
| `--format {text,json}` | `text` | Output format |
| `--fail-on {critical,high,medium,low,info}` | `high` | Exit code 1 if findings at/above this severity |
| `--rebuild` | off | Force-rebuild SCIP index and graph (ignore cache) |
| `--no-cache` | off | Skip all cache reads and writes |
| `--repo PATH` | auto-detect | Explicit repository root path |
| `--scip-file PATH` | — | Use a pre-built `.scip` file (skip SCIP indexing) |
| `-v, --verbose` | off | Enable debug logging |

### Deep History Mode — Temporal Analysis

Samples commits across the repository's history, builds a dependency graph snapshot at each, and runs the 8 temporal analyses (§3.1–3.8).

```bash
# Default: sample up to 50 snapshots, 7-day minimum interval
python portcullis_analyze.py --deep-history

# Tighter sampling: 30 snapshots, 14-day intervals
python portcullis_analyze.py --deep-history --max-snapshots 30 --min-interval-days 14

# Scope to recent history only
python portcullis_analyze.py --deep-history --last-n-commits 500

# Dry-run: preview which commits will be sampled without building anything
python portcullis_analyze.py --deep-history --dry-run

# Skip graph-loading analyses (P2) for speed — runs 6 of 8 analyses
python portcullis_analyze.py --deep-history --lightweight

# Run a single named analysis
python portcullis_analyze.py --deep-history --analysis hotspot_velocity

# JSON output for CI integration
python portcullis_analyze.py --deep-history --format json
```

#### Deep History Flags

| Flag | Default | Description |
|------|---------|-------------|
| `--deep-history` | off | **Enable** temporal snapshot pipeline |
| `--max-snapshots N` | `50` | Maximum snapshots to build |
| `--min-interval-days N` | `7` | Minimum days between sampled commits |
| `--last-n-commits N` | all | Only consider the most recent N commits |
| `--dry-run` | off | Print sampling plan without building snapshots |
| `--lightweight` | off | Skip graph-dependent analyses (§3.7, §3.8) |
| `--analysis NAME` | all | Run only this analysis (e.g. `coupling_drift`, `cycle_evolution`) |

#### Valid `--analysis` Names

| Name | Section | Priority |
|------|---------|----------|
| `hotspot_velocity` | §3.1 | P0 |
| `coupling_drift` | §3.2 | P0 |
| `cycle_evolution` | §3.3 | P0 |
| `structural_reverts` | §3.4 | P1 |
| `boundary_stability` | §3.5 | P1 |
| `symbol_stability` | §3.6 | P1 |
| `coupling_concentration` | §3.7 | P2 (requires graph load) |
| `inheritance_impact` | §3.8 | P2 (requires graph load) |

### Exit Codes

| Code | Meaning |
|------|---------|
| `0` | Pass — no findings at or above `--fail-on` severity |
| `1` | Fail — findings at or above the threshold |
| `2` | Error — bad arguments, missing index, or crash |

### Cache Locations

| Mode | Path | Invalidation |
|------|------|-------------|
| Standard | `.portcullis/` (`graph.json`, `index.pkl`, `HEAD_HASH`) | When `HEAD` changes |
| Deep history | `.historepo/deep_history/` (per-commit gzipped snapshots) | Additive — old snapshots are reused |
