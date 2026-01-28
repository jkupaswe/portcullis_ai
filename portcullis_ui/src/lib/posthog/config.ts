/**
 * PostHog API configuration.
 *
 * These values are loaded from environment variables and are only
 * accessible in server-side code (server functions, API routes).
 *
 * @warning IMPORTANT: Never import this file in client-side code.
 * @module
 */

/**
 * Validates that required PostHog environment variables are set.
 * Throws an error with helpful message if any are missing.
 *
 * @throws {Error} If required environment variables are missing
 */
function validateConfig(): void {
  const missing: string[] = [];

  if (!process.env.POSTHOG_API_KEY) {
    missing.push("POSTHOG_API_KEY");
  }
  if (!process.env.POSTHOG_PROJECT_ID) {
    missing.push("POSTHOG_PROJECT_ID");
  }

  if (missing.length > 0) {
    throw new Error(
      `Missing required PostHog environment variables: ${missing.join(", ")}. ` +
        `See .env.example for required configuration.`
    );
  }
}

/**
 * Returns the PostHog API key with query:read scope.
 * Server-only - never exposed to client.
 *
 * @returns The PostHog API key
 * @throws {Error} If POSTHOG_API_KEY is not set
 */
export function getPostHogApiKey(): string {
  validateConfig();
  return process.env.POSTHOG_API_KEY!;
}

/**
 * Returns the PostHog project ID.
 * Server-only - never exposed to client.
 *
 * @returns The PostHog project ID
 * @throws {Error} If POSTHOG_PROJECT_ID is not set
 */
export function getPostHogProjectId(): string {
  validateConfig();
  return process.env.POSTHOG_PROJECT_ID!;
}

/**
 * Returns the PostHog API host URL.
 * Defaults to US cloud (https://us.posthog.com) if not specified.
 *
 * @returns The PostHog host URL
 */
export function getPostHogHost(): string {
  return process.env.POSTHOG_HOST || "https://us.posthog.com";
}

/**
 * Constructs the full PostHog Query API endpoint URL.
 *
 * @returns The complete URL for the PostHog Query API
 * @throws {Error} If required environment variables are not set
 */
export function getPostHogQueryUrl(): string {
  const host = getPostHogHost();
  const projectId = getPostHogProjectId();
  return `${host}/api/projects/${projectId}/query/`;
}
