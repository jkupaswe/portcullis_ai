# Bug Fix Delta Report

**Date:** 2026-02-26
**Branch:** claude/validate-pipeline-accuracy-WIC7l
**Fixes:** Bug 1 (SymbolType filter) + Bug 2 (ROLE_IMPORT pre-scan)

## Before Fix

| Metric | Value |
|--------|-------|
| Combined pipeline cross-file edges (target files) | 38 |
| Import pairs detected (Pass 2a) | 0 |
| Total edges in graph | 5,479 |
| References dropped by SymbolType filter | 19,441 (77.4%) |
| Visibility filter drop rate | 6.7% (187 / 2,804) |
| breaking_change_detector → dependency_graph edges | 0 |
| breaking_change_detector total cross-file edges | 1 |

## After Fix

| Metric | Value |
|--------|-------|
| Combined pipeline cross-file edges (target files) | 103 |
| Import pairs detected (Pass 2a) | 385 (scip_role=0, binding_table=385) |
| Total edges in graph | 21,586 |
| References dropped by SymbolType filter | 0 (filter removed) |
| Visibility filter drop rate | 0.5% (37 / 7,296) |
| breaking_change_detector → dependency_graph edges | 12 |
| breaking_change_detector total cross-file edges | 12 |

## Edge Volume Assessment

Total graph edges went from 5,479 → 21,586 (3.9x). The increase comes from:
- `reference` edges (1,479 — field access, property reads on known symbols)
- `argument` edges (7,433 — keyword arguments to function/method calls)
- `assignment` edges (1,057 — assignments to attributes of known symbols)
- `attribute_access` edges (6,157 — dot-access on known objects)

These are legitimate cross-file relationships that the pipeline was silently dropping.
The 37 remaining dropped edges (0.5% drop rate) are name collisions like `extract_symbols`,
`name`, `set_store` — exactly the kind of noise the visibility filter is designed to catch.

**Follow-up consideration:** The `reference` edge type now surfaces heavily (1,479 total,
39 in target files). These represent field reads and property accesses — high volume but
low architectural signal. A post-classification filter on edge types (e.g., excluding
`reference` from impact analysis) may be worth considering, but should be done as a
separate product decision, not by re-adding the SymbolType pre-filter.

## Tracked Relationships

| ID | Source → Target | Symbol | Type | Before | After |
|----|----------------|--------|------|--------|-------|
| R010 | breaking_change_detector → dependency_graph | get_dependents | call | ❌ | ✅ |
| R011 | breaking_change_detector → dependency_graph | get_symbol | call | ❌ | ✅ |
| R012 | breaking_change_detector → dependency_graph | get_transitive_dependents | call | ❌ | ✅ |
| R013 | breaking_change_detector → dependency_graph | NetworkXDependencyGraph | import | ❌ | ✅ |
| R018 | breaking_change_detector → dependency_graph | NetworkXDependencyGraph | type_reference | ❌ | ✅ |
| R019 | breaking_change_detector → dependency_tracker | ARCHITECTURAL_CATEGORIES | import | ❌ | ✅ |
| R041 | dependency_tracker → dependency_graph | NetworkXDependencyGraph | import | ❌ | ✅ |
| R095 | dependency_tracker → dependency_graph | NetworkXDependencyGraph | type_reference | ❌ | ✅ |

All 8 tracked relationships recovered: **8/8 (100%)**.

## Regression Check

23 edges from the "before" set changed in the "after" set:

- **10 reclassified**: Same source→target pair, but edge type changed to a more precise
  classification now that the full reference reaches tree-sitter. Examples:
  - `_build_graph_from_index::add_dependency` was `call`, now `assignment` (correct — it's
    passed as a keyword argument, not called)
  - `_build_graph_from_index::resolve_enclosing_scope` was `call`, now `assignment`

- **13 re-attributed**: Same target symbol exists in the after set, but attributed to a
  different source symbol (the true enclosing scope, now that more references flow through).
  Every one of these 13 target symbols (`add_dependency`, `get_symbol`, `iter_symbols`,
  `analyze_impact`, etc.) still appears in the after set with correct attribution.

**No actual relationship coverage was lost.** The fix is purely additive.

## New Edges (Not Previously Tracked)

88 new edges appeared in the target-file comparison. Key categories:

### breaking_change_detector.py (11 new edges)
- 3× `parameter_type` → dependency_graph.py::NetworkXDependencyGraph (type annotations)
- 3× `argument` → dependency_graph.py::NetworkXDependencyGraph (argument passing)
- 3× `call` → dependency_graph.py (get_dependents, get_transitive_dependents, get_symbol)
- 1× `import` → dependency_graph.py::NetworkXDependencyGraph
- 1× `import` → dependency_tracker.py::ARCHITECTURAL_CATEGORIES

### dependency_tracker.py (77 new edges)
- 39× `reference` — field/property reads on dependency_graph and syntactic_context_classifier symbols
- 10× `assignment` — keyword argument passing and attribute assignment
- 10× `argument` — function/method argument passing
- 6× `attribute_access` — dot-access on graph objects
- 2× `type_reference`, 2× `return_type`, 2× `call`, 1× `import` — structural relationships

## src. Prefix Mismatch (Deferred)

After fixing Bug 1, the `src.` prefix mismatch in module `__init__` symbols still exists
but is largely masked. The tree-sitter binding table + module-keyed index (Pass 1.75)
handles the normalization for import resolution. The 446 affected `__init__` references
are module-level symbols that now flow through to tree-sitter classification, where they
are correctly classified as `import` edges. The `_detect_source_roots()` + ancestor
package indexing in the module-keyed index already bridges the `src.` prefix gap for
symbol lookup.

**Status:** No additional fix needed at this time.
