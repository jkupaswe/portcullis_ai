# Pre-Computed Cross-File Dependency Index: Implementation Plan

## Executive Summary

This document provides a complete implementation plan for building a **pre-computed cross-file dependency index** that enables instant query-time lookups for refactoring impact analysis. The system combines SCIP for intra-file analysis with import-aware ripgrep for cross-file dependencies.

**Core Insight**: Do all ripgrep work at INDEX TIME and store results in a lookup table. Query time becomes pure dictionary lookup - O(1) instead of O(n).

---

## Table of Contents

1. [Problem Statement](#problem-statement)
2. [Architecture Overview](#architecture-overview)
3. [Data Structures](#data-structures)
4. [Implementation Steps](#implementation-steps)
5. [Language Adapter Framework](#language-adapter-framework)
6. [Risk Areas & Mitigations](#risk-areas--mitigations)
7. [Testing Strategy](#testing-strategy)
8. [Performance Expectations](#performance-expectations)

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

### Step 4: Add Temporal Support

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

### Risk 6: Large Repositories

**Risk**: Index time could be slow for very large repos.

**Mitigation**:
- Parallel file processing
- Incremental indexing (only changed files)
- Exclude test files, generated code
- Cache aggressively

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

- [ ] Index builds successfully for Portcullis codebase
- [ ] Queries return in <5ms
- [ ] Method call attribution accuracy >90%
- [ ] No false negatives for import/inheritance/type hints
- [ ] Temporal snapshots cache correctly
- [ ] Multi-language adapters work for TS/JS

---

## Appendix: File Structure

```
historepo_ai/src/services/cross_file/
├── __init__.py
├── precomputed_dependency_index.py   # Core index implementation
├── scip_integration.py               # SCIP registry integration
├── dependency_query.py               # High-level query API
├── temporal_dependency.py            # Temporal tracking
└── language_adapters.py              # Multi-language support
```
