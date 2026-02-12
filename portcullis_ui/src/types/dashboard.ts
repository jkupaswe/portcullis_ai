/**
 * Types for the Portcullis dashboard.
 */

/** Valid time range options for filtering */
export type TimeRange = "24h" | "7d" | "30d";

/** Valid risk level options */
export type RiskLevel = "low" | "medium" | "high" | "critical";

/** Valid action type options */
export type ActionType = "proceed" | "block" | "override";

/** Valid recommendation values from the agent */
export type Recommendation = "proceed" | "proceed_with_mitigation" | "block";

/**
 * Signal metrics from temporal analysis tools.
 * All fields are optional as not every analysis produces all signals.
 */
export interface RiskSignals {
  /** Number of times this code has been reverted */
  revertCount?: number;
  /** Oscillation index (0-1) indicating code churn */
  oscillationIndex?: number;
  /** Number of files that depend on this code */
  dependentCount?: number;
  /** Chesterton's fence score indicating protected code patterns */
  chestertonsFences?: number;
}

/**
 * A single risk assessment or override event from telemetry.
 * This is the core data structure displayed in the audit log.
 */
export interface RiskEvent {
  /** Unique identifier for the event */
  id: string;
  /** Type of event: risk assessment or clearance override */
  eventType: "risk_assessed" | "clearance_override";
  /** When the event occurred */
  timestamp: Date;
  /** Session identifier for correlating events */
  sessionId?: string;
  /** Hashed repository identifier */
  repoHash: string;
  /** The assessed risk level */
  riskLevel: RiskLevel;
  /** Agent's recommendation based on analysis */
  recommendation: Recommendation;
  /** Derived action: proceed, block, or override */
  actionType: ActionType;
  /** Primary file affected (readable path for mock, hashed in production) */
  primaryFile: string;
  /** Total number of files in this change */
  fileCount: number;
  /** Brief description of the change */
  changeSummary: string;
  /** Full synthesis explanation from the agent */
  synthesis: string;
  /** Temporal analysis signals */
  signals: RiskSignals;
  /** Whether this event is an override */
  isOverride: boolean;
  /** Developer's justification for override (only for overrides) */
  overrideReason?: string;
  /** Clearance token (only for overrides) */
  clearanceToken?: string;
}

/**
 * Aggregated statistics for the summary cards.
 */
export interface DashboardStats {
  /** Total number of changes analyzed in the time period */
  changesAnalyzed: number;
  /** Percentage of blocks that were overridden */
  overrideRate: number;
  /** Number of blocks that were overridden */
  overridesCount: number;
  /** Total number of blocked changes */
  blocksTotal: number;
  /** Count of HIGH risk events */
  highCount: number;
  /** Count of CRITICAL risk events */
  criticalCount: number;
  /** Number of blocks that were accepted (not overridden) */
  blocksAccepted: number;
}

/**
 * Risk distribution for the chart.
 */
export interface RiskDistribution {
  low: number;
  medium: number;
  high: number;
  critical: number;
  total: number;
}

/**
 * A file's hotspot status based on event history.
 */
export interface FileHotspot {
  /** File path (readable for mock) */
  filePath: string;
  /** Count of HIGH/CRITICAL events for this file */
  highCriticalCount: number;
  /** Total events for this file */
  totalEvents: number;
  /** Derived status: hot, warm, or stable */
  status: "hot" | "warm" | "stable";
}

/**
 * Dashboard filter state used by all dashboard components.
 * Mirrors the URL search params but with proper typing.
 */
export interface DashboardFilters {
  /** Normalized repository name used for filtering */
  repo?: string;
  /** Time range filter: 24h, 7d, or 30d */
  timeRange: TimeRange;
  /** Risk levels to filter by (empty array = show all) */
  riskLevels: RiskLevel[];
  /** Action types to filter by (empty array = show all) */
  actionTypes: ActionType[];
  /** File path substring filter */
  fileFilter?: string;
  /** Current page number (1-indexed) */
  page: number;
}
