/**
 * Tests for type definitions
 */

import { describe, it } from 'node:test';
import assert from 'node:assert';

describe('Type Constants', () => {
  it('should have valid MIN_PYTHON_VERSION', async () => {
    const { MIN_PYTHON_VERSION } = await import('../dist/types/index.js');
    assert.ok(Array.isArray(MIN_PYTHON_VERSION));
    assert.strictEqual(MIN_PYTHON_VERSION.length, 2);
    assert.strictEqual(MIN_PYTHON_VERSION[0], 3);
    assert.strictEqual(MIN_PYTHON_VERSION[1], 10);
  });

  it('should have valid PYTHON_CANDIDATES for all platforms', async () => {
    const { PYTHON_CANDIDATES } = await import('../dist/types/index.js');
    assert.ok(PYTHON_CANDIDATES.win32);
    assert.ok(PYTHON_CANDIDATES.darwin);
    assert.ok(PYTHON_CANDIDATES.linux);
    assert.ok(Array.isArray(PYTHON_CANDIDATES.darwin));
    assert.ok(PYTHON_CANDIDATES.darwin.includes('python3'));
  });

  it('should have valid PLATFORM_URLS for all platforms', async () => {
    const { PLATFORM_URLS } = await import('../dist/types/index.js');
    assert.ok(PLATFORM_URLS['darwin-x64']);
    assert.ok(PLATFORM_URLS['darwin-arm64']);
    assert.ok(PLATFORM_URLS['linux-x64']);
    assert.ok(PLATFORM_URLS['win32-x64']);
    assert.ok(PLATFORM_URLS['darwin-x64'].includes('github.com'));
  });

  it('should have valid REQUIRED_PYTHON_MODULES', async () => {
    const { REQUIRED_PYTHON_MODULES } = await import('../dist/types/index.js');
    assert.ok(Array.isArray(REQUIRED_PYTHON_MODULES));
    assert.ok(REQUIRED_PYTHON_MODULES.includes('mcp'));
    assert.ok(REQUIRED_PYTHON_MODULES.includes('pydantic'));
  });

  it('should have valid HYBRID_MODE_TOOL_CATEGORIES', async () => {
    const { HYBRID_MODE_TOOL_CATEGORIES } = await import('../dist/types/index.js');
    assert.ok(HYBRID_MODE_TOOL_CATEGORIES.IMMEDIATE);
    assert.ok(HYBRID_MODE_TOOL_CATEGORIES.ASYNC_JOB);
    assert.ok(HYBRID_MODE_TOOL_CATEGORIES.TEMPORAL);
    assert.ok(HYBRID_MODE_TOOL_CATEGORIES.IMMEDIATE.includes('historepo_quick_safety_check'));
    assert.ok(HYBRID_MODE_TOOL_CATEGORIES.ASYNC_JOB.includes('historepo_start_full_analysis'));
  });
});
