/**
 * Tests for Python detector
 */

import { describe, it } from 'node:test';
import assert from 'node:assert';
import { existsSync } from 'fs';
import { join } from 'path';
import { homedir } from 'os';

describe('Python Detector', () => {
  it('should export getPackageRoot', async () => {
    const { getPackageRoot } = await import('../dist/python/detector.js');
    assert.ok(typeof getPackageRoot === 'function');
    const root = getPackageRoot();
    assert.ok(typeof root === 'string');
    assert.ok(root.length > 0);
  });

  it('should export getUserRuntimeDir', async () => {
    const { getUserRuntimeDir } = await import('../dist/python/detector.js');
    assert.ok(typeof getUserRuntimeDir === 'function');
    const dir = getUserRuntimeDir();
    assert.ok(dir.includes('.portcullis'));
    assert.ok(dir.includes(homedir()));
  });

  it('should export meetsVersionRequirement', async () => {
    const { meetsVersionRequirement } = await import('../dist/python/detector.js');
    assert.ok(typeof meetsVersionRequirement === 'function');

    // Should pass for 3.10+
    assert.strictEqual(meetsVersionRequirement([3, 10, 0]), true);
    assert.strictEqual(meetsVersionRequirement([3, 11, 0]), true);
    assert.strictEqual(meetsVersionRequirement([3, 12, 0]), true);
    assert.strictEqual(meetsVersionRequirement([4, 0, 0]), true);

    // Should fail for older versions
    assert.strictEqual(meetsVersionRequirement([3, 9, 0]), false);
    assert.strictEqual(meetsVersionRequirement([2, 7, 0]), false);
  });

  it('should export formatVersion', async () => {
    const { formatVersion } = await import('../dist/python/detector.js');
    assert.ok(typeof formatVersion === 'function');
    assert.strictEqual(formatVersion([3, 10, 13]), '3.10.13');
    assert.strictEqual(formatVersion([3, 11, 0]), '3.11.0');
  });

  it('should export getEnhancedPath', async () => {
    const { getEnhancedPath } = await import('../dist/python/detector.js');
    assert.ok(typeof getEnhancedPath === 'function');
    const path = getEnhancedPath();
    assert.ok(typeof path === 'string');
    assert.ok(path.length > 0);
    // Should contain the original PATH
    assert.ok(path.includes(process.env.PATH || ''));
  });

  it('should export findSuitablePython', async () => {
    const { findSuitablePython } = await import('../dist/python/detector.js');
    assert.ok(typeof findSuitablePython === 'function');
    // Note: This test may fail if Python 3.10+ is not installed
    // In CI, we would mock this or skip
  });
});
