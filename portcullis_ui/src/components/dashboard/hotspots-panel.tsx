import { useQuery } from "@tanstack/react-query";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { HOTSPOT_STATUS } from "@/lib/constants/dashboard";
import { hotspotsQueryOptions } from "@/lib/queries/dashboard-queries";
import { cn } from "@/lib/utils";
import type { DashboardFilters, FileHotspot } from "@/types/dashboard";

interface HotspotsPanelProps {
	/** Current filter state for the dashboard */
	filters: DashboardFilters;
	/** Callback when a file is clicked */
	onFileClick: (filePath: string) => void;
}

interface HotspotRowProps {
	hotspot: FileHotspot;
	onClick: () => void;
	/** Whether this row is currently selected/filtered */
	isSelected: boolean;
}

/**
 * Panel showing files ranked by HIGH/CRITICAL event count.
 * Clicking a file filters the audit log to that file.
 */
export function HotspotsPanel({ filters, onFileClick }: HotspotsPanelProps) {
	const skeletonRowIds = [
		"hotspot-skeleton-1",
		"hotspot-skeleton-2",
		"hotspot-skeleton-3",
		"hotspot-skeleton-4",
		"hotspot-skeleton-5",
	];

	const { data, isLoading } = useQuery(
		hotspotsQueryOptions({
			repo: filters.repo,
			timeRange: filters.timeRange,
			riskLevels: filters.riskLevels,
			actionTypes: filters.actionTypes,
		}),
	);

	return (
		<Card data-testid="hotspots-panel" className="h-93.75 flex flex-col">
			<CardHeader className="pb-3 shrink-0">
				<CardTitle className="text-lg">Hotspots</CardTitle>
			</CardHeader>
			{isLoading ? (
				<CardContent className="overflow-y-auto flex-1 min-h-0 pt-0">
					<div className="space-y-3">
						{skeletonRowIds.map((rowId) => (
							<Skeleton
								key={rowId}
								className="h-8 w-full"
								data-testid={rowId}
							/>
						))}
					</div>
				</CardContent>
			) : data && data.length > 0 ? (
				<CardContent className="overflow-y-auto flex-1 min-h-0 pt-0">
					<div className="space-y-2">
						{data.map((hotspot) => (
							<HotspotRow
								key={hotspot.filePath}
								hotspot={hotspot}
								onClick={() => onFileClick(hotspot.filePath)}
								isSelected={filters.fileFilter === hotspot.filePath}
							/>
						))}
					</div>
				</CardContent>
			) : (
				<div className="flex-1 flex items-center justify-center">
					<p
						className="text-muted-foreground text-sm"
						data-testid="hotspots-empty"
					>
						No files with events in this time range
					</p>
				</div>
			)}
		</Card>
	);
}

/**
 * A single row in the hotspots panel.
 */
function HotspotRow({ hotspot, onClick, isSelected }: HotspotRowProps) {
	const statusConfig = HOTSPOT_STATUS[hotspot.status];

	/** Extract just the filename for display */
	const fileName = hotspot.filePath.split("/").pop() ?? hotspot.filePath;

	return (
		<button
			type="button"
			onClick={onClick}
			className={cn(
				"w-full flex items-center justify-between p-2 rounded-md",
				"hover:bg-accent transition-colors text-left",
				"focus:outline-none",
				isSelected && "bg-accent",
			)}
			data-testid={`hotspot-row-${fileName}`}
		>
			<span
				className="font-mono text-sm truncate flex-1"
				title={hotspot.filePath}
			>
				{fileName}
			</span>
			<span className="flex items-center gap-2 ml-2">
				<span>{statusConfig.emoji}</span>
				<span className="text-sm text-muted-foreground">
					{hotspot.highCriticalCount}
				</span>
			</span>
		</button>
	);
}
