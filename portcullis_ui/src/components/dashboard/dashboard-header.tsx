import { ThemeToggle } from "@/components/theme-toggle";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { TIME_RANGE_OPTIONS, type TimeRange } from "@/lib/constants/dashboard";

interface DashboardHeaderProps {
  /** Currently selected time range */
  timeRange: TimeRange;
  /** Callback when time range changes */
  onTimeRangeChange: (timeRange: TimeRange) => void;
}

/**
 * Dashboard header with title, time range selector, and theme toggle.
 * Uses a sticky position with backdrop blur for a modern look.
 */
export function DashboardHeader({
  timeRange,
  onTimeRangeChange,
}: DashboardHeaderProps) {
  return (
    <header
      className="sticky top-0 z-50 w-full border-b bg-background/95 backdrop-blur supports-backdrop-filter:bg-background/60"
      data-testid="dashboard-header"
    >
      <div className="container mx-auto px-4 h-14 flex items-center justify-between">
        <h1
          className="text-xl font-bold tracking-tight"
          data-testid="dashboard-title"
        >
          PORTCULLIS
        </h1>

        <div className="flex items-center gap-4">
          <Select
            value={timeRange}
            onValueChange={(value) => onTimeRangeChange(value as TimeRange)}
          >
            <SelectTrigger
              className="w-40"
              data-testid="time-range-selector"
            >
              <SelectValue placeholder="Select time range" />
            </SelectTrigger>
            <SelectContent data-testid="time-range-options">
              {TIME_RANGE_OPTIONS.map((option) => (
                <SelectItem
                  key={option.value}
                  value={option.value}
                  data-testid={`time-range-${option.value}`}
                >
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
