import { createFileRoute, redirect } from "@tanstack/react-router";
import { z } from "zod";

import { DashboardLayout } from "@/components/dashboard/dashboard-layout";
import { repoListQueryOptions } from "@/lib/queries/repo-queries";
import { repoNameSchema } from "@/lib/validation/repo-name";

const DEFAULT_TIME_RANGE = "7d";

/**
 * Zod schema for validating dashboard URL search parameters.
 * All params have defaults so the page works without any query string.
 */
const dashboardSearchSchema = z.object({
  /** Repository name filter */
  repo: repoNameSchema.optional().catch(undefined),
  /** Time range filter: 24h, 7d, or 30d */
  timeRange: z
    .enum(["24h", "7d", "30d"])
    .default(DEFAULT_TIME_RANGE)
    .catch(DEFAULT_TIME_RANGE),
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

export const Route = createFileRoute("/dashboard")({
  component: DashboardPage,
  validateSearch: dashboardSearchSchema,
  beforeLoad: async ({ search, context }) => {
    if (!search.repo) {
      throw redirect({ to: "/search" });
    }

    const repoList = await context.queryClient.ensureQueryData(
      repoListQueryOptions(),
    );

    if (!repoList.includes(search.repo)) {
      throw redirect({ to: "/search" });
    }
  },
});

/**
 * Main dashboard page component.
 * Renders the full dashboard layout with all widgets.
 */
function DashboardPage() {
  return <DashboardLayout />;
}
