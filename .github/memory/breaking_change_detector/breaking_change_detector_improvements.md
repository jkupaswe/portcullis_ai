# Breaking Change Detector Improvements - Session Learnings

## Date: December 2024

---

## 1. Critical Bug: Breaking Changes Not Surfacing to API

### Problem
During `analyze_repository_temporal`, Phase 7 correctly detected 1399 breaking changes, but:
- `get_temporal_context()` reported 0 breaking changes
- `get_breaking_changes_since()` returned empty list

### Root Cause
Breaking changes were computed in `_detect_all_breaking_changes()` but **not stored** for later retrieval. The method returned alerts but didn't persist them to `self._breaking_change_alerts`.

### Solution
Update `_detect_all_breaking_changes()` to store alerts before returning:

```python
async def _detect_all_breaking_changes(
    self,
    timelines: Dict[str, SymbolTimeline],
    deltas: List[SemanticDelta],
    dep_graph: NetworkXDependencyGraph
) -> List[BreakingChangeAlert]:
    # ... detection logic ...
    
    # CRITICAL: Store for later retrieval
    self._breaking_change_alerts = alerts
    
    print(f"[TemporalSCIP] Created and stored {len(alerts)} breaking change alerts", 
          file=sys.stderr)
    
    return alerts
```

### Key Insight
The `_detect_all_breaking_changes()` method should be the **single source of truth** for breaking change detection and storage. Don't duplicate detection logic in `analyze_repository` Phase 7.

---

## 2. Method Signature Mismatch in `_build_complete_timelines`

### Problem
```
TemporalSCIPService._build_complete_timelines() takes 3 positional arguments but 4 were given
```

### Root Cause
After refactoring `_build_complete_timelines()` to take 2 parameters (indexed_commits, commits), the call site in `analyze_repository` Phase 5 was still passing 3 parameters (commits, indexed_commits, deltas).

### Solution
Either:
1. Update method signature to accept `deltas` parameter
2. Or update call site to match new signature

We chose option 1 - the method should accept and use deltas for efficient timeline building:

```python
async def _build_complete_timelines(
    self,
    commits: List[str],
    indexed_commits: Dict[str, "IndexedCommit"],
    deltas: List["SemanticDelta"]  # Added parameter
) -> Dict[str, SymbolTimeline]:
```

### Key Insight
When refactoring method signatures, always search for ALL call sites and update them together.

---

## 3. Timeline Building Without Deltas

### Question
Should we create timelines even when there are no deltas (e.g., single commit)?

### Answer: YES

Even with a single commit (no deltas between commits), you should:
1. Create initial timelines for all symbols discovered
2. Record `CREATED` changes for each symbol
3. Have a complete picture of the codebase at that point

### Implementation Pattern
```python
async def _build_complete_timelines(self, commits, indexed_commits, deltas):
    timelines = {}
    previous_symbols = {}
    
    for i, commit_hash in enumerate(commits):
        indexed = indexed_commits.get(commit_hash)
        if not indexed:
            continue
        
        current_symbols = indexed.symbols
        
        # First commit: initialize all timelines with CREATED changes
        if not previous_symbols:
            for sym_id, snapshot in current_symbols.items():
                initial_change = SymbolChange(
                    symbol_id=sym_id,
                    change_type=ChangeType.CREATED,
                    # ... other fields
                )
                timelines[sym_id] = SymbolTimeline(
                    symbol_id=sym_id,
                    changes=[initial_change],
                    # ... other fields
                )
            previous_symbols = current_symbols.copy()
            continue
        
        # Subsequent commits: use delta if available, else compute manually
        delta = deltas[i - 1] if i > 0 and i - 1 < len(deltas) else None
        
        if delta and delta.has_changes:
            self._apply_delta_to_timelines(timelines, delta, commit_hash)
        else:
            self._compute_and_apply_changes(timelines, previous_symbols, current_symbols, commit_hash)
        
        previous_symbols = current_symbols.copy()
```

---

## 4. Breaking Change Alert Flow

### Correct Data Flow
```
analyze_repository()
    │
    ├─► Phase 4: Compute semantic deltas
    │       └─► delta.breaking_changes populated in SemanticDelta
    │
    ├─► Phase 7: _detect_all_breaking_changes()
    │       ├─► Collect all delta.breaking_changes
    │       ├─► Create BreakingChangeAlert objects with context
    │       ├─► Store in self._breaking_change_alerts  ← CRITICAL
    │       └─► Return alerts
    │
    └─► get_temporal_context() / get_breaking_changes_since()
            └─► Read from self._breaking_change_alerts
```

### Key Fields for BreakingChangeAlert
```python
BreakingChangeAlert(
    alert_id=f"break-{symbol_id[:16]}-{commit_hash[:8]}",
    symbol_id=symbol_id,
    change_type=change.change_type,
    risk_level=BreakingChangeRisk.MEDIUM,  # Enum, not string
    affected_files=affected_files[:20],
    affected_symbols=dependents[:20],
    explanation=self._generate_breaking_explanation(...),
    suggested_actions=self._generate_breaking_suggestions(...),
    historical_context=self._generate_historical_context(...),
    commit_hash=change.commit_hash,
    timestamp=change.timestamp
)
```

---

## 5. Accessing Breaking Changes in get_temporal_context

### Pattern for Retrieving Stored Alerts
```python
async def get_temporal_context(self) -> Dict[str, Any]:
    # Check stored alerts first (from _detect_all_breaking_changes)
    breaking_change_alerts = getattr(self, '_breaking_change_alerts', None) or []
    
    # Fallback to context if available
    if not breaking_change_alerts and hasattr(ctx, 'recent_breaking_changes'):
        breaking_change_alerts = ctx.recent_breaking_changes or []
    
    breaking_change_count = len(breaking_change_alerts)
    
    # Log for debugging
    print(f"[TemporalContext] Breaking changes available: {breaking_change_count}", 
          file=sys.stderr)
```

---

## 6. Design Principle: Single Source of Truth

### Anti-Pattern (What We Fixed)
```python
# BAD: Breaking change logic scattered across multiple places
async def analyze_repository(self, ...):
    # Phase 7 has its own breaking change detection logic
    breaking_changes = []
    for delta in deltas:
        breaking_changes.extend(delta.breaking_changes)
    # ... create alerts here ...
    
# AND ALSO
async def _detect_all_breaking_changes(self, ...):
    # Duplicate logic here
    for delta in deltas:
        all_breaking.extend(delta.breaking_changes)
```

### Correct Pattern
```python
# GOOD: Single method handles all breaking change detection
async def _detect_all_breaking_changes(self, timelines, deltas, dep_graph):
    """
    Single source of truth for breaking change detection.
    Also stores alerts in self._breaking_change_alerts.
    """
    # All detection logic here
    # All alert creation here
    # Storage happens here
    self._breaking_change_alerts = alerts
    return alerts

# Phase 7 just calls the method
async def analyze_repository(self, ...):
    # Phase 7
    breaking_alerts = await self._detect_all_breaking_changes(
        timelines, deltas, self._nx_dependency_graph
    )
```

---

## 7. Debugging Breaking Change Issues

### Key Log Lines to Watch
```
[TemporalSCIP] Found 1399 breaking changes in 0.0s        ← Detection works
[TemporalSCIP] Created and stored 1399 alerts             ← Storage works
[TemporalContext] Breaking changes available: 1399        ← Retrieval works
```

### Red Flags
```
[TemporalSCIP] Found 1399 breaking changes in 0.0s
[TemporalSCIP]   Context built: 1000 timelines, 0 breaking changes  ← PROBLEM!
[TemporalContext] Breaking changes available: 0                      ← PROBLEM!
```

---

## 8. SymbolChange Required Fields

When creating `SymbolChange` objects, ensure all required fields are populated:

```python
SymbolChange(
    symbol_id=sym_id,
    name=snapshot.name,           # Required
    kind=snapshot.kind,           # Required  
    change_type=ChangeType.CREATED,
    file_path=snapshot.file_path, # Required
    new_line=snapshot.line_number,
    new_signature=snapshot.signature,
    new_visibility=snapshot.visibility,
    commit_hash=commit_hash,
    before=None,                  # Optional for CREATED
    after=snapshot                # The new state
)
```

---

## 9. Risk Level Handling

### Converting String to Enum
```python
risk_level = change.risk_level
if isinstance(risk_level, str):
    try:
        risk_level = BreakingChangeRisk(risk_level)
    except ValueError:
        risk_level = BreakingChangeRisk.MEDIUM
elif risk_level is None:
    risk_level = BreakingChangeRisk.MEDIUM
```

### Risk Level Severity Order
```python
risk_order = {
    BreakingChangeRisk.CRITICAL: 0,
    BreakingChangeRisk.HIGH: 1,
    BreakingChangeRisk.MEDIUM: 2,
    BreakingChangeRisk.LOW: 3,
    BreakingChangeRisk.NONE: 4
}
alerts.sort(key=lambda a: risk_order.get(a.risk_level, 4))
```

---

## 10. Stability Score Calculation

### Don't Count CREATED as Instability
```python
def _calculate_stability_score(self, timeline: SymbolTimeline) -> float:
    # Filter out CREATED changes - they don't indicate instability
    significant_changes = [
        c for c in timeline.changes 
        if c.change_type != ChangeType.CREATED
    ]
    
    if not significant_changes:
        return 1.0  # Perfectly stable
    
    # Weight by severity
    severity_weights = {
        ChangeType.DELETED: 1.0,
        ChangeType.SIGNATURE_CHANGED: 0.8,
        ChangeType.RENAMED: 0.6,
        ChangeType.MOVED: 0.5,
        ChangeType.VISIBILITY_CHANGED: 0.4,
        ChangeType.MODIFIED: 0.2,
        ChangeType.CREATED: 0.0,  # Doesn't count
        ChangeType.DEPRECATED: 0.3,
    }
    # ... calculation ...
```

---

## Summary Checklist

When working on breaking change detection:

- [ ] `_detect_all_breaking_changes()` stores alerts in `self._breaking_change_alerts`
- [ ] Method signatures match between definition and call sites
- [ ] Timelines are created even for single-commit analysis
- [ ] `get_temporal_context()` checks `_breaking_change_alerts` first
- [ ] `get_breaking_changes_since()` checks `_breaking_change_alerts` first
- [ ] Risk levels are properly converted from strings to enums
- [ ] CREATED changes don't count toward instability scores
- [ ] All required fields are populated in SymbolChange objects