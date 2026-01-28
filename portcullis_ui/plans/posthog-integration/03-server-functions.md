# Subplan 03: Server Functions

## Objective

Create TanStack Start server functions that securely call PostHog's Query API. These functions run on the server, keeping API keys private, and can be called from client components via RPC.

## Prerequisites

- [01-environment-config.md](01-environment-config.md) completed
- [02-posthog-types-transform.md](02-posthog-types-transform.md) completed

## Files to Create

| File | Purpose |
|------|---------|
| `src/lib/posthog/client.ts` | PostHog API client with fetch wrapper |
| `src/lib/posthog/events.functions.ts` | Server functions for all dashboard queries |

## TanStack Start Server Function Pattern

Server functions in TanStack Start v1.132.0 follow this pattern:

```typescript
import { createServerFn } from "@tanstack/react-start";
import { z } from "zod";

export const myServerFn = createServerFn({ method: "GET" })
  .validator(z.object({ id: z.string() }))
  .handler(async ({ data }) => {
    // This code runs on the server
    const result = await fetchFromExternalAPI(data.id);
    return result;
  });

// Called from client:
const result = await myServerFn({ data: { id: "123" } });
```

## Implementation Steps

### Step 1: Create PostHog API Client

Create `src/lib/posthog/client.ts`:

```typescript
/**
 * PostHog API client for making authenticated requests.
 *
 * This module provides a thin wrapper around fetch for calling
 * PostHog's Query API. It handles authentication and error handling.
 *
 * IMPORTANT: This is server-only code. Never import in client components.
 */

import {
  getPostHogApiKey,
  getPostHogQueryUrl,
} from "./config";
import type { PostHogQueryRequest, PostHogQueryResponse } from "./types";

/**
 * Error thrown when PostHog API returns an error response.
 */
export class PostHogApiError extends Error {
  constructor(
    message: string,
    public readonly statusCode: number,
    public readonly response?: unknown
  ) {
    super(message);
    this.name = "PostHogApiError";
  }
}

/**
 * Executes a HogQL query against the PostHog Query API.
 *
 * @param query - The HogQL query string to execute
 * @param name - Optional name for the query (helps with debugging in PostHog)
 * @returns The query response with results
 * @throws PostHogApiError if the API returns an error
 */
export async function executePostHogQuery<T extends unknown[] = unknown[]>(
  query: string,
  name?: string
): Promise<PostHogQueryResponse<T>> {
  const url = getPostHogQueryUrl();
  const apiKey = getPostHogApiKey();

  const requestBody: PostHogQueryRequest = {
    query: {
      kind: "HogQLQuery",
      query: query.trim(),
    },
    ...(name && { name }),
  };

  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${apiKey}`,
    },
    body: JSON.stringify(requestBody),
  });

  if (!response.ok) {
    const errorBody = await response.text().catch(() => "Unknown error");
    throw new PostHogApiError(
      `PostHog API error: ${response.status} ${response.statusText}`,
      response.status,
      errorBody
    );
  }

  const data = await response.json();
  return data as PostHogQueryResponse<T>;
}
```

### Step 2: Create Server Functions

Create `src/lib/posthog/events.functions.ts`:

```typescript
/**
 * TanStack Start server functions for PostHog data fetching.
 *
 * These functions run on the server and are called via RPC from client
 * components. They handle:
 * - Calling PostHog's Query API with proper authentication
 * - Transforming responses to application types
 * - Error handling with descriptive messages
 *
 * Usage in components:
 *   const data = await getAuditLogEvents({ data: { filters, limit, offset } });
 */

import { createServerFn } from "@tanstack/react-start";
import { z } from "zod";

import { executePostHogQuery, PostHogApiError } from "./client";
import {
  buildAuditLogQuery,
  buildAuditLogCountQuery,
  buildStatsQuery,
  buildRiskDistributionQuery,
  buildHotspotsQuery,
  buildRecentOverridesQuery,
} from "./queries";
import { transformEventRows } from "./transform";
import type { PostHogEventRow, PostHogAggregationRow } from "./types";
import type {
  RiskEvent,
  DashboardStats,
  RiskDistribution,
  FileHotspot,
} from "@/types/dashboard";

// =============================================================================
// Input Validators (Zod Schemas)
// =============================================================================

const timeRangeSchema = z.enum(["24h", "7d", "30d"]);
const riskLevelSchema = z.enum(["low", "medium", "high", "critical"]);
const actionTypeSchema = z.enum(["proceed", "block", "override"]);

const dashboardFiltersSchema = z.object({
  timeRange: timeRangeSchema,
  riskLevels: z.array(riskLevelSchema),
  actionTypes: z.array(actionTypeSchema),
  fileFilter: z.string().optional(),
  page: z.number().int().positive(),
});

const paginatedFiltersSchema = dashboardFiltersSchema.extend({
  limit: z.number().int().positive().max(100),
  offset: z.number().int().nonnegative(),
});

const filtersWithoutPageSchema = dashboardFiltersSchema.omit({ page: true });

// =============================================================================
// Server Functions
// =============================================================================

/**
 * Fetches paginated audit log events from PostHog.
 *
 * @param data.filters - Dashboard filter state
 * @param data.limit - Number of events to fetch
 * @param data.offset - Number of events to skip
 * @returns Object with events array and totalCount
 */
export const getAuditLogEvents = createServerFn({ method: "GET" })
  .validator(
    z.object({
      filters: dashboardFiltersSchema,
      limit: z.number().int().positive().max(100).default(25),
      offset: z.number().int().nonnegative().default(0),
    })
  )
  .handler(async ({ data }): Promise<{ events: RiskEvent[]; totalCount: number }> => {
    try {
      // Fetch events with pagination
      const eventsQuery = buildAuditLogQuery(data.filters, data.limit, data.offset);
      const eventsResponse = await executePostHogQuery<PostHogEventRow>(
        eventsQuery,
        "portcullis_audit_log"
      );

      // Fetch total count for pagination
      const countQuery = buildAuditLogCountQuery(data.filters);
      const countResponse = await executePostHogQuery<[number]>(
        countQuery,
        "portcullis_audit_log_count"
      );

      const events = transformEventRows(eventsResponse.results);
      const totalCount = countResponse.results[0]?.[0] ?? 0;

      return { events, totalCount };
    } catch (error) {
      if (error instanceof PostHogApiError) {
        throw new Error(`Failed to fetch audit log: ${error.message}`);
      }
      throw error;
    }
  });

/**
 * Fetches dashboard summary statistics from PostHog.
 *
 * @param data.filters - Dashboard filter state (page is ignored)
 * @returns DashboardStats object
 */
export const getDashboardStats = createServerFn({ method: "GET" })
  .validator(z.object({ filters: filtersWithoutPageSchema }))
  .handler(async ({ data }): Promise<DashboardStats> => {
    try {
      const query = buildStatsQuery(data.filters);
      const response = await executePostHogQuery<PostHogAggregationRow>(
        query,
        "portcullis_dashboard_stats"
      );

      const row = response.results[0];
      if (!row) {
        return {
          changesAnalyzed: 0,
          overrideRate: 0,
          overridesCount: 0,
          blocksTotal: 0,
          highCount: 0,
          criticalCount: 0,
          blocksAccepted: 0,
        };
      }

      // Results: [total_events, override_count, block_count, high_count, critical_count]
      const totalEvents = Number(row[0]) || 0;
      const overrideCount = Number(row[1]) || 0;
      const blockCount = Number(row[2]) || 0;
      const highCount = Number(row[3]) || 0;
      const criticalCount = Number(row[4]) || 0;

      // Blocks total = explicit blocks + overrides (overrides were originally blocks)
      const blocksTotal = blockCount + overrideCount;
      const blocksAccepted = blockCount; // Blocks that weren't overridden
      const overrideRate = blocksTotal > 0 ? (overrideCount / blocksTotal) * 100 : 0;

      return {
        changesAnalyzed: totalEvents,
        overrideRate,
        overridesCount: overrideCount,
        blocksTotal,
        highCount,
        criticalCount,
        blocksAccepted,
      };
    } catch (error) {
      if (error instanceof PostHogApiError) {
        throw new Error(`Failed to fetch dashboard stats: ${error.message}`);
      }
      throw error;
    }
  });

/**
 * Fetches risk distribution data from PostHog.
 *
 * @param data.filters - Dashboard filter state (page is ignored)
 * @returns RiskDistribution object with counts per level
 */
export const getRiskDistribution = createServerFn({ method: "GET" })
  .validator(z.object({ filters: filtersWithoutPageSchema }))
  .handler(async ({ data }): Promise<RiskDistribution> => {
    try {
      const query = buildRiskDistributionQuery(data.filters);
      const response = await executePostHogQuery<[string, number]>(
        query,
        "portcullis_risk_distribution"
      );

      // Initialize with zeros
      const distribution: RiskDistribution = {
        low: 0,
        medium: 0,
        high: 0,
        critical: 0,
        total: 0,
      };

      // Populate from results
      for (const [riskLevel, count] of response.results) {
        const level = riskLevel as keyof Omit<RiskDistribution, "total">;
        if (level in distribution) {
          distribution[level] = Number(count) || 0;
        }
      }

      distribution.total =
        distribution.low +
        distribution.medium +
        distribution.high +
        distribution.critical;

      return distribution;
    } catch (error) {
      if (error instanceof PostHogApiError) {
        throw new Error(`Failed to fetch risk distribution: ${error.message}`);
      }
      throw error;
    }
  });

/**
 * Fetches file hotspot data from PostHog.
 *
 * @param data.filters - Dashboard filter state (page is ignored)
 * @param data.limit - Max number of hotspots to return
 * @returns Array of FileHotspot objects
 */
export const getFileHotspots = createServerFn({ method: "GET" })
  .validator(
    z.object({
      filters: filtersWithoutPageSchema,
      limit: z.number().int().positive().max(50).default(10),
    })
  )
  .handler(async ({ data }): Promise<FileHotspot[]> => {
    try {
      const query = buildHotspotsQuery(data.filters, data.limit);
      const response = await executePostHogQuery<[string, number, number]>(
        query,
        "portcullis_file_hotspots"
      );

      return response.results.map(([filePath, totalEvents, highCriticalCount]) => {
        // Determine status based on high/critical ratio
        const ratio = totalEvents > 0 ? highCriticalCount / totalEvents : 0;
        let status: "hot" | "warm" | "stable";

        if (highCriticalCount >= 3 || ratio >= 0.5) {
          status = "hot";
        } else if (highCriticalCount >= 1 || ratio >= 0.25) {
          status = "warm";
        } else {
          status = "stable";
        }

        return {
          filePath,
          totalEvents: Number(totalEvents),
          highCriticalCount: Number(highCriticalCount),
          status,
        };
      });
    } catch (error) {
      if (error instanceof PostHogApiError) {
        throw new Error(`Failed to fetch file hotspots: ${error.message}`);
      }
      throw error;
    }
  });

/**
 * Fetches recent override events from PostHog.
 *
 * @param data.filters - Dashboard filter state (page is ignored)
 * @param data.limit - Max number of overrides to return
 * @returns Array of RiskEvent objects (override events only)
 */
export const getRecentOverrides = createServerFn({ method: "GET" })
  .validator(
    z.object({
      filters: filtersWithoutPageSchema,
      limit: z.number().int().positive().max(20).default(5),
    })
  )
  .handler(async ({ data }): Promise<RiskEvent[]> => {
    try {
      const query = buildRecentOverridesQuery(data.filters, data.limit);
      const response = await executePostHogQuery<PostHogEventRow>(
        query,
        "portcullis_recent_overrides"
      );

      return transformEventRows(response.results);
    } catch (error) {
      if (error instanceof PostHogApiError) {
        throw new Error(`Failed to fetch recent overrides: ${error.message}`);
      }
      throw error;
    }
  });
```

## Agent Prompt

```
Create TanStack Start server functions for PostHog API integration:

1. Create `src/lib/posthog/client.ts` with:
   - PostHogApiError class extending Error with statusCode and response
   - executePostHogQuery<T>(query, name?) function that:
     - Gets API key and URL from config
     - Makes POST request to PostHog Query API
     - Checks response.ok and throws PostHogApiError if not
     - Returns typed PostHogQueryResponse<T>

2. Create `src/lib/posthog/events.functions.ts` with server functions:
   - getAuditLogEvents - paginated events with totalCount
   - getDashboardStats - aggregated stats
   - getRiskDistribution - counts by risk level
   - getFileHotspots - files ranked by high/critical events
   - getRecentOverrides - latest override events

   Each server function should:
   - Use createServerFn from @tanstack/react-start
   - Have a Zod validator for input
   - Use the query builders from queries.ts
   - Use transforms from transform.ts
   - Wrap PostHogApiError in user-friendly Error messages

Use the patterns from TanStack Start docs:
- createServerFn({ method: "GET" }).validator(schema).handler(async ({ data }) => ...)
- Handler receives { data } with validated input
- Handler returns the data directly (gets serialized automatically)

Import from:
- @tanstack/react-start for createServerFn
- zod for schemas
- ./client, ./queries, ./transform for PostHog utilities
- @/types/dashboard for return types
```

## Validation Steps

### 1. TypeScript Compilation

```bash
pnpm exec tsc --noEmit
```

Expected: No type errors.

### 2. Server Function Import Test

Create a test file to verify server functions can be imported:

```typescript
// src/lib/posthog/events.functions.test.ts (temporary)
import {
  getAuditLogEvents,
  getDashboardStats,
  getRiskDistribution,
  getFileHotspots,
  getRecentOverrides,
} from "./events.functions";

// Verify all exports exist
console.log("Server functions exported:", {
  getAuditLogEvents: typeof getAuditLogEvents,
  getDashboardStats: typeof getDashboardStats,
  getRiskDistribution: typeof getRiskDistribution,
  getFileHotspots: typeof getFileHotspots,
  getRecentOverrides: typeof getRecentOverrides,
});
```

### 3. Dev Server Startup

```bash
# Start dev server to verify no bundling errors
pnpm dev
```

Expected: Server starts without errors. Server functions are registered.

### 4. Manual API Test (with .env configured)

If you have valid PostHog credentials, test via the dev server:

```bash
# In browser console on localhost:3000
import { getAuditLogEvents } from '/src/lib/posthog/events.functions';

const result = await getAuditLogEvents({
  data: {
    filters: { timeRange: '7d', riskLevels: [], actionTypes: [], page: 1 },
    limit: 5,
    offset: 0,
  }
});
console.log('Result:', result);
```

### 5. Biome Lint Check

```bash
pnpm exec biome check src/lib/posthog/
```

Expected: No lint errors.

## Commit Message

```
feat(posthog): add server functions for PostHog API calls

- Add PostHog API client with error handling
- Create server functions for all dashboard queries:
  - getAuditLogEvents (paginated)
  - getDashboardStats
  - getRiskDistribution
  - getFileHotspots
  - getRecentOverrides
- Use Zod validation for all server function inputs
- Transform PostHog responses to RiskEvent types

Server functions run on the server via TanStack Start's RPC,
keeping API keys secure and hidden from the browser.
```

## Next Steps

After validation and commit, proceed to [04-update-query-options.md](04-update-query-options.md) to update the TanStack Query options to use these server functions.
