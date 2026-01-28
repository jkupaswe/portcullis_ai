# Subplan 01: Environment & Config Setup

## Objective

Set up environment variables and configuration for PostHog API access. Ensure secrets are server-only and properly loaded by TanStack Start's Nitro server.

## Prerequisites

- PostHog account with project created
- Personal API Key with `query:read` scope
- Project ID from PostHog settings

## Files to Create

| File | Purpose |
|------|---------|
| `.env.example` | Template for required environment variables |
| `src/lib/posthog/config.ts` | Configuration loader with validation |

## Files to Modify

| File | Change |
|------|--------|
| `.gitignore` | Ensure `.env` is ignored (likely already there) |

## Implementation Steps

### Step 1: Create Environment Template

Create `.env.example` as documentation for required variables:

```bash
# PostHog API Configuration
# Get your API key from: https://us.posthog.com/settings/project-api-keys
# Create a Personal API Key with "query:read" scope

POSTHOG_API_KEY=phc_your_personal_api_key_here
POSTHOG_PROJECT_ID=12345
POSTHOG_HOST=https://us.posthog.com
```

### Step 2: Create Configuration Module

Create `src/lib/posthog/config.ts`:

```typescript
/**
 * PostHog API configuration.
 *
 * These values are loaded from environment variables and are only
 * accessible in server-side code (server functions, API routes).
 *
 * IMPORTANT: Never import this file in client-side code.
 */

/**
 * Validates that required PostHog environment variables are set.
 * Throws an error with helpful message if any are missing.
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
 * PostHog API key with query:read scope.
 * Server-only - never exposed to client.
 */
export function getPostHogApiKey(): string {
  validateConfig();
  return process.env.POSTHOG_API_KEY!;
}

/**
 * PostHog project ID.
 * Server-only - never exposed to client.
 */
export function getPostHogProjectId(): string {
  validateConfig();
  return process.env.POSTHOG_PROJECT_ID!;
}

/**
 * PostHog API host URL.
 * Defaults to US cloud if not specified.
 */
export function getPostHogHost(): string {
  return process.env.POSTHOG_HOST || "https://us.posthog.com";
}

/**
 * Constructs the full PostHog Query API endpoint URL.
 */
export function getPostHogQueryUrl(): string {
  const host = getPostHogHost();
  const projectId = getPostHogProjectId();
  return `${host}/api/projects/${projectId}/query/`;
}
```

### Step 3: Verify .gitignore

Ensure `.env` is in `.gitignore`. Check that the following line exists:

```
.env
.env.local
.env.*.local
```

### Step 4: Create Local .env File

Create `.env` with your actual PostHog credentials (this file should NOT be committed):

```bash
POSTHOG_API_KEY=phc_your_actual_key
POSTHOG_PROJECT_ID=your_project_id
POSTHOG_HOST=https://us.posthog.com
```

## Agent Prompt

```
Create the PostHog configuration setup for the Portcullis dashboard:

1. Create `.env.example` in the project root with placeholder PostHog credentials
   (POSTHOG_API_KEY, POSTHOG_PROJECT_ID, POSTHOG_HOST)

2. Create `src/lib/posthog/config.ts` with:
   - A validateConfig() function that checks required env vars
   - getPostHogApiKey() - returns the API key, throws if missing
   - getPostHogProjectId() - returns project ID, throws if missing
   - getPostHogHost() - returns host URL with default to US cloud
   - getPostHogQueryUrl() - constructs the full query API endpoint

3. Verify .gitignore includes .env patterns

All functions should have TSDoc comments. The config module should have a
file-level comment warning that it's server-only code.
```

## Validation Steps

### 1. File Structure Check

```bash
# Verify files exist
ls -la .env.example
ls -la src/lib/posthog/config.ts
```

Expected: Both files exist.

### 2. Gitignore Verification

```bash
# Check that .env is ignored
git check-ignore .env
```

Expected: Returns `.env` (meaning it would be ignored).

### 3. TypeScript Compilation

```bash
# Verify no type errors
pnpm exec tsc --noEmit
```

Expected: No errors related to the new config file.

### 4. Config Validation Test

Create a temporary test file to verify config loading works:

```bash
# In a Node REPL or temporary script
node -e "
  process.env.POSTHOG_API_KEY = 'test';
  process.env.POSTHOG_PROJECT_ID = '12345';
  const config = await import('./src/lib/posthog/config.ts');
  console.log('URL:', config.getPostHogQueryUrl());
"
```

Expected: Outputs `URL: https://us.posthog.com/api/projects/12345/query/`

### 5. Missing Config Error Test

```bash
# Test validation error when env vars missing
node -e "
  delete process.env.POSTHOG_API_KEY;
  delete process.env.POSTHOG_PROJECT_ID;
  import('./src/lib/posthog/config.ts').then(c => c.getPostHogApiKey()).catch(e => console.log('Error:', e.message));
"
```

Expected: Error message listing missing variables.

## Commit Message

```
feat(posthog): add environment configuration for PostHog API

- Create .env.example with required PostHog variables
- Add src/lib/posthog/config.ts with validated config loaders
- Ensure .env is in .gitignore

This sets up the foundation for secure PostHog API access from
server functions. Config validation ensures clear error messages
if environment is misconfigured.
```

## Next Steps

After this subplan is validated and committed, proceed to [02-posthog-types-transform.md](02-posthog-types-transform.md) to define TypeScript types for PostHog responses and transformation functions.
