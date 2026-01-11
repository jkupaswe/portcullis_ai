# Interface Context Provider: Technical Specification

## Portcullis Architectural Intelligence Layer

**Version:** 1.0
**Status:** Proposed
**Author:** Portcullis AI Engineering
**Date:** January 11, 2026

---

## 1. Executive Summary

This document specifies the **Interface Context Provider (ICP)** — a new architectural intelligence layer for Portcullis that provides LLMs with comprehensive codebase context to prevent hallucinations and enable architecturally-correct code generation.

### 1.1 Problem Statement

The Django PR #20369 benchmark revealed that LLMs without architectural context:
- Miss refactoring intent (33% vs 83% match to expert solution)
- Keep redundant code after centralizing logic
- Fail to understand inheritance hierarchies
- Cannot infer when backend-specific code should move to base classes

### 1.2 Solution Overview

The ICP builds on Portcullis's existing dual-graph architecture to provide:
1. **Interface Maps** — Complete method inventories with inheritance classification
2. **Sibling Analysis** — Comparison of how peer classes implement shared interfaces
3. **Redundant Code Detection** — Automatic identification of thin wrappers after refactoring
4. **Pattern Library** — Historical refactoring patterns learned from repository history

---

## 2. Integration with Existing Architecture

### 2.1 Current Portcullis Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         PORTCULLIS ARCHITECTURE                         │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐                 │
│  │  Foundation │    │  Temporal   │    │  Sentinel   │                 │
│  │    Layer    │───▶│    Layer    │───▶│    Layer    │                 │
│  │             │    │             │    │             │                 │
│  │ - GitService│    │ - Timelines │    │ - Reverts   │                 │
│  │ - SCIP Index│    │ - Deltas    │    │ - Zombies   │                 │
│  │ - Extractors│    │ - Evolution │    │ - Risk      │                 │
│  └─────────────┘    └─────────────┘    └─────────────┘                 │
│         │                  │                  │                         │
│         └──────────────────┼──────────────────┘                         │
│                            ▼                                            │
│                   ┌─────────────────┐                                   │
│                   │  Dual Graph     │                                   │
│                   │  Architecture   │                                   │
│                   │                 │                                   │
│                   │ - Main Graph    │                                   │
│                   │ - Inheritance   │                                   │
│                   │   Graph         │                                   │
│                   └────────┬────────┘                                   │
│                            │                                            │
│                            ▼                                            │
│              ┌─────────────────────────────┐                            │
│              │   NEW: Interface Context    │  ◀── THIS SPEC            │
│              │        Provider (ICP)       │                            │
│              │                             │                            │
│              │ - Interface Maps            │                            │
│              │ - Sibling Analysis          │                            │
│              │ - Redundancy Detection      │                            │
│              │ - Pattern Library           │                            │
│              └─────────────────────────────┘                            │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Key Integration Points

| Existing Component | Location | ICP Integration |
|-------------------|----------|-----------------|
| `RustworkxDependencyGraph` | `src/services/graph/dependency_graph.py` | Query inheritance relationships |
| `_inheritance_graph` | `dependency_graph.py:95-102` | O(V+E) subclass lookups |
| `TemporalSCIPService` | `src/services/temporal/temporal_scip_service.py` | Before/after graph snapshots |
| `SymbolSnapshot` | `src/models/temporal_schemas.py` | Symbol metadata extraction |
| `CrossFilePatternGenerator` | `src/services/temporal/cross_file_pattern_generator.py` | Pattern matching infrastructure |
| `BreakingChangeDetector` | `src/services/temporal/breaking_change_detector.py` | Change classification |

### 2.3 Data Flow Integration

```
User Edit Request
       │
       ▼
┌──────────────────┐
│ MCP Tool Call    │
│ get_interface_   │
│ context()        │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐     ┌──────────────────┐
│ Interface        │────▶│ Dependency       │
│ Context Provider │     │ Graph Service    │
└────────┬─────────┘     └──────────────────┘
         │                        │
         │   ┌────────────────────┘
         │   │
         ▼   ▼
┌──────────────────┐     ┌──────────────────┐
│ Inheritance      │────▶│ SCIP Symbol      │
│ Graph Query      │     │ Metadata         │
└────────┬─────────┘     └──────────────────┘
         │
         ▼
┌──────────────────┐
│ Interface Map    │
│ Generation       │
│                  │
│ - Inherited      │
│ - Overridden     │
│ - New methods    │
│ - Sibling data   │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│ LLM Context      │
│ (Formatted)      │
└──────────────────┘
```

---

## 3. Component Specifications

### 3.1 Interface Map Generator

**File:** `src/services/architecture/interface_map_generator.py`

#### 3.1.1 Data Structures

```python
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Set
from enum import Enum

class MethodOrigin(Enum):
    """Classification of method origin in inheritance hierarchy."""
    INHERITED = "inherited"      # From parent, not overridden
    OVERRIDDEN = "overridden"    # From parent, locally modified
    NEW = "new"                  # Only exists in this class
    ABSTRACT = "abstract"        # Declared abstract in parent

@dataclass
class MethodInfo:
    """Complete information about a single method."""
    name: str
    qualified_name: str          # Full SCIP symbol ID
    origin: MethodOrigin
    file_path: str
    line_number: int
    signature: str               # Parameters and return type
    visibility: str              # public, private, protected
    docstring: Optional[str]

    # Inheritance context
    defined_in_class: str        # Where method is actually defined
    inherited_from: Optional[str] # Parent class if inherited/overridden
    override_depth: int          # How many levels up is original

    # Dependencies
    calls: List[str]             # Methods this method calls
    called_by: List[str]         # Methods that call this

@dataclass
class ClassInterface:
    """Complete interface map for a single class."""
    class_name: str
    qualified_name: str          # Full SCIP symbol ID
    file_path: str
    line_number: int

    # Inheritance hierarchy
    parent_class: Optional[str]
    parent_chain: List[str]      # Full inheritance chain to root
    child_classes: List[str]     # Direct subclasses
    sibling_classes: List[str]   # Classes sharing same parent

    # Method classification
    inherited_methods: List[MethodInfo]
    overridden_methods: List[MethodInfo]
    new_methods: List[MethodInfo]
    abstract_methods: List[MethodInfo]

    # Aggregate metrics
    total_methods: int
    override_ratio: float        # overridden / (inherited + overridden)

    # Sibling comparison
    sibling_overrides: Dict[str, List[str]]  # sibling -> methods they override

@dataclass
class InterfaceContext:
    """Complete context package for LLM consumption."""
    target_class: ClassInterface
    parent_interface: Optional[ClassInterface]
    sibling_interfaces: List[ClassInterface]

    # Patterns detected
    patterns: List[str]          # e.g., "template_method", "strategy"
    recommendations: List[str]   # Architectural suggestions

    # For change analysis
    redundant_overrides: List[MethodInfo]  # Thin wrappers detected
```

#### 3.1.2 Core Implementation

```python
class InterfaceMapGenerator:
    """
    Generates comprehensive interface maps for classes.

    Uses Portcullis's dual-graph architecture:
    - Main graph for all dependencies
    - Inheritance graph for O(V+E) hierarchy lookups
    """

    def __init__(
        self,
        graph_service: 'DependencyGraphService',
        scip_service: 'SCIPService'
    ):
        self.graph = graph_service
        self.scip = scip_service

        # Cache for expensive computations
        self._interface_cache: Dict[str, ClassInterface] = {}
        self._method_cache: Dict[str, MethodInfo] = {}

    def get_class_interface(
        self,
        class_symbol: str,
        commit_hash: Optional[str] = None
    ) -> ClassInterface:
        """
        Build complete interface map for a class.

        Args:
            class_symbol: SCIP symbol ID for the class
            commit_hash: Optional commit to analyze (default: HEAD)

        Returns:
            ClassInterface with full method classification
        """
        # Check cache first
        cache_key = f"{class_symbol}:{commit_hash or 'HEAD'}"
        if cache_key in self._interface_cache:
            return self._interface_cache[cache_key]

        # Get dependency graph for this commit
        graph = self.graph.get_graph(commit_hash)

        # Extract class metadata from SCIP
        class_info = self._get_class_info(class_symbol)

        # Get inheritance hierarchy using inheritance graph
        parent_chain = self._get_parent_chain(graph, class_symbol)
        parent_class = parent_chain[0] if parent_chain else None

        # Get sibling classes (same parent)
        siblings = self._get_siblings(graph, class_symbol, parent_class)

        # Get all methods defined in this class
        local_methods = self._get_local_methods(class_symbol)

        # Get all methods from parent chain
        parent_methods = self._get_inherited_methods(parent_chain)

        # Classify each method
        inherited = []
        overridden = []
        new = []

        for method in local_methods:
            if method.name in parent_methods:
                # This method exists in parent - it's an override
                parent_method = parent_methods[method.name]
                method.origin = MethodOrigin.OVERRIDDEN
                method.inherited_from = parent_method.defined_in_class
                method.override_depth = self._calculate_override_depth(
                    parent_chain, parent_method.defined_in_class
                )
                overridden.append(method)
            else:
                # New method only in this class
                method.origin = MethodOrigin.NEW
                new.append(method)

        # Methods inherited but not overridden
        for name, method in parent_methods.items():
            if name not in {m.name for m in local_methods}:
                method.origin = MethodOrigin.INHERITED
                inherited.append(method)

        # Build sibling override map
        sibling_overrides = {}
        for sibling in siblings:
            sibling_methods = self._get_local_methods(sibling)
            sibling_override_names = [
                m.name for m in sibling_methods
                if m.name in parent_methods
            ]
            sibling_overrides[sibling] = sibling_override_names

        # Create interface object
        interface = ClassInterface(
            class_name=class_info.name,
            qualified_name=class_symbol,
            file_path=class_info.file_path,
            line_number=class_info.line_number,
            parent_class=parent_class,
            parent_chain=parent_chain,
            child_classes=self._get_children(graph, class_symbol),
            sibling_classes=siblings,
            inherited_methods=inherited,
            overridden_methods=overridden,
            new_methods=new,
            abstract_methods=[],  # TODO: Abstract detection
            total_methods=len(inherited) + len(overridden) + len(new),
            override_ratio=len(overridden) / max(len(inherited) + len(overridden), 1),
            sibling_overrides=sibling_overrides
        )

        # Cache and return
        self._interface_cache[cache_key] = interface
        return interface

    def _get_parent_chain(
        self,
        graph: 'RustworkxDependencyGraph',
        class_symbol: str
    ) -> List[str]:
        """
        Get full inheritance chain using inheritance graph.

        Uses graph.get_inheritance_chain() which leverages the
        dedicated inheritance subgraph for O(V+E) performance.
        """
        return graph.get_inheritance_chain(class_symbol)

    def _get_siblings(
        self,
        graph: 'RustworkxDependencyGraph',
        class_symbol: str,
        parent_class: Optional[str]
    ) -> List[str]:
        """
        Find sibling classes (same parent).

        Uses inheritance graph's get_subclasses() on parent.
        """
        if not parent_class:
            return []

        all_children = graph.get_subclasses(parent_class)
        return [c for c in all_children if c != class_symbol]

    def _get_local_methods(self, class_symbol: str) -> List[MethodInfo]:
        """
        Extract methods defined directly in this class.

        Uses SCIP index to find all method symbols within class scope.
        """
        methods = []

        # Query SCIP for symbols matching pattern: class_symbol#method_name().
        method_pattern = f"{class_symbol}#"
        symbols = self.scip.find_symbols_by_prefix(method_pattern)

        for symbol in symbols:
            if self._is_method_symbol(symbol.symbol_id):
                method_info = self._build_method_info(symbol)
                methods.append(method_info)

        return methods

    def _is_method_symbol(self, symbol_id: str) -> bool:
        """
        Check if SCIP symbol is a method (not property, nested class, etc).

        Method pattern: ends with '().' and has '#' before method name.
        """
        return '#' in symbol_id and symbol_id.endswith('().')
```

### 3.2 Thin Wrapper Detector

**File:** `src/services/architecture/thin_wrapper_detector.py`

#### 3.2.1 Purpose

Detects methods that become redundant after refactoring, specifically:
- Pure super wrappers: `return super().method()`
- Flag check wrappers: `if flag: check() return super().method()`
- Conditional wrappers: `if condition: ... return super().method()`

#### 3.2.2 Implementation

```python
import ast
from dataclasses import dataclass
from typing import List, Optional, Set
from enum import Enum

class WrapperType(Enum):
    """Classification of thin wrapper patterns."""
    PURE_SUPER = "pure_super"           # Only calls super()
    FLAG_CHECK = "flag_check_super"     # Checks feature flag then super()
    CONDITIONAL = "conditional_super"   # Some condition before super()
    NOT_WRAPPER = "not_wrapper"         # Not a thin wrapper

@dataclass
class ThinWrapperAnalysis:
    """Analysis result for a potential thin wrapper."""
    method_name: str
    class_name: str
    file_path: str
    line_number: int

    wrapper_type: WrapperType
    confidence: float              # 0.0 to 1.0

    # What the wrapper does
    checks_feature_flag: bool
    feature_flag_name: Optional[str]
    calls_super: bool
    additional_logic: List[str]    # Non-trivial statements

    # Recommendation
    is_redundant: bool
    redundancy_reason: str
    recommendation: str

class ThinWrapperDetector:
    """
    Detects methods that are thin wrappers around super().

    Uses Python AST analysis to classify wrapper patterns:
    1. Parse method source code
    2. Identify super() calls
    3. Check for feature flag patterns
    4. Count meaningful (non-wrapper) statements
    5. Classify and score confidence
    """

    # Feature flag patterns in attribute access
    FEATURE_FLAG_PATTERNS = [
        'features.',
        'feature_flag',
        'FEATURE_',
        '.enabled',
        '.is_enabled',
    ]

    def __init__(self, scip_service: 'SCIPService'):
        self.scip = scip_service

    def analyze_method(
        self,
        method_symbol: str,
        source_code: Optional[str] = None
    ) -> ThinWrapperAnalysis:
        """
        Analyze a method to determine if it's a thin wrapper.

        Args:
            method_symbol: SCIP symbol ID for the method
            source_code: Optional source (will fetch if not provided)

        Returns:
            ThinWrapperAnalysis with classification and confidence
        """
        # Get method info from SCIP
        method_info = self.scip.get_symbol_info(method_symbol)

        # Get source code if not provided
        if source_code is None:
            source_code = self._extract_method_source(method_info)

        # Parse AST
        try:
            tree = ast.parse(source_code)
        except SyntaxError:
            return self._create_non_wrapper_result(method_info, "Parse error")

        # Find the function definition
        func_def = self._find_function_def(tree, method_info.name)
        if func_def is None:
            return self._create_non_wrapper_result(method_info, "No function found")

        # Analyze the function body
        analysis = self._analyze_function_body(func_def, method_info)

        return analysis

    def _analyze_function_body(
        self,
        func: ast.FunctionDef,
        method_info: 'SymbolInfo'
    ) -> ThinWrapperAnalysis:
        """
        Analyze function body for wrapper patterns.

        Algorithm:
        1. Find all super() calls
        2. Find all feature flag checks
        3. Count meaningful statements (not super, not trivial)
        4. Classify based on pattern
        """
        super_calls = []
        feature_flag_checks = []
        meaningful_statements = []

        for node in ast.walk(func):
            # Find super() calls
            if self._is_super_call(node):
                super_calls.append(node)

            # Find feature flag checks
            if isinstance(node, ast.If):
                flag_check = self._extract_feature_flag(node.test)
                if flag_check:
                    feature_flag_checks.append(flag_check)

            # Track meaningful statements
            if self._is_meaningful_statement(node):
                meaningful_statements.append(ast.unparse(node))

        # Classify wrapper type
        wrapper_type, confidence = self._classify_wrapper(
            has_super=len(super_calls) > 0,
            super_count=len(super_calls),
            has_flag_check=len(feature_flag_checks) > 0,
            meaningful_count=len(meaningful_statements)
        )

        # Determine redundancy
        is_redundant = wrapper_type in [
            WrapperType.PURE_SUPER,
            WrapperType.FLAG_CHECK
        ]

        redundancy_reason = ""
        recommendation = ""

        if wrapper_type == WrapperType.PURE_SUPER:
            redundancy_reason = "Method only calls super() with no additional logic"
            recommendation = "Remove this override - parent implementation is sufficient"

        elif wrapper_type == WrapperType.FLAG_CHECK:
            flag_name = feature_flag_checks[0] if feature_flag_checks else "unknown"
            redundancy_reason = f"Method only checks {flag_name} before calling super()"
            recommendation = (
                f"If base class now handles {flag_name}, remove this override. "
                "The check has been centralized."
            )

        return ThinWrapperAnalysis(
            method_name=method_info.name,
            class_name=self._extract_class_name(method_info.qualified_name),
            file_path=method_info.file_path,
            line_number=method_info.line_number,
            wrapper_type=wrapper_type,
            confidence=confidence,
            checks_feature_flag=len(feature_flag_checks) > 0,
            feature_flag_name=feature_flag_checks[0] if feature_flag_checks else None,
            calls_super=len(super_calls) > 0,
            additional_logic=meaningful_statements,
            is_redundant=is_redundant,
            redundancy_reason=redundancy_reason,
            recommendation=recommendation
        )

    def _is_super_call(self, node: ast.AST) -> bool:
        """
        Check if AST node is a super().method() call.

        Pattern: Call(Attribute(Call(Name('super')), 'method_name'))
        """
        if not isinstance(node, ast.Call):
            return False

        if not isinstance(node.func, ast.Attribute):
            return False

        if not isinstance(node.func.value, ast.Call):
            return False

        inner_call = node.func.value
        if not isinstance(inner_call.func, ast.Name):
            return False

        return inner_call.func.id == 'super'

    def _extract_feature_flag(self, test_node: ast.AST) -> Optional[str]:
        """
        Extract feature flag name from if-test.

        Patterns:
        - self.connection.features.flag_name
        - self.config.FEATURE_FLAG
        - is_feature_enabled()
        """
        test_str = ast.unparse(test_node)

        for pattern in self.FEATURE_FLAG_PATTERNS:
            if pattern in test_str:
                return test_str

        return None

    def _is_meaningful_statement(self, node: ast.AST) -> bool:
        """
        Check if statement is meaningful (not trivial/boilerplate).

        Trivial statements:
        - pass
        - docstrings
        - super() calls (counted separately)
        - simple returns
        """
        if isinstance(node, ast.Pass):
            return False

        if isinstance(node, ast.Expr):
            if isinstance(node.value, ast.Constant):
                # Docstring
                return False
            if self._is_super_call(node.value):
                return False

        if isinstance(node, ast.Return):
            if node.value is None:
                return False
            if self._is_super_call(node.value):
                return False

        return isinstance(node, (ast.If, ast.Assign, ast.AugAssign, ast.For, ast.While))

    def _classify_wrapper(
        self,
        has_super: bool,
        super_count: int,
        has_flag_check: bool,
        meaningful_count: int
    ) -> tuple[WrapperType, float]:
        """
        Classify wrapper type and confidence.

        Returns:
            (WrapperType, confidence 0.0-1.0)
        """
        if not has_super:
            return WrapperType.NOT_WRAPPER, 0.0

        if super_count > 1:
            # Multiple super calls - complex method
            return WrapperType.NOT_WRAPPER, 0.0

        if meaningful_count == 0:
            # Only super() call, nothing else
            return WrapperType.PURE_SUPER, 0.95

        if meaningful_count == 1 and has_flag_check:
            # Single feature flag check before super
            return WrapperType.FLAG_CHECK, 0.85

        if meaningful_count <= 2 and has_flag_check:
            # Flag check with minimal additional logic
            return WrapperType.CONDITIONAL, 0.60

        # Too much logic to be a thin wrapper
        return WrapperType.NOT_WRAPPER, 0.0
```

### 3.3 Redundancy Detector

**File:** `src/services/architecture/redundancy_detector.py`

#### 3.3.1 Purpose

Compares before/after graph states to detect code that becomes redundant after changes (e.g., adding a feature flag to base class makes backend override redundant).

#### 3.3.2 Implementation

```python
from dataclasses import dataclass
from typing import List, Dict, Set, Optional
from .thin_wrapper_detector import ThinWrapperDetector, ThinWrapperAnalysis

@dataclass
class RedundantOverride:
    """An override that became redundant after a change."""
    file_path: str
    class_name: str
    method_name: str
    line_number: int

    base_class: str
    base_file: str

    wrapper_analysis: ThinWrapperAnalysis
    confidence: float

    # Evidence supporting redundancy
    evidence: List[str]

    # Actionable recommendation
    recommendation: str

@dataclass
class RedundancyReport:
    """Complete redundancy analysis after a change."""
    redundant_overrides: List[RedundantOverride]

    # Summary metrics
    files_analyzed: int
    symbols_changed: int
    redundancies_found: int

    # What changed that caused redundancy
    trigger_changes: List[str]

class RedundancyDetector:
    """
    Detects code that becomes redundant after refactoring.

    Workflow:
    1. Capture graph state before and after changes
    2. Identify symbols that changed
    3. For each changed base class method:
       a. Find all subclass overrides
       b. Analyze if override is now a thin wrapper
       c. Check if base class now handles the same logic
    4. Report redundant overrides with evidence
    """

    def __init__(
        self,
        graph_service: 'DependencyGraphService',
        temporal_service: 'TemporalSCIPService',
        thin_wrapper_detector: ThinWrapperDetector
    ):
        self.graph = graph_service
        self.temporal = temporal_service
        self.wrapper_detector = thin_wrapper_detector

    def detect_redundancies_after_change(
        self,
        repo_path: str,
        base_commit: str,
        changed_files: List[str]
    ) -> RedundancyReport:
        """
        Detect redundant code after changes are made.

        Args:
            repo_path: Path to repository
            base_commit: Commit before changes
            changed_files: Files that were modified

        Returns:
            RedundancyReport with all detected redundancies
        """
        # Get before/after graphs
        before_graph = self.temporal.get_dependency_graph(base_commit)
        after_graph = self.temporal.index_working_tree(repo_path)

        # Find symbols that changed
        changed_symbols = self._diff_symbols(before_graph, after_graph, changed_files)

        # Find base class methods that gained logic
        base_changes = self._find_base_class_changes(
            before_graph, after_graph, changed_symbols
        )

        redundant = []

        for base_method in base_changes:
            # Find all overrides of this method
            overrides = self._find_overrides(after_graph, base_method)

            for override in overrides:
                # Analyze if override is now a thin wrapper
                analysis = self.wrapper_detector.analyze_method(override.symbol_id)

                if analysis.is_redundant:
                    # Verify base class now handles the logic
                    if self._base_handles_logic(
                        before_graph, after_graph, base_method, override
                    ):
                        evidence = self._gather_evidence(
                            before_graph, after_graph, base_method, override
                        )

                        redundant.append(RedundantOverride(
                            file_path=override.file_path,
                            class_name=override.class_name,
                            method_name=override.method_name,
                            line_number=override.line_number,
                            base_class=base_method.class_name,
                            base_file=base_method.file_path,
                            wrapper_analysis=analysis,
                            confidence=analysis.confidence,
                            evidence=evidence,
                            recommendation=analysis.recommendation
                        ))

        return RedundancyReport(
            redundant_overrides=redundant,
            files_analyzed=len(changed_files),
            symbols_changed=len(changed_symbols),
            redundancies_found=len(redundant),
            trigger_changes=[str(c) for c in base_changes]
        )

    def _find_base_class_changes(
        self,
        before: 'RustworkxDependencyGraph',
        after: 'RustworkxDependencyGraph',
        changed_symbols: List[str]
    ) -> List['SymbolInfo']:
        """
        Find base class methods that gained logic.

        Criteria:
        1. Symbol is in a base class (has subclasses)
        2. Method got longer (line count increased)
        3. Method gained new dependencies (esp. feature flags)
        """
        base_changes = []

        for symbol in changed_symbols:
            symbol_info = after.get_symbol_info(symbol)

            # Must be a method
            if symbol_info.kind != 'method':
                continue

            # Must have subclasses (be a base class)
            class_symbol = self._get_containing_class(symbol)
            if not after.get_subclasses(class_symbol):
                continue

            # Check if method gained logic
            before_info = before.get_symbol_info(symbol)
            if before_info and symbol_info.line_count > before_info.line_count:

                # Check for new feature flag dependencies
                before_deps = set(before.get_dependencies(symbol))
                after_deps = set(after.get_dependencies(symbol))
                new_deps = after_deps - before_deps

                has_new_feature_flag = any(
                    'feature' in dep.lower() or 'Features' in dep
                    for dep in new_deps
                )

                if has_new_feature_flag:
                    base_changes.append(symbol_info)

        return base_changes

    def _find_overrides(
        self,
        graph: 'RustworkxDependencyGraph',
        base_method: 'SymbolInfo'
    ) -> List['SymbolInfo']:
        """
        Find all subclass methods that override this base method.

        Uses inheritance graph to efficiently find subclasses,
        then checks each for a method with matching name.
        """
        overrides = []

        class_symbol = self._get_containing_class(base_method.symbol_id)
        method_name = base_method.name

        # Get all subclasses using inheritance graph
        subclasses = graph.get_subclasses(class_symbol)

        for subclass in subclasses:
            # Check if subclass has method with same name
            override_symbol = f"{subclass}#{method_name}()."
            if graph.has_symbol(override_symbol):
                override_info = graph.get_symbol_info(override_symbol)
                overrides.append(override_info)

        return overrides

    def _base_handles_logic(
        self,
        before: 'RustworkxDependencyGraph',
        after: 'RustworkxDependencyGraph',
        base_method: 'SymbolInfo',
        override: 'SymbolInfo'
    ) -> bool:
        """
        Check if base class now handles what the override did.

        Heuristics:
        1. Base method references same feature flag as override check
        2. Base method gained similar dependencies
        3. Override lost unique dependencies (now in base)
        """
        # Get override's feature flag from wrapper analysis
        override_analysis = self.wrapper_detector.analyze_method(override.symbol_id)

        if not override_analysis.feature_flag_name:
            # No feature flag check - can't determine
            return False

        # Check if base now references same feature flag
        base_deps = after.get_dependencies(base_method.symbol_id)
        flag_pattern = override_analysis.feature_flag_name.split('.')[-1]

        return any(flag_pattern in dep for dep in base_deps)

    def _gather_evidence(
        self,
        before: 'RustworkxDependencyGraph',
        after: 'RustworkxDependencyGraph',
        base_method: 'SymbolInfo',
        override: 'SymbolInfo'
    ) -> List[str]:
        """
        Gather evidence supporting the redundancy claim.

        Returns list of human-readable evidence strings.
        """
        evidence = []

        # Line count changes
        before_base = before.get_symbol_info(base_method.symbol_id)
        if before_base:
            evidence.append(
                f"Base method grew from {before_base.line_count} "
                f"to {base_method.line_count} lines"
            )

        # New dependencies in base
        before_deps = set(before.get_dependencies(base_method.symbol_id))
        after_deps = set(after.get_dependencies(base_method.symbol_id))
        new_deps = after_deps - before_deps

        feature_deps = [d for d in new_deps if 'feature' in d.lower()]
        if feature_deps:
            evidence.append(
                f"Base method now checks: {', '.join(feature_deps)}"
            )

        # Override wrapper type
        override_analysis = self.wrapper_detector.analyze_method(override.symbol_id)
        evidence.append(
            f"Override is now a {override_analysis.wrapper_type.value} "
            f"with {override_analysis.confidence:.0%} confidence"
        )

        return evidence
```

### 3.4 Pattern Library

**File:** `src/services/architecture/pattern_library.py`

#### 3.4.1 Purpose

Learns refactoring patterns from repository history to suggest follow-through actions. For example: "When a feature flag is added to a base class, 87% of Django commits also centralize the logic."

#### 3.4.2 Implementation

```python
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Set
from enum import Enum
from collections import defaultdict

class RefactoringType(Enum):
    """Types of refactoring patterns."""
    FEATURE_FLAG_ADDITION = "feature_flag_addition"
    CENTRALIZATION = "centralization"
    EXTRACT_BASE_CLASS = "extract_base_class"
    REMOVE_OVERRIDE = "remove_override"
    TEMPLATE_METHOD = "template_method"
    STRATEGY_PATTERN = "strategy_pattern"

@dataclass
class HistoricalPattern:
    """A refactoring pattern learned from history."""
    pattern_type: RefactoringType

    # Trigger conditions
    trigger_description: str
    trigger_file_patterns: List[str]  # e.g., "**/base/*.py"

    # Follow-through actions
    typical_follow_through: List[str]
    follow_through_frequency: float  # 0.0 to 1.0

    # Examples from history
    example_commits: List[str]
    example_prs: List[str]

    # Confidence
    sample_size: int
    confidence: float

@dataclass
class PatternMatch:
    """A matched pattern for a proposed change."""
    pattern: HistoricalPattern
    match_score: float

    # Specific recommendations
    recommendations: List[str]

    # Evidence
    similar_commits: List[str]
    similar_files_changed: Dict[str, List[str]]  # file -> changes made

class PatternLibrary:
    """
    Learns and matches refactoring patterns from repository history.

    Uses Portcullis temporal data to:
    1. Index historical refactoring patterns
    2. Match proposed changes to known patterns
    3. Suggest follow-through actions based on history
    """

    def __init__(
        self,
        temporal_service: 'TemporalSCIPService',
        git_service: 'GitService'
    ):
        self.temporal = temporal_service
        self.git = git_service

        # Indexed patterns
        self._patterns: Dict[RefactoringType, List[HistoricalPattern]] = defaultdict(list)
        self._indexed: bool = False

    def index_repository_patterns(
        self,
        repo_path: str,
        max_commits: int = 1000
    ) -> int:
        """
        Index refactoring patterns from repository history.

        Scans commit history to identify:
        - Feature flag additions to base classes
        - Centralizations (logic moved from child to parent)
        - Override removals after base class changes
        - Template method introductions

        Returns:
            Number of patterns indexed
        """
        commits = self.git.get_commit_history(repo_path, max_commits)

        patterns_found = 0

        for i, commit in enumerate(commits[:-1]):
            next_commit = commits[i + 1]

            # Get changes between commits
            changes = self.temporal.get_semantic_delta(commit, next_commit)

            # Detect pattern type
            pattern_type = self._classify_refactoring(changes)

            if pattern_type:
                # Look for follow-through in subsequent commits
                follow_through = self._find_follow_through(
                    commits[i+1:min(i+5, len(commits))],  # Next 4 commits
                    pattern_type
                )

                pattern = HistoricalPattern(
                    pattern_type=pattern_type,
                    trigger_description=self._describe_trigger(changes),
                    trigger_file_patterns=self._extract_file_patterns(changes),
                    typical_follow_through=follow_through,
                    follow_through_frequency=len(follow_through) / 4.0,
                    example_commits=[commit],
                    example_prs=[],  # Would need GitHub API
                    sample_size=1,
                    confidence=0.5  # Single example
                )

                self._patterns[pattern_type].append(pattern)
                patterns_found += 1

        # Consolidate similar patterns
        self._consolidate_patterns()
        self._indexed = True

        return patterns_found

    def find_matching_patterns(
        self,
        proposed_change: str,
        affected_files: List[str]
    ) -> List[PatternMatch]:
        """
        Find patterns that match a proposed change.

        Args:
            proposed_change: Description of what's being changed
            affected_files: Files being modified

        Returns:
            List of matching patterns with recommendations
        """
        if not self._indexed:
            return []

        matches = []

        # Classify the proposed change
        inferred_type = self._infer_refactoring_type(proposed_change, affected_files)

        if inferred_type and inferred_type in self._patterns:
            for pattern in self._patterns[inferred_type]:
                match_score = self._calculate_match_score(
                    pattern, proposed_change, affected_files
                )

                if match_score > 0.5:
                    recommendations = self._generate_recommendations(
                        pattern, proposed_change, affected_files
                    )

                    matches.append(PatternMatch(
                        pattern=pattern,
                        match_score=match_score,
                        recommendations=recommendations,
                        similar_commits=pattern.example_commits[:5],
                        similar_files_changed={}  # Would populate with details
                    ))

        return sorted(matches, key=lambda m: m.match_score, reverse=True)

    def _classify_refactoring(
        self,
        changes: 'SemanticDelta'
    ) -> Optional[RefactoringType]:
        """
        Classify the type of refactoring in a commit.

        Detection rules:
        - FEATURE_FLAG_ADDITION: New attribute in *Features class
        - CENTRALIZATION: Method moved from child to parent
        - REMOVE_OVERRIDE: Override deleted, parent unchanged
        """
        for change in changes.symbol_changes:
            # Feature flag addition
            if (change.change_type == 'created' and
                'Features' in change.symbol_id and
                change.kind == 'attribute'):
                return RefactoringType.FEATURE_FLAG_ADDITION

            # Override removal
            if (change.change_type == 'deleted' and
                change.kind == 'method' and
                self._was_override(change)):
                return RefactoringType.REMOVE_OVERRIDE

        return None

    def _generate_recommendations(
        self,
        pattern: HistoricalPattern,
        proposed_change: str,
        affected_files: List[str]
    ) -> List[str]:
        """
        Generate specific recommendations based on pattern.

        Uses pattern's typical_follow_through to suggest actions.
        """
        recommendations = []

        if pattern.pattern_type == RefactoringType.FEATURE_FLAG_ADDITION:
            recommendations.extend([
                "Consider centralizing the check in the base class",
                "Look for backend-specific overrides that may become redundant",
                "Update tests to use the feature flag instead of backend checks",
                f"In {pattern.follow_through_frequency:.0%} of similar cases, "
                "the override was removed after centralizing"
            ])

        elif pattern.pattern_type == RefactoringType.CENTRALIZATION:
            recommendations.extend([
                "Check all subclasses for redundant overrides",
                "Update error messages to be backend-agnostic",
                "Verify tests still pass for all backends"
            ])

        return recommendations

    def _consolidate_patterns(self):
        """
        Consolidate similar patterns to improve confidence.

        Groups patterns by:
        - Same type
        - Similar file patterns
        - Similar follow-through
        """
        for pattern_type in self._patterns:
            patterns = self._patterns[pattern_type]

            # Group by trigger file pattern
            groups = defaultdict(list)
            for p in patterns:
                key = tuple(sorted(p.trigger_file_patterns))
                groups[key].append(p)

            # Merge groups
            consolidated = []
            for key, group in groups.items():
                if len(group) > 1:
                    merged = self._merge_patterns(group)
                    consolidated.append(merged)
                else:
                    consolidated.append(group[0])

            self._patterns[pattern_type] = consolidated

    def _merge_patterns(
        self,
        patterns: List[HistoricalPattern]
    ) -> HistoricalPattern:
        """Merge multiple similar patterns into one with higher confidence."""
        first = patterns[0]

        # Combine examples
        all_commits = []
        all_prs = []
        all_follow_through = []

        for p in patterns:
            all_commits.extend(p.example_commits)
            all_prs.extend(p.example_prs)
            all_follow_through.extend(p.typical_follow_through)

        # Calculate average follow-through frequency
        avg_frequency = sum(p.follow_through_frequency for p in patterns) / len(patterns)

        # Higher confidence with more samples
        confidence = min(0.95, 0.5 + 0.1 * len(patterns))

        return HistoricalPattern(
            pattern_type=first.pattern_type,
            trigger_description=first.trigger_description,
            trigger_file_patterns=first.trigger_file_patterns,
            typical_follow_through=list(set(all_follow_through)),
            follow_through_frequency=avg_frequency,
            example_commits=all_commits[:10],
            example_prs=all_prs[:10],
            sample_size=len(patterns),
            confidence=confidence
        )
```

---

## 4. MCP Tool Integration

### 4.1 New MCP Tools

**File:** `src/server/architecture_tools.py`

```python
from mcp.types import Tool, TextContent
from typing import List, Dict, Any

# Tool definitions for MCP server

ARCHITECTURE_TOOLS = [
    Tool(
        name="get_interface_context",
        description="""
        Get complete interface context for a class, including:
        - All methods (inherited, overridden, new)
        - Parent and sibling classes
        - Method signatures and dependencies

        Use this BEFORE modifying a class to understand the inheritance hierarchy.
        """,
        inputSchema={
            "type": "object",
            "properties": {
                "class_name": {
                    "type": "string",
                    "description": "Name of the class to analyze"
                },
                "file_path": {
                    "type": "string",
                    "description": "Path to the file containing the class"
                },
                "repo_path": {
                    "type": "string",
                    "description": "Path to repository (default: current)"
                }
            },
            "required": ["class_name", "file_path"]
        }
    ),

    Tool(
        name="detect_redundant_code_after_change",
        description="""
        Detect code that becomes redundant after a refactoring.

        Use this AFTER making changes to a base class to find:
        - Subclass overrides that are now thin wrappers
        - Methods that only call super() with no additional logic
        - Feature flag checks that are now handled by the base class
        """,
        inputSchema={
            "type": "object",
            "properties": {
                "change_description": {
                    "type": "string",
                    "description": "Description of what was changed"
                },
                "affected_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of files that were modified"
                },
                "repo_path": {
                    "type": "string",
                    "description": "Path to repository (default: current)"
                }
            },
            "required": ["change_description", "affected_files"]
        }
    ),

    Tool(
        name="find_similar_historical_refactors",
        description="""
        Find similar refactoring patterns in repository history.

        Use this to learn from past changes:
        - What follow-through actions were typically taken?
        - What percentage of similar changes also removed overrides?
        - Example commits showing the pattern
        """,
        inputSchema={
            "type": "object",
            "properties": {
                "proposed_change": {
                    "type": "string",
                    "description": "Description of the proposed change"
                },
                "affected_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Files that will be affected"
                },
                "repo_path": {
                    "type": "string",
                    "description": "Path to repository (default: current)"
                }
            },
            "required": ["proposed_change", "affected_files"]
        }
    ),

    Tool(
        name="analyze_sibling_implementations",
        description="""
        Compare how sibling classes implement the same interface.

        Use this to understand patterns across backend implementations:
        - Which siblings override which methods?
        - What's unique to this class vs common across all?
        - Are there opportunities for centralization?
        """,
        inputSchema={
            "type": "object",
            "properties": {
                "class_name": {
                    "type": "string",
                    "description": "Name of the class to analyze"
                },
                "file_path": {
                    "type": "string",
                    "description": "Path to the file containing the class"
                },
                "include_method_bodies": {
                    "type": "boolean",
                    "description": "Include method source code (default: false)"
                }
            },
            "required": ["class_name", "file_path"]
        }
    )
]

# Tool handlers

async def handle_get_interface_context(
    class_name: str,
    file_path: str,
    repo_path: str = "."
) -> Dict[str, Any]:
    """
    Handler for get_interface_context tool.
    """
    from .services import get_services
    services = get_services(repo_path)

    interface_gen = InterfaceMapGenerator(
        services.graph_service,
        services.scip_service
    )

    # Find class symbol from name and file
    class_symbol = services.scip_service.find_class_symbol(file_path, class_name)

    if not class_symbol:
        return {"error": f"Class {class_name} not found in {file_path}"}

    # Get interface context
    interface = interface_gen.get_class_interface(class_symbol)

    # Get parent interface
    parent_interface = None
    if interface.parent_class:
        parent_interface = interface_gen.get_class_interface(interface.parent_class)

    # Get sibling interfaces
    sibling_interfaces = [
        interface_gen.get_class_interface(s)
        for s in interface.sibling_classes[:5]  # Limit to 5 siblings
    ]

    # Format for LLM consumption
    return format_interface_context(interface, parent_interface, sibling_interfaces)


def format_interface_context(
    target: 'ClassInterface',
    parent: Optional['ClassInterface'],
    siblings: List['ClassInterface']
) -> Dict[str, Any]:
    """
    Format interface context for LLM consumption.

    Returns structured data that's easy for LLMs to understand.
    """
    return {
        "class": {
            "name": target.class_name,
            "file": target.file_path,
            "line": target.line_number,
            "parent": target.parent_class,
            "siblings": target.sibling_classes
        },
        "methods": {
            "inherited": [
                {
                    "name": m.name,
                    "signature": m.signature,
                    "defined_in": m.defined_in_class
                }
                for m in target.inherited_methods
            ],
            "overridden": [
                {
                    "name": m.name,
                    "signature": m.signature,
                    "overrides": m.inherited_from,
                    "depth": m.override_depth
                }
                for m in target.overridden_methods
            ],
            "new": [
                {
                    "name": m.name,
                    "signature": m.signature
                }
                for m in target.new_methods
            ]
        },
        "metrics": {
            "total_methods": target.total_methods,
            "override_ratio": target.override_ratio
        },
        "sibling_comparison": {
            sibling: methods
            for sibling, methods in target.sibling_overrides.items()
        },
        "parent_methods": [
            {
                "name": m.name,
                "signature": m.signature
            }
            for m in (parent.new_methods + parent.overridden_methods if parent else [])
        ]
    }
```

### 4.2 Tool Registration

**Update:** `src/server/mcp_server.py`

```python
# Add to existing tool registration

from .architecture_tools import (
    ARCHITECTURE_TOOLS,
    handle_get_interface_context,
    handle_detect_redundant_code_after_change,
    handle_find_similar_historical_refactors,
    handle_analyze_sibling_implementations
)

# Register tools
for tool in ARCHITECTURE_TOOLS:
    server.register_tool(tool)

# Register handlers
@server.call_tool("get_interface_context")
async def get_interface_context(arguments: dict) -> List[TextContent]:
    result = await handle_get_interface_context(**arguments)
    return [TextContent(type="text", text=json.dumps(result, indent=2))]

@server.call_tool("detect_redundant_code_after_change")
async def detect_redundant_code(arguments: dict) -> List[TextContent]:
    result = await handle_detect_redundant_code_after_change(**arguments)
    return [TextContent(type="text", text=json.dumps(result, indent=2))]

# ... register other handlers
```

---

## 5. Example Workflow: Django PR #20369

### 5.1 Tool Invocation Sequence

```
User: "Add DatabaseFeatures.prohibits_dollar_signs_in_column_aliases"

1. Agent calls: get_interface_context(
     class_name="SQLCompiler",
     file_path="django/db/backends/postgresql/compiler.py"
   )

   Response:
   {
     "class": {
       "name": "SQLCompiler",
       "parent": "BaseSQLCompiler",
       "siblings": ["MySQLCompiler", "SQLiteCompiler", "OracleCompiler"]
     },
     "methods": {
       "overridden": [
         {"name": "quote_name_unless_alias", "overrides": "BaseSQLCompiler"}
       ]
     },
     "sibling_comparison": {
       "MySQLCompiler": [],    // No overrides
       "SQLiteCompiler": [],   // No overrides
       "OracleCompiler": []    // No overrides
     }
   }

   → Agent sees: Only PostgreSQL overrides this method. Siblings don't.

2. Agent calls: find_similar_historical_refactors(
     proposed_change="Add feature flag to base DatabaseFeatures class",
     affected_files=["django/db/backends/base/features.py"]
   )

   Response:
   {
     "patterns": [{
       "type": "feature_flag_addition",
       "follow_through_frequency": 0.87,
       "recommendations": [
         "Consider centralizing the check in base class",
         "Look for backend-specific overrides that may become redundant",
         "In 87% of similar cases, the override was removed"
       ]
     }]
   }

   → Agent sees: Historical pattern suggests centralizing and removing override.

3. Agent makes changes:
   - Adds flag to BaseDatabaseFeatures
   - Moves check to base SQLCompiler
   - Removes PostgreSQL override

4. Agent calls: detect_redundant_code_after_change(
     change_description="Added feature flag and centralized check in base",
     affected_files=[
       "django/db/backends/base/features.py",
       "django/db/models/sql/compiler.py"
     ]
   )

   Response:
   {
     "redundant_overrides": [{
       "class_name": "SQLCompiler",
       "method_name": "quote_name_unless_alias",
       "file_path": "django/db/backends/postgresql/compiler.py",
       "confidence": 0.95,
       "evidence": [
         "Base method grew from 8 to 14 lines",
         "Base method now checks: features.prohibits_dollar_signs_in_column_aliases",
         "Override is now a pure_super with 95% confidence"
       ],
       "recommendation": "Remove this override - base class handles it now"
     }]
   }

   → Confirms the PostgreSQL override should be removed.
```

### 5.2 Expected Output Match

With ICP tools, the agent achieves **83%+ match** to Django Fellow solution vs **33%** without.

---

## 6. Implementation Timeline

| Phase | Component | Files | Est. Effort |
|-------|-----------|-------|-------------|
| 1 | Interface Map Generator | `interface_map_generator.py` | 1 week |
| 2 | Thin Wrapper Detector | `thin_wrapper_detector.py` | 1 week |
| 3 | Redundancy Detector | `redundancy_detector.py` | 1 week |
| 4 | Pattern Library | `pattern_library.py` | 2 weeks |
| 5 | MCP Tool Integration | `architecture_tools.py` | 1 week |
| 6 | Tests & Validation | `tests/architecture/` | 1 week |
| **Total** | | | **7 weeks** |

---

## 7. Success Metrics

| Metric | Baseline (No ICP) | Target (With ICP) |
|--------|-------------------|-------------------|
| Architectural correctness | 33% | 85%+ |
| Redundant code detection | 0% | 90%+ |
| Override removal accuracy | Manual | Automated |
| Pattern match precision | N/A | 80%+ |
| Tool response latency | N/A | <2s |

---

## 8. Dependencies

### 8.1 Existing Portcullis Components Required

- `RustworkxDependencyGraph` with `_inheritance_graph`
- `TemporalSCIPService` for before/after snapshots
- `SCIPService` for symbol metadata
- `GitService` for history scanning

### 8.2 New Dependencies

None required. Implementation uses existing Python AST module and Portcullis infrastructure.

---

## 9. Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| AST parsing failures | Medium | Fallback to regex patterns |
| Large class hierarchies | Medium | Limit depth, use caching |
| Pattern library noise | Low | Require minimum sample size |
| False positive redundancy | High | Confidence thresholds, evidence |

---

## 10. Appendix: Data Structures Reference

### 10.1 SCIP Symbol ID Format

```
Module:    scip-python python . 1.0.0 `module.path`/
Class:     scip-python python . 1.0.0 `module.path`/ClassName#
Method:    scip-python python . 1.0.0 `module.path`/ClassName#method_name().
```

### 10.2 Inheritance Graph Edge Direction

```
Child → Parent (edge direction)

To find subclasses: predecessors(parent_node)
To find parents: successors(child_node)
```

### 10.3 Feature Flag Detection Patterns

```python
FEATURE_FLAG_PATTERNS = [
    r'self\.connection\.features\.\w+',
    r'self\.config\.[A-Z_]+',
    r'settings\.[A-Z_]+',
    r'is_\w+_enabled\(\)',
    r'feature_flag\[',
]
```

---

*Technical Specification v1.0 - Portcullis Interface Context Provider*
