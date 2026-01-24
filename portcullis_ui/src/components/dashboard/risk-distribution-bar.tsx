import type { DashboardFilters } from "@/types/dashboard";

interface RiskDistributionBarProps {
  /** Current filter state */
  filters: DashboardFilters;
}

/**
 * Horizontal bar showing the distribution of risk levels.
 * Each segment is proportionally sized based on the count.
 */
export function RiskDistributionBar({ filters }: RiskDistributionBarProps) {
  return (
    <div data-testid="risk-distribution-bar">
      {/* Risk distribution bar will be implemented in a later step */}
      <div className="h-4 bg-muted rounded-full overflow-hidden flex">
        <div className="bg-green-500 h-full" style={{ width: "25%" }} />
        <div className="bg-yellow-500 h-full" style={{ width: "25%" }} />
        <div className="bg-orange-500 h-full" style={{ width: "25%" }} />
        <div className="bg-red-500 h-full" style={{ width: "25%" }} />
      </div>
      <div className="flex justify-between text-sm text-muted-foreground mt-2">
        <span>Low</span>
        <span>Medium</span>
        <span>High</span>
        <span>Critical</span>
      </div>
    </div>
  );
}
