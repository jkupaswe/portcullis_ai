# Phase 2: Query Layer & Route Setup

## Objective

Create TanStack Query options that wrap the mock data, and set up the `/architecture` route with Zod search param validation. This establishes the data plumbing so components can `useQuery()` and the route renders on navigation.

## Dependencies

- **Phase 1 complete**: `src/types/architecture.ts` and `src/lib/mock-data/architecture-reports.ts` must exist.

## Can Parallelize With

- Phase 3A (Header, Cards & Badges)
- Phase 3B (TanStack Tables)

## Files to Create

1. `src/lib/queries/architecture-queries.ts` — TanStack Query options
2. `src/routes/architecture.tsx` — Route file

---

## Step 1: Query Options (`src/lib/queries/architecture-queries.ts`)

Follow the pattern from `src/lib/queries/dashboard-queries.ts`:

```typescript
import { queryOptions } from "@tanstack/react-query";
import type { ArchitectureReport } from "@/types/architecture";
import { MOCK_ARCHITECTURE_REPORTS, MOCK_REPO_NAMES } from "@/lib/mock-data/architecture-reports";

const QUERY_STALE_TIME_MS = 60 * 1000;

/**
 * Query options for fetching the full architecture analysis report.
 * Currently returns mock data; will be swapped to a server function later.
 */
export function architectureReportQueryOptions(repoName: string) {
  return queryOptions({
    queryKey: ["architectureReport", repoName] as const,
    queryFn: async (): Promise<ArchitectureReport> => {
      // Mock data lookup — replace with server function call later
      const report = MOCK_ARCHITECTURE_REPORTS[repoName];
      if (!report) {
        throw new Error(`No architecture report found for repo: ${repoName}`);
      }
      return report;
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}

/**
 * Query options for fetching the list of repos with architecture reports.
 * Currently returns mock data; will be swapped to a server function later.
 */
export function architectureRepoListQueryOptions() {
  return queryOptions({
    queryKey: ["architectureRepoList"] as const,
    queryFn: async (): Promise<string[]> => {
      return MOCK_REPO_NAMES;
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}
```

Key points:
- `queryKey` includes repo name for per-repo caching
- `queryFn` is async (even for mock data) to match the real API signature
- When the real API is ready, only the `queryFn` body changes — components stay the same

---

## Step 2: Route File (`src/routes/architecture.tsx`)

Follow the pattern from `src/routes/dashboard.tsx`:

```typescript
import { createFileRoute } from "@tanstack/react-router";
import { z } from "zod";
import { ArchitectureDashboardLayout } from "@/components/architecture/architecture-dashboard-layout";

/**
 * Zod schema for validating architecture dashboard URL search parameters.
 */
const architectureSearchSchema = z.object({
  /** Repository name to display report for */
  repo: z.string().optional(),
  /** Selected rule ID to filter violations by (from clicking violation overview row) */
  selectedRule: z.string().optional().catch(undefined),
  /** File path substring filter */
  fileFilter: z.string().optional().catch(undefined),
});

export type ArchitectureSearch = z.infer<typeof architectureSearchSchema>;

export const Route = createFileRoute("/architecture")({
  component: ArchitectureDashboardPage,
  validateSearch: architectureSearchSchema,
});

function ArchitectureDashboardPage() {
  return <ArchitectureDashboardLayout />;
}
```

### Design notes:
- **No `beforeLoad` redirect** yet — the layout component will handle defaulting to the first available mock repo if `repo` is not specified. This is simpler than the existing dashboard pattern (which redirects to `/search`) because we don't have a search page for architecture repos.
- **`selectedRule` in search params** — allows drill-down state to be shareable via URL. Clicking a rule in the Violation Overview table sets this param, which the Violations Detail table reads.
- **`fileFilter` in search params** — similar to the existing dashboard's file filter pattern.

---

## Verification

### Automated
```bash
cd portcullis_ui

# Type check
npx tsc --noEmit

# Lint
npx biome check src/lib/queries/architecture-queries.ts src/routes/architecture.tsx

# Verify route generation — TanStack Router should auto-generate the route tree
# The route tree file (src/routeTree.gen.ts) should include /architecture
```

### Manual Checklist

- [ ] `architectureReportQueryOptions("offerletr/landing-age")` returns a valid `ArchitectureReport`
- [ ] `architectureReportQueryOptions("nonexistent")` throws an error
- [ ] `architectureRepoListQueryOptions()` returns `["offerletr/landing-age", "langchain-ai/langchain"]`
- [ ] Navigating to `/architecture` in the browser renders without crashing (may show empty layout if Phase 3C isn't done yet — that's expected)
- [ ] `/architecture?repo=offerletr/landing-age` correctly passes search params
- [ ] `src/routeTree.gen.ts` includes the `/architecture` route after running the dev server

---

## Execution Prompt

```
Implement Phase 2 of the architecture dashboard plan. You are creating the TanStack Query layer and route file. Do NOT create any React components beyond the minimal route page component.

READ THESE FILES FIRST for patterns:
- portcullis_ui/src/lib/queries/dashboard-queries.ts — TanStack Query options pattern to follow exactly
- portcullis_ui/src/routes/dashboard.tsx — route pattern with Zod search validation to follow
- portcullis_ui/src/types/architecture.ts — the types you'll import (created in Phase 1)
- portcullis_ui/src/lib/mock-data/architecture-reports.ts — the mock data you'll import (created in Phase 1)
- portcullis_ui/plans/architecture-dashboard/02-query-layer-and-route.md — THIS plan

CREATE these 2 files:

1. portcullis_ui/src/lib/queries/architecture-queries.ts
   - Import queryOptions from @tanstack/react-query
   - Import ArchitectureReport from @/types/architecture
   - Import MOCK_ARCHITECTURE_REPORTS, MOCK_REPO_NAMES from @/lib/mock-data/architecture-reports
   - Export architectureReportQueryOptions(repoName: string) — returns queryOptions with queryKey ["architectureReport", repoName], queryFn that looks up mock data, staleTime 60s
   - Export architectureRepoListQueryOptions() — returns queryOptions with queryKey ["architectureRepoList"], queryFn returning MOCK_REPO_NAMES
   - Follow TSDoc and code style from dashboard-queries.ts exactly

2. portcullis_ui/src/routes/architecture.tsx
   - Import createFileRoute from @tanstack/react-router
   - Import z from zod
   - Define architectureSearchSchema with: repo (optional string), selectedRule (optional string with .catch), fileFilter (optional string with .catch)
   - Export ArchitectureSearch type inferred from schema
   - createFileRoute("/architecture") with validateSearch
   - Component renders ArchitectureDashboardLayout (import from @/components/architecture/architecture-dashboard-layout)
   - NOTE: The layout component doesn't exist yet. Create a temporary placeholder: export a simple div that says "Architecture Dashboard" so the route compiles. The real layout will be created in Phase 3C.
   - Or: if you prefer, create a minimal stub file at src/components/architecture/architecture-dashboard-layout.tsx that exports a placeholder component.

VERIFY after creation:
- Run: cd portcullis_ui && npx tsc --noEmit (should pass — you may need to create a minimal stub for the layout component import)
- Run: cd portcullis_ui && npx biome check src/lib/queries/architecture-queries.ts src/routes/architecture.tsx
```
