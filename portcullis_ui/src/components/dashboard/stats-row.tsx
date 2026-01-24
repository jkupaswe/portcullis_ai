import type { DashboardFilters } from "@/types/dashboard";

interface StatsRowProps {
  /** Current filter state */
  filters: DashboardFilters;
}

/**
 * Row of summary statistics cards showing key metrics.
 * Displays total events, blocked count, override count, etc.
 */
export function StatsRow({ filters }: StatsRowProps) {
  return (
    <div
      className="grid grid-cols-2 md:grid-cols-4 gap-4"
      data-testid="stats-row"
    >
      {/* Stats cards will be implemented in a later step */}
      <div className="p-4 border rounded-lg bg-card">
        <p className="text-sm text-muted-foreground">Total Events</p>
        <p className="text-2xl font-bold">--</p>
      </div>
      <div className="p-4 border rounded-lg bg-card">
        <p className="text-sm text-muted-foreground">Blocked</p>
        <p className="text-2xl font-bold">--</p>
      </div>
      <div className="p-4 border rounded-lg bg-card">
        <p className="text-sm text-muted-foreground">Overrides</p>
        <p className="text-2xl font-bold">--</p>
      </div>
      <div className="p-4 border rounded-lg bg-card">
        <p className="text-sm text-muted-foreground">Proceeded</p>
        <p className="text-2xl font-bold">--</p>
      </div>
    </div>
  );
}
