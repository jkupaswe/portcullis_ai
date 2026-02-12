import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, XAxis, YAxis } from "recharts";

import { Card, CardContent } from "@/components/ui/card";
import {
	ChartContainer,
	ChartTooltip,
	type ChartConfig,
} from "@/components/ui/chart";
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

/** Chart configuration for shadcn chart */
const chartConfig = {
	low: {
		label: "Low",
		color: RISK_LEVEL_COLORS.low.fill,
	},
	medium: {
		label: "Medium",
		color: RISK_LEVEL_COLORS.medium.fill,
	},
	high: {
		label: "High",
		color: RISK_LEVEL_COLORS.high.fill,
	},
	critical: {
		label: "Critical",
		color: RISK_LEVEL_COLORS.critical.fill,
	},
} satisfies ChartConfig;

/**
 * Horizontal stacked bar chart showing the distribution of risk levels.
 * Non-interactive, provides at-a-glance view of risk distribution.
 */
export function RiskDistributionBar({ filters }: RiskDistributionBarProps) {
	const [activeBar, setActiveBar] = useState<RiskLevel | null>(null);

	const { data, isLoading } = useQuery(
		riskDistributionQueryOptions({
			repo: filters.repo,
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
				<div className="flex items-center justify-center gap-4 flex-wrap">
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

				<div className="mt-4" data-testid="risk-distribution-bar">
					<ChartContainer config={chartConfig} className="h-8 w-full">
						<BarChart
							accessibilityLayer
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
							barCategoryGap={0}
						>
							<XAxis type="number" hide domain={[0, "dataMax"]} />
							<YAxis type="category" dataKey="name" hide />
							<ChartTooltip
								cursor={{ fill: "transparent" }}
								content={({ active, payload }) => {
									if (!active || !payload?.length || !activeBar) {
										return null;
									}
									const item = payload.find((p) => p.dataKey === activeBar);
									if (!item) return null;
									const config = chartConfig[activeBar];
									return (
										<div className="rounded-lg border bg-background px-3 py-2 shadow-md">
											<div className="flex items-center gap-2 text-sm">
												<span
													className="h-2.5 w-2.5 shrink-0 rounded-[2px]"
													style={{
														backgroundColor: `var(--color-${activeBar})`,
													}}
												/>
												<span className="text-muted-foreground">
													{config?.label}:
												</span>
												<span className="font-mono font-medium">
													{item.value}
												</span>
											</div>
										</div>
									);
								}}
							/>
							{RISK_LEVEL_ORDER.map((level, index) => (
								<Bar
									key={level}
									dataKey={level}
									stackId="a"
									fill={`var(--color-${level})`}
									radius={
										index === 0
											? [4, 0, 0, 4]
											: index === RISK_LEVEL_ORDER.length - 1
												? [0, 4, 4, 0]
												: 0
									}
									onMouseEnter={() => setActiveBar(level)}
									onMouseLeave={() => setActiveBar(null)}
								/>
							))}
						</BarChart>
					</ChartContainer>
				</div>
			</CardContent>
		</Card>
	);
}
