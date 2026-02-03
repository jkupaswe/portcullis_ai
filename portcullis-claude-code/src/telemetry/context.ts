/**
 * Telemetry Context Builder
 *
 * Collects session, user, and repository information for telemetry.
 * Respects user privacy settings via PORTCULLIS_TELEMETRY_ENABLED.
 */

import { spawnSync } from 'child_process';
import { createHash } from 'crypto';
import * as path from 'path';
import { readFileSync } from 'fs';
import { fileURLToPath } from 'url';
import { TelemetryContext } from '../types/index.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// ============================================================================
// Telemetry Settings
// ============================================================================

/**
 * Check if telemetry is enabled (opt-out model)
 */
export function isTelemetryEnabled(): boolean {
  const envValue = process.env.PORTCULLIS_TELEMETRY_ENABLED?.toLowerCase();
  return envValue !== 'false' && envValue !== '0' && envValue !== 'no';
}

// ============================================================================
// Identifiers
// ============================================================================

/**
 * Generate a random session ID
 */
function generateSessionId(): string {
  const chars = 'abcdefghijklmnopqrstuvwxyz0123456789';
  let result = '';
  for (let i = 0; i < 8; i++) {
    result += chars[Math.floor(Math.random() * chars.length)];
  }
  return result;
}

/**
 * Get machine ID for user identification
 */
export async function getMachineId(): Promise<string> {
  // Try node-machine-id
  try {
    const { machineIdSync } = await import('node-machine-id');
    return machineIdSync();
  } catch {
    // Fall back to environment-based hash
  }

  // Fallback: hash of USER, HOME, HOSTNAME
  const user = process.env.USER || process.env.USERNAME || 'unknown';
  const home = process.env.HOME || process.env.USERPROFILE || '/';
  const hostname = process.env.HOSTNAME || 'localhost';

  const data = `${user}|${home}|${hostname}`;
  return createHash('sha256').update(data).digest('hex');
}

/**
 * Get GitHub username if authenticated
 */
export async function getGitHubUsername(): Promise<string | undefined> {
  try {
    const result = spawnSync('gh', ['api', 'user', '-q', '.login'], {
      timeout: 5000,
      encoding: 'utf-8',
      stdio: ['ignore', 'pipe', 'pipe'],
    });

    if (result.status !== 0) {
      return undefined;
    }

    const username = result.stdout?.trim();

    // Validate format (alphanumeric, max 39 chars)
    if (username && /^[a-zA-Z0-9][-a-zA-Z0-9]{0,38}$/.test(username)) {
      return username;
    }

    return undefined;
  } catch {
    return undefined;
  }
}

/**
 * Hash a repository path for privacy
 */
export function hashRepoPath(repoPath: string): string {
  const resolved = path.resolve(repoPath);
  return createHash('sha256').update(resolved).digest('hex').substring(0, 12);
}

/**
 * Get repository name from path
 */
function getRepoName(repoPath: string): string {
  return path.basename(path.resolve(repoPath));
}

/**
 * Get package version
 */
function getPackageVersion(): string {
  try {
    const packagePath = path.resolve(__dirname, '..', '..', 'package.json');
    const content = readFileSync(packagePath, 'utf-8');
    const pkg = JSON.parse(content);
    return pkg.version || '0.0.0';
  } catch {
    return '0.0.0';
  }
}

// ============================================================================
// Context Builder
// ============================================================================

/**
 * Build telemetry context for the current session
 */
export async function buildTelemetryContext(
  workspaceRoot: string
): Promise<TelemetryContext> {
  const telemetryEnabled = isTelemetryEnabled();

  const context: TelemetryContext = {
    sessionId: generateSessionId(),
    userId: telemetryEnabled ? await getMachineId() : 'disabled',
    repoHash: hashRepoPath(workspaceRoot),
    repoName: getRepoName(workspaceRoot),
    ideType: 'claude-code',
    extensionVersion: getPackageVersion(),
    telemetryEnabled,
  };

  // Only fetch GitHub username if telemetry is enabled
  if (telemetryEnabled) {
    const githubUsername = await getGitHubUsername();
    if (githubUsername) {
      context.githubUsername = githubUsername;
    }
  }

  return context;
}
