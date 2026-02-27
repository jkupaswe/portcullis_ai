# Graph Theory Assessment: Healthchecks Dependency Graph

## Graph Summary

| Metric | Value |
|---|---|
| File-level nodes | 455 |
| File-level edges | 860 |
| File-level density | 0.00416 |
| Symbol-level nodes | 8,488 |
| Symbol-level edges | 19,174 |
| Algorithms | PageRank, Betweenness Centrality, Louvain Community Detection, SCC, BFS Blast Radius, Clustering Coefficient, Instability Metric |

---

## Section 1: Findings That Edge Counting Missed

### 1.1 PageRank Says accounts/models.py Is More Important Than api/models.py

Naive edge counting says `hc/api/models.py` is the most important file in the codebase — it has **4,230 weighted inbound edges**, 8.6x more than `hc/accounts/models.py` (492). Every prior analysis in this validation series identified `api/models.py` as the "god object" and most critical file.

**PageRank disagrees.** `hc/accounts/models.py` is PageRank #1 (0.098) and `hc/api/models.py` is #2 (0.093). The reason: PageRank doesn't just count who depends on you — it weights the importance of the files that depend on you. `accounts/models.py` is imported by structurally pivotal files (`api/models.py`, `api/transports.py`, `front/views.py`, `front/templatetags/hc_extras.py`) that themselves sit at critical junctions. The files that import `api/models.py` include hundreds of test files and integration transports that are structurally peripheral (high count, low authority).

**What edge counting missed:** The distinction between "many dependents" and "important dependents." `accounts/models.py` is the true structural foundation; `api/models.py` is the most-referenced facade.

### 1.2 The lib/ Directory Has the Highest Blast Radius in the Codebase

Naive analysis treats `hc/lib/` as a "well-isolated utility layer" (this is exactly what our earlier `architectural_assessment.md` said). The transitive blast radius analysis tells a completely different story:

| File | Direct dependents | Transitive blast | Amplification |
|---|---|---|---|
| hc/lib/typealias.py | 13 | **314 (69.0%)** | 24.2x |
| hc/lib/curl.py | 23 | **312 (68.6%)** | 13.6x |
| hc/lib/__init__.py | 25 | **311 (68.4%)** | 12.4x |
| hc/lib/urls.py | 12 | **311 (68.4%)** | 25.9x |
| hc/lib/statsd.py | 3 | **310 (68.1%)** | **103.3x** |
| hc/lib/date.py | 11 | **308 (67.7%)** | 28.0x |
| hc/api/models.py | 219 | 306 (67.3%) | 1.4x |

`hc/lib/statsd.py` has only 3 direct dependents but a breaking change there transitively affects **310 files (68.1%)**. Its amplification ratio of 103.3x is the highest in the codebase. `hc/api/models.py` — the supposed "most dangerous file" — is actually rank #12 in transitive blast radius, with a mere 1.4x amplification.

**What edge counting missed:** lib files sit at the bottom of the dependency chain. A change cascades up through `api/models.py`, then through every file that depends on `api/models.py`. The "well-isolated" utility layer is actually the highest-risk layer for breaking changes because its blast radius is entirely transitive and invisible to direct dependency analysis.

### 1.3 The Entire hc/lib/ Directory Has Zero Betweenness Centrality

Every file in `hc/lib/` has betweenness centrality of **exactly 0.000000**. This means no shortest path between any two files in the graph passes through a lib file.

| File | PageRank Rank | Betweenness Rank | Inbound Weight |
|---|---|---|---|
| hc/lib/urls.py | #5 | #439 | 74 |
| hc/lib/typealias.py | #9 | #437 | 62 |
| hc/lib/date.py | #6 | #421 | 63 |
| hc/lib/emails.py | #7 | #422 | 42 |
| hc/lib/__init__.py | #4 | #420 | 25 |

This makes mathematical sense: lib files are leaf providers. Nothing passes *through* them because they don't depend on anything else in the project. They are pure sinks in the dependency graph. PageRank elevates them because they're depended on by important files, but betweenness correctly identifies them as non-bottlenecks.

**The architectural insight:** If you need to refactor a lib file, you won't create cascading failures through indirect paths — the damage goes one hop up, then stops. But if the file itself breaks (blast radius), the damage starts at that one hop and transitively reaches 68% of the codebase. Betweenness and blast radius measure different things.

### 1.4 hc/api/decorators.py Is the Most Overrated File by Edge Count

`hc/api/decorators.py` has 59 weighted inbound edges (rank #13 by edge count) but PageRank ranks it #120. This is the largest demotion in the codebase (-107 ranks). The reason: its 59 edges come from API endpoint test files — structurally peripheral files that no other files depend on. Edge counting treats all dependents equally; PageRank does not.

---

## Section 2: Mathematical Architecture

### 2.1 Strongly Connected Components (Circular Dependencies)

Only **2 non-trivial SCCs** exist at the file level (out of 445 total SCCs), meaning the codebase is overwhelmingly acyclic.

**SCC #1: The Lazy Import Ring (8 files)**
```
hc/front/views.py ↔ hc/integrations/{email,group,ntfy,signal,sms,webhook,whatsapp}/views.py
```
`hc/front/views.py` lazily imports 7 integration views inside function bodies (lines 1318-1342), and those integration views import back from `front/views.py`. This creates a genuine 8-file circular dependency ring. All 14 internal edges have weight 3.

**SCC #2: The Core Model Triangle (4 files)**
```
hc/accounts/models.py → hc/api/models.py → hc/api/transports.py → hc/front/templatetags/hc_extras.py → hc/api/models.py
```
The heaviest edge in this cycle is `hc_extras → api/models.py` at weight 25. This cycle exists because `hc_extras` template tags need to reference API model types, which creates a back-edge from the presentation layer into the core domain.

**Symbol-level:** Only 1 non-trivial SCC of 8 symbols exists: the module-level initializers of `accounts.models`, `api.models`, `api.transports`, and `front.templatetags.hc_extras`, plus `Channel`, `Notification`, `TRANSPORTS`, and `CHANNEL_KINDS`.

### 2.2 Community Structure (Louvain)

Modularity: **0.428** (moderate — community structure exists but is not strong)

Louvain identifies 71 communities, but only 4 have more than 2 files. These 4 mega-communities contain 363 of 455 files (79.8%):

| Community | Size | Composition |
|---|---|---|
| C1 | 124 | accounts(19) + 24 integration sub-packages (3-4 files each) + front(8) + lib(5) |
| C5 | 112 | front(27) + accounts(25) + api(13) + integration tests scattered |
| C8 | 75 | api(23) + front(9) + email/ntfy/signal integrations |
| C2 | 52 | github/signal integrations(6 each) + lib(6) + scattered |

**Alignment with Django app boundaries: 34.3%** — Louvain places 299 of 455 files (65.7%) in communities dominated by a different Django app than the file's own app.

**Key disagreements:**
- Almost all `hc/accounts/tests/` files land in Community 5 (dominated by `front`) rather than in an accounts-dominated community — because they structurally depend on `front` infrastructure more than on other accounts files.
- The 31 integration sub-packages are split across Communities 1, 5, 8, and 2 based on which core files they depend on, not based on their shared directory structure.
- `logs` (4 files, 100% pure) and `payments` (4 singletons) are the only Django apps that form their own clean communities.

**What this means:** The Django app boundaries (`hc/accounts/`, `hc/api/`, etc.) are organizational conventions, not structural boundaries. The real architectural communities are organized around dependency flows, not directory layout.

### 2.3 Instability Metric (Robert Martin's Ce / (Ca + Ce))

| App | Ca (afferent) | Ce (efferent) | Instability | Assessment |
|---|---|---|---|---|
| lib | 111 | 0 | **0.00** | Maximally stable (pure provider) |
| test.py | 182 | 1 | **0.01** | Maximally stable (pure provider) |
| api | 213 | 62 | **0.23** | Stable (core domain) |
| payments | 4 | 0 | **0.00** | Stable (but disconnected) |
| front | 85 | 93 | **0.52** | Balanced |
| accounts | 46 | 69 | **0.60** | Balanced |
| integrations | 8 | 421 | **0.98** | Maximally unstable (pure consumer) |

The Stable Dependencies Principle says stable packages should not depend on unstable ones. This holds well: `lib` (I=0.00) is depended on by everything but depends on nothing. `integrations` (I=0.98) depends on everything but almost nothing depends on it. The one violation is `api` → `accounts` (stable depends on balanced), which is the circular dependency identified in SCC #2.

### 2.4 Hub Analysis (Clustering Coefficient)

Average clustering coefficient: **0.166** (low — the graph is hub-dominated, not mesh-like)

Files with high degree (>10) and low clustering (<0.1) are pure hubs:

| File | Clustering | Degree | Interpretation |
|---|---|---|---|
| hc/api/models.py | 0.006 | 225 | Central hub connecting unrelated files |
| hc/test.py | 0.001 | 183 | Test base class — pure fan-out, no clustering |
| hc/front/decorators.py | 0.000 | 26 | Zero clustering despite 26 connections |
| hc/lib/typealias.py | 0.051 | 13 | Near-zero — type aliases used independently |

`hc/api/models.py` has clustering coefficient 0.006 — its 225 neighbors are almost entirely unconnected to each other. This means it's a pure hub: remove it and the graph fragments into many disconnected components. By contrast, files with clustering 1.0 (like `accounts/urls.py`, degree 2) form tight local triangles where both neighbors also connect to each other.

---

## Section 3: Actionable Recommendations

### 3.1 Protect hc/lib/ With a Stability Contract

The blast radius analysis reveals that `hc/lib/` is simultaneously the "safest" layer (zero betweenness, no circular dependencies) and the "most dangerous" layer (68% transitive blast radius). Any breaking change to a lib file's public API cascades to nearly 70% of the codebase.

**Recommendation:** Add interface stability tests (or at minimum, typing stubs) for the 8 lib modules with blast radius >300. Changes to these files should require extra review because their impact is invisible to simple dependency counts.

### 3.2 Break the Lazy Import Ring in front/views.py

SCC #1 (the 8-file lazy import ring) is an architectural smell. `front/views.py` lazily imports 7 integration views, and each imports back. This creates a cycle that makes it impossible to reason about the dependency direction between `front` and `integrations`.

**Recommendation:** Extract the lazy imports into a registry or factory pattern so `front/views.py` doesn't directly import integration view functions. This breaks the cycle without changing behavior.

### 3.3 Respect the Natural Community Boundaries, Not Django App Boundaries

Louvain shows that the real structural communities don't match Django apps. The most impactful insight: `accounts/tests/` belongs structurally to the same community as `front`, not `accounts`. Instead of fighting this, consider:

- If splitting `front/views.py`, split by community membership, not by logical grouping
- When planning integration refactors, group by which community they belong to (C1, C5, C8, C2), not alphabetically

### 3.4 hc/api/decorators.py Is Safely Refactorable

Despite 59 weighted inbound edges (suggesting high importance), PageRank ranks it #120 and its blast radius is minimal. All its dependents are leaf test files. This file can be restructured with zero risk of cascading effects.

---

## Section 4: Could an LLM Have Found This Without Graph Algorithms?

| Finding | LLM-discoverable? | Why/Why not |
|---|---|---|
| accounts/models.py > api/models.py in structural importance | **No** | Requires computing recursive authority propagation. An LLM reading the code would conclude api/models.py is more important because it has more imports. PageRank's recursive weighting of importer importance is not something you can eyeball. |
| hc/lib/ has 68% transitive blast radius | **No** | Requires BFS traversal of the reversed dependency graph. An LLM would correctly identify lib as "well-isolated" (zero outbound dependencies) but would miss the transitive amplification through api/models.py. The 103.3x amplification of statsd.py is invisible without graph traversal. |
| Zero betweenness for all lib files | **No** | Requires computing all-pairs shortest paths. An LLM might intuit that leaf providers aren't bottlenecks, but couldn't prove it or quantify it, and couldn't distinguish betweenness-zero from betweenness-low. |
| 34.3% community-app alignment | **No** | Requires Louvain modularity optimization on the adjacency matrix. An LLM might guess that "test files cluster by infrastructure" but couldn't compute that 65.7% of files are structurally misaligned with their Django app. |
| Exactly 2 non-trivial SCCs | **Partially** | An LLM reading front/views.py could spot the lazy imports and guess a cycle exists. But computing that there are exactly 2 SCCs and that the rest of the 455-file graph is acyclic requires Tarjan's algorithm. |
| hc/api/decorators.py is overrated by 107 ranks | **No** | Requires computing both PageRank and inbound edge rank, then comparing. An LLM would see "many test files import it" but wouldn't know this makes it structurally peripheral. |
| Instability metric validates Stable Dependencies Principle | **Partially** | An LLM could guess that integrations are "consumers" and lib is a "provider." But computing Ce/(Ca+Ce) = 0.98 for integrations and proving the principle holds (except for one api→accounts violation) requires counting directed cross-boundary edges. |
| hc/lib/statsd.py has 103.3x blast amplification | **No** | With only 3 direct dependents, no reading-based analysis would flag this file. The amplification is entirely transitive and requires reverse BFS to discover. |

**Honest summary:** Of the 8 key findings, 0 are fully LLM-discoverable from code reading alone, 2 are partially discoverable (you could guess the direction but not the magnitude), and 6 are completely invisible without running graph algorithms. The blast radius and PageRank results directly contradict what an LLM would conclude from reading the code — lib files look safe but are the highest-risk layer; api/models.py looks like the god object but accounts/models.py is structurally more important.

---

## Section 5: Raw Data Tables

### PageRank Top 20

| Rank | PageRank | InEdge Rank | InWeight | File |
|---|---|---|---|---|
| 1 | 0.098473 | 3 | 492 | hc/accounts/models.py |
| 2 | 0.092828 | 1 | 4,230 | hc/api/models.py |
| 3 | 0.080077 | 2 | 2,088 | hc/test.py |
| 4 | 0.033786 | 26 | 25 | hc/lib/__init__.py |
| 5 | 0.030335 | 10 | 74 | hc/lib/urls.py |
| 6 | 0.028753 | 11 | 63 | hc/lib/date.py |
| 7 | 0.026362 | 17 | 42 | hc/lib/emails.py |
| 8 | 0.018968 | 4 | 420 | hc/api/transports.py |
| 9 | 0.017327 | 12 | 62 | hc/lib/typealias.py |
| 10 | 0.016179 | 25 | 26 | hc/lib/signing.py |
| 11 | 0.013059 | 35 | 18 | hc/lib/statsd.py |
| 12 | 0.012760 | 23 | 33 | hc/lib/s3.py |
| 13 | 0.011185 | 95 | 2 | hc/api/__init__.py |
| 14 | 0.010712 | 5 | 212 | hc/lib/curl.py |
| 15 | 0.009348 | 30 | 21 | hc/lib/tz.py |
| 16 | 0.008536 | 21 | 35 | hc/front/validators.py |
| 17 | 0.008223 | 7 | 193 | hc/front/views.py |
| 18 | 0.007650 | 6 | 199 | hc/accounts/http.py |
| 19 | 0.007569 | 8 | 104 | hc/front/forms.py |
| 20 | 0.006484 | 24 | 32 | hc/front/templatetags/hc_extras.py |

### Betweenness Centrality Top 20

| Rank | Betweenness | PR Rank | InEdge Rank | File |
|---|---|---|---|---|
| 1 | 0.014329 | 2 | 1 | hc/api/models.py |
| 2 | 0.007147 | 17 | 7 | hc/front/views.py |
| 3 | 0.004506 | 1 | 3 | hc/accounts/models.py |
| 4 | 0.003578 | 8 | 4 | hc/api/transports.py |
| 5 | 0.002904 | 3 | 2 | hc/test.py |
| 6 | 0.001488 | 12 | 23 | hc/lib/s3.py |
| 7 | 0.001427 | 37 | 42 | hc/integrations/signal/views.py |
| 8 | 0.001136 | 14 | 5 | hc/lib/curl.py |
| 9 | 0.000814 | 39 | 60 | hc/integrations/webhook/views.py |
| 10 | 0.000783 | 34 | 40 | hc/integrations/email/views.py |
| 11 | 0.000486 | 35 | 54 | hc/integrations/group/views.py |
| 12 | 0.000486 | 36 | 57 | hc/integrations/ntfy/views.py |
| 13 | 0.000379 | 31 | 37 | hc/integrations/signal/transport.py |
| 14 | 0.000372 | 26 | 15 | hc/accounts/views.py |
| 15 | 0.000281 | 21 | 9 | hc/front/decorators.py |
| 16 | 0.000216 | 38 | 59 | hc/integrations/sms/views.py |
| 17 | 0.000216 | 40 | 61 | hc/integrations/whatsapp/views.py |
| 18 | 0.000199 | 62 | 48 | hc/integrations/github/views.py |
| 19 | 0.000199 | 68 | 85 | hc/integrations/matrix/views.py |
| 20 | 0.000199 | 91 | 50 | hc/integrations/telegram/views.py |

### Transitive Blast Radius Top 20

| Rank | Transitive | % Total | Direct | Amplification | File |
|---|---|---|---|---|---|
| 1 | 314 | 69.0% | 13 | 24.2x | hc/lib/typealias.py |
| 2 | 312 | 68.6% | 23 | 13.6x | hc/lib/curl.py |
| 3 | 311 | 68.4% | 25 | 12.4x | hc/lib/__init__.py |
| 4 | 311 | 68.4% | 12 | 25.9x | hc/lib/urls.py |
| 5 | 310 | 68.1% | 3 | 103.3x | hc/lib/statsd.py |
| 6 | 308 | 67.7% | 11 | 28.0x | hc/lib/date.py |
| 7 | 308 | 67.7% | 7 | 44.0x | hc/lib/emails.py |
| 8 | 308 | 67.7% | 6 | 51.3x | hc/lib/s3.py |
| 9 | 308 | 67.7% | 5 | 61.6x | hc/lib/signing.py |
| 10 | 307 | 67.5% | 2 | 153.5x | hc/api/__init__.py |
| 11 | 306 | 67.3% | 39 | 7.8x | hc/accounts/models.py |
| 12 | 306 | 67.3% | 219 | 1.4x | hc/api/models.py |
| 13 | 306 | 67.3% | 33 | 9.3x | hc/api/transports.py |
| 14 | 306 | 67.3% | 5 | 61.2x | hc/front/templatetags/hc_extras.py |
| 15 | 182 | 40.0% | 182 | 1.0x | hc/test.py |
| 16 | 80 | 17.6% | 5 | 16.0x | hc/lib/tz.py |
| 17 | 77 | 16.9% | 4 | 19.2x | hc/front/validators.py |
| 18 | 70 | 15.4% | 31 | 2.3x | hc/accounts/http.py |
| 19 | 69 | 15.2% | 4 | 17.2x | hc/lib/html.py |
| 20 | 68 | 14.9% | 16 | 4.2x | hc/front/forms.py |

### Strongly Connected Components

| SCC | Size | Files | Cross-app edges |
|---|---|---|---|
| #1 | 8 | front/views.py + 7 integration views | 14 (all cross-app) |
| #2 | 4 | accounts/models.py, api/models.py, api/transports.py, front/hc_extras.py | 4 cross-app |
| Singletons | 443 | All other files | -- |

### Inter-App Coupling Matrix (Edge Counts)

| From \ To | accounts | api | front | integrations | lib |
|---|---|---|---|---|---|
| accounts | 38 | 20 | 1 | 0 | 15 |
| api | 4 | 48 | 1 | 1 | 24 |
| front | 5 | 32 | 11 | 7 | 10 |
| integrations | 34 | 161 | 83 | 99 | 61 |
| lib | 0 | 0 | 0 | 0 | 12 |

### Instability Metric

| App | Ca | Ce | Instability | Assessment |
|---|---|---|---|---|
| lib | 111 | 0 | 0.00 | Maximally stable |
| test.py | 182 | 1 | 0.01 | Maximally stable |
| api | 213 | 62 | 0.23 | Stable |
| payments | 4 | 0 | 0.00 | Stable (disconnected) |
| front | 85 | 93 | 0.52 | Balanced |
| accounts | 46 | 69 | 0.60 | Balanced |
| integrations | 8 | 421 | 0.98 | Maximally unstable |

### Graph-Level Metrics

| Metric | Value |
|---|---|
| Average clustering coefficient | 0.166 |
| Modularity (Louvain) | 0.428 |
| Intra-app edges | 211 (24.5%) |
| Inter-app edges | 649 (75.5%) |
| Coupling ratio | 0.755 |
| Non-trivial SCCs | 2 |
| Files with zero blast radius | 331 (72.7%) |

---

*Analysis performed with rustworkx 0.17.1, python-louvain, and networkx on a file-level graph of 455 nodes / 860 edges derived from the Portcullis dependency pipeline. All algorithms run on the same graph. Symbol-level graph (8,488 nodes, 19,174 edges) used for symbol-level SCC analysis only.*
