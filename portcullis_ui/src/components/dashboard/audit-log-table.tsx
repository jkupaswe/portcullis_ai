import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, X } from "lucide-react";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
	Table,
	TableBody,
	TableCell,
	TableHead,
	TableHeader,
	TableRow,
} from "@/components/ui/table";
import {
	ACTION_TYPE_COLORS,
	AUDIT_LOG_PAGE_SIZE,
} from "@/lib/constants/dashboard";
import { auditLogQueryOptions } from "@/lib/queries/dashboard-queries";
import { cn } from "@/lib/utils";
import type { DashboardSearch } from "@/routes/dashboard";
import type { DashboardFilters, RiskEvent } from "@/types/dashboard";
import { ActionBadge } from "./action-badge";
import { AuditLogFilters } from "./audit-log-filters";
import { RiskBadge } from "./risk-badge";

interface AuditLogTableProps {
	/** Current filter state */
	filters: DashboardFilters;
	/** Callback to update filters */
	onFiltersChange: (updates: Partial<DashboardSearch>) => void;
	/** Current file filter (for display) */
	fileFilter?: string;
	/** Callback to clear file filter */
	onClearFileFilter: () => void;
}

/**
 * Main audit log table with expandable rows, filters, and pagination.
 */
export function AuditLogTable({
	filters,
	onFiltersChange,
	fileFilter,
	onClearFileFilter,
}: AuditLogTableProps) {
	const [expanded, setExpanded] = useState<Record<string, boolean>>({});

	const skeletonRowIds = [
		"audit-skeleton-1",
		"audit-skeleton-2",
		"audit-skeleton-3",
		"audit-skeleton-4",
		"audit-skeleton-5",
	];

	const { data, isLoading } = useQuery(auditLogQueryOptions(filters));

	const events = data?.events ?? [];
	const totalCount = data?.totalCount ?? 0;
	const totalPages = Math.ceil(totalCount / AUDIT_LOG_PAGE_SIZE);

	return (
		<Card data-testid="audit-log-table">
			<CardHeader className="pb-3">
				<div className="flex items-center justify-between">
					<CardTitle className="text-lg">Audit Log</CardTitle>
					<AuditLogFilters
						riskLevels={filters.riskLevels}
						actionTypes={filters.actionTypes}
						onRiskLevelsChange={(riskLevels) => onFiltersChange({ riskLevels })}
						onActionTypesChange={(actionTypes) =>
							onFiltersChange({ actionTypes })
						}
					/>
				</div>

				{fileFilter && (
					<div className="flex items-center gap-2 mt-2">
						<span className="text-sm text-muted-foreground">Filtered by:</span>
						<Badge variant="secondary" className="gap-1">
							{fileFilter}
							<button
								type="button"
								onClick={onClearFileFilter}
								className="ml-1 hover:bg-muted rounded"
								aria-label="Clear file filter"
							>
								<X className="h-3 w-3" />
							</button>
						</Badge>
					</div>
				)}
			</CardHeader>

			<CardContent>
				{isLoading ? (
					<div className="space-y-2">
						{skeletonRowIds.map((rowId) => (
							<Skeleton
								key={rowId}
								className="h-12 w-full"
								data-testid={rowId}
							/>
						))}
					</div>
				) : events.length > 0 ? (
					<>
						<Table>
							<TableHeader>
								<TableRow>
									<TableHead className="w-10" />
									<TableHead className="w-24">Time</TableHead>
									<TableHead>File</TableHead>
									<TableHead className="w-28">Risk</TableHead>
									<TableHead className="w-28">Action</TableHead>
									<TableHead>Synthesis</TableHead>
								</TableRow>
							</TableHeader>
							<TableBody>
								{events.map((event) => (
									<AuditLogRow
										key={event.id}
										event={event}
										isExpanded={!!expanded[event.id]}
										onToggle={() =>
											setExpanded((prev) => ({
												...prev,
												[event.id]: !prev[event.id],
											}))
										}
									/>
								))}
							</TableBody>
						</Table>

						{/* Pagination */}
						<div
							className="flex items-center justify-between mt-4"
							data-testid="audit-log-pagination"
						>
							<p className="text-sm text-muted-foreground">
								Showing {(filters.page - 1) * AUDIT_LOG_PAGE_SIZE + 1} to{" "}
								{Math.min(filters.page * AUDIT_LOG_PAGE_SIZE, totalCount)} of{" "}
								{totalCount}
							</p>
							<div className="flex gap-2">
								<Button
									variant="outline"
									size="sm"
									disabled={filters.page <= 1}
									onClick={() => onFiltersChange({ page: filters.page - 1 })}
									data-testid="audit-log-prev"
								>
									Previous
								</Button>
								<Button
									variant="outline"
									size="sm"
									disabled={filters.page >= totalPages}
									onClick={() => onFiltersChange({ page: filters.page + 1 })}
									data-testid="audit-log-next"
								>
									Next
								</Button>
							</div>
						</div>
					</>
				) : (
					<p
						className="text-center text-muted-foreground py-8"
						data-testid="audit-log-empty"
					>
						No events match the current filters
					</p>
				)}
			</CardContent>
		</Card>
	);
}

interface AuditLogRowProps {
	event: RiskEvent;
	isExpanded: boolean;
	onToggle: () => void;
}

/**
 * A single expandable row in the audit log table.
 */
function AuditLogRow({ event, isExpanded, onToggle }: AuditLogRowProps) {
	const actionColors = ACTION_TYPE_COLORS[event.actionType];

	/** Format time as HH:MM */
	const timeStr = event.timestamp.toLocaleTimeString("en-US", {
		hour: "numeric",
		minute: "2-digit",
	});

	/** Extract just the filename for display */
	const fileName = event.primaryFile.split("/").pop() ?? event.primaryFile;

	/** Truncate synthesis for table view */
	const truncatedSynthesis =
		event.synthesis.length > 50
			? `${event.synthesis.slice(0, 50)}...`
			: event.synthesis;

	return (
		<>
			<TableRow
				className={cn(actionColors.background, "cursor-pointer")}
				onClick={onToggle}
				data-testid={`audit-row-${event.id}`}
			>
				<TableCell>
					<button type="button" className="p-1" aria-label="Expand row">
						{isExpanded ? (
							<ChevronDown className="h-4 w-4" />
						) : (
							<ChevronRight className="h-4 w-4" />
						)}
					</button>
				</TableCell>
				<TableCell className="text-sm">{timeStr}</TableCell>
				<TableCell>
					<span className="font-mono text-sm" title={event.primaryFile}>
						{fileName}
					</span>
				</TableCell>
				<TableCell>
					<RiskBadge level={event.riskLevel} />
				</TableCell>
				<TableCell>
					<ActionBadge action={event.actionType} />
				</TableCell>
				<TableCell className="text-sm text-muted-foreground">
					{truncatedSynthesis}
				</TableCell>
			</TableRow>

			{isExpanded && (
				<TableRow data-testid={`audit-row-${event.id}-expanded`}>
					<TableCell colSpan={6} className="bg-muted/50 p-4">
						<div className="space-y-3">
							<div>
								<h4 className="font-medium text-sm">Full Synthesis</h4>
								<p className="text-sm text-muted-foreground mt-1">
									{event.synthesis}
								</p>
							</div>

							<div>
								<h4 className="font-medium text-sm">Signals</h4>
								<div className="flex flex-wrap gap-4 mt-1 text-sm">
									{event.signals.revertCount !== undefined && (
										<span>Reverts: {event.signals.revertCount}</span>
									)}
									{event.signals.oscillationIndex !== undefined && (
										<span>
											Oscillation: {event.signals.oscillationIndex.toFixed(2)}
										</span>
									)}
									{event.signals.dependentCount !== undefined && (
										<span>Dependents: {event.signals.dependentCount}</span>
									)}
									{event.signals.chestertonsFences !== undefined && (
										<span>
											Chesterton's Fences: {event.signals.chestertonsFences}
										</span>
									)}
								</div>
							</div>

							{event.isOverride && event.overrideReason && (
								<div>
									<h4 className="font-medium text-sm">Override Reason</h4>
									<p className="text-sm text-muted-foreground mt-1">
										{event.overrideReason}
									</p>
								</div>
							)}

							{event.fileCount > 1 && (
								<div>
									<h4 className="font-medium text-sm">Files</h4>
									<p className="text-sm text-muted-foreground mt-1">
										{event.fileCount} files in this change
									</p>
								</div>
							)}
						</div>
					</TableCell>
				</TableRow>
			)}
		</>
	);
}
