# Pre-Computed Cross-File Dependency Index: Implementation Plan

## Executive Summary

This document provides a complete implementation plan for building a **pre-computed cross-file dependency index** that enables instant query-time lookups for refactoring impact analysis. The system combines SCIP for intra-file analysis with import-aware ripgrep for cross-file dependencies.

**Core Insight**: Do all ripgrep work at INDEX TIME and store results in a lookup table. Query time becomes pure dictionary lookup - O(1) instead of O(n).

---

## Table of Contents

1. [Problem Statement](#problem-statement)
2. [Architecture Overview](#architecture-overview)
3. [Foundational Integration](#foundational-integration)
4. [Data Structures](#data-structures)
5. [Implementation Steps](#implementation-steps)
6. [Tool-Level Integration](#tool-level-integration)
7. [Language Adapter Framework](#language-adapter-framework)
8. [Risk Areas & Mitigations](#risk-areas--mitigations)
9. [Migration Strategy](#migration-strategy)
10. [Testing Strategy](#testing-strategy)
11. [Performance Expectations](#performance-expectations)

---

## Problem Statement

### The Challenge

SCIP indexing cannot reliably resolve cross-file dependencies because:
1. It requires a buildable environment (installed deps, correct Python version)
2. Historical commits often don't build
3. Dynamic imports can't be statically analyzed
4. `local N` symbols indicate resolution failures

### The Solution

A hybrid approach:
- **SCIP**: Provides qualified symbol IDs for disambiguation
- **Import Parsing**: Determines which symbols a file imports
- **Ripgrep**: Finds usages of imported symbols
- **Pre-computation**: Do all work at index time for instant queries

### Use Cases

1. **Method Refactoring**: "If I change `CompressionEngine.compress()`, what breaks?"
2. **Class API Changes**: "Which files depend on `CompressionEngine`?"
3. **Breaking Change Detection**: Track dependency evolution across commits

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│              PRE-COMPUTED CROSS-FILE DEPENDENCY INDEX            │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  INDEX TIME (Per File - Do All Work Once):                       │
│  ──────────────────────────────────────────                      │
│                                                                  │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐          │
│  │   Parse     │    │   Build     │    │   Store     │          │
│  │   Imports   │ →  │   Usages    │ →  │   Edges     │          │
│  │             │    │  (ripgrep)  │    │             │          │
│  └─────────────┘    └─────────────┘    └─────────────┘          │
│                                                                  │
│  For each file:                                                  │
│  1. Parse imports → {symbol_name: source_module}                 │
│  2. Track assignments → {variable: class} (for method calls)    │
│  3. Ripgrep for usages → [{line, type, symbol}]                 │
│  4. Store in lookup → dependency_index[symbol] = [locations]    │
│                                                                  │
│  ═══════════════════════════════════════════════════════════════│
│                                                                  │
│  QUERY TIME (Instant O(1) Lookup):                              │
│  ─────────────────────────────────                               │
│                                                                  │
│  Q: "What depends on CompressionEngine.compress()?"              │
│                                                                  │
│  1. dependency_index["CompressionEngine#compress()"]            │
│  2. Return pre-computed list                                     │
│                                                                  │
│  Time: ~1ms (no loops, no ripgrep, just dictionary access)      │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## Foundational Integration

This section describes how the cross-file dependency index integrates with existing foundational components. **This is critical for avoiding regression while enabling enhanced functionality.**

### Architecture Stack

```
┌─────────────────────────────────────────────────────────────────────┐
│                        MCP TOOLS LAYER                               │
│  historepo_search_then_impact, predict_change_impact,               │
│  get_coupling_stats, historepo_quick_safety_check, find_symbol_usage │
├─────────────────────────────────────────────────────────────────────┤
│                       SERVICE LAYER                                  │
│  TemporalSCIPService, SentinelService, BreakingChangeDetector       │
├─────────────────────────────────────────────────────────────────────┤
│                   GRAPH LAYER (FOUNDATIONAL)                         │
│  ┌───────────────────────────────────────────────────────────┐      │
│  │    IncrementalDependencyGraph (per-commit snapshots)      │      │
│  │         ↓ delegates to                                    │      │
│  │    RustworkxDependencyGraph (in-memory graph ops)         │      │
│  └───────────────────────────────────────────────────────────┘      │
│  ┌───────────────────────────────────────────────────────────┐      │
│  │    CouplingService (temporal co-occurrence - FILE level)  │      │
│  └───────────────────────────────────────────────────────────┘      │
│  ┌───────────────────────────────────────────────────────────┐      │
│  │    PrecomputedDependencyIndex (cross-file - SYMBOL level) │◄─NEW │
│  └───────────────────────────────────────────────────────────┘      │
└─────────────────────────────────────────────────────────────────────┘
```

### Three Levels of Dependency Tracking

| Layer | Current Tool | Tracks | Granularity | Cross-File? |
|-------|-------------|--------|-------------|-------------|
| **SCIP Graph** | `RustworkxDependencyGraph` | Symbol → Symbol edges from static analysis | Symbol (class, method) | ❌ Weak |
| **Temporal Coupling** | `CouplingService` | File → File co-changes | File | ✅ Yes (files) |
| **Cross-File Dependencies** | `PrecomputedDependencyIndex` (NEW) | Import → Usage at symbol level | Symbol + File + Line | ✅ Yes (symbols) |

**The gap being filled**: We track file-level coupling (temporal) and in-file symbol graphs (SCIP), but **NOT cross-file symbol dependencies**. The new index fills this gap.

### Integration Point 1: RustworkxDependencyGraph

**File**: `historepo_ai/src/services/graph/dependency_graph.py`

**Current**: `get_dependents()` returns in-graph predecessors only.

**Integration**: Augment with cross-file dependents.

```python
class RustworkxDependencyGraph:
    def __init__(self, ...):
        ...
        # NEW: Optional cross-file index attachment
        self._cross_file_index: Optional[PrecomputedDependencyIndex] = None

    def set_cross_file_index(self, index: "PrecomputedDependencyIndex"):
        """Attach cross-file index for augmented queries."""
        self._cross_file_index = index

    def get_dependents(
        self,
        symbol_id: str,
        include_cross_file: bool = True  # NEW parameter
    ) -> List[str]:
        """
        Get dependents with optional cross-file augmentation.

        Args:
            symbol_id: The SCIP symbol ID
            include_cross_file: If True, include cross-file dependents (default True)

        Returns:
            List of dependent symbol IDs or file:line references
        """
        # Existing SCIP-based in-graph dependents
        scip_deps = self._get_graph_predecessors(symbol_id)

        if not include_cross_file or not self._cross_file_index:
            return scip_deps

        # Augment with cross-file dependents
        display_name = self.get_display_name(symbol_id)
        cross_file_deps = self._cross_file_index.get_dependents(display_name)

        # Convert DependencyLocation to symbol-like identifiers
        cross_file_ids = [
            f"{d.file}:{d.line}" for d in cross_file_deps
        ]

        return list(set(scip_deps) | set(cross_file_ids))

    def _get_graph_predecessors(self, symbol_id: str) -> List[str]:
        """Original SCIP-only dependent lookup."""
        if symbol_id not in self._symbol_to_idx:
            return []
        idx = self._symbol_to_idx[symbol_id]
        if HAS_RUSTWORKX:
            predecessor_indices = self._graph.predecessor_indices(idx)
            return [self._idx_to_symbol[i] for i in predecessor_indices if i in self._idx_to_symbol]
        else:
            predecessors = self._graph.predecessors(idx)
            return [self._idx_to_symbol[i] for i in predecessors if i in self._idx_to_symbol]

    def analyze_impact(self, symbol_id: str) -> ImpactAnalysis:
        """
        Analyze the impact of changing a symbol.

        ENHANCED: Now includes cross-file dependents in risk calculation.
        """
        display_name = self.get_display_name(symbol_id)

        # SCIP-based dependents (in-graph)
        direct = self._get_graph_predecessors(symbol_id)
        transitive = self.get_transitive_dependents(symbol_id)

        # NEW: Cross-file dependents
        cross_file_deps = []
        cross_file_count = 0
        if self._cross_file_index:
            cross_file_deps = self._cross_file_index.get_dependents(display_name)
            cross_file_count = len(cross_file_deps)

        # Get affected files (now includes cross-file)
        affected_files: Set[str] = set()
        for dep in transitive | set(direct):
            data = self.get_symbol(dep)
            if data and data.get("file_path"):
                affected_files.add(data["file_path"])

        # Add cross-file affected files
        affected_files.update(d.file for d in cross_file_deps)

        # Combined count for risk calculation
        total_dependents = len(transitive) + cross_file_count

        # Subclasses (inheritance is severe)
        subclasses = self.get_subclasses(symbol_id)

        # Calculate risk with cross-file awareness
        risk_level, risk_score = self._calculate_risk(
            total_dependents,
            len(subclasses),
            cross_file_count
        )

        return ImpactAnalysis(
            symbol_id=symbol_id,
            display_name=display_name,
            direct_dependents=len(direct),
            transitive_dependents=len(transitive),
            cross_file_dependents=cross_file_count,  # NEW
            affected_files=list(affected_files),
            risk_level=risk_level,
            risk_score=risk_score,
            dependents_by_type={"subclasses": len(subclasses)}
        )

    def _calculate_risk(
        self,
        total_dependents: int,
        subclass_count: int,
        cross_file_count: int
    ) -> Tuple[str, float]:
        """Calculate risk level with cross-file awareness."""
        if subclass_count > 0:
            if total_dependents > 10 or subclass_count > 5:
                return "critical", 1.0
            elif total_dependents > 5 or subclass_count > 2:
                return "high", 0.8
            else:
                return "medium", 0.6
        elif total_dependents > 20:
            return "critical", 1.0
        elif total_dependents > 10:
            return "high", 0.8
        elif total_dependents > 5:
            return "medium", 0.5
        elif total_dependents > 0:
            return "low", 0.3
        else:
            return "none", 0.0

    def get_coupling_metrics(self) -> CouplingMetrics:
        """
        Get coupling metrics for the entire graph.

        ENHANCED: Now includes cross-file coupling statistics.
        """
        metrics = self._get_base_coupling_metrics()

        # NEW: Add cross-file coupling statistics
        if self._cross_file_index:
            cross_file_stats = {
                "total_cross_file_edges": sum(
                    len(locs) for locs in self._cross_file_index._dependents.values()
                ),
                "files_with_cross_file_deps": len(self._cross_file_index._file_imports),
                "most_imported_symbols": self._get_most_imported_symbols()
            }
            metrics.cross_file_coupling = cross_file_stats

        return metrics

    def _get_most_imported_symbols(self, limit: int = 10) -> List[Tuple[str, int]]:
        """Get symbols with most cross-file dependents."""
        if not self._cross_file_index:
            return []

        symbol_counts = [
            (symbol, len(locs))
            for symbol, locs in self._cross_file_index._dependents.items()
        ]
        symbol_counts.sort(key=lambda x: -x[1])
        return symbol_counts[:limit]
```

### Integration Point 2: IncrementalDependencyGraph

**File**: `historepo_ai/src/services/graph/incremental_dependency_graph.py`

**Current**: Per-commit graph snapshots that delegate to `RustworkxDependencyGraph`.

**Integration**: Each commit snapshot should have its own cross-file index.

```python
class IncrementalDependencyGraph:
    def __init__(self, commit_hash: str, base_graph: Optional[RustworkxDependencyGraph] = None):
        self.commit_hash = commit_hash

        if base_graph is not None:
            self._graph = self._deep_copy_graph(base_graph)
        else:
            self._graph = create_dependency_graph(commit_hash)

        # NEW: Cross-file index for this commit snapshot
        self._cross_file_index: Optional[PrecomputedDependencyIndex] = None

        # Change tracking
        self._added_symbols: Set[str] = set()
        self._removed_symbols: Set[str] = set()
        self._modified_symbols: Set[str] = set()
        self._added_edges: Set[Tuple[str, str]] = set()
        self._removed_edges: Set[Tuple[str, str]] = set()

    def build_cross_file_index(self, repo_path: str):
        """
        Build cross-file index for this commit's snapshot.

        Should be called after graph is populated with symbols.
        """
        from services.cross_file.precomputed_dependency_index import PrecomputedDependencyIndex

        self._cross_file_index = PrecomputedDependencyIndex(repo_path)

        # Use SCIP registry from current graph for disambiguation
        scip_registry = self._build_scip_registry()
        self._cross_file_index.build_index(scip_registry)

        # Attach to underlying graph for unified queries
        self._graph.set_cross_file_index(self._cross_file_index)

    def _build_scip_registry(self) -> Dict[str, dict]:
        """Build registry from symbols in the graph for SCIP disambiguation."""
        registry = {}
        for symbol_id, data in self._graph.iter_symbols():
            name = data.get("display_name", "")
            kind = data.get("kind", "")

            # Only register architectural symbols
            if name and kind in ("class", "function", "method"):
                registry[name] = {
                    "qualified_id": symbol_id,
                    "kind": kind,
                    "file": data.get("file_path", "")
                }
        return registry

    # Delegated methods now benefit from cross-file augmentation
    def get_dependents(self, symbol_id: str, include_cross_file: bool = True) -> List[str]:
        """Get symbols that depend on this symbol (with optional cross-file)."""
        return self._graph.get_dependents(symbol_id, include_cross_file)

    def analyze_impact(self, symbol_id: str) -> "ImpactAnalysis":
        """Analyze impact of changing a symbol (includes cross-file)."""
        return self._graph.analyze_impact(symbol_id)

    def get_coupling_metrics(self) -> "CouplingMetrics":
        """Get coupling metrics (includes cross-file stats)."""
        return self._graph.get_coupling_metrics()

    # Serialization must include cross-file index
    def to_dict(self) -> Dict[str, Any]:
        """Serialize the graph to a dictionary."""
        data = {
            'commit_hash': self.commit_hash,
            'graph': self._graph.to_dict(),
            'added_symbols': list(self._added_symbols),
            'removed_symbols': list(self._removed_symbols),
            'modified_symbols': list(self._modified_symbols),
        }

        # NEW: Include cross-file index if present
        if self._cross_file_index:
            data['cross_file_index'] = {
                'dependents': {
                    k: [loc.__dict__ for loc in v]
                    for k, v in self._cross_file_index._dependents.items()
                },
                'file_imports': {
                    k: [vars(i) for i in v]
                    for k, v in self._cross_file_index._file_imports.items()
                },
                'symbol_registry': self._cross_file_index._symbol_registry
            }

        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "IncrementalDependencyGraph":
        """Deserialize from a dictionary."""
        graph = RustworkxDependencyGraph.from_dict(data['graph'])
        instance = cls(data['commit_hash'], graph)
        instance._added_symbols = set(data.get('added_symbols', []))
        instance._removed_symbols = set(data.get('removed_symbols', []))
        instance._modified_symbols = set(data.get('modified_symbols', []))

        # NEW: Restore cross-file index if present
        if 'cross_file_index' in data:
            from services.cross_file.precomputed_dependency_index import (
                PrecomputedDependencyIndex, DependencyLocation, DependencyType, ImportInfo
            )

            index = PrecomputedDependencyIndex()

            for key, locs in data['cross_file_index'].get('dependents', {}).items():
                index._dependents[key] = [
                    DependencyLocation(
                        file=loc['file'],
                        line=loc['line'],
                        type=DependencyType(loc['type']),
                        code_snippet=loc.get('code_snippet', ''),
                        confidence=loc.get('confidence', 1.0)
                    )
                    for loc in locs
                ]

            for file_path, imports in data['cross_file_index'].get('file_imports', {}).items():
                index._file_imports[file_path] = [
                    ImportInfo(
                        symbol_name=i['symbol_name'],
                        source_module=i['source_module'],
                        alias=i.get('alias'),
                        line_number=i['line_number']
                    )
                    for i in imports
                ]

            index._symbol_registry = data['cross_file_index'].get('symbol_registry', {})

            instance._cross_file_index = index
            instance._graph.set_cross_file_index(index)

        return instance
```

### Integration Point 3: CouplingService

**File**: `historepo_ai/src/services/coupling_service.py`

**Current**: Tracks file co-change patterns (temporal coupling at file level).

**Integration**: Augment impact analysis with symbol-level cross-file data.

```python
class CouplingService:
    def __init__(
        self,
        git_service: GitService,
        store: BaseStore,
        coupling_threshold: float = 0.7,
        max_files_per_commit: int = 15,
        min_commits_threshold: int = 3,
        recency_half_life_days: int = 180,
        cross_file_index: Optional["PrecomputedDependencyIndex"] = None  # NEW
    ):
        self.git_service = git_service
        self.store = store
        self.coupling_threshold = coupling_threshold
        self.max_files_per_commit = max_files_per_commit
        self.min_commits_threshold = min_commits_threshold
        self.recency_half_life_days = recency_half_life_days
        self.repo_id = git_service.repo_path

        # NEW: Cross-file index for symbol-level analysis
        self._cross_file_index = cross_file_index

        # ... rest of initialization

    def set_cross_file_index(self, index: "PrecomputedDependencyIndex"):
        """Attach cross-file index for enhanced analysis."""
        self._cross_file_index = index

    async def analyze_impact(self, file_path: str) -> CouplingResult:
        """
        Analyze the impact of changing a file based on temporal coupling.

        ENHANCED: Now includes symbol-level cross-file dependencies.
        """
        coupled_files = await self.get_coupled_files(file_path)

        # NEW: Augment with cross-file symbol dependencies
        if self._cross_file_index:
            symbol_usages = self._get_symbol_usages_for_file(file_path)

            for symbol, locations in symbol_usages.items():
                for loc in locations:
                    if loc.file != file_path:
                        self._augment_coupling(coupled_files, loc.file, loc.type.value)

        total_commits = self._file_commit_count.get(file_path, 0)
        avg_coupling = (
            sum(f["coupling_strength"] for f in coupled_files) / len(coupled_files)
            if coupled_files else 0.0
        )

        insufficient_history = total_commits < self.min_commits_threshold

        warning_threshold = 0.80
        warning_files = [
            cf["file"] for cf in coupled_files
            if cf.get("coupling_strength", 0) >= warning_threshold
        ]

        return CouplingResult(
            file_path=file_path,
            coupled_files=coupled_files,
            total_commits=total_commits,
            coupling_strength=avg_coupling,
            warning_files=warning_files,
            analyzed_commits=self._analyzed_commits,
            skipped_large_commits=self._skipped_large_commits,
            insufficient_history=insufficient_history
        )

    def _get_symbol_usages_for_file(self, file_path: str) -> Dict[str, List["DependencyLocation"]]:
        """Get cross-file usages of symbols defined in this file."""
        usages = {}
        if not self._cross_file_index:
            return usages

        # Find symbols that might be defined in this file
        for symbol_key, locations in self._cross_file_index._dependents.items():
            # Check if this symbol is likely defined in our file
            # (Simple heuristic: file path appears in symbol key)
            if file_path.replace('.py', '').replace('/', '.') in symbol_key:
                # Get usages from OTHER files only
                usages[symbol_key] = [l for l in locations if l.file != file_path]

        return usages

    def _augment_coupling(
        self,
        coupled_files: List[Dict],
        file_path: str,
        dep_type: str
    ):
        """Add or augment coupling entry for a file."""
        for cf in coupled_files:
            if cf["file"] == file_path:
                # Already exists - augment
                cf["cross_file_dep_types"] = cf.get("cross_file_dep_types", [])
                cf["cross_file_dep_types"].append(dep_type)
                return

        # New entry
        coupled_files.append({
            "file": file_path,
            "coupling_strength": 0.5,  # Baseline for symbol-level coupling
            "co_occurrences": 0,  # No temporal data
            "neighbor_commits": 0,
            "cross_file_dep_types": [dep_type],
            "source": "cross_file_index"  # Mark source
        })
```

### Integration Point 4: BreakingChangeDetector

**File**: `historepo_ai/src/services/temporal/breaking_change_detector.py`

**Critical**: This is where the real value emerges - detecting breaks in cross-file callers.

```python
class BreakingChangeDetector:
    def __init__(self, git_service: GitService, scip_service):
        self.git_service = git_service
        self.scip_service = scip_service
        self._alerts: List[BreakingChangeAlert] = []

    def _find_all_dependents(
        self,
        symbol_id: str,
        graph: Union[DependencyGraph, NetworkXDependencyGraph]
    ) -> List[str]:
        """
        Find ALL symbols that depend on the given symbol.

        ENHANCED: Includes cross-file dependents for complete impact analysis.
        """
        # In-graph dependents (SCIP-based)
        direct_dependents = []
        if isinstance(graph, (NetworkXDependencyGraph, RustworkxDependencyGraph)):
            direct_dependents = graph.get_dependents(symbol_id, include_cross_file=False)
        else:
            # Legacy DependencyGraph fallback
            for edge in graph.edges:
                if edge.target_symbol == symbol_id and edge.is_active:
                    direct_dependents.append(edge.source_symbol)

        # NEW: Cross-file dependents
        cross_file_dependents = []
        if hasattr(graph, '_cross_file_index') and graph._cross_file_index:
            display_name = graph.get_display_name(symbol_id)
            cross_file_locs = graph._cross_file_index.get_dependents(display_name)
            cross_file_dependents = [f"{loc.file}:{loc.line}" for loc in cross_file_locs]

        return list(set(direct_dependents) | set(cross_file_dependents))

    def _find_transitive_dependents(
        self,
        symbol_id: str,
        graph: Union[DependencyGraph, NetworkXDependencyGraph],
        max_depth: int = 5
    ) -> Set[str]:
        """
        Find all transitive dependents including cross-file.
        """
        if isinstance(graph, (NetworkXDependencyGraph, RustworkxDependencyGraph)):
            # Use optimized method with cross-file awareness
            transitive = graph.get_transitive_dependents(symbol_id, max_depth)

            # Add cross-file (these don't have transitive chains in our model)
            if hasattr(graph, '_cross_file_index') and graph._cross_file_index:
                display_name = graph.get_display_name(symbol_id)
                cross_file_locs = graph._cross_file_index.get_dependents(display_name)
                transitive.update(f"{loc.file}:{loc.line}" for loc in cross_file_locs)

            return transitive

        # Legacy BFS fallback
        visited = set()
        queue = [(symbol_id, 0)]

        while queue:
            current, depth = queue.pop(0)
            if current in visited or depth > max_depth:
                continue
            visited.add(current)

            for edge in graph.edges:
                if edge.target_symbol == current and edge.is_active:
                    if edge.source_symbol not in visited:
                        queue.append((edge.source_symbol, depth + 1))

        visited.discard(symbol_id)
        return visited

    def _calculate_risk_level(
        self,
        change_type: ChangeType,
        dependent_count: int,
        symbol_id: str,
        graph: DependencyGraph
    ) -> BreakingChangeRisk:
        """
        Calculate risk level for a change.

        ENHANCED: Cross-file dependents escalate risk.
        """
        base_risk = self.CHANGE_RISK_WEIGHTS.get(change_type, 0.0)

        # Adjust for dependencies (now includes cross-file)
        if dependent_count > 20:
            base_risk = min(1.0, base_risk + 0.3)
        elif dependent_count > 10:
            base_risk = min(1.0, base_risk + 0.2)
        elif dependent_count > 5:
            base_risk = min(1.0, base_risk + 0.1)

        # Check if symbol is in hotspots
        if symbol_id in graph.hotspots:
            base_risk = min(1.0, base_risk + 0.15)

        # NEW: Cross-file specific escalation
        # If most dependents are cross-file, the change is MORE risky
        # because they're in different files (harder to find/update)
        if hasattr(graph, '_cross_file_index') and graph._cross_file_index:
            display_name = graph.get_display_name(symbol_id) if hasattr(graph, 'get_display_name') else symbol_id
            cross_file_count = len(graph._cross_file_index.get_dependents(display_name))
            if cross_file_count > dependent_count * 0.5:
                # More than half of dependents are cross-file
                base_risk = min(1.0, base_risk + 0.1)

        # Convert to risk level
        if base_risk >= 0.8:
            return BreakingChangeRisk.CRITICAL
        elif base_risk >= 0.6:
            return BreakingChangeRisk.HIGH
        elif base_risk >= 0.4:
            return BreakingChangeRisk.MEDIUM
        else:
            return BreakingChangeRisk.LOW
```

---

## Data Structures

### Core Data Classes

```python
from dataclasses import dataclass, field
from typing import Dict, List, Set, Optional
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

    def to_dict(self) -> dict:
        return {
            "file": self.file,
            "line": self.line,
            "type": self.type.value,
            "code_snippet": self.code_snippet,
            "confidence": self.confidence,
        }


@dataclass
class ImportInfo:
    """Parsed import information."""
    symbol_name: str       # "CompressionEngine"
    source_module: str     # "services.compression"
    alias: Optional[str]   # "CE" if aliased
    line_number: int


@dataclass
class SymbolDefinition:
    """A symbol definition from SCIP."""
    name: str              # "CompressionEngine"
    qualified_id: str      # "scip-python...services.compression/CompressionEngine#"
    file_path: str         # "services/compression.py"
    line_number: int
    kind: str              # "class", "function", "method"


class PrecomputedDependencyIndex:
    """
    The main index structure.

    Key insight: All expensive work happens at index time.
    Query time is pure dictionary lookup.
    """

    def __init__(self):
        # symbol_key → list of locations that depend on it
        # Keys are like: "CompressionEngine" or "CompressionEngine#compress()"
        self._dependents: Dict[str, List[DependencyLocation]] = {}

        # file → list of symbols it imports
        self._file_imports: Dict[str, List[ImportInfo]] = {}

        # symbol_name → qualified SCIP ID (for disambiguation)
        self._symbol_registry: Dict[str, SymbolDefinition] = {}

        # file → {variable_name: class_name} (for method call attribution)
        self._variable_types: Dict[str, Dict[str, str]] = {}
```

### Storage Format (JSON)

```json
{
  "version": "1.0",
  "commit": "abc123",
  "timestamp": "2024-01-15T10:30:00Z",
  "dependents": {
    "services.compression/CompressionEngine#": [
      {"file": "app.py", "line": 5, "type": "import", "confidence": 1.0},
      {"file": "app.py", "line": 45, "type": "instantiation", "confidence": 0.98}
    ],
    "services.compression/CompressionEngine#compress().": [
      {"file": "app.py", "line": 46, "type": "method_call", "confidence": 0.95},
      {"file": "handlers/upload.py", "line": 23, "type": "method_call", "confidence": 0.95}
    ]
  },
  "file_imports": {
    "app.py": [
      {"symbol": "CompressionEngine", "module": "services.compression", "line": 5}
    ]
  },
  "symbol_registry": {
    "CompressionEngine": {
      "qualified_id": "scip-python python . 1.0.0 services.compression/CompressionEngine#",
      "file": "services/compression.py",
      "line": 10,
      "kind": "class"
    }
  }
}
```

---

## Implementation Steps

### Step 1: Create the Core Module

**File**: `historepo_ai/src/services/cross_file/precomputed_dependency_index.py`

```python
"""
Pre-computed cross-file dependency index.

This module provides instant query-time lookups for cross-file dependencies
by doing all ripgrep work at index time.

Architecture:
- INDEX TIME: Parse imports + ripgrep usages + store edges
- QUERY TIME: Pure dictionary lookup (O(1))
"""

import re
import subprocess
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, List, Set, Optional, Tuple
from enum import Enum
import json


class DependencyType(Enum):
    IMPORT = "import"
    INSTANTIATION = "instantiation"
    METHOD_CALL = "method_call"
    INHERITANCE = "inheritance"
    TYPE_HINT = "type_hint"


@dataclass
class DependencyLocation:
    file: str
    line: int
    type: DependencyType
    code_snippet: str = ""
    confidence: float = 1.0


@dataclass
class ImportInfo:
    symbol_name: str
    source_module: str
    alias: Optional[str]
    line_number: int


class PrecomputedDependencyIndex:
    """
    Pre-computed cross-file dependency index.

    Usage:
        # At index time (once per commit):
        index = PrecomputedDependencyIndex(repo_path)
        index.build_index()
        index.save("index.json")

        # At query time (instant):
        index = PrecomputedDependencyIndex.load("index.json")
        deps = index.get_dependents("CompressionEngine")
        method_callers = index.get_method_callers("CompressionEngine", "compress")
    """

    def __init__(self, repo_path: str = "."):
        self.repo_path = Path(repo_path)
        self._dependents: Dict[str, List[DependencyLocation]] = {}
        self._file_imports: Dict[str, List[ImportInfo]] = {}
        self._symbol_registry: Dict[str, dict] = {}
        self._variable_types: Dict[str, Dict[str, str]] = {}

    # =========================================================================
    # INDEX TIME METHODS (Do all work here)
    # =========================================================================

    def build_index(self, scip_registry: Optional[Dict] = None):
        """
        Build the complete dependency index.

        This is the expensive operation - runs once per commit.
        """
        if scip_registry:
            self._symbol_registry = scip_registry

        # Process each Python file
        for py_file in self.repo_path.rglob("*.py"):
            if self._should_skip(py_file):
                continue

            rel_path = str(py_file.relative_to(self.repo_path))
            content = py_file.read_text(errors='ignore')

            self._index_file(rel_path, content)

    def _index_file(self, file_path: str, content: str):
        """
        Index a single file: parse imports AND find usages immediately.

        This is the key optimization - we do ripgrep PER FILE as we
        process it, not at query time.
        """
        # Step 1: Parse imports
        imports = self._parse_imports(content)
        self._file_imports[file_path] = imports

        # Step 2: Track variable assignments for method call attribution
        var_types = self._track_variable_assignments(content, imports)
        self._variable_types[file_path] = var_types

        # Step 3: For each import, find usages IN THIS FILE
        for imp in imports:
            qualified_key = self._get_qualified_key(imp)

            # Record the import itself
            self._add_dependent(qualified_key, DependencyLocation(
                file=file_path,
                line=imp.line_number,
                type=DependencyType.IMPORT,
                confidence=1.0
            ))

            # Find all usages
            usages = self._find_usages_in_content(content, imp.symbol_name, imp.alias)

            for usage in usages:
                self._add_dependent(qualified_key, DependencyLocation(
                    file=file_path,
                    line=usage["line"],
                    type=DependencyType(usage["type"]),
                    code_snippet=usage.get("code", ""),
                    confidence=usage.get("confidence", 0.9)
                ))

                # If it's a method call, also index the method
                if usage["type"] == "method_call" and usage.get("method"):
                    method_key = f"{qualified_key}{usage['method']}()."
                    self._add_dependent(method_key, DependencyLocation(
                        file=file_path,
                        line=usage["line"],
                        type=DependencyType.METHOD_CALL,
                        code_snippet=usage.get("code", ""),
                        confidence=usage.get("confidence", 0.9)
                    ))

    def _parse_imports(self, content: str) -> List[ImportInfo]:
        """Parse Python import statements."""
        imports = []
        lines = content.split('\n')

        for line_num, line in enumerate(lines, 1):
            # from module import Symbol
            match = re.match(
                r'from\s+([\w.]+)\s+import\s+(\w+)(?:\s+as\s+(\w+))?',
                line.strip()
            )
            if match:
                imports.append(ImportInfo(
                    symbol_name=match.group(2),
                    source_module=match.group(1),
                    alias=match.group(3),
                    line_number=line_num
                ))

            # from module import Symbol1, Symbol2
            multi_match = re.match(
                r'from\s+([\w.]+)\s+import\s+(.+)',
                line.strip()
            )
            if multi_match and ',' in multi_match.group(2):
                module = multi_match.group(1)
                symbols_part = multi_match.group(2)
                for sym in symbols_part.split(','):
                    sym = sym.strip()
                    if ' as ' in sym:
                        name, alias = sym.split(' as ')
                        imports.append(ImportInfo(
                            symbol_name=name.strip(),
                            source_module=module,
                            alias=alias.strip(),
                            line_number=line_num
                        ))
                    elif sym and sym[0].isupper():  # Likely a class
                        imports.append(ImportInfo(
                            symbol_name=sym,
                            source_module=module,
                            alias=None,
                            line_number=line_num
                        ))

        return imports

    def _track_variable_assignments(
        self,
        content: str,
        imports: List[ImportInfo]
    ) -> Dict[str, str]:
        """
        Track variable assignments to attribute method calls.

        Example:
            engine = CompressionEngine()
            engine.compress(data)  # We can now attribute this to CompressionEngine
        """
        var_types = {}
        imported_names = {imp.alias or imp.symbol_name: imp.symbol_name for imp in imports}

        for line in content.split('\n'):
            # Match: var = ClassName(
            match = re.match(r'(\w+)\s*=\s*(\w+)\s*\(', line.strip())
            if match:
                var_name = match.group(1)
                class_name = match.group(2)
                if class_name in imported_names:
                    var_types[var_name] = imported_names[class_name]

        return var_types

    def _find_usages_in_content(
        self,
        content: str,
        symbol_name: str,
        alias: Optional[str] = None
    ) -> List[dict]:
        """Find all usages of a symbol in file content."""
        usages = []
        search_name = alias or symbol_name
        lines = content.split('\n')

        for line_num, line in enumerate(lines, 1):
            stripped = line.strip()

            # Skip import lines
            if stripped.startswith('from ') or stripped.startswith('import '):
                continue

            # Instantiation: ClassName(
            if re.search(rf'\b{search_name}\s*\(', line):
                usages.append({
                    "line": line_num,
                    "type": "instantiation",
                    "code": stripped,
                    "confidence": 0.98
                })

            # Inheritance: class Foo(ClassName)
            if re.search(rf'class\s+\w+\s*\([^)]*{search_name}', line):
                usages.append({
                    "line": line_num,
                    "type": "inheritance",
                    "code": stripped,
                    "confidence": 0.99
                })

            # Type hint: : ClassName
            if re.search(rf':\s*{search_name}\b', line):
                usages.append({
                    "line": line_num,
                    "type": "type_hint",
                    "code": stripped,
                    "confidence": 0.95
                })

            # Method calls on variables of this type
            # This uses _variable_types populated earlier
            method_matches = re.finditer(r'(\w+)\.(\w+)\s*\(', line)
            for match in method_matches:
                var_name = match.group(1)
                method_name = match.group(2)
                # We'll check var_types later when we have the file context
                usages.append({
                    "line": line_num,
                    "type": "method_call",
                    "method": method_name,
                    "var_name": var_name,
                    "code": stripped,
                    "confidence": 0.85  # Lower until we confirm via var_types
                })

        return usages

    def _get_qualified_key(self, imp: ImportInfo) -> str:
        """Get the qualified key for an import."""
        # Check if we have SCIP info for disambiguation
        if imp.symbol_name in self._symbol_registry:
            return self._symbol_registry[imp.symbol_name].get(
                "qualified_id",
                f"{imp.source_module}/{imp.symbol_name}#"
            )
        return f"{imp.source_module}/{imp.symbol_name}#"

    def _add_dependent(self, symbol_key: str, location: DependencyLocation):
        """Add a dependency location to the index."""
        if symbol_key not in self._dependents:
            self._dependents[symbol_key] = []

        # Avoid duplicates
        existing = self._dependents[symbol_key]
        for loc in existing:
            if loc.file == location.file and loc.line == location.line:
                return

        self._dependents[symbol_key].append(location)

    def _should_skip(self, path: Path) -> bool:
        """Check if a path should be skipped during indexing."""
        skip_patterns = [
            'venv', 'virtualenv', '.venv', 'env',
            'node_modules', '__pycache__', '.git',
            'build', 'dist', '.eggs', '*.egg-info'
        ]
        path_str = str(path)
        return any(pattern in path_str for pattern in skip_patterns)

    # =========================================================================
    # QUERY TIME METHODS (Instant lookups)
    # =========================================================================

    def get_dependents(self, symbol: str) -> List[DependencyLocation]:
        """
        Get all locations that depend on a symbol.

        THIS IS INSTANT - just a dictionary lookup.

        Args:
            symbol: Either simple name ("CompressionEngine") or
                   qualified ("services.compression/CompressionEngine#")
        """
        # Try exact match first
        if symbol in self._dependents:
            return self._dependents[symbol]

        # Try to find by simple name
        for key, locations in self._dependents.items():
            if key.endswith(f"/{symbol}#") or key.endswith(f"/{symbol}()."):
                return locations

        return []

    def get_method_callers(
        self,
        class_name: str,
        method_name: str
    ) -> List[DependencyLocation]:
        """
        Get all locations that call a specific method.

        THIS IS INSTANT - just dictionary lookups.
        """
        results = []

        # Build possible keys
        patterns = [
            f"#{method_name}().",
            f"/{class_name}#{method_name}().",
        ]

        for key, locations in self._dependents.items():
            for pattern in patterns:
                if pattern in key:
                    results.extend(locations)
                    break

        return results

    def get_class_dependents(self, class_name: str) -> List[DependencyLocation]:
        """Get all files that depend on a class (any usage type)."""
        results = []

        for key, locations in self._dependents.items():
            if f"/{class_name}#" in key or key.endswith(f"/{class_name}#"):
                results.extend(locations)

        return results

    def get_files_importing(self, symbol_name: str) -> List[str]:
        """Get list of files that import a symbol."""
        files = []
        for file_path, imports in self._file_imports.items():
            for imp in imports:
                if imp.symbol_name == symbol_name:
                    files.append(file_path)
                    break
        return files

    # =========================================================================
    # PERSISTENCE
    # =========================================================================

    def save(self, path: str):
        """Save index to JSON file."""
        data = {
            "version": "1.0",
            "dependents": {
                k: [loc.__dict__ for loc in v]
                for k, v in self._dependents.items()
            },
            "file_imports": {
                k: [{"symbol": i.symbol_name, "module": i.source_module,
                     "alias": i.alias, "line": i.line_number} for i in v]
                for k, v in self._file_imports.items()
            },
            "symbol_registry": self._symbol_registry,
        }

        Path(path).write_text(json.dumps(data, indent=2))

    @classmethod
    def load(cls, path: str) -> "PrecomputedDependencyIndex":
        """Load index from JSON file."""
        data = json.loads(Path(path).read_text())

        index = cls()

        for key, locations in data.get("dependents", {}).items():
            index._dependents[key] = [
                DependencyLocation(
                    file=loc["file"],
                    line=loc["line"],
                    type=DependencyType(loc["type"]),
                    code_snippet=loc.get("code_snippet", ""),
                    confidence=loc.get("confidence", 1.0)
                )
                for loc in locations
            ]

        for file_path, imports in data.get("file_imports", {}).items():
            index._file_imports[file_path] = [
                ImportInfo(
                    symbol_name=i["symbol"],
                    source_module=i["module"],
                    alias=i.get("alias"),
                    line_number=i["line"]
                )
                for i in imports
            ]

        index._symbol_registry = data.get("symbol_registry", {})

        return index
```

### Step 2: Integrate with SCIP for Disambiguation

**File**: `historepo_ai/src/services/cross_file/scip_integration.py`

```python
"""
Integration between SCIP registry and cross-file dependency index.

Uses SCIP's fully-qualified symbol IDs to disambiguate when multiple
classes have the same name.
"""

from typing import Dict, Optional
from .precomputed_dependency_index import PrecomputedDependencyIndex


def build_scip_registry(scip_index: list) -> Dict[str, dict]:
    """
    Build a registry from SCIP index for disambiguation.

    Args:
        scip_index: List of SCIP symbol entries

    Returns:
        Dict mapping simple names to qualified info
    """
    registry = {}

    for item in scip_index:
        symbol = item.get("symbol", "")

        # Skip local symbols
        if symbol.startswith("local "):
            continue

        # Only index classes and functions (architectural symbols)
        if not (symbol.endswith("#") or symbol.endswith("().")):
            continue

        # Extract simple name and qualified ID
        simple_name = _extract_simple_name(symbol)

        if simple_name:
            # If collision, keep the one from the main source (not tests)
            if simple_name in registry:
                existing = registry[simple_name]
                if "test" in existing.get("file", "").lower():
                    # Replace test file entry with non-test
                    pass
                else:
                    continue  # Keep existing non-test entry

            registry[simple_name] = {
                "qualified_id": symbol,
                "kind": _determine_kind(symbol),
                # File path can be extracted from SCIP or passed separately
            }

    return registry


def _extract_simple_name(scip_id: str) -> Optional[str]:
    """Extract simple name from SCIP ID."""
    # Class: .../ClassName#
    if scip_id.endswith("#"):
        parts = scip_id.split("/")
        if parts:
            return parts[-1].rstrip("#").strip("`")

    # Function: .../function_name().
    if scip_id.endswith("()."):
        parts = scip_id.split("/")
        if parts:
            name = parts[-1].rstrip("().").strip("`")
            if "#" not in name:
                return name

    return None


def _determine_kind(scip_id: str) -> str:
    """Determine symbol kind from SCIP ID."""
    if "#" in scip_id and "()" in scip_id:
        return "method"
    elif scip_id.endswith("#"):
        return "class"
    elif scip_id.endswith("()."):
        return "function"
    return "unknown"
```

### Step 3: Create the Query API

**File**: `historepo_ai/src/services/cross_file/dependency_query.py`

```python
"""
Query API for cross-file dependencies.

Provides high-level methods for common queries like:
- "What breaks if I change this method?"
- "What files depend on this class?"
"""

from typing import List, Dict, Any
from dataclasses import dataclass
from .precomputed_dependency_index import PrecomputedDependencyIndex, DependencyLocation


@dataclass
class RefactoringImpact:
    """Impact analysis for a refactoring operation."""
    symbol: str
    total_dependents: int
    files_affected: List[str]
    by_type: Dict[str, int]
    locations: List[DependencyLocation]
    high_risk_files: List[str]  # Files with inheritance dependencies


class DependencyQueryService:
    """
    High-level query service for dependency analysis.

    All queries are O(1) - just dictionary lookups on pre-computed index.
    """

    def __init__(self, index: PrecomputedDependencyIndex):
        self._index = index

    def analyze_method_refactoring(
        self,
        class_name: str,
        method_name: str
    ) -> RefactoringImpact:
        """
        Analyze impact of changing a method signature.

        Use case: "If I make compress() async, what breaks?"
        """
        locations = self._index.get_method_callers(class_name, method_name)

        files = list(set(loc.file for loc in locations))
        by_type = {}
        for loc in locations:
            by_type[loc.type.value] = by_type.get(loc.type.value, 0) + 1

        return RefactoringImpact(
            symbol=f"{class_name}.{method_name}()",
            total_dependents=len(locations),
            files_affected=files,
            by_type=by_type,
            locations=locations,
            high_risk_files=[]  # Methods rarely have inheritance risk
        )

    def analyze_class_change(self, class_name: str) -> RefactoringImpact:
        """
        Analyze impact of changing a class API.

        Use case: "If I change CompressionEngine, what breaks?"
        """
        locations = self._index.get_class_dependents(class_name)

        files = list(set(loc.file for loc in locations))
        by_type = {}
        high_risk = []

        for loc in locations:
            by_type[loc.type.value] = by_type.get(loc.type.value, 0) + 1
            if loc.type.value == "inheritance":
                high_risk.append(loc.file)

        return RefactoringImpact(
            symbol=class_name,
            total_dependents=len(locations),
            files_affected=files,
            by_type=by_type,
            locations=locations,
            high_risk_files=list(set(high_risk))
        )

    def get_dependency_graph_data(self, symbol: str) -> Dict[str, Any]:
        """
        Get data for visualizing dependency graph.
        """
        locations = self._index.get_dependents(symbol)

        nodes = [{"id": symbol, "type": "target"}]
        edges = []

        for loc in locations:
            node_id = f"{loc.file}:{loc.line}"
            nodes.append({
                "id": node_id,
                "file": loc.file,
                "line": loc.line,
                "type": loc.type.value
            })
            edges.append({
                "source": node_id,
                "target": symbol,
                "type": loc.type.value
            })

        return {"nodes": nodes, "edges": edges}
```

### Step 4: Integrate with TemporalSCIPService

**File**: `historepo_ai/src/services/temporal/temporal_scip_service.py`

This is the orchestration point where cross-file indexing should be triggered during repository analysis.

```python
class TemporalSCIPService:
    async def analyze_repository(
        self,
        commit_range: Optional[str] = None,
        build_cross_file_index: bool = True  # NEW parameter
    ):
        """
        Analyze repository with optional cross-file indexing.
        """
        # ... existing commit enumeration and SCIP indexing ...

        for commit in commits:
            # Build SCIP-based incremental graph (existing)
            graph = await self._build_commit_graph(commit)

            # NEW: Build cross-file index for this commit
            if build_cross_file_index:
                worktree_path = await self._checkout_commit(commit)
                try:
                    graph.build_cross_file_index(str(worktree_path))
                finally:
                    await self._cleanup_worktree(worktree_path)

            # Store the graph (now includes cross-file index)
            await self._store_graph(commit, graph)

    async def get_symbol_evolution(
        self,
        symbol_name: str,
        commits: List[str]
    ) -> List[Dict]:
        """
        Get symbol evolution including cross-file dependency changes.

        ENHANCED: Now tracks cross-file dependent count over time.
        """
        evolution = []

        for commit in commits:
            graph = await self._load_graph(commit)
            symbol_id = self._resolve_symbol_id(symbol_name, graph)

            if not symbol_id:
                continue

            # Existing evolution data
            snapshot = graph.get_symbol(symbol_id)

            # NEW: Cross-file dependency evolution
            cross_file_count = 0
            if graph._cross_file_index:
                display_name = graph.get_display_name(symbol_id)
                cross_file_deps = graph._cross_file_index.get_dependents(display_name)
                cross_file_count = len(cross_file_deps)

            evolution.append({
                "commit": commit,
                "timestamp": snapshot.get("timestamp") if snapshot else None,
                "signature": snapshot.get("signature") if snapshot else None,
                "in_graph_dependents": len(graph.get_dependents(symbol_id, include_cross_file=False)),
                "cross_file_dependents": cross_file_count,  # NEW
                "total_dependents": len(graph.get_dependents(symbol_id, include_cross_file=True))  # NEW
            })

        return evolution
```

### Step 5: Add Temporal Support

**File**: `historepo_ai/src/services/cross_file/temporal_dependency.py`

```python
"""
Temporal cross-file dependency tracking.

Build and query dependency indices across commits to understand
how dependencies evolve over time.
"""

from typing import List, Dict, Optional
from dataclasses import dataclass
from pathlib import Path
import subprocess
from .precomputed_dependency_index import PrecomputedDependencyIndex


@dataclass
class DependencySnapshot:
    """Dependency state at a specific commit."""
    commit_hash: str
    timestamp: str
    index: PrecomputedDependencyIndex


@dataclass
class DependencyChange:
    """A change in dependencies between commits."""
    symbol: str
    change_type: str  # "added", "removed", "modified"
    old_count: int
    new_count: int
    added_files: List[str]
    removed_files: List[str]


class TemporalDependencyTracker:
    """
    Track dependency evolution across commits.

    Builds pre-computed indices for each commit, enabling fast
    historical queries.
    """

    def __init__(self, repo_path: str, cache_dir: str = ".portcullis/dep_cache"):
        self.repo_path = Path(repo_path)
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._snapshots: Dict[str, DependencySnapshot] = {}

    def build_snapshot(self, commit_hash: str) -> DependencySnapshot:
        """
        Build dependency index for a specific commit.

        Caches result for fast subsequent access.
        """
        cache_path = self.cache_dir / f"{commit_hash}.json"

        # Check cache
        if cache_path.exists():
            index = PrecomputedDependencyIndex.load(str(cache_path))
            return DependencySnapshot(
                commit_hash=commit_hash,
                timestamp=self._get_commit_timestamp(commit_hash),
                index=index
            )

        # Checkout commit (in worktree to avoid disturbing main)
        worktree_path = self._setup_worktree(commit_hash)

        try:
            # Build index
            index = PrecomputedDependencyIndex(str(worktree_path))
            index.build_index()

            # Cache it
            index.save(str(cache_path))

            snapshot = DependencySnapshot(
                commit_hash=commit_hash,
                timestamp=self._get_commit_timestamp(commit_hash),
                index=index
            )

            self._snapshots[commit_hash] = snapshot
            return snapshot

        finally:
            self._cleanup_worktree(worktree_path)

    def compare_commits(
        self,
        old_commit: str,
        new_commit: str,
        symbol: str
    ) -> DependencyChange:
        """
        Compare dependencies for a symbol between two commits.
        """
        old_snapshot = self.build_snapshot(old_commit)
        new_snapshot = self.build_snapshot(new_commit)

        old_deps = old_snapshot.index.get_dependents(symbol)
        new_deps = new_snapshot.index.get_dependents(symbol)

        old_files = set(d.file for d in old_deps)
        new_files = set(d.file for d in new_deps)

        added = new_files - old_files
        removed = old_files - new_files

        if added and removed:
            change_type = "modified"
        elif added:
            change_type = "added"
        elif removed:
            change_type = "removed"
        else:
            change_type = "unchanged"

        return DependencyChange(
            symbol=symbol,
            change_type=change_type,
            old_count=len(old_deps),
            new_count=len(new_deps),
            added_files=list(added),
            removed_files=list(removed)
        )

    def get_dependency_history(
        self,
        symbol: str,
        commits: List[str]
    ) -> List[Dict]:
        """
        Get dependency count over time for a symbol.

        Useful for visualizing dependency growth.
        """
        history = []

        for commit in commits:
            snapshot = self.build_snapshot(commit)
            deps = snapshot.index.get_dependents(symbol)

            history.append({
                "commit": commit,
                "timestamp": snapshot.timestamp,
                "dependent_count": len(deps),
                "files": list(set(d.file for d in deps))
            })

        return history

    def _setup_worktree(self, commit_hash: str) -> Path:
        """Set up git worktree for a commit."""
        worktree_path = self.cache_dir / f"worktree_{commit_hash[:8]}"
        subprocess.run(
            ["git", "worktree", "add", str(worktree_path), commit_hash],
            cwd=self.repo_path,
            capture_output=True
        )
        return worktree_path

    def _cleanup_worktree(self, path: Path):
        """Clean up git worktree."""
        subprocess.run(
            ["git", "worktree", "remove", str(path), "--force"],
            cwd=self.repo_path,
            capture_output=True
        )

    def _get_commit_timestamp(self, commit_hash: str) -> str:
        """Get timestamp for a commit."""
        result = subprocess.run(
            ["git", "show", "-s", "--format=%ci", commit_hash],
            cwd=self.repo_path,
            capture_output=True,
            text=True
        )
        return result.stdout.strip()
```

---

## Language Adapter Framework

For multi-language support, implement language-specific adapters:

**File**: `historepo_ai/src/services/cross_file/language_adapters.py`

```python
"""
Language-specific adapters for import parsing and usage detection.

Each language has different import syntax and usage patterns.
The core algorithm remains the same - only parsing differs.
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Optional
from dataclasses import dataclass
import re


@dataclass
class ImportInfo:
    symbol_name: str
    source_module: str
    alias: Optional[str]
    line_number: int


class LanguageAdapter(ABC):
    """Base class for language-specific parsing."""

    @property
    @abstractmethod
    def file_extensions(self) -> List[str]:
        pass

    @abstractmethod
    def parse_imports(self, content: str) -> List[ImportInfo]:
        pass

    @abstractmethod
    def get_instantiation_pattern(self, symbol_name: str) -> str:
        pass

    @abstractmethod
    def get_method_call_pattern(self, method_name: str) -> str:
        pass

    @abstractmethod
    def get_inheritance_pattern(self, symbol_name: str) -> str:
        pass


class PythonAdapter(LanguageAdapter):
    @property
    def file_extensions(self) -> List[str]:
        return [".py"]

    def parse_imports(self, content: str) -> List[ImportInfo]:
        imports = []
        for i, line in enumerate(content.split('\n'), 1):
            match = re.match(r'from\s+([\w.]+)\s+import\s+(\w+)(?:\s+as\s+(\w+))?', line)
            if match:
                imports.append(ImportInfo(
                    symbol_name=match.group(2),
                    source_module=match.group(1),
                    alias=match.group(3),
                    line_number=i
                ))
        return imports

    def get_instantiation_pattern(self, symbol_name: str) -> str:
        return rf'\b{symbol_name}\s*\('

    def get_method_call_pattern(self, method_name: str) -> str:
        return rf'\.{method_name}\s*\('

    def get_inheritance_pattern(self, symbol_name: str) -> str:
        return rf'class\s+\w+\s*\([^)]*{symbol_name}'


class TypeScriptAdapter(LanguageAdapter):
    @property
    def file_extensions(self) -> List[str]:
        return [".ts", ".tsx", ".js", ".jsx"]

    def parse_imports(self, content: str) -> List[ImportInfo]:
        imports = []
        for i, line in enumerate(content.split('\n'), 1):
            # import { Symbol } from 'module'
            match = re.match(r'import\s+\{([^}]+)\}\s+from\s+[\'"]([^\'"]+)[\'"]', line)
            if match:
                symbols = match.group(1).split(',')
                module = match.group(2)
                for sym in symbols:
                    sym = sym.strip()
                    if ' as ' in sym:
                        name, alias = sym.split(' as ')
                        imports.append(ImportInfo(name.strip(), module, alias.strip(), i))
                    else:
                        imports.append(ImportInfo(sym, module, None, i))
        return imports

    def get_instantiation_pattern(self, symbol_name: str) -> str:
        return rf'\bnew\s+{symbol_name}\s*\('

    def get_method_call_pattern(self, method_name: str) -> str:
        return rf'\.{method_name}\s*\('

    def get_inheritance_pattern(self, symbol_name: str) -> str:
        return rf'extends\s+{symbol_name}\b'


class JavaAdapter(LanguageAdapter):
    @property
    def file_extensions(self) -> List[str]:
        return [".java"]

    def parse_imports(self, content: str) -> List[ImportInfo]:
        imports = []
        for i, line in enumerate(content.split('\n'), 1):
            match = re.match(r'import\s+([\w.]+)\.(\w+);', line)
            if match:
                imports.append(ImportInfo(
                    symbol_name=match.group(2),
                    source_module=match.group(1),
                    alias=None,
                    line_number=i
                ))
        return imports

    def get_instantiation_pattern(self, symbol_name: str) -> str:
        return rf'\bnew\s+{symbol_name}\s*\('

    def get_method_call_pattern(self, method_name: str) -> str:
        return rf'\.{method_name}\s*\('

    def get_inheritance_pattern(self, symbol_name: str) -> str:
        return rf'extends\s+{symbol_name}\b'


# Registry
ADAPTERS = {
    "python": PythonAdapter(),
    "typescript": TypeScriptAdapter(),
    "javascript": TypeScriptAdapter(),
    "java": JavaAdapter(),
}


def get_adapter(language: str) -> LanguageAdapter:
    return ADAPTERS.get(language.lower(), PythonAdapter())
```

---

## Tool-Level Integration

This section describes how MCP tools should be updated to leverage the cross-file dependency index.

### Tool Changes Summary

| Tool | Current Behavior | Change Required |
|------|------------------|-----------------|
| `predict_change_impact` | Returns SCIP dependents + optional IDE refs | Use unified `graph.analyze_impact()` |
| `historepo_search_then_impact` | Two-phase: generate patterns → agent searches | **Phase 1 becomes optional** |
| `find_symbol_usages` | SCIP-only, misses cross-file | Query both SCIP and cross-file index |
| `get_dependents` | Graph predecessors only | Use `include_cross_file=True` |
| `get_dependency_matrix` | SCIP edges only | Enrich with cross-file counts |
| `get_coupling_stats` | Temporal coupling only | Augment with symbol-level coupling |
| `get_symbol_evolution` | Tracks modifications | Add `cross_file_dependent_count` |
| `get_symbol_risk_profile` | Reverts + oscillation | Include cross-file coupling risk |
| `historepo_quick_safety_check` | Calls `predict_change_impact` | Cascading benefit |
| `historepo_get_edit_context` | Limited cross-file awareness | Add cross-file hotspots |
| `BreakingChangeDetector` | Graph dependents only | Include cross-file callers |

### Tool: predict_change_impact

**File**: `historepo_ai/src/server/agentic_tools.py`

```python
async def handle_predict_change_impact(
    arguments: Dict[str, Any],
    services: Dict[str, Any]
) -> List[TextContent]:
    """
    Predict impact of changing a symbol.

    ENHANCED: Now includes cross-file dependents automatically.
    """
    symbol_name = arguments["symbol_name"]
    file_path = arguments.get("file_path")

    temporal_service = services.get("temporal_scip")
    graph = await temporal_service.get_current_graph()

    # Resolve symbol
    symbol_id = await temporal_service.resolve_symbol(symbol_name, file_path)

    if not symbol_id:
        return [TextContent(type="text", text=f"Symbol '{symbol_name}' not found")]

    # Use unified analyze_impact (now includes cross-file)
    impact = graph.analyze_impact(symbol_id)

    # Format response
    result = f"# Impact Analysis: {impact.display_name}\n\n"
    result += f"**Risk Level:** {impact.risk_level.upper()}\n"
    result += f"**Risk Score:** {impact.risk_score:.2f}\n\n"

    result += "## Dependents\n\n"
    result += f"- **In-graph (SCIP):** {impact.direct_dependents}\n"
    result += f"- **Cross-file:** {impact.cross_file_dependents}\n"  # NEW
    result += f"- **Transitive:** {impact.transitive_dependents}\n"
    result += f"- **Total:** {impact.direct_dependents + impact.cross_file_dependents + impact.transitive_dependents}\n\n"

    result += f"## Affected Files ({len(impact.affected_files)})\n\n"
    for f in impact.affected_files[:20]:
        result += f"- `{f}`\n"

    if len(impact.affected_files) > 20:
        result += f"\n... and {len(impact.affected_files) - 20} more\n"

    return [TextContent(type="text", text=result)]
```

### Tool: historepo_search_then_impact

**File**: `historepo_ai/src/server/agentic_tools.py`

```python
async def handle_search_then_impact(
    arguments: Dict[str, Any],
    services: Dict[str, Any]
) -> List[TextContent]:
    """
    Search for symbol usages and predict impact.

    ENHANCED: If cross-file index exists, skip Phase 1 (pattern generation).
    """
    symbol_name = arguments["symbol_name"]

    temporal_service = services.get("temporal_scip")
    graph = await temporal_service.get_current_graph()

    # Check if cross-file index is available
    has_cross_file_index = (
        hasattr(graph, '_cross_file_index') and
        graph._cross_file_index is not None
    )

    if has_cross_file_index:
        # FAST PATH: Use pre-computed index
        # No need to generate search patterns or invoke agent
        symbol_id = await temporal_service.resolve_symbol(symbol_name)
        impact = graph.analyze_impact(symbol_id)

        # Also get detailed cross-file locations
        cross_file_deps = graph._cross_file_index.get_dependents(symbol_name)

        result = _format_impact_with_cross_file(impact, cross_file_deps)
        return [TextContent(type="text", text=result)]

    else:
        # LEGACY PATH: Fall back to two-phase search
        # (For repositories without cross-file index)
        return await _legacy_search_then_impact(arguments, services)


def _format_impact_with_cross_file(
    impact: ImpactAnalysis,
    cross_file_deps: List[DependencyLocation]
) -> str:
    """Format impact results with detailed cross-file information."""
    result = f"# Impact Analysis: {impact.display_name}\n\n"
    result += f"**Risk Level:** {impact.risk_level.upper()}\n\n"

    # Group cross-file deps by type
    by_type = {}
    for dep in cross_file_deps:
        by_type.setdefault(dep.type.value, []).append(dep)

    result += "## Cross-File Dependencies\n\n"

    for dep_type, deps in by_type.items():
        result += f"### {dep_type.replace('_', ' ').title()} ({len(deps)})\n\n"
        for dep in deps[:10]:
            result += f"- `{dep.file}:{dep.line}`"
            if dep.code_snippet:
                result += f" - `{dep.code_snippet[:50]}...`"
            result += "\n"
        if len(deps) > 10:
            result += f"\n... and {len(deps) - 10} more\n"
        result += "\n"

    return result
```

### Tool: find_symbol_usages

**File**: `historepo_ai/src/server/scip_tools.py`

```python
async def handle_find_symbol_usages(
    arguments: Dict[str, Any],
    services: Dict[str, Any]
) -> List[TextContent]:
    """
    Find all usages of a symbol.

    ENHANCED: Includes cross-file usages.
    """
    symbol_name = arguments["symbol_name"]
    commit_hash = arguments.get("commit_hash")

    scip_service = services.get("scip")
    temporal_service = services.get("temporal_scip")

    # Get graph for commit
    if commit_hash:
        graph = await temporal_service.get_graph_at_commit(commit_hash)
    else:
        graph = await temporal_service.get_current_graph()

    # SCIP-based usages (in-file references)
    scip_usages = await scip_service.find_all_usages_at_commit(
        symbol_name,
        commit_hash or "HEAD"
    )

    # NEW: Cross-file usages
    cross_file_usages = []
    if hasattr(graph, '_cross_file_index') and graph._cross_file_index:
        cross_file_usages = graph._cross_file_index.get_dependents(symbol_name)

    # Format result
    result = f"# Usages of `{symbol_name}`\n\n"
    result += f"**SCIP References:** {len(scip_usages)}\n"
    result += f"**Cross-File Usages:** {len(cross_file_usages)}\n\n"

    # Group by file
    by_file = {}
    for usage in scip_usages:
        f = usage.get("file", "unknown")
        by_file.setdefault(f, {"scip": [], "cross_file": []})
        by_file[f]["scip"].append(usage)

    for usage in cross_file_usages:
        by_file.setdefault(usage.file, {"scip": [], "cross_file": []})
        by_file[usage.file]["cross_file"].append(usage)

    for file_path, usages in sorted(by_file.items()):
        result += f"## `{file_path}`\n\n"

        for u in usages["scip"]:
            is_def = "📍 Def" if u.get("is_definition") else "📎 Ref"
            result += f"- Line {u.get('line')}: {is_def} (SCIP)\n"

        for u in usages["cross_file"]:
            emoji = {"import": "📦", "instantiation": "🔨", "method_call": "📞", "inheritance": "🔗"}.get(u.type.value, "📎")
            result += f"- Line {u.line}: {emoji} {u.type.value}\n"

        result += "\n"

    return [TextContent(type="text", text=result)]
```

### Tool: get_coupling_stats

**File**: `historepo_ai/src/server/mcp_server.py`

```python
async def handle_get_coupling_stats(
    arguments: Dict[str, Any],
    services: Dict[str, Any]
) -> List[TextContent]:
    """
    Get coupling statistics.

    ENHANCED: Includes cross-file symbol-level coupling.
    """
    coupling_service = services.get("coupling")
    temporal_service = services.get("temporal_scip")

    # Temporal coupling (file-level)
    await coupling_service.build_coupling_graph()
    temporal_stats = coupling_service.get_graph_stats()

    # NEW: Cross-file coupling (symbol-level)
    graph = await temporal_service.get_current_graph()
    cross_file_stats = None

    if hasattr(graph, '_cross_file_index') and graph._cross_file_index:
        metrics = graph.get_coupling_metrics()
        cross_file_stats = metrics.cross_file_coupling

    # Format result
    result = "# Coupling Statistics\n\n"

    result += "## Temporal Coupling (File Co-Changes)\n\n"
    result += f"**Files Tracked:** {temporal_stats['total_files']}\n"
    result += f"**Coupling Relationships:** {temporal_stats['total_coupling_edges']}\n"
    result += f"**Average Coupling:** {temporal_stats['average_coupling'] * 100:.1f}%\n\n"

    if cross_file_stats:
        result += "## Cross-File Coupling (Symbol Imports/Usages)\n\n"
        result += f"**Total Edges:** {cross_file_stats['total_cross_file_edges']}\n"
        result += f"**Files with Dependencies:** {cross_file_stats['files_with_cross_file_deps']}\n\n"

        result += "### Most Imported Symbols\n\n"
        for symbol, count in cross_file_stats['most_imported_symbols'][:10]:
            result += f"- `{symbol}`: {count} usages\n"

    return [TextContent(type="text", text=result)]
```

---

## Risk Areas & Mitigations

### Risk 1: Method Call Attribution

**Risk**: `.compress()` could be called on any object, not just the imported class.

**Mitigation**:
- Track variable assignments: `engine = CompressionEngine()` → `engine` is type `CompressionEngine`
- Assign lower confidence (0.85) to unattributed method calls
- For architectural analysis, over-reporting is better than under-reporting

```python
# Track assignments
var_types = {"engine": "CompressionEngine"}

# When we see engine.compress(), we can attribute it
if var_name in var_types:
    confidence = 0.95  # High confidence
else:
    confidence = 0.75  # Lower, might be different class
```

### Risk 2: Aliased Imports

**Risk**: `from x import Foo as Bar` - searching for `Foo` won't find `Bar` usages.

**Mitigation**:
- Parse alias in import statement
- Search for alias OR original name
- Store both in the index

```python
# Parse both
ImportInfo(symbol_name="Foo", alias="Bar", ...)

# Search for both
search_name = imp.alias or imp.symbol_name
```

### Risk 3: Star Imports

**Risk**: `from module import *` - we don't know what symbols are imported.

**Mitigation**:
- Flag star imports for manual review
- Use SCIP registry to enumerate symbols from that module
- Lower confidence for files with star imports

### Risk 4: Dynamic Imports

**Risk**: `importlib.import_module(name)` - can't be statically analyzed.

**Mitigation**:
- Accept this limitation (even VS Code can't handle it)
- Document in results that dynamic imports aren't tracked
- Users can manually review flagged dynamic import patterns

### Risk 5: Index Staleness

**Risk**: Pre-computed index becomes stale as code changes.

**Mitigation**:
- Rebuild index on commit
- Use content hash to detect changes
- Incremental updates for modified files only

### Risk 6: Breaking Existing Functionality

**Risk**: Changes to foundational components could break existing tools.

**Mitigation**:
- All enhancements are **additive** - existing parameters remain unchanged
- New parameter `include_cross_file=True` has sensible default
- Graphs without cross-file index continue to work (graceful degradation)
- Feature flag at service level for gradual rollout

### Risk 7: Large Repositories

**Risk**: Index time could be slow for very large repos.

**Mitigation**:
- Parallel file processing
- Incremental indexing (only changed files)
- Exclude test files, generated code
- Cache aggressively

---

## Migration Strategy

This section describes how to introduce cross-file dependencies **without breaking existing functionality**.

### Principle: Additive Enhancement

All changes follow these rules:
1. **Existing APIs unchanged** - same parameters, same return types
2. **New functionality opt-in** - feature flags control new behavior
3. **Graceful degradation** - works without cross-file index
4. **Backward compatible serialization** - old graphs load without cross-file data

### Phase 1: Core Module (No Breaking Changes)

1. Create `historepo_ai/src/services/cross_file/` directory
2. Implement `PrecomputedDependencyIndex` as standalone module
3. Add unit tests for index build/query
4. **No changes to existing code yet**

### Phase 2: Graph Integration (Additive Only)

1. Add `_cross_file_index` attribute to `RustworkxDependencyGraph` (defaults to `None`)
2. Add `set_cross_file_index()` method
3. Add optional `include_cross_file` parameter to `get_dependents()` (defaults to `True`)
4. Modify `analyze_impact()` to include cross-file if index present
5. Update serialization to optionally include cross-file data

**Key safeguard**: If `_cross_file_index` is `None`, all methods behave exactly as before.

```python
def get_dependents(self, symbol_id: str, include_cross_file: bool = True) -> List[str]:
    scip_deps = self._get_graph_predecessors(symbol_id)

    # Graceful degradation: if no index, return SCIP-only
    if not include_cross_file or not self._cross_file_index:
        return scip_deps

    # Enhancement: include cross-file
    ...
```

### Phase 3: Service Integration (Feature Flag)

1. Add `build_cross_file_index` parameter to `analyze_repository()` (defaults to `False`)
2. Wire up cross-file index building in `TemporalSCIPService`
3. Enable for new repositories first

```python
class TemporalSCIPService:
    def __init__(self, ..., enable_cross_file: bool = False):
        self._enable_cross_file = enable_cross_file

    async def analyze_repository(self, ...):
        if self._enable_cross_file:
            graph.build_cross_file_index(repo_path)
```

### Phase 4: Tool Updates (Backward Compatible)

1. Update `predict_change_impact` to use `analyze_impact()` (already includes cross-file)
2. Update `historepo_search_then_impact` with fast path (falls back to legacy)
3. Update `find_symbol_usages` to merge SCIP + cross-file
4. **All tools continue to work without cross-file index**

### Phase 5: Enable by Default

Once validated:
1. Change `enable_cross_file` default to `True`
2. Change `build_cross_file_index` default to `True`
3. Document new capabilities

### Rollback Plan

If issues are discovered:
1. Set `enable_cross_file=False` in service initialization
2. Existing graphs continue to work (cross-file data ignored if present)
3. No data migration needed - cross-file index is supplementary

### Testing for Regression

```python
def test_no_regression_without_index():
    """Verify behavior unchanged when cross-file index not present."""
    graph = RustworkxDependencyGraph("test")
    # Build graph with SCIP data only (no cross-file index)

    # These should work exactly as before
    deps = graph.get_dependents("some_symbol")
    impact = graph.analyze_impact("some_symbol")
    metrics = graph.get_coupling_metrics()

    # Verify no cross-file data in results
    assert impact.cross_file_dependents == 0
    assert "cross_file_coupling" not in metrics.__dict__ or metrics.cross_file_coupling is None


def test_backward_compatible_deserialization():
    """Verify old graphs load without cross-file data."""
    old_graph_data = {
        "commit_hash": "abc123",
        "graph": {...},  # SCIP-only graph
        # No cross_file_index key
    }

    graph = IncrementalDependencyGraph.from_dict(old_graph_data)

    # Should work, cross-file index is None
    assert graph._cross_file_index is None
    assert graph.get_dependents("symbol") == [...]  # SCIP-only
```

---

## Testing Strategy

### Unit Tests

```python
# tests/test_precomputed_index.py

def test_parse_simple_import():
    content = "from services.compression import CompressionEngine"
    index = PrecomputedDependencyIndex()
    imports = index._parse_imports(content)

    assert len(imports) == 1
    assert imports[0].symbol_name == "CompressionEngine"
    assert imports[0].source_module == "services.compression"


def test_find_instantiation():
    content = """
from services.compression import CompressionEngine

engine = CompressionEngine()
"""
    index = PrecomputedDependencyIndex()
    usages = index._find_usages_in_content(content, "CompressionEngine", None)

    assert any(u["type"] == "instantiation" for u in usages)


def test_query_is_instant():
    import time

    # Build index (slow)
    index = PrecomputedDependencyIndex("test_repo")
    index.build_index()

    # Query (should be instant)
    start = time.time()
    for _ in range(1000):
        index.get_dependents("CompressionEngine")
    elapsed = time.time() - start

    assert elapsed < 0.1  # 1000 queries in < 100ms
```

### Integration Tests

```python
def test_full_workflow():
    # Create test repo structure
    # Build index
    # Query various patterns
    # Verify results match expected
    pass
```

---

## Performance Expectations

| Operation | Expected Time | Notes |
|-----------|---------------|-------|
| Index 100 files | ~1-2 seconds | One-time cost |
| Index 1000 files | ~10-20 seconds | Parallelizable |
| Single query | ~1ms | Dictionary lookup |
| 1000 queries | ~100ms | Amortized |
| Load cached index | ~50ms | JSON parse |

**Break-even point**: ~8 queries make pre-computation worthwhile.

---

## Success Criteria

### Core Index
- [ ] Index builds successfully for Portcullis codebase
- [ ] Queries return in <5ms
- [ ] Method call attribution accuracy >90%
- [ ] No false negatives for import/inheritance/type hints

### Foundational Integration
- [ ] `RustworkxDependencyGraph.get_dependents()` includes cross-file when index present
- [ ] `IncrementalDependencyGraph` serializes/deserializes cross-file index
- [ ] `CouplingService.analyze_impact()` includes symbol-level coupling
- [ ] `BreakingChangeDetector` finds cross-file callers

### Tool Integration
- [ ] `predict_change_impact` shows cross-file dependent count
- [ ] `historepo_search_then_impact` uses fast path when index available
- [ ] `find_symbol_usages` merges SCIP + cross-file results
- [ ] `get_coupling_stats` shows symbol-level coupling metrics

### Regression Prevention
- [ ] All existing tests pass without cross-file index
- [ ] Old graph serializations load correctly
- [ ] Tools work identically when index is None

### Temporal & Multi-Language
- [ ] Temporal snapshots cache correctly per commit
- [ ] Multi-language adapters work for TS/JS

---

## Appendix: File Structure

### New Files (Cross-File Module)

```
historepo_ai/src/services/cross_file/
├── __init__.py
├── precomputed_dependency_index.py   # Core index implementation
├── scip_integration.py               # SCIP registry integration
├── dependency_query.py               # High-level query API
├── temporal_dependency.py            # Temporal tracking
└── language_adapters.py              # Multi-language support
```

### Modified Files (Foundational Integration)

```
historepo_ai/src/services/graph/
├── dependency_graph.py               # Add cross-file index support to RustworkxDependencyGraph
└── incremental_dependency_graph.py   # Add cross-file index to per-commit snapshots

historepo_ai/src/services/
├── coupling_service.py               # Augment with symbol-level coupling

historepo_ai/src/services/temporal/
├── temporal_scip_service.py          # Orchestrate cross-file index building
├── breaking_change_detector.py       # Include cross-file callers in detection

historepo_ai/src/server/
├── agentic_tools.py                  # Update predict_change_impact, search_then_impact
├── scip_tools.py                     # Update find_symbol_usages
└── mcp_server.py                     # Update get_coupling_stats
```

### Storage Format

```
.portcullis/
├── dependency_graphs/
│   ├── <commit_hash>/
│   │   ├── graph.json                # SCIP-based dependency graph
│   │   └── cross_file_index.json     # Pre-computed cross-file index (NEW)
│   └── ...
└── dep_cache/                        # Temporal snapshot cache
    ├── <commit_hash>.json            # Cached index per commit
    └── worktree_<hash>/              # Temporary worktrees for historical analysis
```

---

## Implementation Order

For a safe, incremental rollout:

1. **Week 1**: Core Module
   - Create `cross_file/` directory
   - Implement `PrecomputedDependencyIndex`
   - Add comprehensive unit tests
   - **No existing code changes**

2. **Week 2**: Graph Integration
   - Add `_cross_file_index` to `RustworkxDependencyGraph`
   - Add `set_cross_file_index()` method
   - Update `get_dependents()` with optional parameter
   - Update `analyze_impact()` to include cross-file
   - **All changes backward compatible**

3. **Week 3**: Service Integration
   - Update `IncrementalDependencyGraph` serialization
   - Add `build_cross_file_index()` to `IncrementalDependencyGraph`
   - Wire into `TemporalSCIPService.analyze_repository()`
   - **Feature flagged, disabled by default**

4. **Week 4**: Tool Updates
   - Update `predict_change_impact`
   - Update `historepo_search_then_impact`
   - Update `find_symbol_usages`
   - Update `get_coupling_stats`
   - **All tools work with or without index**

5. **Week 5**: Validation & Rollout
   - Run full test suite
   - Test on Portcullis codebase
   - Enable feature flag by default
   - Document new capabilities
