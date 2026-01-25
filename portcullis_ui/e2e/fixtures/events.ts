import type {
  RiskEvent,
  RiskLevel,
  ActionType,
  Recommendation,
  RiskSignals,
} from "../../src/types/dashboard";

/**
 * Default signal values for mock events.
 */
const DEFAULT_SIGNALS: RiskSignals = {
  revertCount: 0,
  oscillationIndex: 0.1,
  dependentCount: 1,
  chestertonsFences: 20,
};

/**
 * Factory function to create a mock RiskEvent with sensible defaults.
 * All fields can be overridden via the `overrides` parameter.
 *
 * @example
 * // Create a basic event
 * createMockEvent({ id: "evt-001" })
 *
 * @example
 * // Create a critical override event
 * createMockEvent({
 *   id: "evt-002",
 *   riskLevel: "critical",
 *   actionType: "override",
 *   isOverride: true,
 *   overrideReason: "False positive",
 * })
 */
export function createMockEvent(
  overrides: Partial<RiskEvent> = {}
): RiskEvent {
  const id = overrides.id ?? "test-evt-001";
  const riskLevel = overrides.riskLevel ?? "medium";
  const actionType = overrides.actionType ?? "proceed";
  const isOverride = overrides.isOverride ?? actionType === "override";

  // Derive recommendation from action type if not provided
  let recommendation: Recommendation = "proceed";
  if (actionType === "block" || actionType === "override") {
    recommendation = "block";
  }

  return {
    id,
    eventType: overrides.eventType ?? "risk_assessed",
    timestamp: overrides.timestamp ?? new Date("2026-01-25T12:00:00Z"),
    sessionId: overrides.sessionId ?? `session-${id}`,
    repoHash: overrides.repoHash ?? "repo-hash-abc123",
    riskLevel,
    recommendation: overrides.recommendation ?? recommendation,
    actionType,
    primaryFile: overrides.primaryFile ?? "src/test/example.ts",
    fileCount: overrides.fileCount ?? 1,
    changeSummary: overrides.changeSummary ?? "Test change summary",
    synthesis:
      overrides.synthesis ??
      "This is a test synthesis explaining the risk assessment.",
    signals: overrides.signals ?? { ...DEFAULT_SIGNALS },
    isOverride,
    overrideReason: overrides.overrideReason,
    clearanceToken: overrides.clearanceToken,
  };
}

/**
 * Create multiple events with sequential IDs.
 *
 * @param count Number of events to create
 * @param baseOverrides Overrides applied to all events
 * @param perEventOverrides Function to generate per-event overrides based on index
 */
export function createMockEvents(
  count: number,
  baseOverrides: Partial<RiskEvent> = {},
  perEventOverrides?: (index: number) => Partial<RiskEvent>
): RiskEvent[] {
  return Array.from({ length: count }, (_, i) => {
    const indexOverrides = perEventOverrides?.(i) ?? {};
    return createMockEvent({
      id: `evt-${String(i + 1).padStart(3, "0")}`,
      ...baseOverrides,
      ...indexOverrides,
    });
  });
}

/**
 * Helper to create events distributed across multiple files.
 *
 * @param files Array of file paths
 * @param eventsPerFile Number of events per file
 * @param riskDistribution Distribution of risk levels per file
 */
export function createEventsForFiles(
  files: string[],
  eventsPerFile: number,
  riskDistribution: {
    low?: number;
    medium?: number;
    high?: number;
    critical?: number;
  } = { low: 1, medium: 1 }
): RiskEvent[] {
  const events: RiskEvent[] = [];
  let eventId = 1;

  for (const file of files) {
    const riskLevels: RiskLevel[] = [];

    // Build risk level array based on distribution
    for (const [level, count] of Object.entries(riskDistribution)) {
      for (let i = 0; i < (count ?? 0); i++) {
        riskLevels.push(level as RiskLevel);
      }
    }

    // Pad with medium if we need more events
    while (riskLevels.length < eventsPerFile) {
      riskLevels.push("medium");
    }

    // Create events for this file
    for (let i = 0; i < eventsPerFile; i++) {
      const riskLevel = riskLevels[i] ?? "medium";
      const actionType: ActionType =
        riskLevel === "critical" || riskLevel === "high" ? "block" : "proceed";

      events.push(
        createMockEvent({
          id: `evt-${String(eventId++).padStart(3, "0")}`,
          primaryFile: file,
          riskLevel,
          actionType,
          timestamp: new Date(
            Date.now() - (eventId - 1) * 3600000 // 1 hour apart
          ),
        })
      );
    }
  }

  return events;
}
