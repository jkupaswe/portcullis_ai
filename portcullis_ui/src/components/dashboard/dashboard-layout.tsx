import { QueryErrorResetBoundary, useQuery } from "@tanstack/react-query";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { Suspense } from "react";
import { ErrorBoundary } from "react-error-boundary";
import { hotspotsQueryOptions } from "@/lib/queries/dashboard-queries";
import type { DashboardSearch } from "@/routes/index";
import type { DashboardFilters } from "@/types/dashboard";
import { AuditLogTable } from "./audit-log-table";
import { DashboardHeader } from "./dashboard-header";
import {
	AuditLogTableErrorFallback,
	HotspotsPanelErrorFallback,
	OverridesPanelErrorFallback,
	RiskDistributionErrorFallback,
	StatsRowErrorFallback,
} from "./error-fallback";
import { HotspotsPanel } from "./hotspots-panel";
import { OverridesPanel } from "./overrides-panel";
import { RiskDistributionBar } from "./risk-distribution-bar";
import { StatsRow } from "./stats-row";
import {
	AuditLogTableSkeleton,
	HotspotsPanelSkeleton,
	OverridesPanelSkeleton,
	RiskDistributionSkeleton,
	StatsRowSkeleton,
} from "./suspense-fallbacks";

/**
 * Main dashboard layout component.
 * Orchestrates the data fetching and renders all dashboard sections.
 */
export function DashboardLayout() {
	const search = useSearch({ from: "/" });
	const navigate = useNavigate({ from: "/" });

	/**
	 * Converts URL search params to the DashboardFilters type.
	 * This provides a clean interface for child components.
	 */
	const filters: DashboardFilters = {
		timeRange: search.timeRange,
		riskLevels: search.riskLevels,
		actionTypes: search.actionTypes,
		fileFilter: search.fileFilter,
		page: search.page,
	};

	// Fetch hotspots to get the list of files for the header combobox
	const hotspotsQuery = useQuery(
		hotspotsQueryOptions({
			timeRange: filters.timeRange,
			riskLevels: filters.riskLevels,
			actionTypes: filters.actionTypes,
		}),
	);

	// Extract unique file paths from hotspots, sorted by most events
	const fileList = hotspotsQuery.data?.map((hotspot) => hotspot.filePath) ?? [];

	/**
	 * Updates the URL search params when filters change.
	 * Uses replace to avoid adding to browser history for filter changes.
	 *
	 * @param updates - Partial filter updates to apply
	 */
	const updateFilters = (updates: Partial<DashboardSearch>) => {
		navigate({
			search: (prev) => ({
				...prev,
				...updates,
				// Reset to page 1 when filters change (except for page changes)
				page: "page" in updates ? updates.page : 1,
			}),
			replace: true,
		});
	};

	/**
	 * Handles changing the file filter from the header combobox.
	 *
	 * @param filePath - The file path to filter by, or undefined to clear
	 */
	const handleFileFilterChange = (filePath?: string) => {
		updateFilters({ fileFilter: filePath });
	};

	/**
	 * Handles clicking on a file in hotspots panel.
	 * Toggles the file filter - clicking the same file again clears the filter.
	 *
	 * @param filePath - The file path to filter by
	 */
	const handleFileClick = (filePath: string) => {
		if (filePath === filters.fileFilter) {
			updateFilters({ fileFilter: undefined });
		} else {
			updateFilters({ fileFilter: filePath });
		}
	};

	/**
	 * Clears the current file filter.
	 */
	const clearFileFilter = () => {
		updateFilters({ fileFilter: undefined });
	};

	return (
		<div className="min-h-screen bg-background" data-testid="dashboard-layout">
			<DashboardHeader
				timeRange={filters.timeRange}
				onTimeRangeChange={(timeRange) => updateFilters({ timeRange })}
				fileFilter={filters.fileFilter}
				onFileFilterChange={handleFileFilterChange}
				files={fileList}
				isLoadingFiles={hotspotsQuery.isLoading}
			/>

			<main className="container mx-auto px-4 py-6 space-y-6">
				{/* Risk Distribution Bar */}
				<section data-testid="risk-distribution-section">
					<QueryErrorResetBoundary>
						{({ reset }) => (
							<ErrorBoundary
								onReset={reset}
								fallbackRender={({ error, resetErrorBoundary }) => (
									<RiskDistributionErrorFallback
										error={error}
										resetErrorBoundary={resetErrorBoundary}
									/>
								)}
							>
								<Suspense fallback={<RiskDistributionSkeleton />}>
									<RiskDistributionBar filters={filters} />
								</Suspense>
							</ErrorBoundary>
						)}
					</QueryErrorResetBoundary>
				</section>

				{/* Summary Stats Cards */}
				<section data-testid="stats-section">
					<QueryErrorResetBoundary>
						{({ reset }) => (
							<ErrorBoundary
								onReset={reset}
								fallbackRender={({ error, resetErrorBoundary }) => (
									<StatsRowErrorFallback
										error={error}
										resetErrorBoundary={resetErrorBoundary}
									/>
								)}
							>
								<Suspense fallback={<StatsRowSkeleton />}>
									<StatsRow filters={filters} />
								</Suspense>
							</ErrorBoundary>
						)}
					</QueryErrorResetBoundary>
				</section>

				{/* Two-column layout: Hotspots and Overrides */}
				<div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
					<section data-testid="hotspots-section">
						<QueryErrorResetBoundary>
							{({ reset }) => (
								<ErrorBoundary
									onReset={reset}
									fallbackRender={({ error, resetErrorBoundary }) => (
										<HotspotsPanelErrorFallback
											error={error}
											resetErrorBoundary={resetErrorBoundary}
										/>
									)}
								>
									<Suspense fallback={<HotspotsPanelSkeleton />}>
										<HotspotsPanel
											filters={filters}
											onFileClick={handleFileClick}
										/>
									</Suspense>
								</ErrorBoundary>
							)}
						</QueryErrorResetBoundary>
					</section>

					<section data-testid="overrides-section">
						<QueryErrorResetBoundary>
							{({ reset }) => (
								<ErrorBoundary
									onReset={reset}
									fallbackRender={({ error, resetErrorBoundary }) => (
										<OverridesPanelErrorFallback
											error={error}
											resetErrorBoundary={resetErrorBoundary}
										/>
									)}
								>
									<Suspense fallback={<OverridesPanelSkeleton />}>
										<OverridesPanel filters={filters} />
									</Suspense>
								</ErrorBoundary>
							)}
						</QueryErrorResetBoundary>
					</section>
				</div>

				{/* Audit Log Table */}
				<section data-testid="audit-log-section">
					<QueryErrorResetBoundary>
						{({ reset }) => (
							<ErrorBoundary
								onReset={reset}
								fallbackRender={({ error, resetErrorBoundary }) => (
									<AuditLogTableErrorFallback
										error={error}
										resetErrorBoundary={resetErrorBoundary}
									/>
								)}
							>
								<Suspense fallback={<AuditLogTableSkeleton />}>
									<AuditLogTable
										filters={filters}
										onFiltersChange={updateFilters}
										fileFilter={filters.fileFilter}
										onClearFileFilter={clearFileFilter}
									/>
								</Suspense>
							</ErrorBoundary>
						)}
					</QueryErrorResetBoundary>
				</section>
			</main>
		</div>
	);
}
