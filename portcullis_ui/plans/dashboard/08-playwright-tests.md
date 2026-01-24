# Step 08: Playwright Tests

## Objective

Create E2E tests using Playwright to verify dashboard components are rendered correctly and theme functionality works. Tests use the line reporter for clean output.

## Architecture

```
e2e/
├── dashboard.spec.ts        # Main dashboard component tests
├── theme.spec.ts            # Theme toggle functionality tests
└── fixtures/
    └── test-utils.ts        # Shared test utilities (if needed)
```

## Configuration

### 1. Playwright Config (`playwright.config.ts`)

```typescript
import { defineConfig, devices } from "@playwright/test";

/**
 * Playwright configuration for Portcullis dashboard E2E tests.
 * Uses line reporter for clean CI output.
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 1 : undefined,
  reporter: [["line"]],
  use: {
    baseURL: "http://localhost:3000",
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: {
    command: "pnpm dev",
    url: "http://localhost:3000",
    reuseExistingServer: !process.env.CI,
    timeout: 120 * 1000,
  },
});
```

### 2. Package.json Scripts

Add these scripts to `package.json`:

```json
{
  "scripts": {
    "test:e2e": "playwright test --reporter=line",
    "test:e2e:ui": "playwright test --ui",
    "test:e2e:headed": "playwright test --reporter=line --headed"
  }
}
```

## Test Files

### 1. Dashboard Component Tests (`e2e/dashboard.spec.ts`)

```typescript
import { test, expect } from "@playwright/test";

test.describe("Dashboard Components", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/");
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
      await expect(title).toHaveText("PORTCULLIS");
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
      await expect(selector).toContainText("Last 7 days");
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

    test("should display values in stat cards after loading", async ({ page }) => {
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
      await page.waitForFunction(() => {
        const panel = document.querySelector('[data-testid="hotspots-panel"]');
        return panel && !panel.querySelector('[data-testid^="hotspot-skeleton"]');
      }, { timeout: 5000 });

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
      await page.waitForFunction(() => {
        const panel = document.querySelector('[data-testid="overrides-panel"]');
        return panel && !panel.querySelector('[data-testid^="override-skeleton"]');
      }, { timeout: 5000 });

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
      await page.waitForFunction(() => {
        const table = document.querySelector('[data-testid="audit-log-table"]');
        return table && !table.querySelector('[data-testid^="audit-skeleton"]');
      }, { timeout: 5000 });

      // Should have at least one audit row
      const rows = page.locator('[data-testid^="audit-row-"]').filter({
        hasNot: page.locator('[data-testid$="-expanded"]'),
      });
      await expect(rows.first()).toBeVisible();
    });

    test("should expand row when clicked", async ({ page }) => {
      // Wait for data to load
      await page.waitForSelector('[data-testid^="audit-row-"]:not([data-testid$="-expanded"])');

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
});
```

### 2. Theme Tests (`e2e/theme.spec.ts`)

```typescript
import { test, expect } from "@playwright/test";

test.describe("Theme Functionality", () => {
  test.beforeEach(async ({ page }) => {
    // Clear localStorage before each test
    await page.goto("/");
    await page.evaluate(() => localStorage.clear());
    await page.reload();
  });

  test.describe("Theme Toggle", () => {
    test("should render the theme toggle button", async ({ page }) => {
      const toggleButton = page.getByTestId("theme-toggle-button");
      await expect(toggleButton).toBeVisible();
    });

    test("should open theme menu when clicked", async ({ page }) => {
      const toggleButton = page.getByTestId("theme-toggle-button");
      await toggleButton.click();

      const themeMenu = page.getByTestId("theme-menu");
      await expect(themeMenu).toBeVisible();
    });

    test("should display all three theme options", async ({ page }) => {
      const toggleButton = page.getByTestId("theme-toggle-button");
      await toggleButton.click();

      await expect(page.getByTestId("theme-option-light")).toBeVisible();
      await expect(page.getByTestId("theme-option-dark")).toBeVisible();
      await expect(page.getByTestId("theme-option-system")).toBeVisible();
    });
  });

  test.describe("Light Theme", () => {
    test("should apply light theme when selected", async ({ page }) => {
      const toggleButton = page.getByTestId("theme-toggle-button");
      await toggleButton.click();

      const lightOption = page.getByTestId("theme-option-light");
      await lightOption.click();

      // Check that the html element has the light class
      const htmlElement = page.locator("html");
      await expect(htmlElement).toHaveClass(/light/);
    });

    test("should persist light theme after page reload", async ({ page }) => {
      // Set light theme
      const toggleButton = page.getByTestId("theme-toggle-button");
      await toggleButton.click();
      await page.getByTestId("theme-option-light").click();

      // Reload page
      await page.reload();

      // Check that light theme is still applied
      const htmlElement = page.locator("html");
      await expect(htmlElement).toHaveClass(/light/);
    });
  });

  test.describe("Dark Theme", () => {
    test("should apply dark theme when selected", async ({ page }) => {
      const toggleButton = page.getByTestId("theme-toggle-button");
      await toggleButton.click();

      const darkOption = page.getByTestId("theme-option-dark");
      await darkOption.click();

      // Check that the html element has the dark class
      const htmlElement = page.locator("html");
      await expect(htmlElement).toHaveClass(/dark/);
    });

    test("should persist dark theme after page reload", async ({ page }) => {
      // Set dark theme
      const toggleButton = page.getByTestId("theme-toggle-button");
      await toggleButton.click();
      await page.getByTestId("theme-option-dark").click();

      // Reload page
      await page.reload();

      // Check that dark theme is still applied
      const htmlElement = page.locator("html");
      await expect(htmlElement).toHaveClass(/dark/);
    });

    test("should have different background color in dark mode", async ({ page }) => {
      // Set dark theme
      const toggleButton = page.getByTestId("theme-toggle-button");
      await toggleButton.click();
      await page.getByTestId("theme-option-dark").click();

      // Get the body background color
      const bodyBgColor = await page.evaluate(() => {
        return window.getComputedStyle(document.body).backgroundColor;
      });

      // Dark mode should have a dark background (not white/light)
      // The exact color depends on CSS variables, but it shouldn't be white (rgb(255, 255, 255))
      expect(bodyBgColor).not.toBe("rgb(255, 255, 255)");
    });
  });

  test.describe("Theme Switching", () => {
    test("should switch from light to dark theme", async ({ page }) => {
      const toggleButton = page.getByTestId("theme-toggle-button");
      
      // Set light theme first
      await toggleButton.click();
      await page.getByTestId("theme-option-light").click();
      await expect(page.locator("html")).toHaveClass(/light/);

      // Switch to dark theme
      await toggleButton.click();
      await page.getByTestId("theme-option-dark").click();
      await expect(page.locator("html")).toHaveClass(/dark/);
    });

    test("should switch from dark to light theme", async ({ page }) => {
      const toggleButton = page.getByTestId("theme-toggle-button");
      
      // Set dark theme first
      await toggleButton.click();
      await page.getByTestId("theme-option-dark").click();
      await expect(page.locator("html")).toHaveClass(/dark/);

      // Switch to light theme
      await toggleButton.click();
      await page.getByTestId("theme-option-light").click();
      await expect(page.locator("html")).toHaveClass(/light/);
    });
  });

  test.describe("localStorage Persistence", () => {
    test("should store theme preference in localStorage", async ({ page }) => {
      const toggleButton = page.getByTestId("theme-toggle-button");
      await toggleButton.click();
      await page.getByTestId("theme-option-dark").click();

      // Check localStorage
      const storedTheme = await page.evaluate(() => {
        return localStorage.getItem("portcullis-theme");
      });

      expect(storedTheme).toBe("dark");
    });

    test("should store system theme preference in localStorage", async ({ page }) => {
      const toggleButton = page.getByTestId("theme-toggle-button");
      await toggleButton.click();
      await page.getByTestId("theme-option-system").click();

      // Check localStorage
      const storedTheme = await page.evaluate(() => {
        return localStorage.getItem("portcullis-theme");
      });

      expect(storedTheme).toBe("system");
    });
  });
});
```

## Running Tests

```bash
# Run all tests with line reporter
pnpm test:e2e

# Run tests in headed mode (see the browser)
pnpm test:e2e:headed

# Run tests with UI mode (interactive)
pnpm test:e2e:ui

# Run specific test file
pnpm test:e2e -- e2e/theme.spec.ts

# Run tests matching a pattern
pnpm test:e2e -- --grep "should render"
```

## Test Coverage Summary

| Area | Tests |
|------|-------|
| Dashboard Layout | 3 tests |
| Time Range Selector | 3 tests |
| Stats Cards | 3 tests |
| Risk Distribution | 2 tests |
| Hotspots Panel | 2 tests |
| Overrides Panel | 2 tests |
| Audit Log Table | 6 tests |
| Theme Toggle | 3 tests |
| Light Theme | 2 tests |
| Dark Theme | 3 tests |
| Theme Switching | 2 tests |
| localStorage | 2 tests |
| **Total** | **33 tests** |

## Verification Checklist

- [ ] `pnpm test:e2e` runs all tests
- [ ] All tests pass with line reporter output
- [ ] Tests actually verify component presence (not just pass trivially)
- [ ] Theme tests verify actual DOM class changes
- [ ] Tests don't modify component code to pass

## Prompt for Implementation

```
Create Playwright E2E tests for the Portcullis dashboard.

1. Install Playwright:
   pnpm add -D @playwright/test
   npx playwright install chromium

2. Create playwright.config.ts with:
   - testDir: "./e2e"
   - reporter: [["line"]]
   - baseURL: "http://localhost:3000"
   - webServer with pnpm dev command

3. Add scripts to package.json:
   - "test:e2e": "playwright test --reporter=line"
   - "test:e2e:ui": "playwright test --ui"
   - "test:e2e:headed": "playwright test --reporter=line --headed"

4. Create e2e/dashboard.spec.ts with tests for:
   - Dashboard layout and sections
   - Time range selector
   - Stats cards rendering and values
   - Risk distribution chart
   - Hotspots panel
   - Overrides panel
   - Audit log table with expand/collapse, pagination, filters

5. Create e2e/theme.spec.ts with tests for:
   - Theme toggle button and menu
   - Light theme application and persistence
   - Dark theme application and persistence
   - Theme switching
   - localStorage persistence

Tests must:
- Use data-testid attributes (not modify code to add new ones)
- Wait for loading states to complete
- Make real assertions about component state
- Use line reporter for clean output
```
