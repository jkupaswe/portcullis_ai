import { useSearch, useNavigate } from "@tanstack/react-router";

import { DashboardHeader } from "./dashboard-header";
import { StatsRow } from "./stats-row";
import { RiskDistributionBar } from "./risk-distribution-bar";
import { HotspotsPanel } from "./hotspots-panel";
import { OverridesPanel } from "./overrides-panel";
import { AuditLogTable } from "./audit-log-table";

import type { DashboardSearch } from "@/routes/index";
import type { DashboardFilters } from "@/types/dashboard";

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
   * Handles clicking on a file in hotspots panel.
   * Sets the file filter to show only events for that file.
   *
   * @param filePath - The file path to filter by
   */
  const handleFileClick = (filePath: string) => {
    updateFilters({ fileFilter: filePath });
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
      />

      <main className="container mx-auto px-4 py-6 space-y-6">
        {/* Risk Distribution Bar */}
        <section data-testid="risk-distribution-section">
          <RiskDistributionBar filters={filters} />
        </section>

        {/* Summary Stats Cards */}
        <section data-testid="stats-section">
          <StatsRow filters={filters} />
        </section>

        {/* Two-column layout: Hotspots and Overrides */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <section data-testid="hotspots-section">
            <HotspotsPanel filters={filters} onFileClick={handleFileClick} />
          </section>

          <section data-testid="overrides-section">
            <OverridesPanel filters={filters} />
          </section>
        </div>

        {/* Audit Log Table */}
        <section data-testid="audit-log-section">
          <AuditLogTable
            filters={filters}
            onFiltersChange={updateFilters}
            fileFilter={filters.fileFilter}
            onClearFileFilter={clearFileFilter}
          />
        </section>
      </main>
    </div>
  );
}
