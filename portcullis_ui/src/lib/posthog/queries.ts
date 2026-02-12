/**
 * HogQL query builders for PostHog dashboard queries.
 *
 * These functions generate HogQL queries with proper filtering and pagination.
 * The queries are designed to work with PostHog's Query API.
 */

import type { DashboardFilters, TimeRange } from "@/types/dashboard";

/**
 * Builds repo filter for HogQL WHERE clause.
 *
 * @param repo - Normalized repository name
 * @returns HogQL expression or empty string if no repo provided
 */
function getRepoFilter(repo?: string): string {
  if (!repo) {
    return "";
  }

  const escaped = repo.replace(/'/g, "''");
  return `AND lower(properties.repo_name) = '${escaped}'`;
}

/**
 * Converts a time range to a HogQL date expression.
 *
 * @param timeRange - The time range (24h, 7d, 30d)
 * @returns HogQL expression for the date filter
 */
function getTimeRangeExpression(timeRange: TimeRange): string {
	switch (timeRange) {
		case "24h":
			return "timestamp > now() - INTERVAL 1 DAY";
		case "7d":
			return "timestamp > now() - INTERVAL 7 DAY";
		case "30d":
			return "timestamp > now() - INTERVAL 30 DAY";
		default:
			return "timestamp > now() - INTERVAL 7 DAY";
	}
}

/**
 * Builds risk level filter for HogQL WHERE clause.
 *
 * @param riskLevels - Array of risk levels to include
 * @returns HogQL expression or empty string if no filter
 */
function getRiskLevelFilter(riskLevels: string[]): string {
	if (riskLevels.length === 0) {
		return "";
	}

	const quoted = riskLevels.map((r) => `'${r}'`).join(", ");
	return `AND properties.risk_level IN (${quoted})`;
}

/**
 * Builds action type filter for HogQL WHERE clause.
 * Maps action types to event types and recommendations.
 *
 * @param actionTypes - Array of action types to include
 * @returns HogQL expression or empty string if no filter
 */
function getActionTypeFilter(actionTypes: string[]): string {
	if (actionTypes.length === 0) {
		return "";
	}

	const conditions: string[] = [];

	if (actionTypes.includes("override")) {
		conditions.push("event = 'clearance_override'");
	}
	if (actionTypes.includes("block")) {
		conditions.push(
			"(event = 'risk_assessed' AND properties.recommendation = 'block')",
		);
	}
	if (actionTypes.includes("proceed")) {
		conditions.push(
			"(event = 'risk_assessed' AND properties.recommendation IN ('proceed', 'proceed_with_mitigation'))",
		);
	}

	return conditions.length > 0 ? `AND (${conditions.join(" OR ")})` : "";
}

/**
 * Builds file filter for HogQL WHERE clause.
 *
 * @param fileFilter - File path substring to match
 * @returns HogQL expression or empty string if no filter
 */
function getFileFilter(fileFilter?: string): string {
	if (!fileFilter) {
		return "";
	}

	// Escape single quotes in the filter
	const escaped = fileFilter.replace(/'/g, "''");
	return `AND (
    arrayExists(f -> f LIKE '%${escaped}%', properties.file_names)
    OR properties.file_name LIKE '%${escaped}%'
  )`;
}

/**
 * Builds the HogQL query for fetching audit log events.
 *
 * @param filters - Dashboard filters
 * @param limit - Number of rows to fetch
 * @param offset - Number of rows to skip
 * @returns HogQL query string
 */
export function buildAuditLogQuery(
	filters: DashboardFilters,
	limit: number,
	offset: number,
): string {
	const timeFilter = getTimeRangeExpression(filters.timeRange);
	const riskFilter = getRiskLevelFilter(filters.riskLevels);
	const actionFilter = getActionTypeFilter(filters.actionTypes);
	const fileFilter = getFileFilter(filters.fileFilter);
  const repoFilter = getRepoFilter(filters.repo);

	return `
    SELECT
      event,
      timestamp,
      properties
    FROM events
    WHERE event IN ('risk_assessed', 'clearance_override')
      AND ${timeFilter}
      ${repoFilter}
      ${riskFilter}
      ${actionFilter}
      ${fileFilter}
    ORDER BY timestamp DESC
    LIMIT ${limit}
    OFFSET ${offset}
  `;
}

/**
 * Builds the HogQL query for counting total events (for pagination).
 *
 * @param filters - Dashboard filters
 * @returns HogQL query string
 */
export function buildAuditLogCountQuery(filters: DashboardFilters): string {
	const timeFilter = getTimeRangeExpression(filters.timeRange);
	const riskFilter = getRiskLevelFilter(filters.riskLevels);
	const actionFilter = getActionTypeFilter(filters.actionTypes);
	const fileFilter = getFileFilter(filters.fileFilter);
  const repoFilter = getRepoFilter(filters.repo);

	return `
    SELECT count() as total
    FROM events
    WHERE event IN ('risk_assessed', 'clearance_override')
      AND ${timeFilter}
      ${repoFilter}
      ${riskFilter}
      ${actionFilter}
      ${fileFilter}
  `;
}

/**
 * Builds the HogQL query for dashboard stats.
 *
 * @param filters - Dashboard filters (page ignored)
 * @returns HogQL query string
 */
export function buildStatsQuery(
	filters: Omit<DashboardFilters, "page">,
): string {
	const timeFilter = getTimeRangeExpression(filters.timeRange);
	const riskFilter = getRiskLevelFilter(filters.riskLevels);
	const actionFilter = getActionTypeFilter(filters.actionTypes);
	const fileFilter = getFileFilter(filters.fileFilter);
  const repoFilter = getRepoFilter(filters.repo);

	return `
    SELECT
      count() as total_events,
      countIf(event = 'clearance_override') as override_count,
      countIf(event = 'risk_assessed' AND properties.recommendation = 'block') as block_count,
      countIf(properties.risk_level = 'high') as high_count,
      countIf(properties.risk_level = 'critical') as critical_count
    FROM events
    WHERE event IN ('risk_assessed', 'clearance_override')
      AND ${timeFilter}
      ${repoFilter}
      ${riskFilter}
      ${actionFilter}
      ${fileFilter}
  `;
}

/**
 * Builds the HogQL query for risk distribution.
 *
 * @param filters - Dashboard filters (page ignored)
 * @returns HogQL query string
 */
export function buildRiskDistributionQuery(
	filters: Omit<DashboardFilters, "page">,
): string {
	const timeFilter = getTimeRangeExpression(filters.timeRange);
	const riskFilter = getRiskLevelFilter(filters.riskLevels);
	const actionFilter = getActionTypeFilter(filters.actionTypes);
	const fileFilter = getFileFilter(filters.fileFilter);
  const repoFilter = getRepoFilter(filters.repo);

	return `
    SELECT
      properties.risk_level as risk_level,
      count() as count
    FROM events
    WHERE event IN ('risk_assessed', 'clearance_override')
      AND ${timeFilter}
      ${repoFilter}
      ${riskFilter}
      ${actionFilter}
      ${fileFilter}
    GROUP BY properties.risk_level
  `;
}

/**
 * Builds the HogQL query for file hotspots.
 *
 * @param filters - Dashboard filters (page ignored)
 * @param limit - Max number of hotspots to return
 * @returns HogQL query string
 */
export function buildHotspotsQuery(
	filters: Omit<DashboardFilters, "page">,
	limit = 10,
): string {
	const timeFilter = getTimeRangeExpression(filters.timeRange);
	const riskFilter = getRiskLevelFilter(filters.riskLevels);
	const actionFilter = getActionTypeFilter(filters.actionTypes);
  const repoFilter = getRepoFilter(filters.repo);

	// Note: file_names is a JSON array for risk_assessed, file_name is string for override
	// We use JSONExtractArrayRaw with null coalescing to safely parse the array
	// trim(BOTH '"' FROM ...) removes extra quotes from JSON extraction
	// ifNull(..., 'unknown') handles null/empty filenames
	return `
    SELECT
      file_name,
      count() as total_events,
      countIf(risk_level IN ('high', 'critical')) as high_critical_count
    FROM (
      SELECT
        ifNull(trim(BOTH '"' FROM arrayJoin(JSONExtractArrayRaw(properties.file_names ?? '[]'))), 'unknown') as file_name,
        properties.risk_level as risk_level
      FROM events
      WHERE event = 'risk_assessed'
        AND ${timeFilter}
        ${repoFilter}
        ${riskFilter}
        ${actionFilter}
      UNION ALL
      SELECT
        ifNull(properties.file_name, 'unknown') as file_name,
        properties.risk_level as risk_level
      FROM events
      WHERE event = 'clearance_override'
        AND ${timeFilter}
        ${repoFilter}
        ${riskFilter}
        ${actionFilter}
    )
    GROUP BY file_name
    ORDER BY high_critical_count DESC, total_events DESC
    LIMIT ${limit}
  `;
}

/**
 * Builds the HogQL query for recent overrides.
 *
 * @param filters - Dashboard filters (page ignored)
 * @param limit - Max number of overrides to return
 * @returns HogQL query string
 */
export function buildRecentOverridesQuery(
	filters: Omit<DashboardFilters, "page">,
	limit = 5,
): string {
	const timeFilter = getTimeRangeExpression(filters.timeRange);
	const riskFilter = getRiskLevelFilter(filters.riskLevels);
	const fileFilter = getFileFilter(filters.fileFilter);
  const repoFilter = getRepoFilter(filters.repo);

	return `
    SELECT
      event,
      timestamp,
      properties
    FROM events
    WHERE event = 'clearance_override'
      AND ${timeFilter}
      ${repoFilter}
      ${riskFilter}
      ${fileFilter}
    ORDER BY timestamp DESC
    LIMIT ${limit}
  `;
}

/**
 * @description Builds the HogQL query for fetching available repositories.
 * @returns HogQL query string
 */
export function buildRepoListQuery(): string {
	return `
    SELECT DISTINCT lower(properties.repo_name) AS repo_name
    FROM events
    WHERE properties.repo_name IS NOT NULL
      AND properties.repo_name != ''
    ORDER BY repo_name
  `;
}
