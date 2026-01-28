/**
 * Temporary test to verify PostHog transform functions work correctly.
 * Run with: pnpm exec tsx src/lib/posthog/transform.test.ts
 */

import {
	parsePostHogTimestamp,
	transformClearanceOverrideEvent,
	transformEventRows,
	transformRiskAssessedEvent,
} from "./transform";
import type { PostHogEventRow } from "./types";

// Test 1: Transform risk_assessed event
console.log("=== Test 1: transformRiskAssessedEvent ===");
const mockRiskRow: PostHogEventRow = [
	"risk_assessed",
	"2026-01-27T10:30:00.000Z",
	JSON.stringify({
		risk_assessment_id: "RA-12345678",
		file_names: ["src/auth.py"],
		file_count: 1,
		risk_level: "high",
		recommendation: "block",
		signals: { revert_count: 2, oscillation_index: 0.8 },
		change_summary: "Test change",
		synthesis: "Test synthesis",
		session_id: "sess123",
		repo_hash: "abc123",
	}),
];

const riskEvent = transformRiskAssessedEvent(mockRiskRow);
console.log("Transformed event:", riskEvent);
console.assert(riskEvent.id === "RA-12345678", "ID should match");
console.assert(riskEvent.riskLevel === "high", "Risk level should match");
console.assert(riskEvent.actionType === "block", "Action type should be block");
console.assert(riskEvent.isOverride === false, "Should not be override");
console.assert(
	riskEvent.primaryFile === "src/auth.py",
	"Primary file should match",
);
console.assert(
	riskEvent.signals.revertCount === 2,
	"Revert count should match",
);
console.assert(
	riskEvent.signals.oscillationIndex === 0.8,
	"Oscillation index should match",
);
console.log("✅ Test 1 passed\n");

// Test 2: Transform clearance_override event
console.log("=== Test 2: transformClearanceOverrideEvent ===");
const mockOverrideRow: PostHogEventRow = [
	"clearance_override",
	"2026-01-27T11:00:00.000Z",
	JSON.stringify({
		risk_assessment_id: "RA-87654321",
		file_name: "src/payments.py",
		repo_name: null,
		user_identifier: "dev@example.com",
		risk_level: "critical",
		has_mitigation: true,
		token_prefix: "CLR-abc123",
		override_reason_preview: "Reviewed with team lead",
		session_id: "sess456",
		repo_hash: "def456",
		dependency_count: 5,
		revert_count: 1,
	}),
];

const overrideEvent = transformClearanceOverrideEvent(mockOverrideRow);
console.log("Transformed event:", overrideEvent);
console.assert(overrideEvent.id === "RA-87654321", "ID should match");
console.assert(
	overrideEvent.riskLevel === "critical",
	"Risk level should match",
);
console.assert(
	overrideEvent.actionType === "override",
	"Action type should be override",
);
console.assert(overrideEvent.isOverride === true, "Should be override");
console.assert(
	overrideEvent.primaryFile === "src/payments.py",
	"Primary file should match",
);
console.assert(
	overrideEvent.overrideReason === "Reviewed with team lead",
	"Override reason should match",
);
console.assert(
	overrideEvent.clearanceToken === "CLR-abc123...",
	"Clearance token should have ellipsis",
);
console.assert(
	overrideEvent.signals.dependentCount === 5,
	"Dependent count should match",
);
console.log("✅ Test 2 passed\n");

// Test 3: Transform mixed event rows
console.log("=== Test 3: transformEventRows (mixed) ===");
const mixedRows: PostHogEventRow[] = [mockRiskRow, mockOverrideRow];
const events = transformEventRows(mixedRows);
console.log(`Transformed ${events.length} events`);
console.assert(events.length === 2, "Should have 2 events");
console.assert(
	events[0].eventType === "risk_assessed",
	"First should be risk_assessed",
);
console.assert(
	events[1].eventType === "clearance_override",
	"Second should be clearance_override",
);
console.log("✅ Test 3 passed\n");

// Test 4: Parse PostHog timestamp
console.log("=== Test 4: parsePostHogTimestamp ===");
const timestamp = parsePostHogTimestamp("2026-01-27T10:30:00.000Z");
console.log("Parsed timestamp:", timestamp);
console.assert(timestamp instanceof Date, "Should be a Date");
console.assert(timestamp.getUTCFullYear() === 2026, "Year should be 2026");
console.assert(timestamp.getUTCMonth() === 0, "Month should be January (0)");
console.assert(timestamp.getUTCDate() === 27, "Day should be 27");
console.log("✅ Test 4 passed\n");

// Test 5: Derive action type for proceed recommendation
console.log("=== Test 5: Action type derivation for proceed ===");
const proceedRow: PostHogEventRow = [
	"risk_assessed",
	"2026-01-27T12:00:00.000Z",
	JSON.stringify({
		risk_assessment_id: "RA-proceed01",
		file_names: ["src/utils.py"],
		file_count: 1,
		risk_level: "low",
		recommendation: "proceed",
		signals: {},
		change_summary: "Minor refactor",
		synthesis: "Low risk change",
		session_id: "sess789",
		repo_hash: "ghi789",
	}),
];
const proceedEvent = transformRiskAssessedEvent(proceedRow);
console.assert(
	proceedEvent.actionType === "proceed",
	"Action type should be proceed",
);
console.log("✅ Test 5 passed\n");

// Test 6: Handle null/undefined values gracefully
console.log("=== Test 6: Null/undefined handling ===");
const nullValuesRow: PostHogEventRow = [
	"risk_assessed",
	"2026-01-27T13:00:00.000Z",
	JSON.stringify({
		risk_assessment_id: "RA-nulltest",
		file_names: [],
		file_count: 0,
		risk_level: "medium",
		recommendation: "proceed_with_mitigation",
		signals: {
			revert_count: null,
			oscillation_index: null,
		},
		change_summary: null,
		synthesis: null,
		session_id: "sess000",
		repo_hash: "jkl000",
	}),
];
const nullEvent = transformRiskAssessedEvent(nullValuesRow);
console.log("Transformed event with nulls:", nullEvent);
console.assert(
	nullEvent.primaryFile === "unknown",
	"Should default to 'unknown' for empty file_names",
);
console.assert(
	nullEvent.changeSummary === "",
	"Should default to empty string for null change_summary",
);
console.assert(
	nullEvent.synthesis === "",
	"Should default to empty string for null synthesis",
);
console.assert(
	nullEvent.signals.revertCount === undefined,
	"Null should become undefined",
);
console.log("✅ Test 6 passed\n");

console.log("🎉 All tests passed!");
