import { test as base, type Page } from "@playwright/test";
import { scenarios, type ScenarioName, type TestScenario } from "./scenarios";

// Re-export everything for convenient imports
export { createMockEvent, createMockEvents, createEventsForFiles } from "./events";
export {
  scenarios,
  defaultUnfiltered,
  multipleFiles,
  singleFile,
  emptyTimeframe,
  multipleFilesFilteredByScipService,
  multipleFilesFilteredByClearance,
  type TestScenario,
  type ScenarioName,
} from "./scenarios";

/**
 * Extended test context with dashboard fixture helpers.
 */
export interface DashboardFixtures {
  /**
   * Inject mock data into the dashboard before navigation.
   * Must be called BEFORE page.goto().
   *
   * @param scenario - The scenario name or a TestScenario object
   *
   * @example
   * await mockDashboardData("multipleFiles");
   * await page.goto("/");
   */
  mockDashboardData: (scenario: ScenarioName | TestScenario) => Promise<void>;

  /**
   * Navigate to the dashboard and wait for it to be ready.
   * Automatically waits for loading states to complete.
   */
  gotoDashboard: () => Promise<void>;

  /**
   * Wait for all dashboard data to finish loading.
   * Checks for skeleton removal in all major panels.
   */
  waitForDashboardLoad: () => Promise<void>;
}

/**
 * Extended Playwright test with dashboard-specific fixtures.
 *
 * @example
 * import { test, expect } from "@e2e/fixtures";
 *
 * test("file filter shows correct files", async ({ page, mockDashboardData, gotoDashboard }) => {
 *   await mockDashboardData("multipleFiles");
 *   await gotoDashboard();
 *   // ... assertions
 * });
 */
export const test = base.extend<DashboardFixtures>({
  mockDashboardData: async ({ page }, use) => {
    const inject = async (scenario: ScenarioName | TestScenario) => {
      const data = typeof scenario === "string" ? scenarios[scenario] : scenario;

      // Serialize events with Date objects converted to ISO strings
      const serializedEvents = data.events.map((event) => ({
        ...event,
        timestamp: event.timestamp.toISOString(),
      }));

      await page.addInitScript((events) => {
        // @ts-expect-error - Global test injection point
        window.__PORTCULLIS_TEST_EVENTS__ = events;
      }, serializedEvents);
    };

    await use(inject);
  },

  gotoDashboard: async ({ page }, use) => {
    const goto = async () => {
      await page.goto("/");
      await page.waitForLoadState("domcontentloaded");

      // Wait for the dashboard layout to be visible
      await page.getByTestId("dashboard-layout").waitFor({ state: "visible" });
    };

    await use(goto);
  },

  waitForDashboardLoad: async ({ page }, use) => {
    const wait = async () => {
      // Wait for hotspots to finish loading (skeletons disappear)
      await page.waitForFunction(
        () => {
          const panel = document.querySelector('[data-testid="hotspots-panel"]');
          return panel && !panel.querySelector('[data-testid^="hotspot-skeleton"]');
        },
        { timeout: 10000 }
      );

      // Wait for stats to finish loading
      await page.waitForFunction(
        () => {
          const stats = document.querySelector('[data-testid="stats-row"]');
          return stats && !stats.querySelector('[data-testid^="stat-skeleton"]');
        },
        { timeout: 10000 }
      );

      // Wait for audit log to finish loading
      await page.waitForFunction(
        () => {
          const log = document.querySelector('[data-testid="audit-log-table"]');
          return log && !log.querySelector('[data-testid^="audit-log-skeleton"]');
        },
        { timeout: 10000 }
      );
    };

    await use(wait);
  },
});

// Re-export expect for convenience
export { expect } from "@playwright/test";

/**
 * Helper to get the display filename from a path.
 * Used for assertions on combobox display.
 */
export function getFilename(path: string): string {
  const parts = path.split("/");
  return parts[parts.length - 1] ?? path;
}

/**
 * Helper to get the directory portion of a path.
 * Used for assertions on combobox display.
 */
export function getDirectory(path: string): string {
  const lastSlash = path.lastIndexOf("/");
  return lastSlash > 0 ? path.slice(0, lastSlash + 1) : "";
}
