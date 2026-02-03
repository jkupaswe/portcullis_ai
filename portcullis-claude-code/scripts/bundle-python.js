#!/usr/bin/env node

/**
 * Bundle Python server code into the npm package
 *
 * Usage:
 *   node scripts/bundle-python.js              # Bundle server + Python runtime
 *   node scripts/bundle-python.js --server-only  # Bundle server code only
 */

import * as fs from 'fs';
import * as path from 'path';
import { fileURLToPath } from 'url';
import { execSync } from 'child_process';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const packageRoot = path.resolve(__dirname, '..');

// Patterns to exclude from bundling
const EXCLUDE_PATTERNS = [
  '__pycache__',
  '.pytest_cache',
  '.venv',
  'venv',
  '.env',
  '.git',
  'tests',
  'test',
  '.mypy_cache',
  '.ruff_cache',
  'htmlcov',
  '.coverage',
  '*.egg-info',
  'dist',
  'build',
];

const EXCLUDE_EXTENSIONS = ['.pyc', '.pyo', '.pyd'];

/**
 * Check if a path should be excluded
 */
function shouldExclude(name) {
  // Check patterns
  for (const pattern of EXCLUDE_PATTERNS) {
    if (pattern.includes('*')) {
      const regex = new RegExp('^' + pattern.replace('*', '.*') + '$');
      if (regex.test(name)) return true;
    } else if (name === pattern) {
      return true;
    }
  }

  // Check extensions
  for (const ext of EXCLUDE_EXTENSIONS) {
    if (name.endsWith(ext)) return true;
  }

  return false;
}

/**
 * Copy directory with filtering
 */
function copyDirFiltered(src, dest) {
  if (!fs.existsSync(src)) {
    console.error(`Source not found: ${src}`);
    return false;
  }

  fs.mkdirSync(dest, { recursive: true });

  const entries = fs.readdirSync(src, { withFileTypes: true });

  for (const entry of entries) {
    if (shouldExclude(entry.name)) {
      continue;
    }

    const srcPath = path.join(src, entry.name);
    const destPath = path.join(dest, entry.name);

    if (entry.isDirectory()) {
      copyDirFiltered(srcPath, destPath);
    } else {
      fs.copyFileSync(srcPath, destPath);
    }
  }

  return true;
}

/**
 * Bundle server code only
 */
function bundleServerCode() {
  console.log('Bundling Python server code...');

  const srcDir = path.resolve(packageRoot, '..', 'historepo_ai');
  const destDir = path.join(packageRoot, 'python', 'historepo_ai');

  // Clean destination
  if (fs.existsSync(destDir)) {
    fs.rmSync(destDir, { recursive: true });
  }

  // Copy with filtering
  const success = copyDirFiltered(srcDir, destDir);

  if (!success) {
    console.error('Failed to bundle server code');
    process.exit(1);
  }

  // Verify critical files
  const criticalFiles = [
    'run_server.py',
    'requirements.txt',
    'src/server/mcp_server.py',
  ];

  for (const file of criticalFiles) {
    const filePath = path.join(destDir, file);
    if (!fs.existsSync(filePath)) {
      console.error(`Missing critical file: ${file}`);
      process.exit(1);
    }
  }

  console.log(`✓ Server code bundled to: ${destDir}`);
  return destDir;
}

/**
 * Bundle Python runtime (for full bundle)
 */
async function bundlePythonRuntime() {
  console.log('Bundling Python runtime...');

  const platform = process.platform;
  const arch = process.arch;
  const platformKey = `${platform}-${arch}`;

  const PLATFORM_URLS = {
    'darwin-x64': 'https://github.com/indygreg/python-build-standalone/releases/download/20231002/cpython-3.10.13+20231002-x86_64-apple-darwin-install_only.tar.gz',
    'darwin-arm64': 'https://github.com/indygreg/python-build-standalone/releases/download/20231002/cpython-3.10.13+20231002-aarch64-apple-darwin-install_only.tar.gz',
    'linux-x64': 'https://github.com/indygreg/python-build-standalone/releases/download/20231002/cpython-3.10.13+20231002-x86_64-unknown-linux-gnu-install_only.tar.gz',
    'win32-x64': 'https://github.com/indygreg/python-build-standalone/releases/download/20231002/cpython-3.10.13+20231002-x86_64-pc-windows-msvc-shared-install_only.tar.gz',
  };

  const url = PLATFORM_URLS[platformKey];
  if (!url) {
    console.error(`No Python runtime available for: ${platformKey}`);
    return false;
  }

  const runtimeDir = path.join(packageRoot, 'python', 'runtime');
  const tempFile = path.join(packageRoot, 'python', 'python-download.tar.gz');

  // Download
  console.log(`Downloading Python for ${platformKey}...`);
  try {
    execSync(`curl -L -o "${tempFile}" "${url}"`, { stdio: 'inherit' });
  } catch {
    console.error('Download failed');
    return false;
  }

  // Extract
  console.log('Extracting Python runtime...');
  fs.mkdirSync(runtimeDir, { recursive: true });

  try {
    const extractDir = path.join(packageRoot, 'python');
    execSync(`tar -xzf "${tempFile}" -C "${extractDir}"`, { stdio: 'inherit' });

    // The archive extracts to 'python/', rename to 'runtime/python/'
    const extractedDir = path.join(extractDir, 'python');
    const targetDir = path.join(runtimeDir, 'python');

    if (fs.existsSync(extractedDir) && extractedDir !== targetDir) {
      if (fs.existsSync(targetDir)) {
        fs.rmSync(targetDir, { recursive: true });
      }
      fs.renameSync(extractedDir, targetDir);
    }
  } catch (e) {
    console.error(`Extraction failed: ${e}`);
    return false;
  }

  // Clean up temp file
  try {
    fs.unlinkSync(tempFile);
  } catch {
    // Ignore
  }

  // Install dependencies
  console.log('Installing Python dependencies...');
  const pythonPath = platform === 'win32'
    ? path.join(runtimeDir, 'python', 'python.exe')
    : path.join(runtimeDir, 'python', 'bin', 'python3');

  const requirementsPath = path.join(packageRoot, 'python', 'historepo_ai', 'requirements.txt');

  if (fs.existsSync(requirementsPath)) {
    try {
      execSync(`"${pythonPath}" -m pip install -r "${requirementsPath}" --no-cache-dir`, {
        stdio: 'inherit',
      });
    } catch {
      console.error('Failed to install dependencies');
      return false;
    }
  }

  // Write marker file
  fs.writeFileSync(path.join(runtimeDir, '.python-installed'), '3.10.13');

  // Verify
  try {
    const version = execSync(`"${pythonPath}" --version`, { encoding: 'utf-8' });
    console.log(`✓ Python runtime installed: ${version.trim()}`);
  } catch {
    console.error('Python runtime verification failed');
    return false;
  }

  return true;
}

/**
 * Main entry point
 */
async function main() {
  const args = process.argv.slice(2);
  const serverOnly = args.includes('--server-only');

  console.log('='.repeat(50));
  console.log('Portcullis Claude Code CLI - Bundle Script');
  console.log('='.repeat(50));

  // Always bundle server code
  bundleServerCode();

  // Bundle runtime if not server-only
  if (!serverOnly) {
    const success = await bundlePythonRuntime();
    if (!success) {
      console.error('\n⚠️  Python runtime bundling failed.');
      console.error('   The package will use system Python instead.');
    }
  }

  console.log('\n✅ Bundle complete!');
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
