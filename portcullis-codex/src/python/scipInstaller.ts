/**
 * SCIP Indexer Installer
 *
 * Manages scip-python and scip-typescript installations so that
 * the MCP server's semantic query tools have a complete SCIP index.
 *
 * Aligned with historepo-vscode/src/python/runtimeInstaller.ts
 * (ensureScipPython / ensureScipTypeScript / getEnhancedPathForScipIndexers).
 *
 * Installation strategy:
 *   1. Try npm install -g  (if global npm bin is writable)
 *   2. Fall back to npm install --prefix ~/.portcullis-npm
 */

import { execSync } from 'child_process';
import * as fs from 'fs';
import * as path from 'path';
import * as os from 'os';

// ── Constants ───────────────────────────────────────────────

const SCIP_PYTHON_PKG = '@sourcegraph/scip-python';
const SCIP_TYPESCRIPT_PKG = '@sourcegraph/scip-typescript';
const CHECK_TIMEOUT = 5000;
const INSTALL_TIMEOUT = 120_000; // 2 minutes

/** User-local npm prefix used when global npm is not writable. */
function getLocalNpmPrefix(): string {
  return path.join(os.homedir(), '.portcullis-npm');
}

// ── PATH helpers ────────────────────────────────────────────

/**
 * Build a PATH string that includes all locations where SCIP
 * indexers may be installed.  Prepends new directories to the
 * existing PATH.
 */
export function getEnhancedPath(): string {
  const existing = process.env.PATH || '';
  const sep = process.platform === 'win32' ? ';' : ':';
  const homeDir = os.homedir();

  const additional: string[] = [];

  // npm global bin
  try {
    const npmBin = execSync('npm bin -g', {
      stdio: 'pipe',
      encoding: 'utf-8',
      timeout: CHECK_TIMEOUT,
    }).trim();
    if (npmBin && fs.existsSync(npmBin)) {
      additional.push(npmBin);
    }
  } catch {
    // npm not available or timed out
  }

  // Potential user-local installation locations
  const candidates = [
    path.join(homeDir, '.portcullis-npm', 'lib', 'node_modules', '.bin'),
    path.join(homeDir, '.portcullis-npm', 'node_modules', '.bin'),
    path.join(homeDir, '.npm-global', 'bin'),
    path.join(homeDir, '.local', 'bin'),
  ];
  for (const p of candidates) {
    if (fs.existsSync(p)) {
      additional.push(p);
    }
  }

  if (additional.length === 0) {
    return existing;
  }
  return [...additional, existing].join(sep);
}

// ── Availability checks ─────────────────────────────────────

function isIndexerAvailable(binary: string): boolean {
  const enhanced = getEnhancedPath();
  try {
    execSync(`${binary} --version`, {
      stdio: 'pipe',
      timeout: CHECK_TIMEOUT,
      env: { ...process.env, PATH: enhanced },
    });
    return true;
  } catch {
    // --version failed; probe known file paths
  }

  const ext = process.platform === 'win32' ? '.cmd' : '';
  const homeDir = os.homedir();
  const possiblePaths = [
    path.join(homeDir, '.portcullis-npm', 'lib', 'node_modules', '.bin', `${binary}${ext}`),
    path.join(homeDir, '.portcullis-npm', 'node_modules', '.bin', `${binary}${ext}`),
    path.join(homeDir, '.npm-global', 'bin', `${binary}${ext}`),
    path.join(homeDir, '.local', 'bin', `${binary}${ext}`),
  ];

  // Also check npm global bin path
  try {
    const npmBin = execSync('npm bin -g', {
      stdio: 'pipe',
      encoding: 'utf-8',
      timeout: CHECK_TIMEOUT,
    }).trim();
    if (npmBin) {
      possiblePaths.unshift(path.join(npmBin, `${binary}${ext}`));
    }
  } catch {
    // ignore
  }

  return possiblePaths.some((p) => fs.existsSync(p));
}

export function isScipPythonAvailable(): boolean {
  return isIndexerAvailable('scip-python');
}

export function isScipTypeScriptAvailable(): boolean {
  return isIndexerAvailable('scip-typescript');
}

// ── Installation helpers ────────────────────────────────────

function isNpmAvailable(): boolean {
  try {
    execSync('npm --version', { stdio: 'pipe', timeout: CHECK_TIMEOUT });
    return true;
  } catch {
    return false;
  }
}

function canInstallGlobalNpm(): boolean {
  try {
    const globalRoot = execSync('npm root -g', {
      stdio: 'pipe',
      encoding: 'utf-8',
      timeout: CHECK_TIMEOUT,
    }).trim();
    if (!globalRoot) return false;
    // Check write access to the parent (npm needs to create dirs)
    const parent = path.dirname(globalRoot);
    fs.accessSync(parent, fs.constants.W_OK);
    return true;
  } catch {
    return false;
  }
}

interface InstallResult {
  installed: boolean;
  location: 'global' | 'prefix' | 'skipped';
  error?: string;
}

function installNpmPackage(pkg: string): InstallResult {
  if (!isNpmAvailable()) {
    return { installed: false, location: 'skipped', error: 'npm not available' };
  }

  // Try global install first
  if (canInstallGlobalNpm()) {
    try {
      execSync(`npm install -g ${pkg}`, {
        stdio: 'pipe',
        timeout: INSTALL_TIMEOUT,
      });
      return { installed: true, location: 'global' };
    } catch {
      // Fall through to prefix-based
    }
  }

  // Prefix-based install
  const prefix = getLocalNpmPrefix();
  try {
    fs.mkdirSync(prefix, { recursive: true });
    execSync(`npm install --prefix "${prefix}" ${pkg}`, {
      stdio: 'pipe',
      timeout: INSTALL_TIMEOUT,
      env: { ...process.env, npm_config_prefix: prefix },
    });
    return { installed: true, location: 'prefix' };
  } catch (err) {
    return {
      installed: false,
      location: 'skipped',
      error: err instanceof Error ? err.message : 'Unknown error',
    };
  }
}

// ── Public API ──────────────────────────────────────────────

export interface ScipStatus {
  scipPython: { available: boolean; installed: boolean; error?: string };
  scipTypeScript: { available: boolean; installed: boolean; error?: string };
}

/**
 * Ensure both SCIP indexers are available.
 * Installs them if missing.  Returns status for each.
 */
export function ensureScipIndexers(options?: { verbose?: boolean }): ScipStatus {
  const status: ScipStatus = {
    scipPython: { available: false, installed: false },
    scipTypeScript: { available: false, installed: false },
  };

  // ── scip-python ──────────────────────────────
  if (isScipPythonAvailable()) {
    status.scipPython.available = true;
    if (options?.verbose) {
      console.log('   scip-python: already available');
    }
  } else {
    if (options?.verbose) {
      console.log('   scip-python: not found, installing...');
    }
    const result = installNpmPackage(SCIP_PYTHON_PKG);
    status.scipPython.installed = result.installed;
    status.scipPython.available = result.installed && isScipPythonAvailable();
    if (!result.installed) {
      status.scipPython.error = result.error;
    }
    if (options?.verbose) {
      if (result.installed) {
        console.log(`   scip-python: installed (${result.location})`);
      } else {
        console.log(`   scip-python: install failed — ${result.error}`);
      }
    }
  }

  // ── scip-typescript ──────────────────────────
  if (isScipTypeScriptAvailable()) {
    status.scipTypeScript.available = true;
    if (options?.verbose) {
      console.log('   scip-typescript: already available');
    }
  } else {
    if (options?.verbose) {
      console.log('   scip-typescript: not found, installing...');
    }
    const result = installNpmPackage(SCIP_TYPESCRIPT_PKG);
    status.scipTypeScript.installed = result.installed;
    status.scipTypeScript.available = result.installed && isScipTypeScriptAvailable();
    if (!result.installed) {
      status.scipTypeScript.error = result.error;
    }
    if (options?.verbose) {
      if (result.installed) {
        console.log(`   scip-typescript: installed (${result.location})`);
      } else {
        console.log(`   scip-typescript: install failed — ${result.error}`);
      }
    }
  }

  return status;
}
