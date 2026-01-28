import { createMockEvent, createEventsForFiles } from "./events";
import type { RiskEvent } from "../../src/types/dashboard";

/**
 * Test scenario definition.
 * Each scenario provides deterministic data for assertions.
 */
export interface TestScenario {
  /** Human-readable name */
  name: string;
  /** Description of what this scenario tests */
  description: string;
  /** The mock events for this scenario */
  events: RiskEvent[];
  /** Expected values for assertions */
  expected: {
    /** Total event count */
    totalEvents: number;
    /** Unique files in the dataset */
    files: string[];
    /** Stats values */
    stats: {
      changesAnalyzed: number;
      overrideRate: number;
      highCriticalCount: number;
      blocksAccepted: number;
    };
    /** Risk distribution counts */
    riskDistribution: {
      low: number;
      medium: number;
      high: number;
      critical: number;
    };
  };
}

// =============================================================================
// SCENARIO: Default Unfiltered
// =============================================================================
const defaultUnfilteredFiles = [
  "src/services/auth_service.py",
  "src/api/handlers.py",
  "src/utils/config.py",
  "src/models/user.py",
];

const defaultUnfilteredEvents = createEventsForFiles(
  defaultUnfilteredFiles,
  2, // 2 events per file = 8 total
  { low: 1, medium: 1 } // 1 low, 1 medium per file
);

export const defaultUnfiltered: TestScenario = {
  name: "Default Unfiltered",
  description:
    "8 events across 4 files. All low/medium risk, no overrides. Used to test default/unfiltered state.",
  events: defaultUnfilteredEvents,
  expected: {
    totalEvents: 8,
    files: defaultUnfilteredFiles,
    stats: {
      changesAnalyzed: 8,
      overrideRate: 0,
      highCriticalCount: 0,
      blocksAccepted: 0,
    },
    riskDistribution: {
      low: 4,
      medium: 4,
      high: 0,
      critical: 0,
    },
  },
};

// =============================================================================
// SCENARIO: Multiple Files (for filtering tests)
// =============================================================================
const multipleFilesData = [
  "src/services/scip_service.py",
  "src/server/clearance.py",
  "src/utils/helpers.py",
];

// Manually create events with specific risk levels for predictable filtering
const multipleFilesEvents: RiskEvent[] = [
  // scip_service.py: 3 events (1 low, 1 high, 1 critical = 2 high/critical)
  createMockEvent({
    id: "evt-001",
    primaryFile: "src/services/scip_service.py",
    riskLevel: "low",
    actionType: "proceed",
    timestamp: new Date("2026-01-25T10:00:00Z"),
  }),
  createMockEvent({
    id: "evt-002",
    primaryFile: "src/services/scip_service.py",
    riskLevel: "high",
    actionType: "block",
    timestamp: new Date("2026-01-25T11:00:00Z"),
  }),
  createMockEvent({
    id: "evt-003",
    primaryFile: "src/services/scip_service.py",
    riskLevel: "critical",
    actionType: "block",
    timestamp: new Date("2026-01-25T12:00:00Z"),
  }),

  // clearance.py: 2 events (1 medium, 1 override)
  createMockEvent({
    id: "evt-004",
    primaryFile: "src/server/clearance.py",
    riskLevel: "medium",
    actionType: "proceed",
    timestamp: new Date("2026-01-25T09:00:00Z"),
  }),
  createMockEvent({
    id: "evt-005",
    primaryFile: "src/server/clearance.py",
    riskLevel: "high",
    actionType: "override",
    isOverride: true,
    overrideReason: "False positive - test code",
    timestamp: new Date("2026-01-25T13:00:00Z"),
  }),

  // helpers.py: 1 event (low)
  createMockEvent({
    id: "evt-006",
    primaryFile: "src/utils/helpers.py",
    riskLevel: "low",
    actionType: "proceed",
    timestamp: new Date("2026-01-25T08:00:00Z"),
  }),
];

export const multipleFiles: TestScenario = {
  name: "Multiple Files",
  description:
    "6 events across 3 files with varied risk levels and 1 override. Used for file filter tests.",
  events: multipleFilesEvents,
  expected: {
    totalEvents: 6,
    files: multipleFilesData,
    stats: {
      changesAnalyzed: 6,
      overrideRate: 33, // 1 override out of 3 blocks (high, critical, override)
      highCriticalCount: 3, // 1 high + 1 critical + 1 high override
      blocksAccepted: 2, // 2 blocks not overridden (high + critical from scip_service)
    },
    riskDistribution: {
      low: 2,
      medium: 1,
      high: 2, // evt-002 + evt-005
      critical: 1, // evt-003
    },
  },
};

// =============================================================================
// SCENARIO: Single File (for specific file assertions)
// =============================================================================
const singleFileEvents: RiskEvent[] = [
  createMockEvent({
    id: "evt-001",
    primaryFile: "src/services/scip_service.py",
    riskLevel: "low",
    actionType: "proceed",
    timestamp: new Date("2026-01-25T10:00:00Z"),
  }),
  createMockEvent({
    id: "evt-002",
    primaryFile: "src/services/scip_service.py",
    riskLevel: "medium",
    actionType: "proceed",
    timestamp: new Date("2026-01-25T11:00:00Z"),
  }),
  createMockEvent({
    id: "evt-003",
    primaryFile: "src/services/scip_service.py",
    riskLevel: "high",
    actionType: "block",
    timestamp: new Date("2026-01-25T12:00:00Z"),
  }),
];

export const singleFile: TestScenario = {
  name: "Single File",
  description:
    "3 events all on scip_service.py. Used when filtering should show single file results.",
  events: singleFileEvents,
  expected: {
    totalEvents: 3,
    files: ["src/services/scip_service.py"],
    stats: {
      changesAnalyzed: 3,
      overrideRate: 0,
      highCriticalCount: 1,
      blocksAccepted: 1,
    },
    riskDistribution: {
      low: 1,
      medium: 1,
      high: 1,
      critical: 0,
    },
  },
};

// =============================================================================
// SCENARIO: Empty Timeframe (no events)
// =============================================================================
export const emptyTimeframe: TestScenario = {
  name: "Empty Timeframe",
  description: "No events in the selected timeframe. Used to test empty states.",
  events: [],
  expected: {
    totalEvents: 0,
    files: [],
    stats: {
      changesAnalyzed: 0,
      overrideRate: 0,
      highCriticalCount: 0,
      blocksAccepted: 0,
    },
    riskDistribution: {
      low: 0,
      medium: 0,
      high: 0,
      critical: 0,
    },
  },
};

// =============================================================================
// SCENARIO: File Filter Applied (expected values after filtering)
// =============================================================================

/**
 * Expected values when filtering multipleFiles scenario by scip_service.py
 */
export const multipleFilesFilteredByScipService = {
  totalEvents: 3,
  stats: {
    changesAnalyzed: 3,
    overrideRate: 0,
    highCriticalCount: 2, // 1 high + 1 critical
    blocksAccepted: 2,
  },
  riskDistribution: {
    low: 1,
    medium: 0,
    high: 1,
    critical: 1,
  },
};

/**
 * Expected values when filtering multipleFiles scenario by clearance.py
 */
export const multipleFilesFilteredByClearance = {
  totalEvents: 2,
  stats: {
    changesAnalyzed: 2,
    overrideRate: 100, // 1 override out of 1 block
    highCriticalCount: 1, // 1 high override
    blocksAccepted: 0,
  },
  riskDistribution: {
    low: 0,
    medium: 1,
    high: 1,
    critical: 0,
  },
};

// =============================================================================
// ALL SCENARIOS EXPORT
// =============================================================================
export const scenarios = {
  defaultUnfiltered,
  multipleFiles,
  singleFile,
  emptyTimeframe,
} as const;

export type ScenarioName = keyof typeof scenarios;
