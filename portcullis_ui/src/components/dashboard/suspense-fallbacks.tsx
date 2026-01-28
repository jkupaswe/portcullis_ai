/**
 * Skeleton loading components for Suspense fallbacks.
 *
 * These components match the layout of the actual dashboard sections
 * to prevent layout shift when data loads.
 */

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Skeleton for the risk distribution bar chart.
 */
export function RiskDistributionSkeleton() {
	return (
		<Card data-testid="risk-distribution-skeleton">
			<CardContent className="py-4">
				<div className="flex items-center justify-center gap-4 flex-wrap">
					{["low", "medium", "high", "critical"].map((level) => (
						<div key={level} className="flex items-center gap-2">
							<Skeleton className="h-4 w-4" />
							<Skeleton className="h-4 w-16" />
						</div>
					))}
				</div>
				<Skeleton className="h-8 w-full mt-4" />
			</CardContent>
		</Card>
	);
}

/**
 * Skeleton for the stats row with 4 stat cards.
 */
const STAT_CARD_KEYS = ["stat-1", "stat-2", "stat-3", "stat-4"] as const;

export function StatsRowSkeleton() {
	return (
		<div
			className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4"
			data-testid="stats-row-skeleton"
		>
			{STAT_CARD_KEYS.map((key) => (
				<Card key={key}>
					<CardContent className="pt-6">
						<Skeleton className="h-4 w-24 mb-2" />
						<Skeleton className="h-8 w-16" />
					</CardContent>
				</Card>
			))}
		</div>
	);
}

/**
 * Skeleton for the hotspots panel.
 */
const HOTSPOT_KEYS = [
	"hotspot-1",
	"hotspot-2",
	"hotspot-3",
	"hotspot-4",
	"hotspot-5",
] as const;

export function HotspotsPanelSkeleton() {
	return (
		<Card
			data-testid="hotspots-panel-skeleton"
			className="h-[375px] flex flex-col"
		>
			<CardHeader className="pb-3 flex-shrink-0">
				<CardTitle className="text-lg">Hotspots</CardTitle>
			</CardHeader>
			<CardContent className="overflow-y-auto flex-1 min-h-0 pt-0">
				<div className="space-y-3">
					{HOTSPOT_KEYS.map((key) => (
						<Skeleton
							key={key}
							className="h-8 w-full"
							data-testid={`${key}-skeleton`}
						/>
					))}
				</div>
			</CardContent>
		</Card>
	);
}

/**
 * Skeleton for the overrides panel.
 */
const OVERRIDE_KEYS = ["override-1", "override-2", "override-3"] as const;

export function OverridesPanelSkeleton() {
	return (
		<Card
			data-testid="overrides-panel-skeleton"
			className="h-[375px] flex flex-col"
		>
			<CardHeader className="pb-3 flex-shrink-0">
				<CardTitle className="text-lg">Recent Overrides</CardTitle>
			</CardHeader>
			<CardContent className="overflow-y-auto flex-1 min-h-0">
				<div className="space-y-3">
					{OVERRIDE_KEYS.map((key) => (
						<Skeleton
							key={key}
							className="h-16 w-full"
							data-testid={`${key}-skeleton`}
						/>
					))}
				</div>
			</CardContent>
		</Card>
	);
}

/**
 * Skeleton for the audit log table.
 */
const AUDIT_ROW_KEYS = [
	"audit-row-1",
	"audit-row-2",
	"audit-row-3",
	"audit-row-4",
	"audit-row-5",
] as const;

export function AuditLogTableSkeleton() {
	return (
		<Card data-testid="audit-log-table-skeleton">
			<CardHeader className="pb-3">
				<div className="flex items-center justify-between">
					<CardTitle className="text-lg">Audit Log</CardTitle>
					<Skeleton className="h-8 w-32" />
				</div>
			</CardHeader>
			<CardContent>
				<div className="space-y-2">
					{AUDIT_ROW_KEYS.map((key) => (
						<Skeleton
							key={key}
							className="h-12 w-full"
							data-testid={`${key}-skeleton`}
						/>
					))}
				</div>
			</CardContent>
		</Card>
	);
}
