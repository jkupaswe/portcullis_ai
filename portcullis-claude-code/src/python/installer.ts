/**
 * Python dependencies installer
 */

import { execFileSync } from 'child_process';
import * as fs from 'fs';
import * as path from 'path';
import { fileURLToPath } from 'url';
import { findSuitablePython, formatVersion, getBundledRuntimeDir } from './detector.js';
import { REQUIRED_PYTHON_MODULES } from '../types/index.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

interface InstallOptions {
  force?: boolean;
  verbose?: boolean;
}

/**
 * Get the path to the bundled historepo_ai Python package.
 */
export function getHistorepoPath(): string {
  // Look for historepo_ai relative to this package
  const packageRoot = path.resolve(__dirname, '..', '..');

  // First check if it's in python/ subdirectory (bundled)
  const bundledPath = path.join(packageRoot, 'python', 'historepo_ai');
  if (fs.existsSync(bundledPath)) {
    return bundledPath;
  }

  // Fall back to sibling directory (development)
  const siblingPath = path.resolve(packageRoot, '..', 'historepo_ai');
  if (fs.existsSync(siblingPath)) {
    return siblingPath;
  }

  throw new Error(
    'Could not find historepo_ai package. Please ensure it is installed.'
  );
}

/**
 * Get the path to requirements.txt
 */
export function getRequirementsPath(): string {
  const historepoPath = getHistorepoPath();
  const requirementsPath = path.join(historepoPath, 'requirements.txt');

  if (!fs.existsSync(requirementsPath)) {
    throw new Error(`requirements.txt not found at ${requirementsPath}`);
  }

  return requirementsPath;
}

/**
 * Check if Python dependencies are installed.
 */
export async function areDependenciesInstalled(
  pythonPath: string
): Promise<boolean> {
  try {
    const checkCmd = REQUIRED_PYTHON_MODULES.map(
      (m) => `import ${m}`
    ).join('; ');

    execFileSync(pythonPath, ['-c', checkCmd], {
      timeout: 10000,
      stdio: 'pipe',
    });
    return true;
  } catch {
    return false;
  }
}

/**
 * Install Python dependencies from requirements.txt.
 */
export async function installDependencies(
  pythonPath: string,
  options: InstallOptions = {}
): Promise<void> {
  const requirementsPath = getRequirementsPath();
  const historepoPath = getHistorepoPath();

  if (options.verbose) {
    console.log(`Installing dependencies from ${requirementsPath}`);
  }

  // Use --user flag for system Python to avoid permission issues.
  // Bundled Python installs into its own prefix — no --user needed.
  const isBundled = pythonPath.includes(getBundledRuntimeDir());
  const pipArgs = isBundled ? ['--no-cache-dir'] : ['--user', '--no-cache-dir'];

  try {
    const pipCmdArgs = ['-m', 'pip', 'install', ...pipArgs, '-r', requirementsPath];
    execFileSync(pythonPath, pipCmdArgs, {
      cwd: historepoPath,
      stdio: options.verbose ? 'inherit' : 'pipe',
      timeout: 300000, // 5 minute timeout
    });
  } catch (error) {
    throw new Error(
      `Failed to install dependencies: ${
        error instanceof Error ? error.message : 'Unknown error'
      }`
    );
  }
}

/**
 * CLI command handler for 'portcullis-claude install'.
 */
export async function installCommand(options: InstallOptions): Promise<void> {
  console.log('Portcullis Python Dependencies Installer\n');

  // Find Python
  console.log('Detecting Python environment...');
  const python = await findSuitablePython();

  if (!python) {
    console.error('Error: Python 3.10+ not found.');
    console.error(
      '   Please install Python 3.10 or later and try again.'
    );
    process.exit(1);
  }

  const source = python.isSystem ? 'system' : 'bundled';
  console.log(
    `   Done: Found Python ${formatVersion(python.version)} (${source}) at ${python.path}`
  );

  // Check if dependencies are already installed
  if (!options.force) {
    console.log('\nChecking existing dependencies...');
    const installed = await areDependenciesInstalled(python.path);

    if (installed) {
      console.log('   Done: All dependencies are already installed.');
      console.log('\n   Use --force to reinstall.');
      return;
    }
  }

  // Install dependencies
  console.log('\nInstalling dependencies...');

  try {
    await installDependencies(python.path, options);
    console.log('   Done: Dependencies installed successfully.');
  } catch (error) {
    console.error(
      `\nError: ${error instanceof Error ? error.message : 'Unknown error'}`
    );
    process.exit(1);
  }

  console.log('\nInstallation complete!');
}
