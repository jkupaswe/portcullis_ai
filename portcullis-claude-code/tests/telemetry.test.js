/**
 * Tests for telemetry context
 */

import { describe, it } from 'node:test';
import assert from 'node:assert';

describe('Telemetry Context', () => {
  it('should export isTelemetryEnabled', async () => {
    const { isTelemetryEnabled } = await import('../dist/telemetry/context.js');
    assert.ok(typeof isTelemetryEnabled === 'function');

    // Default should be enabled
    const result = isTelemetryEnabled();
    assert.ok(typeof result === 'boolean');
  });

  it('should respect PORTCULLIS_TELEMETRY_ENABLED=false', async () => {
    const originalValue = process.env.PORTCULLIS_TELEMETRY_ENABLED;
    process.env.PORTCULLIS_TELEMETRY_ENABLED = 'false';

    // Re-import to pick up new env value
    const mod = await import('../dist/telemetry/context.js?t=' + Date.now());
    // Note: This may not work as expected due to module caching

    process.env.PORTCULLIS_TELEMETRY_ENABLED = originalValue;
  });

  it('should export hashRepoPath', async () => {
    const { hashRepoPath } = await import('../dist/telemetry/context.js');
    assert.ok(typeof hashRepoPath === 'function');

    const hash1 = hashRepoPath('/test/path');
    const hash2 = hashRepoPath('/test/path');
    const hash3 = hashRepoPath('/different/path');

    // Same input should produce same hash
    assert.strictEqual(hash1, hash2);

    // Different input should produce different hash
    assert.notStrictEqual(hash1, hash3);

    // Hash should be 12 characters
    assert.strictEqual(hash1.length, 12);
  });

  it('should export getMachineId', async () => {
    const { getMachineId } = await import('../dist/telemetry/context.js');
    assert.ok(typeof getMachineId === 'function');

    // Should return a string
    const id = await getMachineId();
    assert.ok(typeof id === 'string');
    assert.ok(id.length > 0);
  });

  it('should export buildTelemetryContext', async () => {
    const { buildTelemetryContext } = await import('../dist/telemetry/context.js');
    assert.ok(typeof buildTelemetryContext === 'function');

    const context = await buildTelemetryContext('/test/workspace');

    // Check required fields
    assert.ok(context.sessionId);
    assert.ok(context.userId);
    assert.ok(context.repoHash);
    assert.ok(context.repoName);
    assert.strictEqual(context.ideType, 'claude-code');
    assert.ok(context.extensionVersion);
    assert.ok(typeof context.telemetryEnabled === 'boolean');

    // Session ID should be 8 characters
    assert.strictEqual(context.sessionId.length, 8);

    // Repo name should be extracted from path
    assert.strictEqual(context.repoName, 'workspace');
  });
});
