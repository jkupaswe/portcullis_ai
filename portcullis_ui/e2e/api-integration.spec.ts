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
