# Subplan 06: Error Handling & Retry

## Objective

Add error boundaries around Suspense boundaries to catch and display errors gracefully. Implement a retry button that allows users to refetch data after an error, with proper loading state management.

## Prerequisites

- [05-suspense-integration.md](05-suspense-integration.md) completed

## Files to Create

| File | Purpose |
|------|---------|
| `src/components/dashboard/error-fallback.tsx` | Error UI with retry button |

## Files to Modify

| File | Change |
|------|--------|
| `src/components/dashboard/dashboard-layout.tsx` | Add error boundaries |

## Error Handling Architecture

With `useSuspenseQuery`, errors bubble up and are caught by Error Boundaries. We'll use TanStack Query's `QueryErrorResetBoundary` to enable retry functionality.

```
<QueryErrorResetBoundary>
  {({ reset }) => (
    <ErrorBoundary onReset={reset} fallback={<ErrorFallback />}>
      <Suspense fallback={<Skeleton />}>
        <Component />  ← useSuspenseQuery, throws on error
      </Suspense>
    </ErrorBoundary>
  )}
</QueryErrorResetBoundary>
```

## Implementation Steps

### Step 1: Create Error Fallback Component

Create `src/components/dashboard/error-fallback.tsx`:

```typescript
/**
 * Error fallback component for dashboard sections.
 *
 * Displays when a section fails to load, with a retry button
 * that refetches the data.
 */

import { useState } from "react";
import { AlertCircle, RefreshCw } from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";

interface ErrorFallbackProps {
  /** Error that was caught */
  error: Error;
  /** Function to reset the error boundary and retry */
  resetErrorBoundary: () => void;
  /** Optional title for the section that failed */
  sectionName?: string;
}

/**
 * Error fallback with retry functionality.
 *
 * Shows the error message and a retry button. The button is disabled
 * while retrying to prevent multiple simultaneous requests.
 */
export function ErrorFallback({
  error,
  resetErrorBoundary,
  sectionName = "This section",
}: ErrorFallbackProps) {
  const [isRetrying, setIsRetrying] = useState(false);

  const handleRetry = async () => {
    setIsRetrying(true);
    // Small delay to show loading state
    await new Promise((resolve) => setTimeout(resolve, 100));
    resetErrorBoundary();
    // Note: isRetrying will be reset when component remounts after successful fetch
  };

  return (
    <Card
      className="border-destructive/50 bg-destructive/5"
      data-testid="error-fallback"
    >
      <CardContent className="pt-6">
        <div className="flex items-start gap-4">
          <AlertCircle className="h-5 w-5 text-destructive shrink-0 mt-0.5" />
          <div className="flex-1 space-y-2">
            <p className="text-sm font-medium text-destructive">
              {sectionName} failed to load
            </p>
            <p className="text-sm text-muted-foreground">
              {error.message || "An unexpected error occurred"}
            </p>
            <Button
              variant="outline"
              size="sm"
              onClick={handleRetry}
              disabled={isRetrying}
              className="mt-2"
              data-testid="error-retry-button"
            >
              {isRetrying ? (
                <>
                  <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                  Retrying...
                </>
              ) : (
                <>
                  <RefreshCw className="h-4 w-4 mr-2" />
                  Retry
                </>
              )}
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

/**
 * Minimal error fallback for inline use.
 * Used where a full card would be too prominent.
 */
export function InlineErrorFallback({
  error,
  resetErrorBoundary,
}: Omit<ErrorFallbackProps, "sectionName">) {
  const [isRetrying, setIsRetrying] = useState(false);

  const handleRetry = async () => {
    setIsRetrying(true);
    await new Promise((resolve) => setTimeout(resolve, 100));
    resetErrorBoundary();
  };

  return (
    <div
      className="flex items-center gap-2 text-sm text-destructive"
      data-testid="inline-error-fallback"
    >
      <AlertCircle className="h-4 w-4" />
      <span>{error.message || "Failed to load"}</span>
      <Button
        variant="ghost"
        size="sm"
        onClick={handleRetry}
        disabled={isRetrying}
        className="h-6 px-2"
      >
        {isRetrying ? (
          <RefreshCw className="h-3 w-3 animate-spin" />
        ) : (
          <RefreshCw className="h-3 w-3" />
        )}
      </Button>
    </div>
  );
}
```

### Step 2: Create Section Error Boundary Wrapper

Add a helper component to `dashboard-layout.tsx` or create a separate file:

```typescript
/**
 * SectionErrorBoundary wraps Suspense with error handling and retry.
 */

import { Suspense } from "react";
import { ErrorBoundary } from "react-error-boundary";
import { QueryErrorResetBoundary } from "@tanstack/react-query";

import { ErrorFallback } from "./error-fallback";

interface SectionErrorBoundaryProps {
  children: React.ReactNode;
  fallback: React.ReactNode;
  sectionName: string;
}

export function SectionErrorBoundary({
  children,
  fallback,
  sectionName,
}: SectionErrorBoundaryProps) {
  return (
    <QueryErrorResetBoundary>
      {({ reset }) => (
        <ErrorBoundary
          onReset={reset}
          fallbackRender={({ error, resetErrorBoundary }) => (
            <ErrorFallback
              error={error}
              resetErrorBoundary={resetErrorBoundary}
              sectionName={sectionName}
            />
          )}
        >
          <Suspense fallback={fallback}>{children}</Suspense>
        </ErrorBoundary>
      )}
    </QueryErrorResetBoundary>
  );
}
```

### Step 3: Update Dashboard Layout

Update `src/components/dashboard/dashboard-layout.tsx` to use the error boundary wrapper:

```typescript
import { Suspense } from "react";
import { useSearch, useNavigate } from "@tanstack/react-router";
import { useQuery, QueryErrorResetBoundary } from "@tanstack/react-query";
import { ErrorBoundary } from "react-error-boundary";

import { DashboardHeader } from "./dashboard-header";
import { StatsRow } from "./stats-row";
import { RiskDistributionBar } from "./risk-distribution-bar";
import { HotspotsPanel } from "./hotspots-panel";
import { OverridesPanel } from "./overrides-panel";
import { AuditLogTable } from "./audit-log-table";
import { ErrorFallback } from "./error-fallback";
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

// ... (filters and handlers same as before)

export function DashboardLayout() {
  // ... existing setup code ...

  return (
    <div className="min-h-screen bg-background" data-testid="dashboard-layout">
      <DashboardHeader {...headerProps} />

      <main className="container mx-auto px-4 py-6 space-y-6">
        {/* Risk Distribution Bar */}
        <section data-testid="risk-distribution-section">
          <QueryErrorResetBoundary>
            {({ reset }) => (
              <ErrorBoundary
                onReset={reset}
                fallbackRender={({ error, resetErrorBoundary }) => (
                  <ErrorFallback
                    error={error}
                    resetErrorBoundary={resetErrorBoundary}
                    sectionName="Risk Distribution"
                  />
                )}
              >
                <Suspense fallback={<RiskDistributionSkeleton />}>
                  <RiskDistributionBar filters={filters} />
                </Suspense>
              </ErrorBoundary>
            )}
          </QueryErrorResetBoundary>
        </section>

        {/* Repeat pattern for other sections... */}
      </main>
    </div>
  );
}
```

### Step 4: Install react-error-boundary

If not already installed:

```bash
pnpm add react-error-boundary
```

## Agent Prompt

```
Add error handling with retry functionality to the dashboard:

1. Install react-error-boundary if not present:
   pnpm add react-error-boundary

2. Create `src/components/dashboard/error-fallback.tsx` with:
   - ErrorFallback component that shows:
     - Error icon (AlertCircle from lucide-react)
     - Section name that failed
     - Error message
     - Retry button with loading state
   - InlineErrorFallback for compact error display
   - Retry button should:
     - Be disabled while retrying (isRetrying state)
     - Show spinning RefreshCw icon while retrying
     - Call resetErrorBoundary on click
   - Add data-testid="error-fallback" and data-testid="error-retry-button"

3. Update `src/components/dashboard/dashboard-layout.tsx`:
   - Import QueryErrorResetBoundary from @tanstack/react-query
   - Import ErrorBoundary from react-error-boundary
   - Import ErrorFallback from ./error-fallback
   - Wrap each section in the pattern:
     <QueryErrorResetBoundary>
       {({ reset }) => (
         <ErrorBoundary
           onReset={reset}
           fallbackRender={({ error, resetErrorBoundary }) => (
             <ErrorFallback
               error={error}
               resetErrorBoundary={resetErrorBoundary}
               sectionName="Section Name"
             />
           )}
         >
           <Suspense fallback={<Skeleton />}>
             <Component />
           </Suspense>
         </ErrorBoundary>
       )}
     </QueryErrorResetBoundary>

4. Update src/components/dashboard/index.ts to export ErrorFallback.

The pattern ensures:
- Errors from useSuspenseQuery are caught by ErrorBoundary
- QueryErrorResetBoundary resets the query cache on retry
- Users can click Retry to refetch failed data
- Button is disabled during retry to prevent spam
```

## Validation Steps

### 1. Package Installation

```bash
pnpm list react-error-boundary
```

Expected: Package is listed.

### 2. TypeScript Compilation

```bash
pnpm exec tsc --noEmit
```

Expected: No type errors.

### 3. Error State Test

To test error handling, temporarily break a query:

```typescript
// In events.functions.ts, temporarily add:
export const getDashboardStats = createServerFn({ method: "GET" })
  .validator(...)
  .handler(async () => {
    throw new Error("Test error: Stats failed to load");
  });
```

1. Open http://localhost:3000
2. Stats section should show error fallback
3. Click "Retry" button
4. Button should show spinning icon and be disabled
5. After retry, error should show again (since we're still throwing)
6. Revert the temporary change

### 4. Retry Button Disabled State

1. Open DevTools
2. Throttle network to offline
3. Refresh page
4. All sections should show errors
5. Click a retry button
6. Button should be disabled and show "Retrying..."
7. Button should not be clickable while disabled

### 5. Biome Lint Check

```bash
pnpm exec biome check src/components/dashboard/
```

Expected: No lint errors.

## Commit Message

```
feat(dashboard): add error boundaries with retry functionality

- Add react-error-boundary package
- Create ErrorFallback component with retry button
- Wrap dashboard sections in QueryErrorResetBoundary + ErrorBoundary
- Retry button disables during retry to prevent spam

Errors from PostHog API or network failures now show a user-friendly
error message with the ability to retry. Stale data is shown when
available (TanStack Query default behavior).
```

## Notes

### Stale Data Behavior

TanStack Query's default `networkMode` is `'online'`, meaning:

1. If there's cached data, it's shown even if stale
2. A background refetch is attempted
3. If the refetch fails, the stale data remains visible
4. The error only surfaces if there's no cached data

This matches the user's requirement: "show stale data as default."

### ErrorBoundary vs Component Error State

We could alternatively handle errors inside each component:

```typescript
const { data, error, refetch } = useSuspenseQuery(...);

if (error) {
  return <ErrorFallback error={error} resetErrorBoundary={refetch} />;
}
```

However, `useSuspenseQuery` throws errors, so we need ErrorBoundary. The pattern we're using is recommended by TanStack Query docs.

## Next Steps

After validation and commit, proceed to [07-server-side-pagination.md](07-server-side-pagination.md) to implement server-side pagination for the audit log.
