import { test, expect } from "@playwright/test";

const VALID_REPO_NAME = "portcullis-ui";
const UNKNOWN_REPO_NAME = "portcullis-core";
const ERROR_MESSAGE = "Unable to find repository";
const MAX_REPO_NAME_LENGTH = 64;

const invalidRepoCases = [
  {
    name: "too long",
    value: "a".repeat(MAX_REPO_NAME_LENGTH + 1),
  },
  {
    name: "invalid characters",
    value: "bad/repo",
  },
  {
    name: "consecutive separators",
    value: "portcullis--ui",
  },
  {
    name: "disallowed .git suffix",
    value: "portcullis.git",
  },
  {
    name: "disallowed .atom suffix",
    value: "portcullis.atom",
  },
  {
    name: "reserved name",
    value: "admin",
  },
];

test.describe("Repo Search", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/search");
    await page.waitForLoadState("domcontentloaded");
    await expect(page.getByTestId("repo-search-form")).toBeVisible();
  });

  for (const repoCase of invalidRepoCases) {
    test(`rejects ${repoCase.name}`, async ({ page }) => {
      const input = page.getByTestId("repo-name-input");
      const submitButton = page.getByTestId("repo-search-submit");

      await input.fill(repoCase.value);
      await expect(submitButton).toBeEnabled();
      await submitButton.click();

      const error = page.getByTestId("repo-name-error");
      await expect(error).toBeVisible();
      await expect(error).toHaveText(ERROR_MESSAGE);
      await expect(page).toHaveURL(/\/search$/);
    });
  }

  test("rejects valid but unknown repo", async ({ page }) => {
    const input = page.getByTestId("repo-name-input");
    const submitButton = page.getByTestId("repo-search-submit");

    await input.fill(UNKNOWN_REPO_NAME);
    await expect(submitButton).toBeEnabled();
    await submitButton.click();

    const error = page.getByTestId("repo-name-error");
    await expect(error).toBeVisible();
    await expect(error).toHaveText(ERROR_MESSAGE);
    await expect(page).toHaveURL(/\/search$/);
  });

  test("navigates to dashboard for valid repo", async ({ page }) => {
    const input = page.getByTestId("repo-name-input");
    const submitButton = page.getByTestId("repo-search-submit");

    await input.fill(VALID_REPO_NAME);
    await expect(submitButton).toBeEnabled();
    await submitButton.click();

    await expect(page).toHaveURL(`/dashboard?repo=${VALID_REPO_NAME}`);
    await expect(page.getByTestId("dashboard-layout")).toBeVisible();
  });
});
