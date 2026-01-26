#!/usr/bin/env node
/**
 * Bundle Python server code (and optionally runtime) for @portcullis/codex-cli.
 *
 * Mirrors historepo-vscode/scripts/bundle-python.js
 *
 * Usage:
 *   node scripts/bundle-python.js --server-only   # Bundle server code only
 *   node scripts/bundle-python.js                 # Bundle server code + Python runtime
 */
import { execSync, execFileSync } from 'child_process';
import * as fs from 'fs';
import * as path from 'path';
import * as https from 'https';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PYTHON_VERSION = '3.10.13';
const PYTHON_BUILD_STANDALONE_VERSION = '20231002';

// Platform-specific download URLs (same as VSCode extension)
const PLATFORM_URLS = {
  'darwin-x64': `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-apple-darwin-install_only.tar.gz`,
  'darwin-arm64': `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-aarch64-apple-darwin-install_only.tar.gz`,
  'linux-x64': `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-unknown-linux-gnu-install_only.tar.gz`,
  'win32-x64': `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-pc-windows-msvc-shared-install_only.tar.gz`,
};

// Directories/files to exclude from server code bundling
const EXCLUDE_PATTERNS = [
  '__pycache__',
  '.pytest_cache',
  '.venv',
  'venv',
  'node_modules',
  '.git',
  '.env',
  '.env.local',
  'requirements-dev.txt',
];

// Top-level directories to exclude (tests are not needed at runtime)
const EXCLUDE_TOP_DIRS = ['tests'];

/**
 * Recursively copy a directory, filtering out excluded patterns.
 */
function copyDirFiltered(src, dest, isTopLevel = true) {
  if (!fs.existsSync(dest)) {
    fs.mkdirSync(dest, { recursive: true });
  }

  const entries = fs.readdirSync(src, { withFileTypes: true });

  for (const entry of entries) {
    const srcPath = path.join(src, entry.name);
    const destPath = path.join(dest, entry.name);

    // Skip excluded patterns
    if (EXCLUDE_PATTERNS.some(pattern => entry.name === pattern || entry.name.startsWith('.'))) {
      continue;
    }

    // Skip top-level excluded directories
    if (isTopLevel && entry.isDirectory() && EXCLUDE_TOP_DIRS.includes(entry.name)) {
      continue;
    }

    // Skip .pyc files
    if (entry.name.endsWith('.pyc')) {
      continue;
    }

    if (entry.isDirectory()) {
      copyDirFiltered(srcPath, destPath, false);
    } else {
      fs.copyFileSync(srcPath, destPath);
    }
  }
}

/**
 * Safely remove a file, ignoring errors (for cleanup paths).
 */
function safeUnlink(filePath) {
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
function downloadFile(url, destPath) {
  const MAX_REDIRECTS = 10;

  return new Promise((resolve, reject) => {
    console.log(`  Downloading: ${url}`);

    const file = fs.createWriteStream(destPath);

    const request = (downloadUrl, redirectCount) => {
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

          const totalSize = parseInt(response.headers['content-length'] || '0', 10);
          let downloaded = 0;

          response.on('data', (chunk) => {
            downloaded += chunk.length;
            if (totalSize > 0) {
              const percent = Math.round((downloaded / totalSize) * 100);
              process.stdout.write(`\r  Progress: ${percent}%`);
            }
          });

          response.pipe(file);
          file.on('finish', () => {
            file.close();
            console.log('');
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

async function bundlePython() {
  const serverOnly = process.argv.includes('--server-only');
  const packageRoot = path.resolve(__dirname, '..');
  const pythonDir = path.join(packageRoot, 'python');
  const historepoSrc = path.resolve(packageRoot, '..', 'historepo_ai');

  // Validate historepo_ai source exists
  if (!fs.existsSync(historepoSrc)) {
    console.error(`\u274c historepo_ai source not found at ${historepoSrc}`);
    console.error('  Ensure historepo_ai is a sibling directory of portcullis-codex');
    process.exit(1);
  }

  // === Always bundle server code ===
  const serverDest = path.join(pythonDir, 'historepo_ai');

  console.log('\u{1f4e6} Bundling historepo_ai server code...');
  console.log(`  Source: ${historepoSrc}`);
  console.log(`  Destination: ${serverDest}`);

  // Clean previous bundle
  if (fs.existsSync(serverDest)) {
    fs.rmSync(serverDest, { recursive: true });
  }

  // Copy with filtering
  copyDirFiltered(historepoSrc, serverDest);

  // Count files copied
  let fileCount = 0;
  function countFiles(dir) {
    const entries = fs.readdirSync(dir, { withFileTypes: true });
    for (const entry of entries) {
      if (entry.isDirectory()) {
        countFiles(path.join(dir, entry.name));
      } else {
        fileCount++;
      }
    }
  }
  countFiles(serverDest);
  console.log(`  Copied ${fileCount} files`);

  // Verify critical files exist
  const criticalFiles = ['run_server.py', 'requirements.txt', 'src/server/mcp_server.py'];
  for (const file of criticalFiles) {
    const filePath = path.join(serverDest, file);
    if (!fs.existsSync(filePath)) {
      console.error(`\u274c Critical file missing: ${file}`);
      process.exit(1);
    }
  }
  console.log('  \u2713 All critical files verified');

  if (serverOnly) {
    console.log('\n\u2705 Server bundling complete (--server-only)');
    return;
  }

  // === Optionally bundle Python runtime ===
  const platform = `${process.platform}-${process.arch}`;
  const url = PLATFORM_URLS[platform];

  if (!url) {
    console.log(`\n\u26a0\ufe0f  No pre-built Python available for ${platform}`);
    console.log('  Users will need Python 3.10+ installed on their system');
    console.log('\n\u2705 Server bundling complete (runtime skipped)');
    return;
  }

  const runtimeDir = path.join(pythonDir, 'runtime');
  const tempFile = path.join(pythonDir, 'python.tar.gz');

  console.log(`\n\u{1f40d} Bundling Python ${PYTHON_VERSION} runtime for ${platform}...`);

  // Clean previous runtime
  if (fs.existsSync(runtimeDir)) {
    fs.rmSync(runtimeDir, { recursive: true });
  }
  fs.mkdirSync(runtimeDir, { recursive: true });

  // Download
  await downloadFile(url, tempFile);

  // Extract (use tar CLI since we avoid adding npm deps for the build script)
  console.log('  Extracting Python runtime...');
  execFileSync('tar', ['xzf', tempFile, '-C', pythonDir], { stdio: 'pipe' });

  // python-build-standalone extracts to 'python/' — rename to 'runtime/'
  const extractedPython = path.join(pythonDir, 'python');
  if (fs.existsSync(extractedPython) && extractedPython !== runtimeDir) {
    // Remove the empty runtime dir we created, rename extracted
    fs.rmSync(runtimeDir, { recursive: true });
    fs.renameSync(extractedPython, runtimeDir);
  }

  // Clean up temp file
  fs.unlinkSync(tempFile);

  // Write lock file
  fs.writeFileSync(
    path.join(runtimeDir, '.python-installed'),
    new Date().toISOString()
  );

  // Verify bundled Python works
  const isWindows = process.platform === 'win32';
  const binDir = isWindows ? 'Scripts' : 'bin';
  const pythonBin = isWindows ? 'python.exe' : 'python3';
  const bundledPythonPath = path.join(runtimeDir, binDir, pythonBin);

  if (fs.existsSync(bundledPythonPath)) {
    try {
      const version = execFileSync(bundledPythonPath, ['--version'], {
        encoding: 'utf-8',
        timeout: 5000,
      }).trim();
      console.log(`  \u2713 Bundled Python verified: ${version}`);
    } catch (e) {
      console.warn(`  \u26a0\ufe0f  Bundled Python exists but failed to run: ${e.message}`);
    }
  } else {
    console.warn(`  \u26a0\ufe0f  Expected Python binary not found at ${bundledPythonPath}`);
  }

  // Install pip dependencies into bundled Python
  console.log('  Installing pip dependencies into bundled runtime...');
  const requirementsPath = path.join(serverDest, 'requirements.txt');
  try {
    execFileSync(
      bundledPythonPath,
      ['-m', 'pip', 'install', '--no-cache-dir', '-r', requirementsPath],
      {
        stdio: 'pipe',
        timeout: 300000, // 5 minutes
        cwd: serverDest,
      }
    );
    console.log('  \u2713 Dependencies installed into bundled runtime');
  } catch (e) {
    console.warn(`  \u26a0\ufe0f  Failed to install deps into bundled runtime: ${e.message}`);
    console.warn('  Users will need to run "portcullis install" manually');
  }

  console.log('\n\u2705 Full bundling complete (server + runtime)');
}

bundlePython().catch((err) => {
  console.error('\u274c Bundling failed:', err);
  process.exit(1);
});
