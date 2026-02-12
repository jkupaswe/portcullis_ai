import { useNavigate } from "@tanstack/react-router";
import { Home } from "lucide-react";

import { PortcullisLogo } from "@/components/portcullis-logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { TIME_RANGE_OPTIONS, type TimeRange } from "@/lib/constants/dashboard";

const LOGO_SIZE = 20;
const HOME_BUTTON_LABEL = "Back to search";

interface DashboardHeaderProps {
  /** Currently selected time range */
  timeRange: TimeRange;
  /** Callback when time range changes */
  onTimeRangeChange: (timeRange: TimeRange) => void;
}

/**
 * @description Dashboard header with branding, navigation, and controls.
 * @param props - Dashboard header props.
 * @returns The dashboard header element.
 */
export function DashboardHeader({
  timeRange,
  onTimeRangeChange,
}: DashboardHeaderProps) {
  const navigate = useNavigate();

  /**
   * @description Returns the user to the search page and clears repo filters.
   * @returns void
   */
  const handleHomeClick = () => {
    void navigate({ to: "/search" });
  };

  return (
    <header
      className="sticky top-0 z-50 w-full border-b bg-background/95 backdrop-blur supports-backdrop-filter:bg-background/60"
      data-testid="dashboard-header"
    >
      <div className="container mx-auto px-4 h-14 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <PortcullisLogo size={LOGO_SIZE} className="text-foreground" />
          <h1
            className="text-xl font-bold tracking-tight"
            data-testid="dashboard-title"
          >
            Portcullis AI
          </h1>
        </div>

        <div className="flex items-center gap-4">
          <Button
            variant="ghost"
            size="icon"
            aria-label={HOME_BUTTON_LABEL}
            data-testid="dashboard-home"
            onClick={handleHomeClick}
          >
            <Home className="h-4 w-4" />
          </Button>
          <Select
            value={timeRange}
            onValueChange={(value) => onTimeRangeChange(value as TimeRange)}
          >
            <SelectTrigger className="w-40" data-testid="time-range-selector">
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
