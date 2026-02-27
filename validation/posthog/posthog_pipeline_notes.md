# PostHog Pipeline Performance Notes

## Indexing Performance

| Step | Time | Notes |
|---|---|---|
| pnpm install (--ignore-scripts) | 1m 45s | 3,838 packages resolved, native modules skipped |
| scip-typescript index | 3m 36s | 4,792 documents indexed |
| SCIP protobuf parse | 0.6s | 132MB binary index |
| Filter to analysis scope | ~0.2s | 3,775 docs after excluding tests/mocks/generated |
| Graph build (_build_graph_from_index) | 53.4s | 111,120 nodes, 296,044 edges |
| **Total pipeline time** | **~5m 45s** | End-to-end including dependency install |

## Comparison: PostHog TypeScript vs Healthchecks Python

| Metric | Healthchecks (Python) | PostHog (TypeScript) | Ratio |
|---|---|---|---|
| Files in scope | 457 | 3,775 | 8.3x |
| Lines of code | 38,451 | ~274,000 | 7.1x |
| SCIP indexing time | 24.2s | 216s (3m 36s) | 8.9x |
| Graph build time | 6.5s | 53.4s | 8.2x |
| Total nodes | 8,488 | 111,120 | 13.1x |
| Total edges | 19,174 | 296,044 | 15.4x |
| Nodes per file | 18.6 | 29.4 | 1.6x |
| Edges per node | 2.3 | 2.7 | 1.2x |
| File-level edges | 860 | 29,034 | 33.8x |
| File-level density | 0.00416 | 0.00204 | 0.49x |
| Precision (sampled) | 100% | 91.5% (97% adjusted) | - |
| Recall (sampled) | 100% | 96.0% | - |
| Cross-language contamination | 0 | 0 | - |
| Non-trivial SCCs | 2 | 20 | 10x |
| Largest SCC (% of codebase) | 8 files (1.8%) | 1,698 files (45.0%) | - |
| Max blast radius (% of codebase) | 69.0% | 88.5% | - |
| Orphan files | 5 (1.1%) | 42 (1.1%) | - |

## Edge Type Distribution Comparison

| Edge Type | Healthchecks (Python) | PostHog (TypeScript) |
|---|---|---|
| reference | - | 31.8% |
| import | 50.7% | 19.5% |
| attribute_access | 22.1% | 18.7% |
| call | 16.8% | 16.1% |
| parameter_type | - | 6.4% |
| type_reference | - | 5.2% |
| assignment | 6.3% | 0.9% |
| return_type | - | 0.9% |
| instantiation | 3.4% | 0.6% |
| inheritance | 0.7% | <0.1% |

**Key differences:** TypeScript produces significantly more `type_reference` and `parameter_type` edges (11.6% combined) due to TypeScript's explicit type annotations. Python's `import` edges dominate (50.7%) because Python has fewer symbol-level edge types. TypeScript's `reference` edge type (31.8%) captures general symbol references that Python distributes across other categories.

## Issues Encountered

### 1. Tree-sitter Hydration Warning (37.2%)
```
[Range Hydration] LOW HYDRATION: Only 37.2% of definitions hydrated via Tree-sitter.
Expected >90% for supported languages.
```
The pipeline's tree-sitter range hydration only achieved 37.2% on TypeScript/TSX files, compared to >90% expected. This means 62.8% of symbol definitions don't have enhanced range information (exact line/column spans). The SCIP index provides basic range data, so the graph is still built correctly, but some edge metadata may be less precise.

**Root cause:** The `CONTAINER_NODE_TYPES` mapping in the tree-sitter enrichment layer likely doesn't fully cover TypeScript/TSX AST node types (arrow functions, type aliases, interface declarations, JSX elements, etc.).

### 2. SCIP File Size Limit (1 file skipped)
`countryVectors.tsx` (1.13MB) was skipped due to the default 1MB file size limit. This is a data file containing SVG vector paths — not architecturally significant.

### 3. No Python Cross-Contamination
Despite PostHog being a monorepo with a Django backend and TypeScript frontend in the same repository, the pipeline produced **zero TypeScript → Python edges**. The bare-name symbol filter and SCIP language separation work correctly.

### 4. Generated Files Not Indexed
Two `products/*/frontend/generated/api.schemas.ts` files were excluded from the analysis scope by the `generated/` filter. This caused 2 false negatives in the api.ts validation. These are auto-generated OpenAPI schemas — excluding them is correct for architectural analysis.

### 5. Barrel File Edge Duplication
When code imports from a barrel file (`index.ts`), the pipeline sometimes creates edges to BOTH the barrel and the actual source file behind it. This inflates edge counts slightly but doesn't affect accuracy — both edges are semantically correct.

### 6. Inheritance Edge Count (15)
TypeScript produced only 15 inheritance edges vs Python's 235 in Healthchecks. This reflects TypeScript/React's composition-over-inheritance pattern: React components are functions, not classes. The few inheritance edges correspond to class-based error boundaries, abstract base classes, and similar patterns.

### 7. Node Kind Distribution
TypeScript produces a dramatically different node kind distribution:

| Kind | Count | % |
|---|---|---|
| variable | 66,873 | 60.2% |
| property | 21,876 | 19.7% |
| function | 8,235 | 7.4% |
| class | 5,159 | 4.6% |
| parameter | 4,505 | 4.1% |
| module | 3,793 | 3.4% |
| method | 679 | 0.6% |

The dominance of `variable` (60.2%) reflects TypeScript's pattern of `const Component = () => { ... }` for React components and `export const logicName = kea(...)` for Kea state. These are syntactically variable declarations, not function or class declarations.

## Scalability Assessment

The pipeline handled 3,775 files / 274K lines / 111K symbols without OOM. Graph build took 53.4s, which scales roughly linearly with file count (8.2x files → 8.2x time vs Healthchecks). The SCIP index (132MB) is large but parsed in 0.6s.

**Estimated limits:** Based on the PostHog run, the pipeline should handle codebases up to ~500K lines / ~7,000 files before memory becomes a concern (estimated 3-4GB for the graph in memory).
