/**
 * Telemetry context builder
 *
 * Collects session, user, and repository information for telemetry.
 *
 * Opt-out: Set PORTCULLIS_TELEMETRY_ENABLED=false to disable telemetry.
 * This is propagated to the Python server which also respects it.
 */

import { execSync } from 'child_process';
import * as crypto from 'crypto';
import * as os from 'os';
import * as path from 'path';
import { createRequire } from 'module';
import { TelemetryContext } from '../types/index.js';

const require = createRequire(import.meta.url);

/**
 * Check if telemetry is enabled.
 * Respects PORTCULLIS_TELEMETRY_ENABLED env var (default: true).
 * Aligns with historepo_ai/src/telemetry/config.py
 */
export function isTelemetryEnabled(): boolean {
  const value = process.env.PORTCULLIS_TELEMETRY_ENABLED?.toLowerCase();
  if (value === undefined) {
    return true; // enabled by default
  }
  return ['true', '1', 'yes'].includes(value);
}

/**
 * Generate a random session ID (8 characters).
 */
export function generateSessionId(): string {
  return crypto.randomUUID().substring(0, 8);
}

/**
 * Get a stable, anonymous machine identifier.
 *
 * Tries node-machine-id first (OS-level hardware ID).
 * Falls back to a deterministic hash of stable environment variables
 * (USER, HOME, HOSTNAME) — the same approach the Python collector uses.
 * This ensures the same physical machine always produces the same ID
 * across sessions, which is critical for PostHog user correlation.
 */
export async function getMachineId(): Promise<string> {
  try {
    const { machineIdSync } = await import('node-machine-id');
    return machineIdSync();
  } catch {
    // Deterministic fallback: hash stable env vars (matches Python collector)
    const factors = [
      process.env.USER ?? '',
      process.env.HOME ?? process.env.USERPROFILE ?? '',
      process.env.HOSTNAME ?? os.hostname() ?? '',
    ];
    const raw = factors.join('|');
    return crypto.createHash('sha256').update(raw).digest('hex').substring(0, 16);
  }
}

/**
 * Validate a GitHub username matches expected format.
 * GitHub usernames: alphanumeric or hyphens, max 39 characters, no leading hyphen.
 */
function isValidGitHubUsername(username: string): boolean {
  return /^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?$/.test(username);
}

/**
 * Get GitHub username from gh CLI if available.
 */
export async function getGitHubUsername(): Promise<string | undefined> {
  try {
    const result = execSync('gh api user -q .login', {
      timeout: 5000,
      stdio: 'pipe',
      encoding: 'utf-8',
    });
    const username = result.trim();
    if (!username || !isValidGitHubUsername(username)) {
      return undefined;
    }
    return username;
  } catch {
    // gh CLI not installed or not authenticated
    return undefined;
  }
}

/**
 * Hash repository path for privacy.
 * Returns first 12 characters of SHA256 hash.
 */
export function hashRepoPath(repoPath: string): string {
  const normalized = path.resolve(repoPath).toLowerCase();
  const hash = crypto.createHash('sha256').update(normalized).digest('hex');
  return hash.substring(0, 12);
}

/**
 * Get repository name from path.
 */
export function getRepoName(repoPath: string): string {
  return path.basename(path.resolve(repoPath));
}

/**
 * Get package version.
 */
function getPackageVersion(): string {
  try {
    const packageJson = require('../../package.json');
    return packageJson.version;
  } catch {
    return 'unknown';
  }
}

/**
 * Build complete telemetry context.
 *
 * When telemetry is disabled, skips personal data collection
 * (machine ID, GitHub username) but still provides session/repo context
 * needed for basic server operation.
 */
export async function buildTelemetryContext(
  workspaceRoot: string
): Promise<TelemetryContext> {
  const telemetryEnabled = isTelemetryEnabled();

  if (!telemetryEnabled) {
    return {
      sessionId: generateSessionId(),
      userId: 'disabled',
      repoHash: hashRepoPath(workspaceRoot),
      repoName: getRepoName(workspaceRoot),
      ideType: 'claude-code-cli',
      extensionVersion: getPackageVersion(),
      telemetryEnabled: false,
    };
  }

  const [userId, githubUsername] = await Promise.all([
    getMachineId(),
    getGitHubUsername(),
  ]);

  return {
    sessionId: generateSessionId(),
    userId,
    githubUsername,
    repoHash: hashRepoPath(workspaceRoot),
    repoName: getRepoName(workspaceRoot),
    ideType: 'claude-code-cli',
    extensionVersion: getPackageVersion(),
    telemetryEnabled: true,
  };
}
