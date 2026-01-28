import { queryOptions } from "@tanstack/react-query";

import { MOCK_EVENTS } from "@/data/mock-events";
import {
  AUDIT_LOG_PAGE_SIZE,
  RECENT_OVERRIDES_LIMIT,
} from "@/lib/constants/dashboard";
import type {
  DashboardFilters,
  DashboardStats,
  FileHotspot,
  RiskDistribution,
  RiskEvent,
} from "@/types/dashboard";

// Extend Window interface for test data injection
declare global {
  interface Window {
    __PORTCULLIS_TEST_EVENTS__?: Array<RiskEvent & { timestamp: string }>;
  }
}

/**
 * Gets the data source for dashboard queries.
 * In test mode, uses injected test events from window.__PORTCULLIS_TEST_EVENTS__.
 * Otherwise, falls back to MOCK_EVENTS.
 */
function getDataSource(): RiskEvent[] {
  if (typeof window !== "undefined" && window?.__PORTCULLIS_TEST_EVENTS__) {
    // Parse ISO date strings back to Date objects
    return window.__PORTCULLIS_TEST_EVENTS__.map((event) => ({
      ...event,
      timestamp: new Date(event.timestamp),
    }));
  }
  return MOCK_EVENTS;
}

/** Simulated network delay in milliseconds for mock data fetching */
const MOCK_NETWORK_DELAY_MS = 300;

/** Cache duration for query results in milliseconds (1 minute) */
const QUERY_STALE_TIME_MS = 60 * 1000;

/** Milliseconds in one hour */
const HOUR_MS = 60 * 60 * 1000;

/** Milliseconds in one day */
const DAY_MS = 24 * HOUR_MS;

/**
 * Calculates the milliseconds for a given time range.
 *
 * @param timeRange - The time range string ("24h", "7d", or "30d")
 * @returns The number of milliseconds for that time range
 */
function getTimeRangeMs(timeRange: string): number {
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
 *
 * @param events - Array of events to filter
 * @param filters - Filter criteria
 * @returns Filtered events array
 */
function filterEvents(
  events: RiskEvent[],
  filters: DashboardFilters
): RiskEvent[] {
  const now = new Date();
  const timeRangeMs = getTimeRangeMs(filters.timeRange);

  return events.filter((event) => {
    // Time range filter
    const eventTime = event.timestamp.getTime();
    if (now.getTime() - eventTime > timeRangeMs) {
      return false;
    }

    // Risk level filter
    if (
      filters.riskLevels.length > 0 &&
      !filters.riskLevels.includes(event.riskLevel)
    ) {
      return false;
    }

    // Action type filter
    if (
      filters.actionTypes.length > 0 &&
      !filters.actionTypes.includes(event.actionType)
    ) {
      return false;
    }

    // File filter
    if (filters.fileFilter && !event.primaryFile.includes(filters.fileFilter)) {
      return false;
    }

    return true;
  });
}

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

      const filtered = filterEvents(getDataSource(), filters);
      const startIndex = (filters.page - 1) * AUDIT_LOG_PAGE_SIZE;
      const paginated = filtered.slice(
        startIndex,
        startIndex + AUDIT_LOG_PAGE_SIZE
      );

      return {
        events: paginated,
        totalCount: filtered.length,
      };
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}

/** Multiplier for stats query delay (faster than full page load) */
const STATS_DELAY_MULTIPLIER = 0.67;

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
      await new Promise((resolve) =>
        setTimeout(resolve, MOCK_NETWORK_DELAY_MS * STATS_DELAY_MULTIPLIER)
      );

      const filtered = filterEvents(getDataSource(), { ...filters, page: 1 });

      const overrides = filtered.filter((e) => e.isOverride);
      const blocks = filtered.filter(
        (e) => e.actionType === "block" || e.isOverride
      );
      const highCritical = filtered.filter(
        (e) => e.riskLevel === "high" || e.riskLevel === "critical"
      );

      return {
        changesAnalyzed: filtered.length,
        overrideRate:
          blocks.length > 0 ? (overrides.length / blocks.length) * 100 : 0,
        overridesCount: overrides.length,
        blocksTotal: blocks.length,
        highCount: highCritical.filter((e) => e.riskLevel === "high").length,
        criticalCount: highCritical.filter((e) => e.riskLevel === "critical")
          .length,
        blocksAccepted: blocks.length - overrides.length,
      };
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}

/** Multiplier for distribution query delay (faster chart data) */
const DISTRIBUTION_DELAY_MULTIPLIER = 0.5;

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
      await new Promise((resolve) =>
        setTimeout(resolve, MOCK_NETWORK_DELAY_MS * DISTRIBUTION_DELAY_MULTIPLIER)
      );

      const filtered = filterEvents(getDataSource(), { ...filters, page: 1 });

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

/** Multiplier for hotspots query delay */
const HOTSPOTS_DELAY_MULTIPLIER = 0.83;

/** Minimum high/critical events to be considered "hot" */
const HOT_THRESHOLD = 3;

/** Minimum high/critical events to be considered "warm" */
const WARM_THRESHOLD = 1;

/**
 * Query options for fetching file hotspots.
 *
 * @param filters - The current filter state (page and fileFilter are ignored)
 * @returns TanStack Query options object
 */
export function hotspotsQueryOptions(
  filters: Omit<DashboardFilters, "page" | "fileFilter">
) {
  return queryOptions({
    queryKey: ["hotspots", filters] as const,
    queryFn: async (): Promise<FileHotspot[]> => {
      await new Promise((resolve) =>
        setTimeout(resolve, MOCK_NETWORK_DELAY_MS * HOTSPOTS_DELAY_MULTIPLIER)
      );

      const filtered = filterEvents(getDataSource(), { ...filters, page: 1 });

      // Aggregate by file
      const fileMap = new Map<string, { highCritical: number; total: number }>();

      for (const event of filtered) {
        const existing = fileMap.get(event.primaryFile) ?? {
          highCritical: 0,
          total: 0,
        };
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
          status: (counts.highCritical >= HOT_THRESHOLD
            ? "hot"
            : counts.highCritical >= WARM_THRESHOLD
              ? "warm"
              : "stable") as FileHotspot["status"],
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
export function recentOverridesQueryOptions(
  filters: Omit<DashboardFilters, "page" | "actionTypes">
) {
  return queryOptions({
    queryKey: ["recentOverrides", filters] as const,
    queryFn: async (): Promise<RiskEvent[]> => {
      await new Promise((resolve) =>
        setTimeout(resolve, MOCK_NETWORK_DELAY_MS * STATS_DELAY_MULTIPLIER)
      );

      const filtered = filterEvents(getDataSource(), {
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
