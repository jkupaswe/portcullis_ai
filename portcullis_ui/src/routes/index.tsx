import { createFileRoute } from "@tanstack/react-router";
import { z } from "zod";

import { DashboardLayout } from "@/components/dashboard/dashboard-layout";

/**
 * Zod schema for validating dashboard URL search parameters.
 * All params have defaults so the page works without any query string.
 */
const dashboardSearchSchema = z.object({
  /** Time range filter: 24h, 7d, or 30d */
  timeRange: z.enum(["24h", "7d", "30d"]).default("7d").catch("7d"),
  /** Risk levels to filter by (empty array = show all) */
  riskLevels: z
    .array(z.enum(["low", "medium", "high", "critical"]))
    .default([])
    .catch([]),
  /** Action types to filter by (empty array = show all) */
  actionTypes: z
    .array(z.enum(["proceed", "block", "override"]))
    .default([])
    .catch([]),
  /** File path substring filter */
  fileFilter: z.string().optional().catch(undefined),
  /** Current page number (1-indexed) */
  page: z.number().int().positive().default(1).catch(1),
});

/** Inferred type from the search schema */
export type DashboardSearch = z.infer<typeof dashboardSearchSchema>;

export const Route = createFileRoute("/")({
  component: DashboardPage,
  validateSearch: dashboardSearchSchema,
});

/**
 * Main dashboard page component.
 * Renders the full dashboard layout with all widgets.
 */
function DashboardPage() {
  return <DashboardLayout />;
}
