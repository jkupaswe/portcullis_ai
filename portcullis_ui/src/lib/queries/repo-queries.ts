/**
 * Repo list query options using TanStack Query.
 */

import { queryOptions } from "@tanstack/react-query";

import { getRepoList } from "@/lib/posthog/events.functions";

/** Cache duration for repo list results in milliseconds (5 minutes). */
const REPO_LIST_STALE_TIME_MS = 5 * 60 * 1000;

/**
 * @description Query options for fetching the list of repositories from PostHog.
 * @returns TanStack Query options object for repo list
 */
export function repoListQueryOptions() {
	return queryOptions({
		queryKey: ["repoList"] as const,
		queryFn: async (): Promise<string[]> => {
			return getRepoList();
		},
		staleTime: REPO_LIST_STALE_TIME_MS,
	});
}
