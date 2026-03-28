import { createFileRoute } from "@tanstack/react-router";
import { z } from "zod";

import { ArchitectureDashboardLayout } from "@/components/architecture/architecture-dashboard-layout";

/**
 * Zod schema for validating architecture dashboard URL search parameters.
 */
const architectureSearchSchema = z.object({
	/** Repository name to display report for */
	repo: z.string().optional(),
	/** Selected rule ID to filter violations by */
	selectedRule: z.string().optional().catch(undefined),
	/** File path substring filter */
	fileFilter: z.string().optional().catch(undefined),
});

/** Inferred type from the search schema */
export type ArchitectureSearch = z.infer<typeof architectureSearchSchema>;

export const Route = createFileRoute("/architecture")({
	component: ArchitectureDashboardPage,
	validateSearch: architectureSearchSchema,
});

/**
 * Architecture dashboard page component.
 * Renders the layout which will contain all dashboard widgets.
 */
function ArchitectureDashboardPage() {
	return <ArchitectureDashboardLayout />;
}
