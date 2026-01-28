# Subplan 02: PostHog Types & Transform Layer

## Objective

Define TypeScript types for PostHog API responses and create transformation functions to convert PostHog events into the existing `RiskEvent` type. This layer ensures the rest of the application can use the same data structures regardless of the data source.

## Prerequisites

- [01-environment-config.md](01-environment-config.md) completed
- Understanding of PostHog HogQL response format

## Files to Create

| File | Purpose |
|------|---------|
| `src/lib/posthog/types.ts` | PostHog API response types |
| `src/lib/posthog/transform.ts` | Functions to convert PostHog → RiskEvent |
| `src/lib/posthog/queries.ts` | HogQL query builders for each dashboard query |

## Implementation Steps

### Step 1: Create PostHog Types

Create `src/lib/posthog/types.ts`:

```typescript
/**
 * TypeScript types for PostHog Query API responses.
 *
 * These types represent the raw data returned from PostHog's HogQL queries.
 * They are transformed into the application's RiskEvent type before use.
 */

/**
 * Response shape from PostHog's Query API.
 * The results are returned as a 2D array where each inner array is a row.
 */
export interface PostHogQueryResponse<T extends unknown[] = unknown[]> {
  /** The HogQL query that was executed */
  query?: string;
  /** Array of result rows, each row is an array of column values */
  results: T[];
  /** Column types (e.g., "String", "DateTime", "Int64") */
  types?: string[];
  /** Column names/aliases matching the SELECT clause */
  columns?: string[];
  /** The generated HogQL with expressions inlined */
  hogql?: string;
  /** Generated ClickHouse SQL for debugging */
  clickhouse?: string;
  /** Whether there are more results (for pagination) */
  hasMore?: boolean;
  /** Total count if requested */
  count?: number;
}

/**
 * Properties captured in a risk_assessed event.
 * Matches the telemetry from historepo_ai/src/server/risk_reporting.py
 */
export interface PostHogRiskAssessedProperties {
  risk_assessment_id: string;
  file_names: string[];
  file_count: number;
  repo_name: string | null;
  user_identifier: string;
  risk_level: "critical" | "high" | "medium" | "low";
  change_summary: string | null;
  synthesis: string | null;
  recommendation: "proceed" | "proceed_with_mitigation" | "block";
  signals: {
    revert_count?: number | null;
    oscillation_index?: number | null;
    dependent_count?: number | null;
    chestertons_fences?: number | null;
  };
  session_id: string;
  repo_hash: string;
  timestamp: number;
}

/**
 * Properties captured in a clearance_override event.
 * Matches the telemetry from historepo_ai/src/server/clearance.py
 */
export interface PostHogClearanceOverrideProperties {
  risk_assessment_id: string;
  file_name: string;
  repo_name: string | null;
  user_identifier: string;
  risk_level: "critical" | "high" | "medium" | "low";
  line_number?: number | null;
  symbol_name?: string | null;
  has_mitigation: boolean;
  mitigation_preview?: string | null;
  dependency_count?: number | null;
  revert_count?: number | null;
  token_prefix: string;
  override_reason_preview?: string | null;
  session_id: string;
  repo_hash: string;
}

/**
 * Combined row type for events query.
 * Columns: event, timestamp, properties (as JSON string)
 */
export type PostHogEventRow = [
  event: string,
  timestamp: string,
  properties: string,
];

/**
 * Row type for aggregation queries (stats, distribution).
 * Structure varies by query.
 */
export type PostHogAggregationRow = (string | number | null)[];

/**
 * Request body for PostHog Query API.
 */
export interface PostHogQueryRequest {
  query: {
    kind: "HogQLQuery";
    query: string;
  };
  name?: string;
}

/**
 * Pagination parameters for server-side pagination.
 */
export interface PostHogPaginationParams {
  limit: number;
  offset: number;
}
```

### Step 2: Create Transform Functions

Create `src/lib/posthog/transform.ts`:

```typescript
/**
 * Transform functions to convert PostHog events to application types.
 *
 * These functions handle the mapping from PostHog's event structure
 * to the RiskEvent type used throughout the dashboard.
 */

import type {
  RiskEvent,
  RiskLevel,
  Recommendation,
  ActionType,
  RiskSignals,
} from "@/types/dashboard";
import type {
  PostHogEventRow,
  PostHogRiskAssessedProperties,
  PostHogClearanceOverrideProperties,
} from "./types";

/**
 * Derives the action type from event type and recommendation.
 *
 * @param eventType - The PostHog event type
 * @param recommendation - The recommendation from risk assessment
 * @returns The derived action type
 */
function deriveActionType(
  eventType: string,
  recommendation: string
): ActionType {
  if (eventType === "clearance_override") {
    return "override";
  }
  if (recommendation === "block") {
    return "block";
  }
  return "proceed";
}

/**
 * Safely parses signals from PostHog properties.
 *
 * @param signals - Raw signals object from PostHog
 * @returns Normalized RiskSignals object
 */
function parseSignals(
  signals: PostHogRiskAssessedProperties["signals"] | undefined
): RiskSignals {
  if (!signals) {
    return {};
  }

  return {
    revertCount: signals.revert_count ?? undefined,
    oscillationIndex: signals.oscillation_index ?? undefined,
    dependentCount: signals.dependent_count ?? undefined,
    chestertonsFences: signals.chestertons_fences ?? undefined,
  };
}

/**
 * Transforms a PostHog risk_assessed event row into a RiskEvent.
 *
 * @param row - Raw row from PostHog query [event, timestamp, properties]
 * @returns Transformed RiskEvent
 */
export function transformRiskAssessedEvent(row: PostHogEventRow): RiskEvent {
  const [event, timestamp, propertiesJson] = row;
  const props = JSON.parse(propertiesJson) as PostHogRiskAssessedProperties;

  return {
    id: props.risk_assessment_id,
    eventType: "risk_assessed",
    timestamp: new Date(timestamp),
    sessionId: props.session_id,
    repoHash: props.repo_hash,
    riskLevel: props.risk_level as RiskLevel,
    recommendation: props.recommendation as Recommendation,
    actionType: deriveActionType(event, props.recommendation),
    primaryFile: props.file_names?.[0] ?? "unknown",
    fileCount: props.file_count ?? 1,
    changeSummary: props.change_summary ?? "",
    synthesis: props.synthesis ?? "",
    signals: parseSignals(props.signals),
    isOverride: false,
  };
}

/**
 * Transforms a PostHog clearance_override event row into a RiskEvent.
 *
 * @param row - Raw row from PostHog query [event, timestamp, properties]
 * @returns Transformed RiskEvent
 */
export function transformClearanceOverrideEvent(
  row: PostHogEventRow
): RiskEvent {
  const [_event, timestamp, propertiesJson] = row;
  const props = JSON.parse(
    propertiesJson
  ) as PostHogClearanceOverrideProperties;

  return {
    id: props.risk_assessment_id,
    eventType: "clearance_override",
    timestamp: new Date(timestamp),
    sessionId: props.session_id,
    repoHash: props.repo_hash,
    riskLevel: props.risk_level as RiskLevel,
    recommendation: "block", // Overrides always had a block recommendation
    actionType: "override",
    primaryFile: props.file_name ?? "unknown",
    fileCount: 1,
    changeSummary: "", // Not available in override event
    synthesis: "", // Not available in override event
    signals: {
      revertCount: props.revert_count ?? undefined,
      dependentCount: props.dependency_count ?? undefined,
    },
    isOverride: true,
    overrideReason: props.override_reason_preview,
    clearanceToken: props.token_prefix ? `${props.token_prefix}...` : undefined,
  };
}

/**
 * Transforms a mixed array of PostHog event rows into RiskEvents.
 * Handles both risk_assessed and clearance_override events.
 *
 * @param rows - Array of raw PostHog query rows
 * @returns Array of transformed RiskEvents
 */
export function transformEventRows(rows: PostHogEventRow[]): RiskEvent[] {
  return rows.map((row) => {
    const [eventType] = row;

    if (eventType === "clearance_override") {
      return transformClearanceOverrideEvent(row);
    }

    return transformRiskAssessedEvent(row);
  });
}

/**
 * Parses an ISO timestamp string from PostHog into a Date.
 * Handles various PostHog timestamp formats.
 *
 * @param timestamp - ISO timestamp string from PostHog
 * @returns JavaScript Date object
 */
export function parsePostHogTimestamp(timestamp: string): Date {
  // PostHog returns ISO 8601 format: "2026-01-27T10:30:00.000Z"
  return new Date(timestamp);
}
```

### Step 3: Create HogQL Query Builders

Create `src/lib/posthog/queries.ts`:

```typescript
/**
 * HogQL query builders for PostHog dashboard queries.
 *
 * These functions generate HogQL queries with proper filtering and pagination.
 * The queries are designed to work with PostHog's Query API.
 */

import type { DashboardFilters, TimeRange } from "@/types/dashboard";

/**
 * Converts a time range to a HogQL date expression.
 *
 * @param timeRange - The time range (24h, 7d, 30d)
 * @returns HogQL expression for the date filter
 */
function getTimeRangeExpression(timeRange: TimeRange): string {
  switch (timeRange) {
    case "24h":
      return "timestamp > now() - INTERVAL 1 DAY";
    case "7d":
      return "timestamp > now() - INTERVAL 7 DAY";
    case "30d":
      return "timestamp > now() - INTERVAL 30 DAY";
    default:
      return "timestamp > now() - INTERVAL 7 DAY";
  }
}

/**
 * Builds risk level filter for HogQL WHERE clause.
 *
 * @param riskLevels - Array of risk levels to include
 * @returns HogQL expression or empty string if no filter
 */
function getRiskLevelFilter(riskLevels: string[]): string {
  if (riskLevels.length === 0) {
    return "";
  }

  const quoted = riskLevels.map((r) => `'${r}'`).join(", ");
  return `AND properties.risk_level IN (${quoted})`;
}

/**
 * Builds action type filter for HogQL WHERE clause.
 * Maps action types to event types and recommendations.
 *
 * @param actionTypes - Array of action types to include
 * @returns HogQL expression or empty string if no filter
 */
function getActionTypeFilter(actionTypes: string[]): string {
  if (actionTypes.length === 0) {
    return "";
  }

  const conditions: string[] = [];

  if (actionTypes.includes("override")) {
    conditions.push("event = 'clearance_override'");
  }
  if (actionTypes.includes("block")) {
    conditions.push(
      "(event = 'risk_assessed' AND properties.recommendation = 'block')"
    );
  }
  if (actionTypes.includes("proceed")) {
    conditions.push(
      "(event = 'risk_assessed' AND properties.recommendation IN ('proceed', 'proceed_with_mitigation'))"
    );
  }

  return conditions.length > 0 ? `AND (${conditions.join(" OR ")})` : "";
}

/**
 * Builds file filter for HogQL WHERE clause.
 *
 * @param fileFilter - File path substring to match
 * @returns HogQL expression or empty string if no filter
 */
function getFileFilter(fileFilter?: string): string {
  if (!fileFilter) {
    return "";
  }

  // Escape single quotes in the filter
  const escaped = fileFilter.replace(/'/g, "''");
  return `AND (
    arrayExists(f -> f LIKE '%${escaped}%', properties.file_names)
    OR properties.file_name LIKE '%${escaped}%'
  )`;
}

/**
 * Builds the HogQL query for fetching audit log events.
 *
 * @param filters - Dashboard filters
 * @param limit - Number of rows to fetch
 * @param offset - Number of rows to skip
 * @returns HogQL query string
 */
export function buildAuditLogQuery(
  filters: DashboardFilters,
  limit: number,
  offset: number
): string {
  const timeFilter = getTimeRangeExpression(filters.timeRange);
  const riskFilter = getRiskLevelFilter(filters.riskLevels);
  const actionFilter = getActionTypeFilter(filters.actionTypes);
  const fileFilter = getFileFilter(filters.fileFilter);

  return `
    SELECT
      event,
      timestamp,
      properties
    FROM events
    WHERE event IN ('risk_assessed', 'clearance_override')
      AND ${timeFilter}
      ${riskFilter}
      ${actionFilter}
      ${fileFilter}
    ORDER BY timestamp DESC
    LIMIT ${limit}
    OFFSET ${offset}
  `;
}

/**
 * Builds the HogQL query for counting total events (for pagination).
 *
 * @param filters - Dashboard filters
 * @returns HogQL query string
 */
export function buildAuditLogCountQuery(filters: DashboardFilters): string {
  const timeFilter = getTimeRangeExpression(filters.timeRange);
  const riskFilter = getRiskLevelFilter(filters.riskLevels);
  const actionFilter = getActionTypeFilter(filters.actionTypes);
  const fileFilter = getFileFilter(filters.fileFilter);

  return `
    SELECT count() as total
    FROM events
    WHERE event IN ('risk_assessed', 'clearance_override')
      AND ${timeFilter}
      ${riskFilter}
      ${actionFilter}
      ${fileFilter}
  `;
}

/**
 * Builds the HogQL query for dashboard stats.
 *
 * @param filters - Dashboard filters (page ignored)
 * @returns HogQL query string
 */
export function buildStatsQuery(
  filters: Omit<DashboardFilters, "page">
): string {
  const timeFilter = getTimeRangeExpression(filters.timeRange);
  const riskFilter = getRiskLevelFilter(filters.riskLevels);
  const actionFilter = getActionTypeFilter(filters.actionTypes);
  const fileFilter = getFileFilter(filters.fileFilter);

  return `
    SELECT
      count() as total_events,
      countIf(event = 'clearance_override') as override_count,
      countIf(event = 'risk_assessed' AND properties.recommendation = 'block') as block_count,
      countIf(properties.risk_level = 'high') as high_count,
      countIf(properties.risk_level = 'critical') as critical_count
    FROM events
    WHERE event IN ('risk_assessed', 'clearance_override')
      AND ${timeFilter}
      ${riskFilter}
      ${actionFilter}
      ${fileFilter}
  `;
}

/**
 * Builds the HogQL query for risk distribution.
 *
 * @param filters - Dashboard filters (page ignored)
 * @returns HogQL query string
 */
export function buildRiskDistributionQuery(
  filters: Omit<DashboardFilters, "page">
): string {
  const timeFilter = getTimeRangeExpression(filters.timeRange);
  const riskFilter = getRiskLevelFilter(filters.riskLevels);
  const actionFilter = getActionTypeFilter(filters.actionTypes);
  const fileFilter = getFileFilter(filters.fileFilter);

  return `
    SELECT
      properties.risk_level as risk_level,
      count() as count
    FROM events
    WHERE event IN ('risk_assessed', 'clearance_override')
      AND ${timeFilter}
      ${riskFilter}
      ${actionFilter}
      ${fileFilter}
    GROUP BY properties.risk_level
  `;
}

/**
 * Builds the HogQL query for file hotspots.
 *
 * @param filters - Dashboard filters (page ignored)
 * @param limit - Max number of hotspots to return
 * @returns HogQL query string
 */
export function buildHotspotsQuery(
  filters: Omit<DashboardFilters, "page">,
  limit: number = 10
): string {
  const timeFilter = getTimeRangeExpression(filters.timeRange);
  const riskFilter = getRiskLevelFilter(filters.riskLevels);
  const actionFilter = getActionTypeFilter(filters.actionTypes);

  // Note: file_names is an array for risk_assessed, file_name is string for override
  // We use arrayJoin to flatten file_names arrays
  return `
    SELECT
      file_name,
      count() as total_events,
      countIf(properties.risk_level IN ('high', 'critical')) as high_critical_count
    FROM (
      SELECT
        arrayJoin(properties.file_names) as file_name,
        properties
      FROM events
      WHERE event = 'risk_assessed'
        AND ${timeFilter}
        ${riskFilter}
        ${actionFilter}
      UNION ALL
      SELECT
        properties.file_name as file_name,
        properties
      FROM events
      WHERE event = 'clearance_override'
        AND ${timeFilter}
        ${riskFilter}
        ${actionFilter}
    )
    GROUP BY file_name
    ORDER BY high_critical_count DESC, total_events DESC
    LIMIT ${limit}
  `;
}

/**
 * Builds the HogQL query for recent overrides.
 *
 * @param filters - Dashboard filters (page ignored)
 * @param limit - Max number of overrides to return
 * @returns HogQL query string
 */
export function buildRecentOverridesQuery(
  filters: Omit<DashboardFilters, "page">,
  limit: number = 5
): string {
  const timeFilter = getTimeRangeExpression(filters.timeRange);
  const riskFilter = getRiskLevelFilter(filters.riskLevels);
  const fileFilter = getFileFilter(filters.fileFilter);

  return `
    SELECT
      event,
      timestamp,
      properties
    FROM events
    WHERE event = 'clearance_override'
      AND ${timeFilter}
      ${riskFilter}
      ${fileFilter}
    ORDER BY timestamp DESC
    LIMIT ${limit}
  `;
}
```

## Agent Prompt

```
Create the PostHog types and transformation layer for the Portcullis dashboard:

1. Create `src/lib/posthog/types.ts` with:
   - PostHogQueryResponse<T> - generic response shape from Query API
   - PostHogRiskAssessedProperties - properties for risk_assessed events
   - PostHogClearanceOverrideProperties - properties for clearance_override events
   - PostHogEventRow - tuple type for [event, timestamp, properties]
   - PostHogQueryRequest - request body type
   - PostHogPaginationParams - pagination parameters

2. Create `src/lib/posthog/transform.ts` with:
   - transformRiskAssessedEvent(row) - converts risk_assessed row to RiskEvent
   - transformClearanceOverrideEvent(row) - converts override row to RiskEvent
   - transformEventRows(rows) - batch transforms mixed event rows
   - parsePostHogTimestamp(timestamp) - parses ISO string to Date
   - Helper functions: deriveActionType(), parseSignals()

3. Create `src/lib/posthog/queries.ts` with HogQL query builders:
   - buildAuditLogQuery(filters, limit, offset)
   - buildAuditLogCountQuery(filters)
   - buildStatsQuery(filters)
   - buildRiskDistributionQuery(filters)
   - buildHotspotsQuery(filters, limit)
   - buildRecentOverridesQuery(filters, limit)
   - Helper functions: getTimeRangeExpression(), getRiskLevelFilter(), etc.

Use the PostHog event structure from historepo_ai:
- risk_assessed: file_names[], risk_level, recommendation, signals, change_summary, synthesis
- clearance_override: file_name, risk_level, override_reason_preview, token_prefix

All functions must have TSDoc comments. Import types from @/types/dashboard.
```

## Validation Steps

### 1. TypeScript Compilation

```bash
pnpm exec tsc --noEmit
```

Expected: No type errors.

### 2. Transform Function Unit Test

Create a temporary test to verify transformations:

```typescript
// Quick test in Node REPL or temporary file
const mockRiskRow = [
  "risk_assessed",
  "2026-01-27T10:30:00.000Z",
  JSON.stringify({
    risk_assessment_id: "RA-12345678",
    file_names: ["src/auth.py"],
    file_count: 1,
    risk_level: "high",
    recommendation: "block",
    signals: { revert_count: 2, oscillation_index: 0.8 },
    change_summary: "Test change",
    synthesis: "Test synthesis",
    session_id: "sess123",
    repo_hash: "abc123",
  }),
];

const event = transformRiskAssessedEvent(mockRiskRow);
console.log("Transformed event:", event);
console.assert(event.id === "RA-12345678", "ID should match");
console.assert(event.riskLevel === "high", "Risk level should match");
console.assert(event.actionType === "block", "Action type should be block");
console.assert(event.isOverride === false, "Should not be override");
```

### 3. Query Builder Output Check

```typescript
// Verify query output
const filters = {
  timeRange: "7d",
  riskLevels: ["high", "critical"],
  actionTypes: [],
  page: 1,
};

const query = buildAuditLogQuery(filters, 25, 0);
console.log("Generated HogQL:", query);

// Should contain:
// - SELECT event, timestamp, properties
// - FROM events
// - WHERE event IN ('risk_assessed', 'clearance_override')
// - AND timestamp > now() - INTERVAL 7 DAY
// - AND properties.risk_level IN ('high', 'critical')
// - ORDER BY timestamp DESC
// - LIMIT 25 OFFSET 0
```

### 4. Biome Lint Check

```bash
pnpm exec biome check src/lib/posthog/
```

Expected: No lint errors (may need formatting).

## Commit Message

```
feat(posthog): add types and transform layer for PostHog events

- Add PostHogQueryResponse and event property types
- Create transform functions for risk_assessed and clearance_override
- Add HogQL query builders for all dashboard queries
- Support server-side pagination with LIMIT/OFFSET

The transform layer converts PostHog's event format to the existing
RiskEvent type, ensuring dashboard components work unchanged.
```

## Next Steps

After validation and commit, proceed to [03-server-functions.md](03-server-functions.md) to create the TanStack Start server functions that call PostHog.
