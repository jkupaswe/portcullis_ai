/**
 * Tests for Claude Code setup
 */

import { describe, it } from 'node:test';
import assert from 'node:assert';
import { join } from 'path';
import { homedir } from 'os';

describe('Claude Code Setup', () => {
  it('should export getClaudeConfigPath', async () => {
    const { getClaudeConfigPath } = await import('../dist/config/claudeSetup.js');
    assert.ok(typeof getClaudeConfigPath === 'function');
    const path = getClaudeConfigPath();
    assert.ok(path.includes('.claude.json'));
    assert.ok(path.includes(homedir()));
  });

  it('should export findGitRoot', async () => {
    const { findGitRoot } = await import('../dist/config/claudeSetup.js');
    assert.ok(typeof findGitRoot === 'function');
    // Should find git root from current directory
    const root = findGitRoot(process.cwd());
    // May or may not find a git root depending on test environment
    assert.ok(root === null || typeof root === 'string');
  });

  it('should export generateMcpServerConfig', async () => {
    const { generateMcpServerConfig } = await import('../dist/config/claudeSetup.js');
    assert.ok(typeof generateMcpServerConfig === 'function');
    const config = generateMcpServerConfig();
    assert.ok(config.command);
    assert.ok(Array.isArray(config.args));
    assert.ok(config.env);
    assert.strictEqual(config.env.PORTCULLIS_IDE_TYPE, 'claude-code');
  });

  it('should export generateClaudeMcpAddCommand', async () => {
    const { generateClaudeMcpAddCommand } = await import('../dist/config/claudeSetup.js');
    assert.ok(typeof generateClaudeMcpAddCommand === 'function');

    const localCmd = generateClaudeMcpAddCommand('local');
    assert.ok(localCmd.includes('claude mcp add'));
    assert.ok(localCmd.includes('--scope local'));
    assert.ok(localCmd.includes('portcullis'));

    const projectCmd = generateClaudeMcpAddCommand('project');
    assert.ok(projectCmd.includes('--scope project'));

    const userCmd = generateClaudeMcpAddCommand('user');
    assert.ok(userCmd.includes('--scope user'));
  });

  it('should export isClaudeConfigured', async () => {
    const { isClaudeConfigured } = await import('../dist/config/claudeSetup.js');
    assert.ok(typeof isClaudeConfigured === 'function');
    // Returns boolean
    const result = isClaudeConfigured();
    assert.ok(typeof result === 'boolean');
  });
});

describe('Agent Setup', () => {
  it('should export getProjectAgentPath', async () => {
    const { getProjectAgentPath } = await import('../dist/config/agentSetup.js');
    assert.ok(typeof getProjectAgentPath === 'function');
    const path = getProjectAgentPath();
    // May be null if not in a git repo
    assert.ok(path === null || path.includes('CLAUDE.md'));
  });

  it('should export setupProjectAgent', async () => {
    const { setupProjectAgent } = await import('../dist/config/agentSetup.js');
    assert.ok(typeof setupProjectAgent === 'function');
    // Returns AgentSetupResult
    // Don't actually run setup in tests
  });

  it('should export setupClaudeAgent', async () => {
    const { setupClaudeAgent } = await import('../dist/config/agentSetup.js');
    assert.ok(typeof setupClaudeAgent === 'function');
  });
});
