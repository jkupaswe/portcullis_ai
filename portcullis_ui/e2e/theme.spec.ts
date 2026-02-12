import { test, expect } from "@playwright/test";

const DEFAULT_REPO_NAME = "portcullis-ui";

test.describe("Theme Functionality", () => {
  test.beforeEach(async ({ page }) => {
    // Clear localStorage before each test
    await page.goto(`/dashboard?repo=${DEFAULT_REPO_NAME}`);
    await page.waitForLoadState("domcontentloaded");
    await page.evaluate(() => localStorage.clear());
    await page.reload();
    await page.waitForLoadState("domcontentloaded");
    // Wait for the dashboard to be visible
    await page.getByTestId("dashboard-layout").waitFor({ state: "visible" });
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

    test("should have different background color in dark mode", async ({
      page,
    }) => {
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

      // Wait for the menu to fully close before clicking again
      await expect(page.getByTestId("theme-menu")).not.toBeVisible();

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

      // Wait for the menu to fully close before clicking again
      await expect(page.getByTestId("theme-menu")).not.toBeVisible();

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

    test("should store system theme preference in localStorage", async ({
      page,
    }) => {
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
