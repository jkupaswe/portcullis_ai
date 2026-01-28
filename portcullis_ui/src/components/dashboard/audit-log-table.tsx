import { useSuspenseQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronLeft, ChevronRight, X } from "lucide-react";
import { useEffect, useState } from "react";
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
import type { DashboardSearch } from "@/routes/index";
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
 * Uses useSuspenseQuery - loading state is handled by parent Suspense boundary.
 */
export function AuditLogTable({
	filters,
	onFiltersChange,
	fileFilter,
	onClearFileFilter,
}: AuditLogTableProps) {
	const [expanded, setExpanded] = useState<Record<string, boolean>>({});
	// Track hydration to prevent date/time format mismatch between server and client
	const [isHydrated, setIsHydrated] = useState(false);

	useEffect(() => {
		setIsHydrated(true);
	}, []);

	const { data } = useSuspenseQuery(auditLogQueryOptions(filters));

	const events = data.events;
	const totalCount = data.totalCount;
	const totalPages = Math.ceil(totalCount / AUDIT_LOG_PAGE_SIZE);
	const currentPage = filters.page;

	const canPreviousPage = currentPage > 1;
	const canNextPage = currentPage < totalPages;

	const goToPage = (page: number) => {
		onFiltersChange({ page });
	};

	const previousPage = () => {
		if (canPreviousPage) {
			goToPage(currentPage - 1);
		}
	};

	const nextPage = () => {
		if (canNextPage) {
			goToPage(currentPage + 1);
		}
	};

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
						<Badge
							variant="secondary"
							className="gap-1"
							data-testid="audit-log-file-filter-badge"
						>
							{fileFilter}
							<button
								type="button"
								onClick={onClearFileFilter}
								className="ml-1 hover:bg-muted rounded"
								aria-label="Clear file filter"
								data-testid="audit-log-clear-file-filter"
							>
								<X className="h-3 w-3" />
							</button>
						</Badge>
					</div>
				)}
			</CardHeader>

			<CardContent>
				{events.length > 0 ? (
					<>
						<Table className="table-fixed w-full">
							<TableHeader>
								<TableRow>
									<TableHead className="w-10" />
									<TableHead className="w-32">Date</TableHead>
									<TableHead className="w-24">Time</TableHead>
									<TableHead>File</TableHead>
									<TableHead className="w-28">Risk</TableHead>
									<TableHead className="w-28">Action</TableHead>
									<TableHead>Synthesis</TableHead>
								</TableRow>
							</TableHeader>
							<TableBody>
								{events.map((event, index) => (
									<AuditLogRow
										key={`${event.id}-${index}`}
										event={event}
										isExpanded={!!expanded[event.id]}
										isHydrated={isHydrated}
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

						{/* Pagination Controls */}
						<div
							className="flex items-center justify-between px-4 py-4 border-t mt-4"
							data-testid="audit-log-pagination"
						>
							<div className="text-sm text-muted-foreground">
								Showing {events.length} of {totalCount} events
							</div>

							<div className="flex items-center gap-2">
								<Button
									variant="outline"
									size="sm"
									onClick={previousPage}
									disabled={!canPreviousPage}
									data-testid="pagination-previous"
								>
									<ChevronLeft className="h-4 w-4 mr-1" />
									Previous
								</Button>

								<span className="text-sm text-muted-foreground px-2">
									Page {currentPage} of {totalPages || 1}
								</span>

								<Button
									variant="outline"
									size="sm"
									onClick={nextPage}
									disabled={!canNextPage}
									data-testid="pagination-next"
								>
									Next
									<ChevronRight className="h-4 w-4 ml-1" />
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
	isHydrated: boolean;
	onToggle: () => void;
}

/**
 * A single expandable row in the audit log table.
 */
function AuditLogRow({
	event,
	isExpanded,
	isHydrated,
	onToggle,
}: AuditLogRowProps) {
	const actionColors = ACTION_TYPE_COLORS[event.actionType];

	/** Format date as "Tue, Jan 27, 2026" */
	const dateStr = isHydrated
		? event.timestamp.toLocaleDateString("en-US", {
				weekday: "short",
				month: "short",
				day: "numeric",
				year: "numeric",
			})
		: null;

	/** Format time as HH:MM AM/PM */
	const timeStr = isHydrated
		? event.timestamp.toLocaleTimeString("en-US", {
				hour: "numeric",
				minute: "2-digit",
			})
		: null;

	/** Format full date and time for expanded view: "Tue, Jan 27, 2026 5:46:55 PM" */
	const fullDateTimeStr = isHydrated
		? event.timestamp.toLocaleString("en-US", {
				weekday: "short",
				month: "short",
				day: "numeric",
				year: "numeric",
				hour: "numeric",
				minute: "2-digit",
				second: "2-digit",
			})
		: null;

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
				<TableCell className="text-sm whitespace-nowrap">
					{dateStr ?? <Skeleton className="h-4 w-28" />}
				</TableCell>
				<TableCell className="text-sm whitespace-nowrap">
					{timeStr ?? <Skeleton className="h-4 w-16" />}
				</TableCell>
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
					<TableCell colSpan={7} className="bg-muted/50 p-4">
						<div className="space-y-3 max-w-full overflow-hidden">
							<div>
								<h4 className="font-medium text-sm">Timestamp</h4>
								<p className="text-sm text-muted-foreground mt-1">
									{fullDateTimeStr ?? <Skeleton className="h-4 w-48" />}
								</p>
							</div>

							<div className="max-w-full">
								<h4 className="font-medium text-sm">Full Synthesis</h4>
								<p className="text-sm text-muted-foreground mt-1 whitespace-pre-wrap wrap-break-word">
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
								<div className="max-w-full">
									<h4 className="font-medium text-sm">Override Reason</h4>
									<p className="text-sm text-muted-foreground mt-1 whitespace-pre-wrap wrap-break-word">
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
