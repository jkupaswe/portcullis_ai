/**
 * Telemetry context builder
 *
 * Collects session, user, and repository information for telemetry.
 */

import { execSync } from 'child_process';
import * as crypto from 'crypto';
import * as path from 'path';
import { createRequire } from 'module';
import { TelemetryContext } from '../types/index.js';

const require = createRequire(import.meta.url);

/**
 * Generate a random session ID (8 characters).
 */
export function generateSessionId(): string {
  return crypto.randomUUID().substring(0, 8);
}

/**
 * Get machine ID using node-machine-id.
 * Falls back to a random ID if unavailable.
 */
export async function getMachineId(): Promise<string> {
  try {
    const { machineIdSync } = await import('node-machine-id');
    return machineIdSync();
  } catch {
    // Fallback to random ID
    return `anon-${crypto.randomUUID().substring(0, 12)}`;
  }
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
    return result.trim() || undefined;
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
 */
export async function buildTelemetryContext(
  workspaceRoot: string
): Promise<TelemetryContext> {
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
    ideType: 'codex-cli',
    extensionVersion: getPackageVersion(),
  };
}
