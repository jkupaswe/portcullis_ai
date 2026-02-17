/**
 * Python dependencies installer
 */

import { execFileSync } from 'child_process';
import * as fs from 'fs';
import * as os from 'os';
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
 * Check if the Python environment is externally managed (PEP 668).
 * Modern Python installations (e.g., Homebrew Python 3.12+) use this to
 * prevent pip install --user from modifying the system environment.
 */
function isExternallyManaged(pythonPath: string): boolean {
  try {
    const stdlibPath = execFileSync(
      pythonPath,
      ['-c', 'import sysconfig; print(sysconfig.get_path("stdlib"))'],
      { timeout: 10000, stdio: 'pipe', encoding: 'utf-8' }
    ).trim();
    return fs.existsSync(path.join(stdlibPath, 'EXTERNALLY-MANAGED'));
  } catch {
    return false;
  }
}

/**
 * Get the directory for the portcullis virtual environment.
 */
function getVenvDir(): string {
  return path.join(os.homedir(), '.portcullis', 'venv');
}

/**
 * Create or reuse a virtual environment for installing dependencies.
 * Used when system Python is externally managed (PEP 668).
 * Returns the path to the venv's Python binary.
 */
function ensureVenv(systemPythonPath: string): string {
  const venvDir = getVenvDir();
  const isWindows = process.platform === 'win32';
  const venvPython = isWindows
    ? path.join(venvDir, 'Scripts', 'python.exe')
    : path.join(venvDir, 'bin', 'python3');

  // Check if venv already exists and works
  if (fs.existsSync(venvPython)) {
    try {
      execFileSync(venvPython, ['--version'], { timeout: 5000, stdio: 'pipe' });
      return venvPython;
    } catch {
      fs.rmSync(venvDir, { recursive: true, force: true });
    }
  }

  fs.mkdirSync(path.dirname(venvDir), { recursive: true });
  execFileSync(systemPythonPath, ['-m', 'venv', venvDir], {
    timeout: 60000,
    stdio: 'pipe',
  });

  return venvPython;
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

  // Determine the effective Python path and pip args.
  // Bundled Python installs into its own prefix — no --user needed.
  // If system Python is externally managed (PEP 668), create a venv.
  const isBundled = pythonPath.includes(getBundledRuntimeDir());
  let effectivePythonPath = pythonPath;
  let pipArgs: string[];

  if (isBundled) {
    pipArgs = ['--no-cache-dir'];
  } else if (isExternallyManaged(pythonPath)) {
    if (options.verbose) {
      console.log('System Python is externally managed (PEP 668), creating virtual environment');
    }
    effectivePythonPath = ensureVenv(pythonPath);
    pipArgs = ['--no-cache-dir'];
  } else {
    pipArgs = ['--user', '--no-cache-dir'];
  }

  try {
    const pipCmdArgs = ['-m', 'pip', 'install', ...pipArgs, '-r', requirementsPath];
    execFileSync(effectivePythonPath, pipCmdArgs, {
      cwd: historepoPath,
      stdio: options.verbose ? 'inherit' : 'pipe',
      timeout: 900000, // 15 minute timeout for slow networks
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
 * CLI command handler for 'portcullis install'.
 */
export async function installCommand(options: InstallOptions): Promise<void> {
  console.log('🐍 Portcullis Python Dependencies Installer\n');

  // Find Python
  console.log('🔍 Detecting Python environment...');
  const python = await findSuitablePython();

  if (!python) {
    console.error('❌ Python 3.10+ not found.');
    console.error(
      '   Please install Python 3.10 or later and try again.'
    );
    process.exit(1);
  }

  const source = python.isSystem ? 'system' : 'bundled';
  console.log(
    `   ✓ Found Python ${formatVersion(python.version)} (${source}) at ${python.path}`
  );

  // Check if dependencies are already installed
  if (!options.force) {
    console.log('\n🔍 Checking existing dependencies...');
    const installed = await areDependenciesInstalled(python.path);

    if (installed) {
      console.log('   ✓ All dependencies are already installed.');
      console.log('\n   Use --force to reinstall.');
      return;
    }
  }

  // Install dependencies
  console.log('\n📦 Installing dependencies...');

  try {
    await installDependencies(python.path, options);
    console.log('   ✓ Dependencies installed successfully.');
  } catch (error) {
    console.error(
      `\n❌ ${error instanceof Error ? error.message : 'Unknown error'}`
    );
    process.exit(1);
  }

  console.log('\n✅ Installation complete!');
}
