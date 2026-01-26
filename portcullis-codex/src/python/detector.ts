/**
 * Python environment detection
 * Aligned with historepo-vscode/src/python/runtimeInstaller.ts
 */

import { execSync } from 'child_process';
import {
  PythonInfo,
  MIN_PYTHON_VERSION,
  PYTHON_CANDIDATES,
} from '../types/index.js';

/**
 * Find a suitable Python installation that meets version requirements.
 * Searches system Python candidates in priority order.
 */
export async function findSuitablePython(): Promise<PythonInfo | undefined> {
  for (const candidate of PYTHON_CANDIDATES) {
    const pythonInfo = checkPythonVersion(candidate);
    if (pythonInfo && meetsVersionRequirement(pythonInfo.version)) {
      return pythonInfo;
    }
  }
  return undefined;
}

/**
 * Check if a Python binary exists and get its version.
 */
export function checkPythonVersion(pythonCmd: string): PythonInfo | undefined {
  try {
    // Handle 'py -3' on Windows which has a space
    const cmd = pythonCmd.includes(' ')
      ? pythonCmd
      : `"${pythonCmd}"`;

    const result = execSync(
      `${cmd} -c "import sys; print(sys.executable); print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"`,
      {
        timeout: 10000,
        stdio: 'pipe',
        encoding: 'utf-8',
      }
    );

    const lines = result.trim().split('\n');
    if (lines.length >= 2) {
      const execPath = lines[0].trim();
      const versionStr = lines[1].trim();
      const versionParts = versionStr.split('.').map(Number);

      if (versionParts.length >= 3 && !versionParts.some(isNaN)) {
        return {
          path: execPath,
          version: [versionParts[0], versionParts[1], versionParts[2]],
          isSystem: true,
        };
      }
    }
  } catch {
    // Python not found or error running it
  }
  return undefined;
}

/**
 * Check if Python version meets minimum requirements (3.10+).
 */
export function meetsVersionRequirement(
  version: [number, number, number]
): boolean {
  if (version[0] > MIN_PYTHON_VERSION[0]) {
    return true;
  }
  if (
    version[0] === MIN_PYTHON_VERSION[0] &&
    version[1] >= MIN_PYTHON_VERSION[1]
  ) {
    return true;
  }
  return false;
}

/**
 * Format Python version as string.
 */
export function formatVersion(version: [number, number, number]): string {
  return version.join('.');
}
