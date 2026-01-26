# Step 04: Data Layer

## Objective

Create the data layer with Drizzle schema types, mock event fixtures, and TanStack Query hooks for fetching dashboard data.

## Architecture

```
src/
├── db/
│   └── schema.ts              # Drizzle schema (updated with risk events)
├── data/
│   └── mock-events.ts         # Static fixture data (60 events)
├── lib/
│   ├── constants/
│   │   └── dashboard.ts       # Color constants, limits, etc.
│   └── queries/
│       └── dashboard-queries.ts  # TanStack Query queryOptions
├── types/
│   └── dashboard.ts           # TypeScript types derived from schema
```

## Implementation

### 1. Constants (`src/lib/constants/dashboard.ts`)

```typescript
/**
 * Color configuration for risk levels throughout the dashboard.
 * Each level has background, text, and fill (for charts) variants.
 */
export const RISK_LEVEL_COLORS = {
  low: {
    background: "bg-green-100 dark:bg-green-950",
    text: "text-green-800 dark:text-green-200",
    border: "border-green-200 dark:border-green-800",
    fill: "#22c55e",
    emoji: "🟢",
  },
  medium: {
    background: "bg-yellow-100 dark:bg-yellow-950",
    text: "text-yellow-800 dark:text-yellow-200",
    border: "border-yellow-200 dark:border-yellow-800",
    fill: "#eab308",
    emoji: "🟡",
  },
  high: {
    background: "bg-orange-100 dark:bg-orange-950",
    text: "text-orange-800 dark:text-orange-200",
    border: "border-orange-200 dark:border-orange-800",
    fill: "#f97316",
    emoji: "🟠",
  },
  critical: {
    background: "bg-red-100 dark:bg-red-950",
    text: "text-red-800 dark:text-red-200",
    border: "border-red-200 dark:border-red-800",
    fill: "#ef4444",
    emoji: "🔴",
  },
} as const;

/**
 * Color configuration for action types (rows in audit log).
 * OVERRIDE uses blue to distinguish from risk colors.
 */
export const ACTION_TYPE_COLORS = {
  proceed: {
    background: "bg-transparent",
    text: "text-foreground",
    border: "border-border",
  },
  block: {
    background: "bg-red-50 dark:bg-red-950/50",
    text: "text-red-800 dark:text-red-200",
    border: "border-red-200 dark:border-red-800",
  },
  override: {
    background: "bg-blue-50 dark:bg-blue-950/50",
    text: "text-blue-800 dark:text-blue-200",
    border: "border-blue-200 dark:border-blue-800",
  },
} as const;

/**
 * Hotspot status thresholds and display configuration.
 * Files are categorized based on HIGH/CRITICAL event count.
 */
export const HOTSPOT_STATUS = {
  hot: {
    minEvents: 3,
    emoji: "🔥",
    label: "Hot",
  },
  warm: {
    minEvents: 1,
    emoji: "⚠️",
    label: "Warm",
  },
  stable: {
    minEvents: 0,
    emoji: "✓",
    label: "Stable",
  },
} as const;

/** Number of items to display per page in the audit log */
export const AUDIT_LOG_PAGE_SIZE = 25;

/** Maximum number of recent overrides to show in the panel */
export const RECENT_OVERRIDES_LIMIT = 5;

/** Available time range filter options */
export const TIME_RANGE_OPTIONS = [
  { value: "24h", label: "Last 24 hours" },
  { value: "7d", label: "Last 7 days" },
  { value: "30d", label: "Last 30 days" },
] as const;

export type TimeRange = (typeof TIME_RANGE_OPTIONS)[number]["value"];
```

### 2. Types (`src/types/dashboard.ts`)

```typescript
import type { RISK_LEVEL_COLORS, ACTION_TYPE_COLORS, TimeRange } from "@/lib/constants/dashboard";

/** Valid risk level values */
export type RiskLevel = keyof typeof RISK_LEVEL_COLORS;

/** Valid action type values */
export type ActionType = keyof typeof ACTION_TYPE_COLORS;

/** Valid recommendation values from the agent */
export type Recommendation = "proceed" | "proceed_with_mitigation" | "block";

/**
 * Signal metrics from temporal analysis tools.
 * All fields are optional as not every analysis produces all signals.
 */
export interface RiskSignals {
  /** Number of times this code has been reverted */
  revertCount?: number;
  /** Oscillation index (0-1) indicating code churn */
  oscillationIndex?: number;
  /** Number of files that depend on this code */
  dependentCount?: number;
  /** Chesterton's fence score indicating protected code patterns */
  chestertonsFences?: number;
}

/**
 * A single risk assessment or override event from telemetry.
 * This is the core data structure displayed in the audit log.
 */
export interface RiskEvent {
  /** Unique identifier for the event */
  id: string;
  /** Type of event: risk assessment or clearance override */
  eventType: "risk_assessed" | "clearance_override";
  /** When the event occurred */
  timestamp: Date;
  /** Session identifier for correlating events */
  sessionId?: string;
  /** Hashed repository identifier */
  repoHash: string;
  /** The assessed risk level */
  riskLevel: RiskLevel;
  /** Agent's recommendation based on analysis */
  recommendation: Recommendation;
  /** Derived action: proceed, block, or override */
  actionType: ActionType;
  /** Primary file affected (readable path for mock, hashed in production) */
  primaryFile: string;
  /** Total number of files in this change */
  fileCount: number;
  /** Brief description of the change */
  changeSummary: string;
  /** Full synthesis explanation from the agent */
  synthesis: string;
  /** Temporal analysis signals */
  signals: RiskSignals;
  /** Whether this event is an override */
  isOverride: boolean;
  /** Developer's justification for override (only for overrides) */
  overrideReason?: string;
  /** Clearance token (only for overrides) */
  clearanceToken?: string;
}

/**
 * Aggregated statistics for the summary cards.
 */
export interface DashboardStats {
  /** Total number of changes analyzed in the time period */
  changesAnalyzed: number;
  /** Percentage of blocks that were overridden */
  overrideRate: number;
  /** Number of blocks that were overridden */
  overridesCount: number;
  /** Total number of blocked changes */
  blocksTotal: number;
  /** Count of HIGH risk events */
  highCount: number;
  /** Count of CRITICAL risk events */
  criticalCount: number;
  /** Number of blocks that were accepted (not overridden) */
  blocksAccepted: number;
}

/**
 * Risk distribution for the chart.
 */
export interface RiskDistribution {
  low: number;
  medium: number;
  high: number;
  critical: number;
  total: number;
}

/**
 * A file's hotspot status based on event history.
 */
export interface FileHotspot {
  /** File path (readable for mock) */
  filePath: string;
  /** Count of HIGH/CRITICAL events for this file */
  highCriticalCount: number;
  /** Total events for this file */
  totalEvents: number;
  /** Derived status: hot, warm, or stable */
  status: "hot" | "warm" | "stable";
}

/**
 * Search/filter parameters for the dashboard.
 * These are serialized to URL search params.
 */
export interface DashboardFilters {
  /** Time range to filter events */
  timeRange: TimeRange;
  /** Risk levels to include (empty = all) */
  riskLevels: RiskLevel[];
  /** Action types to include (empty = all) */
  actionTypes: ActionType[];
  /** File path to filter by */
  fileFilter?: string;
  /** Current page number (1-indexed) */
  page: number;
}
```

### 3. Mock Events (`src/data/mock-events.ts`)

```typescript
import type { RiskEvent } from "@/types/dashboard";

/**
 * Sample file paths for mock data.
 * Using readable paths since this is for internal pilot.
 */
const SAMPLE_FILES = [
  "src/services/scip_service.py",
  "src/server/clearance.py",
  "src/services/git_service.py",
  "src/server/handlers.py",
  "src/utils/config.py",
  "src/models/schemas.py",
  "src/services/analysis_service.py",
  "src/telemetry/collector.py",
] as const;

/**
 * Sample synthesis messages for mock events.
 */
const SAMPLE_SYNTHESES = [
  "2 reverts + oscillation 0.80 + 4 dependents = high coupling risk",
  "Stable history, no reverts in 90 days, low dependency count",
  "3 dependents, recent test coverage added, proceed with monitoring",
  "High oscillation index (0.75) indicates unstable code pattern",
  "Critical function with 12 dependents, requires thorough review",
  "Low risk: isolated utility function with comprehensive tests",
  "Medium risk: 2 dependents, last modified 45 days ago",
  "Chesterton's fence score 73: protected pattern detected",
];

/**
 * Sample override reasons for mock data.
 */
const SAMPLE_OVERRIDE_REASONS = [
  "Martin approved for MVP deadline",
  "Emergency fix for PROD-123, post-mortem scheduled",
  "Discussed in architecture review, approved by tech lead",
  "Test coverage added in follow-up PR, safe to proceed",
  "Refactoring tracked in TECH-456, incremental approach approved",
];

/**
 * Generates a deterministic mock event based on index.
 * This ensures consistent data across renders.
 * 
 * @param index - The index used to generate deterministic values
 * @returns A complete RiskEvent object
 */
function generateMockEvent(index: number): RiskEvent {
  const isOverride = index % 7 === 0; // ~14% override rate
  const riskLevels: Array<RiskEvent["riskLevel"]> = ["low", "medium", "high", "critical"];
  const riskIndex = index % 10 < 6 ? 0 : index % 10 < 8 ? 1 : index % 10 < 9 ? 2 : 3;
  const riskLevel = riskLevels[riskIndex];
  
  const isHighRisk = riskLevel === "high" || riskLevel === "critical";
  const recommendation: RiskEvent["recommendation"] = 
    isHighRisk ? "block" : index % 3 === 0 ? "proceed_with_mitigation" : "proceed";
  
  const actionType: RiskEvent["actionType"] = 
    isOverride ? "override" : recommendation === "block" ? "block" : "proceed";

  // Generate timestamp within last 30 days
  const daysAgo = Math.floor(index / 3);
  const hoursOffset = (index % 24);
  const timestamp = new Date();
  timestamp.setDate(timestamp.getDate() - daysAgo);
  timestamp.setHours(9 + hoursOffset % 10, (index * 17) % 60, 0, 0);

  return {
    id: `evt-${String(index).padStart(4, "0")}`,
    eventType: isOverride ? "clearance_override" : "risk_assessed",
    timestamp,
    sessionId: `session-${Math.floor(index / 5)}`,
    repoHash: "abc123def456",
    riskLevel,
    recommendation,
    actionType,
    primaryFile: SAMPLE_FILES[index % SAMPLE_FILES.length],
    fileCount: 1 + (index % 3),
    changeSummary: `Update ${SAMPLE_FILES[index % SAMPLE_FILES.length].split("/").pop()}`,
    synthesis: SAMPLE_SYNTHESES[index % SAMPLE_SYNTHESES.length],
    signals: {
      revertCount: isHighRisk ? 2 + (index % 3) : index % 2,
      oscillationIndex: isHighRisk ? 0.7 + (index % 3) * 0.1 : 0.2 + (index % 5) * 0.1,
      dependentCount: 1 + (index % 8),
      chestertonsFences: isHighRisk ? 60 + (index % 40) : 20 + (index % 30),
    },
    isOverride,
    overrideReason: isOverride ? SAMPLE_OVERRIDE_REASONS[index % SAMPLE_OVERRIDE_REASONS.length] : undefined,
    clearanceToken: isOverride ? `PC-OVR-20260120-${String(index).padStart(6, "0")}` : undefined,
  };
}

/**
 * Static array of mock events for dashboard development.
 * Contains 60 events spanning the last 30 days.
 */
export const MOCK_EVENTS: RiskEvent[] = Array.from(
  { length: 60 },
  (_, i) => generateMockEvent(i)
);
```

### 4. Query Functions (`src/lib/queries/dashboard-queries.ts`)

```typescript
import { queryOptions } from "@tanstack/react-query";

import { MOCK_EVENTS } from "@/data/mock-events";
import { AUDIT_LOG_PAGE_SIZE, RECENT_OVERRIDES_LIMIT } from "@/lib/constants/dashboard";
import type {
  DashboardFilters,
  DashboardStats,
  FileHotspot,
  RiskDistribution,
  RiskEvent,
} from "@/types/dashboard";

/**
 * Calculates the milliseconds for a given time range.
 * @param timeRange - The time range string ("24h", "7d", or "30d")
 * @returns The number of milliseconds for that time range
 */
function getTimeRangeMs(timeRange: string): number {
  const HOUR_MS = 60 * 60 * 1000;
  const DAY_MS = 24 * HOUR_MS;
  
  switch (timeRange) {
    case "24h":
      return DAY_MS;
    case "7d":
      return 7 * DAY_MS;
    case "30d":
      return 30 * DAY_MS;
    default:
      return 7 * DAY_MS;
  }
}

/**
 * Filters events based on the provided dashboard filters.
 * @param events - Array of events to filter
 * @param filters - Filter criteria
 * @returns Filtered events array
 */
function filterEvents(events: RiskEvent[], filters: DashboardFilters): RiskEvent[] {
  const now = new Date();
  const timeRangeMs = getTimeRangeMs(filters.timeRange);

  return events.filter((event) => {
    // Time range filter
    const eventTime = event.timestamp.getTime();
    if (now.getTime() - eventTime > timeRangeMs) {
      return false;
    }

    // Risk level filter
    if (filters.riskLevels.length > 0 && !filters.riskLevels.includes(event.riskLevel)) {
      return false;
    }

    // Action type filter
    if (filters.actionTypes.length > 0 && !filters.actionTypes.includes(event.actionType)) {
      return false;
    }

    // File filter
    if (filters.fileFilter && !event.primaryFile.includes(filters.fileFilter)) {
      return false;
    }

    return true;
  });
}

/** Simulated network delay in milliseconds for mock data fetching */
const MOCK_NETWORK_DELAY_MS = 300;

/** Cache duration for query results in milliseconds */
const QUERY_STALE_TIME_MS = 60 * 1000; // 1 minute

/**
 * Query options for fetching paginated audit log events.
 * Uses mock data for development, will be replaced with PostHog API.
 * 
 * @param filters - The current filter state from URL params
 * @returns TanStack Query options object
 */
export function auditLogQueryOptions(filters: DashboardFilters) {
  return queryOptions({
    queryKey: ["auditLog", filters] as const,
    queryFn: async (): Promise<{ events: RiskEvent[]; totalCount: number }> => {
      // Simulate network delay
      await new Promise((resolve) => setTimeout(resolve, MOCK_NETWORK_DELAY_MS));

      const filtered = filterEvents(MOCK_EVENTS, filters);
      const startIndex = (filters.page - 1) * AUDIT_LOG_PAGE_SIZE;
      const paginated = filtered.slice(startIndex, startIndex + AUDIT_LOG_PAGE_SIZE);

      return {
        events: paginated,
        totalCount: filtered.length,
      };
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
export function dashboardStatsQueryOptions(filters: Omit<DashboardFilters, "page">) {
  return queryOptions({
    queryKey: ["dashboardStats", filters] as const,
    queryFn: async (): Promise<DashboardStats> => {
      await new Promise((resolve) => setTimeout(resolve, MOCK_NETWORK_DELAY_MS * 0.67));

      const filtered = filterEvents(MOCK_EVENTS, { ...filters, page: 1 });
      
      const overrides = filtered.filter((e) => e.isOverride);
      const blocks = filtered.filter((e) => e.actionType === "block" || e.isOverride);
      const highCritical = filtered.filter(
        (e) => e.riskLevel === "high" || e.riskLevel === "critical"
      );

      return {
        changesAnalyzed: filtered.length,
        overrideRate: blocks.length > 0 ? (overrides.length / blocks.length) * 100 : 0,
        overridesCount: overrides.length,
        blocksTotal: blocks.length,
        highCount: highCritical.filter((e) => e.riskLevel === "high").length,
        criticalCount: highCritical.filter((e) => e.riskLevel === "critical").length,
        blocksAccepted: blocks.length - overrides.length,
      };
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
export function riskDistributionQueryOptions(filters: Omit<DashboardFilters, "page">) {
  return queryOptions({
    queryKey: ["riskDistribution", filters] as const,
    queryFn: async (): Promise<RiskDistribution> => {
      await new Promise((resolve) => setTimeout(resolve, MOCK_NETWORK_DELAY_MS * 0.5));

      const filtered = filterEvents(MOCK_EVENTS, { ...filters, page: 1 });

      return {
        low: filtered.filter((e) => e.riskLevel === "low").length,
        medium: filtered.filter((e) => e.riskLevel === "medium").length,
        high: filtered.filter((e) => e.riskLevel === "high").length,
        critical: filtered.filter((e) => e.riskLevel === "critical").length,
        total: filtered.length,
      };
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}

/**
 * Query options for fetching file hotspots.
 * 
 * @param filters - The current filter state (page and fileFilter are ignored)
 * @returns TanStack Query options object
 */
export function hotspotsQueryOptions(filters: Omit<DashboardFilters, "page" | "fileFilter">) {
  return queryOptions({
    queryKey: ["hotspots", filters] as const,
    queryFn: async (): Promise<FileHotspot[]> => {
      await new Promise((resolve) => setTimeout(resolve, MOCK_NETWORK_DELAY_MS * 0.83));

      const filtered = filterEvents(MOCK_EVENTS, { ...filters, page: 1 });

      // Aggregate by file
      const fileMap = new Map<string, { highCritical: number; total: number }>();
      
      for (const event of filtered) {
        const existing = fileMap.get(event.primaryFile) ?? { highCritical: 0, total: 0 };
        existing.total += 1;
        if (event.riskLevel === "high" || event.riskLevel === "critical") {
          existing.highCritical += 1;
        }
        fileMap.set(event.primaryFile, existing);
      }

      // Convert to array and determine status
      const hotspots: FileHotspot[] = Array.from(fileMap.entries())
        .map(([filePath, counts]) => ({
          filePath,
          highCriticalCount: counts.highCritical,
          totalEvents: counts.total,
          status: counts.highCritical >= 3 ? "hot" : counts.highCritical >= 1 ? "warm" : "stable",
        }))
        .sort((a, b) => b.highCriticalCount - a.highCriticalCount);

      return hotspots;
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}

/**
 * Query options for fetching recent overrides.
 * 
 * @param filters - The current filter state (page and actionTypes are overridden)
 * @returns TanStack Query options object
 */
export function recentOverridesQueryOptions(filters: Omit<DashboardFilters, "page" | "actionTypes">) {
  return queryOptions({
    queryKey: ["recentOverrides", filters] as const,
    queryFn: async (): Promise<RiskEvent[]> => {
      await new Promise((resolve) => setTimeout(resolve, MOCK_NETWORK_DELAY_MS * 0.67));

      const filtered = filterEvents(MOCK_EVENTS, {
        ...filters,
        actionTypes: ["override"],
        page: 1,
      });

      return filtered
        .sort((a, b) => b.timestamp.getTime() - a.timestamp.getTime())
        .slice(0, RECENT_OVERRIDES_LIMIT);
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}
```

### 5. Update Drizzle Schema (`src/db/schema.ts`)

```typescript
import {
  boolean,
  integer,
  jsonb,
  pgEnum,
  pgTable,
  real,
  serial,
  text,
  timestamp,
} from "drizzle-orm/pg-core";

// Keep existing todos table for reference
export const todos = pgTable("todos", {
  id: serial().primaryKey(),
  title: text().notNull(),
  createdAt: timestamp("created_at").defaultNow(),
});

// New enums for risk events
export const riskLevelEnum = pgEnum("risk_level", ["critical", "high", "medium", "low"]);
export const recommendationEnum = pgEnum("recommendation", ["proceed", "proceed_with_mitigation", "block"]);
export const actionTypeEnum = pgEnum("action_type", ["proceed", "block", "override"]);
export const eventTypeEnum = pgEnum("event_type", ["risk_assessed", "clearance_override"]);

/**
 * Risk signals stored as JSONB for flexibility.
 */
export interface RiskSignalsJson {
  revertCount?: number;
  oscillationIndex?: number;
  dependentCount?: number;
  chestertonsFences?: number;
}

/**
 * Main table for storing risk assessment and override events.
 * Schema mirrors PostHog event structure for easy migration.
 */
export const riskEvents = pgTable("risk_events", {
  id: serial("id").primaryKey(),
  
  // Event identity
  eventType: eventTypeEnum("event_type").notNull(),
  timestamp: timestamp("timestamp").notNull(),
  
  // Session context
  sessionId: text("session_id"),
  repoHash: text("repo_hash").notNull(),
  distinctId: text("distinct_id"),
  
  // Risk data
  riskLevel: riskLevelEnum("risk_level").notNull(),
  recommendation: recommendationEnum("recommendation").notNull(),
  actionType: actionTypeEnum("action_type").notNull(),
  
  // Files
  primaryFile: text("primary_file").notNull(),
  fileCount: integer("file_count").default(1),
  fileHashes: jsonb("file_hashes").$type<string[]>(),
  
  // Content
  changeSummary: text("change_summary"),
  synthesis: text("synthesis"),
  
  // Signals (JSONB for flexibility)
  signals: jsonb("signals").$type<RiskSignalsJson>(),
  
  // Override specific
  isOverride: boolean("is_override").default(false),
  overrideReason: text("override_reason"),
  clearanceToken: text("clearance_token"),
  
  // Metadata
  createdAt: timestamp("created_at").defaultNow(),
});
```

## Verification Checklist

- [ ] TypeScript compiles without errors
- [ ] Mock events generate correctly (check console)
- [ ] Query options return properly typed data
- [ ] Filters work correctly (time range, risk level, action type)
- [ ] Pagination works (page 1 returns first 25, page 2 returns next 25)

## Prompt for Implementation

```
Create the data layer for the Portcullis dashboard.

1. Create src/lib/constants/dashboard.ts with:
   - RISK_LEVEL_COLORS object (low/medium/high/critical with bg, text, border, fill, emoji)
   - ACTION_TYPE_COLORS object (proceed/block/override with blue for override)
   - HOTSPOT_STATUS thresholds (hot: 3+, warm: 1-2, stable: 0)
   - AUDIT_LOG_PAGE_SIZE = 25
   - RECENT_OVERRIDES_LIMIT = 5
   - TIME_RANGE_OPTIONS array
   - TimeRange type

2. Create src/types/dashboard.ts with interfaces:
   - RiskLevel, ActionType, Recommendation types
   - RiskSignals interface
   - RiskEvent interface (main event structure)
   - DashboardStats, RiskDistribution, FileHotspot interfaces
   - DashboardFilters interface

3. Create src/data/mock-events.ts with:
   - SAMPLE_FILES, SAMPLE_SYNTHESES, SAMPLE_OVERRIDE_REASONS constants
   - generateMockEvent function with TSDoc
   - MOCK_EVENTS array with 60 events
   - ~14% override rate, realistic risk distribution

4. Create src/lib/queries/dashboard-queries.ts with queryOptions for:
   - auditLogQueryOptions (paginated events)
   - dashboardStatsQueryOptions (summary cards)
   - riskDistributionQueryOptions (chart data)
   - hotspotsQueryOptions (file rankings)
   - recentOverridesQueryOptions (latest 5 overrides)
   - Use named constants for delays and cache times

5. Update src/db/schema.ts with:
   - riskLevelEnum, recommendationEnum, actionTypeEnum, eventTypeEnum
   - RiskSignalsJson interface
   - riskEvents table matching the RiskEvent interface

All functions need TSDoc comments. Use constants, not magic numbers.
```
