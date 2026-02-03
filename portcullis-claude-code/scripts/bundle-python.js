#!/usr/bin/env node
/**
 * Bundle Python backend for npm publishing
 *
 * Copies historepo_ai Python backend into python/ directory,
 * filtering out tests, __pycache__, and dev-only files.
 *
 * Usage:
 *   node scripts/bundle-python.js              # Bundle server + Python runtime
 *   node scripts/bundle-python.js --server-only  # Bundle server only (default for prepublish)
 */

import * as fs from 'fs';
import * as path from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const packageRoot = path.resolve(__dirname, '..');
const historepoSource = path.resolve(packageRoot, '..', 'historepo_ai');
const pythonDest = path.join(packageRoot, 'python', 'historepo_ai');

// Patterns to exclude from bundle
const EXCLUDE_PATTERNS = [
  /^__pycache__$/,
  /\.pyc$/,
  /^\.pytest_cache$/,
  /^\.mypy_cache$/,
  /^tests$/,
  /^test_.*\.py$/,
  /^.*_test\.py$/,
  /^\.git$/,
  /^\.venv$/,
  /^venv$/,
  /^\.env$/,
  /^\.DS_Store$/,
  /^\.coverage$/,
  /^htmlcov$/,
  /^\.hypothesis$/,
];

function shouldExclude(name) {
  return EXCLUDE_PATTERNS.some((pattern) => pattern.test(name));
}

function copyDir(src, dest) {
  if (!fs.existsSync(src)) {
    console.error(`Source directory not found: ${src}`);
    process.exit(1);
  }

  // Create destination directory
  fs.mkdirSync(dest, { recursive: true });

  const entries = fs.readdirSync(src, { withFileTypes: true });

  for (const entry of entries) {
    if (shouldExclude(entry.name)) {
      continue;
    }

    const srcPath = path.join(src, entry.name);
    const destPath = path.join(dest, entry.name);

    if (entry.isDirectory()) {
      copyDir(srcPath, destPath);
    } else {
      fs.copyFileSync(srcPath, destPath);
    }
  }
}

function main() {
  const serverOnly = process.argv.includes('--server-only');

  console.log('Bundling Portcullis Python backend...');
  console.log(`  Source: ${historepoSource}`);
  console.log(`  Destination: ${pythonDest}`);

  // Clean previous bundle
  if (fs.existsSync(pythonDest)) {
    fs.rmSync(pythonDest, { recursive: true });
  }

  // Copy historepo_ai
  copyDir(historepoSource, pythonDest);

  // Count files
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
  countFiles(pythonDest);

  console.log(`  Bundled ${fileCount} files`);

  if (!serverOnly) {
    console.log('  Note: Python runtime not bundled (--server-only mode)');
    console.log('        Users will use system Python or auto-download');
  }

  console.log('Done!');
}

main();
