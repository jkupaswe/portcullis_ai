/**
 * TypeScript types for PostHog Query API responses.
 *
 * These types represent the raw data returned from PostHog's HogQL queries.
 * They are transformed into the application's RiskEvent type before use.
 */

/**
 * Response shape from PostHog's Query API.
 * The results are returned as a 2D array where each inner array is a row.
 */
export interface PostHogQueryResponse<T extends unknown[] = unknown[]> {
	/** The HogQL query that was executed */
	query?: string;
	/** Array of result rows, each row is an array of column values */
	results: T[];
	/** Column types (e.g., "String", "DateTime", "Int64") */
	types?: string[];
	/** Column names/aliases matching the SELECT clause */
	columns?: string[];
	/** The generated HogQL with expressions inlined */
	hogql?: string;
	/** Generated ClickHouse SQL for debugging */
	clickhouse?: string;
	/** Whether there are more results (for pagination) */
	hasMore?: boolean;
	/** Total count if requested */
	count?: number;
}

/**
 * Properties captured in a risk_assessed event.
 * Matches the telemetry from historepo_ai/src/server/risk_reporting.py
 */
export interface PostHogRiskAssessedProperties {
	risk_assessment_id: string;
	file_names: string[];
	file_count: number;
	repo_name: string | null;
	user_identifier: string;
	risk_level: "critical" | "high" | "medium" | "low";
	change_summary: string | null;
	synthesis: string | null;
	recommendation: "proceed" | "proceed_with_mitigation" | "block";
	signals: {
		revert_count?: number | null;
		oscillation_index?: number | null;
		dependent_count?: number | null;
		chestertons_fences?: number | null;
	};
	session_id: string;
	repo_hash: string;
	timestamp: number;
}

/**
 * Properties captured in a clearance_override event.
 * Matches the telemetry from historepo_ai/src/server/clearance.py
 */
export interface PostHogClearanceOverrideProperties {
	risk_assessment_id: string;
	file_name: string;
	repo_name: string | null;
	user_identifier: string;
	risk_level: "critical" | "high" | "medium" | "low";
	line_number?: number | null;
	symbol_name?: string | null;
	has_mitigation: boolean;
	mitigation_preview?: string | null;
	dependency_count?: number | null;
	revert_count?: number | null;
	token_prefix: string;
	override_reason_preview?: string | null;
	session_id: string;
	repo_hash: string;
}

/**
 * Combined row type for events query.
 * Columns: event, timestamp, properties (as JSON string)
 */
export type PostHogEventRow = [
	event: string,
	timestamp: string,
	properties: string,
];

/**
 * Row type for aggregation queries (stats, distribution).
 * Structure varies by query.
 */
export type PostHogAggregationRow = (string | number | null)[];

/**
 * Request body for PostHog Query API.
 */
export interface PostHogQueryRequest {
	query: {
		kind: "HogQLQuery";
		query: string;
	};
	name?: string;
}

/**
 * Pagination parameters for server-side pagination.
 */
export interface PostHogPaginationParams {
	limit: number;
	offset: number;
}
