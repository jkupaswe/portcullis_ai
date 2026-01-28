/**
 * Transform functions to convert PostHog events to application types.
 *
 * These functions handle the mapping from PostHog's event structure
 * to the RiskEvent type used throughout the dashboard.
 */

import type {
	ActionType,
	Recommendation,
	RiskEvent,
	RiskLevel,
	RiskSignals,
} from "@/types/dashboard";
import type {
	PostHogClearanceOverrideProperties,
	PostHogEventRow,
	PostHogRiskAssessedProperties,
} from "./types";

/**
 * Derives the action type from event type and recommendation.
 *
 * @param eventType - The PostHog event type
 * @param recommendation - The recommendation from risk assessment
 * @returns The derived action type
 */
function deriveActionType(
	eventType: string,
	recommendation: string,
): ActionType {
	if (eventType === "clearance_override") {
		return "override";
	}
	if (recommendation === "block") {
		return "block";
	}
	return "proceed";
}

/**
 * Safely parses signals from PostHog properties.
 *
 * @param signals - Raw signals object from PostHog
 * @returns Normalized RiskSignals object
 */
function parseSignals(
	signals: PostHogRiskAssessedProperties["signals"] | undefined,
): RiskSignals {
	if (!signals) {
		return {};
	}

	return {
		revertCount: signals.revert_count ?? undefined,
		oscillationIndex: signals.oscillation_index ?? undefined,
		dependentCount: signals.dependent_count ?? undefined,
		chestertonsFences: signals.chestertons_fences ?? undefined,
	};
}

/**
 * Transforms a PostHog risk_assessed event row into a RiskEvent.
 *
 * @param row - Raw row from PostHog query [event, timestamp, properties]
 * @returns Transformed RiskEvent
 */
export function transformRiskAssessedEvent(row: PostHogEventRow): RiskEvent {
	const [event, timestamp, propertiesJson] = row;
	const props = JSON.parse(propertiesJson) as PostHogRiskAssessedProperties;

	return {
		id: props.risk_assessment_id,
		eventType: "risk_assessed",
		timestamp: new Date(timestamp),
		sessionId: props.session_id,
		repoHash: props.repo_hash,
		riskLevel: props.risk_level as RiskLevel,
		recommendation: props.recommendation as Recommendation,
		actionType: deriveActionType(event, props.recommendation),
		primaryFile: props.file_names?.[0] ?? "unknown",
		fileCount: props.file_count ?? 1,
		changeSummary: props.change_summary ?? "",
		synthesis: props.synthesis ?? "",
		signals: parseSignals(props.signals),
		isOverride: false,
	};
}

/**
 * Transforms a PostHog clearance_override event row into a RiskEvent.
 *
 * @param row - Raw row from PostHog query [event, timestamp, properties]
 * @returns Transformed RiskEvent
 */
export function transformClearanceOverrideEvent(
	row: PostHogEventRow,
): RiskEvent {
	const [_event, timestamp, propertiesJson] = row;
	const props = JSON.parse(
		propertiesJson,
	) as PostHogClearanceOverrideProperties;

	return {
		id: props.risk_assessment_id,
		eventType: "clearance_override",
		timestamp: new Date(timestamp),
		sessionId: props.session_id,
		repoHash: props.repo_hash,
		riskLevel: props.risk_level as RiskLevel,
		recommendation: "block", // Overrides always had a block recommendation
		actionType: "override",
		primaryFile: props.file_name ?? "unknown",
		fileCount: 1,
		changeSummary: "", // Not available in override event
		synthesis: "", // Not available in override event
		signals: {
			revertCount: props.revert_count ?? undefined,
			dependentCount: props.dependency_count ?? undefined,
		},
		isOverride: true,
		overrideReason: props.override_reason_preview ?? undefined,
		clearanceToken: props.token_prefix ? `${props.token_prefix}...` : undefined,
	};
}

/**
 * Transforms a mixed array of PostHog event rows into RiskEvents.
 * Handles both risk_assessed and clearance_override events.
 *
 * @param rows - Array of raw PostHog query rows
 * @returns Array of transformed RiskEvents
 */
export function transformEventRows(rows: PostHogEventRow[]): RiskEvent[] {
	return rows.map((row) => {
		const [eventType] = row;

		if (eventType === "clearance_override") {
			return transformClearanceOverrideEvent(row);
		}

		return transformRiskAssessedEvent(row);
	});
}

/**
 * Parses an ISO timestamp string from PostHog into a Date.
 * Handles various PostHog timestamp formats.
 *
 * @param timestamp - ISO timestamp string from PostHog
 * @returns JavaScript Date object
 */
export function parsePostHogTimestamp(timestamp: string): Date {
	// PostHog returns ISO 8601 format: "2026-01-27T10:30:00.000Z"
	return new Date(timestamp);
}
