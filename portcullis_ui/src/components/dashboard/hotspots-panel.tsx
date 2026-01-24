import type { DashboardFilters } from "@/types/dashboard";

interface HotspotsPanelProps {
  /** Current filter state */
  filters: DashboardFilters;
  /** Callback when a file is clicked */
  onFileClick: (filePath: string) => void;
}

/**
 * Panel showing files with the most risk events.
 * Clicking a file filters the audit log to show only that file's events.
 */
export function HotspotsPanel({ filters, onFileClick }: HotspotsPanelProps) {
  return (
    <div className="border rounded-lg p-4 bg-card" data-testid="hotspots-panel">
      <h2 className="text-lg font-semibold mb-4">Hotspots</h2>
      {/* Hotspots list will be implemented in a later step */}
      <p className="text-muted-foreground text-sm">
        Files with the most risk events will appear here.
      </p>
    </div>
  );
}
