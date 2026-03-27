# Architecture Dashboard — Implementation Plan Overview

## Summary

Build a new "Architecture Analysis" dashboard on its own route (`/architecture`) that visualizes Portcullis engine output — health score, boundary status, violation breakdown, dependency hotspots, and a filterable violation detail table. Uses hardcoded JSON mock data (from issue #93 payloads), shadcn components, TanStack Table for all tables, and TanStack Query hooks (returning mock data now, ready for API wiring later).

**GitHub Issue:** #93

## Tech Stack (existing)

- **Framework:** TanStack Start (React 19)
- **Styling:** Tailwind CSS v4 + shadcn/ui (New York style)
- **Data Fetching:** TanStack Query v5 with `queryOptions` pattern
- **Tables:** TanStack Table v8 (`@tanstack/react-table` v8.21.2 — installed but not yet using full API)
- **Routing:** TanStack Router v1.132.0 (file-based)
- **Testing:** Vitest + Playwright
- **Linting:** Biome

## Subplans

| # | Plan | Dependencies | Can Parallelize With |
|---|------|-------------|---------------------|
| 01 | [Types & Mock Data](01-types-and-mock-data.md) | None | — |
| 02 | [Query Layer & Route](02-query-layer-and-route.md) | Phase 1 | Phase 3A, 3B |
| 03 | [Header, Cards & Badges](03-header-cards-badges.md) | Phase 1 | Phase 2, 3B |
| 04 | [TanStack Tables](04-tanstack-tables.md) | Phase 1 | Phase 2, 3A |
| 05 | [Layout Orchestrator](05-layout-orchestrator.md) | Phase 3A + 3B | — |
| 06 | [Verification & Tests](06-verification-and-tests.md) | All above | — |

## Parallelization

```
Phase 1 ──┬──> Phase 2 (queries + route) ──┐
           ├──> Phase 3A (cards + badges) ──┼──> Phase 3C (layout) ──> Phase 4 (verify)
           └──> Phase 3B (tables)  ─────────┘
```

Agents can work Phases 2, 3A, and 3B in parallel once Phase 1 is complete.

## Key Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Route path | `/architecture` | Separate from existing `/dashboard` (temporal risk view) |
| Data source | Hardcoded mock JSON | No PostHog endpoint yet; TanStack Query wraps it for seamless future swap |
| Mock repos | 2 (Offerletr healthy + Langchain-core unhealthy) | Covers both UI states from spec |
| Table library | Full TanStack Table API (`useReactTable`) | Existing code uses shadcn table HTML wrappers; this introduces proper column defs, sorting, filtering |
| Connection type mapping | Engine output → human labels + colors | Per spec section 5: INSTANTIATION → "Creates instance" (red), CALL → "Calls function" (orange), etc. |
| Trend charts | Space reserved, not built | Spec says don't build yet, don't block future placement |

## Scope Exclusions (per spec section 9)

- No network diagram
- No code editor
- No AI fix suggestions
- No team/ownership data
- No alerts or notifications
- No trend charts (reserve space only)

## New Files Created (13 total)

```
src/types/architecture.ts
src/lib/mock-data/architecture-reports.ts
src/lib/queries/architecture-queries.ts
src/routes/architecture.tsx
src/components/architecture/
├── architecture-dashboard-header.tsx
├── architecture-dashboard-layout.tsx
├── health-score-card.tsx
├── violation-count-card.tsx
├── connection-type-badge.tsx
├── boundary-summary-table.tsx
├── violation-overview-table.tsx
├── dependency-hotspots-table.tsx
└── violations-detail-table.tsx
```

## Reference Files (use as templates)

- `src/routes/dashboard.tsx` — Route + Zod search validation pattern
- `src/components/dashboard/dashboard-layout.tsx` — Layout orchestration
- `src/components/dashboard/stat-card.tsx` — StatCard component
- `src/lib/queries/dashboard-queries.ts` — `queryOptions()` pattern
- `src/types/dashboard.ts` — Type definition conventions
- `src/components/dashboard/audit-log-table.tsx` — Expandable table rows, filters, pagination
- `src/components/dashboard/risk-badge.tsx` — Colored badge with `cva`
- `src/components/ui/table.tsx` — shadcn table primitives
- `src/components/ui/badge.tsx` — shadcn badge
- `src/components/ui/card.tsx` — shadcn card

## Connection Type Severity Reference

| Engine Type | Display Label | Severity | Badge Color |
|------------|--------------|----------|-------------|
| `INSTANTIATION` | Creates instance | Highest | Red |
| `CALL` | Calls function | High | Orange |
| `ATTRIBUTE_ACCESS` | Accesses property | High | Amber |
| `PARAMETER_TYPE` | Uses as parameter type | Medium | Blue |
| `RETURN_TYPE` | Returns type | Medium | Blue |
| `TYPE_REFERENCE` / `REFERENCE` | References type | Low | Light blue |
| `IMPORTS` / `IMPORT` | Imports name | Lowest | Gray |
