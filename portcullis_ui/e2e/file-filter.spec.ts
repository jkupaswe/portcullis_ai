import { test, expect, scenarios, multipleFilesFilteredByScipService } from "./fixtures";

/**
 * File Filter Combobox Tests
 *
 * These tests verify the file filter combobox in the dashboard header:
 * - Default/unfiltered state
 * - Selecting files from dropdown
 * - Searching and selecting files
 * - Empty timeframe handling
 * - Clearing filters
 * - Sync with hotspots panel
 */

test.describe("File Filter Combobox", () => {
	test("Case 1: Default state shows no filter and unfiltered data", async ({
		page,
		mockDashboardData,
		gotoDashboard,
		waitForDashboardLoad,
	}) => {
		// Inject test data
		await mockDashboardData("defaultUnfiltered");

		// Navigate to dashboard
		await gotoDashboard();
		await waitForDashboardLoad();

		const { expected } = scenarios.defaultUnfiltered;

		// Verify file filter combobox shows placeholder
		const comboboxInput = page.getByTestId("file-filter-input");
		await expect(comboboxInput).toBeVisible();
		await expect(comboboxInput).toHaveAttribute("placeholder", "Filter by File");

		// Verify no file filter badge in audit log (no filter applied)
		const filterBadge = page.getByTestId("audit-log-file-filter-badge");
		await expect(filterBadge).not.toBeVisible();

		// Verify stats show unfiltered data
		await expect(page.getByTestId("stat-changes-analyzed-value")).toHaveText(
			String(expected.stats.changesAnalyzed)
		);
		await expect(page.getByTestId("stat-high-critical-value")).toHaveText(
			String(expected.stats.highCriticalCount)
		);

		// Verify risk distribution shows unfiltered counts
		await expect(page.getByTestId("risk-dist-low")).toContainText(
			String(expected.riskDistribution.low)
		);
		await expect(page.getByTestId("risk-dist-medium")).toContainText(
			String(expected.riskDistribution.medium)
		);

		// Verify no hotspot row is selected
		const selectedHotspots = page.locator('[data-selected="true"]');
		await expect(selectedHotspots).toHaveCount(0);

		// Verify URL has no fileFilter param
		await expect(page).not.toHaveURL(/fileFilter=/);
	});

	test("Case 2: Selecting first file from dropdown filters all components", async ({
		page,
		mockDashboardData,
		gotoDashboard,
		waitForDashboardLoad,
	}) => {
		// Inject test data with multiple files
		await mockDashboardData("multipleFiles");

		await gotoDashboard();
		await waitForDashboardLoad();

		const { expected } = scenarios.multipleFiles;

		// Verify initial unfiltered state
		await expect(page.getByTestId("stat-changes-analyzed-value")).toHaveText(
			String(expected.stats.changesAnalyzed)
		);

		// Open the file filter combobox
		const comboboxInput = page.getByTestId("file-filter-input");
		await comboboxInput.click();

		// Wait for dropdown to open and select first option (scip_service.py)
		const firstOption = page.getByTestId("file-filter-option-scip_service.py");
		await expect(firstOption).toBeVisible();
		await firstOption.click();

		// Wait for data to update
		await page.waitForTimeout(500);

		// Verify combobox now shows the selected file (not placeholder)
		await expect(comboboxInput).toHaveValue("src/services/scip_service.py");

		// Verify URL updated with file filter
		await expect(page).toHaveURL(/fileFilter=src%2Fservices%2Fscip_service\.py/);

		// Verify file filter badge appears in audit log
		const filterBadge = page.getByTestId("audit-log-file-filter-badge");
		await expect(filterBadge).toBeVisible();
		await expect(filterBadge).toContainText("src/services/scip_service.py");

		// Verify stats updated to filtered values
		await expect(page.getByTestId("stat-changes-analyzed-value")).toHaveText(
			String(multipleFilesFilteredByScipService.totalEvents)
		);
		await expect(page.getByTestId("stat-high-critical-value")).toHaveText(
			String(multipleFilesFilteredByScipService.stats.highCriticalCount)
		);

		// Verify risk distribution updated
		await expect(page.getByTestId("risk-dist-low")).toContainText(
			String(multipleFilesFilteredByScipService.riskDistribution.low)
		);
		await expect(page.getByTestId("risk-dist-high")).toContainText(
			String(multipleFilesFilteredByScipService.riskDistribution.high)
		);
		await expect(page.getByTestId("risk-dist-critical")).toContainText(
			String(multipleFilesFilteredByScipService.riskDistribution.critical)
		);

		// Verify hotspot row is selected
		const selectedHotspot = page.getByTestId("hotspot-row-scip_service.py");
		await expect(selectedHotspot).toHaveAttribute("data-selected", "true");
	});

	test("Case 3: Searching and selecting file filters all components", async ({
		page,
		mockDashboardData,
		gotoDashboard,
		waitForDashboardLoad,
	}) => {
		// Inject test data
		await mockDashboardData("multipleFiles");

		await gotoDashboard();
		await waitForDashboardLoad();

		const { expected } = scenarios.multipleFiles;

		// Verify initial unfiltered state
		await expect(page.getByTestId("stat-changes-analyzed-value")).toHaveText(
			String(expected.stats.changesAnalyzed)
		);

		// Type in search to filter options
		const comboboxInput = page.getByTestId("file-filter-input");
		await comboboxInput.fill("clearance");

		// Wait for filtered options
		await page.waitForTimeout(300);

		// Verify only matching option is visible
		const clearanceOption = page.getByTestId("file-filter-option-clearance.py");
		await expect(clearanceOption).toBeVisible();

		// Other options should not be visible
		const scipOption = page.getByTestId("file-filter-option-scip_service.py");
		await expect(scipOption).not.toBeVisible();

		// Select the clearance option
		await clearanceOption.click();

		// Wait for data to update
		await page.waitForTimeout(500);

		// Verify combobox shows selected file
		await expect(comboboxInput).toHaveValue("src/server/clearance.py");

		// Verify URL updated
		await expect(page).toHaveURL(/fileFilter=src%2Fserver%2Fclearance\.py/);

		// Verify file filter badge
		const filterBadge = page.getByTestId("audit-log-file-filter-badge");
		await expect(filterBadge).toBeVisible();
		await expect(filterBadge).toContainText("src/server/clearance.py");

		// Verify hotspot row is selected
		const selectedHotspot = page.getByTestId("hotspot-row-clearance.py");
		await expect(selectedHotspot).toHaveAttribute("data-selected", "true");
	});

	test("Case 4: Empty timeframe shows disabled combobox with 'No files available'", async ({
		page,
		mockDashboardData,
		gotoDashboard,
		waitForDashboardLoad,
	}) => {
		// Inject empty scenario
		await mockDashboardData("emptyTimeframe");

		await gotoDashboard();
		await waitForDashboardLoad();

		// Verify combobox is disabled with correct placeholder
		const comboboxInput = page.getByTestId("file-filter-input");
		await expect(comboboxInput).toBeVisible();
		await expect(comboboxInput).toBeDisabled();
		await expect(comboboxInput).toHaveAttribute(
			"placeholder",
			"No files available"
		);

		// Verify empty state in hotspots panel
		const hotspotsEmpty = page.getByTestId("hotspots-empty");
		await expect(hotspotsEmpty).toBeVisible();

		// Verify stats show zero values
		await expect(page.getByTestId("stat-changes-analyzed-value")).toHaveText("0");
	});

	test("Case 5: Clearing filter resets all components to unfiltered state", async ({
		page,
		mockDashboardData,
		gotoDashboard,
		waitForDashboardLoad,
	}) => {
		// Inject test data
		await mockDashboardData("multipleFiles");

		await gotoDashboard();
		await waitForDashboardLoad();

		const { expected } = scenarios.multipleFiles;

		// Select a file first
		const comboboxInput = page.getByTestId("file-filter-input");
		await comboboxInput.click();

		const firstOption = page.getByTestId("file-filter-option-scip_service.py");
		await firstOption.click();

		// Wait for filter to apply
		await page.waitForTimeout(500);

		// Verify filter is applied
		await expect(page.getByTestId("audit-log-file-filter-badge")).toBeVisible();
		await expect(page.getByTestId("stat-changes-analyzed-value")).toHaveText(
			String(multipleFilesFilteredByScipService.totalEvents)
		);

		// Click the clear button in the combobox
		// The clear button is inside the combobox input group
		const clearButton = page.locator('[data-slot="combobox-clear"]');
		await clearButton.click();

		// Wait for data to update
		await page.waitForTimeout(500);

		// Verify combobox shows placeholder again
		await expect(comboboxInput).toHaveValue("");
		await expect(comboboxInput).toHaveAttribute("placeholder", "Filter by File");

		// Verify URL no longer has fileFilter
		await expect(page).not.toHaveURL(/fileFilter=/);

		// Verify file filter badge is gone
		const filterBadge = page.getByTestId("audit-log-file-filter-badge");
		await expect(filterBadge).not.toBeVisible();

		// Verify stats back to unfiltered
		await expect(page.getByTestId("stat-changes-analyzed-value")).toHaveText(
			String(expected.stats.changesAnalyzed)
		);

		// Verify no hotspot is selected
		const selectedHotspots = page.locator('[data-selected="true"]');
		await expect(selectedHotspots).toHaveCount(0);
	});

	test("Case 6: Hotspots panel click syncs with header combobox", async ({
		page,
		mockDashboardData,
		gotoDashboard,
		waitForDashboardLoad,
	}) => {
		// Inject test data
		await mockDashboardData("multipleFiles");

		await gotoDashboard();
		await waitForDashboardLoad();

		// Click a hotspot row directly
		const hotspotRow = page.getByTestId("hotspot-row-scip_service.py");
		await hotspotRow.click();

		// Wait for update
		await page.waitForTimeout(500);

		// Verify header combobox now shows the selected file
		const comboboxInput = page.getByTestId("file-filter-input");
		await expect(comboboxInput).toHaveValue("src/services/scip_service.py");

		// Verify hotspot row is selected
		await expect(hotspotRow).toHaveAttribute("data-selected", "true");

		// Verify URL updated
		await expect(page).toHaveURL(/fileFilter=src%2Fservices%2Fscip_service\.py/);

		// Click the same hotspot again to deselect
		await hotspotRow.click();

		// Wait for update
		await page.waitForTimeout(500);

		// Verify combobox cleared
		await expect(comboboxInput).toHaveValue("");

		// Verify no hotspot selected
		await expect(hotspotRow).toHaveAttribute("data-selected", "false");

		// Verify URL cleared
		await expect(page).not.toHaveURL(/fileFilter=/);
	});

	test("Clicking audit log clear button clears file filter", async ({
		page,
		mockDashboardData,
		gotoDashboard,
		waitForDashboardLoad,
	}) => {
		// Inject test data
		await mockDashboardData("multipleFiles");

		await gotoDashboard();
		await waitForDashboardLoad();

		const { expected } = scenarios.multipleFiles;

		// Select a file via header combobox
		const comboboxInput = page.getByTestId("file-filter-input");
		await comboboxInput.click();

		const firstOption = page.getByTestId("file-filter-option-scip_service.py");
		await firstOption.click();

		// Wait for filter to apply
		await page.waitForTimeout(500);

		// Verify filter badge is visible
		const filterBadge = page.getByTestId("audit-log-file-filter-badge");
		await expect(filterBadge).toBeVisible();

		// Click the clear button in the audit log
		const auditClearButton = page.getByTestId("audit-log-clear-file-filter");
		await auditClearButton.click();

		// Wait for update
		await page.waitForTimeout(500);

		// Verify filter badge is gone
		await expect(filterBadge).not.toBeVisible();

		// Verify header combobox is cleared
		await expect(comboboxInput).toHaveValue("");

		// Verify stats back to unfiltered
		await expect(page.getByTestId("stat-changes-analyzed-value")).toHaveText(
			String(expected.stats.changesAnalyzed)
		);
	});
});
