# Subplan 08: Playwright API Tests

## Objective

Create Playwright E2E tests that verify the PostHog API integration works correctly. Use Playwright's route interception to mock server function responses, allowing tests to run without real PostHog credentials.

## Prerequisites

- [07-server-side-pagination.md](07-server-side-pagination.md) completed
- Understanding of TanStack Start's server function RPC mechanism

## Reference: Transform Test File

A temporary test file exists at `src/lib/posthog/transform.test.ts` that demonstrates:

- How to create mock PostHog event rows (`PostHogEventRow` tuples)
- Expected input/output structure for transform functions
- Proper handling of null/undefined values
- Action type derivation logic

Use this file as a reference when building mock responses for Playwright tests. The mock data structure in `createMockRiskEvent()` should align with the transformed output shown in the test file.

> **Cleanup:** Delete `src/lib/posthog/transform.test.ts` after completing this subplan. It was created for validation during subplan 02 and is no longer needed once Playwright tests cover the integration.

## Background: How Server Functions Work in TanStack Start

When a client calls a server function, TanStack Start:

1. Generates an RPC endpoint (typically `/_server/*` or similar)
2. Client makes a POST request to this endpoint
3. Server executes the function and returns JSON

We'll intercept these RPC requests in Playwright to return mock data.

## Files to Create

| File | Purpose |
|------|---------|
| `e2e/api-integration.spec.ts` | Tests for PostHog API integration |
| `e2e/fixtures/api-mocks.ts` | Mock response builders for PostHog data |

## Implementation Steps

### Step 1: Create Mock Response Builders

Create `e2e/fixtures/api-mocks.ts`:

```typescript
/**
 * Mock response builders for PostHog API integration tests.
 *
 * These functions create mock responses that match the shape returned
 * by the server functions in src/lib/posthog/events.functions.ts
 */

import type {
  RiskEvent,
  DashboardStats,
  RiskDistribution,
  FileHotspot,
} from "../../src/types/dashboard";

/**
 * Creates a mock RiskEvent for testing.
 */
export function createMockRiskEvent(
  overrides: Partial<RiskEvent> = {}
): RiskEvent {
  const id = overrides.id ?? `RA-${Math.random().toString(16).slice(2, 10)}`;

  return {
    id,
    eventType: "risk_assessed",
    timestamp: new Date("2026-01-27T10:00:00Z"),
    sessionId: "sess-test-123",
    repoHash: "abc123def",
    riskLevel: "medium",
    recommendation: "proceed",
    actionType: "proceed",
    primaryFile: "src/example.py",
    fileCount: 1,
    changeSummary: "Test change summary",
    synthesis: "Test synthesis explanation",
    signals: {
      revertCount: 0,
      oscillationIndex: 0.1,
      dependentCount: 2,
    },
    isOverride: false,
    ...overrides,
  };
}

/**
 * Creates a mock override event for testing.
 */
export function createMockOverrideEvent(
  overrides: Partial<RiskEvent> = {}
): RiskEvent {
  return createMockRiskEvent({
    eventType: "clearance_override",
    actionType: "override",
    isOverride: true,
    overrideReason: "Test override reason",
    clearanceToken: "PC-OVR-2026...",
    riskLevel: "high",
    ...overrides,
  });
}

/**
 * Creates a mock audit log response.
 */
export function createMockAuditLogResponse(
  count: number = 10,
  totalCount?: number
): { events: RiskEvent[]; totalCount: number } {
  const events: RiskEvent[] = [];

  for (let i = 0; i < count; i++) {
    const isOverride = i % 5 === 0; // Every 5th event is an override
    const riskLevels: Array<RiskEvent["riskLevel"]> = [
      "low",
      "medium",
      "high",
      "critical",
    ];
    const riskLevel = riskLevels[i % 4];

    events.push(
      isOverride
        ? createMockOverrideEvent({
            id: `RA-${i.toString().padStart(8, "0")}`,
            riskLevel,
            primaryFile: `src/file-${i}.py`,
            timestamp: new Date(Date.now() - i * 3600000),
          })
        : createMockRiskEvent({
            id: `RA-${i.toString().padStart(8, "0")}`,
            riskLevel,
            primaryFile: `src/file-${i}.py`,
            timestamp: new Date(Date.now() - i * 3600000),
          })
    );
  }

  return {
    events,
    totalCount: totalCount ?? count * 2, // Simulate more events for pagination
  };
}

/**
 * Creates a mock dashboard stats response.
 */
export function createMockStatsResponse(): DashboardStats {
  return {
    changesAnalyzed: 150,
    overrideRate: 12.5,
    overridesCount: 6,
    blocksTotal: 48,
    highCount: 25,
    criticalCount: 8,
    blocksAccepted: 42,
  };
}

/**
 * Creates a mock risk distribution response.
 */
export function createMockRiskDistributionResponse(): RiskDistribution {
  return {
    low: 45,
    medium: 60,
    high: 35,
    critical: 10,
    total: 150,
  };
}

/**
 * Creates a mock hotspots response.
 */
export function createMockHotspotsResponse(count: number = 5): FileHotspot[] {
  const hotspots: FileHotspot[] = [];

  for (let i = 0; i < count; i++) {
    const highCriticalCount = Math.max(0, 5 - i);
    const totalEvents = 10 - i;

    hotspots.push({
      filePath: `src/services/service-${i}.py`,
      totalEvents,
      highCriticalCount,
      status: highCriticalCount >= 3 ? "hot" : highCriticalCount >= 1 ? "warm" : "stable",
    });
  }

  return hotspots;
}

/**
 * Creates a mock recent overrides response.
 */
export function createMockOverridesResponse(count: number = 5): RiskEvent[] {
  const overrides: RiskEvent[] = [];

  for (let i = 0; i < count; i++) {
    overrides.push(
      createMockOverrideEvent({
        id: `RA-ovr-${i.toString().padStart(4, "0")}`,
        primaryFile: `src/critical/file-${i}.py`,
        timestamp: new Date(Date.now() - i * 7200000),
        riskLevel: i % 2 === 0 ? "critical" : "high",
        overrideReason: `Override reason ${i + 1}`,
      })
    );
  }

  return overrides;
}
```

### Step 2: Create API Integration Tests

Create `e2e/api-integration.spec.ts`:

```typescript
/**
 * E2E tests for PostHog API integration.
 *
 * These tests use Playwright's route interception to mock server function
 * responses, verifying the UI correctly handles data from the API layer.
 */

import { test, expect, type Page } from "@playwright/test";
import {
  createMockAuditLogResponse,
  createMockStatsResponse,
  createMockRiskDistributionResponse,
  createMockHotspotsResponse,
  createMockOverridesResponse,
} from "./fixtures/api-mocks";

/**
 * Sets up route interception for all server functions.
 * Returns functions to customize responses per test.
 */
async function setupApiMocks(page: Page) {
  // Track intercepted requests for assertions
  const interceptedRequests: { url: string; body: unknown }[] = [];

  // Default mock responses
  let auditLogResponse = createMockAuditLogResponse(10, 50);
  let statsResponse = createMockStatsResponse();
  let distributionResponse = createMockRiskDistributionResponse();
  let hotspotsResponse = createMockHotspotsResponse(5);
  let overridesResponse = createMockOverridesResponse(5);

  // Intercept server function RPC calls
  // TanStack Start uses /_server/ prefix for server function endpoints
  await page.route("**/_server/**", async (route) => {
    const request = route.request();
    const url = request.url();
    const postData = request.postDataJSON();

    interceptedRequests.push({ url, body: postData });

    // Determine which server function is being called based on URL pattern
    // The exact URL pattern depends on TanStack Start's implementation
    // We'll match based on the function name in the URL

    if (url.includes("getAuditLogEvents")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(auditLogResponse),
      });
    } else if (url.includes("getDashboardStats")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(statsResponse),
      });
    } else if (url.includes("getRiskDistribution")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(distributionResponse),
      });
    } else if (url.includes("getFileHotspots")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(hotspotsResponse),
      });
    } else if (url.includes("getRecentOverrides")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(overridesResponse),
      });
    } else {
      // For unknown endpoints, continue to actual server
      await route.continue();
    }
  });

  return {
    interceptedRequests,
    setAuditLogResponse: (response: typeof auditLogResponse) => {
      auditLogResponse = response;
    },
    setStatsResponse: (response: typeof statsResponse) => {
      statsResponse = response;
    },
    setDistributionResponse: (response: typeof distributionResponse) => {
      distributionResponse = response;
    },
    setHotspotsResponse: (response: typeof hotspotsResponse) => {
      hotspotsResponse = response;
    },
    setOverridesResponse: (response: typeof overridesResponse) => {
      overridesResponse = response;
    },
  };
}

test.describe("PostHog API Integration", () => {
  test.beforeEach(async ({ page }) => {
    // Setup mocks before each test
    await setupApiMocks(page);
  });

  test.describe("Data Loading", () => {
    test("should display dashboard with mocked API data", async ({ page }) => {
      await page.goto("/");
      await page.waitForLoadState("networkidle");

      // Verify all sections loaded
      await expect(page.getByTestId("dashboard-layout")).toBeVisible();
      await expect(page.getByTestId("stats-row")).toBeVisible();
      await expect(page.getByTestId("audit-log-table")).toBeVisible();
    });

    test("should display correct stats from API", async ({ page }) => {
      const mocks = await setupApiMocks(page);
      mocks.setStatsResponse({
        changesAnalyzed: 100,
        overrideRate: 25,
        overridesCount: 10,
        blocksTotal: 40,
        highCount: 20,
        criticalCount: 5,
        blocksAccepted: 30,
      });

      await page.goto("/");
      await page.waitForLoadState("networkidle");

      // Check that stats values are displayed
      const changesValue = page.getByTestId("stat-changes-analyzed-value");
      await expect(changesValue).toHaveText("100");
    });

    test("should display events in audit log", async ({ page }) => {
      const mocks = await setupApiMocks(page);
      mocks.setAuditLogResponse(createMockAuditLogResponse(5, 5));

      await page.goto("/");
      await page.waitForLoadState("networkidle");

      // Check that audit log has rows
      const rows = page.locator('[data-testid^="audit-row-"]');
      await expect(rows).toHaveCount(5);
    });
  });

  test.describe("Server-Side Pagination", () => {
    test("should fetch next page when clicking Next", async ({ page }) => {
      const mocks = await setupApiMocks(page);

      // Page 1: first 10 events
      mocks.setAuditLogResponse(createMockAuditLogResponse(10, 50));

      await page.goto("/");
      await page.waitForLoadState("networkidle");

      // Verify page 1
      await expect(page.getByText("Page 1 of")).toBeVisible();

      // Click Next
      await page.getByTestId("pagination-next").click();

      // URL should update
      await expect(page).toHaveURL(/page=2/);

      // Page indicator should update
      await expect(page.getByText("Page 2 of")).toBeVisible();
    });

    test("should disable Previous on first page", async ({ page }) => {
      await page.goto("/");
      await page.waitForLoadState("networkidle");

      const prevButton = page.getByTestId("pagination-previous");
      await expect(prevButton).toBeDisabled();
    });

    test("should disable Next on last page", async ({ page }) => {
      const mocks = await setupApiMocks(page);
      // Only 10 events total, 10 per page = 1 page
      mocks.setAuditLogResponse(createMockAuditLogResponse(10, 10));

      await page.goto("/");
      await page.waitForLoadState("networkidle");

      const nextButton = page.getByTestId("pagination-next");
      await expect(nextButton).toBeDisabled();
    });

    test("should load specific page from URL", async ({ page }) => {
      await page.goto("/?page=3");
      await page.waitForLoadState("networkidle");

      await expect(page.getByText("Page 3 of")).toBeVisible();
    });
  });

  test.describe("Error Handling", () => {
    test("should show error fallback when API fails", async ({ page }) => {
      // Intercept and return error
      await page.route("**/_server/**", async (route) => {
        if (route.request().url().includes("getDashboardStats")) {
          await route.fulfill({
            status: 500,
            contentType: "application/json",
            body: JSON.stringify({ error: "Internal Server Error" }),
          });
        } else {
          // Let other requests through with mocks
          await route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({}),
          });
        }
      });

      await page.goto("/");

      // Error fallback should appear
      await expect(page.getByTestId("error-fallback")).toBeVisible();
    });

    test("should retry when clicking Retry button", async ({ page }) => {
      let requestCount = 0;

      await page.route("**/_server/**", async (route) => {
        if (route.request().url().includes("getDashboardStats")) {
          requestCount++;

          if (requestCount === 1) {
            // First request fails
            await route.fulfill({
              status: 500,
              body: JSON.stringify({ error: "Server Error" }),
            });
          } else {
            // Subsequent requests succeed
            await route.fulfill({
              status: 200,
              contentType: "application/json",
              body: JSON.stringify(createMockStatsResponse()),
            });
          }
        } else {
          await route.continue();
        }
      });

      await page.goto("/");

      // Wait for error to appear
      await expect(page.getByTestId("error-fallback")).toBeVisible();

      // Click retry
      await page.getByTestId("error-retry-button").click();

      // Stats should now load
      await expect(page.getByTestId("stats-row")).toBeVisible();
    });

    test("should disable Retry button while retrying", async ({ page }) => {
      // Make all requests fail
      await page.route("**/_server/**", async (route) => {
        await route.fulfill({
          status: 500,
          body: JSON.stringify({ error: "Server Error" }),
        });
      });

      await page.goto("/");
      await expect(page.getByTestId("error-fallback").first()).toBeVisible();

      const retryButton = page.getByTestId("error-retry-button").first();

      // Click retry
      await retryButton.click();

      // Button should be disabled briefly
      await expect(retryButton).toBeDisabled();
    });
  });

  test.describe("Suspense Loading States", () => {
    test("should show skeletons while loading", async ({ page }) => {
      // Delay all responses
      await page.route("**/_server/**", async (route) => {
        await new Promise((resolve) => setTimeout(resolve, 500));
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(createMockStatsResponse()),
        });
      });

      await page.goto("/");

      // Skeletons should be visible during loading
      await expect(page.getByTestId("stats-row-skeleton")).toBeVisible();
    });

    test("should replace skeleton with data when loaded", async ({ page }) => {
      await setupApiMocks(page);

      await page.goto("/");

      // Wait for data to load
      await page.waitForLoadState("networkidle");

      // Skeleton should not be visible
      await expect(page.getByTestId("stats-row-skeleton")).not.toBeVisible();

      // Actual component should be visible
      await expect(page.getByTestId("stats-row")).toBeVisible();
    });
  });
});
```

### Step 3: Update Test Configuration (if needed)

Ensure `playwright.config.ts` includes the new test file:

```typescript
// Should already work if using e2e/**/*.spec.ts pattern
testMatch: /.*\.spec\.ts/,
```

## Agent Prompt

```
Create Playwright E2E tests for the PostHog API integration:

1. Create `e2e/fixtures/api-mocks.ts` with mock response builders:
   - createMockRiskEvent(overrides?) → RiskEvent
   - createMockOverrideEvent(overrides?) → RiskEvent (isOverride=true)
   - createMockAuditLogResponse(count, totalCount?) → { events, totalCount }
   - createMockStatsResponse() → DashboardStats
   - createMockRiskDistributionResponse() → RiskDistribution
   - createMockHotspotsResponse(count) → FileHotspot[]
   - createMockOverridesResponse(count) → RiskEvent[]

2. Create `e2e/api-integration.spec.ts` with test sections:

   a) setupApiMocks(page) helper that:
      - Uses page.route("**/_server/**") to intercept server function calls
      - Returns mock data for each endpoint based on URL pattern
      - Returns functions to customize responses per test

   b) "Data Loading" tests:
      - Dashboard loads with mocked data
      - Stats display correct values
      - Audit log shows events

   c) "Server-Side Pagination" tests:
      - Next button fetches next page (URL updates to ?page=2)
      - Previous button disabled on page 1
      - Next button disabled on last page
      - Direct URL navigation (?page=3) works

   d) "Error Handling" tests:
      - Error fallback shows when API fails (status 500)
      - Retry button triggers refetch
      - Retry button disabled while retrying

   e) "Suspense Loading States" tests:
      - Skeletons show during loading
      - Skeletons replaced by data when loaded

3. Use these patterns:
   - page.waitForLoadState("networkidle") after navigation
   - expect(element).toBeVisible() / .toBeDisabled() / .toHaveText()
   - page.getByTestId() for element selection
   - Assertions that match the UI we built

Note: The exact server function URL pattern (/_server/*) may need adjustment
based on TanStack Start's actual implementation. Run tests to see actual
URLs in the network tab and adjust the route pattern accordingly.
```

## Validation Steps

### 1. Run Tests

```bash
pnpm test:e2e e2e/api-integration.spec.ts
```

Expected: All tests pass.

### 2. Check Route Interception

If tests fail due to route not matching:

1. Run a single test with `--debug` flag
2. Open DevTools Network tab
3. Look for actual server function request URLs
4. Update the route pattern in `setupApiMocks`

### 3. Verify Mock Data Shape

If tests fail due to data shape mismatch:

1. Check browser console for errors
2. Verify mock response matches expected type
3. Compare with actual server function return types

### 4. Test Isolation

```bash
# Run tests in parallel to verify isolation
pnpm test:e2e e2e/api-integration.spec.ts --workers=4
```

Expected: Tests pass with multiple workers (mocks are per-page).

### 5. Biome Lint Check

```bash
pnpm exec biome check e2e/
```

Expected: No lint errors.

## Commit Message

```
test(e2e): add Playwright tests for PostHog API integration

- Add mock response builders in e2e/fixtures/api-mocks.ts
- Create api-integration.spec.ts with tests for:
  - Data loading from mocked API
  - Server-side pagination
  - Error handling and retry
  - Suspense loading states
- Use route interception to mock server function responses

These tests verify the UI correctly handles data from the PostHog API
layer without requiring real credentials.
```

## Notes

### Server Function URL Discovery

TanStack Start generates URLs for server functions. The exact pattern may be:

- `/_server/functionName`
- `/_server/[hash]`
- Custom pattern based on config

If the default `**/_server/**` pattern doesn't work, inspect network requests and adjust.

### Mock Data Consistency

The mock data in `api-mocks.ts` should be consistent with:

1. `RiskEvent` type from `src/types/dashboard.ts`
2. Server function return types
3. Expected values in test assertions

### Alternative: MSW (Mock Service Worker)

For more robust mocking, consider MSW. However, Playwright's route interception is simpler and sufficient for these tests.

## Next Steps

After validation and commit, proceed to [09-existing-tests-validation.md](09-existing-tests-validation.md) to ensure all existing tests still pass.
