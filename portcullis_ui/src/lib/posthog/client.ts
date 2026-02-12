/**
 * PostHog API client for making authenticated requests.
 *
 * This module provides a thin wrapper around fetch for calling
 * PostHog's Query API. It handles authentication and error handling.
 *
 * IMPORTANT: This is server-only code. Never import in client components.
 */

import { getPostHogApiKey, getPostHogQueryUrl } from "./config";
import { getMockPostHogResponse } from "./mock-responses";
import type { PostHogQueryRequest, PostHogQueryResponse } from "./types";

/**
 * Error thrown when PostHog API returns an error response.
 */
export class PostHogApiError extends Error {
	constructor(
		message: string,
		public readonly statusCode: number,
		public readonly response?: unknown,
	) {
		super(message);
		this.name = "PostHogApiError";
	}
}

/**
 * Executes a HogQL query against the PostHog Query API.
 *
 * @param query - The HogQL query string to execute
 * @param name - Optional name for the query (helps with debugging in PostHog)
 * @returns The query response with results
 * @throws PostHogApiError if the API returns an error
 */
export async function executePostHogQuery<T extends unknown[] = unknown[]>(
	query: string,
	name?: string,
): Promise<PostHogQueryResponse<T>> {
	if (process.env.POSTHOG_MOCK === "true" || process.env.POSTHOG_MOCK === "1") {
		return getMockPostHogResponse<T>(name, query);
	}

	const url = getPostHogQueryUrl();
	const apiKey = getPostHogApiKey();

	const requestBody: PostHogQueryRequest = {
		query: {
			kind: "HogQLQuery",
			query: query.trim(),
		},
		...(name && { name }),
	};

	const response = await fetch(url, {
		method: "POST",
		headers: {
			"Content-Type": "application/json",
			Authorization: `Bearer ${apiKey}`,
		},
		body: JSON.stringify(requestBody),
	});

	if (!response.ok) {
		const errorBody = await response.text().catch(() => "Unknown error");
		throw new PostHogApiError(
			`PostHog API error: ${response.status} ${response.statusText}`,
			response.status,
			errorBody,
		);
	}

	const data = await response.json();
	return data as PostHogQueryResponse<T>;
}
