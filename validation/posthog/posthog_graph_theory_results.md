# PostHog Graph Theory Analysis

## Graph Summary

| Metric | Value |
|---|---|
| File-level nodes | 3,775 |
| File-level edges | 29,034 |
| File-level density | 0.002038 |
| Symbol-level nodes | 111,120 |
| Symbol-level edges | 296,044 |
| Average clustering coefficient | 0.294 |
| Modularity (Louvain) | 0.358 |
| Intra-directory edges | 10,598 (36.5%) |
| Inter-directory edges | 18,436 (63.5%) |

---

## 1. PageRank — Structural Importance

### Top 20 by PageRank

| Rank | PageRank | InEdge Rank | InWeight | File |
|---|---|---|---|---|
| 1 | 0.079321 | 1 | 47,057 | frontend/src/types.ts |
| 2 | 0.037085 | 2 | 27,530 | frontend/src/queries/schema/schema-general.ts |
| 3 | 0.024299 | 22 | 1,495 | frontend/@posthog/lemon-ui/src/index.ts |
| 4 | 0.017923 | 9 | 3,179 | frontend/src/lib/utils.tsx |
| 5 | 0.016483 | 3 | 14,484 | frontend/src/lib/lemon-ui/LemonButton/LemonButton.tsx |
| 6 | 0.014776 | 7 | 3,454 | frontend/src/lib/api.ts |
| 7 | 0.013185 | 8 | 3,223 | frontend/src/lib/components/TaxonomicFilter/types.ts |
| 8 | 0.012473 | 14 | 1,961 | frontend/src/lib/constants.tsx |
| 9 | 0.011317 | 54 | 561 | frontend/src/lib/dayjs.ts |
| 10 | 0.011299 | 41 | 707 | frontend/src/lib/utils/css-classes.ts |
| 11 | 0.009216 | 95 | 263 | frontend/src/lib/colors.ts |
| 12 | 0.009208 | 88 | 273 | frontend/src/lib/lemon-ui/LemonButton/index.ts |
| 13 | 0.008528 | 15 | 1,955 | frontend/src/lib/lemon-ui/Tooltip/Tooltip.tsx |
| 14 | 0.008493 | 4 | 4,267 | frontend/src/scenes/urls.ts |
| 15 | 0.007724 | 202 | 124 | frontend/src/lib/utils/getAppContext.ts |
| 16 | 0.007423 | 12 | 1,995 | frontend/src/lib/lemon-ui/Link/Link.tsx |
| 17 | 0.007210 | 112 | 223 | frontend/src/queries/schema/type-utils.ts |
| 18 | 0.006673 | 46 | 633 | frontend/src/lib/lemon-ui/Popover/Popover.tsx |
| 19 | 0.006654 | 11 | 2,284 | frontend/src/lib/lemon-ui/LemonTag/LemonTag.tsx |
| 20 | 0.006521 | 740 | 23 | frontend/src/scenes/web-analytics/tabs/marketing-analytics/utils.ts |

### Key Finding: PageRank Elevates Deep Utility Files

`lib/dayjs.ts` (InEdge rank #54, only 561 inbound weight) jumps to PageRank #9 because it's imported by structurally pivotal files like `utils.tsx`, `api.ts`, and `constants.tsx`. `lib/colors.ts` (InEdge rank #95) reaches PageRank #11 for the same reason.

The most extreme elevation: `scenes/web-analytics/tabs/marketing-analytics/utils.ts` has only 23 inbound edges (rank #740) but reaches PageRank #20 — a +720 rank elevation. It's imported by files that sit in the middle of the web-analytics dependency chain.

### Key Finding: PageRank Demotes UI Components

`LemonField.tsx` has 1,975 inbound edges (rank #13) but PageRank only #101 — a demotion of 88 ranks. `LemonCheckbox`, `LemonSwitch`, `LemonModal` all suffer similar demotions. The reason: their importers are leaf scene files that no one else depends on. High fan-in from structurally peripheral consumers doesn't translate to structural importance.

---

## 2. Betweenness Centrality — Bottleneck Detection

### Top 20 by Betweenness

| Rank | Betweenness | PR Rank | InEdge Rank | File |
|---|---|---|---|---|
| 1 | 0.217272 | 1 | 1 | frontend/src/types.ts |
| 2 | 0.127627 | 50 | 48 | frontend/src/queries/types.ts |
| 3 | 0.118428 | 14 | 4 | frontend/src/scenes/urls.ts |
| 4 | 0.094626 | 329 | 318 | frontend/src/queries/nodes/InsightViz/InsightViz.tsx |
| 5 | 0.091589 | 191 | 273 | frontend/src/queries/nodes/DataTable/DataTable.tsx |
| 6 | 0.078113 | 610 | 231 | frontend/src/scenes/max/Thread.tsx |
| 7 | 0.078080 | 6 | 7 | frontend/src/lib/api.ts |
| 8 | 0.067046 | 447 | 330 | frontend/src/scenes/session-recordings/player/SessionRecordingPlayer.tsx |
| 9 | 0.064938 | 3005 | 2121 | frontend/src/scenes/max/messages/NotebookArtifactAnswer.tsx |
| 10 | 0.058114 | 980 | 2690 | frontend/src/scenes/session-recordings/player/PlayerSidebar.tsx |

### Hidden Bottlenecks

Files that have HIGH betweenness but LOW PageRank — they're invisible bridges that many paths flow through:

| BC Rank | PR Rank | Delta | File |
|---|---|---|---|
| 9 | 3005 | +2996 | scenes/max/messages/NotebookArtifactAnswer.tsx |
| 19 | 2566 | +2547 | lib/components/SettingsSnapshot.tsx |
| 11 | 2173 | +2162 | scenes/session-recordings/player/sidebar/PlayerSidebarTab.tsx |
| 15 | 1969 | +1954 | scenes/session-recordings/player/sidebar/PlayerSidebarOverviewGrid.tsx |
| 14 | 1797 | +1783 | scenes/session-recordings/player/sidebar/PlayerSidebarOverviewTab.tsx |
| 6 | 610 | +604 | scenes/max/Thread.tsx |
| 8 | 447 | +439 | scenes/session-recordings/player/SessionRecordingPlayer.tsx |

`NotebookArtifactAnswer.tsx` (PageRank #3005 out of 3,775!) has betweenness rank #9. It's one of the least important files by structural authority but one of the most critical bottlenecks. 21.7% of all shortest paths pass through `types.ts`.

---

## 3. Community Detection (Louvain)

Modularity: **0.358** (moderate)

### Largest Communities

| Community | Size | Composition |
|---|---|---|
| C14 | 668 | scenes(352), lib(108), queries(93), products/revenue_analytics(26) |
| C1 | 660 | scenes(394), lib(140), products/error_tracking(20), products/workflows(17) |
| C31 | 390 | scenes(221), lib(61), products/llm_analytics(20), products/endpoints(15) |
| C19 | 335 | lib(118), scenes(105), layout(97) |
| C15 | 250 | scenes(134), lib(71), products/llm_analytics(19) |
| C22 | 226 | scenes(139), lib(35), products/tasks(15) |
| C24 | 216 | scenes(143), products/logs(38), lib(28) |
| C13 | 214 | scenes(127), lib(36), products/conversations(30) |

**Directory-community alignment: 57.2%** — 1,617 of 3,775 files are placed in communities dominated by a different directory than their own.

Every community mixes `scenes/` and `lib/` files because scene components pull in lib utilities constantly. Only `toolbar` (Community C25) has moderate purity at 59%. The `products/` directories are scattered across multiple communities based on which core features they extend.

---

## 4. Strongly Connected Components (Circular Dependencies)

| SCC # | Size | % of Codebase | Directories |
|---|---|---|---|
| **1** | **1,698** | **45.0%** | scenes(888), lib(416), queries(116), layout(68), 15 more |
| 2 | 5 | 0.1% | scenes/experiments/charts/funnel/ |
| 3 | 4 | 0.1% | layout, lib/components/Account, scenes/authentication |
| 4 | 4 | 0.1% | scenes/notebooks/Nodes |
| 5 | 3 | 0.1% | scenes/surveys |
| 6-20 | 2 each | <0.1% | Various |

### The Giant Circular Dependency Hairball

**1,698 files (45.0% of the codebase) form a single strongly connected component.** This means any file in this cluster can transitively reach any other file through a chain of mutual imports.

Breakdown of which directories are in the SCC:
- `scenes/`: 888 of 1,919 files (46%)
- `lib/`: 416 of 753 files (55%)
- `queries/`: 116 of 136 files (85%)
- `layout/`: 68 of 137 files (50%)
- `models/`: 9 of 10 files (90%)
- 12 product directories partially pulled in

`queries/` is the most enmeshed: 85% of its files are in the SCC. `models/` at 90% (9 of 10) is the structural core of the cycle.

The remaining 2,077 files (55%) are outside the SCC — mostly leaf components, product-specific files, and test utilities.

---

## 5. Blast Radius — Change Impact

### Top 20 by Transitive Blast Radius

| Rank | Transitive | % Total | Direct | Amplification | File |
|---|---|---|---|---|---|
| 1 | 3,339 | 88.5% | 171 | 19.5x | lib/utils/css-classes.ts |
| 2 | 3,319 | 87.9% | 274 | 12.1x | lib/dayjs.ts |
| 3 | 3,319 | 87.9% | 25 | **132.8x** | lib/hooks/useResizeObserver.ts |
| 4 | 3,317 | 87.9% | 1 | **3317.0x** | lib/hooks/useScrollable.ts |
| 5 | 3,316 | 87.8% | 31 | 107.0x | custom.d.ts |
| 6 | 3,316 | 87.8% | 34 | 97.5x | lib/components/ScrollableShadows/ScrollableShadows.tsx |
| 7 | 3,316 | 87.8% | 74 | 44.8x | lib/hooks/useOnMountEffect.ts |
| 8 | 3,316 | 87.8% | 20 | **165.8x** | lib/hooks/usePageVisibility.ts |
| 9 | 3,315 | 87.8% | 6 | 552.5x | lib/hooks/useEventListener.ts |
| 10 | 3,315 | 87.8% | 11 | 301.4x | scenes/debug/signals/types.ts |
| 11 | 3,314 | 87.8% | 9 | 368.2x | lib/components/Resizer/resizerLogic.ts |
| 12 | 3,314 | 87.8% | 59 | 56.2x | lib/components/hedgehogs.tsx |
| 13 | 3,314 | 87.8% | 228 | 14.5x | lib/lemon-ui/Spinner/Spinner.tsx |
| 14 | 3,313 | 87.8% | 1,482 | 2.2x | @posthog/lemon-ui/src/index.ts |
| 15 | 3,313 | 87.8% | 7 | **473.3x** | lib/hooks/useFloatingContainerContext.ts |

### Key Finding: `useScrollable.ts` Has 3,317x Blast Amplification

`lib/hooks/useScrollable.ts` has exactly **1 direct dependent** but a transitive blast radius of **3,317 files (87.9%)**. This is because it's imported by `ScrollableShadows.tsx`, which is imported by the Lemon UI component library barrel, which feeds the massive SCC.

### Blast Amplification Extremes

| Direct | Transitive | Amplification | File |
|---|---|---|---|
| 1 | 3,317 | 3317.0x | lib/hooks/useScrollable.ts |
| 3 | 3,313 | 1104.3x | lib/hooks/useOutsideClickHandler.ts |
| 5 | 3,313 | 662.6x | lib/lemon-ui/LemonTable/LemonTableLoader.tsx |
| 6 | 3,315 | 552.5x | lib/hooks/useEventListener.ts |
| 7 | 3,313 | 473.3x | lib/hooks/useFloatingContainerContext.ts |
| 9 | 3,314 | 368.2x | lib/components/Resizer/resizerLogic.ts |
| 11 | 3,315 | 301.4x | scenes/debug/signals/types.ts |

The lib/hooks/ directory is the hidden high-risk layer: tiny utility hooks with 1-11 direct dependents but 87-88% transitive blast radius.

### Files with Zero Blast Radius

293 of 3,775 files (7.8%) have zero transitive blast radius — they are pure leaf consumers that nothing depends on.

---

## 6. Instability Metric (Robert Martin)

| Directory | Ca (in) | Ce (out) | Instability | Files | Assessment |
|---|---|---|---|---|---|
| frontend (barrel) | 1,482 | 1 | **0.00** | 19 | Maximally stable |
| lib | 11,583 | 1,112 | **0.09** | 753 | Stable (foundation) |
| models | 225 | 75 | **0.25** | 10 | Stable |
| queries | 1,289 | 749 | **0.37** | 136 | Balanced |
| layout | 616 | 838 | **0.58** | 137 | Balanced |
| scenes | 1,346 | 11,233 | **0.89** | 1,919 | Unstable |
| products/llm_analytics | 14 | 953 | **0.99** | 159 | Maximally unstable |
| products/logs | 1 | 283 | **1.00** | 73 | Maximally unstable |
| products/conversations | 4 | 209 | **0.98** | 40 | Maximally unstable |
| toolbar | 8 | 272 | **0.97** | 71 | Unstable |

The dependency gradient is clean: `lib` (I=0.09) → `queries` (I=0.37) → `layout` (I=0.58) → `scenes` (I=0.89) → `products/*` (I=0.95-1.00). This follows the Stable Dependencies Principle — unstable packages depend on stable ones.

---

## Could an LLM Have Found This Without Graph Algorithms?

| Finding | LLM-discoverable? |
|---|---|
| 1,698-file SCC (45% of codebase) | **No** — requires Tarjan's algorithm. An LLM would spot individual circular imports but couldn't compute that 45% of files form one connected cycle. |
| `useScrollable.ts` has 3,317x blast amplification | **No** — with 1 direct dependent, no reading-based analysis would flag this file. The amplification is entirely transitive. |
| `NotebookArtifactAnswer.tsx` is betweenness #9 but PageRank #3005 | **No** — requires all-pairs shortest path computation. An LLM reading this file would see nothing remarkable. |
| 57.2% directory-community alignment | **No** — requires Louvain modularity optimization. An LLM might guess scenes/lib are intertwined but couldn't compute the exact misalignment. |
| `LemonField.tsx` is demoted 88 ranks by PageRank despite 1,975 inbound edges | **No** — requires recursive authority propagation that weights importer importance. |
| lib/hooks/ is the highest-risk directory for breaking changes | **No** — these hooks have 1-11 direct dependents each. Their risk is entirely transitive and invisible without reverse BFS. |
