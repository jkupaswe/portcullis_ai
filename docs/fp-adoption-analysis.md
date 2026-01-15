# Functional Programming Adoption Opportunities for Portcullis

Based on "Functional Programming in Scala" by Paul Chiusano and Rúnar Bjarnason

## Executive Summary

Portcullis already uses several FP patterns (immutable dataclasses, pure computation functions, composition). This document identifies substantial opportunities to deepen FP adoption that would improve code quality, testability, and align the product's architecture with its mission of detecting code evolution patterns.

---

## Part 1: Architecture Opportunities

### 1.1 Effect Separation with IO Monad Pattern

**Current State:**
Services like `TemporalSCIPService` and `HistoricalSentinelService` mix effectful operations (file I/O, subprocess calls, git operations) with pure computation.

**FP Opportunity (from Chapter 13 - External Effects and I/O):**
Adopt an effect description pattern where operations are *described* rather than *executed*:

```python
from dataclasses import dataclass
from typing import TypeVar, Generic, Callable

A = TypeVar('A')
B = TypeVar('B')

@dataclass(frozen=True)
class IO(Generic[A]):
    """Describes an effectful computation without executing it."""
    run: Callable[[], A]

    def map(self, f: Callable[[A], B]) -> 'IO[B]':
        return IO(lambda: f(self.run()))

    def flat_map(self, f: Callable[[A], 'IO[B]']) -> 'IO[B]':
        return IO(lambda: f(self.run()).run())

# Usage in TemporalSCIPService
def get_commit_history(repo_path: str, max_commits: int) -> IO[List[Commit]]:
    """Describes getting commit history - doesn't execute until run()."""
    return IO(lambda: git.Repo(repo_path).iter_commits(max_count=max_commits))

def index_commit(commit: Commit) -> IO[SCIPIndex]:
    """Describes indexing - pure description of the operation."""
    return IO(lambda: scip_indexer.index(commit))

# Composition is now explicit and testable
def analyze_commits(repo_path: str, n: int) -> IO[AnalysisResult]:
    return (get_commit_history(repo_path, n)
            .flat_map(lambda commits: traverse(commits, index_commit))
            .map(compute_deltas))
```

**Benefit:** The entire analysis pipeline becomes a *description* that can be inspected, transformed, and tested without executing side effects.

### 1.2 Stream Processing for Incremental Analysis

**Current State:**
The analysis pipeline processes commits in batches with manual state threading.

**FP Opportunity (from Chapter 15 - Stream Processing):**
Model commit analysis as an infinite stream with incremental processing:

```python
@dataclass(frozen=True)
class Stream(Generic[A]):
    """Lazy stream with incremental processing."""
    head: A
    tail: Callable[[], Optional['Stream[A]']]

def commit_stream(repo: git.Repo) -> Stream[Commit]:
    """Infinite stream of commits, lazily evaluated."""
    commits = repo.iter_commits()
    def from_iterator(it):
        try:
            head = next(it)
            return Stream(head, lambda: from_iterator(it))
        except StopIteration:
            return None
    return from_iterator(commits)
```

**Benefit:** Enables true incremental analysis - process new commits without reprocessing old ones. Memory-efficient for large repositories.

### 1.3 Algebraic Data Types for Change Classification

**Current State:**
Changes are classified using enums with external logic.

**FP Opportunity (from Chapter 3 - Functional Data Structures):**
Use ADTs with pattern matching to make illegal states unrepresentable:

```python
from __future__ import annotations
from dataclasses import dataclass
from typing import Union

# Algebraic Data Type for changes
@dataclass(frozen=True)
class Created:
    symbol: SymbolSnapshot

@dataclass(frozen=True)
class Modified:
    before: SymbolSnapshot
    after: SymbolSnapshot

@dataclass(frozen=True)
class SignatureChanged:
    before: SymbolSnapshot
    after: SymbolSnapshot
    old_params: List[str]
    new_params: List[str]

@dataclass(frozen=True)
class Deleted:
    symbol: SymbolSnapshot

SymbolChange = Union[Created, Modified, SignatureChanged, Deleted]

# Pattern matching with exhaustive handling
def compute_risk(change: SymbolChange) -> RiskLevel:
    match change:
        case Created(symbol):
            return RiskLevel.NONE
        case Modified(before, after):
            return _modified_risk(before, after)
        case SignatureChanged(_, _, old_p, new_p):
            if len(new_p) < len(old_p):
                return RiskLevel.HIGH  # Removed parameters
            return RiskLevel.MEDIUM
        case Deleted(symbol):
            return RiskLevel.CRITICAL if symbol.dependents else RiskLevel.LOW
```

**Benefit:** The type system enforces that all cases are handled. No more forgotten edge cases.

---

## Part 2: Value Proposition Opportunities

### 2.1 Property-Based Testing for Sentinel Guarantees

**Current Value Proposition:** Portcullis detects reverted changes, oscillating code, and zombie patterns.

**FP Enhancement (from Chapter 8 - Property-Based Testing):**

The book's property-based testing approach can strengthen Portcullis's core value proposition by *proving* detection guarantees:

```python
from hypothesis import given, strategies as st

# Property: Explicit reverts are ALWAYS detected
@given(st.lists(st.text(), min_size=2))
def test_explicit_revert_detection(commit_messages):
    """If a commit message says 'revert', we detect it."""
    repo = create_test_repo_with_commits(commit_messages)
    for i, msg in enumerate(commit_messages):
        if 'revert' in msg.lower():
            reverts = detector.find_reverts(repo)
            assert any(r.commit_hash == commits[i].hash for r in reverts)

# Property: Oscillation detection is monotonic
@given(st.lists(st.sampled_from(['A', 'B']), min_size=3))
def test_oscillation_monotonic(states):
    """More state flips → higher oscillation score (never decreases)."""
    scores = []
    for i in range(len(states)):
        partial = states[:i+1]
        scores.append(compute_oscillation(partial))
    assert scores == sorted(scores)  # Monotonically increasing
```

**Value Prop Enhancement:** Instead of "Portcullis detects reverts," say "Portcullis *guarantees* revert detection with mathematically-proven properties."

### 2.2 Composable Risk Algebra

**FP Opportunity (from Chapter 10 - Monoids):**
Model risk as a monoid enabling composable, parallel risk computation:

```python
@dataclass(frozen=True)
class RiskScore:
    """Risk as a monoid - enables parallel aggregation."""
    revert_risk: float = 0.0
    oscillation_risk: float = 0.0
    dependency_risk: float = 0.0

    @staticmethod
    def empty() -> 'RiskScore':
        return RiskScore()

    def combine(self, other: 'RiskScore') -> 'RiskScore':
        return RiskScore(
            revert_risk=max(self.revert_risk, other.revert_risk),
            oscillation_risk=self.oscillation_risk + other.oscillation_risk,
            dependency_risk=self.dependency_risk * other.dependency_risk
        )
```

**Value Prop Enhancement:** Risk assessment becomes "embarrassingly parallel" - analyze large codebases faster.

### 2.3 Temporal Queries as a Combinator Library

**FP Opportunity (from Chapter 9 - Parser Combinators):**
Build a DSL for temporal code queries using combinator patterns:

```python
@dataclass(frozen=True)
class TemporalQuery(Generic[A]):
    """Composable temporal query."""
    run: Callable[[Timeline], A]

    def map(self, f: Callable[[A], B]) -> 'TemporalQuery[B]':
        return TemporalQuery(lambda t: f(self.run(t)))

    def filter(self, pred: Callable[[A], bool]) -> 'TemporalQuery[A]':
        return TemporalQuery(lambda t: self.run(t) if pred(self.run(t)) else None)

    def and_then(self, other: 'TemporalQuery[B]') -> 'TemporalQuery[Tuple[A, B]]':
        return TemporalQuery(lambda t: (self.run(t), other.run(t)))

# Primitive queries
def symbol_at(commit: str) -> TemporalQuery[SymbolSnapshot]:
    return TemporalQuery(lambda t: t.snapshot_at(commit))

def changes_between(start: str, end: str) -> TemporalQuery[List[SymbolChange]]:
    return TemporalQuery(lambda t: t.changes_in_range(start, end))

# Composed queries via combinators
def risky_changes_since(commit: str) -> TemporalQuery[List[SymbolChange]]:
    return (changes_between(commit, 'HEAD')
            .filter(lambda changes: any(c.risk_level == 'HIGH' for c in changes)))
```

**Value Prop Enhancement:** AI agents can compose complex temporal queries without understanding internals.

---

## Part 3: Implementation Opportunities

### 3.1 Either for Error Handling

**FP Opportunity (from Chapter 4 - Handling Errors Without Exceptions):**

```python
from dataclasses import dataclass
from typing import TypeVar, Generic, Union, Callable

@dataclass(frozen=True)
class Left(Generic[E]):
    value: E

@dataclass(frozen=True)
class Right(Generic[A]):
    value: A

Either = Union[Left[E], Right[A]]

# Usage in sentinel_service
@dataclass
class AnalysisError:
    phase: str
    message: str
    recoverable: bool

def detect_reverts(commits: List[Commit]) -> Either[AnalysisError, List[RevertEvent]]:
    if not commits:
        return Left(AnalysisError("detect_reverts", "No commits", recoverable=True))
    return Right(found_reverts)

def analyze_patch(patch: str) -> Either[AnalysisError, PatchRiskAnalysis]:
    return (parse_patch(patch)
            .flat_map(extract_changed_symbols)
            .flat_map(assess_symbol_risks)
            .map(aggregate_into_analysis))
```

**Benefit:** Error handling is explicit in types. No hidden failure modes. Composable error chains.

### 3.2 State Monad for Pure State Threading

**FP Opportunity (from Chapter 6 - Purely Functional State):**

```python
@dataclass(frozen=True)
class State(Generic[S, A]):
    """Pure state transformer."""
    run: Callable[[S], Tuple[A, S]]

    def map(self, f: Callable[[A], B]) -> 'State[S, B]':
        def new_run(s: S) -> Tuple[B, S]:
            a, s2 = self.run(s)
            return f(a), s2
        return State(new_run)

    def flat_map(self, f: Callable[[A], 'State[S, B]']) -> 'State[S, B]':
        def new_run(s: S) -> Tuple[B, S]:
            a, s2 = self.run(s)
            return f(a).run(s2)
        return State(new_run)

@dataclass(frozen=True)
class AnalysisState:
    """Immutable analysis state."""
    timelines: Dict[str, SymbolTimeline]
    deltas: Tuple[SemanticDelta, ...]
    commit_order: Tuple[str, ...]

def process_commit(commit: IndexedCommit) -> State[AnalysisState, SemanticDelta]:
    def run(s: AnalysisState) -> Tuple[SemanticDelta, AnalysisState]:
        delta = compute_delta(s, commit)
        new_state = AnalysisState(
            timelines={**s.timelines, **update_timelines(s.timelines, commit)},
            deltas=s.deltas + (delta,),
            commit_order=s.commit_order + (commit.commit_hash,)
        )
        return delta, new_state
    return State(run)
```

**Benefit:** State changes are explicit and trackable. No hidden mutation. Easy to test with any initial state.

### 3.3 Applicative for Parallel Validation

**FP Opportunity (from Chapter 12 - Applicative and Traversable Functors):**

```python
@dataclass(frozen=True)
class Validation(Generic[E, A]):
    """Accumulates ALL errors instead of failing on first."""
    value: Either[List[E], A]

    @staticmethod
    def map2(
        va: 'Validation[E, A]',
        vb: 'Validation[E, B]',
        f: Callable[[A, B], C]
    ) -> 'Validation[E, C]':
        match (va.value, vb.value):
            case (Right(a), Right(b)):
                return Validation(Right(f(a, b)))
            case (Left(e1), Left(e2)):
                return Validation(Left(e1 + e2))  # Accumulate all errors!
            case (Left(e), _):
                return Validation(Left(e))
            case (_, Left(e)):
                return Validation(Left(e))

# Validate patch with ALL errors accumulated
def validate_patch(patch: str) -> Validation[str, ValidatedPatch]:
    return Validation.map2(
        Validation.map2(
            validate_not_empty(patch),
            validate_syntax(patch),
            lambda a, b: (a, b)
        ),
        Validation.map2(
            validate_no_secrets(patch),
            validate_size_limit(patch),
            lambda a, b: (a, b)
        ),
        lambda ab, cd: ValidatedPatch(patch)
    )
```

**Benefit:** Get ALL validation errors at once instead of fixing one at a time. Better UX for AI agents.

### 3.4 Traversable for Batch Operations

**FP Opportunity (from Chapter 12):**

```python
def traverse(xs: List[A], f: Callable[[A], Either[E, B]]) -> Either[E, List[B]]:
    """Transform list through fallible function."""
    results = []
    for x in xs:
        match f(x):
            case Right(value):
                results.append(value)
            case Left(err):
                return Left(err)
    return Right(results)

# Usage
def index_all_commits(commits: List[Commit]) -> Either[IndexError, List[IndexedCommit]]:
    return traverse(commits, index_commit)
```

**Benefit:** Clean batch operations with proper error handling. No manual loops.

---

## Part 4: TypeScript (VS Code Extension) Opportunities

### 4.1 fp-ts Integration

The TypeScript extension can adopt fp-ts for functional patterns:

```typescript
import * as E from 'fp-ts/Either';
import * as TE from 'fp-ts/TaskEither';
import { pipe } from 'fp-ts/function';

type JobError = { tag: 'NotConnected' } | { tag: 'Timeout' } | { tag: 'ServerError', message: string };

const startAnalysis = (client: MCPClient, maxCommits: number): TE.TaskEither<JobError, TrackedJob> =>
  pipe(
    TE.fromPredicate(
      () => client.isConnected(),
      (): JobError => ({ tag: 'NotConnected' })
    )(undefined),
    TE.chain(() => TE.tryCatch(
      () => client.startFullAnalysis(maxCommits),
      (e): JobError => ({ tag: 'ServerError', message: String(e) })
    )),
    TE.map(jobId => ({ id: jobId, type: 'full_analysis', startedAt: new Date(), status: initialStatus }))
  );
```

### 4.2 Immutable State Updates

```typescript
import { pipe } from 'fp-ts/function';
import * as L from 'monocle-ts/Lens';

const statusLens = L.fromPath<TrackedJob>()(['status']);

const updateJobStatus = (job: TrackedJob, newStatus: JobStatus): TrackedJob =>
  pipe(job, statusLens.set(newStatus));
```

---

## Summary: Prioritized FP Adoption Roadmap

| Priority | Area | FP Concept | Impact |
|----------|------|------------|--------|
| **HIGH** | Error Handling | Either/Validation | Eliminates hidden failures, better AI agent UX |
| **HIGH** | State Management | Immutable Dataclasses + State | Testability, debugging temporal analysis |
| **MEDIUM** | Risk Assessment | Monoid | Parallel computation, composable risk |
| **MEDIUM** | Temporal Queries | Combinator Library | DSL for AI agents |
| **MEDIUM** | Change Classification | ADTs | Type-safe exhaustive handling |
| **LOW** | Effect Management | IO Monad | Clean effect separation |
| **LOW** | Stream Processing | Lazy Streams | Memory efficiency for large repos |

---

## Conclusion

The principles from "Functional Programming in Scala" align naturally with Portcullis's mission:

1. **Temporal analysis is inherently functional** - it's about transforming sequences of snapshots
2. **Risk assessment is a fold** - accumulating evidence across time (monoid)
3. **Change detection is pattern matching** - ADTs make this explicit
4. **Error handling must be explicit** - AI agents can't handle hidden exceptions

By adopting these patterns, Portcullis can:
- **Strengthen its value proposition** with provable guarantees
- **Improve testability** through pure functions and explicit effects
- **Enable parallelism** through monoids and applicatives
- **Create a query DSL** that AI agents can compose naturally

The codebase already has a solid foundation with dataclasses and some pure functions. The next step is systematically applying Either for errors, making state transformations explicit, and building the temporal query combinator library.
