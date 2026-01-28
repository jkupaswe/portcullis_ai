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
	AUDIT_LOG_PAGE_SIZE,
	HOTSPOTS_LIMIT,
	RECENT_OVERRIDES_LIMIT,
} from "@/lib/constants/dashboard";
import {
	getAuditLogEvents,
	getDashboardStats,
	getFileHotspots,
	getRecentOverrides,
	getRiskDistribution,
} from "@/lib/posthog/events.functions";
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
	filters: Omit<DashboardFilters, "page">,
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
	filters: Omit<DashboardFilters, "page">,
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
	filters: Omit<DashboardFilters, "page">,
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
