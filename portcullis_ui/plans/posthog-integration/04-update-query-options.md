# Subplan 04: Update Query Options

## Objective

Update the TanStack Query options in `dashboard-queries.ts` to call the server functions instead of using mock data. Maintain backward compatibility with the test data injection mechanism for Playwright tests.

## Prerequisites

- [03-server-functions.md](03-server-functions.md) completed

## Files to Modify

| File | Change |
|------|--------|
| `src/lib/queries/dashboard-queries.ts` | Replace mock queryFn with server function calls |

## Files to Keep (Reference)

| File | Note |
|------|------|
| `src/data/mock-events.ts` | Keep for reference and potential fallback |

## Design Decision: Test Data Injection

The current code checks `window.__PORTCULLIS_TEST_EVENTS__` for Playwright test injection. With server functions, we have two paths:

1. **Production/Dev**: Call server functions → PostHog API
2. **Playwright Tests**: Intercept server function RPC endpoints → Return mock data

We'll keep the existing `queryOptions` pattern but replace the `queryFn` implementations to call server functions. For tests, Playwright will intercept the network requests.

## Implementation Steps

### Step 1: Update dashboard-queries.ts

Replace the current mock implementation with server function calls:

```typescript
/**
 * Dashboard query options using TanStack Query.
 *
 * These query options fetch data from PostHog via server functions.
 * Each query uses the same filter-based queryKey pattern for automatic
 * cache invalidation when filters change.
 *
 * For E2E tests, Playwright intercepts the server function RPC endpoints
 * and returns mock data.
 */

import { queryOptions } from "@tanstack/react-query";

import {
  getAuditLogEvents,
  getDashboardStats,
  getRiskDistribution,
  getFileHotspots,
  getRecentOverrides,
} from "@/lib/posthog/events.functions";
import {
  AUDIT_LOG_PAGE_SIZE,
  RECENT_OVERRIDES_LIMIT,
  HOTSPOTS_LIMIT,
} from "@/lib/constants/dashboard";
import type {
  DashboardFilters,
  DashboardStats,
  FileHotspot,
  RiskDistribution,
  RiskEvent,
} from "@/types/dashboard";

/** Cache duration for query results in milliseconds (1 minute) */
const QUERY_STALE_TIME_MS = 60 * 1000;

/**
 * Query options for fetching paginated audit log events.
 *
 * @param filters - The current filter state from URL params
 * @returns TanStack Query options object
 */
export function auditLogQueryOptions(filters: DashboardFilters) {
  const offset = (filters.page - 1) * AUDIT_LOG_PAGE_SIZE;

  return queryOptions({
    queryKey: ["auditLog", filters] as const,
    queryFn: async (): Promise<{ events: RiskEvent[]; totalCount: number }> => {
      return getAuditLogEvents({
        data: {
          filters,
          limit: AUDIT_LOG_PAGE_SIZE,
          offset,
        },
      });
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}

/**
 * Query options for fetching dashboard summary statistics.
 *
 * @param filters - The current filter state (page is ignored)
 * @returns TanStack Query options object
 */
export function dashboardStatsQueryOptions(
  filters: Omit<DashboardFilters, "page">
) {
  return queryOptions({
    queryKey: ["dashboardStats", filters] as const,
    queryFn: async (): Promise<DashboardStats> => {
      return getDashboardStats({
        data: { filters },
      });
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}

/**
 * Query options for fetching risk distribution data.
 *
 * @param filters - The current filter state (page is ignored)
 * @returns TanStack Query options object
 */
export function riskDistributionQueryOptions(
  filters: Omit<DashboardFilters, "page">
) {
  return queryOptions({
    queryKey: ["riskDistribution", filters] as const,
    queryFn: async (): Promise<RiskDistribution> => {
      return getRiskDistribution({
        data: { filters },
      });
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}

/**
 * Query options for fetching file hotspot rankings.
 *
 * @param filters - The current filter state (page is ignored)
 * @returns TanStack Query options object
 */
export function hotspotsQueryOptions(filters: Omit<DashboardFilters, "page">) {
  return queryOptions({
    queryKey: ["hotspots", filters] as const,
    queryFn: async (): Promise<FileHotspot[]> => {
      return getFileHotspots({
        data: {
          filters,
          limit: HOTSPOTS_LIMIT,
        },
      });
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}

/**
 * Query options for fetching recent override events.
 *
 * @param filters - The current filter state (page is ignored)
 * @returns TanStack Query options object
 */
export function recentOverridesQueryOptions(
  filters: Omit<DashboardFilters, "page">
) {
  return queryOptions({
    queryKey: ["recentOverrides", filters] as const,
    queryFn: async (): Promise<RiskEvent[]> => {
      return getRecentOverrides({
        data: {
          filters,
          limit: RECENT_OVERRIDES_LIMIT,
        },
      });
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}
```

### Step 2: Add Missing Constants

Check if these constants exist in `src/lib/constants/dashboard.ts`. Add if missing:

```typescript
/** Maximum number of hotspot files to display */
export const HOTSPOTS_LIMIT = 10;

/** Maximum number of recent overrides to display */
export const RECENT_OVERRIDES_LIMIT = 5;
```

### Step 3: Remove Unused Mock Code

The following can be removed from `dashboard-queries.ts`:

- `getDataSource()` function
- `filterEvents()` function
- `getTimeRangeMs()` function
- `window.__PORTCULLIS_TEST_EVENTS__` declaration
- `MOCK_NETWORK_DELAY_MS` constant
- Import of `MOCK_EVENTS` from `@/data/mock-events`

Keep `src/data/mock-events.ts` file — it may be useful for local development fallback.

## Agent Prompt

```
Update the dashboard query options to use PostHog server functions:

1. Modify `src/lib/queries/dashboard-queries.ts`:
   - Remove the mock data implementation (getDataSource, filterEvents, getTimeRangeMs)
   - Remove the window.__PORTCULLIS_TEST_EVENTS__ declaration
   - Remove the MOCK_EVENTS import
   - Import the server functions from @/lib/posthog/events.functions
   - Update each queryOptions function to call the corresponding server function:
     - auditLogQueryOptions → getAuditLogEvents
     - dashboardStatsQueryOptions → getDashboardStats
     - riskDistributionQueryOptions → getRiskDistribution
     - hotspotsQueryOptions → getFileHotspots
     - recentOverridesQueryOptions → getRecentOverrides
   - For auditLogQueryOptions, calculate offset from page number

2. Check `src/lib/constants/dashboard.ts` and add if missing:
   - HOTSPOTS_LIMIT = 10
   - RECENT_OVERRIDES_LIMIT = 5

3. Keep the queryKey patterns exactly the same (["auditLog", filters], etc.)
   so caching behavior is preserved.

4. Keep staleTime at 60 seconds (QUERY_STALE_TIME_MS = 60 * 1000)

Do NOT delete `src/data/mock-events.ts` — keep it for potential fallback use.
```

## Validation Steps

### 1. TypeScript Compilation

```bash
pnpm exec tsc --noEmit
```

Expected: No type errors.

### 2. Import Resolution Check

```bash
# Verify the import path resolves correctly
node -e "
  import('@/lib/queries/dashboard-queries.ts')
    .then(() => console.log('Import successful'))
    .catch(e => console.error('Import failed:', e.message))
"
```

### 3. Dev Server Startup

```bash
pnpm dev
```

Expected: Server starts without errors.

### 4. Dashboard Loads (Manual Check)

1. Open http://localhost:3000
2. Check browser DevTools Network tab
3. Look for requests to the server function endpoints (POST requests)
4. Verify no 500 errors (if PostHog credentials are configured)
5. If no credentials, expect error states in UI (this is OK for now)

### 5. Biome Lint Check

```bash
pnpm exec biome check src/lib/queries/
```

Expected: No lint errors.

### 6. Query Key Consistency Check

Verify query keys haven't changed by searching codebase:

```bash
grep -r "queryKey:" src/lib/queries/dashboard-queries.ts
```

Expected: Same keys as before (auditLog, dashboardStats, riskDistribution, hotspots, recentOverrides).

## Commit Message

```
feat(posthog): update query options to use server functions

- Replace mock data queryFn with server function calls
- Remove mock data filtering and delay simulation
- Add HOTSPOTS_LIMIT and RECENT_OVERRIDES_LIMIT constants
- Calculate pagination offset from page number

Query keys and stale times remain unchanged to preserve
caching behavior. Playwright tests will use route interception.
```

## Notes

### Why Not Keep the Mock Data Path?

The original approach had `window.__PORTCULLIS_TEST_EVENTS__` for tests. With server functions, this approach has issues:

1. Server functions run on the server, so `window` doesn't exist
2. The test data injection would need to happen server-side

Instead, we'll use Playwright's route interception (subplan 08), which:

1. Intercepts the RPC requests to server functions
2. Returns mock responses directly
3. Tests the full client → server → response flow
4. Is more realistic and catches integration bugs

### Fallback to Mock Data?

If needed in the future, we could add a flag like `USE_MOCK_DATA=true` that makes the query options use mock data instead of server functions. This is out of scope for this integration but could be added later.

## Next Steps

After validation and commit, proceed to [05-suspense-integration.md](05-suspense-integration.md) to add Suspense boundaries for loading states.
