# Subplan 05: Suspense Integration

## Objective

Add Suspense boundaries around dashboard components to show loading fallbacks while data is being fetched. Migrate from `useQuery` to `useSuspenseQuery` for components that should suspend during loading.

## Prerequisites

- [04-update-query-options.md](04-update-query-options.md) completed

## Files to Modify

| File | Change |
|------|--------|
| `src/components/dashboard/dashboard-layout.tsx` | Add Suspense boundaries |
| `src/components/dashboard/stats-row.tsx` | Use useSuspenseQuery |
| `src/components/dashboard/risk-distribution-bar.tsx` | Use useSuspenseQuery |
| `src/components/dashboard/hotspots-panel.tsx` | Use useSuspenseQuery |
| `src/components/dashboard/overrides-panel.tsx` | Use useSuspenseQuery |
| `src/components/dashboard/audit-log-table.tsx` | Use useSuspenseQuery |

## Files to Create

| File | Purpose |
|------|---------|
| `src/components/dashboard/suspense-fallbacks.tsx` | Skeleton loading components for each section |

## Suspense Architecture

```
<DashboardLayout>
  <Suspense fallback={<RiskDistributionSkeleton />}>
    <RiskDistributionBar />  ← useSuspenseQuery
  </Suspense>

  <Suspense fallback={<StatsRowSkeleton />}>
    <StatsRow />  ← useSuspenseQuery
  </Suspense>

  <div className="grid">
    <Suspense fallback={<HotspotsPanelSkeleton />}>
      <HotspotsPanel />  ← useSuspenseQuery
    </Suspense>

    <Suspense fallback={<OverridesPanelSkeleton />}>
      <OverridesPanel />  ← useSuspenseQuery
    </Suspense>
  </div>

  <Suspense fallback={<AuditLogTableSkeleton />}>
    <AuditLogTable />  ← useSuspenseQuery
  </Suspense>
</DashboardLayout>
```

## Implementation Steps

### Step 1: Create Suspense Fallback Components

Create `src/components/dashboard/suspense-fallbacks.tsx`:

```typescript
/**
 * Skeleton loading components for Suspense fallbacks.
 *
 * These components match the layout of the actual dashboard sections
 * to prevent layout shift when data loads.
 */

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Skeleton for the risk distribution bar chart.
 */
export function RiskDistributionSkeleton() {
  return (
    <Card data-testid="risk-distribution-skeleton">
      <CardHeader className="pb-2">
        <CardTitle className="text-lg">Risk Distribution</CardTitle>
      </CardHeader>
      <CardContent>
        <Skeleton className="h-8 w-full mb-4" />
        <div className="flex justify-between">
          {["low", "medium", "high", "critical"].map((level) => (
            <div key={level} className="flex items-center gap-2">
              <Skeleton className="h-3 w-3 rounded-full" />
              <Skeleton className="h-4 w-12" />
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

/**
 * Skeleton for the stats row with 4 stat cards.
 */
export function StatsRowSkeleton() {
  return (
    <div
      className="grid grid-cols-2 md:grid-cols-4 gap-4"
      data-testid="stats-row-skeleton"
    >
      {Array.from({ length: 4 }).map((_, i) => (
        <Card key={i}>
          <CardContent className="pt-6">
            <Skeleton className="h-4 w-24 mb-2" />
            <Skeleton className="h-8 w-16" />
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

/**
 * Skeleton for the hotspots panel.
 */
export function HotspotsPanelSkeleton() {
  return (
    <Card data-testid="hotspots-panel-skeleton">
      <CardHeader>
        <CardTitle className="text-lg">File Hotspots</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className="flex items-center justify-between">
            <Skeleton className="h-4 w-48" />
            <Skeleton className="h-5 w-12" />
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

/**
 * Skeleton for the overrides panel.
 */
export function OverridesPanelSkeleton() {
  return (
    <Card data-testid="overrides-panel-skeleton">
      <CardHeader>
        <CardTitle className="text-lg">Recent Overrides</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className="space-y-1">
            <Skeleton className="h-4 w-32" />
            <Skeleton className="h-3 w-48" />
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

/**
 * Skeleton for the audit log table.
 */
export function AuditLogTableSkeleton() {
  return (
    <Card data-testid="audit-log-table-skeleton">
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <CardTitle className="text-lg">Audit Log</CardTitle>
          <Skeleton className="h-8 w-32" />
        </div>
      </CardHeader>
      <CardContent>
        <div className="space-y-2">
          {/* Table header skeleton */}
          <div className="flex gap-4 pb-2 border-b">
            <Skeleton className="h-4 w-24" />
            <Skeleton className="h-4 w-16" />
            <Skeleton className="h-4 w-16" />
            <Skeleton className="h-4 flex-1" />
            <Skeleton className="h-4 w-20" />
          </div>
          {/* Table rows skeleton */}
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="flex gap-4 py-2">
              <Skeleton className="h-4 w-24" />
              <Skeleton className="h-5 w-16" />
              <Skeleton className="h-5 w-16" />
              <Skeleton className="h-4 flex-1" />
              <Skeleton className="h-4 w-20" />
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
```

### Step 2: Update Dashboard Layout with Suspense Boundaries

Modify `src/components/dashboard/dashboard-layout.tsx`:

```typescript
import { Suspense } from "react";
import { useSearch, useNavigate } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";

import { DashboardHeader } from "./dashboard-header";
import { StatsRow } from "./stats-row";
import { RiskDistributionBar } from "./risk-distribution-bar";
import { HotspotsPanel } from "./hotspots-panel";
import { OverridesPanel } from "./overrides-panel";
import { AuditLogTable } from "./audit-log-table";
import {
  RiskDistributionSkeleton,
  StatsRowSkeleton,
  HotspotsPanelSkeleton,
  OverridesPanelSkeleton,
  AuditLogTableSkeleton,
} from "./suspense-fallbacks";

import { hotspotsQueryOptions } from "@/lib/queries/dashboard-queries";
import type { DashboardSearch } from "@/routes/index";
import type { DashboardFilters } from "@/types/dashboard";

/**
 * Main dashboard layout component.
 * Orchestrates the data fetching and renders all dashboard sections.
 * Each section is wrapped in Suspense for independent loading.
 */
export function DashboardLayout() {
  const search = useSearch({ from: "/" });
  const navigate = useNavigate({ from: "/" });

  const filters: DashboardFilters = {
    timeRange: search.timeRange,
    riskLevels: search.riskLevels,
    actionTypes: search.actionTypes,
    fileFilter: search.fileFilter,
    page: search.page,
  };

  // Fetch hotspots for the header combobox (not suspended, needed for header)
  const hotspotsQuery = useQuery(
    hotspotsQueryOptions({
      timeRange: filters.timeRange,
      riskLevels: filters.riskLevels,
      actionTypes: filters.actionTypes,
    })
  );

  const fileList =
    hotspotsQuery.data?.map((hotspot) => hotspot.filePath) ?? [];

  const updateFilters = (updates: Partial<DashboardSearch>) => {
    navigate({
      search: (prev) => ({
        ...prev,
        ...updates,
        page: "page" in updates ? updates.page : 1,
      }),
      replace: true,
    });
  };

  const handleFileFilterChange = (filePath?: string) => {
    updateFilters({ fileFilter: filePath });
  };

  const handleFileClick = (filePath: string) => {
    if (filePath === filters.fileFilter) {
      updateFilters({ fileFilter: undefined });
    } else {
      updateFilters({ fileFilter: filePath });
    }
  };

  const clearFileFilter = () => {
    updateFilters({ fileFilter: undefined });
  };

  return (
    <div className="min-h-screen bg-background" data-testid="dashboard-layout">
      <DashboardHeader
        timeRange={filters.timeRange}
        onTimeRangeChange={(timeRange) => updateFilters({ timeRange })}
        fileFilter={filters.fileFilter}
        onFileFilterChange={handleFileFilterChange}
        files={fileList}
        isLoadingFiles={hotspotsQuery.isLoading}
      />

      <main className="container mx-auto px-4 py-6 space-y-6">
        {/* Risk Distribution Bar */}
        <section data-testid="risk-distribution-section">
          <Suspense fallback={<RiskDistributionSkeleton />}>
            <RiskDistributionBar filters={filters} />
          </Suspense>
        </section>

        {/* Summary Stats Cards */}
        <section data-testid="stats-section">
          <Suspense fallback={<StatsRowSkeleton />}>
            <StatsRow filters={filters} />
          </Suspense>
        </section>

        {/* Two-column layout: Hotspots and Overrides */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <section data-testid="hotspots-section">
            <Suspense fallback={<HotspotsPanelSkeleton />}>
              <HotspotsPanel filters={filters} onFileClick={handleFileClick} />
            </Suspense>
          </section>

          <section data-testid="overrides-section">
            <Suspense fallback={<OverridesPanelSkeleton />}>
              <OverridesPanel filters={filters} />
            </Suspense>
          </section>
        </div>

        {/* Audit Log Table */}
        <section data-testid="audit-log-section">
          <Suspense fallback={<AuditLogTableSkeleton />}>
            <AuditLogTable
              filters={filters}
              onFiltersChange={updateFilters}
              fileFilter={filters.fileFilter}
              onClearFileFilter={clearFileFilter}
            />
          </Suspense>
        </section>
      </main>
    </div>
  );
}
```

### Step 3: Update Components to Use useSuspenseQuery

For each component, replace `useQuery` with `useSuspenseQuery` and remove manual loading state handling.

**Example: StatsRow**

```typescript
// Before
import { useQuery } from "@tanstack/react-query";

export function StatsRow({ filters }: StatsRowProps) {
  const { data, isLoading } = useQuery(dashboardStatsQueryOptions(filters));

  if (isLoading) {
    return <LoadingSkeleton />;
  }

  return <div>{/* render data */}</div>;
}

// After
import { useSuspenseQuery } from "@tanstack/react-query";

export function StatsRow({ filters }: StatsRowProps) {
  const { data } = useSuspenseQuery(dashboardStatsQueryOptions(filters));

  // No loading check needed - Suspense handles it
  return <div>{/* render data */}</div>;
}
```

Apply this pattern to:
- `stats-row.tsx`
- `risk-distribution-bar.tsx`
- `hotspots-panel.tsx`
- `overrides-panel.tsx`
- `audit-log-table.tsx`

## Agent Prompt

```
Add Suspense integration to the dashboard for loading states:

1. Create `src/components/dashboard/suspense-fallbacks.tsx` with skeleton components:
   - RiskDistributionSkeleton
   - StatsRowSkeleton
   - HotspotsPanelSkeleton
   - OverridesPanelSkeleton
   - AuditLogTableSkeleton
   Each should have a data-testid and match the layout of the actual component.

2. Update `src/components/dashboard/dashboard-layout.tsx`:
   - Import Suspense from React
   - Import all skeleton components from ./suspense-fallbacks
   - Wrap each section in <Suspense fallback={<SkeletonComponent />}>
   - Keep the header outside Suspense (it needs the hotspotsQuery for file list)

3. Update each dashboard component to use useSuspenseQuery:
   - stats-row.tsx
   - risk-distribution-bar.tsx
   - hotspots-panel.tsx
   - overrides-panel.tsx
   - audit-log-table.tsx

   For each component:
   - Replace useQuery with useSuspenseQuery from @tanstack/react-query
   - Remove the isLoading/isPending checks and skeleton rendering
   - Remove the loading skeleton JSX from the component
   - Keep error handling in place (useSuspenseQuery still has error state)

4. Update the index export in src/components/dashboard/index.ts to include
   the new suspense-fallbacks module.

The goal is: each section loads independently, shows its skeleton while fetching,
and renders when data is ready. Components should NOT render their own skeletons.
```

## Validation Steps

### 1. TypeScript Compilation

```bash
pnpm exec tsc --noEmit
```

Expected: No type errors.

### 2. Dev Server Visual Check

```bash
pnpm dev
```

1. Open http://localhost:3000
2. Open DevTools → Network tab
3. Set network throttling to "Slow 3G"
4. Refresh the page
5. Observe: Each section should show its skeleton independently
6. As data arrives, sections should render one by one

### 3. Suspense Boundary Test

In browser console:

```javascript
// Should see Suspense fallbacks in React DevTools
// Each section should be wrapped in Suspense
```

### 4. Test Data-TestIDs

```bash
# Check that skeleton testids exist
grep -r "data-testid.*skeleton" src/components/dashboard/
```

Expected: All 5 skeleton components have data-testid attributes.

### 5. Biome Lint Check

```bash
pnpm exec biome check src/components/dashboard/
```

Expected: No lint errors.

### 6. No Duplicate Skeletons

Verify components no longer render their own skeletons:

```bash
# Search for Skeleton imports in component files (should only be in suspense-fallbacks)
grep -l "import.*Skeleton" src/components/dashboard/*.tsx
```

Expected: Only `suspense-fallbacks.tsx` should import Skeleton.

## Commit Message

```
feat(dashboard): add Suspense boundaries for independent loading

- Create suspense-fallbacks.tsx with skeleton components for each section
- Wrap dashboard sections in Suspense boundaries
- Migrate components from useQuery to useSuspenseQuery
- Remove inline loading state handling from components

Each dashboard section now loads independently, showing its skeleton
while data is being fetched. This improves perceived performance by
rendering data as it becomes available.
```

## Notes

### Why Keep useQuery for Header?

The `DashboardHeader` needs the file list for the combobox. Using `useSuspenseQuery` would suspend the entire header. Instead, we keep `useQuery` there and pass `isLoadingFiles` as a prop so the combobox can show its own loading state.

### Error Boundaries

With `useSuspenseQuery`, errors also bubble up and need to be caught by Error Boundaries. This is handled in [06-error-handling-retry.md](06-error-handling-retry.md).

## Next Steps

After validation and commit, proceed to [06-error-handling-retry.md](06-error-handling-retry.md) to add error boundaries and retry functionality.
