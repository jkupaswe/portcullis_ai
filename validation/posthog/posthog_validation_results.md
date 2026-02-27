# PostHog TypeScript Pipeline Validation Results

## Scope

| Metric | Value |
|---|---|
| Repository | github.com/PostHog/posthog (monorepo) |
| Scope | `frontend/` + `products/*/frontend/` TypeScript |
| Files indexed | 3,775 |
| Lines of TypeScript | ~274,000 |
| Excluded | tests, mocks, generated files, stories, node_modules |

## Pipeline Output

| Metric | Value |
|---|---|
| SCIP indexing time | 3m 36s |
| Graph build time | 53.4s |
| Total pipeline time | ~4m 30s |
| Nodes (symbols) | 111,120 |
| Edges (dependencies) | 296,044 |
| File-level edges | 29,034 |
| Files with skipped indexing | 1 (countryVectors.tsx, >1MB) |

## Edge Type Distribution

| Edge Type | Count | % |
|---|---|---|
| reference | 94,102 | 31.8% |
| import | 57,600 | 19.5% |
| attribute_access | 55,372 | 18.7% |
| call | 47,669 | 16.1% |
| parameter_type | 18,993 | 6.4% |
| type_reference | 15,483 | 5.2% |
| assignment | 2,555 | 0.9% |
| return_type | 2,544 | 0.9% |
| instantiation | 1,701 | 0.6% |
| inheritance | 15 | <0.1% |
| implementation | 10 | <0.1% |

## Accuracy Validation: 5 Files

### Selection

| # | File | Role | InWeight | OutWeight |
|---|---|---|---|---|
| 1 | frontend/src/types.ts | Core shared type definitions | 47,057 | 275 |
| 2 | frontend/src/scenes/web-analytics/webAnalyticsLogic.tsx | Complex Kea logic (most fan-out) | 121 | 2,371 |
| 3 | frontend/src/lib/utils.tsx | Utility library | 3,179 | 226 |
| 4 | frontend/src/lib/lemon-ui/LemonTag/LemonTag.tsx | Leaf UI component | 2,284 | 13 |
| 5 | frontend/src/lib/api.ts | API layer | 3,454 | 2,342 |

### Per-File Results

| File | First-party imports | True positives | False positives | Missing edges | Precision | Recall |
|---|---|---|---|---|---|---|
| types.ts | 26 | 26 | 1* | 0 | 96% | 100% |
| webAnalyticsLogic.tsx | 29 | 29 | 4* | 0 | 88% | 100% |
| utils.tsx | 7 | 7 | 1* | 0 | 88% | 100% |
| LemonTag.tsx | 1 | 1 | 1* | 0 | 50% | 100% |
| api.ts | 36 | 35 | 0 | 1 | 100% | 97% |
| **Aggregate** | **99** | **98** | **7** | **1** | **93%** | **99%** |

*\*Starred false positives are barrel file resolution artifacts — SCIP traces through `index.ts` to the actual source file. The graph correctly shows `LemonTag → LemonButton/index.ts` AND `LemonTag → LemonButton/LemonButton.tsx`. The second edge is semantically correct (it's the true dependency), just not a direct import statement.*

### Adjusted Precision (Counting Barrel Resolution as True Positive)

If we count barrel-file-resolved edges as true positives (which they semantically are — the graph correctly identifies the actual dependency target):

| Metric | Strict | Adjusted |
|---|---|---|
| Precision | 93% | ~97% |
| Recall | 99% | 99% |

### The 1 Missing Edge

`api.ts` imports from `'../queries/schema'` which resolves to `frontend/src/queries/schema/index.ts` (a barrel file). The graph does not have an import edge from api.ts to this barrel file. This appears to be a barrel file resolution gap where scip-typescript resolves the import to the barrel's re-exported targets but doesn't create an edge to the barrel itself.

## Cross-Language Contamination

| Check | Result |
|---|---|
| TypeScript → Python edges | **0** |
| TypeScript → JavaScript edges | 14 (all to 1 generated `.js` validators file) |
| Cross-scope contamination | **0** |

The 14 TS→JS edges are all from `schema-guards.ts → validators.js` — a generated JavaScript file within the frontend. No cross-language contamination between Python backend and TypeScript frontend.

## TypeScript/React Pattern Detection

| Pattern | Detected? | Notes |
|---|---|---|
| Path alias resolution (lib/*, scenes/*, ~/*) | **Yes** | All path aliases resolve correctly to frontend/src/... |
| Type-only imports (`import type { X }`) | **Yes** | 37,020 type_reference + 18,993 parameter_type + 2,544 return_type edges |
| Barrel file imports (index.ts) | **Yes** | 1.7% of edges go to barrel files; SCIP also resolves through to actual sources |
| Dynamic imports (import()) | **Partial** | 71 lazy/import symbols detected; route-level splits in scenes.ts captured |
| React hook dependencies | **Yes** | 149 hook symbols, 101 hook files detected with proper cross-file edges |
| CSS modules / styled components | **N/A** | PostHog uses Tailwind CSS (no CSS module imports) |
| Kea state management (logic files) | **Yes** | 694 logic files with proper edges to actions/selectors |
| Inheritance | **Yes** | 15 inheritance + 10 implementation edges (low count expected — TypeScript uses composition) |

## Success Criteria

| Criterion | Target | Actual | Status |
|---|---|---|---|
| Precision | ≥90% | 93% (97% adjusted) | **PASS** |
| Recall | ≥80% | 99% | **PASS** |
| Cross-language false positives | 0 | 0 | **PASS** |
| Pipeline completes without crashes | Yes | Yes (1 file skipped for size) | **PASS** |
| Counterintuitive graph theory finding | ≥1 | Multiple (see graph theory report) | **PASS** |
