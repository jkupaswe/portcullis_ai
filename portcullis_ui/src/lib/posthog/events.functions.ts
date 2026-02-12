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
import type {
	DashboardStats,
	FileHotspot,
	RiskDistribution,
	RiskEvent,
} from "@/types/dashboard";
import { repoNameSchema } from "@/lib/validation/repo-name";
import { executePostHogQuery, PostHogApiError } from "./client";
import { MOCK_REPO_NAMES } from "./mock-responses";
import {
	buildAuditLogCountQuery,
	buildAuditLogQuery,
	buildHotspotsQuery,
	buildRepoListQuery,
	buildRecentOverridesQuery,
	buildRiskDistributionQuery,
	buildStatsQuery,
} from "./queries";
import { transformEventRows } from "./transform";
import type { PostHogAggregationRow, PostHogEventRow } from "./types";

// =============================================================================
// Input Validators (Zod Schemas)
// =============================================================================

const timeRangeSchema = z.enum(["24h", "7d", "30d"]);
const riskLevelSchema = z.enum(["low", "medium", "high", "critical"]);
const actionTypeSchema = z.enum(["proceed", "block", "override"]);

const dashboardFiltersSchema = z.object({
	repo: repoNameSchema.optional().catch(undefined),
	timeRange: timeRangeSchema,
	riskLevels: z.array(riskLevelSchema),
	actionTypes: z.array(actionTypeSchema),
	fileFilter: z.string().optional(),
	page: z.number().int().positive(),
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
	.inputValidator(
		z.object({
			filters: dashboardFiltersSchema,
			limit: z.number().int().positive().max(100).default(25),
			offset: z.number().int().nonnegative().default(0),
		}),
	)
	.handler(
		async ({ data }): Promise<{ events: RiskEvent[]; totalCount: number }> => {
			if (!data.filters.repo) {
				return { events: [], totalCount: 0 };
			}

			try {
				// Fetch events with pagination
				const eventsQuery = buildAuditLogQuery(
					data.filters,
					data.limit,
					data.offset,
				);
				const eventsResponse = await executePostHogQuery<PostHogEventRow>(
					eventsQuery,
					"portcullis_audit_log",
				);

				// Fetch total count for pagination
				const countQuery = buildAuditLogCountQuery(data.filters);
				const countResponse = await executePostHogQuery<[number]>(
					countQuery,
					"portcullis_audit_log_count",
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
		},
	);

/**
 * Fetches dashboard summary statistics from PostHog.
 *
 * @param data.filters - Dashboard filter state (page is ignored)
 * @returns DashboardStats object
 */
export const getDashboardStats = createServerFn({ method: "GET" })
	.inputValidator(z.object({ filters: filtersWithoutPageSchema }))
	.handler(async ({ data }): Promise<DashboardStats> => {
		if (!data.filters.repo) {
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

		try {
			const query = buildStatsQuery(data.filters);
			const response = await executePostHogQuery<PostHogAggregationRow>(
				query,
				"portcullis_dashboard_stats",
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
			const overrideRate =
				blocksTotal > 0 ? (overrideCount / blocksTotal) * 100 : 0;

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
	.inputValidator(z.object({ filters: filtersWithoutPageSchema }))
	.handler(async ({ data }): Promise<RiskDistribution> => {
		if (!data.filters.repo) {
			return {
				low: 0,
				medium: 0,
				high: 0,
				critical: 0,
				total: 0,
			};
		}

		try {
			const query = buildRiskDistributionQuery(data.filters);
			const response = await executePostHogQuery<[string, number]>(
				query,
				"portcullis_risk_distribution",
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
	.inputValidator(
		z.object({
			filters: filtersWithoutPageSchema,
			limit: z.number().int().positive().max(50).default(10),
		}),
	)
	.handler(async ({ data }): Promise<FileHotspot[]> => {
		if (!data.filters.repo) {
			return [];
		}

		try {
			const query = buildHotspotsQuery(data.filters, data.limit);
			const response = await executePostHogQuery<[string, number, number]>(
				query,
				"portcullis_file_hotspots",
			);

			return response.results.map(
				([filePath, totalEvents, highCriticalCount]) => {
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
				},
			);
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
	.inputValidator(
		z.object({
			filters: filtersWithoutPageSchema,
			limit: z.number().int().positive().max(20).default(5),
		}),
	)
	.handler(async ({ data }): Promise<RiskEvent[]> => {
		if (!data.filters.repo) {
			return [];
		}

		try {
			const query = buildRecentOverridesQuery(data.filters, data.limit);
			const response = await executePostHogQuery<PostHogEventRow>(
				query,
				"portcullis_recent_overrides",
			);

			return transformEventRows(response.results);
		} catch (error) {
			if (error instanceof PostHogApiError) {
				throw new Error(`Failed to fetch recent overrides: ${error.message}`);
			}
			throw error;
		}
	});

/**
 * @description Fetches the list of available repository names from PostHog.
 * @returns Array of normalized repository names
 */
export const getRepoList = createServerFn({ method: "GET" }).handler(
	async (): Promise<string[]> => {
		if (process.env.POSTHOG_MOCK === "true" || process.env.POSTHOG_MOCK === "1") {
			return [...MOCK_REPO_NAMES];
		}

		try {
			const query = buildRepoListQuery();
			const response = await executePostHogQuery<[string]>(
				query,
				"portcullis_repo_list",
			);

			return response.results
				.map((row) => row[0]?.toLowerCase?.() ?? "")
				.filter((repo) => repo.length > 0);
		} catch (error) {
			if (error instanceof PostHogApiError) {
				throw new Error(`Failed to fetch repo list: ${error.message}`);
			}
			throw error;
		}
	},
);
