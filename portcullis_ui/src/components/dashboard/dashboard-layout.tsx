import { useNavigate, useSearch } from "@tanstack/react-router";
import type { DashboardSearch } from "@/routes/dashboard";
import type { DashboardFilters } from "@/types/dashboard";
import { AuditLogTable } from "./audit-log-table";
import { DashboardHeader } from "./dashboard-header";
import { HotspotsPanel } from "./hotspots-panel";
import { OverridesPanel } from "./overrides-panel";
import { RiskDistributionBar } from "./risk-distribution-bar";
import { StatsRow } from "./stats-row";

/**
 * Main dashboard layout component.
 * Orchestrates the data fetching and renders all dashboard sections.
 */
export function DashboardLayout() {
  const search = useSearch({ from: "/dashboard" });
  const navigate = useNavigate({ from: "/dashboard" });

  /**
   * Converts URL search params to the DashboardFilters type.
   * This provides a clean interface for child components.
   */
  const filters: DashboardFilters = {
    repo: search.repo,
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
