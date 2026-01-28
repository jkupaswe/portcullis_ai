/**
 * Mock response builders for PostHog API integration tests.
 *
 * These functions create mock responses that match the shape returned
 * by the server functions in src/lib/posthog/events.functions.ts
 */

import type {
  RiskEvent,
  DashboardStats,
  RiskDistribution,
  FileHotspot,
} from "../../src/types/dashboard";

/**
 * Creates a mock RiskEvent for testing.
 */
export function createMockRiskEvent(
  overrides: Partial<RiskEvent> = {}
): RiskEvent {
  const id = overrides.id ?? `RA-${Math.random().toString(16).slice(2, 10)}`;

  return {
    id,
    eventType: "risk_assessed",
    timestamp: new Date("2026-01-27T10:00:00Z"),
    sessionId: "sess-test-123",
    repoHash: "abc123def",
    riskLevel: "medium",
    recommendation: "proceed",
    actionType: "proceed",
    primaryFile: "src/example.py",
    fileCount: 1,
    changeSummary: "Test change summary",
    synthesis: "Test synthesis explanation",
    signals: {
      revertCount: 0,
      oscillationIndex: 0.1,
      dependentCount: 2,
    },
    isOverride: false,
    ...overrides,
  };
}

/**
 * Creates a mock override event for testing.
 */
export function createMockOverrideEvent(
  overrides: Partial<RiskEvent> = {}
): RiskEvent {
  return createMockRiskEvent({
    eventType: "clearance_override",
    actionType: "override",
    isOverride: true,
    overrideReason: "Test override reason",
    clearanceToken: "PC-OVR-2026...",
    riskLevel: "high",
    ...overrides,
  });
}

/**
 * Creates a mock audit log response.
 */
export function createMockAuditLogResponse(
  count: number = 10,
  totalCount?: number
): { events: RiskEvent[]; totalCount: number } {
  const events: RiskEvent[] = [];

  for (let i = 0; i < count; i++) {
    const isOverride = i % 5 === 0; // Every 5th event is an override
    const riskLevels: Array<RiskEvent["riskLevel"]> = [
      "low",
      "medium",
      "high",
      "critical",
    ];
    const riskLevel = riskLevels[i % 4];

    events.push(
      isOverride
        ? createMockOverrideEvent({
            id: `RA-${i.toString().padStart(8, "0")}`,
            riskLevel,
            primaryFile: `src/file-${i}.py`,
            timestamp: new Date(Date.now() - i * 3600000),
          })
        : createMockRiskEvent({
            id: `RA-${i.toString().padStart(8, "0")}`,
            riskLevel,
            primaryFile: `src/file-${i}.py`,
            timestamp: new Date(Date.now() - i * 3600000),
          })
    );
  }

  return {
    events,
    totalCount: totalCount ?? count * 2, // Simulate more events for pagination
  };
}

/**
 * Creates a mock dashboard stats response.
 */
export function createMockStatsResponse(): DashboardStats {
  return {
    changesAnalyzed: 150,
    overrideRate: 12.5,
    overridesCount: 6,
    blocksTotal: 48,
    highCount: 25,
    criticalCount: 8,
    blocksAccepted: 42,
  };
}

/**
 * Creates a mock risk distribution response.
 */
export function createMockRiskDistributionResponse(): RiskDistribution {
  return {
    low: 45,
    medium: 60,
    high: 35,
    critical: 10,
    total: 150,
  };
}

/**
 * Creates a mock hotspots response.
 */
export function createMockHotspotsResponse(count: number = 5): FileHotspot[] {
  const hotspots: FileHotspot[] = [];

  for (let i = 0; i < count; i++) {
    const highCriticalCount = Math.max(0, 5 - i);
    const totalEvents = 10 - i;

    hotspots.push({
      filePath: `src/services/service-${i}.py`,
      totalEvents,
      highCriticalCount,
      status:
        highCriticalCount >= 3 ? "hot" : highCriticalCount >= 1 ? "warm" : "stable",
    });
  }

  return hotspots;
}

/**
 * Creates a mock recent overrides response.
 */
export function createMockOverridesResponse(count: number = 5): RiskEvent[] {
  const overrides: RiskEvent[] = [];

  for (let i = 0; i < count; i++) {
    overrides.push(
      createMockOverrideEvent({
        id: `RA-ovr-${i.toString().padStart(4, "0")}`,
        primaryFile: `src/critical/file-${i}.py`,
        timestamp: new Date(Date.now() - i * 7200000),
        riskLevel: i % 2 === 0 ? "critical" : "high",
        overrideReason: `Override reason ${i + 1}`,
      })
    );
  }

  return overrides;
}
