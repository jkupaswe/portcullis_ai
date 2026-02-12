import { useQuery } from "@tanstack/react-query";

import { StatCard } from "./stat-card";
import { dashboardStatsQueryOptions } from "@/lib/queries/dashboard-queries";
import type { DashboardFilters } from "@/types/dashboard";

interface StatsRowProps {
	/** Current filter state for the dashboard */
	filters: DashboardFilters;
}

/**
 * Row of 4 summary statistic cards for the dashboard.
 * Displays: Changes Analyzed, Override Rate, HIGH/CRITICAL count, Blocks Accepted.
 */
export function StatsRow({ filters }: StatsRowProps) {
	const { data, isLoading } = useQuery(
		dashboardStatsQueryOptions({
			repo: filters.repo,
			timeRange: filters.timeRange,
			riskLevels: filters.riskLevels,
			actionTypes: filters.actionTypes,
			fileFilter: filters.fileFilter,
		}),
	);

	/** Get the time range label for subtext */
	const timeRangeLabel = {
		"24h": "last 24 hours",
		"7d": "this week",
		"30d": "this month",
	}[filters.timeRange];

	return (
		<div
			className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4"
			data-testid="stats-row"
		>
			<StatCard
				title="Changes Analyzed"
				value={data?.changesAnalyzed ?? 0}
				subtext={timeRangeLabel}
				isLoading={isLoading}
				testId="stat-changes-analyzed"
			/>
			<StatCard
				title="Override Rate"
				value={`${Math.round(data?.overrideRate ?? 0)}%`}
				subtext={`${data?.overridesCount ?? 0} of ${data?.blocksTotal ?? 0} blocks`}
				isLoading={isLoading}
				testId="stat-override-rate"
			/>
			<StatCard
				title="HIGH / CRITICAL"
				value={(data?.highCount ?? 0) + (data?.criticalCount ?? 0)}
				subtext={`${data?.highCount ?? 0} HIGH, ${data?.criticalCount ?? 0} CRITICAL`}
				isLoading={isLoading}
				testId="stat-high-critical"
			/>
			<StatCard
				title="Blocks Accepted"
				value={data?.blocksAccepted ?? 0}
				subtext="risky changes stopped"
				isLoading={isLoading}
				testId="stat-blocks-accepted"
			/>
		</div>
	);
}
