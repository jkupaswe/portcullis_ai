import type { ActionType, RiskLevel, TimeRange } from "@/types/dashboard";

/**
 * Color configuration for risk levels throughout the dashboard.
 * Each level has background, text, and fill (for charts) variants.
 */
export const RISK_LEVEL_COLORS = {
  low: {
    background: "bg-green-100 dark:bg-green-950",
    text: "text-green-800 dark:text-green-200",
    border: "border-green-200 dark:border-green-800",
    fill: "#22c55e",
    emoji: "🟢",
  },
  medium: {
    background: "bg-yellow-100 dark:bg-yellow-950",
    text: "text-yellow-800 dark:text-yellow-200",
    border: "border-yellow-200 dark:border-yellow-800",
    fill: "#eab308",
    emoji: "🟡",
  },
  high: {
    background: "bg-orange-100 dark:bg-orange-950",
    text: "text-orange-800 dark:text-orange-200",
    border: "border-orange-200 dark:border-orange-800",
    fill: "#f97316",
    emoji: "🟠",
  },
  critical: {
    background: "bg-red-100 dark:bg-red-950",
    text: "text-red-800 dark:text-red-200",
    border: "border-red-200 dark:border-red-800",
    fill: "#ef4444",
    emoji: "🔴",
  },
} as const;

/**
 * Color configuration for action types (rows in audit log).
 * OVERRIDE uses blue to distinguish from risk colors.
 */
export const ACTION_TYPE_COLORS = {
  proceed: {
    background: "bg-transparent",
    text: "text-foreground",
    border: "border-border",
  },
  block: {
    background: "bg-red-50 dark:bg-red-950/50",
    text: "text-red-800 dark:text-red-200",
    border: "border-red-200 dark:border-red-800",
  },
  override: {
    background: "bg-blue-50 dark:bg-blue-950/50",
    text: "text-blue-800 dark:text-blue-200",
    border: "border-blue-200 dark:border-blue-800",
  },
} as const;

/**
 * Hotspot status thresholds and display configuration.
 * Files are categorized based on HIGH/CRITICAL event count.
 */
export const HOTSPOT_STATUS = {
  hot: {
    minEvents: 3,
    emoji: "🔥",
    label: "Hot",
  },
  warm: {
    minEvents: 1,
    emoji: "⚠️",
    label: "Warm",
  },
  stable: {
    minEvents: 0,
    emoji: "✓",
    label: "Stable",
  },
} as const;

/** Number of items to display per page in the audit log */
export const AUDIT_LOG_PAGE_SIZE = 25;

/** Maximum number of hotspot files to display */
export const HOTSPOTS_LIMIT = 10;

/** Maximum number of recent overrides to show in the panel */
export const RECENT_OVERRIDES_LIMIT = 5;

/**
 * Time range dropdown options with display labels.
 */
export const TIME_RANGE_OPTIONS: Array<{ value: TimeRange; label: string }> = [
  { value: "24h", label: "Last 24 Hours" },
  { value: "7d", label: "Last 7 Days" },
  { value: "30d", label: "Last 30 Days" },
];

/**
 * Risk level options with display labels and colors.
 */
export const RISK_LEVEL_OPTIONS: Array<{
  value: RiskLevel;
  label: string;
  color: string;
}> = [
  { value: "low", label: "Low", color: "bg-green-500" },
  { value: "medium", label: "Medium", color: "bg-yellow-500" },
  { value: "high", label: "High", color: "bg-orange-500" },
  { value: "critical", label: "Critical", color: "bg-red-500" },
];

/**
 * Action type options with display labels.
 */
export const ACTION_TYPE_OPTIONS: Array<{
  value: ActionType;
  label: string;
}> = [
  { value: "proceed", label: "Proceed" },
  { value: "block", label: "Block" },
  { value: "override", label: "Override" },
];

/** Re-export types for convenience */
export type { ActionType, RiskLevel, TimeRange };
