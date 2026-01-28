# Subplan 07: Server-Side Pagination

## Objective

Implement server-side pagination for the audit log table using HogQL `LIMIT` and `OFFSET`. Integrate properly with TanStack Table for UI controls while maintaining the server as the source of truth for pagination state.

## Prerequisites

- [06-error-handling-retry.md](06-error-handling-retry.md) completed
- Existing audit log table uses TanStack Table

## Current State

The current audit log implementation:
- Fetches all events client-side
- Uses TanStack Table's pagination state
- Paginates in memory

## Target State

The new implementation:
- Pagination state lives in URL search params (`page` parameter)
- Each page change triggers a new server function call with `LIMIT`/`OFFSET`
- TanStack Table displays the current page's data
- Total count comes from a separate count query

## Files to Modify

| File | Change |
|------|--------|
| `src/components/dashboard/audit-log-table.tsx` | Update pagination to use server-side |

## Pagination Flow

```
User clicks "Next Page"
        │
        ▼
updateFilters({ page: 2 })
        │
        ▼
URL updates: ?page=2
        │
        ▼
DashboardFilters.page = 2
        │
        ▼
auditLogQueryOptions(filters) creates new queryKey
        │
        ▼
TanStack Query fetches with offset = (2-1) * 25 = 25
        │
        ▼
Server function calls PostHog with LIMIT 25 OFFSET 25
        │
        ▼
Returns 25 events + totalCount
        │
        ▼
UI renders page 2 with "Page 2 of N"
```

## Implementation Steps

### Step 1: Verify Query Options Calculate Offset

In `dashboard-queries.ts`, confirm offset calculation:

```typescript
export function auditLogQueryOptions(filters: DashboardFilters) {
  const offset = (filters.page - 1) * AUDIT_LOG_PAGE_SIZE;

  return queryOptions({
    queryKey: ["auditLog", filters] as const,
    queryFn: async (): Promise<{ events: RiskEvent[]; totalCount: number }> => {
      return getAuditLogEvents({
        data: {
          filters,
          limit: AUDIT_LOG_PAGE_SIZE,
          offset,
        },
      });
    },
    staleTime: QUERY_STALE_TIME_MS,
  });
}
```

### Step 2: Update Audit Log Table Pagination

The `audit-log-table.tsx` should:

1. Use `filters.page` as the current page (URL-driven)
2. Calculate `totalPages` from `totalCount` returned by server
3. Call `onFiltersChange({ page: newPage })` for navigation
4. Disable Next button when on last page
5. Disable Previous button when on first page

```typescript
/**
 * Audit log table with server-side pagination.
 *
 * Pagination is URL-driven: the `page` parameter in filters determines
 * which page to fetch. TanStack Table is used for rendering and sorting,
 * but pagination is controlled externally.
 */

import { useSuspenseQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { Button } from "@/components/ui/button";
import { auditLogQueryOptions } from "@/lib/queries/dashboard-queries";
import { AUDIT_LOG_PAGE_SIZE } from "@/lib/constants/dashboard";
import type { DashboardFilters } from "@/types/dashboard";
import type { DashboardSearch } from "@/routes/index";

interface AuditLogTableProps {
  filters: DashboardFilters;
  onFiltersChange: (updates: Partial<DashboardSearch>) => void;
  fileFilter?: string;
  onClearFileFilter: () => void;
}

export function AuditLogTable({
  filters,
  onFiltersChange,
  fileFilter,
  onClearFileFilter,
}: AuditLogTableProps) {
  const { data } = useSuspenseQuery(auditLogQueryOptions(filters));

  const events = data.events;
  const totalCount = data.totalCount;
  const totalPages = Math.ceil(totalCount / AUDIT_LOG_PAGE_SIZE);
  const currentPage = filters.page;

  const canPreviousPage = currentPage > 1;
  const canNextPage = currentPage < totalPages;

  const goToPage = (page: number) => {
    onFiltersChange({ page });
  };

  const previousPage = () => {
    if (canPreviousPage) {
      goToPage(currentPage - 1);
    }
  };

  const nextPage = () => {
    if (canNextPage) {
      goToPage(currentPage + 1);
    }
  };

  return (
    <Card data-testid="audit-log-table">
      {/* ... header and table content ... */}

      {/* Pagination Controls */}
      <div className="flex items-center justify-between px-4 py-4 border-t">
        <div className="text-sm text-muted-foreground">
          Showing {events.length} of {totalCount} events
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={previousPage}
            disabled={!canPreviousPage}
            data-testid="pagination-previous"
          >
            <ChevronLeft className="h-4 w-4 mr-1" />
            Previous
          </Button>

          <span className="text-sm text-muted-foreground px-2">
            Page {currentPage} of {totalPages || 1}
          </span>

          <Button
            variant="outline"
            size="sm"
            onClick={nextPage}
            disabled={!canNextPage}
            data-testid="pagination-next"
          >
            Next
            <ChevronRight className="h-4 w-4 ml-1" />
          </Button>
        </div>
      </div>
    </Card>
  );
}
```

### Step 3: Handle Empty State

When there are no events (totalCount = 0):

```typescript
{events.length === 0 ? (
  <div className="text-center py-8 text-muted-foreground">
    No events found for the current filters.
  </div>
) : (
  <Table>
    {/* ... table content ... */}
  </Table>
)}
```

### Step 4: Add Page Jump (Optional)

For better UX with many pages:

```typescript
<div className="flex items-center gap-2">
  <span className="text-sm text-muted-foreground">Go to page:</span>
  <Input
    type="number"
    min={1}
    max={totalPages}
    value={currentPage}
    onChange={(e) => {
      const page = parseInt(e.target.value, 10);
      if (page >= 1 && page <= totalPages) {
        goToPage(page);
      }
    }}
    className="w-16 h-8 text-center"
  />
</div>
```

## Agent Prompt

```
Implement server-side pagination for the audit log table:

1. Verify `src/lib/queries/dashboard-queries.ts`:
   - auditLogQueryOptions calculates offset: (filters.page - 1) * AUDIT_LOG_PAGE_SIZE
   - Returns { events: RiskEvent[], totalCount: number }

2. Update `src/components/dashboard/audit-log-table.tsx`:
   - Use useSuspenseQuery instead of useQuery (suspense is handled by parent)
   - Get events and totalCount from query data
   - Calculate totalPages = Math.ceil(totalCount / AUDIT_LOG_PAGE_SIZE)
   - currentPage = filters.page
   - canPreviousPage = currentPage > 1
   - canNextPage = currentPage < totalPages
   - Add previousPage/nextPage functions that call onFiltersChange({ page })
   - Add pagination controls at bottom of table:
     - "Showing X of Y events" text
     - Previous/Next buttons with ChevronLeft/ChevronRight icons
     - "Page X of Y" text
     - Buttons disabled when at first/last page
   - Handle empty state when events.length === 0
   - Add data-testid="pagination-previous" and data-testid="pagination-next"

3. Remove any TanStack Table pagination state management:
   - Pagination is now URL-driven via filters.page
   - TanStack Table is only used for rendering the table, not pagination
   - Keep any existing sorting or filtering TanStack Table does

4. The existing queryKey ["auditLog", filters] already includes page,
   so changing page will automatically refetch with new offset.
```

## Validation Steps

### 1. TypeScript Compilation

```bash
pnpm exec tsc --noEmit
```

Expected: No type errors.

### 2. Pagination UI Test

1. Open http://localhost:3000
2. Scroll to audit log table
3. Check pagination controls are visible
4. "Page 1 of N" should be displayed
5. "Previous" button should be disabled on page 1
6. Click "Next" → URL should update to `?page=2`
7. Page number should update to "Page 2 of N"
8. "Previous" button should now be enabled
9. Click "Previous" → Back to page 1

### 3. Network Request Verification

1. Open DevTools → Network tab
2. Click "Next" button
3. Observe server function RPC request
4. Request payload should include `offset: 25` (for page 2)
5. Response should have different events than page 1

### 4. Empty State Test

1. Apply a file filter that matches no events
2. Table should show "No events found" message
3. Pagination should show "Page 1 of 1" or similar

### 5. Direct URL Navigation

1. Navigate directly to `http://localhost:3000/?page=3`
2. Page 3 should load directly
3. Pagination should show "Page 3 of N"

### 6. Biome Lint Check

```bash
pnpm exec biome check src/components/dashboard/audit-log-table.tsx
```

Expected: No lint errors.

## Commit Message

```
feat(audit-log): implement server-side pagination

- Pagination state driven by URL params (filters.page)
- Each page change fetches from PostHog with LIMIT/OFFSET
- Add Previous/Next buttons with proper disabled states
- Show "Page X of Y" and "Showing X of Y events"
- Handle empty state when no events match filters

Server-side pagination ensures only the needed data is fetched,
reducing memory usage and improving performance for large datasets.
```

## Notes

### Why URL-Driven Pagination?

1. **Shareable links**: Users can share `?page=3` URLs
2. **Browser history**: Back button works naturally
3. **Single source of truth**: No sync issues between URL and state
4. **SSR-ready**: If we add SSR later, initial page is known

### TanStack Table Integration

TanStack Table can still be used for:
- Column sorting (client-side on current page)
- Column visibility
- Row expansion

But pagination is external (URL-controlled), not managed by TanStack Table's pagination state.

### Performance Consideration

Each page change triggers a new PostHog query. With `staleTime: 60000`, pages are cached for 1 minute. If a user navigates back to a previously visited page, the cached data is shown immediately.

## Next Steps

After validation and commit, proceed to [08-playwright-api-tests.md](08-playwright-api-tests.md) to create Playwright tests with API mocking.
