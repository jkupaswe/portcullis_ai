import { useSuspenseQuery } from "@tanstack/react-query";
import { dashboardStatsQueryOptions } from "@/lib/queries/dashboard-queries";
import type { DashboardFilters } from "@/types/dashboard";
import { StatCard } from "./stat-card";

interface StatsRowProps {
	/** Current filter state for the dashboard */
	filters: DashboardFilters;
}

/**
 * Row of 4 summary statistic cards for the dashboard.
 * Displays: Changes Analyzed, Override Rate, HIGH/CRITICAL count, Blocks Accepted.
 * Uses useSuspenseQuery - loading state is handled by parent Suspense boundary.
 */
export function StatsRow({ filters }: StatsRowProps) {
	const { data } = useSuspenseQuery(
		dashboardStatsQueryOptions({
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
				value={data.changesAnalyzed}
				subtext={timeRangeLabel}
				testId="stat-changes-analyzed"
			/>
			<StatCard
				title="Override Rate"
				value={`${Math.round(data.overrideRate)}%`}
				subtext={`${data.overridesCount} of ${data.blocksTotal} blocks`}
				testId="stat-override-rate"
			/>
			<StatCard
				title="HIGH / CRITICAL"
				value={data.highCount + data.criticalCount}
				subtext={`${data.highCount} HIGH, ${data.criticalCount} CRITICAL`}
				testId="stat-high-critical"
			/>
			<StatCard
				title="Blocks Accepted"
				value={data.blocksAccepted}
				subtext="risky changes stopped"
				testId="stat-blocks-accepted"
			/>
		</div>
	);
}
