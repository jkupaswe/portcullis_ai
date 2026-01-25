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

### 4.1 Server-Side API Route

**File: `src/routes/api/posthog/query.ts`**

```typescript
import { createAPIFileRoute } from "@tanstack/react-start/api";
import { z } from "zod";

const POSTHOG_API_KEY = process.env.POSTHOG_PERSONAL_API_KEY;
const POSTHOG_PROJECT_ID = process.env.POSTHOG_PROJECT_ID;
const POSTHOG_HOST = "https://us.posthog.com";

// Request validation schema
const queryRequestSchema = z.object({
  query: z.string(),  // HogQL query
  variables: z.record(z.unknown()).optional(),
});

export const Route = createAPIFileRoute("/api/posthog/query")({
  POST: async ({ request }) => {
    // Validate API key is configured
    if (!POSTHOG_API_KEY || !POSTHOG_PROJECT_ID) {
      return new Response(
        JSON.stringify({ error: "PostHog not configured" }),
        { status: 500 }
      );
    }

    // Parse and validate request body
    const body = await request.json();
    const parsed = queryRequestSchema.safeParse(body);
    if (!parsed.success) {
      return new Response(
        JSON.stringify({ error: "Invalid request", details: parsed.error }),
        { status: 400 }
      );
    }

    // Execute query against PostHog
    const response = await fetch(
      `${POSTHOG_HOST}/api/projects/${POSTHOG_PROJECT_ID}/query`,
      {
        method: "POST",
        headers: {
          "Authorization": `Bearer ${POSTHOG_API_KEY}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          query: {
            kind: "HogQLQuery",
            query: parsed.data.query,
          },
        }),
      }
    );

    if (!response.ok) {
      const error = await response.text();
      return new Response(
        JSON.stringify({ error: "PostHog query failed", details: error }),
        { status: response.status }
      );
    }

    const data = await response.json();
    return new Response(JSON.stringify(data), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  },
});
```

### 4.2 PostHog Client

**File: `src/lib/posthog/client.ts`**

```typescript
import type { PostHogQueryResponse, RiskAssessedEvent } from "./types";

/**
 * Execute a HogQL query via our server-side API route.
 * The API route holds the PostHog API key securely.
 */
export async function executePostHogQuery(
  query: string
): Promise<PostHogQueryResponse> {
  const response = await fetch("/api/posthog/query", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query }),
  });

  if (!response.ok) {
    const error = await response.json();
    throw new Error(error.details || error.error || "Query failed");
  }

  return response.json();
}

/**
 * Build time range filter for HogQL queries.
 */
export function buildTimeRangeFilter(timeRange: "24h" | "7d" | "30d"): string {
  const hours = timeRange === "24h" ? 24 : timeRange === "7d" ? 168 : 720;
  return `timestamp >= now() - interval ${hours} hour`;
}

/**
 * Fetch risk_assessed events with filters.
 */
export async function fetchRiskEvents(filters: {
  timeRange: "24h" | "7d" | "30d";
  riskLevels?: string[];
  repoHash?: string;
}): Promise<RiskAssessedEvent[]> {
  const timeFilter = buildTimeRangeFilter(filters.timeRange);

  let riskFilter = "";
  if (filters.riskLevels && filters.riskLevels.length > 0) {
    const levels = filters.riskLevels.map(l => `'${l}'`).join(", ");
    riskFilter = `AND properties.risk_level IN (${levels})`;
  }

  let repoFilter = "";
  if (filters.repoHash) {
    repoFilter = `AND properties.repo_hash = '${filters.repoHash}'`;
  }

  const query = `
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
      properties.machine_id as machine_id,
      properties.ide_type as ide_type
    FROM events
    WHERE event = 'risk_assessed'
      AND ${timeFilter}
      ${riskFilter}
      ${repoFilter}
    ORDER BY timestamp DESC
    LIMIT 1000
  `;

  const response = await executePostHogQuery(query);
  return transformPostHogResults(response);
}

/**
 * Fetch clearance_override events to correlate with risk events.
 * Uses risk_assessment_id for direct correlation (e.g., "RA-43a9c952").
 */
export async function fetchClearanceEvents(filters: {
  timeRange: "24h" | "7d" | "30d";
  repoHash?: string;
}): Promise<ClearanceOverrideEvent[]> {
  const timeFilter = buildTimeRangeFilter(filters.timeRange);

  let repoFilter = "";
  if (filters.repoHash) {
    repoFilter = `AND properties.repo_hash = '${filters.repoHash}'`;
  }

  const query = `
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
      properties.dependency_count as dependency_count,
      properties.user_id as user_id,
      properties.machine_id as machine_id
    FROM events
    WHERE event = 'clearance_override'
      AND ${timeFilter}
      ${repoFilter}
    ORDER BY timestamp DESC
    LIMIT 500
  `;

  const response = await executePostHogQuery(query);
  return transformClearanceResults(response);
}
```

### 4.3 Data Transformer

**File: `src/lib/posthog/transform.ts`**

```typescript
import type { RiskEvent, RiskSignals, ActionType } from "@/types/dashboard";
import type { RiskAssessedEvent, ClearanceOverrideEvent } from "./types";

/**
 * Transform PostHog risk_assessed events to dashboard RiskEvent type.
 * Correlates with clearance_override events using risk_assessment_id.
 */
export function transformToRiskEvents(
  riskEvents: RiskAssessedEvent[],
  clearanceEvents: ClearanceOverrideEvent[]
): RiskEvent[] {
  // Build lookup of clearances by risk_assessment_id for direct correlation
  const clearanceByRiskId = new Map<string, ClearanceOverrideEvent>();
  for (const clearance of clearanceEvents) {
    if (clearance.risk_assessment_id) {
      clearanceByRiskId.set(clearance.risk_assessment_id, clearance);
    }
  }

  return riskEvents.map((event): RiskEvent => {
    // Check if there's a matching clearance_override event
    const clearance = event.risk_assessment_id
      ? clearanceByRiskId.get(event.risk_assessment_id)
      : undefined;

    const isOverride = !!clearance;
    const wasBlocked = event.recommendation === "block";

    // Determine final action type
    let actionType: ActionType;
    if (isOverride) {
      actionType = "override";
    } else if (wasBlocked) {
      actionType = "block";
    } else {
      actionType = "proceed";
    }

    // Transform signals (handle snake_case to camelCase)
    const signals: RiskSignals = {};
    if (event.signals) {
      if (event.signals.revert_count != null) {
        signals.revertCount = event.signals.revert_count;
      }
      if (event.signals.oscillation_index != null) {
        signals.oscillationIndex = event.signals.oscillation_index;
      }
      if (event.signals.dependent_count != null) {
        signals.dependentCount = event.signals.dependent_count;
      }
      if (event.signals.chestertons_fences != null) {
        signals.chestertonsFences = event.signals.chestertons_fences;
      }
    }

    return {
      id: event.risk_assessment_id || event.id,
      eventType: isOverride ? "clearance_override" : "risk_assessed",
      timestamp: new Date(event.timestamp),
      sessionId: event.session_id,
      repoHash: event.repo_hash,
      repoName: event.repo_name,
      riskLevel: event.risk_level as RiskEvent["riskLevel"],
      recommendation: event.recommendation as RiskEvent["recommendation"],
      actionType,
      primaryFile: clearance?.file_name || event.file_names?.[0] || "unknown",
      fileCount: event.file_count || 1,
      changeSummary: event.change_summary || "",
      synthesis: event.synthesis || "",
      signals,
      isOverride,
      overrideReason: clearance?.override_reason,
      clearanceToken: clearance?.token_prefix,
      hasMitigation: clearance?.has_mitigation,
      mitigationPreview: clearance?.mitigation_preview,
      symbolName: clearance?.symbol_name,
    };
  });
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

### 4.4 TanStack Query Options

**File: `src/lib/queries/dashboard-queries.ts`**

```typescript
import { queryOptions } from "@tanstack/react-query";
import { fetchRiskEvents, fetchClearanceEvents } from "@/lib/posthog/client";
import {
  transformToRiskEvents,
  calculateStats,
  calculateRiskDistribution,
  calculateHotspots,
} from "@/lib/posthog/transform";
import type { DashboardFilters, RiskEvent } from "@/types/dashboard";

const STALE_TIME = 60_000; // 1 minute
const AUDIT_LOG_PAGE_SIZE = 10;

/**
 * Fetch and transform all risk events for the dashboard.
 * This is the base query that other queries derive from.
 */
async function fetchDashboardEvents(filters: DashboardFilters): Promise<RiskEvent[]> {
  // Fetch both risk and clearance events in parallel
  const [riskEvents, clearanceEvents] = await Promise.all([
    fetchRiskEvents({
      timeRange: filters.timeRange,
      riskLevels: filters.riskLevels.length > 0 ? filters.riskLevels : undefined,
    }),
    fetchClearanceEvents({
      timeRange: filters.timeRange,
    }),
  ]);

  // Transform and correlate
  let events = transformToRiskEvents(riskEvents, clearanceEvents);

  // Apply action type filter
  if (filters.actionTypes.length > 0) {
    events = events.filter(e => filters.actionTypes.includes(e.actionType));
  }

  // Apply file filter
  if (filters.fileFilter) {
    events = events.filter(e =>
      e.primaryFile.toLowerCase().includes(filters.fileFilter!.toLowerCase())
    );
  }

  return events;
}

/**
 * Dashboard stats query (for StatsRow component).
 */
export function dashboardStatsQueryOptions(filters: DashboardFilters) {
  return queryOptions({
    queryKey: ["dashboardStats", filters.timeRange, filters.riskLevels, filters.actionTypes, filters.fileFilter],
    queryFn: async () => {
      const events = await fetchDashboardEvents(filters);
      return calculateStats(events);
    },
    staleTime: STALE_TIME,
  });
}

/**
 * Risk distribution query (for RiskDistributionBar component).
 */
export function riskDistributionQueryOptions(filters: DashboardFilters) {
  return queryOptions({
    queryKey: ["riskDistribution", filters.timeRange, filters.riskLevels, filters.actionTypes, filters.fileFilter],
    queryFn: async () => {
      const events = await fetchDashboardEvents(filters);
      return calculateRiskDistribution(events);
    },
    staleTime: STALE_TIME,
  });
}

/**
 * File hotspots query (for HotspotsPanel component).
 * Note: Does NOT apply fileFilter (shows all files to enable navigation).
 */
export function hotspotsQueryOptions(filters: Omit<DashboardFilters, "fileFilter" | "page">) {
  return queryOptions({
    queryKey: ["hotspots", filters.timeRange, filters.riskLevels, filters.actionTypes],
    queryFn: async () => {
      const events = await fetchDashboardEvents({
        ...filters,
        fileFilter: undefined,
        page: 1,
      });
      return calculateHotspots(events);
    },
    staleTime: STALE_TIME,
  });
}

/**
 * Recent overrides query (for OverridesPanel component).
 * Note: Does NOT apply actionTypes filter (always shows overrides).
 */
export function recentOverridesQueryOptions(filters: Omit<DashboardFilters, "actionTypes" | "page">) {
  return queryOptions({
    queryKey: ["recentOverrides", filters.timeRange, filters.riskLevels, filters.fileFilter],
    queryFn: async () => {
      const events = await fetchDashboardEvents({
        ...filters,
        actionTypes: [],
        page: 1,
      });
      return events
        .filter(e => e.isOverride)
        .sort((a, b) => b.timestamp.getTime() - a.timestamp.getTime())
        .slice(0, 5);
    },
    staleTime: STALE_TIME,
  });
}

/**
 * Audit log query (for AuditLogTable component).
 * Returns paginated results with total count.
 */
export function auditLogQueryOptions(filters: DashboardFilters) {
  return queryOptions({
    queryKey: ["auditLog", filters.timeRange, filters.riskLevels, filters.actionTypes, filters.fileFilter, filters.page],
    queryFn: async () => {
      const events = await fetchDashboardEvents(filters);

      // Sort by timestamp descending
      const sorted = events.sort((a, b) =>
        b.timestamp.getTime() - a.timestamp.getTime()
      );

      // Paginate
      const start = (filters.page - 1) * AUDIT_LOG_PAGE_SIZE;
      const end = start + AUDIT_LOG_PAGE_SIZE;

      return {
        events: sorted.slice(start, end),
        totalCount: sorted.length,
      };
    },
    staleTime: STALE_TIME,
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
