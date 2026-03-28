/**
 * Architecture dashboard query options using TanStack Query.
 *
 * These query options wrap mock data for the architecture analysis dashboard.
 * Each query returns mock data that will be swapped to server functions later.
 */

import { queryOptions } from "@tanstack/react-query";
import {
	MOCK_ARCHITECTURE_REPORTS,
	MOCK_REPO_NAMES,
} from "@/lib/mock-data/architecture-reports";
import type { ArchitectureReport } from "@/types/architecture";

/** Cache duration for query results in milliseconds (1 minute) */
const QUERY_STALE_TIME_MS = 60 * 1000;

/**
 * Query options for fetching the full architecture analysis report.
 * Currently returns mock data; will be swapped to a server function later.
 *
 * @param repoName - The repository name to fetch the report for
 * @returns TanStack Query options object
 */
export function architectureReportQueryOptions(repoName: string) {
	return queryOptions({
		queryKey: ["architectureReport", repoName] as const,
		queryFn: async (): Promise<ArchitectureReport> => {
			const report = MOCK_ARCHITECTURE_REPORTS[repoName];
			if (!report) {
				throw new Error(`No architecture report found for repo: ${repoName}`);
			}
			return report;
		},
		staleTime: QUERY_STALE_TIME_MS,
	});
}

/**
 * Query options for fetching the list of repos with architecture reports.
 * Currently returns mock data; will be swapped to a server function later.
 *
 * @returns TanStack Query options object
 */
export function architectureRepoListQueryOptions() {
	return queryOptions({
		queryKey: ["architectureRepoList"] as const,
		queryFn: async (): Promise<string[]> => {
			return MOCK_REPO_NAMES;
		},
		staleTime: QUERY_STALE_TIME_MS,
	});
}
