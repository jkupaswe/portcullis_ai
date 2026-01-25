import type { RiskEvent } from "@/types/dashboard";

/**
 * Sample file paths for mock data.
 * Using readable paths since this is for internal pilot.
 */
const SAMPLE_FILES = [
  "src/services/scip_service.py",
  "src/server/clearance.py",
  "src/services/git_service.py",
  "src/server/handlers.py",
  "src/utils/config.py",
  "src/models/schemas.py",
  "src/services/analysis_service.py",
  "src/telemetry/collector.py",
] as const;

/**
 * Sample synthesis messages for mock events.
 */
const SAMPLE_SYNTHESES = [
  "2 reverts + oscillation 0.80 + 4 dependents = high coupling risk",
  "Stable history, no reverts in 90 days, low dependency count",
  "3 dependents, recent test coverage added, proceed with monitoring",
  "High oscillation index (0.75) indicates unstable code pattern",
  "Critical function with 12 dependents, requires thorough review",
  "Low risk: isolated utility function with comprehensive tests",
  "Medium risk: 2 dependents, last modified 45 days ago",
  "Chesterton's fence score 73: protected pattern detected",
] as const;

/**
 * Sample override reasons for mock data.
 */
const SAMPLE_OVERRIDE_REASONS = [
  "Martin approved for MVP deadline",
  "Emergency fix for PROD-123, post-mortem scheduled",
  "Discussed in architecture review, approved by tech lead",
  "Test coverage added in follow-up PR, safe to proceed",
  "Refactoring tracked in TECH-456, incremental approach approved",
] as const;

/**
 * Generates a deterministic mock event based on index.
 * This ensures consistent data across renders.
 *
 * @param index - The index used to generate deterministic values
 * @returns A complete RiskEvent object
 */
function generateMockEvent(index: number): RiskEvent {
  const isOverride = index % 7 === 0; // ~14% override rate
  const riskLevels: Array<RiskEvent["riskLevel"]> = [
    "low",
    "medium",
    "high",
    "critical",
  ];
  const riskIndex =
    index % 10 < 6 ? 0 : index % 10 < 8 ? 1 : index % 10 < 9 ? 2 : 3;
  const riskLevel = riskLevels[riskIndex];

  const isHighRisk = riskLevel === "high" || riskLevel === "critical";
  const recommendation: RiskEvent["recommendation"] = isHighRisk
    ? "block"
    : index % 3 === 0
      ? "proceed_with_mitigation"
      : "proceed";

  const actionType: RiskEvent["actionType"] = isOverride
    ? "override"
    : recommendation === "block"
      ? "block"
      : "proceed";

  // Generate timestamp within last 30 days
  const daysAgo = Math.floor(index / 3);
  const hoursOffset = index % 24;
  const timestamp = new Date();
  timestamp.setDate(timestamp.getDate() - daysAgo);
  timestamp.setHours(9 + (hoursOffset % 10), (index * 17) % 60, 0, 0);

  return {
    id: `evt-${String(index).padStart(4, "0")}`,
    eventType: isOverride ? "clearance_override" : "risk_assessed",
    timestamp,
    sessionId: `session-${Math.floor(index / 5)}`,
    repoHash: "abc123def456",
    riskLevel,
    recommendation,
    actionType,
    primaryFile: SAMPLE_FILES[index % SAMPLE_FILES.length],
    fileCount: 1 + (index % 3),
    changeSummary: `Update ${SAMPLE_FILES[index % SAMPLE_FILES.length].split("/").pop()}`,
    synthesis: SAMPLE_SYNTHESES[index % SAMPLE_SYNTHESES.length],
    signals: {
      revertCount: isHighRisk ? 2 + (index % 3) : index % 2,
      oscillationIndex: isHighRisk
        ? 0.7 + (index % 3) * 0.1
        : 0.2 + (index % 5) * 0.1,
      dependentCount: 1 + (index % 8),
      chestertonsFences: isHighRisk ? 60 + (index % 40) : 20 + (index % 30),
    },
    isOverride,
    overrideReason: isOverride
      ? SAMPLE_OVERRIDE_REASONS[index % SAMPLE_OVERRIDE_REASONS.length]
      : undefined,
    clearanceToken: isOverride
      ? `PC-OVR-20260120-${String(index).padStart(6, "0")}`
      : undefined,
  };
}

/** Number of mock events to generate */
const MOCK_EVENT_COUNT = 60;

/**
 * Static array of mock events for dashboard development.
 * Contains 60 events spanning the last 30 days.
 */
export const MOCK_EVENTS: RiskEvent[] = Array.from(
  { length: MOCK_EVENT_COUNT },
  (_, i) => generateMockEvent(i)
);
