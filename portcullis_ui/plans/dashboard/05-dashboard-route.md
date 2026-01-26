# Step 05: Dashboard Route

## Objective

Create the main dashboard route with URL search params for filtering, using TanStack Router's type-safe search params validation with Zod.

## Architecture

```
src/routes/
├── __root.tsx           # Updated with ThemeProvider
└── index.tsx            # Dashboard page with search params
```

## Implementation

### 1. Update Route with Search Params (`src/routes/index.tsx`)

```tsx
import { createFileRoute } from "@tanstack/react-router";
import { z } from "zod";

import { DashboardLayout } from "@/components/dashboard/dashboard-layout";

/**
 * Zod schema for validating dashboard URL search parameters.
 * All params have defaults so the page works without any query string.
 */
const dashboardSearchSchema = z.object({
  /** Time range filter: 24h, 7d, or 30d */
  timeRange: z.enum(["24h", "7d", "30d"]).default("7d").catch("7d"),
  /** Risk levels to filter by (empty array = show all) */
  riskLevels: z
    .array(z.enum(["low", "medium", "high", "critical"]))
    .default([])
    .catch([]),
  /** Action types to filter by (empty array = show all) */
  actionTypes: z
    .array(z.enum(["proceed", "block", "override"]))
    .default([])
    .catch([]),
  /** File path substring filter */
  fileFilter: z.string().optional().catch(undefined),
  /** Current page number (1-indexed) */
  page: z.number().int().positive().default(1).catch(1),
});

/** Inferred type from the search schema */
export type DashboardSearch = z.infer<typeof dashboardSearchSchema>;

export const Route = createFileRoute("/")({
  component: DashboardPage,
  validateSearch: dashboardSearchSchema,
});

/**
 * Main dashboard page component.
 * Renders the full dashboard layout with all widgets.
 */
function DashboardPage() {
  return <DashboardLayout />;
}
```

### 2. Create Dashboard Layout (`src/components/dashboard/dashboard-layout.tsx`)

```tsx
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
    <div 
      className="min-h-screen bg-background"
      data-testid="dashboard-layout"
    >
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
            <HotspotsPanel
              filters={filters}
              onFileClick={handleFileClick}
            />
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
```

### 3. Create Dashboard Header (`src/components/dashboard/dashboard-header.tsx`)

```tsx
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
 */
export function DashboardHeader({
  timeRange,
  onTimeRangeChange,
}: DashboardHeaderProps) {
  return (
    <header 
      className="sticky top-0 z-50 w-full border-b bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/60"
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
              className="w-[160px]"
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
```

## Data Test IDs for Playwright

| Element | Test ID |
|---------|---------|
| Dashboard container | `dashboard-layout` |
| Header | `dashboard-header` |
| Title | `dashboard-title` |
| Time range selector | `time-range-selector` |
| Time range dropdown | `time-range-options` |
| Time range option (24h) | `time-range-24h` |
| Time range option (7d) | `time-range-7d` |
| Time range option (30d) | `time-range-30d` |
| Risk distribution section | `risk-distribution-section` |
| Stats section | `stats-section` |
| Hotspots section | `hotspots-section` |
| Overrides section | `overrides-section` |
| Audit log section | `audit-log-section` |

## URL Search Param Examples

```
/                           # Default: 7d, all risk levels, all actions, page 1
/?timeRange=24h            # Last 24 hours
/?riskLevels=high&riskLevels=critical  # Only HIGH and CRITICAL
/?actionTypes=override     # Only overrides
/?fileFilter=scip_service  # Filter by file path
/?page=2                   # Page 2 of results
/?timeRange=30d&riskLevels=high&page=2  # Combined filters
```

## Verification Checklist

- [ ] Route renders without errors
- [ ] Search params are validated correctly
- [ ] Invalid search params fall back to defaults
- [ ] URL updates when filters change
- [ ] Page resets to 1 when filters change
- [ ] All data-testid attributes are present

## Prompt for Implementation

```
Create the dashboard route with URL search params for the Portcullis dashboard.

1. Update src/routes/index.tsx with:
   - Zod schema for search params (timeRange, riskLevels, actionTypes, fileFilter, page)
   - Default values and catch handlers for invalid params
   - Export DashboardSearch type
   - Render DashboardLayout component

2. Create src/components/dashboard/dashboard-layout.tsx with:
   - useSearch and useNavigate hooks from TanStack Router
   - Convert search params to DashboardFilters type
   - updateFilters function that resets page to 1
   - handleFileClick and clearFileFilter handlers
   - Render all dashboard sections with data-testid attributes

3. Create src/components/dashboard/dashboard-header.tsx with:
   - PORTCULLIS title
   - Time range Select dropdown using shadcn Select
   - ThemeToggle component
   - Sticky header with backdrop blur
   - data-testid attributes for testing

All components need TSDoc comments for props and handlers.
```
