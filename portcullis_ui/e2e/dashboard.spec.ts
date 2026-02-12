import { test, expect } from "@playwright/test";

const DEFAULT_REPO_NAME = "portcullis-ui";

test.describe("Dashboard Components", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto(`/dashboard?repo=${DEFAULT_REPO_NAME}`);
    // Wait for the page to load - use domcontentloaded to avoid waiting for all network requests
    await page.waitForLoadState("domcontentloaded");
    // Wait for the dashboard layout to be visible
    await page.getByTestId("dashboard-layout").waitFor({ state: "visible" });
  });

  test.describe("Layout", () => {
    test("should render the dashboard layout", async ({ page }) => {
      const layout = page.getByTestId("dashboard-layout");
      await expect(layout).toBeVisible();
    });

    test("should render the dashboard header with title", async ({ page }) => {
      const header = page.getByTestId("dashboard-header");
      await expect(header).toBeVisible();

      const title = page.getByTestId("dashboard-title");
      await expect(title).toBeVisible();
      await expect(title).toHaveText("Portcullis AI");
    });

    test("should render the home button and logo", async ({ page }) => {
      const homeButton = page.getByTestId("dashboard-home");
      await expect(homeButton).toBeVisible();

      const logo = page.getByRole("img", { name: "Portcullis logo" });
      await expect(logo).toBeVisible();
    });

    test("should navigate to search from home button", async ({ page }) => {
      const homeButton = page.getByTestId("dashboard-home");
      await homeButton.click();

      await expect(page).toHaveURL(/\/search$/);
      await expect(page.getByTestId("repo-search-form")).toBeVisible();
    });

    test("should render all main sections", async ({ page }) => {
      await expect(page.getByTestId("risk-distribution-section")).toBeVisible();
      await expect(page.getByTestId("stats-section")).toBeVisible();
      await expect(page.getByTestId("hotspots-section")).toBeVisible();
      await expect(page.getByTestId("overrides-section")).toBeVisible();
      await expect(page.getByTestId("audit-log-section")).toBeVisible();
    });
  });

  test.describe("Time Range Selector", () => {
    test("should render the time range selector", async ({ page }) => {
      const selector = page.getByTestId("time-range-selector");
      await expect(selector).toBeVisible();
    });

    test("should default to 7 days", async ({ page }) => {
      const selector = page.getByTestId("time-range-selector");
      await expect(selector).toContainText("Last 7 Days");
    });

    test("should update URL when time range changes", async ({ page }) => {
      const selector = page.getByTestId("time-range-selector");
      await selector.click();

      const option24h = page.getByTestId("time-range-24h");
      await option24h.click();

      await expect(page).toHaveURL(/timeRange=24h/);
    });
  });

  test.describe("Stats Cards", () => {
    test("should render the stats row", async ({ page }) => {
      const statsRow = page.getByTestId("stats-row");
      await expect(statsRow).toBeVisible();
    });

    test("should render all four stat cards", async ({ page }) => {
      await expect(page.getByTestId("stat-changes-analyzed")).toBeVisible();
      await expect(page.getByTestId("stat-override-rate")).toBeVisible();
      await expect(page.getByTestId("stat-high-critical")).toBeVisible();
      await expect(page.getByTestId("stat-blocks-accepted")).toBeVisible();
    });

    test("should display values in stat cards after loading", async ({
      page,
    }) => {
      // Wait for loading to complete (skeleton should disappear)
      await page.waitForSelector('[data-testid="stat-changes-analyzed-value"]');

      const value = page.getByTestId("stat-changes-analyzed-value");
      await expect(value).toBeVisible();
      // Value should be a number (mock data has events)
      await expect(value).not.toHaveText("");
    });
  });

  test.describe("Risk Distribution", () => {
    test("should render the risk distribution chart", async ({ page }) => {
      // Wait for loading to complete
      await page.waitForSelector('[data-testid="risk-distribution-chart"]', {
        timeout: 5000,
      });

      const chart = page.getByTestId("risk-distribution-chart");
      await expect(chart).toBeVisible();
    });

    test("should display risk level counts", async ({ page }) => {
      await page.waitForSelector('[data-testid="risk-dist-low"]');

      await expect(page.getByTestId("risk-dist-low")).toBeVisible();
      await expect(page.getByTestId("risk-dist-medium")).toBeVisible();
      await expect(page.getByTestId("risk-dist-high")).toBeVisible();
      await expect(page.getByTestId("risk-dist-critical")).toBeVisible();
    });
  });

  test.describe("Hotspots Panel", () => {
    test("should render the hotspots panel", async ({ page }) => {
      const panel = page.getByTestId("hotspots-panel");
      await expect(panel).toBeVisible();
    });

    test("should display hotspot file rows after loading", async ({ page }) => {
      // Wait for data to load
      await page.waitForFunction(
        () => {
          const panel = document.querySelector(
            '[data-testid="hotspots-panel"]',
          );
          return (
            panel && !panel.querySelector('[data-testid^="hotspot-skeleton"]')
          );
        },
        { timeout: 5000 },
      );

      // Should have at least one hotspot row (mock data has files)
      const rows = page.locator('[data-testid^="hotspot-row-"]');
      await expect(rows.first()).toBeVisible();
    });
  });

  test.describe("Overrides Panel", () => {
    test("should render the overrides panel", async ({ page }) => {
      const panel = page.getByTestId("overrides-panel");
      await expect(panel).toBeVisible();
    });

    test("should display override rows after loading", async ({ page }) => {
      // Wait for data to load
      await page.waitForFunction(
        () => {
          const panel = document.querySelector(
            '[data-testid="overrides-panel"]',
          );
          return (
            panel && !panel.querySelector('[data-testid^="override-skeleton"]')
          );
        },
        { timeout: 5000 },
      );

      // Should have at least one override row (mock data has overrides)
      const rows = page.locator('[data-testid^="override-row-"]');
      await expect(rows.first()).toBeVisible();
    });
  });

  test.describe("Audit Log Table", () => {
    test("should render the audit log table", async ({ page }) => {
      const table = page.getByTestId("audit-log-table");
      await expect(table).toBeVisible();
    });

    test("should display audit log rows after loading", async ({ page }) => {
      // Wait for data to load
      await page.waitForFunction(
        () => {
          const table = document.querySelector(
            '[data-testid="audit-log-table"]',
          );
          return (
            table && !table.querySelector('[data-testid^="audit-skeleton"]')
          );
        },
        { timeout: 5000 },
      );

      // Should have at least one audit row
      const rows = page.locator('[data-testid^="audit-row-"]').filter({
        hasNot: page.locator('[data-testid$="-expanded"]'),
      });
      await expect(rows.first()).toBeVisible();
    });

    test("should expand row when clicked", async ({ page }) => {
      // Wait for data to load
      await page.waitForSelector(
        '[data-testid^="audit-row-"]:not([data-testid$="-expanded"])',
      );

      // Click the first row
      const firstRow = page.locator('[data-testid^="audit-row-"]').first();
      const rowTestId = await firstRow.getAttribute("data-testid");
      await firstRow.click();

      // Expanded row should appear
      const expandedRow = page.getByTestId(`${rowTestId}-expanded`);
      await expect(expandedRow).toBeVisible();
    });

    test("should render pagination controls", async ({ page }) => {
      await page.waitForSelector('[data-testid="audit-log-pagination"]');

      const pagination = page.getByTestId("audit-log-pagination");
      await expect(pagination).toBeVisible();

      const prevButton = page.getByTestId("audit-log-prev");
      const nextButton = page.getByTestId("audit-log-next");
      await expect(prevButton).toBeVisible();
      await expect(nextButton).toBeVisible();
    });

    test("should render filter button", async ({ page }) => {
      const filterButton = page.getByTestId("audit-log-filter-button");
      await expect(filterButton).toBeVisible();
    });

    test("should open filter menu when clicked", async ({ page }) => {
      const filterButton = page.getByTestId("audit-log-filter-button");
      await filterButton.click();

      const filterMenu = page.getByTestId("audit-log-filter-menu");
      await expect(filterMenu).toBeVisible();
    });
  });

  test.describe("Repo Filtering", () => {
    test("should scope audit log events to the selected repo", async ({
      page,
    }) => {
      await page.waitForSelector('[data-testid="audit-row-ui-risk-001"]');

      await expect(page.getByTestId("audit-row-ui-risk-001")).toBeVisible();
      await expect(page.getByTestId("audit-row-api-risk-001")).toHaveCount(0);
    });
  });
});
