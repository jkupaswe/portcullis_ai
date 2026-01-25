# Portcullis Dashboard - PostHog Integration Architecture

## Overview

This document outlines the architecture for connecting the Portcullis dashboard to live PostHog telemetry data, replacing the current mock data with real events.

---

## 1. Data Flow Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         PORTCULLIS DASHBOARD                            │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌─────────────┐ │
│  │  StatsRow    │  │ RiskDistBar  │  │ HotspotsPanel│  │OverridesPanel│ │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘  └──────┬──────┘ │
│         │                 │                 │                 │         │
│         └────────────┬────┴─────────────────┴─────────────────┘         │
│                      │                                                   │
│              ┌───────▼────────┐                                         │
│              │ TanStack Query │  (Caching, Deduplication, Refetch)      │
│              └───────┬────────┘                                         │
│                      │                                                   │
│              ┌───────▼────────┐                                         │
│              │  Query Layer   │  src/lib/queries/posthog-queries.ts     │
│              └───────┬────────┘                                         │
│                      │                                                   │
│              ┌───────▼────────┐                                         │
│              │ PostHog Client │  src/lib/posthog/client.ts              │
│              └───────┬────────┘                                         │
│                      │                                                   │
└──────────────────────┼──────────────────────────────────────────────────┘
                       │
                       │ HTTPS (Server-side API Route)
                       ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                    TANSTACK START API ROUTES                            │
│                                                                         │
│  POST /api/posthog/query                                                │
│  - Validates request                                                    │
│  - Adds API key (server-side only - NEVER exposed to client)           │
│  - Proxies to PostHog Query API                                         │
│  - Returns transformed data                                             │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
                       │
                       │ HTTPS
                       ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                      POSTHOG QUERY API                                  │
│                                                                         │
│  POST https://us.posthog.com/api/projects/{project_id}/query            │
│  Authorization: Bearer {personal_api_key}                               │
│                                                                         │
│  HogQL queries for:                                                     │
│  - risk_assessed events                                                 │
│  - clearance_override events (tool_executed where tool_name matches)    │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. PostHog Event to Dashboard Type Mapping

### Source Events (from PostHog)

**Event: `risk_assessed`**
```json
{
  "event": "risk_assessed",
  "timestamp": "2026-01-25T04:16:13.727Z",
  "distinct_id": "dd5c2e79-690f-4559-b8a1-f33c95eec36d",
  "properties": {
    "risk_assessment_id": "RA-43a9c952",
    "session_id": "1769314519723-exzfngybh",
    "repo_hash": "82fc8a808582",
    "repo_name": "optimize_ai",
    "user_id": "dd5c2e79-690f-4559-b8a1-f33c95eec36d",
    "machine_id": "42a361491690e763",
    "ide_type": "vscode",
    "risk_level": "critical",
    "recommendation": "block",
    "change_summary": "Convert minify_code function from synchronous to async",
    "synthesis": "🔴 CRITICAL - This change has multiple severe risk factors: (1) 2 historical reverts...",
    "signals": {
      "revert_count": 2,
      "oscillation_index": 0.80,
      "dependent_count": 26,
      "chestertons_fences": 35
    },
    "file_names": ["minifier.py"],
    "file_count": 1
  }
}
```

**Event: `clearance_override`** (NEW - dedicated event for overrides)
```json
{
  "event": "clearance_override",
  "timestamp": "2026-01-25T04:16:46.499Z",
  "distinct_id": "dd5c2e79-690f-4559-b8a1-f33c95eec36d",
  "properties": {
    "risk_assessment_id": "RA-43a9c952",
    "session_id": "1769314519723-exzfngybh",
    "repo_hash": "82fc8a808582",
    "repo_name": "optimize_ai",
    "user_id": "dd5c2e79-690f-4559-b8a1-f33c95eec36d",
    "machine_id": "42a361491690e763",
    "ide_type": "vscode",
    "risk_level": "critical",
    "file_name": "minifier.py",
    "symbol_name": "minify_code",
    "token_prefix": "PC-OVR-202",
    "override_reason_preview": "User explicitly acknowledged risk and requested implementation: \"I know the risk, implement the change\"",
    "has_mitigation": true,
    "mitigation_preview": "User must update all 26 call sites across 9 files (benchmark_test.py, app.py, waterfall_compressor.py, etc.) to await the async function...",
    "revert_count": 2,
    "dependency_count": 26
  }
}
```

**Event: `tool_executed`** (for performance metrics only - NOT used for correlation)
```json
{
  "event": "tool_executed",
  "properties": {
    "tool_name": "portcullis_report_risk",
    "duration_ms": 399.63,
    "success": true
  }
}
```

### Correlation Strategy

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    EVENT CORRELATION VIA risk_assessment_id             │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│   risk_assessed                        clearance_override               │
│   ┌─────────────────────┐              ┌─────────────────────┐         │
│   │ risk_assessment_id: │──────────────│ risk_assessment_id: │         │
│   │ "RA-43a9c952"       │              │ "RA-43a9c952"       │         │
│   │                     │              │                     │         │
│   │ risk_level: critical│              │ override_reason_... │         │
│   │ recommendation:block│              │ token_prefix: ...   │         │
│   │ synthesis: ...      │              │ has_mitigation: ... │         │
│   │ signals: {...}      │              │                     │         │
│   └─────────────────────┘              └─────────────────────┘         │
│                                                                         │
│   JOIN ON: risk_assessed.risk_assessment_id = clearance_override.risk_ │
│            assessment_id                                                │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### Target Type (Dashboard)

```typescript
interface RiskEvent {
  id: string;                    // risk_assessment_id (e.g., "RA-43a9c952")
  eventType: "risk_assessed" | "clearance_override";
  timestamp: Date;               // From risk_assessed event
  sessionId?: string;            // properties.session_id
  repoHash: string;              // properties.repo_hash
  repoName?: string;             // properties.repo_name (for display)
  riskLevel: RiskLevel;          // properties.risk_level
  recommendation: Recommendation; // properties.recommendation
  actionType: ActionType;        // DERIVED (see below)
  primaryFile: string;           // properties.file_names[0] or clearance.file_name
  fileCount: number;             // properties.file_count
  changeSummary: string;         // properties.change_summary
  synthesis: string;             // properties.synthesis
  signals: RiskSignals;          // properties.signals (transformed)
  isOverride: boolean;           // true if matching clearance_override exists
  overrideReason?: string;       // clearance.override_reason_preview
  clearanceToken?: string;       // clearance.token_prefix
  hasMitigation?: boolean;       // clearance.has_mitigation
  mitigationPreview?: string;    // clearance.mitigation_preview
  symbolName?: string;           // clearance.symbol_name
}
```

### Derivation Logic for `actionType`

```typescript
function deriveActionType(
  riskEvent: RiskAssessedEvent,
  clearanceEvent?: ClearanceOverrideEvent
): ActionType {
  // If there's a matching clearance_override event, it's an override
  if (clearanceEvent) {
    return "override";
  }
  // If recommendation was block and no override, it's a block
  if (riskEvent.recommendation === "block") {
    return "block";
  }
  // Otherwise, proceed
  return "proceed";
}
```

---

## 3. File Structure

```
portcullis_ui/src/
├── lib/
│   ├── posthog/
│   │   ├── client.ts           # PostHog API client (calls our API route)
│   │   ├── types.ts            # PostHog response types
│   │   └── transform.ts        # PostHog → Dashboard type transformers
│   │
│   ├── queries/
│   │   └── dashboard-queries.ts # TanStack Query options (uses posthog client)
│   │
│   └── constants/
│       └── dashboard.ts        # Colors, page sizes, etc.
│
├── routes/
│   └── api/
│       └── posthog/
│           └── query.ts        # Server-side API route (holds API key)
│
└── types/
    └── dashboard.ts            # (existing) Dashboard types
```

---

## 4. Implementation Details

### 4.1 Server-Side API Route (SECURE - No Raw HogQL)

**File: `src/routes/api/posthog/query.ts`**

The API route accepts **typed query requests only** - never raw HogQL. All queries are built server-side with validated, sanitized inputs.

```typescript
import { createAPIFileRoute } from "@tanstack/react-start/api";
import { z } from "zod";

const POSTHOG_API_KEY = process.env.POSTHOG_PERSONAL_API_KEY;
const POSTHOG_PROJECT_ID = process.env.POSTHOG_PROJECT_ID;
const POSTHOG_HOST = "https://us.posthog.com";

// ============================================================================
// INPUT VALIDATION SCHEMAS (Allowlists - No Injection Possible)
// ============================================================================

const timeRangeSchema = z.enum(["24h", "7d", "30d"]);
const riskLevelSchema = z.enum(["low", "medium", "high", "critical"]);
const actionTypeSchema = z.enum(["proceed", "block", "override"]);
const repoHashSchema = z.string().regex(/^[a-f0-9]{12}$/).optional();

const filtersSchema = z.object({
  timeRange: timeRangeSchema,
  riskLevels: z.array(riskLevelSchema).default([]),
  actionTypes: z.array(actionTypeSchema).default([]),
  repoHash: repoHashSchema,
  fileFilter: z.string().max(200).optional(),
  page: z.number().int().positive().default(1),
  pageSize: z.number().int().min(1).max(100).default(25),
});

// Typed query request - client specifies WHAT they want, not HOW to get it
const queryRequestSchema = z.discriminatedUnion("queryType", [
  z.object({
    queryType: z.literal("dashboardStats"),
    filters: filtersSchema,
  }),
  z.object({
    queryType: z.literal("riskDistribution"),
    filters: filtersSchema,
  }),
  z.object({
    queryType: z.literal("riskEvents"),
    filters: filtersSchema,
  }),
  z.object({
    queryType: z.literal("clearanceOverrides"),
    filters: filtersSchema,
  }),
  z.object({
    queryType: z.literal("auditLog"),
    filters: filtersSchema,
  }),
  z.object({
    queryType: z.literal("fileHotspots"),
    filters: filtersSchema,
  }),
  z.object({
    queryType: z.literal("recentOverrides"),
    filters: filtersSchema,
  }),
]);

type QueryRequest = z.infer<typeof queryRequestSchema>;
type Filters = z.infer<typeof filtersSchema>;

// ============================================================================
// QUERY BUILDERS (Server-side only - safe from injection)
// ============================================================================

function buildTimeRangeClause(timeRange: "24h" | "7d" | "30d"): string {
  // Use day intervals for clarity and consistency (not hours)
  const days = timeRange === "24h" ? 1 : timeRange === "7d" ? 7 : 30;
  return `timestamp >= now() - interval ${days} day`;
}

function buildRiskLevelClause(riskLevels: string[]): string {
  if (riskLevels.length === 0) return "";
  // Values are pre-validated by Zod allowlist - safe to interpolate
  const levels = riskLevels.map(l => `'${l}'`).join(", ");
  return `AND properties.risk_level IN (${levels})`;
}

function buildRepoHashClause(repoHash?: string): string {
  if (!repoHash) return "";
  // Pre-validated as hex string by Zod regex
  return `AND properties.repo_hash = '${repoHash}'`;
}

// ============================================================================
// AGGREGATED QUERIES (Performance - no client-side aggregation)
// ============================================================================

function buildDashboardStatsQuery(filters: Filters): string {
  const timeClause = buildTimeRangeClause(filters.timeRange);
  const riskClause = buildRiskLevelClause(filters.riskLevels);
  const repoClause = buildRepoHashClause(filters.repoHash);

  // Server-side aggregation - returns only 1 row, not 1000s of events
  return `
    SELECT
      count(*) as total_events,
      countIf(properties.risk_level = 'low') as low_count,
      countIf(properties.risk_level = 'medium') as medium_count,
      countIf(properties.risk_level = 'high') as high_count,
      countIf(properties.risk_level = 'critical') as critical_count,
      countIf(properties.recommendation = 'block') as blocks_total
    FROM events
    WHERE event = 'risk_assessed'
      AND ${timeClause}
      ${riskClause}
      ${repoClause}
  `;
}

function buildOverrideStatsQuery(filters: Filters): string {
  const timeClause = buildTimeRangeClause(filters.timeRange);
  const repoClause = buildRepoHashClause(filters.repoHash);

  return `
    SELECT count(*) as override_count
    FROM events
    WHERE event = 'clearance_override'
      AND ${timeClause}
      ${repoClause}
  `;
}

function buildRiskDistributionQuery(filters: Filters): string {
  const timeClause = buildTimeRangeClause(filters.timeRange);
  const riskClause = buildRiskLevelClause(filters.riskLevels);
  const repoClause = buildRepoHashClause(filters.repoHash);

  return `
    SELECT
      properties.risk_level as risk_level,
      count(*) as count
    FROM events
    WHERE event = 'risk_assessed'
      AND ${timeClause}
      ${riskClause}
      ${repoClause}
    GROUP BY properties.risk_level
  `;
}

function buildFileHotspotsQuery(filters: Filters): string {
  const timeClause = buildTimeRangeClause(filters.timeRange);
  const repoClause = buildRepoHashClause(filters.repoHash);

  // Aggregate by file, count HIGH/CRITICAL - returns ~10 rows max
  return `
    SELECT
      properties.file_names[1] as file_path,
      count(*) as total_events,
      countIf(properties.risk_level IN ('high', 'critical')) as high_critical_count
    FROM events
    WHERE event = 'risk_assessed'
      AND ${timeClause}
      ${repoClause}
      AND properties.file_names[1] IS NOT NULL
    GROUP BY properties.file_names[1]
    ORDER BY high_critical_count DESC
    LIMIT 10
  `;
}

function buildRiskEventsQuery(filters: Filters): string {
  const timeClause = buildTimeRangeClause(filters.timeRange);
  const riskClause = buildRiskLevelClause(filters.riskLevels);
  const repoClause = buildRepoHashClause(filters.repoHash);
  const offset = (filters.page - 1) * filters.pageSize;

  return `
    SELECT
      properties.risk_assessment_id as risk_assessment_id,
      timestamp,
      properties.session_id as session_id,
      properties.repo_hash as repo_hash,
      properties.repo_name as repo_name,
      properties.risk_level as risk_level,
      properties.recommendation as recommendation,
      properties.change_summary as change_summary,
      properties.synthesis as synthesis,
      properties.signals as signals,
      properties.file_names as file_names,
      properties.file_count as file_count,
      properties.user_id as user_id,
      properties.machine_id as machine_id
    FROM events
    WHERE event = 'risk_assessed'
      AND ${timeClause}
      ${riskClause}
      ${repoClause}
    ORDER BY timestamp DESC
    LIMIT ${filters.pageSize}
    OFFSET ${offset}
  `;
}

function buildRiskEventsCountQuery(filters: Filters): string {
  const timeClause = buildTimeRangeClause(filters.timeRange);
  const riskClause = buildRiskLevelClause(filters.riskLevels);
  const repoClause = buildRepoHashClause(filters.repoHash);

  return `
    SELECT count(*) as total
    FROM events
    WHERE event = 'risk_assessed'
      AND ${timeClause}
      ${riskClause}
      ${repoClause}
  `;
}

function buildClearanceOverridesQuery(filters: Filters): string {
  const timeClause = buildTimeRangeClause(filters.timeRange);
  const repoClause = buildRepoHashClause(filters.repoHash);

  return `
    SELECT
      properties.risk_assessment_id as risk_assessment_id,
      timestamp,
      properties.session_id as session_id,
      properties.repo_hash as repo_hash,
      properties.repo_name as repo_name,
      properties.risk_level as risk_level,
      properties.file_name as file_name,
      properties.symbol_name as symbol_name,
      properties.token_prefix as token_prefix,
      properties.override_reason_preview as override_reason,
      properties.has_mitigation as has_mitigation,
      properties.mitigation_preview as mitigation_preview,
      properties.revert_count as revert_count,
      properties.dependency_count as dependency_count
    FROM events
    WHERE event = 'clearance_override'
      AND ${timeClause}
      ${repoClause}
    ORDER BY timestamp DESC
    LIMIT 500
  `;
}

function buildRecentOverridesQuery(filters: Filters): string {
  const timeClause = buildTimeRangeClause(filters.timeRange);
  const repoClause = buildRepoHashClause(filters.repoHash);

  return `
    SELECT
      properties.risk_assessment_id as risk_assessment_id,
      timestamp,
      properties.risk_level as risk_level,
      properties.file_name as file_name,
      properties.symbol_name as symbol_name,
      properties.override_reason_preview as override_reason,
      properties.token_prefix as token_prefix
    FROM events
    WHERE event = 'clearance_override'
      AND ${timeClause}
      ${repoClause}
    ORDER BY timestamp DESC
    LIMIT 5
  `;
}

// ============================================================================
// POSTHOG API EXECUTION
// ============================================================================

async function executePostHogQuery(query: string): Promise<any> {
  const startTime = Date.now();

  const response = await fetch(
    `${POSTHOG_HOST}/api/projects/${POSTHOG_PROJECT_ID}/query`,
    {
      method: "POST",
      headers: {
        "Authorization": `Bearer ${POSTHOG_API_KEY}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        query: { kind: "HogQLQuery", query },
      }),
    }
  );

  const duration = Date.now() - startTime;

  // Log for observability
  console.log(`[PostHog] Query completed in ${duration}ms, status: ${response.status}`);

  if (!response.ok) {
    const errorText = await response.text();
    console.error(`[PostHog] Query failed: ${errorText}`);

    // Check for rate limiting
    if (response.status === 429) {
      throw new Error("RATE_LIMITED");
    }
    throw new Error(`PostHog query failed: ${response.status}`);
  }

  return response.json();
}

// ============================================================================
// ROUTE HANDLER
// ============================================================================

export const Route = createAPIFileRoute("/api/posthog/query")({
  POST: async ({ request }) => {
    // Validate configuration
    if (!POSTHOG_API_KEY || !POSTHOG_PROJECT_ID) {
      return new Response(
        JSON.stringify({ error: "PostHog not configured", code: "NOT_CONFIGURED" }),
        { status: 500, headers: { "Content-Type": "application/json" } }
      );
    }

    // Parse and validate request
    let body: unknown;
    try {
      body = await request.json();
    } catch {
      return new Response(
        JSON.stringify({ error: "Invalid JSON", code: "INVALID_JSON" }),
        { status: 400, headers: { "Content-Type": "application/json" } }
      );
    }

    const parsed = queryRequestSchema.safeParse(body);
    if (!parsed.success) {
      return new Response(
        JSON.stringify({
          error: "Invalid request",
          code: "VALIDATION_ERROR",
          details: parsed.error.flatten()
        }),
        { status: 400, headers: { "Content-Type": "application/json" } }
      );
    }

    const { queryType, filters } = parsed.data;

    try {
      let result: any;

      switch (queryType) {
        case "dashboardStats": {
          // Execute two queries in parallel for stats + override count
          const [statsResult, overridesResult] = await Promise.all([
            executePostHogQuery(buildDashboardStatsQuery(filters)),
            executePostHogQuery(buildOverrideStatsQuery(filters)),
          ]);
          result = {
            stats: statsResult.results?.[0] || {},
            overrideCount: overridesResult.results?.[0]?.override_count || 0,
          };
          break;
        }

        case "riskDistribution": {
          const queryResult = await executePostHogQuery(buildRiskDistributionQuery(filters));
          result = { distribution: queryResult.results || [] };
          break;
        }

        case "fileHotspots": {
          const queryResult = await executePostHogQuery(buildFileHotspotsQuery(filters));
          result = { hotspots: queryResult.results || [] };
          break;
        }

        case "riskEvents": {
          const queryResult = await executePostHogQuery(buildRiskEventsQuery(filters));
          result = { events: queryResult.results || [] };
          break;
        }

        case "clearanceOverrides": {
          const queryResult = await executePostHogQuery(buildClearanceOverridesQuery(filters));
          result = { overrides: queryResult.results || [] };
          break;
        }

        case "auditLog": {
          // Fetch events + count in parallel for pagination
          const [eventsResult, countResult] = await Promise.all([
            executePostHogQuery(buildRiskEventsQuery(filters)),
            executePostHogQuery(buildRiskEventsCountQuery(filters)),
          ]);
          result = {
            events: eventsResult.results || [],
            totalCount: countResult.results?.[0]?.total || 0,
            page: filters.page,
            pageSize: filters.pageSize,
          };
          break;
        }

        case "recentOverrides": {
          const queryResult = await executePostHogQuery(buildRecentOverridesQuery(filters));
          result = { overrides: queryResult.results || [] };
          break;
        }
      }

      return new Response(JSON.stringify(result), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });

    } catch (error) {
      const message = error instanceof Error ? error.message : "Unknown error";
      const isRateLimited = message === "RATE_LIMITED";

      console.error(`[PostHog] Request failed: ${message}`);

      return new Response(
        JSON.stringify({
          error: isRateLimited ? "Rate limited" : "Query failed",
          code: isRateLimited ? "RATE_LIMITED" : "QUERY_ERROR",
        }),
        {
          status: isRateLimited ? 429 : 500,
          headers: {
            "Content-Type": "application/json",
            ...(isRateLimited && { "Retry-After": "60" }),
          },
        }
      );
    }
  },
});
```

### 4.2 PostHog Client (Type-Safe, No Raw Queries)

**File: `src/lib/posthog/client.ts`**

The client sends typed requests to the API route - no HogQL construction happens client-side.

```typescript
import type { DashboardFilters } from "@/types/dashboard";

// ============================================================================
// ERROR TYPES (Standardized)
// ============================================================================

export class PostHogError extends Error {
  constructor(
    message: string,
    public code: string,
    public retryable: boolean = false
  ) {
    super(message);
    this.name = "PostHogError";
  }
}

// ============================================================================
// API CLIENT
// ============================================================================

interface QueryRequest {
  queryType: string;
  filters: {
    timeRange: string;
    riskLevels: string[];
    actionTypes: string[];
    repoHash?: string;
    fileFilter?: string;
    page: number;
    pageSize: number;
  };
}

async function executeQuery<T>(request: QueryRequest): Promise<T> {
  const response = await fetch("/api/posthog/query", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });

  const data = await response.json();

  if (!response.ok) {
    const retryable = response.status === 429 || response.status >= 500;
    throw new PostHogError(
      data.error || "Request failed",
      data.code || "UNKNOWN",
      retryable
    );
  }

  return data as T;
}

function filtersToRequest(filters: DashboardFilters, pageSize = 25): QueryRequest["filters"] {
  return {
    timeRange: filters.timeRange,
    riskLevels: filters.riskLevels,
    actionTypes: filters.actionTypes,
    repoHash: undefined, // TODO: Add repo filtering when multi-repo support added
    fileFilter: filters.fileFilter,
    page: filters.page,
    pageSize,
  };
}

// ============================================================================
// TYPED QUERY FUNCTIONS
// ============================================================================

export interface DashboardStatsResponse {
  stats: {
    total_events: number;
    low_count: number;
    medium_count: number;
    high_count: number;
    critical_count: number;
    blocks_total: number;
  };
  overrideCount: number;
}

export async function fetchDashboardStats(
  filters: DashboardFilters
): Promise<DashboardStatsResponse> {
  return executeQuery({
    queryType: "dashboardStats",
    filters: filtersToRequest(filters),
  });
}

export interface RiskDistributionResponse {
  distribution: Array<{ risk_level: string; count: number }>;
}

export async function fetchRiskDistribution(
  filters: DashboardFilters
): Promise<RiskDistributionResponse> {
  return executeQuery({
    queryType: "riskDistribution",
    filters: filtersToRequest(filters),
  });
}

export interface FileHotspotsResponse {
  hotspots: Array<{
    file_path: string;
    total_events: number;
    high_critical_count: number;
  }>;
}

export async function fetchFileHotspots(
  filters: DashboardFilters
): Promise<FileHotspotsResponse> {
  return executeQuery({
    queryType: "fileHotspots",
    filters: filtersToRequest(filters),
  });
}

export interface RiskEventsResponse {
  events: Array<{
    risk_assessment_id: string;
    timestamp: string;
    session_id: string;
    repo_hash: string;
    repo_name: string;
    risk_level: string;
    recommendation: string;
    change_summary: string;
    synthesis: string;
    signals: Record<string, number>;
    file_names: string[];
    file_count: number;
    user_id: string;
    machine_id: string;
  }>;
}

export async function fetchRiskEvents(
  filters: DashboardFilters
): Promise<RiskEventsResponse> {
  return executeQuery({
    queryType: "riskEvents",
    filters: filtersToRequest(filters),
  });
}

export interface ClearanceOverridesResponse {
  overrides: Array<{
    risk_assessment_id: string;
    timestamp: string;
    session_id: string;
    repo_hash: string;
    repo_name: string;
    risk_level: string;
    file_name: string;
    symbol_name: string;
    token_prefix: string;
    override_reason: string;
    has_mitigation: boolean;
    mitigation_preview: string;
    revert_count: number;
    dependency_count: number;
  }>;
}

export async function fetchClearanceOverrides(
  filters: DashboardFilters
): Promise<ClearanceOverridesResponse> {
  return executeQuery({
    queryType: "clearanceOverrides",
    filters: filtersToRequest(filters),
  });
}

export interface AuditLogResponse {
  events: RiskEventsResponse["events"];
  totalCount: number;
  page: number;
  pageSize: number;
}

export async function fetchAuditLog(
  filters: DashboardFilters,
  pageSize = 25
): Promise<AuditLogResponse> {
  return executeQuery({
    queryType: "auditLog",
    filters: filtersToRequest(filters, pageSize),
  });
}

export interface RecentOverridesResponse {
  overrides: Array<{
    risk_assessment_id: string;
    timestamp: string;
    risk_level: string;
    file_name: string;
    symbol_name: string;
    override_reason: string;
    token_prefix: string;
  }>;
}

export async function fetchRecentOverrides(
  filters: DashboardFilters
): Promise<RecentOverridesResponse> {
  return executeQuery({
    queryType: "recentOverrides",
    filters: filtersToRequest(filters),
  });
}
```

### 4.3 Data Transformer

**File: `src/lib/posthog/transform.ts`**

```typescript
import type { RiskEvent, RiskSignals, ActionType, DashboardStats, RiskDistribution, FileHotspot } from "@/types/dashboard";
import type {
  DashboardStatsResponse,
  RiskDistributionResponse,
  FileHotspotsResponse,
  RiskEventsResponse,
  ClearanceOverridesResponse,
  AuditLogResponse,
  RecentOverridesResponse,
} from "./client";

// ============================================================================
// TRANSFORM: Dashboard Stats (from aggregated query)
// ============================================================================

export function transformDashboardStats(
  response: DashboardStatsResponse
): DashboardStats {
  const { stats, overrideCount } = response;

  const blocksTotal = stats.blocks_total || 0;
  const blocksAccepted = Math.max(0, blocksTotal - overrideCount);

  return {
    changesAnalyzed: stats.total_events || 0,
    overrideRate: blocksTotal > 0 ? Math.round((overrideCount / blocksTotal) * 100) : 0,
    overridesCount: overrideCount,
    blocksTotal,
    highCount: stats.high_count || 0,
    criticalCount: stats.critical_count || 0,
    blocksAccepted,
  };
}

// ============================================================================
// TRANSFORM: Risk Distribution (from aggregated query)
// ============================================================================

export function transformRiskDistribution(
  response: RiskDistributionResponse
): RiskDistribution {
  const result: RiskDistribution = {
    low: 0,
    medium: 0,
    high: 0,
    critical: 0,
    total: 0,
  };

  for (const row of response.distribution) {
    const level = row.risk_level as keyof Omit<RiskDistribution, "total">;
    if (level in result) {
      result[level] = row.count;
      result.total += row.count;
    }
  }

  return result;
}

// ============================================================================
// TRANSFORM: File Hotspots (from aggregated query)
// ============================================================================

export function transformFileHotspots(
  response: FileHotspotsResponse
): FileHotspot[] {
  return response.hotspots.map((row): FileHotspot => {
    const highCriticalCount = row.high_critical_count || 0;

    let status: "hot" | "warm" | "stable";
    if (highCriticalCount >= 3) {
      status = "hot";
    } else if (highCriticalCount > 0) {
      status = "warm";
    } else {
      status = "stable";
    }

    return {
      filePath: row.file_path || "unknown",
      highCriticalCount,
      totalEvents: row.total_events || 0,
      status,
    };
  });
}

// ============================================================================
// TRANSFORM: Risk Events (with clearance correlation)
// ============================================================================

/**
 * Transform and correlate risk events with clearance overrides.
 *
 * HANDLES EDGE CASES:
 * 1. Normal case: risk_assessed with matching clearance_override → override
 * 2. Blocked: risk_assessed with recommendation=block, no clearance → block
 * 3. Proceed: risk_assessed with recommendation=proceed → proceed
 * 4. Orphaned clearance: clearance_override with no matching risk_assessed
 *    → Creates a synthetic "override-only" event for visibility
 */
export function transformRiskEvents(
  riskResponse: RiskEventsResponse,
  clearanceResponse: ClearanceOverridesResponse
): RiskEvent[] {
  const events: RiskEvent[] = [];

  // Build lookup of clearances by risk_assessment_id
  const clearanceByRiskId = new Map<string, ClearanceOverridesResponse["overrides"][0]>();
  const usedClearanceIds = new Set<string>();

  for (const clearance of clearanceResponse.overrides) {
    if (clearance.risk_assessment_id) {
      clearanceByRiskId.set(clearance.risk_assessment_id, clearance);
    }
  }

  // Process risk events
  for (const event of riskResponse.events) {
    const clearance = event.risk_assessment_id
      ? clearanceByRiskId.get(event.risk_assessment_id)
      : undefined;

    if (clearance) {
      usedClearanceIds.add(event.risk_assessment_id);
    }

    const isOverride = !!clearance;
    const wasBlocked = event.recommendation === "block";

    let actionType: ActionType;
    if (isOverride) {
      actionType = "override";
    } else if (wasBlocked) {
      actionType = "block";
    } else {
      actionType = "proceed";
    }

    events.push({
      id: event.risk_assessment_id,
      eventType: isOverride ? "clearance_override" : "risk_assessed",
      timestamp: new Date(event.timestamp),
      sessionId: event.session_id,
      repoHash: event.repo_hash,
      repoName: event.repo_name,
      riskLevel: validateRiskLevel(event.risk_level),
      recommendation: validateRecommendation(event.recommendation),
      actionType,
      primaryFile: clearance?.file_name || event.file_names?.[0] || "unknown",
      fileCount: event.file_count || 1,
      changeSummary: event.change_summary || "",
      synthesis: event.synthesis || "",
      signals: transformSignals(event.signals),
      isOverride,
      overrideReason: clearance?.override_reason,
      clearanceToken: clearance?.token_prefix,
      hasMitigation: clearance?.has_mitigation,
      mitigationPreview: clearance?.mitigation_preview,
      symbolName: clearance?.symbol_name,
    });
  }

  // HANDLE ORPHANED CLEARANCES (clearance without matching risk_assessed)
  // This can happen if risk event is outside the time window or was never emitted
  for (const clearance of clearanceResponse.overrides) {
    if (clearance.risk_assessment_id && !usedClearanceIds.has(clearance.risk_assessment_id)) {
      // Create synthetic override event for visibility
      events.push({
        id: clearance.risk_assessment_id,
        eventType: "clearance_override",
        timestamp: new Date(clearance.timestamp),
        sessionId: clearance.session_id,
        repoHash: clearance.repo_hash,
        repoName: clearance.repo_name,
        riskLevel: validateRiskLevel(clearance.risk_level),
        recommendation: "block", // Assumed - override implies there was a block
        actionType: "override",
        primaryFile: clearance.file_name || "unknown",
        fileCount: 1,
        changeSummary: `Override: ${clearance.symbol_name || clearance.file_name || "unknown"}`,
        synthesis: "[Risk assessment not in current time range]",
        signals: {
          revertCount: clearance.revert_count,
          dependentCount: clearance.dependency_count,
        },
        isOverride: true,
        overrideReason: clearance.override_reason,
        clearanceToken: clearance.token_prefix,
        hasMitigation: clearance.has_mitigation,
        mitigationPreview: clearance.mitigation_preview,
        symbolName: clearance.symbol_name,
      });
    }
  }

  // Sort by timestamp descending
  return events.sort((a, b) => b.timestamp.getTime() - a.timestamp.getTime());
}

// ============================================================================
// VALIDATION HELPERS (Defensive - log unexpected values)
// ============================================================================

function validateRiskLevel(level: string): RiskEvent["riskLevel"] {
  const valid = ["low", "medium", "high", "critical"];
  if (valid.includes(level)) {
    return level as RiskEvent["riskLevel"];
  }
  console.warn(`[Transform] Unexpected risk_level: "${level}", defaulting to "medium"`);
  return "medium";
}

function validateRecommendation(rec: string): RiskEvent["recommendation"] {
  const valid = ["proceed", "proceed_with_mitigation", "block"];
  if (valid.includes(rec)) {
    return rec as RiskEvent["recommendation"];
  }
  console.warn(`[Transform] Unexpected recommendation: "${rec}", defaulting to "proceed"`);
  return "proceed";
}

function transformSignals(signals: Record<string, number> | null | undefined): RiskSignals {
  if (!signals) return {};

  const result: RiskSignals = {};

  if (typeof signals.revert_count === "number") {
    result.revertCount = signals.revert_count;
  }
  if (typeof signals.oscillation_index === "number") {
    result.oscillationIndex = signals.oscillation_index;
  }
  if (typeof signals.dependent_count === "number") {
    result.dependentCount = signals.dependent_count;
  }
  if (typeof signals.chestertons_fences === "number") {
    result.chestertonsFences = signals.chestertons_fences;
  }

  return result;
}

/**
 * Calculate dashboard statistics from risk events.
 */
export function calculateStats(events: RiskEvent[]): DashboardStats {
  const total = events.length;
  const blocks = events.filter(e => e.recommendation === "block").length;
  const overrides = events.filter(e => e.isOverride).length;
  const highCount = events.filter(e => e.riskLevel === "high").length;
  const criticalCount = events.filter(e => e.riskLevel === "critical").length;
  const blocksAccepted = blocks - overrides;

  return {
    changesAnalyzed: total,
    overrideRate: blocks > 0 ? Math.round((overrides / blocks) * 100) : 0,
    overridesCount: overrides,
    blocksTotal: blocks,
    highCount,
    criticalCount,
    blocksAccepted,
  };
}

/**
 * Calculate risk distribution from events.
 */
export function calculateRiskDistribution(events: RiskEvent[]): RiskDistribution {
  return {
    low: events.filter(e => e.riskLevel === "low").length,
    medium: events.filter(e => e.riskLevel === "medium").length,
    high: events.filter(e => e.riskLevel === "high").length,
    critical: events.filter(e => e.riskLevel === "critical").length,
    total: events.length,
  };
}

/**
 * Calculate file hotspots from events.
 */
export function calculateHotspots(events: RiskEvent[]): FileHotspot[] {
  const fileMap = new Map<string, { high: number; total: number }>();

  for (const event of events) {
    const file = event.primaryFile;
    const current = fileMap.get(file) || { high: 0, total: 0 };
    current.total++;
    if (event.riskLevel === "high" || event.riskLevel === "critical") {
      current.high++;
    }
    fileMap.set(file, current);
  }

  const hotspots: FileHotspot[] = [];
  for (const [filePath, counts] of fileMap) {
    let status: "hot" | "warm" | "stable";
    if (counts.high >= 3) {
      status = "hot";
    } else if (counts.high > 0) {
      status = "warm";
    } else {
      status = "stable";
    }

    hotspots.push({
      filePath,
      highCriticalCount: counts.high,
      totalEvents: counts.total,
      status,
    });
  }

  // Sort by high/critical count descending
  return hotspots
    .sort((a, b) => b.highCriticalCount - a.highCriticalCount)
    .slice(0, 10);
}
```

### 4.4 TanStack Query Options (Standardized Error Handling)

**File: `src/lib/queries/dashboard-queries.ts`**

```typescript
import { queryOptions } from "@tanstack/react-query";
import {
  fetchDashboardStats,
  fetchRiskDistribution,
  fetchFileHotspots,
  fetchRiskEvents,
  fetchClearanceOverrides,
  fetchAuditLog,
  fetchRecentOverrides,
  PostHogError,
} from "@/lib/posthog/client";
import {
  transformDashboardStats,
  transformRiskDistribution,
  transformFileHotspots,
  transformRiskEvents,
} from "@/lib/posthog/transform";
import type { DashboardFilters, DashboardStats, RiskDistribution, FileHotspot, RiskEvent } from "@/types/dashboard";

// ============================================================================
// CONFIGURATION
// ============================================================================

const STALE_TIME = 30_000; // 30 seconds (more responsive than 60s)
const GC_TIME = 5 * 60 * 1000; // 5 minutes garbage collection

// Retry configuration - only retry on retryable errors
const retryConfig = {
  retry: (failureCount: number, error: unknown) => {
    if (error instanceof PostHogError && error.retryable && failureCount < 3) {
      return true;
    }
    return false;
  },
  retryDelay: (attemptIndex: number) => Math.min(1000 * 2 ** attemptIndex, 10000),
};

// ============================================================================
// EMPTY STATES (Standardized - never throw, always return valid data)
// ============================================================================

const EMPTY_STATS: DashboardStats = {
  changesAnalyzed: 0,
  overrideRate: 0,
  overridesCount: 0,
  blocksTotal: 0,
  highCount: 0,
  criticalCount: 0,
  blocksAccepted: 0,
};

const EMPTY_DISTRIBUTION: RiskDistribution = {
  low: 0,
  medium: 0,
  high: 0,
  critical: 0,
  total: 0,
};

// ============================================================================
// QUERY OPTIONS
// ============================================================================

/**
 * Dashboard stats query (for StatsRow component).
 * Uses server-side aggregation - no client-side calculation.
 */
export function dashboardStatsQueryOptions(filters: DashboardFilters) {
  return queryOptions({
    queryKey: ["dashboardStats", filters.timeRange, filters.riskLevels, filters.actionTypes],
    queryFn: async (): Promise<DashboardStats> => {
      try {
        const response = await fetchDashboardStats(filters);
        return transformDashboardStats(response);
      } catch (error) {
        console.error("[Query] dashboardStats failed:", error);
        // Return empty state on error - UI shows "no data" rather than crashing
        return EMPTY_STATS;
      }
    },
    staleTime: STALE_TIME,
    gcTime: GC_TIME,
    ...retryConfig,
  });
}

/**
 * Risk distribution query (for RiskDistributionBar component).
 * Uses server-side aggregation.
 */
export function riskDistributionQueryOptions(filters: DashboardFilters) {
  return queryOptions({
    queryKey: ["riskDistribution", filters.timeRange, filters.riskLevels, filters.actionTypes],
    queryFn: async (): Promise<RiskDistribution> => {
      try {
        const response = await fetchRiskDistribution(filters);
        return transformRiskDistribution(response);
      } catch (error) {
        console.error("[Query] riskDistribution failed:", error);
        return EMPTY_DISTRIBUTION;
      }
    },
    staleTime: STALE_TIME,
    gcTime: GC_TIME,
    ...retryConfig,
  });
}

/**
 * File hotspots query (for HotspotsPanel component).
 * Uses server-side aggregation with GROUP BY.
 */
export function hotspotsQueryOptions(filters: Omit<DashboardFilters, "fileFilter" | "page">) {
  return queryOptions({
    queryKey: ["hotspots", filters.timeRange, filters.riskLevels, filters.actionTypes],
    queryFn: async (): Promise<FileHotspot[]> => {
      try {
        const response = await fetchFileHotspots(filters as DashboardFilters);
        return transformFileHotspots(response);
      } catch (error) {
        console.error("[Query] hotspots failed:", error);
        return [];
      }
    },
    staleTime: STALE_TIME,
    gcTime: GC_TIME,
    ...retryConfig,
  });
}

/**
 * Recent overrides query (for OverridesPanel component).
 * Server returns only 5 most recent - no client-side filtering.
 */
export function recentOverridesQueryOptions(filters: Omit<DashboardFilters, "actionTypes" | "page">) {
  return queryOptions({
    queryKey: ["recentOverrides", filters.timeRange, filters.riskLevels],
    queryFn: async (): Promise<RiskEvent[]> => {
      try {
        const response = await fetchRecentOverrides(filters as DashboardFilters);
        // Transform to RiskEvent format for consistency
        return response.overrides.map((o): RiskEvent => ({
          id: o.risk_assessment_id,
          eventType: "clearance_override",
          timestamp: new Date(o.timestamp),
          sessionId: undefined,
          repoHash: "",
          riskLevel: o.risk_level as RiskEvent["riskLevel"],
          recommendation: "block",
          actionType: "override",
          primaryFile: o.file_name,
          fileCount: 1,
          changeSummary: o.symbol_name || o.file_name,
          synthesis: "",
          signals: {},
          isOverride: true,
          overrideReason: o.override_reason,
          clearanceToken: o.token_prefix,
          symbolName: o.symbol_name,
        }));
      } catch (error) {
        console.error("[Query] recentOverrides failed:", error);
        return [];
      }
    },
    staleTime: STALE_TIME,
    gcTime: GC_TIME,
    ...retryConfig,
  });
}

/**
 * Audit log query (for AuditLogTable component).
 * Server-side pagination - returns only requested page.
 */
export function auditLogQueryOptions(filters: DashboardFilters) {
  return queryOptions({
    queryKey: ["auditLog", filters.timeRange, filters.riskLevels, filters.actionTypes, filters.fileFilter, filters.page],
    queryFn: async (): Promise<{ events: RiskEvent[]; totalCount: number }> => {
      try {
        // Fetch risk events and clearance overrides in parallel
        const [auditResponse, clearanceResponse] = await Promise.all([
          fetchAuditLog(filters),
          fetchClearanceOverrides(filters),
        ]);

        // Transform and correlate (handles orphaned clearances)
        const events = transformRiskEvents(
          { events: auditResponse.events },
          clearanceResponse
        );

        // Apply client-side action type filter (server doesn't know about correlation)
        let filteredEvents = events;
        if (filters.actionTypes.length > 0) {
          filteredEvents = events.filter(e => filters.actionTypes.includes(e.actionType));
        }

        // Apply client-side file filter
        if (filters.fileFilter) {
          const filterLower = filters.fileFilter.toLowerCase();
          filteredEvents = filteredEvents.filter(e =>
            e.primaryFile.toLowerCase().includes(filterLower)
          );
        }

        return {
          events: filteredEvents,
          totalCount: auditResponse.totalCount,
        };
      } catch (error) {
        console.error("[Query] auditLog failed:", error);
        return { events: [], totalCount: 0 };
      }
    },
    staleTime: STALE_TIME,
    gcTime: GC_TIME,
    ...retryConfig,
  });
}
```

---

## 5. Environment Variables

Add to `.env` (server-side only):

```bash
# PostHog Configuration
POSTHOG_PERSONAL_API_KEY=phx_your_personal_api_key_here
POSTHOG_PROJECT_ID=12345
```

**Security Note:** The personal API key must NEVER be exposed to the client. It's only used in the server-side API route.

---

## 6. HogQL Query Examples

### Get Risk Events for Last 7 Days

```sql
SELECT
  properties.risk_assessment_id as risk_assessment_id,
  timestamp,
  properties.session_id as session_id,
  properties.repo_hash as repo_hash,
  properties.repo_name as repo_name,
  properties.risk_level as risk_level,
  properties.recommendation as recommendation,
  properties.change_summary as change_summary,
  properties.synthesis as synthesis,
  properties.signals as signals,
  properties.file_names as file_names,
  properties.file_count as file_count
FROM events
WHERE event = 'risk_assessed'
  AND timestamp >= now() - interval 7 day
ORDER BY timestamp DESC
LIMIT 1000
```

### Get Dashboard Stats (Aggregated)

```sql
SELECT
  count(*) as total_events,
  countIf(properties.risk_level = 'high') as high_count,
  countIf(properties.risk_level = 'critical') as critical_count,
  countIf(properties.recommendation = 'block') as blocks_total
FROM events
WHERE event = 'risk_assessed'
  AND timestamp >= now() - interval 7 day
```

### Get Clearance/Override Events

```sql
SELECT
  properties.risk_assessment_id as risk_assessment_id,
  timestamp,
  properties.repo_hash as repo_hash,
  properties.repo_name as repo_name,
  properties.risk_level as risk_level,
  properties.file_name as file_name,
  properties.symbol_name as symbol_name,
  properties.token_prefix as token_prefix,
  properties.override_reason_preview as override_reason,
  properties.has_mitigation as has_mitigation,
  properties.mitigation_preview as mitigation_preview
FROM events
WHERE event = 'clearance_override'
  AND timestamp >= now() - interval 7 day
ORDER BY timestamp DESC
LIMIT 500
```

### Join Risk Events with Overrides (for verification)

```sql
SELECT
  r.properties.risk_assessment_id as risk_id,
  r.timestamp as risk_timestamp,
  r.properties.risk_level as risk_level,
  r.properties.recommendation as recommendation,
  c.timestamp as override_timestamp,
  c.properties.override_reason_preview as override_reason
FROM events r
LEFT JOIN events c
  ON r.properties.risk_assessment_id = c.properties.risk_assessment_id
  AND c.event = 'clearance_override'
WHERE r.event = 'risk_assessed'
  AND r.timestamp >= now() - interval 7 day
ORDER BY r.timestamp DESC
LIMIT 100
```

---

## 7. Implementation Phases

### Phase 1: Foundation (Day 1)
- [ ] Create PostHog types (`src/lib/posthog/types.ts`)
- [ ] Create server-side API route (`src/routes/api/posthog/query.ts`)
- [ ] Test API route with simple HogQL query
- [ ] Add environment variables

### Phase 2: Client & Transforms (Day 1-2)
- [ ] Create PostHog client (`src/lib/posthog/client.ts`)
- [ ] Create data transformers (`src/lib/posthog/transform.ts`)
- [ ] Create constants file (`src/lib/constants/dashboard.ts`)
- [ ] Unit test transformers with sample PostHog data

### Phase 3: Query Layer (Day 2)
- [ ] Create dashboard queries (`src/lib/queries/dashboard-queries.ts`)
- [ ] Wire up StatsRow component
- [ ] Wire up RiskDistributionBar component
- [ ] Wire up HotspotsPanel component
- [ ] Wire up OverridesPanel component
- [ ] Wire up AuditLogTable component

### Phase 4: Testing & Polish (Day 3)
- [ ] End-to-end testing with live PostHog data
- [ ] Error handling and loading states
- [ ] Add retry logic for failed queries
- [ ] Performance optimization (caching, deduplication)

---

## 8. Telemetry Event Requirements

For the dashboard to work properly, the MCP server needs to emit these properties:

### Event: `risk_assessed`

| Property | Required | Example | Description |
|----------|----------|---------|-------------|
| `risk_assessment_id` | **Yes** | "RA-43a9c952" | Unique ID for correlation with overrides |
| `risk_level` | **Yes** | "critical" | "low", "medium", "high", "critical" |
| `recommendation` | **Yes** | "block" | "proceed", "proceed_with_mitigation", "block" |
| `change_summary` | **Yes** | "Convert minify_code..." | Short description of the change |
| `synthesis` | **Yes** | "🔴 CRITICAL..." | Full risk explanation |
| `signals` | **Yes** | `{revert_count: 2, ...}` | Object with risk signals |
| `file_names` | **Yes** | `["minifier.py"]` | Array of affected file paths |
| `file_count` | **Yes** | 1 | Number of files affected |
| `session_id` | **Yes** | "1769314519723-..." | Session identifier |
| `repo_hash` | **Yes** | "82fc8a808582" | For filtering by repository |
| `repo_name` | No | "optimize_ai" | Human-readable repo name (for display) |
| `user_id` | No | "dd5c2e79..." | User identifier |
| `machine_id` | No | "42a361491690e763" | Machine identifier |
| `ide_type` | No | "vscode" | IDE type |

### Event: `clearance_override`

| Property | Required | Example | Description |
|----------|----------|---------|-------------|
| `risk_assessment_id` | **Yes** | "RA-43a9c952" | Must match the risk_assessed event |
| `risk_level` | **Yes** | "critical" | Risk level being overridden |
| `file_name` | **Yes** | "minifier.py" | Primary file being changed |
| `symbol_name` | No | "minify_code" | Symbol being modified |
| `token_prefix` | No | "PC-OVR-202" | Clearance token prefix |
| `override_reason_preview` | No | "User explicitly acknowledged..." | Truncated reason for override |
| `has_mitigation` | No | true | Whether mitigation was provided |
| `mitigation_preview` | No | "User must update all 26..." | Truncated mitigation steps |
| `revert_count` | No | 2 | Historical revert count |
| `dependency_count` | No | 26 | Number of dependents |
| `session_id` | **Yes** | "1769314519723-..." | Session identifier |
| `repo_hash` | **Yes** | "82fc8a808582" | Repository hash |
| `repo_name` | No | "optimize_ai" | Human-readable repo name |

### Event: `tool_executed` (for performance metrics only)

| Property | Required | Example | Description |
|----------|----------|---------|-------------|
| `tool_name` | **Yes** | "portcullis_report_risk" | Tool that was executed |
| `duration_ms` | **Yes** | 399.63 | Execution time in milliseconds |
| `success` | **Yes** | true | Whether tool succeeded |

**Note:** `tool_executed` events are NOT used for dashboard correlation - they're for performance monitoring only.

---

## 9. Error Handling

```typescript
// In query functions, wrap with try-catch
export function dashboardStatsQueryOptions(filters: DashboardFilters) {
  return queryOptions({
    queryKey: [...],
    queryFn: async () => {
      try {
        const events = await fetchDashboardEvents(filters);
        return calculateStats(events);
      } catch (error) {
        // Log error for debugging
        console.error("Failed to fetch dashboard stats:", error);
        // Return empty state rather than throwing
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
    },
    staleTime: STALE_TIME,
    retry: 2,
    retryDelay: (attemptIndex) => Math.min(1000 * 2 ** attemptIndex, 10000),
  });
}
```

---

## 10. Future Enhancements

1. **Real-time Updates**: Use PostHog's webhook or polling for live updates
2. **Multi-Repo Support**: Add repo selector dropdown, filter by repo_hash
3. **User Filtering**: Filter by user_id/machine_id once identity system is in place
4. **Date Range Picker**: Custom date ranges beyond 24h/7d/30d
5. **Export**: CSV/JSON export of audit log
6. **Aggregated Queries**: Use HogQL aggregations instead of client-side calculations for better performance at scale
