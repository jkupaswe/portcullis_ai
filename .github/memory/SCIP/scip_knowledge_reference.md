# SCIP Knowledge Reference

A conceptual reference document for understanding SCIP symbol parsing, cross-file dependency analysis, architectural health metrics, and the strategic vision for code topology intelligence.

---

## Table of Contents

1. [SCIP Symbol Fundamentals](#scip-symbol-fundamentals)
2. [Why SCIP Cannot Handle Cross-File Dependencies](#why-scip-cannot-handle-cross-file-dependencies)
3. [Understanding `local N` Symbols](#understanding-local-n-symbols)
4. [The Hybrid Architecture Rationale](#the-hybrid-architecture-rationale)
5. [Pre-Computed Index Pattern](#pre-computed-index-pattern)
6. [Temporal Cross-File Analysis](#temporal-cross-file-analysis)
7. [Architectural Vitals](#architectural-vitals)
8. [Calibrated Baseline & Golden Zone](#calibrated-baseline--golden-zone)
9. [The Gatekeeper Loop](#the-gatekeeper-loop)
10. [The RLAF Framing](#the-rlaf-framing)
11. [Storage & Runtime Architecture](#storage--runtime-architecture)
12. [Multi-Language Scalability](#multi-language-scalability)
13. [Common Pitfalls](#common-pitfalls)
14. [Key Implementation Files & Tests](#key-implementation-files--tests)

---

## SCIP Symbol Fundamentals

### What is a SCIP Symbol ID?

SCIP (Source Code Intelligence Protocol) uses fully-qualified symbol IDs that encode:
- Language and indexer info
- Package/module path
- Symbol type (via suffix patterns)
- Symbol name

**Example Structure**:
```
scip-python python . 1.0.0 services.compression/CompressionEngine#compress().
│          │      │ │     │                    │                 │
│          │      │ │     │                    │                 └─ Method suffix
│          │      │ │     │                    └─ Class#Method
│          │      │ │     └─ Module path
│          │      │ └─ Version
│          │      └─ Package manager
│          └─ Language
└─ Scheme
```

### Symbol Type Determination

The symbol type is encoded in the **suffix pattern**, not the name:

| Suffix Pattern | Type | Example |
|----------------|------|---------|
| Ends with `/` | MODULE | `services.compression/` |
| Ends with `#` (no `()`) | CLASS | `CompressionEngine#` |
| Ends with `().` (no `#`) | FUNCTION | `health_check().` |
| Has `#` AND ends with `().` | METHOD | `#compress().` |
| Has `#`, ends with `.`, no `()` | PROPERTY | `#status.` |
| Ends with `().(name)` | PARAMETER | `().(data)` |
| Starts with `local ` | LOCAL | `local 99` |

### Architectural vs Non-Architectural Symbols

For dependency analysis, only track **architectural** symbols:

| Track | Don't Track |
|-------|-------------|
| Module | Property |
| Class | Parameter |
| Function | Variable |
| Method | Local |

Properties and parameters are implementation details. Local variables are unresolved references.

---

## Why SCIP Cannot Handle Cross-File Dependencies

### The Core Limitation

SCIP requires a **buildable environment** to resolve symbols across files:
1. All dependencies must be installed
2. Correct Python/language version
3. Virtual environment properly configured
4. Type stubs available

### Historical Commits Don't Build

When analyzing git history:
- Dependencies change between commits
- Some commits have broken builds
- Package versions may no longer exist
- Build environment is ephemeral

### What SCIP CAN Do

Within a single file:
- Identify classes, methods, functions
- Provide qualified symbol IDs
- Track local definitions
- Handle imports (records them, doesn't resolve cross-file)

### What SCIP CANNOT Do Reliably

Across files:
- Resolve `CompressionEngine` to its definition file
- Track method call chains across modules
- Build full dependency graphs
- Trace inheritance hierarchies

---

## Understanding `local N` Symbols

### What Are They?

`local N` symbols (e.g., `local 99`, `local 142`) appear when SCIP cannot resolve a symbol to its qualified form.

### When They Appear

1. **Unresolved imports**: Package not installed
2. **Dynamic references**: `getattr()`, `importlib.import_module()`
3. **Type inference failures**: Complex patterns the indexer can't follow
4. **Missing type stubs**: Third-party library without type hints

### How to Handle Them

For architectural analysis:
- **Filter them out**: They're noise for dependency tracking
- **Don't treat as errors**: This is expected behavior
- **High `local N` counts** indicate unresolved dependencies

---

## The Hybrid Architecture Rationale

### Core Insight

Use **each tool for what it does best**:

| Tool | Strength | Use For |
|------|----------|---------|
| SCIP | Qualified symbol IDs | Disambiguation, type detection |
| Import Parsing | Which symbols a file imports | Scoping search |
| Ripgrep | Fast text search | Finding usages |
| Graph Analysis | Structural metrics | Cycles, depth, blast radius |

### The "Scope-Then-Search" Pattern

1. **Parse imports** in each file to build `{symbol: source_module}` map
2. **Query import map** to find files that import the target symbol
3. **Ripgrep only those files** for specific usage patterns

This reduces search space from O(n) to O(relevant files).

---

## Pre-Computed Index Pattern

### The Key Optimization

Do **all expensive work at index time**, not query time.

### Traditional Approach (Slow)

```
Query: "What calls CompressionEngine.compress?"

1. Parse all files for imports
2. Find files importing CompressionEngine
3. Ripgrep those files for .compress(
4. Return results

Time: O(files) per query
```

### Pre-Computed Approach (Fast)

```
Index Time (once per commit):
1. For each file: parse imports
2. For each import: ripgrep usages immediately
3. Store: dependency_index[symbol] = [locations]

Query Time:
1. dependency_index["CompressionEngine#compress()."]
2. Return pre-computed list

Time: O(1) per query
```

~8 queries make pre-computation worthwhile.

---

## Temporal Cross-File Analysis

### The Core Insight

**Static snapshots tell you WHO depends on a symbol. Temporal analysis tells you HOW those dependencies are EVOLVING.**

A single snapshot: "X has 5 callers"

Temporal analysis reveals:
- "X had 2 callers 20 commits ago, now has 12" → **Emerging hotspot**
- "X had 8 callers, now has 0" → **Dead code candidate**
- "X's caller count: 3→7→2→8→3" → **Oscillating API**

### Shallow History Approach

**Why "shallow"?** Analyzing full history is computationally prohibitive. Key insight: **recent trends matter more than ancient history**.

```python
LOOKBACK_DEPTH = 20  # commits (typically 2-4 weeks)
```

### Differential Indexing

The optimization that makes temporal analysis practical:

```
Naive:     20 commits × 500 files × 30ms = 5 minutes
Optimized: 20 commits × ~50 changed files × 30ms = 30 seconds
```

**Key insight**: Between commits, only ~10% of files change. Build each snapshot incrementally.

### Temporal Metrics

**Coupling Velocity**: Rate of change in cross-file callers (normalized slope)

**Trend Classification**:
- `increasing`: velocity > 0.1
- `decreasing`: velocity < -0.1
- `stable`: velocity near 0
- `oscillating`: frequent direction changes

**Emerging Hotspot Detection**:
```python
is_hotspot = velocity > 0.2 and current > initial * 1.5
```

**Dead Code Detection**:
```python
is_dead = recent_zero and had_callers_historically
```

---

## Architectural Vitals

### V1 Design Principle: Observe First, Enforce Later

**Ship the telescope before the laser.**

Making assertions requires user trust earned through accurate observation. V1 surfaces data; V2+ may enforce.

### V1 Enforcement Boundary

| Feature | V1 Behavior | Rationale |
|---------|-------------|-----------|
| **Cycles** | **ENFORCE** | Objectively problematic in any codebase |
| **Bedrock** | **OBSERVE** | Requires layer config we don't have |
| **Depth** | **OBSERVE** | Varies by architecture |
| **Blast radius** | **OBSERVE** | Varies by architecture |
| **Hotspots** | **OBSERVE** | Subjective interpretation |
| **Drift** | **OBSERVE** | Change ≠ degradation |

### Vitals Panel (V1)

```
┌─────────────────────────────────────────────────────────────────┐
│                    Architectural Vitals v1.4                     │
├─────────────────────────────────────────────────────────────────┤
│  CYCLES (Enforced)                                               │
│  ├── is_cycle_free: bool                                         │
│  ├── cycles: List[CycleInfo]                                     │
│  │   ├── size (determines severity)                              │
│  │   └── agent_fixable: bool                                     │
│  └── cycle_growth_trajectory (temporal)                          │
│                                                                  │
│  BEDROCK (Observed - No Judgment)                                │
│  ├── bedrock_files: List[BedrockFile]  # high in-degree          │
│  │   ├── in_degree, out_degree, internal_imports                 │
│  └── import_changes: List[Dict]  # temporal, no judgment         │
│                                                                  │
│  STRUCTURE (Observed - No Threshold)                             │
│  ├── max_depth: int  # raw number                                │
│  ├── avg_blast_radius: float  # raw number                       │
│  └── coupling_velocity (temporal)                                │
│                                                                  │
│  DRIFT (Observed - Raw Edge Changes Only)                        │
│  ├── total_edges_added, total_edges_removed, net_edge_delta      │
│  ├── files_with_new_imports: List[Dict]                          │
│  ├── files_with_removed_imports: List[Dict]                      │
│  └── high_impact_commits: List[Dict]                             │
└─────────────────────────────────────────────────────────────────┘
```

### Cycle Size as First-Class Metric

Cycle size fundamentally changes severity and remediation:

| Cycle Size | Severity | Agent Can Fix? | Action |
|------------|----------|----------------|--------|
| 2 | LOW | Yes | "Extract shared interface" |
| 3-5 | MEDIUM | Maybe | Warning + guidance |
| 6+ | HIGH | No | Human intervention |
| 10+ | CRITICAL | No | Architectural review |

**Key insight**: A size-2 cycle is a missing abstraction. A size-30 cycle is architectural entanglement that no agent can untangle.

### Bedrock Files (V1: Observation Only)

**Definition**: High in-degree files (many files import them).

**V1 surfaces data, not judgment:**

| V1 Output | NOT V1 |
|-----------|--------|
| "These 8 files are imported by 10+ others" | "These are your foundation" |
| "core/types.py imports: models.py, utils.py" | "This is pollution" |
| "core/types.py added import at commit abc" | "This broke layering" |

**The user draws conclusions. We provide the data.**

---

## Calibrated Baseline & Golden Zone

### The Core Principle

**Don't impose arbitrary rules. Learn thresholds from the repo's own history.**

Instead of "cycles are bad" (dogma), say "you had 0 cycles, now you have 1" (regression). That's defensible.

### Calibrated Baseline

```python
@dataclass
class RepositoryBaseline:
    avg_blast_radius: float
    max_observed_depth: int
    cycle_count_history: List[int]  # should be all zeros
    bedrock_files: Set[str]

    # Thresholds (baseline + tolerance)
    blast_radius_threshold: float  # avg + 1 std dev
    depth_threshold: int  # max_observed + 1
```

### The Golden Zone Concept

A healthy system lives in tension between **opposing metrics**:

| Metric | Pathology if Too Low | Pathology if Too High |
|--------|---------------------|----------------------|
| Coupling | Nano-service hell (1000 tiny files) | Monolith (everything depends on everything) |
| Depth | Flat spaghetti | Fragile deep chains |
| Cohesion | Scattered logic | God objects |

The **Golden Zone** is where all metrics are balanced. Single metrics get gamed; opposing metrics define healthy tension.

### Why This Matters

- **Defensible**: Based on repo's own history, not arbitrary rules
- **Adoption-friendly**: No arguments about what "good" means
- **Repository-specific**: Django app ≠ CLI tool ≠ library

---

## The Gatekeeper Loop

### Why Post-Hoc Validation?

System prompts are crowded. Agents reliably ignore ~30% of instructions. Pre-hoc constraints ("don't create cycles") get forgotten mid-task.

**Post-hoc validation** catches violations after the fact with specific, actionable feedback.

### The Loop

```
1. Agent submits diff
2. Portcullis calculates new Vitals
3. check_diff() compares to baseline
4. If violations:
   - Return actionable feedback
   - Agent retries (if fixable)
5. If clean: approved
```

### Actionable Feedback

Scores aren't helpful. "Blast radius increased" doesn't tell the agent what to do.

**Actionable**: "Move the `UserValidator` import from `core/types.py` to `api/validators.py`"

This is the hard part of the Gatekeeper Loop - generating specific remediation guidance.

### Size-Appropriate Feedback

```python
if cycle.size == 2:
    return "Extract shared interface - both files can import it"
elif cycle.size <= 5:
    return "Identify the weakest link - invert one import"
else:
    return "BLOCKED: Human intervention required"
```

---

## The RLAF Framing

### The Strategic Insight

> Agents know how to write *syntax* (code that runs), but they don't know *structure* (code that lasts).

Every AI coding tool optimizes for:
- Does it compile?
- Do tests pass?
- Does the user accept?

**None ask**: "Did this make the dependency graph worse?"

### Portcullis as Reward Function

If you can mathematically define "good structure," you become **the reward function for AI agents**.

This is RLAF (Reinforcement Learning from Automated Feedback) - not human feedback, but automated structural validation.

### The Vision Sequence

```
V1: Block bad code (Gatekeeper)
V2: Better blocking with retry loop
V3: Custom Golden Zones per repo
V5: "The Prettier of Architecture" - industry standard
```

**Reality check**: V2 is "better blocking." V5 is "industry standard." The standard body is a 5-year vision, not V2.

---

## Storage & Runtime Architecture

### Commit Graph Storage

Commit graphs are stored as gzip-compressed JSON:

```
~/.historepo/scip_indices/{repo_id}/temporal/commit_graphs/{commit[:12]}.graph.json.gz
```

### V1 Schema Overview

After V1, each commit graph contains:

```json
{
  "version": "1.0",
  "commit_sha": "abc123...",
  "timestamp": "2024-01-15T10:30:00Z",

  "file_graph": {
    "nodes": { "src/models/user.py": { "is_bedrock": true, "layer": 1 } },
    "edges": [{ "source": "auth.py", "target": "user.py", "weight": 5, "symbols": ["User"] }]
  },

  "vitals": {
    "cycles": [{ "files": ["a.py", "b.py"], "size": 2, "severity": "LOW" }],
    "max_depth": 3,
    "avg_fan_out": 2.1
  },

  "temporal": {
    "edges": { "auth.py->user.py": { "velocity": 0.0, "trend": "STABLE" } },
    "files": { "auth.py": { "is_hotspot": true } }
  },

  "drift": {
    "total_edges_added": 17,
    "total_edges_removed": 2,
    "net_edge_delta": 15,
    "files_with_new_imports": [{ "file": "auth.py", "imports_added": ["db.py"] }],
    "files_with_removed_imports": [{ "file": "legacy.py", "imports_removed": ["old.py"] }],
    "high_impact_commits": [{ "commit": "abc123", "edges_added": 12, "edges_removed": 2 }]
  },

  "baseline": {
    "avg_blast_radius": 3.2,
    "threshold_blast_radius": 4.3
  },

  "symbol_graph": { "...": "preserved for drill-down" }
}
```

### Schema Sections

| Section | Purpose |
|---------|---------|
| `file_graph` | Cross-file dependencies (aggregated from symbols) |
| `vitals` | Architectural health snapshot |
| `temporal` | Per-edge and per-file evolution metrics |
| `drift` | Raw edge changes over commit window (observation only) |
| `drift.total_edges_*` | Raw edge add/remove counts |
| `drift.files_with_*_imports` | Files that added/removed imports (split by direction) |
| `drift.high_impact_commits` | Commits with largest structural impact |
| `baseline` | Calibrated thresholds |
| `symbol_graph` | Original SCIP data (for drill-down) |

### Three-Tier Loading

```
Request Graph(commit)
       │
       ▼
1. LRU CACHE ─── Hit? ──► Return
       │ Miss
       ▼
2. DISK ─── Exists? ──► Decompress → Cache → Return
       │ Not found
       ▼
3. REBUILD from SCIP → Serialize → Cache → Return
```

### Key Components

| Component | Purpose |
|-----------|---------|
| `CommitGraphManager` | Orchestrates storage/retrieval |
| `IncrementalDependencyGraph` | `to_dict()`/`from_dict()` serialization |
| `RustworkxDependencyGraph` | Core graph with rustworkx backend |
| `SCIPStore` | Storage abstraction (gzip JSON) |

### Caching

- **LRU Cache**: Max 10 graphs in memory
- **Disk Format**: Gzip JSON (~70% size reduction)
- **Fallback**: Rebuild from SCIP index if not cached

---

## Multi-Language Scalability

### Core Algorithm is Language-Agnostic

The algorithm doesn't change:
1. Parse imports
2. Track variable assignments
3. Find usages
4. Detect cycles
5. Calculate structural metrics
6. Analyze trends across commits

### What Changes Per Language

**Import Parsing**:
- Python: `from x import Y`, `import x.y`
- TypeScript: `import { Y } from 'x'`
- Java: `import x.y.Y;`
- Go: `import "x/y"`

**Structural Patterns**:
- Cycle detection works on any DAG
- Depth calculation is universal
- Bedrock detection is universal

### Language Adapter Pattern

Each language implements:
```
parse_imports(content) → [ImportInfo]
get_instantiation_pattern(symbol) → regex
get_inheritance_pattern(symbol) → regex
```

---

## Common Pitfalls

### Pitfall 1: Regex-Based Type Detection

**Wrong**: Guessing symbol type from the name.

**Right**: Use SCIP suffix patterns to identify type deterministically.

### Pitfall 2: Query-Time Search

**Wrong**: Running ripgrep on every query.

**Right**: Pre-compute at index time for O(1) queries.

### Pitfall 3: Treating `local N` as Errors

**Wrong**: Failing when SCIP returns `local` symbols.

**Right**: Filter them out; expected for historical commits.

### Pitfall 4: Full-History Compute Trap

**Wrong**: Analyzing entire git history.

**Right**: Shallow history (20 commits) captures actionable trends.

### Pitfall 5: Re-Indexing Everything Per Commit

**Wrong**: Full repository scan for each historical commit.

**Right**: Differential indexing - only changed files + importers. 10x speedup.

### Pitfall 6: Arbitrary Thresholds

**Wrong**: "Cycles are bad" or "depth > 5 is bad"

**Right**: Calibrate thresholds from repo's own history. "You had 0 cycles, now you have 1."

### Pitfall 7: Single Metrics

**Wrong**: Optimizing for one metric (e.g., minimize coupling).

**Right**: Balance opposing metrics. The Golden Zone is the intersection.

### Pitfall 8: Pre-Hoc Instructions Only

**Wrong**: Telling agents "don't create cycles" in system prompt.

**Right**: Post-hoc validation with actionable feedback. Agents ignore 30% of instructions.

### Pitfall 9: Scores Without Guidance

**Wrong**: "Blast radius increased by 15%"

**Right**: "Move UserValidator import from core/types.py to api/validators.py"

### Pitfall 10: All Cycles Are Equal

**Wrong**: Treating size-2 and size-30 cycles the same.

**Right**: Size determines severity AND agent-fixability. Small cycles are missing abstractions; large cycles are architectural entanglement.

---

## Key Implementation Files & Tests

### Core Implementation Files

| Component | File | Path |
|-----------|------|------|
| **Main Graph** | `dependency_graph.py` | `historepo_ai/src/services/graph/` |
| **Incremental Graph** | `incremental_dependency_graph.py` | `historepo_ai/src/services/graph/` |
| **Graph Manager** | `commit_graph_manager.py` | `historepo_ai/src/services/graph/` |
| **Storage** | `scip_store.py` | `historepo_ai/src/storage/` |
| **Dependency Tracker** | `dependency_tracker.py` | `historepo_ai/src/services/temporal/` |
| **Temporal Service** | `temporal_scip_service.py` | `historepo_ai/src/services/temporal/` |
| **Models** | `temporal_schemas.py` | `historepo_ai/src/models/` |

### Critical Test Files

| Test File | Location | Coverage |
|-----------|----------|----------|
| `test_graph.py` | `historepo_ai/tests/` | Graph serialization, cycles, impact analysis |
| `test_incremental_graph.py` | `historepo_ai/tests/` | Incremental construction, deltas, CommitGraphManager |
| `test_scip_service.py` | `historepo_ai/tests/` | SCIPStore, storage operations |
| `test_temporal_intelligence.py` | `historepo_ai/tests/` | Schema serialization, dependency extraction |
| `test_scip_symbol_parser.py` | `historepo_ai/tests/` | Symbol type detection, architectural filtering |

### Validation Commands

```bash
# Core V1 validation
pytest historepo_ai/tests/test_graph.py::TestConversion -v
pytest historepo_ai/tests/test_incremental_graph.py::TestSerialization -v
pytest historepo_ai/tests/test_temporal_intelligence.py::TestTemporalSchemas -v

# Pre-merge checklist
pytest historepo_ai/tests/ -v --tb=short
```

### Feature Flag Pattern

```python
# Existing pattern in codebase
HAS_RUSTWORKX = True/False
HAS_CROSS_FILE_SEARCH = True

# Recommended for V1
ENABLE_V1_VITALS = True/False  # Gate new functionality
```

---

## Key Takeaways

1. **SCIP is for intra-file analysis**, not cross-file dependency resolution
2. **Symbol type is in the suffix**, not the name
3. **Pre-compute everything** at index time
4. **Shallow history (20 commits)** captures actionable trends
5. **Differential indexing** makes temporal analysis practical
6. **Calibrate from history**, don't impose arbitrary rules
7. **Opposing metrics define the Golden Zone**, not single metrics
8. **Post-hoc validation** beats pre-hoc instructions
9. **Cycle size determines severity** and agent-fixability
10. **V1: Observe first, enforce later** - only cycles are blocked; everything else is surfaced
11. **Ship the telescope before the laser** - earn trust through accurate observation
12. **Portcullis can be the reward function** for AI structural correctness

---

## Related Documents

- `cross_file_dependency_implementation_plan.md` - V1 implementation with Architectural Vitals
- `v5_code_topology_north_star.md` - Long-term vision document
- `type_first_parsing_implementation_plan.md` - SCIP symbol parsing implementation
- `cross_file_dependency_v1_workaround.md` - Original V1 workaround (agent-driven regex)
