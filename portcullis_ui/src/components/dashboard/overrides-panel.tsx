import { useQuery } from "@tanstack/react-query";
import { formatDistanceToNow } from "date-fns";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { RiskBadge } from "./risk-badge";
import { recentOverridesQueryOptions } from "@/lib/queries/dashboard-queries";
import type { DashboardFilters, RiskEvent } from "@/types/dashboard";

interface OverridesPanelProps {
	/** Current filter state for the dashboard */
	filters: DashboardFilters;
}

/**
 * Panel showing the 5 most recent override events.
 */
export function OverridesPanel({ filters }: OverridesPanelProps) {
	const skeletonRowIds = [
		"override-skeleton-1",
		"override-skeleton-2",
		"override-skeleton-3",
	];

	const { data, isLoading } = useQuery(
		recentOverridesQueryOptions({
			repo: filters.repo,
			timeRange: filters.timeRange,
			riskLevels: filters.riskLevels,
			actionTypes: filters.actionTypes,
			fileFilter: filters.fileFilter,
		}),
	);

	return (
		<Card data-testid="overrides-panel" className="h-93.75 flex flex-col">
			<CardHeader className="pb-3 shrink-0">
				<CardTitle className="text-lg">Recent Overrides</CardTitle>
			</CardHeader>
			{isLoading ? (
				<CardContent className="overflow-y-auto flex-1 min-h-0">
					<div className="space-y-3">
						{skeletonRowIds.map((rowId) => (
							<Skeleton
								key={rowId}
								className="h-16 w-full"
								data-testid={rowId}
							/>
						))}
					</div>
				</CardContent>
			) : data && data.length > 0 ? (
				<CardContent className="overflow-y-auto flex-1 min-h-0">
					<div className="space-y-3">
						{data.map((event) => (
							<OverrideRow key={event.id} event={event} />
						))}
					</div>
				</CardContent>
			) : (
				<div className="flex-1 flex items-center justify-center">
					<p
						className="text-muted-foreground text-sm"
						data-testid="overrides-empty"
					>
						No overrides in this time range
					</p>
				</div>
			)}
		</Card>
	);
}

interface OverrideRowProps {
	event: RiskEvent;
}

/**
 * A single row in the overrides panel.
 */
function OverrideRow({ event }: OverrideRowProps) {
	/** Extract just the filename for display */
	const fileName = event.primaryFile.split("/").pop() ?? event.primaryFile;

	/** Format the timestamp as relative time */
	const timeAgo = formatDistanceToNow(event.timestamp, { addSuffix: true });

	return (
		<div
			className="p-3 rounded-md border bg-blue-50 dark:bg-blue-950/50 border-blue-200 dark:border-blue-800"
			data-testid={`override-row-${event.id}`}
		>
			<div className="flex items-center justify-between gap-2">
				<span className="text-xs text-muted-foreground">{timeAgo}</span>
				<span
					className="font-mono text-sm truncate flex-1"
					title={event.primaryFile}
				>
					{fileName}
				</span>
				<RiskBadge level={event.riskLevel} showEmoji />
			</div>
			{event.overrideReason && (
				<p className="text-sm mt-2 text-muted-foreground line-clamp-2">
					"{event.overrideReason}"
				</p>
			)}
		</div>
	);
}
