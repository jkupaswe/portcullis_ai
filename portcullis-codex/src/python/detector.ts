/**
 * Python environment detection
 *
 * Aligned with historepo-vscode/src/python/runtimeInstaller.ts
 *
 * Resolution order:
 *   1. System Python 3.10+ (searched via PYTHON_CANDIDATES)
 *   2. Bundled Python runtime (python/runtime/bin/python3)
 *   3. Download Python runtime from python-build-standalone (on-demand)
 */

import { execSync, execFileSync } from 'child_process';
import * as fs from 'fs';
import * as crypto from 'crypto';
import * as path from 'path';
import * as os from 'os';
import * as https from 'https';
import { fileURLToPath } from 'url';
import {
  PythonInfo,
  MIN_PYTHON_VERSION,
  PYTHON_CANDIDATES,
  PLATFORM_URLS,
  PLATFORM_SHA256,
  BUNDLED_PYTHON_VERSION,
} from '../types/index.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

/**
 * Get the package root directory.
 * At runtime (from dist/python/detector.js), package root is ../../
 */
function getPackageRoot(): string {
  return path.resolve(__dirname, '..', '..');
}

/**
 * Get the package-bundled runtime directory (<packageRoot>/python/runtime/).
 */
function getPackageRuntimeDir(): string {
  return path.join(getPackageRoot(), 'python', 'runtime');
}

/**
 * Get the user-writable runtime directory (~/.portcullis/runtime/).
 * Used as fallback when the package root is not writable (e.g. global npm install).
 */
function getUserRuntimeDir(): string {
  return path.join(os.homedir(), '.portcullis', 'runtime');
}

/**
 * Get the path where the bundled Python runtime lives.
 * Checks package-bundled location first, then user-writable fallback.
 */
export function getBundledRuntimeDir(): string {
  const packageDir = getPackageRuntimeDir();
  if (fs.existsSync(path.join(packageDir, '.python-installed'))) {
    return packageDir;
  }

  const userDir = getUserRuntimeDir();
  if (fs.existsSync(path.join(userDir, '.python-installed'))) {
    return userDir;
  }

  // Default to package dir (will be overridden by getWritableRuntimeDir for downloads)
  return packageDir;
}

/**
 * Get a writable directory for downloading the Python runtime.
 * Tries package root first, falls back to ~/.portcullis/runtime/.
 */
function getWritableRuntimeDir(): string {
  const packageDir = getPackageRuntimeDir();
  const parentDir = path.dirname(packageDir);

  try {
    // Test if package python/ dir is writable
    fs.mkdirSync(parentDir, { recursive: true });
    fs.accessSync(parentDir, fs.constants.W_OK);
    return packageDir;
  } catch {
    // Fall back to user-writable location
    const userDir = getUserRuntimeDir();
    fs.mkdirSync(path.dirname(userDir), { recursive: true });
    return userDir;
  }
}

/**
 * Get the path to the bundled Python binary.
 */
export function getBundledPythonPath(): string {
  const runtimeDir = getBundledRuntimeDir();
  const isWindows = process.platform === 'win32';
  const binDir = isWindows ? 'Scripts' : 'bin';
  const pythonBin = isWindows ? 'python.exe' : 'python3';
  return path.join(runtimeDir, binDir, pythonBin);
}

/**
 * Check if a valid bundled Python installation exists.
 */
export function isBundledPythonAvailable(): boolean {
  const pythonPath = getBundledPythonPath();

  if (!fs.existsSync(pythonPath)) {
    return false;
  }

  try {
    const stat = fs.statSync(pythonPath);
    // Python binary should be at least 1MB
    if (stat.size < 1_000_000) {
      return false;
    }

    // Verify it runs
    const result = execFileSync(pythonPath, ['--version'], {
      timeout: 5000,
      stdio: 'pipe',
      encoding: 'utf-8',
    });
    return result.trim().startsWith('Python 3.');
  } catch {
    return false;
  }
}

/**
 * Get PythonInfo for the bundled runtime.
 */
function getBundledPythonInfo(): PythonInfo | undefined {
  const pythonPath = getBundledPythonPath();

  if (!isBundledPythonAvailable()) {
    return undefined;
  }

  const info = checkPythonVersion(pythonPath);
  if (info) {
    // Mark as non-system (bundled)
    return { ...info, isSystem: false };
  }
  return undefined;
}

/**
 * Download and install a bundled Python runtime.
 * Uses python-build-standalone, same as the VSCode extension.
 */
export async function downloadBundledPython(): Promise<PythonInfo | undefined> {
  const platform = `${process.platform}-${process.arch}`;
  const url = PLATFORM_URLS[platform];

  if (!url) {
    console.error(
      `No pre-built Python available for ${platform}. Please install Python 3.10+ manually.`
    );
    return undefined;
  }

  const runtimeDir = getWritableRuntimeDir();
  const pythonBaseDir = path.dirname(runtimeDir);
  const tempFile = path.join(pythonBaseDir, 'python.tar.gz');

  console.error(`[portcullis] Downloading Python ${BUNDLED_PYTHON_VERSION} for ${platform}...`);

  // Create directories
  fs.mkdirSync(pythonBaseDir, { recursive: true });

  // Clean previous runtime
  if (fs.existsSync(runtimeDir)) {
    fs.rmSync(runtimeDir, { recursive: true });
  }

  try {
    // Download
    await downloadFile(url, tempFile);

    // Verify checksum if available
    const expectedHash = PLATFORM_SHA256[platform];
    if (expectedHash) {
      const fileBuffer = fs.readFileSync(tempFile);
      const actualHash = crypto.createHash('sha256').update(fileBuffer).digest('hex');
      if (actualHash !== expectedHash) {
        throw new Error(
          `Checksum mismatch for Python tarball: expected ${expectedHash}, got ${actualHash}`
        );
      }
      console.error('[portcullis] Checksum verified.');
    }

    // Extract
    console.error('[portcullis] Extracting Python runtime...');
    execFileSync('tar', ['xzf', tempFile, '-C', pythonBaseDir], {
      stdio: 'pipe',
      timeout: 120000,
    });

    // python-build-standalone extracts to 'python/' — rename to 'runtime/'
    const extractedPython = path.join(pythonBaseDir, 'python');
    if (fs.existsSync(extractedPython)) {
      fs.renameSync(extractedPython, runtimeDir);
    }

    // Clean up temp file
    if (fs.existsSync(tempFile)) {
      fs.unlinkSync(tempFile);
    }

    // Write lock file
    fs.writeFileSync(
      path.join(runtimeDir, '.python-installed'),
      new Date().toISOString()
    );

    // Verify
    const info = getBundledPythonInfo();
    if (info) {
      console.error(
        `[portcullis] Python ${formatVersion(info.version)} installed at ${info.path}`
      );
    }
    return info;
  } catch (error) {
    // Clean up on failure
    if (fs.existsSync(tempFile)) {
      fs.unlinkSync(tempFile);
    }
    if (fs.existsSync(runtimeDir)) {
      fs.rmSync(runtimeDir, { recursive: true });
    }

    console.error(
      `[portcullis] Failed to download Python: ${
        error instanceof Error ? error.message : 'Unknown error'
      }`
    );
    return undefined;
  }
}

/**
 * Safely remove a file, ignoring errors (for cleanup paths).
 */
function safeUnlink(filePath: string): void {
  try {
    if (fs.existsSync(filePath)) {
      fs.unlinkSync(filePath);
    }
  } catch {
    // Best-effort cleanup; ignore errors
  }
}

/**
 * Download a file with redirect support.
 * Limits redirect depth to prevent infinite loops.
 */
function downloadFile(url: string, destPath: string): Promise<void> {
  const MAX_REDIRECTS = 10;

  return new Promise((resolve, reject) => {
    const request = (downloadUrl: string, redirectCount: number) => {
      if (redirectCount > MAX_REDIRECTS) {
        reject(new Error(`Too many redirects (>${MAX_REDIRECTS})`));
        return;
      }

      https
        .get(downloadUrl, (response) => {
          // Handle redirects
          if (response.statusCode === 302 || response.statusCode === 301) {
            const redirectUrl = response.headers.location;
            if (redirectUrl) {
              request(redirectUrl, redirectCount + 1);
              return;
            }
          }

          if (response.statusCode !== 200) {
            reject(new Error(`Download failed: HTTP ${response.statusCode}`));
            return;
          }

          const totalSize = parseInt(
            response.headers['content-length'] || '0',
            10
          );
          let downloaded = 0;

          response.on('data', (chunk: Buffer) => {
            downloaded += chunk.length;
            if (totalSize > 0) {
              const percent = Math.round((downloaded / totalSize) * 100);
              process.stderr.write(
                `\r[portcullis] Downloading... ${percent}%`
              );
            }
          });

          const file = fs.createWriteStream(destPath);
          response.pipe(file);
          file.on('finish', () => {
            file.close();
            process.stderr.write('\n');
            resolve();
          });
          file.on('error', (err) => {
            safeUnlink(destPath);
            reject(err);
          });
        })
        .on('error', (err) => {
          safeUnlink(destPath);
          reject(err);
        });
    };

    request(url, 0);
  });
}

/**
 * Get the path to the portcullis venv Python binary (if it exists).
 * The venv is created by `portcullis install` for PEP 668 systems.
 */
function getVenvPythonPath(): string {
  const isWindows = process.platform === 'win32';
  const venvDir = path.join(os.homedir(), '.portcullis', 'venv');
  return isWindows
    ? path.join(venvDir, 'Scripts', 'python.exe')
    : path.join(venvDir, 'bin', 'python3');
}

/**
 * Find a suitable Python installation that meets version requirements.
 *
 * Resolution order:
 *   0. Portcullis venv (created by `portcullis install` for PEP 668 systems)
 *   1. System Python 3.10+ (PYTHON_CANDIDATES)
 *   2. Bundled Python runtime (pre-installed in python/runtime/)
 *   3. Download Python runtime on-demand from python-build-standalone
 */
export async function findSuitablePython(): Promise<PythonInfo | undefined> {
  // 0. Try portcullis venv first — deps are installed here on PEP 668 systems
  const venvPython = getVenvPythonPath();
  if (fs.existsSync(venvPython)) {
    const info = checkPythonVersion(venvPython);
    if (info && meetsVersionRequirement(info.version)) {
      return { ...info, isSystem: false };
    }
  }

  // 1. Try system Python first
  for (const candidate of PYTHON_CANDIDATES) {
    const pythonInfo = checkPythonVersion(candidate);
    if (pythonInfo && meetsVersionRequirement(pythonInfo.version)) {
      return pythonInfo;
    }
  }

  // 2. Try bundled Python runtime
  const bundled = getBundledPythonInfo();
  if (bundled) {
    return bundled;
  }

  // 3. Download bundled Python runtime on-demand
  const downloaded = await downloadBundledPython();
  if (downloaded) {
    return downloaded;
  }

  return undefined;
}

/**
 * Find system Python only (no bundled fallback).
 * Used by doctor to report system vs bundled status.
 */
export function findSystemPython(): PythonInfo | undefined {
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
    // Use execFileSync with args array to avoid shell escaping issues.
    // Handle 'py -3' on Windows which contains a space (requires shell).
    const pythonScript =
      "import sys; print(sys.executable); print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')";

    let result: string;
    if (pythonCmd.includes(' ')) {
      // 'py -3' style: must use shell
      result = execSync(`${pythonCmd} -c "${pythonScript}"`, {
        timeout: 10000,
        stdio: 'pipe',
        encoding: 'utf-8',
      });
    } else {
      result = execFileSync(pythonCmd, ['-c', pythonScript], {
        timeout: 10000,
        stdio: 'pipe',
        encoding: 'utf-8',
      });
    }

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
