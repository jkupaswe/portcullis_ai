/**
 * Telemetry configuration for Portcullis.
 *
 * PostHog API keys are client-safe by design (write-only).
 * They can only send events, not read data or access the dashboard.
 */

// PostHog project key - safe to embed (write-only token)
// Development and production use the same key for now
// TODO: Replace with actual PostHog project key before production release
export const POSTHOG_API_KEY = 'phc_your_project_key_here';

// PostHog host - use cloud by default
export const POSTHOG_HOST = 'https://us.i.posthog.com';

// Check if we're in development mode
export const IS_DEVELOPMENT = process.env.NODE_ENV === 'development';

// Telemetry flush settings
export const FLUSH_AT = 20; // Flush after 20 events
export const FLUSH_INTERVAL = 10000; // Flush every 10 seconds
