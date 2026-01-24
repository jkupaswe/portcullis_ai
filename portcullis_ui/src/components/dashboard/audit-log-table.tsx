import type { DashboardFilters } from "@/types/dashboard";
import type { DashboardSearch } from "@/routes/index";

interface AuditLogTableProps {
  /** Current filter state */
  filters: DashboardFilters;
  /** Callback to update filters */
  onFiltersChange: (updates: Partial<DashboardSearch>) => void;
  /** Current file filter value */
  fileFilter?: string;
  /** Callback to clear the file filter */
  onClearFileFilter: () => void;
}

/**
 * Paginated table showing the full audit log of risk events.
 * Supports filtering by risk level, action type, and file path.
 */
export function AuditLogTable({
  filters: _filters,
  onFiltersChange: _onFiltersChange,
  fileFilter,
  onClearFileFilter,
}: AuditLogTableProps) {
  return (
    <div
      className="border rounded-lg p-4 bg-card"
      data-testid="audit-log-table"
    >
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-lg font-semibold">Audit Log</h2>
        {fileFilter && (
          <button
            type="button"
            onClick={onClearFileFilter}
            className="text-sm text-muted-foreground hover:text-foreground"
            data-testid="clear-file-filter"
          >
            Clear filter: {fileFilter}
          </button>
        )}
      </div>
      {/* Audit log table will be implemented in a later step */}
      <p className="text-muted-foreground text-sm">
        Audit log entries will appear here.
      </p>
    </div>
  );
}
