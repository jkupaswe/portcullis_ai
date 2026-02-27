# PostHog Frontend Architectural Assessment

## 1. Codebase Overview

| Dimension | Value |
|---|---|
| Repository | github.com/PostHog/posthog |
| Scope analyzed | frontend/ + products/*/frontend/ TypeScript |
| Files | 3,775 |
| Lines of TypeScript | ~274,000 |
| Framework | React + Kea (state management) + TypeScript |
| UI library | Lemon UI (internal component library) |
| Architectural layers | scenes/, lib/, queries/, layout/, models/, toolbar/, products/* |

### Directory Structure and File Distribution

| Directory | Files | % | Role |
|---|---|---|---|
| scenes/ | 1,919 | 50.8% | Page-level components, route handlers |
| lib/ | 753 | 19.9% | Shared utilities, Lemon UI, custom hooks |
| products/* | 631 | 16.7% | Product-specific features (12 products) |
| layout/ | 137 | 3.6% | App shell, navigation, sidepanels |
| queries/ | 136 | 3.6% | Query schema, data fetching, visualization |
| toolbar/ | 71 | 1.9% | Embeddable toolbar |
| models/ | 10 | 0.3% | Kea models (types, actions, reducers) |

## 2. Dependency Map

### Directory-to-Directory Edge Counts (Top Flows)

| From → To | Edges | Interpretation |
|---|---|---|
| scenes → lib | 50,791 | Scenes consume lib utilities heavily |
| scenes → scenes | 39,329 | High internal coupling within scenes |
| scenes → queries | 18,352 | Scenes use query infrastructure |
| lib → lib | 19,003 | Lib internal reuse |
| products/* → lib | ~16,000 | Products depend on shared lib |
| products/* → scenes | ~3,000 | Products extend core scenes |
| lib → scenes | 1,704 | **Reverse dependency** — lib depends on scenes |
| lib → queries | 2,505 | Lib utilities need query types |

### Hub Files (Most Depended On)

| Rank | Inbound Edges | File | Role |
|---|---|---|---|
| 1 | 47,057 | types.ts | Core type definitions |
| 2 | 27,530 | queries/schema/schema-general.ts | Query schema types |
| 3 | 14,484 | lib/lemon-ui/LemonButton/LemonButton.tsx | Primary button component |
| 4 | 4,267 | scenes/urls.ts | Route URL constants |
| 5 | 3,981 | lib/lemon-ui/LemonInput/LemonInput.tsx | Input component |
| 6 | 3,545 | scenes/sceneTypes.ts | Scene type definitions |
| 7 | 3,454 | lib/api.ts | API client |
| 8 | 3,223 | lib/components/TaxonomicFilter/types.ts | Filter type definitions |

### Fan-Out Files (Most Dependencies)

| Rank | Outbound Edges | File | Role |
|---|---|---|---|
| 1 | 2,371 | scenes/web-analytics/webAnalyticsLogic.tsx | Web analytics state |
| 2 | 2,342 | lib/api.ts | API client (also high inbound) |
| 3 | 1,467 | scenes/web-analytics/tiles/WebAnalyticsTile.tsx | Analytics tile |
| 4 | 1,282 | lib/components/PropertyFilters/utils.ts | Property filter utils |
| 5 | 1,167 | scenes/scenes.ts | Route definitions |

## 3. Architectural Strengths

### Clean Instability Gradient

The codebase follows the Stable Dependencies Principle. Measured by Robert Martin's instability metric:

```
lib (I=0.09) → queries (I=0.37) → layout (I=0.58) → scenes (I=0.89) → products/* (I=0.95-1.00)
```

Each layer depends only on layers more stable than itself. This is textbook-correct layered architecture.

### Low Barrel File Masking

Only 1.7% of symbol-level edges target barrel files. PostHog's barrel files (`index.ts`) are used sparingly and don't mask the true dependency structure. This means the dependency graph accurately reflects real component-to-component dependencies.

### Product Isolation

The 12 `products/*` directories are maximally unstable (I=0.95-1.00) — they depend on everything but almost nothing depends on them. This is correct: product features should be leaf consumers. If a product is removed, the blast radius is zero.

### Kea State Management

694 Kea logic files with proper cross-file edges to actions and selectors. The pipeline correctly captures the Kea pattern where logic files define state and components consume it.

## 4. Architectural Risks

### CRITICAL: 1,698-File Strongly Connected Component

**45.0% of the codebase (1,698 files) forms a single circular dependency cluster.** Any file in this cluster can transitively reach any other file through mutual imports. This is the largest architectural risk.

Breakdown:
- 85% of `queries/` files are in the cycle
- 90% of `models/` files are in the cycle
- 55% of `lib/` files are in the cycle
- 46% of `scenes/` files are in the cycle
- 12 product directories partially pulled in

**Impact:** Circular dependencies make it impossible to extract any module from the cluster independently. They defeat tree-shaking, complicate testing (mocking requires breaking cycles), and create unpredictable initialization order. The SCC means that changing any file in the cluster could, in theory, require retesting all 1,698 files.

**Root cause investigation:** The cycle is likely driven by:
1. `types.ts` and `schema-general.ts` import from `lib/` and `scenes/` while being imported by everything
2. `lib/api.ts` imports query schema types while query infrastructure imports api utilities
3. Kea logic files importing from each other across scene boundaries

### HIGH: lib/ Has 88% Transitive Blast Radius

The `lib/` directory appears to be a safe, stable foundation (instability I=0.09, zero betweenness for hooks). But transitive blast radius analysis reveals that **the top 20 highest-risk files are all in lib/** — each affecting 87-88% of the codebase.

`lib/hooks/useScrollable.ts` has exactly 1 direct dependent but a breaking change transitively affects 3,317 files (87.9%). `lib/hooks/useOutsideClickHandler.ts` with 3 direct dependents has 1,104x blast amplification.

This is the same pattern found in Healthchecks' `hc/lib/` directory, but more extreme due to the 1,698-file SCC: once a change enters the SCC through any lib file, it reaches the entire cluster.

### HIGH: Hidden Bottlenecks in Session Recordings

The session recordings player forms a deep dependency chain that appears as hidden bottlenecks in betweenness centrality:

- `SessionRecordingPlayer.tsx` (betweenness #8, PageRank #447)
- `PlayerSidebar.tsx` (betweenness #10, PageRank #980)
- `PlayerSidebarTab.tsx` (betweenness #11, PageRank #2173)

These files have low structural importance (low PageRank) but sit on critical paths between many other files. A breaking change to these files would disrupt shortest paths across 5-6% of the graph.

### MEDIUM: `types.ts` Concentrates 21.7% of All Shortest Paths

`types.ts` has betweenness centrality 0.217 — meaning 21.7% of all shortest paths between any two files pass through this single file. This makes it the single biggest bottleneck in the codebase. Compare to Healthchecks where `api/models.py` had betweenness 0.014 — PostHog's `types.ts` is 15x more dominant.

### MEDIUM: `scenes/ → lib` Reverse Dependency (1,704 edges)

`lib/` should be a pure provider (instability 0.09), but 1,704 edges flow from `lib/` to `scenes/`. This means lib files import from scene files — a layer violation. Some of these may be type imports (acceptable), but others create cycles.

## 5. Graph Theory Insights

### What Contradicts Intuition

1. **`LemonButton` is NOT the most important UI component.** It has the most inbound edges among components (14,484), but PageRank ranks `@posthog/lemon-ui/src/index.ts` (the barrel) higher at #3 and `LemonButton` only #5. The barrel file's structural position amplifies its authority beyond any individual component.

2. **The query layer is more structurally enmeshed than it appears.** `queries/` directory has 85% of its files in the SCC — the highest rate of any directory. Despite appearing to be a clean data layer, it's deeply entangled with scenes and lib.

3. **Product directories are architecturally clean but structurally coupled.** All products have instability ≥0.95 (correct), but 14 of the product directories have files pulled into the main SCC. Even with clean directory boundaries, circular dependencies in the core pull products into the cycle.

4. **Custom hooks are the highest-blast-radius code.** `lib/hooks/` files average 1,104x blast amplification. A single breaking change to `useScrollable.ts` (1 dependent) affects 3,317 files. These hooks are the structural equivalent of Healthchecks' `lib/statsd.py` — invisible risk.

## 6. Top 3 Recommendations

### 1. Break the 1,698-File SCC by Extracting a Types Layer

Create a `types/` or `shared/types/` directory that contains the most-imported type definitions (`types.ts`, `schema-general.ts`, `sceneTypes.ts`). This layer should have **zero imports from `lib/`, `scenes/`, or `queries/`**. Currently `types.ts` imports from 27 files including lib utilities — each of those imports creates a back-edge that helps form the SCC.

**Metric target:** Reduce the largest SCC from 1,698 files to <500. This is achievable by breaking 5-10 key back-edges from type files to implementation files.

### 2. Enforce lib/ → scenes/ Dependency Direction

The 1,704 edges from `lib/` → `scenes/` are layer violations. Audit these and move shared logic that both lib and scenes need into a common layer. An ESLint `import/no-restricted-paths` rule can prevent new violations.

**Metric target:** Reduce lib → scenes edges from 1,704 to <100 (type-only imports acceptable).

### 3. Protect lib/hooks/ with Interface Contracts

The 8 custom hooks with >3,000 transitive blast radius should have explicit type contracts and regression tests. A breaking change to `useScrollable.ts`'s return type would cascade to 87.9% of the codebase. These hooks are the most dangerous files to modify — more dangerous than `types.ts` by blast amplification ratio.

**Metric target:** 100% type test coverage for hooks with blast radius >3,000 (approximately 15 files).
