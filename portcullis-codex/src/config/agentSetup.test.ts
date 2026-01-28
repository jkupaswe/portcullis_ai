import { test, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as os from 'node:os';

import {
  getCodexAgentPath,
  isCodexAgentConfigured,
  setupCodexAgent,
  getProjectAgentPath,
  isProjectAgentConfigured,
  setupProjectAgent,
} from './agentSetup.js';

const originalHome = process.env.HOME;
const originalUserProfile = process.env.USERPROFILE;
const originalCodexHome = process.env.CODEX_HOME;
const originalCwd = process.cwd();

let tempHome = '';
let tempRepo = '';

beforeEach(() => {
  tempHome = fs.mkdtempSync(path.join(os.tmpdir(), 'portcullis-home-'));
  tempRepo = fs.mkdtempSync(path.join(os.tmpdir(), 'portcullis-repo-'));
  process.env.HOME = tempHome;
  process.env.USERPROFILE = tempHome;
  // Set CODEX_HOME explicitly so getCodexHome() resolves to the temp dir
  process.env.CODEX_HOME = path.join(tempHome, '.codex');
});

afterEach(() => {
  process.env.HOME = originalHome;
  process.env.USERPROFILE = originalUserProfile;
  if (originalCodexHome !== undefined) {
    process.env.CODEX_HOME = originalCodexHome;
  } else {
    delete process.env.CODEX_HOME;
  }
  process.chdir(originalCwd);
  fs.rmSync(tempHome, { recursive: true, force: true });
  fs.rmSync(tempRepo, { recursive: true, force: true });
});

test('setupCodexAgent writes embedded template to AGENTS.md', () => {
  const result = setupCodexAgent();
  const agentPath = getCodexAgentPath();

  assert.equal(result.installed, true);
  assert.equal(result.path, agentPath);
  assert.ok(agentPath.endsWith('AGENTS.md'), `Expected AGENTS.md, got ${agentPath}`);
  assert.equal(isCodexAgentConfigured(), true);

  const content = fs.readFileSync(agentPath, 'utf-8');
  assert.match(content, /<!-- BEGIN PORTCULLIS -->/);
  assert.match(content, /<!-- END PORTCULLIS -->/);
  assert.match(content, /Portcullis Principal Engineer/);
  assert.match(content, /Chesterton's Fence/);
});

test('setupCodexAgent prefers repo agent file when present', () => {
  const agentsDir = path.join(tempRepo, '.github', 'agents');
  fs.mkdirSync(agentsDir, { recursive: true });
  const repoAgentPath = path.join(agentsDir, 'portcullis-ai-guardrails.md');
  fs.writeFileSync(repoAgentPath, '# Custom Agent\n', 'utf-8');

  const nestedDir = path.join(tempRepo, 'nested', 'project');
  fs.mkdirSync(nestedDir, { recursive: true });
  process.chdir(nestedDir);

  const result = setupCodexAgent({ force: true });
  const installedContent = fs.readFileSync(getCodexAgentPath(), 'utf-8');

  assert.equal(result.installed, true);
  // Repo content is wrapped in section markers
  assert.match(installedContent, /<!-- BEGIN PORTCULLIS -->/);
  assert.match(installedContent, /# Custom Agent/);
  assert.match(installedContent, /<!-- END PORTCULLIS -->/);
});

test('setupCodexAgent skips overwrite without force', () => {
  setupCodexAgent();
  const result = setupCodexAgent();

  assert.equal(result.installed, false);
  assert.equal(isCodexAgentConfigured(), true);
});

test('setupCodexAgent appends to existing AGENTS.md content', () => {
  // Pre-populate AGENTS.md with user instructions
  const codexDir = path.join(tempHome, '.codex');
  fs.mkdirSync(codexDir, { recursive: true });
  fs.writeFileSync(
    path.join(codexDir, 'AGENTS.md'),
    '# My Custom Instructions\n\nAlways use TypeScript.\n',
    'utf-8'
  );

  const result = setupCodexAgent();
  assert.equal(result.installed, true);

  const content = fs.readFileSync(getCodexAgentPath(), 'utf-8');
  // Original content preserved
  assert.match(content, /My Custom Instructions/);
  assert.match(content, /Always use TypeScript/);
  // Portcullis section appended
  assert.match(content, /<!-- BEGIN PORTCULLIS -->/);
  assert.match(content, /Portcullis Principal Engineer/);
});

test('setupCodexAgent replaces existing section with force', () => {
  // Install once
  setupCodexAgent();
  const firstContent = fs.readFileSync(getCodexAgentPath(), 'utf-8');
  assert.match(firstContent, /<!-- BEGIN PORTCULLIS -->/);

  // Force reinstall
  const result = setupCodexAgent({ force: true });
  assert.equal(result.installed, true);

  const secondContent = fs.readFileSync(getCodexAgentPath(), 'utf-8');
  assert.match(secondContent, /<!-- BEGIN PORTCULLIS -->/);
  // Should only have one BEGIN marker (replaced, not duplicated)
  const beginCount = (secondContent.match(/<!-- BEGIN PORTCULLIS -->/g) || []).length;
  assert.equal(beginCount, 1, 'Should have exactly one BEGIN marker after force replace');
});

// ── Project-root AGENTS.md tests ────────────────────────────────────

test('setupProjectAgent writes AGENTS.md to project root with .git dir', () => {
  // Create a fake git repo in tempRepo
  fs.mkdirSync(path.join(tempRepo, '.git'), { recursive: true });
  process.chdir(tempRepo);

  const result = setupProjectAgent();
  assert.equal(result.installed, true);
  assert.ok(result.path, 'Expected a non-null path');
  assert.ok(result.path!.endsWith('AGENTS.md'), `Expected AGENTS.md, got ${result.path}`);
  assert.equal(result.path, path.join(tempRepo, 'AGENTS.md'));

  const content = fs.readFileSync(result.path!, 'utf-8');
  assert.match(content, /<!-- BEGIN PORTCULLIS -->/);
  assert.match(content, /<!-- END PORTCULLIS -->/);
  assert.match(content, /Portcullis Principal Engineer/);
});

test('setupProjectAgent returns null path when no git repo found', () => {
  // chdir to a directory with no .git
  process.chdir(tempHome);

  const result = setupProjectAgent();
  assert.equal(result.installed, false);
  assert.equal(result.path, null);
});

test('setupProjectAgent skips overwrite without force', () => {
  fs.mkdirSync(path.join(tempRepo, '.git'), { recursive: true });
  process.chdir(tempRepo);

  setupProjectAgent();
  const result = setupProjectAgent();

  assert.equal(result.installed, false);
  assert.equal(isProjectAgentConfigured(), true);
});

test('setupProjectAgent appends to existing project AGENTS.md', () => {
  fs.mkdirSync(path.join(tempRepo, '.git'), { recursive: true });
  fs.writeFileSync(
    path.join(tempRepo, 'AGENTS.md'),
    '# Project Instructions\n\nUse ESLint.\n',
    'utf-8'
  );
  process.chdir(tempRepo);

  const result = setupProjectAgent();
  assert.equal(result.installed, true);

  const content = fs.readFileSync(path.join(tempRepo, 'AGENTS.md'), 'utf-8');
  assert.match(content, /Project Instructions/);
  assert.match(content, /Use ESLint/);
  assert.match(content, /<!-- BEGIN PORTCULLIS -->/);
  assert.match(content, /Portcullis Principal Engineer/);
});

test('setupProjectAgent replaces existing section with force', () => {
  fs.mkdirSync(path.join(tempRepo, '.git'), { recursive: true });
  process.chdir(tempRepo);

  setupProjectAgent();
  const result = setupProjectAgent({ force: true });
  assert.equal(result.installed, true);

  const content = fs.readFileSync(path.join(tempRepo, 'AGENTS.md'), 'utf-8');
  const beginCount = (content.match(/<!-- BEGIN PORTCULLIS -->/g) || []).length;
  assert.equal(beginCount, 1, 'Should have exactly one BEGIN marker after force replace');
});
