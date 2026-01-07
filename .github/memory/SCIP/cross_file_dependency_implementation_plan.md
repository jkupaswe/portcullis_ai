# V1 Specification: Shallow-History Cross-File Dependency Index + Architectural Vitals

## Executive Summary

This document defines the **V1 implementation plan** for a temporal cross-file dependency tracking system with **Architectural Vitals** - a health scorecard that enables AI agents to understand and maintain structural quality.

**Core Value Proposition**:
1. **Temporal Intelligence**: Track how cross-file dependencies evolve to detect emerging hotspots, dead code, and architectural drift
2. **Calibrated Baselines**: Learn thresholds from repository history, not arbitrary rules
3. **Gatekeeper Loop**: Validate agent changes against structural constraints with actionable feedback

**The Key Insight**: Agents know how to write *syntax* (code that runs), but they don't know *structure* (code that lasts). Portcullis provides the missing feedback signal.

---

## Core Parameters

```python
# Temporal Analysis
LOOKBACK_DEPTH = 20           # commits to analyze
DRIFT_THRESHOLD = 1.5         # 50% increase triggers warning
DEAD_CODE_GRACE_COMMITS = 3   # must be zero for N commits to flag

# Cycle Severity Thresholds
CYCLE_SIZE_LOW = 2            # agent-fixable
CYCLE_SIZE_MEDIUM = 5         # potentially fixable
CYCLE_SIZE_HIGH = 10          # requires human review
```

---

## Table of Contents

1. [Problem Statement](#problem-statement)
2. [Architectural Vitals](#architectural-vitals)
3. [Calibrated Baseline](#calibrated-baseline)
4. [Cycle Size as First-Class Metric](#cycle-size-as-first-class-metric)
5. [The Gatekeeper Loop](#the-gatekeeper-loop)
6. [Data Structures](#data-structures)
7. [Temporal Analysis Engine](#temporal-analysis-engine)
8. [MCP Tools](#mcp-tools)
9. [Implementation Order](#implementation-order)
10. [Success Criteria](#success-criteria)
11. [Version Roadmap (V1-V5)](#version-roadmap)

---

## Problem Statement

### The Agent Structure Gap

Every AI coding tool optimizes for:
- Does it compile?
- Do tests pass?
- Does the user accept the suggestion?

**None of them ask**: "Did this make the dependency graph worse?"

SCIP indexing cannot reliably resolve cross-file dependencies for historical commits. But we can track:
- Import relationships (who imports what)
- Usage patterns (instantiation, method calls, inheritance)
- Structural metrics (cycles, depth, blast radius)

### Why Temporal Matters

A single snapshot tells you "X has 5 callers". Temporal analysis tells you:
- "X had 2 callers 20 commits ago and now has 12" → **emerging hotspot**
- "X had 8 callers 5 commits ago and now has 0" → **dead code candidate**
- "X's caller count oscillates: 3→7→2→8→3" → **unstable API**

### Why Calibrated Baselines Matter

Single metrics get gamed. Don't say "cycles are bad" (dogma). Say "you had 0 cycles, now you have 1" (regression). That's defensible.

---

## Architectural Vitals

The health scorecard for a repository - not a single score, but a **vitals panel**.

### V1 Design Principle: Observe First, Enforce Later

**V1 (Surface):** "Here are your foundational files and what they import."
**V2+ (After validation):** "This import looks like a layering violation."

Making assertions requires:
- Layer configuration (which we don't have)
- Heuristics that may not fit every codebase
- User trust that we've earned through accurate observation

**We haven't earned that trust yet. Ship the telescope before the laser.**

### V1 Enforcement Boundary

| Feature | V1 Behavior | Why |
|---------|-------------|-----|
| **Cycles** | **ENFORCE** - objective, block on detection | Objectively bad in any codebase |
| **Bedrock** | **OBSERVE** - surface data, user interprets | Requires layer config |
| **Depth** | **OBSERVE** - show number, no threshold | Varies by architecture |
| **Blast radius** | **OBSERVE** - show number, no threshold | Varies by architecture |
| **Hotspots** | **OBSERVE** - show trajectory, user decides | Subjective interpretation |
| **Drift** | **OBSERVE** - show what changed, user interprets | Change ≠ degradation |

Cycles are the **only thing we block in V1** because they're objectively problematic in any codebase. Everything else needs calibration.

### Vitals Panel (V1)

```
┌─────────────────────────────────────────────────────────────────┐
│                    Architectural Vitals v1.4                     │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  CYCLES (Enforced)                                               │
│  ├── is_cycle_free: bool                                         │
│  ├── cycles: List[CycleInfo]                                     │
│  │   ├── size: int                                               │
│  │   ├── severity: LOW | MEDIUM | HIGH | CRITICAL                │
│  │   └── agent_fixable: bool                                     │
│  ├── max_cycle_size: int                                         │
│  └── cycle_growth_trajectory: List[Dict]  # temporal             │
│                                                                  │
│  BEDROCK (Observed - No Judgment)                                │
│  ├── bedrock_files: List[BedrockFile]  # high in-degree files    │
│  │   ├── path: str                                               │
│  │   ├── in_degree: int  # files that import this                │
│  │   ├── out_degree: int  # internal imports                     │
│  │   └── internal_imports: List[str]  # what it imports          │
│  └── import_changes: List[Dict]  # temporal (no judgment)        │
│                                                                  │
│  STRUCTURE (Observed - No Threshold)                             │
│  ├── max_depth: int  # raw number                                │
│  ├── avg_blast_radius: float  # raw number                       │
│  └── coupling_velocity: float  # temporal                        │
│                                                                  │
│  DRIFT (Observed - Raw Edge Changes Only)                        │
│  ├── total_edges_added: int                                      │
│  ├── total_edges_removed: int                                    │
│  ├── net_edge_delta: int                                         │
│  ├── files_with_new_imports: List[Dict]                          │
│  ├── files_with_removed_imports: List[Dict]                      │
│  └── high_impact_commits: List[Dict]                             │
│                                                                  │
│  TEMPORAL SIGNALS (Observed)                                     │
│  ├── emerging_hotspots: List[Dict]                               │
│  ├── dead_code_candidates: List[Dict]                            │
│  └── oscillating_apis: List[Dict]                                │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### Bedrock Analysis (Observation Only)

```python
@dataclass
class BedrockFile:
    """A foundational file - surfaced, not judged."""
    path: str
    in_degree: int  # files that import this
    out_degree: int  # files this imports (internal only)
    external_imports: List[str]  # stdlib, packages (not counted)
    internal_imports: List[str]  # other repo files
    dependents: List[str]  # who relies on this file


@dataclass
class BedrockAnalysis:
    """Observational data about foundation files."""

    # The files (sorted by in_degree descending)
    bedrock_files: List[BedrockFile]

    # Temporal observations (no judgment)
    import_changes: List[Dict]  # "core/types.py added import of X at commit Y"

    def to_summary(self) -> str:
        """Human-readable summary - data, not judgment."""
        lines = ["## Foundation Files (High In-Degree)\n"]

        for bf in self.bedrock_files[:10]:
            lines.append(f"**{bf.path}**")
            lines.append(f"  - Imported by: {bf.in_degree} files")
            lines.append(f"  - Internal imports: {len(bf.internal_imports)}")
            if bf.internal_imports:
                lines.append(f"    - {', '.join(bf.internal_imports[:5])}")
            lines.append("")

        return "\n".join(lines)
```

### Drift Observation (What Changed Over the Window)

**V1 Simplification (Principal Engineer Assessment):**
- Removed: `coupling_delta`, `coupling_changers` (derived metrics, adds complexity)
- Removed: `file_count_delta` (not structural, just repo growth)
- Keep: Raw edge changes only

```python
@dataclass
class DriftObservation:
    """What changed over the commit window - raw edge changes only."""

    # Raw edge changes (the only structural truth)
    total_edges_added: int      # cross-file edges added in window
    total_edges_removed: int    # cross-file edges removed in window
    net_edge_delta: int         # total_edges_added - total_edges_removed

    # Files affected (split by direction)
    files_with_new_imports: List[Dict]      # files that added imports
    # Example: {"file": "auth.py", "imports_added": ["user.py", "db.py"]}

    files_with_removed_imports: List[Dict]  # files that removed imports
    # Example: {"file": "legacy.py", "imports_removed": ["old_utils.py"]}

    # Commits with largest structural impact
    high_impact_commits: List[Dict]
    # Example: {"commit": "abc123", "edges_added": 15, "edges_removed": 2, "message": "Add caching"}

    def to_summary(self) -> str:
        """Human-readable summary - data, not judgment."""
        lines = ["## Structural Drift (Over 20 Commits)\n"]

        lines.append(f"**Edge Changes:**")
        lines.append(f"  - Edges added: {self.total_edges_added}")
        lines.append(f"  - Edges removed: {self.total_edges_removed}")
        lines.append(f"  - Net delta: {self.net_edge_delta:+d}")
        lines.append("")

        if self.files_with_new_imports:
            lines.append(f"**Files with New Imports:** {len(self.files_with_new_imports)}")
            for f in self.files_with_new_imports[:5]:
                count = len(f.get('imports_added', []))
                lines.append(f"  - {f['file']}: +{count} imports")
            lines.append("")

        if self.files_with_removed_imports:
            lines.append(f"**Files with Removed Imports:** {len(self.files_with_removed_imports)}")
            for f in self.files_with_removed_imports[:5]:
                count = len(f.get('imports_removed', []))
                lines.append(f"  - {f['file']}: -{count} imports")
            lines.append("")

        if self.high_impact_commits:
            lines.append(f"**High-Impact Commits:**")
            for hc in self.high_impact_commits[:3]:
                lines.append(f"  - {hc['commit'][:8]}: +{hc['edges_added']} / -{hc['edges_removed']} edges")
            lines.append("")

        return "\n".join(lines)
```

### What We Surface vs What We DON'T Assert

| Data Point | V1 Output | NOT V1 (Future) |
|------------|-----------|-----------------|
| Bedrock files list | "These 8 files are imported by 10+ others" | "These are your foundation" |
| Their imports | "core/types.py imports: models.py, utils.py" | "This is pollution" |
| Temporal changes | "core/types.py added import of api/views.py at commit abc" | "This broke layering" |
| In-degree ranking | "Sorted by how many files depend on them" | "Risk score: 8.5" |
| Depth | "max_depth: 7" | "WARNING: depth is unhealthy" |
| Blast radius | "avg_blast_radius: 4.2" | "CRITICAL: blast radius too high" |
| **Drift: edge totals** | "+17 edges added, -2 removed (net +15)" | "Architecture is degrading" |
| **Drift: new imports** | "auth.py added imports: db.py, cache.py" | "auth.py is accumulating debt" |
| **Drift: removed imports** | "api.py removed import: legacy.py" | "Cleanup is good/bad" |
| **Drift: high-impact commits** | "abc123 added 12 edges (largest in window)" | "abc123 broke architecture" |

**The user draws conclusions. We provide the data.**

### Implementation (V1)

```python
@dataclass
class ArchitecturalVitals:
    """The health indicators for a repository."""

    # Cycles - ENFORCED (objective truth)
    is_cycle_free: bool
    cycles: List["CycleInfo"]
    max_cycle_size: int
    total_files_in_cycles: int

    # Bedrock - OBSERVED (no judgment in V1)
    bedrock_files: List[BedrockFile]  # high in-degree files, sorted
    bedrock_import_changes: List[Dict]  # temporal: what changed

    # Structure - OBSERVED (raw numbers, no status)
    max_depth: int
    avg_blast_radius: float

    # Drift - OBSERVED (what changed over window)
    drift: DriftObservation

    # Temporal Signals - OBSERVED
    coupling_velocity: float
    emerging_hotspots: List[Dict]
    dead_code_candidates: List[Dict]
    oscillating_apis: List[Dict]

    def to_agent_context(self) -> str:
        """Generate context string for agent system prompt.

        V1: Only cycles generate constraints. Everything else is informational.
        """
        constraints = []
        info = []

        # ENFORCEMENT: Cycles only
        if self.is_cycle_free:
            constraints.append(
                "CONSTRAINT: Repository is cycle-free. Do not introduce circular dependencies."
            )

        # OBSERVATION: Bedrock (informational, not enforced)
        if self.bedrock_files:
            top_bedrock = [bf.path for bf in self.bedrock_files[:5]]
            info.append(
                f"INFO: High in-degree files (foundation candidates): {', '.join(top_bedrock)}"
            )

        # OBSERVATION: Structure (informational)
        info.append(f"INFO: Max dependency depth: {self.max_depth}")
        info.append(f"INFO: Avg blast radius: {self.avg_blast_radius:.1f}")

        return "\n".join(constraints + info)

    def get_cycle_summary(self) -> Dict:
        """Summarize cycle health."""
        return {
            "cycle_free": self.is_cycle_free,
            "count": len(self.cycles),
            "max_size": self.max_cycle_size,
            "by_severity": {
                "LOW": len([c for c in self.cycles if c.severity == "LOW"]),
                "MEDIUM": len([c for c in self.cycles if c.severity == "MEDIUM"]),
                "HIGH": len([c for c in self.cycles if c.severity == "HIGH"]),
                "CRITICAL": len([c for c in self.cycles if c.severity == "CRITICAL"]),
            },
            "agent_fixable_count": len([c for c in self.cycles if c.agent_fixable])
        }

    def check_diff(self, new_vitals: "ArchitecturalVitals") -> List["Violation"]:
        """Check if a proposed change violates health constraints.

        V1: Only cycles are enforced. Bedrock/depth/blast radius are observed.
        """
        violations = []

        # ENFORCED: Check for NEW cycles
        old_cycle_files = {f for c in self.cycles for f in c.files}

        for cycle in new_vitals.cycles:
            cycle_files = set(cycle.files)
            if not cycle_files.issubset(old_cycle_files):
                violations.append(Violation(
                    type="CYCLE_INTRODUCED",
                    severity=cycle.severity,
                    message=generate_cycle_feedback(cycle),
                    auto_retry=cycle.agent_fixable
                ))

        # NOT ENFORCED IN V1:
        # - Bedrock "pollution" (we observe, user decides)
        # - Depth threshold (we observe, user decides)
        # - Blast radius threshold (we observe, user decides)

        return violations
```

---

## Calibrated Baseline

**Don't set arbitrary numbers.** Run Portcullis on the repo's history to determine *its specific* baseline.

```python
@dataclass
class RepositoryBaseline:
    """Calibrated norms from historical analysis."""

    # Calculated from shallow history
    avg_blast_radius: float
    max_observed_depth: int
    cycle_count_history: List[int]  # should be all zeros for cycle-free repos
    bedrock_files: Set[str]  # files that have never imported anything

    # Thresholds (baseline + tolerance)
    blast_radius_threshold: float  # avg + 1 std dev
    depth_threshold: int  # max_observed + 1

    @classmethod
    def from_shallow_history(
        cls,
        index: "ShallowHistoryCrossFileIndex"
    ) -> "RepositoryBaseline":
        """Calculate baseline from historical snapshots."""
        from statistics import mean, stdev

        blast_radii = []
        depths = []
        cycles = []

        for snapshot in index.snapshots.values():
            blast_radii.append(snapshot.avg_blast_radius())
            depths.append(snapshot.max_depth())
            cycles.append(len(snapshot.detect_cycles()))

        br_mean = mean(blast_radii) if blast_radii else 0
        br_std = stdev(blast_radii) if len(blast_radii) > 1 else 0

        return cls(
            avg_blast_radius=br_mean,
            max_observed_depth=max(depths) if depths else 0,
            cycle_count_history=cycles,
            bedrock_files=index.head_snapshot.find_bedrock_files(),
            blast_radius_threshold=br_mean + br_std,
            depth_threshold=(max(depths) if depths else 0) + 1
        )
```

### The "Golden Zone" Concept

A healthy system lives in tension between **opposing metrics**:

| Metric | Pathology if Too Low | Pathology if Too High |
|--------|---------------------|----------------------|
| Coupling | Nano-service hell (1000 tiny files) | Monolith (everything depends on everything) |
| Depth | Flat spaghetti | Fragile deep chains |
| Cohesion | Scattered logic | God objects |

The **Golden Zone** is the intersection where all metrics are balanced. The calibrated baseline defines this zone for each specific repository.

---

## Cycle Size as First-Class Metric

Cycle size fundamentally changes both severity and remediation strategy:

| Cycle Size | Severity | Agent Can Fix? | Action |
|------------|----------|----------------|--------|
| 2 | LOW | Yes | Prompt for fix: "Extract shared interface" |
| 3-5 | MEDIUM | Maybe | Warning + specific guidance |
| 6+ | HIGH | No | Hard block + human intervention required |
| 10+ | CRITICAL | Absolutely not | Architectural review triggered |

### Implementation

```python
@dataclass
class CycleInfo:
    """Detailed information about a dependency cycle."""
    files: List[str]
    size: int
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    agent_fixable: bool

    @classmethod
    def from_scc(cls, scc: List[str]) -> "CycleInfo":
        """Create from strongly connected component."""
        size = len(scc)

        if size <= 2:
            severity, fixable = "LOW", True
        elif size <= 5:
            severity, fixable = "MEDIUM", True
        elif size <= 10:
            severity, fixable = "HIGH", False
        else:
            severity, fixable = "CRITICAL", False

        return cls(
            files=scc,
            size=size,
            severity=severity,
            agent_fixable=fixable
        )


def generate_cycle_feedback(cycle: CycleInfo) -> str:
    """Generate size-appropriate feedback for cycle violations."""

    if cycle.size == 2:
        return (
            f"CYCLE DETECTED (Size 2 - Fixable): {cycle.files[0]} ↔ {cycle.files[1]}\n"
            f"SUGGESTION: Extract the shared dependency into a new module that both can import. "
            f"Consider creating an interface or moving common types to a shared location."
        )

    elif cycle.size <= 5:
        cycle_path = " → ".join(cycle.files) + f" → {cycle.files[0]}"
        return (
            f"CYCLE DETECTED (Size {cycle.size} - Potentially Fixable):\n"
            f"  {cycle_path}\n"
            f"SUGGESTION: Identify the weakest link in this chain. "
            f"Often one import can be inverted or replaced with dependency injection."
        )

    else:
        return (
            f"CRITICAL: Large cycle detected (Size {cycle.size}).\n"
            f"This requires architectural review - not fixable via automated refactoring.\n"
            f"Files involved: {', '.join(cycle.files[:5])}... and {cycle.size - 5} others.\n"
            f"BLOCKED: Human intervention required."
        )
```

### Temporal Signal: Cycle Growth

Track cycles that are **growing** over the commit window - a spreading infection:

```python
def detect_cycle_growth(self) -> List[Dict]:
    """Track cycles that are growing over the commit window."""
    growth_events = []

    for i in range(1, len(self.snapshots)):
        prev = self.snapshots[i-1]
        curr = self.snapshots[i]

        for cycle in curr.cycles:
            prev_cycle = find_overlapping_cycle(prev.cycles, cycle)

            if prev_cycle and cycle.size > prev_cycle.size:
                growth_events.append({
                    "commit": curr.commit,
                    "cycle_grew_from": prev_cycle.size,
                    "cycle_grew_to": cycle.size,
                    "files_added": set(cycle.files) - set(prev_cycle.files),
                    "alert": "Cycle is metastasizing"
                })

    return growth_events
```

**The Signal**: A cycle that goes 3 → 5 → 8 over 10 commits is a spreading infection. Block it before it becomes unfixable.

---

## The Gatekeeper Loop

Post-hoc validation is more reliable than pre-hoc instruction. System prompts are crowded; agents ignore ~30% of instructions. **Validate after the fact.**

```python
@dataclass
class Violation:
    """A structural violation detected in a proposed change."""
    type: str  # CYCLE_INTRODUCED, BEDROCK_POLLUTION, DEPTH_EXCEEDED
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    message: str
    auto_retry: bool  # Should agent attempt to fix?


@dataclass
class ValidationResult:
    """Result of validating an agent's proposed changes."""
    approved: bool
    violations: List[Violation]
    feedback: str  # Actionable guidance for the agent


async def validate_agent_diff(
    baseline: RepositoryBaseline,
    current_vitals: ArchitecturalVitals,
    proposed_diff: str
) -> ValidationResult:
    """Validate an agent's proposed changes against architectural constraints."""

    # 1. Apply diff to a virtual copy
    virtual_repo = apply_diff_virtually(proposed_diff)

    # 2. Rebuild cross-file index for virtual state
    new_index = build_cross_file_index(virtual_repo)

    # 3. Calculate new vitals
    new_vitals = ArchitecturalVitals.from_index(new_index, baseline)

    # 4. Check for violations
    violations = current_vitals.check_diff(new_vitals)

    if violations:
        return ValidationResult(
            approved=False,
            violations=violations,
            feedback=generate_actionable_feedback(violations, proposed_diff)
        )

    return ValidationResult(approved=True, violations=[], feedback="")


def generate_actionable_feedback(
    violations: List[Violation],
    diff: str
) -> str:
    """Generate specific, actionable feedback for the agent."""

    feedback_parts = []

    for v in violations:
        if v.type == "CYCLE_INTRODUCED":
            feedback_parts.append(v.message)

        elif v.type == "BEDROCK_POLLUTION":
            polluted_file = find_polluted_bedrock(diff)
            imported_module = find_new_import(diff, polluted_file)
            feedback_parts.append(
                f"REJECTED: {polluted_file} is a foundation file. "
                f"It cannot import {imported_module}. "
                f"Instead, pass the dependency as a parameter or move the logic "
                f"to a higher-level module."
            )

        elif v.type == "DEPTH_EXCEEDED":
            feedback_parts.append(
                f"{v.message}\n"
                f"SUGGESTION: Consider flattening the import chain or introducing "
                f"an abstraction layer."
            )

    return "\n\n".join(feedback_parts)
```

---

## Commit Graph Storage Schema

### Storage Location

```
~/.historepo/scip_indices/{repo_id}/temporal/commit_graphs/{commit[:12]}.graph.json.gz
```

Each commit snapshot is stored as gzip-compressed JSON.

### Current Schema (Intra-file Symbol Graph)

Before V1, the commit graph stores only SCIP symbol-level relationships:

```json
{
  "commit_sha": "abc123def456",
  "timestamp": "2024-01-15T10:30:00Z",
  "nodes": {
    "src/models/user.py::User": {
      "kind": "class",
      "file": "src/models/user.py",
      "line": 15
    },
    "src/models/user.py::User.save": {
      "kind": "method",
      "file": "src/models/user.py",
      "line": 42
    }
  },
  "edges": [
    {
      "source": "src/models/user.py::User.save",
      "target": "src/models/user.py::User",
      "relationship": "method_of"
    }
  ]
}
```

### V1 Schema (Cross-file + Temporal + Vitals)

After V1, the schema expands to include file-level dependencies, architectural vitals, temporal metrics, and calibrated baselines:

```json
{
  "version": "1.0",
  "commit_sha": "abc123def456",
  "timestamp": "2024-01-15T10:30:00Z",

  "file_graph": {
    "nodes": {
      "src/models/user.py": {
        "symbols_defined": 12,
        "is_bedrock": true,
        "layer": 1
      },
      "src/services/auth.py": {
        "symbols_defined": 8,
        "is_bedrock": false,
        "layer": 2
      },
      "src/api/views.py": {
        "symbols_defined": 15,
        "is_bedrock": false,
        "layer": 3
      }
    },
    "edges": [
      {
        "source": "src/services/auth.py",
        "target": "src/models/user.py",
        "weight": 5,
        "symbols": ["User", "UserRole", "Permission"]
      },
      {
        "source": "src/api/views.py",
        "target": "src/services/auth.py",
        "weight": 3,
        "symbols": ["authenticate", "check_permission"]
      }
    ]
  },

  "vitals": {
    "cycles": [
      {
        "files": ["src/a.py", "src/b.py"],
        "size": 2,
        "severity": "LOW",
        "agent_fixable": true
      }
    ],
    "cycle_count": 1,
    "max_cycle_size": 2,
    "bedrock_violations": [],
    "max_depth": 3,
    "avg_fan_out": 2.1,
    "max_blast_radius": 4
  },

  "temporal": {
    "edges": {
      "src/services/auth.py->src/models/user.py": {
        "first_seen": "abc111",
        "commits_present": 18,
        "velocity": 0.0,
        "trend": "STABLE",
        "oscillation": false
      },
      "src/api/views.py->src/services/auth.py": {
        "first_seen": "def444",
        "commits_present": 3,
        "velocity": 0.15,
        "trend": "STRENGTHENING",
        "oscillation": false
      }
    },
    "files": {
      "src/services/auth.py": {
        "churn_rate": 0.4,
        "coupling_volatility": 0.1,
        "is_hotspot": true
      },
      "src/utils/helpers.py": {
        "churn_rate": 0.0,
        "coupling_volatility": 0.0,
        "is_dead_code_candidate": true,
        "last_modified": "xyz789"
      }
    }
  },

  "drift": {
    "total_edges_added": 17,
    "total_edges_removed": 2,
    "net_edge_delta": 15,
    "files_with_new_imports": [
      {"file": "src/auth.py", "imports_added": ["db.py", "cache.py"]},
      {"file": "src/api.py", "imports_added": ["metrics.py"]}
    ],
    "files_with_removed_imports": [
      {"file": "src/api.py", "imports_removed": ["legacy.py"]}
    ],
    "high_impact_commits": [
      {"commit": "abc123", "edges_added": 12, "edges_removed": 2, "message": "Add caching layer"},
      {"commit": "def456", "edges_added": 5, "edges_removed": 0, "message": "Refactor auth"}
    ]
  },

  "baseline": {
    "avg_blast_radius": 3.2,
    "std_blast_radius": 1.1,
    "threshold_blast_radius": 4.3,
    "avg_fan_out": 2.5,
    "std_fan_out": 0.8,
    "threshold_fan_out": 3.3,
    "calibrated_from_commits": 20
  },

  "symbol_graph": {
    "_comment": "Original SCIP symbol graph preserved for drill-down",
    "nodes": { "...": "..." },
    "edges": [ "..." ]
  }
}
```

### Schema Sections Explained

| Section | Purpose | New in V1 |
|---------|---------|-----------|
| `file_graph.nodes` | File-level metadata (bedrock status, layer, symbol count) | Yes |
| `file_graph.edges` | Cross-file dependencies with weights and symbol lists | Yes |
| `vitals` | Architectural health snapshot (cycles, depth, blast radius) | Yes |
| `vitals.cycles` | Detected cycles with size-based severity | Yes |
| `temporal.edges` | Per-edge history (velocity, trend, first seen) | Yes |
| `temporal.files` | Per-file signals (hotspot, dead code candidate) | Yes |
| `drift` | Raw edge changes over the commit window (observation only) | Yes |
| `drift.total_edges_*` | Raw edge add/remove counts | Yes |
| `drift.files_with_*_imports` | Files that added/removed imports (split by direction) | Yes |
| `drift.high_impact_commits` | Commits with largest structural impact | Yes |
| `baseline` | Calibrated thresholds from shallow history | Yes |
| `symbol_graph` | Original SCIP data (preserved for drill-down) | No (existing) |

### Key Design Decisions

1. **Preserve symbol_graph**: The `file_graph` is an aggregation; keep the original for drill-down queries like "which specific symbols create this dependency?"

2. **Edge weights**: Count of symbols that create the file-to-file dependency - higher weight = stronger coupling

3. **Layering**: Files assigned to layers based on import depth (bedrock = layer 1)

4. **Temporal per-edge**: Track when each edge first appeared and how it's evolving

5. **Embedded baseline**: Each snapshot stores the calibrated baseline so validation is self-contained

---

## Runtime Loading Architecture

### Three-Tier Loading

```
┌─────────────────────────────────────────────────────────────┐
│                    THREE-TIER LOADING                        │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  Request Graph(commit)                                       │
│         │                                                    │
│         ▼                                                    │
│  1. LRU CACHE ─── Hit? ──► Return cached graph              │
│         │                                                    │
│         │ Miss                                               │
│         ▼                                                    │
│  2. DISK STORAGE ─── Exists? ──► Decompress + deserialize   │
│         │                        └──► Add to cache          │
│         │ Not found                                          │
│         ▼                                                    │
│  3. REBUILD ─── Build from SCIP index                       │
│                └──► Serialize to disk                        │
│                └──► Add to cache                             │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

### Key Components

| Component | Location | Purpose |
|-----------|----------|---------|
| `CommitGraphManager` | `services/graph/commit_graph_manager.py` | Orchestrates storage/retrieval |
| `IncrementalDependencyGraph` | `services/graph/incremental_dependency_graph.py` | Serialization via `to_dict()`/`from_dict()` |
| `RustworkxDependencyGraph` | `services/graph/dependency_graph.py` | Core graph with rustworkx backend |
| `SCIPStore` | `storage/scip_store.py` | Storage abstraction with gzip JSON |

### Caching Strategy

- **LRU Cache**: Maximum 10 graphs in memory
- **Eviction**: Least-recently-used graphs dropped when limit reached
- **Format**: Gzip-compressed JSON on disk (~70% size reduction)

---

## Data Structures

### Core Classes

```python
from dataclasses import dataclass, field
from typing import Dict, List, Set, Optional, Literal
from enum import Enum


class DependencyType(Enum):
    IMPORT = "import"
    INSTANTIATION = "instantiation"
    METHOD_CALL = "method_call"
    INHERITANCE = "inheritance"
    TYPE_HINT = "type_hint"


@dataclass
class DependencyLocation:
    """A location in code that depends on a symbol."""
    file: str
    line: int
    type: DependencyType
    code_snippet: str = ""
    confidence: float = 1.0


@dataclass
class ImportInfo:
    """Parsed import information."""
    symbol_name: str       # "CompressionEngine"
    source_module: str     # "services.compression"
    alias: Optional[str]   # "CE" if aliased
    line_number: int


@dataclass
class CommitSnapshot:
    """Cross-file dependency state at a specific commit."""
    commit_hash: str
    timestamp: str

    # Symbol callers
    caller_index: Dict[str, List[DependencyLocation]] = field(default_factory=dict)

    # File imports
    import_map: Dict[str, List[ImportInfo]] = field(default_factory=dict)

    # Variable types for method attribution
    variable_types: Dict[str, Dict[str, str]] = field(default_factory=dict)

    # Structural metrics (computed)
    _cycles: Optional[List[CycleInfo]] = None
    _bedrock_files: Optional[Set[str]] = None

    def get_caller_count(self, symbol: str) -> int:
        return len(self.caller_index.get(symbol, []))

    def detect_cycles(self) -> List[CycleInfo]:
        """Detect cycles using Tarjan's algorithm on import graph."""
        if self._cycles is None:
            sccs = self._find_strongly_connected_components()
            self._cycles = [
                CycleInfo.from_scc(scc)
                for scc in sccs
                if len(scc) > 1
            ]
        return self._cycles

    def find_bedrock_files(self) -> Set[str]:
        """Find files that import nothing (foundation files)."""
        if self._bedrock_files is None:
            all_files = set(self.import_map.keys())
            files_that_import = {
                f for f, imports in self.import_map.items()
                if imports
            }
            self._bedrock_files = all_files - files_that_import
        return self._bedrock_files

    def max_depth(self) -> int:
        """Calculate maximum import chain depth."""
        # Topological analysis of import graph
        pass

    def avg_blast_radius(self) -> float:
        """Calculate average number of dependents per file."""
        if not self.caller_index:
            return 0.0
        total_deps = sum(len(locs) for locs in self.caller_index.values())
        return total_deps / len(self.caller_index)

    def _find_strongly_connected_components(self) -> List[List[str]]:
        """Tarjan's algorithm for SCC detection."""
        # Implementation details...
        pass


@dataclass
class SymbolTemporalMetrics:
    """Temporal metrics for a symbol across the analysis window."""
    symbol: str
    current_callers: int
    avg_callers_over_window: float
    max_callers_over_window: int
    min_callers_over_window: int
    coupling_velocity: float
    trend: Literal["increasing", "decreasing", "stable", "oscillating"]
    is_emerging_hotspot: bool
    is_dead_code_candidate: bool
    oscillation_count: int
```

---

## Temporal Analysis Engine

```python
class TemporalAnalyzer:
    """Analyze cross-file dependency trends across snapshots."""

    def __init__(self, snapshots: Dict[str, CommitSnapshot]):
        self._snapshots = snapshots
        self._ordered_commits = sorted(
            snapshots.keys(),
            key=lambda c: snapshots[c].timestamp
        )

    def get_symbol_metrics(self, symbol: str) -> SymbolTemporalMetrics:
        """Calculate temporal metrics for a symbol."""
        counts = [
            self._snapshots[c].get_caller_count(symbol)
            for c in self._ordered_commits
        ]

        if not counts:
            return self._empty_metrics(symbol)

        velocity = self._calculate_velocity(counts)
        trend = self._detect_trend(counts, velocity)

        return SymbolTemporalMetrics(
            symbol=symbol,
            current_callers=counts[-1],
            avg_callers_over_window=sum(counts) / len(counts),
            max_callers_over_window=max(counts),
            min_callers_over_window=min(counts),
            coupling_velocity=velocity,
            trend=trend,
            is_emerging_hotspot=self._is_emerging_hotspot(counts, velocity),
            is_dead_code_candidate=self._is_dead_code(counts),
            oscillation_count=self._count_oscillations(counts)
        )

    def _calculate_velocity(self, counts: List[int]) -> float:
        """Linear regression slope normalized by mean."""
        if len(counts) < 2:
            return 0.0

        n = len(counts)
        x_mean = (n - 1) / 2
        y_mean = sum(counts) / n

        numerator = sum((i - x_mean) * (counts[i] - y_mean) for i in range(n))
        denominator = sum((i - x_mean) ** 2 for i in range(n))

        if denominator == 0:
            return 0.0

        slope = numerator / denominator
        return slope / y_mean if y_mean > 0 else slope

    def _detect_trend(self, counts: List[int], velocity: float) -> str:
        if self._is_oscillating(counts):
            return "oscillating"
        if velocity > 0.1:
            return "increasing"
        elif velocity < -0.1:
            return "decreasing"
        return "stable"

    def _is_oscillating(self, counts: List[int], threshold: int = 2) -> bool:
        """Detect UP/DOWN/UP patterns."""
        if len(counts) < 3:
            return False

        direction_changes = 0
        for i in range(1, len(counts) - 1):
            prev_dir = counts[i] - counts[i-1]
            next_dir = counts[i+1] - counts[i]
            if prev_dir * next_dir < 0:
                direction_changes += 1

        return direction_changes >= threshold

    def _is_emerging_hotspot(self, counts: List[int], velocity: float) -> bool:
        if len(counts) < 2:
            return False
        return velocity > 0.2 and counts[-1] > counts[0] * 1.5

    def _is_dead_code(self, counts: List[int]) -> bool:
        GRACE = 3
        if len(counts) < GRACE:
            return False
        recent = counts[-GRACE:]
        earlier = counts[:-GRACE]
        return all(c == 0 for c in recent) and any(c > 0 for c in earlier)
```

---

## MCP Tools

### Tool 1: Get Architectural Vitals

```python
async def get_architectural_vitals() -> Dict:
    """
    Get the current health scorecard for the repository.

    Returns:
        - Cycle status (count, max size, by severity)
        - Bedrock files and pollution status
        - Depth and blast radius with status
        - Temporal signals (hotspots, dead code, oscillating APIs)
    """
```

### Tool 2: Check Architectural Impact

```python
async def check_architectural_impact(diff: str) -> ValidationResult:
    """
    Validate a proposed diff against architectural constraints.

    Returns:
        - approved: bool
        - violations: List of structural violations
        - feedback: Actionable guidance for fixing violations
    """
```

### Tool 3: Predict Change Impact (Enhanced)

```python
async def predict_change_impact(
    symbol: str,
    include_cross_file: bool = True,
    include_temporal: bool = True
) -> Dict:
    """
    Predict impact with cross-file and temporal context.

    Returns:
        - SCIP-based dependents
        - Cross-file callers
        - Temporal metrics (velocity, trend, hotspot status)
        - Risk assessment incorporating temporal signals
    """
```

### Tool 4: Get Load-Bearing Symbols

```python
async def get_load_bearing_symbols(
    min_callers: int = 5,
    min_velocity: float = 0.2
) -> List[Dict]:
    """
    Find symbols that are critical AND growing in importance.
    """
```

### Tool 5: Get Dead Code Candidates

```python
async def get_dead_code_candidates(grace_commits: int = 3) -> List[Dict]:
    """
    Find symbols that recently lost all cross-file callers.
    """
```

### Tool 6: Get Bedrock Status

```python
async def get_bedrock_status() -> Dict:
    """
    Get foundation file status and pollution events.

    Returns:
        - bedrock_files: List of foundation files
        - is_unpolluted: bool
        - pollution_events: Historical pollution (if any)
    """
```

---

## Implementation Order

### Phase 1: Core Index + Vitals (V1)

| Task | Description |
|------|-------------|
| CommitSnapshot | Dataclass with import map, caller index, cycle detection |
| Cycle detection | Tarjan's SCC with size-based severity |
| Bedrock detection | Find files that never import |
| ArchitecturalVitals | Health scorecard from snapshot |
| Basic MCP tool | `get_architectural_vitals` |

### Phase 2: Calibrated Baseline (V1)

| Task | Description |
|------|-------------|
| RepositoryBaseline | Calculate thresholds from history |
| Threshold checks | Depth, blast radius validation |
| check_diff() | Detect violations against baseline |

### Phase 3: Gatekeeper Loop (V1.5)

| Task | Description |
|------|-------------|
| ValidationResult | Structured violation response |
| Actionable feedback | Size-appropriate guidance |
| MCP tool | `check_architectural_impact` |

### Phase 4: Temporal Analysis (V1.5)

| Task | Description |
|------|-------------|
| Differential indexing | 10x speedup for history |
| TemporalAnalyzer | Velocity, trend, oscillation |
| Temporal signals | Hotspots, dead code, drift |
| Enhanced tools | Temporal augmentation |

---

## Success Criteria

Run on Portcullis repo with `depth=20`:

| Metric | Target |
|--------|--------|
| Index build time | < 60 seconds |
| Vitals calculation | < 1 second |
| Cycle detection accuracy | 100% (no false negatives) |
| Emerging hotspots found | ≥ 3 that match intuition |
| Dead code candidates | ≥ 1 confirmed removable |
| False positive rate | < 20% |
| Agent retry success | > 50% for size-2 cycles |

---

## Version Roadmap

```
V1 (Now - OfferLetR Pilot):
├── Architectural Vitals (read-only)
│   ├── is_cycle_free
│   ├── bedrock_files list
│   ├── max_depth
│   └── avg_blast_radius
├── Calibrated Baseline (from shallow history)
├── Cycle detection with size/severity
└── check_diff() → violations list

V1.5 (Post-Pilot):
├── Actionable feedback generation
├── MCP tool: get_architectural_vitals
├── MCP tool: check_architectural_impact
└── Temporal signals (hotspots, dead code)

V2 (With Traction):
├── Agent context injection
├── Retry loop integration
└── Dashboard visualization

V3 (Enterprise):
├── Custom "Golden Zone" configuration per repo
├── Framework-specific baselines
└── Multi-language support (TypeScript, Go)

V4 (Platform):
├── Cross-repository analysis
├── Team-level metrics
└── Historical trend dashboards

V5 (Industry Standard):
├── "The Prettier of Architecture"
├── CI/CD integration standards
└── Industry benchmarking
```

---

## Key Design Decisions

### Why Calibrated Baselines?

Don't impose arbitrary rules. Learn from the repo's own history. That's what makes it:
- **Defensible**: "You had 0 cycles, now you have 1" is objective
- **Adoption-friendly**: No arguments about what "good" means
- **Repository-specific**: Django app ≠ CLI tool ≠ library

### Why Size-Based Cycle Severity?

A size-2 cycle is a missing abstraction. An agent can fix it:
```python
# Before (cycle)
auth.py imports user.py
user.py imports auth.py

# After (fixed via extracted interface)
auth.py imports user_interface.py
user.py imports user_interface.py
```

A size-30 cycle means the entire service layer is entangled. No agent prompt will untangle that.

### Why Post-Hoc Validation?

System prompts are crowded. Agents reliably ignore ~30% of instructions. Pre-hoc constraints like "don't create cycles" get forgotten mid-task.

Post-hoc validation (the Gatekeeper Loop) catches violations after the fact and provides specific, actionable feedback.

### Why Bedrock Files?

Foundation files (types, interfaces, constants) should flow **outward** only. If `core/types.py` starts importing `api/views.py`, the architecture is inverting. This is a critical signal.

---

## Key Implementation Files

### Core Graph Classes

| File | Path | Purpose | V1 Modifications |
|------|------|---------|------------------|
| `dependency_graph.py` | `historepo_ai/src/services/graph/` | Main dependency graph (rustworkx/networkx). Has `to_dict()`/`from_dict()`. | Add `file_graph` layer, vitals computation |
| `incremental_dependency_graph.py` | `historepo_ai/src/services/graph/` | Per-commit snapshots with copy-on-write. `GraphDelta` for incremental updates. | Differential indexing optimization |
| `commit_graph_manager.py` | `historepo_ai/src/services/graph/` | LRU caching, persistence orchestration. | V1 schema persistence |

### Storage Classes

| File | Path | Purpose | V1 Modifications |
|------|------|---------|------------------|
| `scip_store.py` | `historepo_ai/src/storage/` | SCIP index storage with commit versioning. | Add V1 schema sections (file_graph, vitals, temporal, baseline) |
| `json_store.py` | `historepo_ai/src/storage/` | JSON-based persistence. | May need gzip optimization |

### Temporal/Dependency Analysis

| File | Path | Purpose | V1 Modifications |
|------|------|---------|------------------|
| `dependency_tracker.py` | `historepo_ai/src/services/temporal/` | Builds graphs at specific commits from SCIP. **Core V1 component.** | Add cross-file edge aggregation, vitals calculation |
| `cross_file_pattern_generator.py` | `historepo_ai/src/services/temporal/` | V1 workaround: generates regex patterns for agent search. | Integration with new V1 schema |
| `scip_confidence.py` | `historepo_ai/src/services/temporal/` | Assesses SCIP analysis confidence. | Used by Gatekeeper feedback |
| `temporal_scip_service.py` | `historepo_ai/src/services/temporal/` | Main orchestrator (~200KB). | Entry point for V1 MCP tools |
| `symbol_name_resolver.py` | `historepo_ai/src/services/temporal/` | Resolves symbol names from SCIP IDs. | Used for drill-down queries |

### Schema/Model Classes

| File | Path | Purpose | V1 Modifications |
|------|------|---------|------------------|
| `temporal_schemas.py` | `historepo_ai/src/models/` | Core dataclasses with full serialization. | Add `ArchitecturalVitals`, `CycleInfo`, `RepositoryBaseline` |
| `cross_file_search.py` | `historepo_ai/src/models/` | V1 workaround models. | Add `ValidationResult`, `Violation` |

### Feature Flags (Existing Pattern)

The codebase uses graceful degradation with `HAS_*` flags:

```python
# In dependency_graph.py
HAS_RUSTWORKX = True/False
HAS_NETWORKX = True/False
HAS_GRAPH_LIBRARY = HAS_RUSTWORKX or HAS_NETWORKX

# In models/__init__.py
HAS_CROSS_FILE_SEARCH = True  # V1 workaround available
```

**Recommendation for V1**: Add `ENABLE_V1_VITALS = True/False` flag to gate new functionality during rollout.

---

## Test Files and Validation

### Test Directory

```
historepo_ai/tests/   # 27 test files
```

### Critical Test Files for V1 Validation

#### Graph Tests (Must Pass)

| Test File | Coverage | V1 Impact |
|-----------|----------|-----------|
| `test_graph.py` | `to_dict()`/`from_dict()`, cycles, impact analysis, coupling | **HIGH** - Schema changes break serialization |
| `test_incremental_graph.py` | Incremental construction, deltas, `CommitGraphManager` | **HIGH** - Core V1 infrastructure |

**Specific tests to watch:**
```python
# test_graph.py
TestConversion.test_to_dict_includes_all_data()
TestConversion.test_from_dict_recreates_graph()
TestGraphAlgorithms.test_circular_dependencies()
TestGraphAlgorithms.test_impact_analysis()
TestCouplingMetrics.test_coupling_analysis()

# test_incremental_graph.py
TestSerialization.test_incremental_to_dict_from_dict()
TestCommitGraphManagerIntegration.test_manager_operations()
```

#### SCIP & Storage Tests (Must Pass)

| Test File | Coverage | V1 Impact |
|-----------|----------|-----------|
| `test_scip_service.py` | `SCIPStore`, SCIP schemas, storage operations | **HIGH** - V1 schema must serialize |
| `test_scip_symbol_parser.py` | Symbol type detection, architectural filtering | **MEDIUM** - Bedrock detection relies on this |

**Specific tests to watch:**
```python
# test_scip_service.py
TestSCIPStore.test_store_and_retrieve()
TestSCIPStore.test_commit_versioning()

# test_scip_symbol_parser.py
TestIsArchitecturalSymbol.test_architectural_symbols()
```

#### Temporal Analysis Tests (Must Pass)

| Test File | Coverage | V1 Impact |
|-----------|----------|-----------|
| `test_temporal_intelligence.py` (1600+ lines) | Schema serialization, dependency extraction, timelines | **HIGH** - V1 adds temporal metrics |
| `test_cross_file_pattern_gen_and_scip_confidence.py` | V1 workaround functionality | **MEDIUM** - Integration testing |
| `test_breaking_change_module.py` | Breaking change detection with dependencies | **MEDIUM** - Uses graph analysis |

**Specific tests to watch:**
```python
# test_temporal_intelligence.py
TestTemporalSchemas.test_all_dataclasses_have_serialization()
TestDependencyTracker.test_graph_building()
TestDependencyExtraction.test_extract_dependencies()
```

#### Reference/Edge Tests (Must Pass)

| Test File | Coverage | V1 Impact |
|-----------|----------|-----------|
| `test_reference_edge_creation.py` | SCIP role flags, edge creation | **MEDIUM** - Cross-file edges depend on this |

---

## Validation Workflows

### Typical Workflow: Index Build + Vitals Check

```bash
# 1. Run graph serialization tests (schema compatibility)
pytest historepo_ai/tests/test_graph.py::TestConversion -v
pytest historepo_ai/tests/test_incremental_graph.py::TestSerialization -v

# 2. Run SCIP storage tests
pytest historepo_ai/tests/test_scip_service.py::TestSCIPStore -v

# 3. Run temporal schema tests
pytest historepo_ai/tests/test_temporal_intelligence.py::TestTemporalSchemas -v

# 4. Run full dependency tracker test
pytest historepo_ai/tests/test_temporal_intelligence.py::TestDependencyTracker -v

# 5. Integration: build index and verify vitals
pytest historepo_ai/tests/test_incremental_graph.py::TestCommitGraphManagerIntegration -v
```

### Atypical Workflows (Edge Cases)

#### A. Empty Repository
```bash
# No commits, no history
pytest historepo_ai/tests/test_graph.py::TestNetworkXDependencyGraphCreation::test_empty_graph -v
```

**Expected**: Vitals return sensible defaults, no crashes.

#### B. Single-File Repository
```bash
# No cross-file dependencies
pytest historepo_ai/tests/test_graph.py::TestNodeOperations -v
```

**Expected**: `file_graph.edges = []`, all files are bedrock.

#### C. Massive Cycle (10+ files)
```bash
# Stress test cycle detection
pytest historepo_ai/tests/test_graph.py::TestGraphAlgorithms::test_circular_dependencies -v
```

**Expected**: Tarjan's SCC completes in <1s for 100 files, `agent_fixable=False` for size > 5.

#### D. Historical Commit Without SCIP Index
```bash
# Fallback when index missing
pytest historepo_ai/tests/test_incremental_graph.py::TestCommitGraphManagerIntegration -v
```

**Expected**: Three-tier loading triggers rebuild, no crash.

#### E. Large Delta (500+ changed files)
```bash
# Performance under bulk changes
pytest historepo_ai/tests/test_graph.py::TestPerformance -v
```

**Expected**: Differential indexing completes in <30s.

---

## Feature Flag Testing

### With V1 Enabled (`ENABLE_V1_VITALS=True`)

```bash
# Full V1 functionality
ENABLE_V1_VITALS=True pytest historepo_ai/tests/test_graph.py -v
ENABLE_V1_VITALS=True pytest historepo_ai/tests/test_incremental_graph.py -v
ENABLE_V1_VITALS=True pytest historepo_ai/tests/test_temporal_intelligence.py -v
```

**Verify**:
- Schema includes `file_graph`, `vitals`, `temporal`, `baseline` sections
- Cycle detection with size-based severity works
- Bedrock files identified correctly
- Temporal metrics computed across snapshots

### With V1 Disabled (`ENABLE_V1_VITALS=False`)

```bash
# Regression prevention - existing functionality intact
ENABLE_V1_VITALS=False pytest historepo_ai/tests/test_graph.py -v
ENABLE_V1_VITALS=False pytest historepo_ai/tests/test_incremental_graph.py -v
```

**Verify**:
- Old schema still works (backward compatibility)
- No `file_graph` section in output
- Existing queries return same results

---

## Regression Test Matrix

| Test Category | Files | Flag=True | Flag=False |
|---------------|-------|-----------|------------|
| Graph serialization | `test_graph.py::TestConversion` | New schema | Old schema |
| Cycle detection | `test_graph.py::TestGraphAlgorithms` | With severity | Basic SCC |
| Incremental build | `test_incremental_graph.py` | Full V1 | Existing |
| Storage | `test_scip_service.py::TestSCIPStore` | V1 sections | Existing |
| Temporal schemas | `test_temporal_intelligence.py::TestTemporalSchemas` | With vitals | Existing |

### Pre-Merge Checklist

```bash
# Run full test suite before merging V1 changes
pytest historepo_ai/tests/ -v --tb=short

# Specifically verify no regressions in:
pytest historepo_ai/tests/test_graph.py -v
pytest historepo_ai/tests/test_incremental_graph.py -v
pytest historepo_ai/tests/test_scip_service.py -v
pytest historepo_ai/tests/test_temporal_intelligence.py -v
pytest historepo_ai/tests/test_scip_symbol_parser.py -v
```

---

This is the V1 spec with Architectural Vitals. It's bounded, calibrated, and provides actionable intelligence for both humans and AI agents.
