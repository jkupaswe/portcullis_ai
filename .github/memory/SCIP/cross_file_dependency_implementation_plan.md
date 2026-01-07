# V1 Specification: Shallow-History Cross-File Dependency Index

## Executive Summary

This document defines the **V1 implementation plan** for a temporal cross-file dependency tracking system. The key insight is that **shallow history analysis reveals architectural health signals** that single-snapshot analysis cannot provide.

**Core Value Proposition**: Track how cross-file dependencies **evolve** over recent commits to detect:
- Emerging hotspots (symbols accumulating callers)
- Dead code candidates (symbols that lost all callers)
- Oscillating APIs (unstable/controversial interfaces)
- Architectural drift (files taking on new responsibilities)

---

## Core Parameters

```python
LOOKBACK_DEPTH = 20       # commits to analyze
DRIFT_THRESHOLD = 1.5     # 50% increase triggers warning
DEAD_CODE_GRACE_COMMITS = 3  # must be zero for N commits to flag
```

---

## Table of Contents

1. [Problem Statement](#problem-statement)
2. [Architecture Overview](#architecture-overview)
3. [Data Structures](#data-structures)
4. [Differential Indexing Optimization](#differential-indexing-optimization)
5. [Temporal Analysis Engine](#temporal-analysis-engine)
6. [Architectural Signals (Output)](#architectural-signals-output)
7. [MCP Tools](#mcp-tools)
8. [Implementation Order](#implementation-order)
9. [Success Criteria](#success-criteria)
10. [Integration with Existing Components](#integration-with-existing-components)

---

## Problem Statement

### The Challenge

SCIP indexing cannot reliably resolve cross-file dependencies because:
1. It requires a buildable environment (installed deps, correct Python version)
2. Historical commits often don't build
3. Dynamic imports can't be statically analyzed
4. `local N` symbols indicate resolution failures

### Why Temporal Matters

A single snapshot tells you "X has 5 callers". Temporal analysis tells you:
- "X had 2 callers 20 commits ago and now has 12" → **emerging hotspot**
- "X had 8 callers 5 commits ago and now has 0" → **dead code candidate**
- "X's caller count oscillates: 3→7→2→8→3" → **unstable API**

### The V1 Solution

A **hybrid approach** with **bounded temporal scope**:
- **SCIP**: Provides qualified symbol IDs for disambiguation
- **Import Parsing**: Determines which symbols a file imports
- **Scoped Ripgrep**: Finds usages within files that import the symbol
- **Shallow History**: Analyze only last 20 commits (bounded compute)
- **Differential Indexing**: Only re-index changed files per commit

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                    ShallowHistoryCrossFileIndex                 │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐         │
│  │  Commit -20 │    │  Commit -10 │    │    HEAD     │         │
│  │  ┌───────┐  │    │  ┌───────┐  │    │  ┌───────┐  │         │
│  │  │Import │  │    │  │Import │  │    │  │Import │  │         │
│  │  │ Map   │  │    │  │ Map   │  │    │  │ Map   │  │         │
│  │  └───────┘  │    │  └───────┘  │    │  └───────┘  │         │
│  │  ┌───────┐  │    │  ┌───────┐  │    │  ┌───────┐  │         │
│  │  │Caller │  │    │  │Caller │  │    │  │Caller │  │         │
│  │  │ Index │  │    │  │ Index │  │    │  │ Index │  │         │
│  │  └───────┘  │    │  └───────┘  │    │  └───────┘  │         │
│  └─────────────┘    └─────────────┘    └─────────────┘         │
│         │                  │                  │                 │
│         └──────────────────┴──────────────────┘                 │
│                            │                                    │
│                    ┌───────▼───────┐                           │
│                    │   Temporal    │                           │
│                    │   Analyzer    │                           │
│                    └───────────────┘                           │
│                            │                                    │
│              ┌─────────────┼─────────────┐                     │
│              ▼             ▼             ▼                      │
│       ┌──────────┐  ┌──────────┐  ┌──────────┐                 │
│       │ Coupling │  │   Dead   │  │Oscillation│                │
│       │ Velocity │  │   Code   │  │  Detect   │                │
│       └──────────┘  └──────────┘  └──────────┘                 │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### Three Levels of Dependency Tracking (Context)

| Layer | Current Tool | Tracks | Granularity | Cross-File? |
|-------|-------------|--------|-------------|-------------|
| **SCIP Graph** | `RustworkxDependencyGraph` | Symbol → Symbol edges from static analysis | Symbol | ❌ Weak |
| **Temporal Coupling** | `CouplingService` | File → File co-changes | File | ✅ Yes (files) |
| **Shallow-History Cross-File** | `ShallowHistoryCrossFileIndex` (NEW) | Symbol callers across commits | Symbol + Temporal | ✅ Yes (symbols + time) |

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

    # symbol_key → list of caller locations
    caller_index: Dict[str, List[DependencyLocation]] = field(default_factory=dict)

    # file → list of symbols it imports
    import_map: Dict[str, List[ImportInfo]] = field(default_factory=dict)

    # file → {variable_name: class_name} for method call attribution
    variable_types: Dict[str, Dict[str, str]] = field(default_factory=dict)

    def get_caller_count(self, symbol: str) -> int:
        """Get number of cross-file callers for a symbol."""
        return len(self.caller_index.get(symbol, []))

    def get_files_importing_from(self, file_path: str) -> Set[str]:
        """Get files that import anything from a given file."""
        result = set()
        # Convert file path to potential module name
        module_name = file_path.replace('/', '.').replace('.py', '')

        for f, imports in self.import_map.items():
            for imp in imports:
                if imp.source_module.endswith(module_name) or module_name.endswith(imp.source_module):
                    result.add(f)
        return result

    def copy(self) -> "CommitSnapshot":
        """Create a mutable copy of this snapshot."""
        return CommitSnapshot(
            commit_hash=self.commit_hash,
            timestamp=self.timestamp,
            caller_index={k: v.copy() for k, v in self.caller_index.items()},
            import_map={k: v.copy() for k, v in self.import_map.items()},
            variable_types={k: v.copy() for k, v in self.variable_types.items()}
        )

    def update_file(self, file_path: str, file_data: "FileIndexData"):
        """Update snapshot with re-indexed file data."""
        # Remove old entries for this file from caller_index
        for symbol in list(self.caller_index.keys()):
            self.caller_index[symbol] = [
                loc for loc in self.caller_index[symbol]
                if loc.file != file_path
            ]
            # Clean up empty entries
            if not self.caller_index[symbol]:
                del self.caller_index[symbol]

        # Add new entries
        for symbol, locations in file_data.callers.items():
            if symbol not in self.caller_index:
                self.caller_index[symbol] = []
            self.caller_index[symbol].extend(locations)

        self.import_map[file_path] = file_data.imports
        self.variable_types[file_path] = file_data.variable_types


@dataclass
class FileIndexData:
    """Index data for a single file."""
    callers: Dict[str, List[DependencyLocation]]
    imports: List[ImportInfo]
    variable_types: Dict[str, str]


@dataclass
class SymbolTemporalMetrics:
    """Temporal metrics for a symbol across the analysis window."""
    symbol: str
    current_callers: int
    avg_callers_over_window: float
    max_callers_over_window: int
    min_callers_over_window: int
    coupling_velocity: float  # rate of change (normalized slope)
    trend: Literal["increasing", "decreasing", "stable", "oscillating"]
    is_emerging_hotspot: bool
    is_dead_code_candidate: bool
    oscillation_count: int
```

---

## Differential Indexing Optimization

The key optimization that makes shallow-history analysis practical:

```python
class ShallowHistoryCrossFileIndex:
    """Cross-file dependency tracking with shallow history."""

    def __init__(self, repo_path: str, depth: int = 20):
        self.repo_path = repo_path
        self.depth = depth
        self._snapshots: Dict[str, CommitSnapshot] = {}
        self._file_change_cache: Dict[str, str] = {}  # file -> last_changed_commit

    async def build(self):
        """Build index with differential optimization."""
        commits = self._get_recent_commits()
        changed_files_per_commit = self._get_changed_files_map(commits)

        prev_snapshot = None

        for commit in reversed(commits):  # oldest to newest
            changed_files = changed_files_per_commit[commit]

            if prev_snapshot is None:
                # First commit: full scan
                snapshot = await self._full_scan(commit)
            else:
                # Differential: only re-scan changed files + their importers
                snapshot = await self._differential_scan(
                    commit,
                    prev_snapshot,
                    changed_files
                )

            self._snapshots[commit] = snapshot
            prev_snapshot = snapshot

    async def _differential_scan(
        self,
        commit: str,
        prev: CommitSnapshot,
        changed_files: Set[str]
    ) -> CommitSnapshot:
        """Only re-index what changed."""
        # Start with previous snapshot
        new_snapshot = prev.copy()
        new_snapshot.commit_hash = commit
        new_snapshot.timestamp = self._get_commit_timestamp(commit)

        # Find files that need re-scanning:
        # 1. Files that changed
        # 2. Files that import from changed files (their imports might resolve differently)
        files_to_rescan = changed_files.copy()
        for f in changed_files:
            importers = prev.get_files_importing_from(f)
            files_to_rescan.update(importers)

        # Re-scan only affected files
        for file_path in files_to_rescan:
            file_data = await self._scan_file(file_path, commit)
            if file_data:
                new_snapshot.update_file(file_path, file_data)

        return new_snapshot

    def _get_recent_commits(self) -> List[str]:
        """Get last N commits from git log."""
        # Implementation: git log -n {depth} --format=%H
        pass

    def _get_changed_files_map(self, commits: List[str]) -> Dict[str, Set[str]]:
        """Get changed files for each commit."""
        # Implementation: git diff-tree for each commit
        pass

    async def _full_scan(self, commit: str) -> CommitSnapshot:
        """Full repository scan at a commit (used for oldest commit)."""
        pass

    async def _scan_file(self, file_path: str, commit: str) -> Optional[FileIndexData]:
        """Scan a single file for imports and usages."""
        pass

    def _get_commit_timestamp(self, commit: str) -> str:
        """Get ISO timestamp for a commit."""
        pass
```

### Compute Savings

```
Naive approach:     20 commits × 500 files × 30ms = 5 minutes
Optimized approach: 20 commits × ~50 changed files × 30ms = 30 seconds

Savings: 10x faster for typical repositories
```

---

## Temporal Analysis Engine

```python
class TemporalAnalyzer:
    """Analyze cross-file dependency trends across snapshots."""

    def __init__(self, snapshots: Dict[str, CommitSnapshot]):
        self._snapshots = snapshots
        # Order snapshots by timestamp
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

        current = counts[-1]
        avg = sum(counts) / len(counts)
        velocity = self._calculate_velocity(counts)
        trend = self._detect_trend(counts, velocity)
        oscillation_count = self._count_oscillations(counts)

        return SymbolTemporalMetrics(
            symbol=symbol,
            current_callers=current,
            avg_callers_over_window=avg,
            max_callers_over_window=max(counts),
            min_callers_over_window=min(counts),
            coupling_velocity=velocity,
            trend=trend,
            is_emerging_hotspot=self._is_emerging_hotspot(counts, velocity),
            is_dead_code_candidate=self._is_dead_code(counts),
            oscillation_count=oscillation_count
        )

    def _calculate_velocity(self, counts: List[int]) -> float:
        """Calculate rate of dependency change (normalized slope)."""
        if len(counts) < 2:
            return 0.0

        # Simple linear regression slope
        n = len(counts)
        x_mean = (n - 1) / 2
        y_mean = sum(counts) / n

        numerator = sum((i - x_mean) * (counts[i] - y_mean) for i in range(n))
        denominator = sum((i - x_mean) ** 2 for i in range(n))

        if denominator == 0:
            return 0.0

        slope = numerator / denominator

        # Normalize by mean to get relative velocity
        return slope / y_mean if y_mean > 0 else slope

    def _detect_trend(self, counts: List[int], velocity: float) -> str:
        """Classify the dependency trend."""
        if self._is_oscillating(counts):
            return "oscillating"

        if velocity > 0.1:
            return "increasing"
        elif velocity < -0.1:
            return "decreasing"
        return "stable"

    def _is_oscillating(self, counts: List[int], threshold: int = 2) -> bool:
        """Detect UP/DOWN/UP or DOWN/UP/DOWN patterns."""
        if len(counts) < 3:
            return False

        direction_changes = 0
        for i in range(1, len(counts) - 1):
            prev_dir = counts[i] - counts[i-1]
            next_dir = counts[i+1] - counts[i]
            if prev_dir * next_dir < 0:  # sign change
                direction_changes += 1

        return direction_changes >= threshold

    def _count_oscillations(self, counts: List[int]) -> int:
        """Count number of direction changes."""
        if len(counts) < 2:
            return 0

        changes = 0
        for i in range(1, len(counts) - 1):
            prev_dir = counts[i] - counts[i-1]
            next_dir = counts[i+1] - counts[i]
            if prev_dir * next_dir < 0:
                changes += 1
        return changes

    def _is_emerging_hotspot(self, counts: List[int], velocity: float) -> bool:
        """Check if symbol is rapidly accumulating callers."""
        if len(counts) < 2:
            return False

        # Criteria: velocity > threshold AND current is significantly higher than start
        DRIFT_THRESHOLD = 1.5
        return (
            velocity > 0.2 and  # Strong positive velocity
            counts[-1] > counts[0] * DRIFT_THRESHOLD  # 50%+ growth
        )

    def _is_dead_code(self, counts: List[int]) -> bool:
        """Check if symbol recently lost all callers."""
        DEAD_CODE_GRACE_COMMITS = 3

        if len(counts) < DEAD_CODE_GRACE_COMMITS:
            return False

        # Must be zero for the last N commits
        recent = counts[-DEAD_CODE_GRACE_COMMITS:]
        if any(c > 0 for c in recent):
            return False

        # Must have HAD callers before
        earlier = counts[:-DEAD_CODE_GRACE_COMMITS]
        return any(c > 0 for c in earlier)

    def _empty_metrics(self, symbol: str) -> SymbolTemporalMetrics:
        """Return empty metrics for unknown symbol."""
        return SymbolTemporalMetrics(
            symbol=symbol,
            current_callers=0,
            avg_callers_over_window=0,
            max_callers_over_window=0,
            min_callers_over_window=0,
            coupling_velocity=0,
            trend="stable",
            is_emerging_hotspot=False,
            is_dead_code_candidate=False,
            oscillation_count=0
        )
```

---

## Architectural Signals (Output)

The "Covert Signals" that provide architectural intelligence:

```python
class ArchitecturalSignals:
    """Insights derived from shallow history analysis."""

    def __init__(self, analyzer: TemporalAnalyzer, head_snapshot: CommitSnapshot):
        self._analyzer = analyzer
        self._head = head_snapshot

    def get_emerging_hotspots(self, min_velocity: float = 0.2) -> List[Dict]:
        """Symbols with rapidly increasing cross-file usage."""
        hotspots = []

        for symbol in self._head.caller_index.keys():
            metrics = self._analyzer.get_symbol_metrics(symbol)
            if metrics.is_emerging_hotspot:
                hotspots.append({
                    "symbol": symbol,
                    "current_callers": metrics.current_callers,
                    "avg_callers": round(metrics.avg_callers_over_window, 1),
                    "coupling_velocity": round(metrics.coupling_velocity, 2),
                    "trend": metrics.trend,
                    "risk": "HIGH" if metrics.coupling_velocity > 0.5 else "MEDIUM",
                    "insight": f"Rapidly accumulating callers. Contract may still be settling."
                })

        return sorted(hotspots, key=lambda x: -x["coupling_velocity"])

    def get_dead_code_candidates(self) -> List[Dict]:
        """Symbols that recently lost all cross-file callers."""
        candidates = []

        # Check symbols that HAD callers in earlier snapshots
        all_symbols = set()
        for snapshot in self._analyzer._snapshots.values():
            all_symbols.update(snapshot.caller_index.keys())

        for symbol in all_symbols:
            metrics = self._analyzer.get_symbol_metrics(symbol)
            if metrics.is_dead_code_candidate:
                candidates.append({
                    "symbol": symbol,
                    "current_callers": 0,
                    "max_historical_callers": metrics.max_callers_over_window,
                    "confidence": 0.92 if metrics.max_callers_over_window > 3 else 0.75,
                    "insight": "No cross-file callers for recent commits. May be safe to remove."
                })

        return candidates

    def get_oscillating_apis(self, min_oscillations: int = 2) -> List[Dict]:
        """Symbols with unstable usage patterns."""
        unstable = []

        for symbol in self._head.caller_index.keys():
            metrics = self._analyzer.get_symbol_metrics(symbol)
            if metrics.oscillation_count >= min_oscillations:
                # Get the actual counts for display
                counts = [
                    self._analyzer._snapshots[c].get_caller_count(symbol)
                    for c in self._analyzer._ordered_commits
                ]

                unstable.append({
                    "symbol": symbol,
                    "pattern": counts[-5:] if len(counts) >= 5 else counts,
                    "oscillation_count": metrics.oscillation_count,
                    "insight": "Unstable/controversial API. Usage pattern keeps changing."
                })

        return sorted(unstable, key=lambda x: -x["oscillation_count"])

    def get_architectural_drift(self, file_path: str) -> Dict:
        """Analyze how a file's dependencies changed over the window."""
        oldest_commit = self._analyzer._ordered_commits[0]
        head_commit = self._analyzer._ordered_commits[-1]

        old_snapshot = self._analyzer._snapshots[oldest_commit]
        new_snapshot = self._analyzer._snapshots[head_commit]

        old_imports = {imp.source_module for imp in old_snapshot.import_map.get(file_path, [])}
        new_imports = {imp.source_module for imp in new_snapshot.import_map.get(file_path, [])}

        added = new_imports - old_imports
        removed = old_imports - new_imports
        stable = old_imports & new_imports

        # Calculate drift score (0-1)
        total_unique = len(old_imports | new_imports)
        changed = len(added) + len(removed)
        drift_score = changed / total_unique if total_unique > 0 else 0

        return {
            "file": file_path,
            "new_dependencies": list(added),
            "removed_dependencies": list(removed),
            "stable_dependencies": list(stable),
            "drift_score": round(drift_score, 2),
            "insight": self._drift_insight(drift_score, added, removed)
        }

    def _drift_insight(self, score: float, added: Set[str], removed: Set[str]) -> str:
        if score > 0.5:
            return "Significant architectural drift. This file's responsibilities are changing."
        elif len(added) > len(removed):
            return "Taking on new dependencies. May be accumulating responsibilities."
        elif len(removed) > len(added):
            return "Shedding dependencies. May be simplifying or decoupling."
        else:
            return "Dependencies stable over analysis window."

    def get_load_bearing_symbols(self, min_callers: int = 5, min_velocity: float = 0.1) -> List[Dict]:
        """Find symbols that are critical AND growing in importance."""
        load_bearing = []

        for symbol in self._head.caller_index.keys():
            metrics = self._analyzer.get_symbol_metrics(symbol)

            if metrics.current_callers >= min_callers and metrics.coupling_velocity >= min_velocity:
                load_bearing.append({
                    "symbol": symbol,
                    "current_callers": metrics.current_callers,
                    "coupling_velocity": round(metrics.coupling_velocity, 2),
                    "trend": metrics.trend,
                    "insight": "High-impact symbol with increasing usage. Changes require careful coordination."
                })

        return sorted(load_bearing, key=lambda x: -x["current_callers"])
```

---

## MCP Tools

### Tool 1: Augmented Impact Prediction

```python
async def predict_change_impact(
    symbol: str,
    include_cross_file: bool = True,
    include_temporal: bool = True
) -> Dict:
    """
    Predict impact of changing a symbol with cross-file and temporal context.

    Returns:
        - SCIP-based dependents (existing)
        - Cross-file callers (new)
        - Temporal metrics (new): velocity, trend, hotspot status
        - Risk assessment incorporating temporal signals
    """
```

### Tool 2: Load-Bearing Symbol Detection

```python
async def get_load_bearing_symbols(
    min_callers: int = 5,
    min_velocity: float = 0.2
) -> List[Dict]:
    """
    Find symbols that are critical AND growing in importance.

    These require extra care when modifying - their contract is still settling.
    """
```

### Tool 3: Dead Code Detection

```python
async def get_dead_code_candidates(
    grace_commits: int = 3
) -> List[Dict]:
    """
    Find symbols that recently lost all cross-file callers.

    Returns symbols that had callers but now have none for N commits.
    Higher confidence than static "zero references" analysis.
    """
```

### Tool 4: Architectural Drift Analysis

```python
async def get_file_drift(file_path: str) -> Dict:
    """
    Show how a file's cross-file relationships changed over the analysis window.

    Useful for detecting scope creep or architectural violations.
    """
```

### Tool 5: Unstable API Detection

```python
async def get_unstable_apis(
    min_oscillations: int = 2
) -> List[Dict]:
    """
    Find APIs with volatile usage patterns (oscillating caller counts).

    Indicates controversial or frequently-changing interfaces.
    """
```

---

## Implementation Order

### Phase 1: Core Index (5 days)

| Day | Task |
|-----|------|
| 1 | `CommitSnapshot` dataclass + import parser (Python) |
| 2 | Scoped ripgrep caller detection with variable tracking |
| 3 | Differential indexing optimization (`_differential_scan`) |
| 4 | `ShallowHistoryCrossFileIndex.build()` end-to-end |
| 5 | Basic tests on Portcullis repo |

### Phase 2: Temporal Analysis + Tools (5 days)

| Day | Task |
|-----|------|
| 1 | `TemporalAnalyzer` (velocity, trend, oscillation detection) |
| 2 | `ArchitecturalSignals` (hotspots, dead code, drift) |
| 3 | MCP tool integration (`predict_change_impact` first) |
| 4 | Remaining tools + testing |
| 5 | Dogfood on OfferLetR, iterate |

---

## Success Criteria

Run on Portcullis repo with `depth=20`:

| Metric | Target |
|--------|--------|
| Index build time | < 60 seconds |
| Emerging hotspots found | ≥ 3 that match intuition |
| Dead code candidates | ≥ 1 confirmed removable |
| False positive rate | < 20% |
| Oscillating APIs detected | ≥ 1 if present |

---

## Integration with Existing Components

### Integration Point: RustworkxDependencyGraph

```python
class RustworkxDependencyGraph:
    def __init__(self, ...):
        ...
        # NEW: Shallow-history index attachment
        self._shallow_history_index: Optional[ShallowHistoryCrossFileIndex] = None

    def set_shallow_history_index(self, index: ShallowHistoryCrossFileIndex):
        """Attach shallow-history index for temporal queries."""
        self._shallow_history_index = index

    def analyze_impact(self, symbol_id: str) -> ImpactAnalysis:
        """
        Analyze impact with temporal context.

        ENHANCED: Includes coupling_velocity and trend from shallow history.
        """
        # ... existing SCIP analysis ...

        # NEW: Temporal augmentation
        if self._shallow_history_index:
            analyzer = self._shallow_history_index.get_analyzer()
            temporal_metrics = analyzer.get_symbol_metrics(display_name)

            # Escalate risk if emerging hotspot
            if temporal_metrics.is_emerging_hotspot:
                risk_level = max(risk_level, "HIGH")

            return ImpactAnalysis(
                ...,
                coupling_velocity=temporal_metrics.coupling_velocity,
                trend=temporal_metrics.trend,
                is_emerging_hotspot=temporal_metrics.is_emerging_hotspot
            )
```

### Storage Format

```
.portcullis/
├── shallow_history_index/
│   ├── snapshots/
│   │   ├── {commit_hash}.json     # Per-commit snapshot
│   │   └── ...
│   ├── metadata.json              # Index metadata (depth, timestamps)
│   └── signals_cache.json         # Cached architectural signals
```

### Backward Compatibility

- All enhancements are **additive** - existing APIs unchanged
- Temporal features gracefully degrade if index not built
- Existing tools continue to work without shallow-history index

---

## Appendix: File Structure

### New Files

```
historepo_ai/src/services/cross_file/
├── __init__.py
├── shallow_history_index.py       # ShallowHistoryCrossFileIndex
├── commit_snapshot.py             # CommitSnapshot + FileIndexData
├── temporal_analyzer.py           # TemporalAnalyzer
├── architectural_signals.py       # ArchitecturalSignals
├── import_parser.py               # Language-specific import parsing
└── caller_detector.py             # Scoped ripgrep caller detection
```

### Modified Files

```
historepo_ai/src/services/graph/
├── dependency_graph.py            # Add shallow_history_index attachment

historepo_ai/src/server/
├── scip_tools.py                  # Add temporal tools
```

---

## Key Design Decisions

### Why 20 Commits?

- Captures ~2-4 weeks of development (typical sprint)
- Enough history to detect trends without "compute trap"
- Can be tuned per-repository based on commit frequency

### Why Differential Indexing?

- Full scan of 20 commits would take ~5 minutes
- Differential reduces to ~30 seconds (10x improvement)
- Makes the feature practical for CI/pre-commit hooks

### Why "Covert Signals"?

The real value isn't just "who calls this function" but:
- **Is this API stabilizing or churning?**
- **Is this code becoming more or less important?**
- **Where is the architecture drifting?**

These insights emerge from temporal patterns, not static snapshots.

---

This is the V1 spec. It's bounded, it's optimized, and it delivers architectural intelligence without the full-history compute trap.
