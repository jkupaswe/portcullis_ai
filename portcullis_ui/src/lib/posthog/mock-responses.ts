import type { Recommendation, RiskLevel } from "@/types/dashboard";
import type { PostHogQueryResponse, PostHogEventRow } from "./types";

/**
 * Stable repo names for E2E mocks.
 * These names must satisfy the repo name schema.
 */
export const MOCK_REPO_NAMES = ["portcullis-ui", "portcullis-api"] as const;

const MOCK_TIMESTAMP_BASE = new Date("2026-02-05T12:00:00.000Z");
const REPO_FILTER_REGEX =
	/lower\(properties\.repo_name\)\s*=\s*'([^']+)'/i;
const EMPTY_RESULTS: PostHogQueryResponse = { results: [] };

type MockRepo = (typeof MOCK_REPO_NAMES)[number];

interface MockEvent {
	repo: MockRepo;
	eventType: "risk_assessed" | "clearance_override";
	riskLevel: RiskLevel;
	recommendation?: Recommendation;
	fileName: string;
	row: PostHogEventRow;
}

function formatTimestamp(offsetMinutes: number): string {
	return new Date(
		MOCK_TIMESTAMP_BASE.getTime() + offsetMinutes * 60 * 1000,
	).toISOString();
}

function buildRiskAssessedRow(options: {
	repo: MockRepo;
	id: string;
	fileName: string;
	riskLevel: RiskLevel;
	recommendation: Recommendation;
	offsetMinutes: number;
}): PostHogEventRow {
	const timestamp = formatTimestamp(options.offsetMinutes);
	const properties = {
		risk_assessment_id: options.id,
		file_names: [options.fileName],
		file_count: 1,
		repo_name: options.repo,
		user_identifier: "e2e-user",
		risk_level: options.riskLevel,
		change_summary: "Mock change summary",
		synthesis: "Mock synthesis summary",
		recommendation: options.recommendation,
		signals: {
			revert_count: 1,
			oscillation_index: 0.42,
			dependent_count: 3,
			chestertons_fences: 55,
		},
		session_id: "session-mock-1",
		repo_hash: "mock-repo-hash",
		timestamp: Math.floor(Date.parse(timestamp) / 1000),
	};

	return ["risk_assessed", timestamp, JSON.stringify(properties)];
}

function buildOverrideRow(options: {
	repo: MockRepo;
	id: string;
	fileName: string;
	riskLevel: RiskLevel;
	offsetMinutes: number;
}): PostHogEventRow {
	const timestamp = formatTimestamp(options.offsetMinutes);
	const properties = {
		risk_assessment_id: options.id,
		file_name: options.fileName,
		repo_name: options.repo,
		user_identifier: "e2e-user",
		risk_level: options.riskLevel,
		has_mitigation: false,
		token_prefix: "PC-OVR-2026-0001",
		override_reason_preview: "Mock override approved",
		session_id: "session-mock-2",
		repo_hash: "mock-repo-hash",
		dependency_count: 2,
		revert_count: 1,
	};

	return ["clearance_override", timestamp, JSON.stringify(properties)];
}

const MOCK_EVENTS: MockEvent[] = [
	{
		repo: "portcullis-ui",
		eventType: "risk_assessed",
		riskLevel: "high",
		recommendation: "block",
		fileName: "src/ui/ui-widget.tsx",
		row: buildRiskAssessedRow({
			repo: "portcullis-ui",
			id: "ui-risk-001",
			fileName: "src/ui/ui-widget.tsx",
			riskLevel: "high",
			recommendation: "block",
			offsetMinutes: 0,
		}),
	},
	{
		repo: "portcullis-ui",
		eventType: "clearance_override",
		riskLevel: "critical",
		fileName: "src/ui/ui-overrides.tsx",
		row: buildOverrideRow({
			repo: "portcullis-ui",
			id: "ui-override-001",
			fileName: "src/ui/ui-overrides.tsx",
			riskLevel: "critical",
			offsetMinutes: 15,
		}),
	},
	{
		repo: "portcullis-api",
		eventType: "risk_assessed",
		riskLevel: "medium",
		recommendation: "proceed",
		fileName: "src/api/api-handler.ts",
		row: buildRiskAssessedRow({
			repo: "portcullis-api",
			id: "api-risk-001",
			fileName: "src/api/api-handler.ts",
			riskLevel: "medium",
			recommendation: "proceed",
			offsetMinutes: 5,
		}),
	},
];

function extractRepoFilter(query: string): MockRepo | undefined {
	const match = query.match(REPO_FILTER_REGEX);
	if (!match) {
		return undefined;
	}

	const repo = match[1]?.toLowerCase() ?? "";
	return MOCK_REPO_NAMES.find((candidate) => candidate === repo);
}

function getEventsForRepo(repo?: MockRepo): MockEvent[] {
	if (!repo) {
		return [];
	}

	return MOCK_EVENTS.filter((event) => event.repo === repo);
}

function toAuditLogResponse(repo?: MockRepo): PostHogQueryResponse<PostHogEventRow> {
	const events = getEventsForRepo(repo).map((event) => event.row);
	return { results: events };
}

function toAuditLogCountResponse(
	repo?: MockRepo,
): PostHogQueryResponse<[number]> {
	return { results: [[getEventsForRepo(repo).length]] };
}

function toStatsResponse(
	repo?: MockRepo,
): PostHogQueryResponse<(string | number | null)[]> {
	const events = getEventsForRepo(repo);
	const totalEvents = events.length;
	const overrideCount = events.filter(
		(event) => event.eventType === "clearance_override",
	).length;
	const blockCount = events.filter(
		(event) =>
			event.eventType === "risk_assessed" && event.recommendation === "block",
	).length;
	const highCount = events.filter((event) => event.riskLevel === "high").length;
	const criticalCount = events.filter(
		(event) => event.riskLevel === "critical",
	).length;

	return {
		results: [[
			totalEvents,
			overrideCount,
			blockCount,
			highCount,
			criticalCount,
		]],
	};
}

function toRiskDistributionResponse(
	repo?: MockRepo,
): PostHogQueryResponse<[string, number]> {
	const events = getEventsForRepo(repo);
	const counts = new Map<RiskLevel, number>([
		["low", 0],
		["medium", 0],
		["high", 0],
		["critical", 0],
	]);

	for (const event of events) {
		counts.set(event.riskLevel, (counts.get(event.riskLevel) ?? 0) + 1);
	}

	const results: [string, number][] = Array.from(counts.entries()).map(
		([level, count]) => [level, count],
	);

	return { results };
}

function toHotspotsResponse(
	repo?: MockRepo,
): PostHogQueryResponse<[string, number, number]> {
	const events = getEventsForRepo(repo);
	const fileMap = new Map<string, { total: number; highCritical: number }>();

	for (const event of events) {
		const key = event.fileName;
		const entry = fileMap.get(key) ?? { total: 0, highCritical: 0 };
		entry.total += 1;
		if (event.riskLevel === "high" || event.riskLevel === "critical") {
			entry.highCritical += 1;
		}
		fileMap.set(key, entry);
	}

	const results: [string, number, number][] = Array.from(fileMap.entries()).map(
		([fileName, counts]) => [fileName, counts.total, counts.highCritical],
	);

	return { results };
}

function toOverridesResponse(
	repo?: MockRepo,
): PostHogQueryResponse<PostHogEventRow> {
	const events = getEventsForRepo(repo)
		.filter((event) => event.eventType === "clearance_override")
		.map((event) => event.row);
	return { results: events };
}

/**
 * @description Returns deterministic PostHog query responses for E2E tests.
 * @param queryName - The named PostHog query identifier
 * @param query - The raw HogQL query string
 * @returns Mocked PostHog query response payload
 */
export function getMockPostHogResponse<T extends unknown[] = unknown[]>(
	queryName: string | undefined,
	query: string,
): PostHogQueryResponse<T> {
	const repo = extractRepoFilter(query);

	switch (queryName) {
		case "portcullis_repo_list":
			return {
				results: MOCK_REPO_NAMES.map((repoName) => [repoName]),
				} as unknown as PostHogQueryResponse<T>;
		case "portcullis_audit_log":
				return toAuditLogResponse(repo) as unknown as PostHogQueryResponse<T>;
		case "portcullis_audit_log_count":
				return toAuditLogCountResponse(repo) as unknown as PostHogQueryResponse<T>;
		case "portcullis_dashboard_stats":
				return toStatsResponse(repo) as unknown as PostHogQueryResponse<T>;
		case "portcullis_risk_distribution":
				return toRiskDistributionResponse(repo) as unknown as PostHogQueryResponse<T>;
		case "portcullis_file_hotspots":
				return toHotspotsResponse(repo) as unknown as PostHogQueryResponse<T>;
		case "portcullis_recent_overrides":
				return toOverridesResponse(repo) as unknown as PostHogQueryResponse<T>;
		default:
				return EMPTY_RESULTS as unknown as PostHogQueryResponse<T>;
	}
}
