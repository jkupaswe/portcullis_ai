# Subplan 09: Existing Tests Validation

## Objective

Ensure all existing Playwright E2E tests continue to pass after the PostHog integration. This subplan focuses on identifying any breaking changes and updating existing tests as needed.

## Prerequisites

- [08-playwright-api-tests.md](08-playwright-api-tests.md) completed
- All previous integration steps completed

## Background: Existing Tests

The project has existing E2E tests in:

| File | Description |
|------|-------------|
| `e2e/dashboard.spec.ts` | Core dashboard functionality tests |
| `e2e/theme.spec.ts` | Theme switching tests |
| `e2e/file-filter.spec.ts` | File filtering tests |
| `e2e/fixtures/index.ts` | Test fixture exports |
| `e2e/fixtures/events.ts` | Mock event data |
| `e2e/fixtures/scenarios.ts` | Test scenario definitions |

## Potential Breaking Changes

### 1. Mock Data Source

**Before:** Tests relied on `window.__PORTCULLIS_TEST_EVENTS__` or internal mock data.

**After:** Data comes from server functions, which need to be mocked via route interception.

### 2. Loading States

**Before:** Data loaded synchronously from mock source.

**After:** Data loads via Suspense, showing skeletons first.

### 3. Error States

**Before:** No error handling in mock data.

**After:** ErrorBoundary wraps components.

### 4. Pagination

**Before:** Client-side pagination (all data loaded at once).

**After:** Server-side pagination (data fetched per page).

## Implementation Steps

### Step 1: Analyze Existing Tests

Read through each existing test file to understand what they test:

```bash
# List existing tests
ls -la e2e/*.spec.ts
```

Current tests to analyze:
- `e2e/dashboard.spec.ts`
- `e2e/theme.spec.ts`
- `e2e/file-filter.spec.ts`

### Step 2: Create Shared Mock Setup

Update `e2e/fixtures/index.ts` to export a shared mock setup:

```typescript
// e2e/fixtures/index.ts
import type { Page } from "@playwright/test";
import {
  createMockAuditLogResponse,
  createMockStatsResponse,
  createMockRiskDistributionResponse,
  createMockHotspotsResponse,
  createMockOverridesResponse,
} from "./api-mocks";

/**
 * Sets up standard API mocks for all tests.
 *
 * This should be called in beforeEach for any test that needs
 * dashboard data to be available.
 */
export async function setupStandardMocks(page: Page) {
  await page.route("**/_server/**", async (route) => {
    const url = route.request().url();

    if (url.includes("getAuditLogEvents")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(createMockAuditLogResponse(10, 50)),
      });
    } else if (url.includes("getDashboardStats")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(createMockStatsResponse()),
      });
    } else if (url.includes("getRiskDistribution")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(createMockRiskDistributionResponse()),
      });
    } else if (url.includes("getFileHotspots")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(createMockHotspotsResponse()),
      });
    } else if (url.includes("getRecentOverrides")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(createMockOverridesResponse()),
      });
    } else {
      await route.continue();
    }
  });
}

// Re-export existing fixtures
export * from "./events";
export * from "./scenarios";
```

### Step 3: Update dashboard.spec.ts

Add mock setup to existing dashboard tests:

```typescript
// e2e/dashboard.spec.ts
import { test, expect } from "@playwright/test";
import { setupStandardMocks } from "./fixtures";

test.describe("Dashboard", () => {
  test.beforeEach(async ({ page }) => {
    // Setup API mocks before each test
    await setupStandardMocks(page);
  });

  // ... existing tests remain the same ...
});
```

**Key changes:**

1. Import `setupStandardMocks` from fixtures
2. Add `beforeEach` hook to setup mocks
3. Update any assertions that relied on specific mock data values

### Step 4: Update theme.spec.ts

Theme tests should mostly work unchanged, but add mock setup in case they navigate to dashboard:

```typescript
// e2e/theme.spec.ts
import { test, expect } from "@playwright/test";
import { setupStandardMocks } from "./fixtures";

test.describe("Theme Functionality", () => {
  test.beforeEach(async ({ page }) => {
    await setupStandardMocks(page);
  });

  // ... existing tests ...
});
```

### Step 5: Update file-filter.spec.ts

File filter tests need mock setup and may need assertion updates:

```typescript
// e2e/file-filter.spec.ts
import { test, expect } from "@playwright/test";
import { setupStandardMocks } from "./fixtures";
import { createMockAuditLogResponse } from "./fixtures/api-mocks";

test.describe("File Filter", () => {
  test.beforeEach(async ({ page }) => {
    await setupStandardMocks(page);
  });

  // ... existing tests ...
});
```

### Step 6: Handle Suspense Loading in Tests

Update tests to wait for Suspense to resolve:

```typescript
// Pattern: Wait for skeleton to disappear
test("should load dashboard data", async ({ page }) => {
  await page.goto("/");

  // Wait for loading to complete
  await page.waitForLoadState("networkidle");

  // Or wait for skeleton to disappear
  await expect(page.getByTestId("stats-row-skeleton")).not.toBeVisible({
    timeout: 5000,
  });

  // Now check for actual content
  await expect(page.getByTestId("stats-row")).toBeVisible();
});
```

### Step 7: Update Pagination-Related Tests

Tests that relied on all data being available need updates for server-side pagination:

**Before:**
```typescript
// Might have expected all events visible at once
const rows = await page.locator('[data-testid^="audit-row-"]').all();
expect(rows.length).toBe(50); // All 50 events
```

**After:**
```typescript
// Only one page of events visible
const rows = await page.locator('[data-testid^="audit-row-"]').all();
expect(rows.length).toBe(10); // Only 10 per page
```

### Step 8: Create Test Migration Utility

If many tests need similar updates, create a utility:

```typescript
// e2e/fixtures/test-utils.ts
import type { Page } from "@playwright/test";

/**
 * Waits for dashboard to fully load.
 */
export async function waitForDashboardReady(page: Page) {
  await page.waitForLoadState("networkidle");

  // Ensure key components are visible
  await page.getByTestId("dashboard-layout").waitFor({ state: "visible" });
  await page.getByTestId("stats-row").waitFor({ state: "visible" });
}

/**
 * Navigates to dashboard and waits for it to load.
 */
export async function gotoDashboard(page: Page, path = "/") {
  await page.goto(path);
  await waitForDashboardReady(page);
}
```

## Agent Prompt

```
Validate and update existing Playwright tests for PostHog integration:

1. First, run all existing tests to see which fail:
   pnpm test:e2e

2. Create shared mock setup in e2e/fixtures/index.ts:
   - Export setupStandardMocks(page) function
   - Uses page.route() to intercept server function calls
   - Returns default mock responses for all endpoints

3. Update e2e/dashboard.spec.ts:
   - Import setupStandardMocks from fixtures
   - Add beforeEach hook: await setupStandardMocks(page)
   - Update any assertions that depend on specific data values
   - Add wait for networkidle or skeleton disappearance

4. Update e2e/theme.spec.ts:
   - Add setupStandardMocks in beforeEach
   - Theme tests should mostly work unchanged

5. Update e2e/file-filter.spec.ts:
   - Add setupStandardMocks in beforeEach
   - Update assertions for paginated data (only 10 events per page)

6. Create e2e/fixtures/test-utils.ts with helpers:
   - waitForDashboardReady(page) - waits for loading to complete
   - gotoDashboard(page, path?) - navigates and waits

7. Run tests again to verify all pass:
   pnpm test:e2e

For each test file, the pattern is:
  - Import setupStandardMocks
  - Add beforeEach with mock setup
  - Update assertions for new loading/pagination behavior
  - Use waitForLoadState("networkidle") after navigation

If a test fails due to specific mock data values, update the assertion
to match the values from createMock* functions in api-mocks.ts.
```

## Validation Steps

### 1. Run All Existing Tests First (Before Changes)

```bash
pnpm test:e2e
```

Document which tests fail. Expected failures:
- Tests that rely on immediate data availability (Suspense)
- Tests expecting specific mock data values
- Tests checking all events (pagination)

### 2. Make Updates Incrementally

Update one test file at a time, running tests after each:

```bash
# After updating dashboard.spec.ts
pnpm test:e2e e2e/dashboard.spec.ts

# After updating theme.spec.ts
pnpm test:e2e e2e/theme.spec.ts

# After updating file-filter.spec.ts
pnpm test:e2e e2e/file-filter.spec.ts
```

### 3. Run All Tests Together

```bash
pnpm test:e2e
```

Expected: All tests pass.

### 4. Run Tests in Parallel

```bash
pnpm test:e2e --workers=4
```

Expected: Tests pass with multiple workers (no shared state issues).

### 5. Run New API Tests Alongside Existing

```bash
pnpm test:e2e
```

Expected: Both old and new tests pass.

### 6. Check for Flaky Tests

```bash
# Run tests multiple times
for i in {1..5}; do pnpm test:e2e; done
```

Expected: Consistent results across all runs.

## Common Issues and Solutions

### Issue 1: Test Times Out Waiting for Data

**Cause:** Suspense boundary not resolving because mocks aren't set up.

**Solution:** Ensure `setupStandardMocks(page)` is called in `beforeEach`.

### Issue 2: Wrong Number of Rows

**Cause:** Test expects all data, but pagination limits to 10 per page.

**Solution:** Update assertion to expect 10 rows, or set mock to return expected count.

### Issue 3: Skeleton Still Visible

**Cause:** Mock response delayed or not matching route pattern.

**Solution:**
1. Check that route pattern matches actual requests
2. Verify mock response shape matches expected types
3. Add longer timeout: `{ timeout: 10000 }`

### Issue 4: Theme Tests Fail

**Cause:** Theme tests navigating to dashboard without mocks.

**Solution:** Add `setupStandardMocks(page)` to theme tests.

### Issue 5: Filter Tests Fail

**Cause:** Filter tests expect client-side filtering of all data.

**Solution:** 
1. If filters are now server-side, mock different responses based on filter params
2. If filters are still client-side on fetched page, assertions work on current page data

## Commit Message

```
test(e2e): update existing tests for PostHog integration

- Add setupStandardMocks helper to e2e/fixtures/index.ts
- Update dashboard.spec.ts to use mock setup
- Update theme.spec.ts to use mock setup
- Update file-filter.spec.ts to use mock setup
- Add test-utils.ts with waitForDashboardReady helper
- Update assertions for Suspense loading states
- Update assertions for server-side pagination (10 per page)

All existing tests now pass with the new API-based data layer.
```

## Checklist

Before marking this subplan complete:

- [ ] All existing tests identified and analyzed
- [ ] `setupStandardMocks` helper created in fixtures
- [ ] `e2e/dashboard.spec.ts` updated and passing
- [ ] `e2e/theme.spec.ts` updated and passing
- [ ] `e2e/file-filter.spec.ts` updated and passing
- [ ] New `e2e/api-integration.spec.ts` passing
- [ ] All tests pass in parallel mode
- [ ] No flaky tests detected
- [ ] Changes committed

## Next Steps

After all tests pass:

1. Create a PR with all PostHog integration changes
2. Run CI/CD pipeline to verify
3. Deploy to staging for manual verification
4. Monitor for any production issues after deployment
