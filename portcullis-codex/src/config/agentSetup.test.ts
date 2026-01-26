import { test, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as os from 'node:os';

import {
  getCodexAgentPath,
  isCodexAgentConfigured,
  setupCodexAgent,
} from './agentSetup.js';

const originalHome = process.env.HOME;
const originalUserProfile = process.env.USERPROFILE;
const originalCwd = process.cwd();

let tempHome = '';
let tempRepo = '';

beforeEach(() => {
  tempHome = fs.mkdtempSync(path.join(os.tmpdir(), 'portcullis-home-'));
  tempRepo = fs.mkdtempSync(path.join(os.tmpdir(), 'portcullis-repo-'));
  process.env.HOME = tempHome;
  process.env.USERPROFILE = tempHome;
});

afterEach(() => {
  process.env.HOME = originalHome;
  process.env.USERPROFILE = originalUserProfile;
  process.chdir(originalCwd);
  fs.rmSync(tempHome, { recursive: true, force: true });
  fs.rmSync(tempRepo, { recursive: true, force: true });
});

test('setupCodexAgent writes embedded template when no repo file is found', () => {
  const result = setupCodexAgent();
  const agentPath = getCodexAgentPath();

  assert.equal(result.installed, true);
  assert.equal(result.path, agentPath);
  assert.equal(isCodexAgentConfigured(), true);

  const content = fs.readFileSync(agentPath, 'utf-8');
  assert.match(content, /Portcullis Principal Engineer/);
  assert.match(content, /AI generates\. Portcullis validates\./);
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
  assert.equal(installedContent.trim(), '# Custom Agent');
});

test('setupCodexAgent skips overwrite without force', () => {
  setupCodexAgent();
  const result = setupCodexAgent();

  assert.equal(result.installed, false);
  assert.equal(isCodexAgentConfigured(), true);
});
