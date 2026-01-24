import { useQuery } from "@tanstack/react-query";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { hotspotsQueryOptions } from "@/lib/queries/dashboard-queries";
import { HOTSPOT_STATUS } from "@/lib/constants/dashboard";
import type { DashboardFilters, FileHotspot } from "@/types/dashboard";
import { cn } from "@/lib/utils";

interface HotspotsPanelProps {
	/** Current filter state for the dashboard */
	filters: DashboardFilters;
	/** Callback when a file is clicked */
	onFileClick: (filePath: string) => void;
}

/**
 * Panel showing files ranked by HIGH/CRITICAL event count.
 * Clicking a file filters the audit log to that file.
 */
export function HotspotsPanel({ filters, onFileClick }: HotspotsPanelProps) {
	const { data, isLoading } = useQuery(
		hotspotsQueryOptions({
			timeRange: filters.timeRange,
			riskLevels: filters.riskLevels,
			actionTypes: filters.actionTypes,
		}),
	);

	return (
		<Card data-testid="hotspots-panel">
			<CardHeader className="pb-3">
				<CardTitle className="text-lg">Hotspots</CardTitle>
			</CardHeader>
			<CardContent>
				{isLoading ? (
					<div className="space-y-3">
						{Array.from({ length: 5 }).map((_, i) => (
							<Skeleton
								key={i}
								className="h-8 w-full"
								data-testid={`hotspot-skeleton-${i}`}
							/>
						))}
					</div>
				) : data && data.length > 0 ? (
					<div className="space-y-2">
						{data.map((hotspot) => (
							<HotspotRow
								key={hotspot.filePath}
								hotspot={hotspot}
								onClick={() => onFileClick(hotspot.filePath)}
							/>
						))}
					</div>
				) : (
					<p
						className="text-muted-foreground text-sm"
						data-testid="hotspots-empty"
					>
						No files with events in this time range
					</p>
				)}
			</CardContent>
		</Card>
	);
}

interface HotspotRowProps {
	hotspot: FileHotspot;
	onClick: () => void;
}

/**
 * A single row in the hotspots panel.
 */
function HotspotRow({ hotspot, onClick }: HotspotRowProps) {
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
				"focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2",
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
