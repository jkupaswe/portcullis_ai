import type { DashboardFilters } from "@/types/dashboard";

interface OverridesPanelProps {
  /** Current filter state */
  filters: DashboardFilters;
}

/**
 * Panel showing recent override decisions.
 * Displays who overrode, when, and the reason given.
 */
export function OverridesPanel({ filters: _filters }: OverridesPanelProps) {
  return (
    <div
      className="border rounded-lg p-4 bg-card"
      data-testid="overrides-panel"
    >
      <h2 className="text-lg font-semibold mb-4">Recent Overrides</h2>
      {/* Overrides list will be implemented in a later step */}
      <p className="text-muted-foreground text-sm">
        Recent override decisions will appear here.
      </p>
    </div>
  );
}
