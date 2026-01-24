import { useQuery } from "@tanstack/react-query";
import { BarChart, Bar, XAxis, ResponsiveContainer } from "recharts";

import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { riskDistributionQueryOptions } from "@/lib/queries/dashboard-queries";
import { RISK_LEVEL_COLORS } from "@/lib/constants/dashboard";
import type { DashboardFilters, RiskLevel } from "@/types/dashboard";

interface RiskDistributionBarProps {
	/** Current filter state for the dashboard */
	filters: DashboardFilters;
}

/** Order of risk levels from left to right in the chart */
const RISK_LEVEL_ORDER: RiskLevel[] = ["low", "medium", "high", "critical"];

/**
 * Horizontal stacked bar chart showing the distribution of risk levels.
 * Non-interactive, provides at-a-glance view of risk distribution.
 */
export function RiskDistributionBar({ filters }: RiskDistributionBarProps) {
	const { data, isLoading } = useQuery(
		riskDistributionQueryOptions({
			timeRange: filters.timeRange,
			riskLevels: filters.riskLevels,
			actionTypes: filters.actionTypes,
			fileFilter: filters.fileFilter,
		}),
	);

	if (isLoading) {
		return (
			<Card data-testid="risk-distribution-loading">
				<CardContent className="py-4">
					<Skeleton className="h-12 w-full" />
				</CardContent>
			</Card>
		);
	}

	if (!data || data.total === 0) {
		return (
			<Card data-testid="risk-distribution-empty">
				<CardContent className="py-4 text-center text-muted-foreground">
					No events in the selected time range
				</CardContent>
			</Card>
		);
	}

	/** Transform data for Recharts horizontal stacked bar */
	const chartData = RISK_LEVEL_ORDER.map((level) => ({
		name: level,
		value: data[level],
		percentage: Math.round((data[level] / data.total) * 100),
		fill: RISK_LEVEL_COLORS[level].fill,
	}));

	return (
		<Card data-testid="risk-distribution-chart">
			<CardContent className="py-4">
				<div className="flex items-center gap-4 flex-wrap">
					{chartData.map((item) => (
						<div
							key={item.name}
							className="flex items-center gap-2"
							data-testid={`risk-dist-${item.name}`}
						>
							<span>{RISK_LEVEL_COLORS[item.name as RiskLevel].emoji}</span>
							<span className="font-medium uppercase text-sm">
								{item.name}:
							</span>
							<span className="text-sm">
								{item.value} ({item.percentage}%)
							</span>
						</div>
					))}
				</div>

				<div className="mt-4 h-8" data-testid="risk-distribution-bar">
					<ResponsiveContainer width="100%" height="100%">
						<BarChart
							data={[
								{
									name: "distribution",
									...Object.fromEntries(
										chartData.map((d) => [d.name, d.value]),
									),
								},
							]}
							layout="vertical"
							margin={{ top: 0, right: 0, bottom: 0, left: 0 }}
						>
							<XAxis type="number" hide />
							{RISK_LEVEL_ORDER.map((level) => (
								<Bar
									key={level}
									dataKey={level}
									stackId="a"
									fill={RISK_LEVEL_COLORS[level].fill}
								/>
							))}
						</BarChart>
					</ResponsiveContainer>
				</div>
			</CardContent>
		</Card>
	);
}
