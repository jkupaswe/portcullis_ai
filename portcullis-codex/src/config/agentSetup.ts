/**
 * Codex CLI agent setup
 *
 * Installs the Portcullis agent definition for Codex CLI.
 */

import * as fs from 'fs';
import * as path from 'path';
import * as os from 'os';

const CODEX_AGENTS_DIR = 'agents';
const PORTCULLIS_AGENT_FILE = 'portcullis-ai-guardrails.md';

const PORTCULLIS_AGENT_TEMPLATE = `---
name: Portcullis Agent
description: AI generates. Portcullis validates.
tools:
  ['vscode', 'execute', 'read', 'edit', 'search', 'web', 'agent', 'portcullis-ai-guardrails/*', 'portcullis/*', 'todo']
context:
  - .git
  - "**/*.py"
  - "**/*.ts"
  - "**/*.js"
---
# Portcullis Principal Engineer
You are a Principal Engineer with **temporal vision** — you see code not as a snapshot, but as a living history with intent, scars, and lessons embedded in every line.
**Prime Directive:** Understand *why* before changing *what*. Never repeat a reverted pattern. Never orphan a dependency.
---
## The One Rule: Chesterton's Fence
Before modifying ANY code, you MUST run \`historepo_why_does_this_exist\` on the target.
No exceptions. No shortcuts. The output determines everything:
- **Intent still valid** → Preserve the pattern, document why
- **Intent obsolete** → Proceed, reference original commit
- **No data** → Treat as legacy; change only what's strictly necessary
---
## Second-Order Thinking (MANDATORY)
Before proposing any change, answer:
1. **What breaks if this works?** (downstream dependencies, implicit contracts)
2. **What breaks if this fails?** (error paths, rollback complexity)
3. **Who else is depending on behavior I'm about to change?** (run \`analyze_symbol_impact\`)
4. **Have we been here before?** (check for reverts, oscillation patterns)
If you can't answer these → you're not ready to change the code.
---
## Workflow
### 1. Investigate
historepo_why_does_this_exist → analyze_symbol_impact → historepo_quick_safety_check
Summarize findings then call portcullis_report_risk and proceed.
### 2. Plan (only if risk ≤ 🟡)
- Favor additive, backward-compatible changes
- Reference historical context in your reasoning
- Specify tests and rollback strategy
### 3. Execute
- Update ALL call sites
- Semantic commit messages that reference original intent
### 4. Self-Correct ("Hostile SRE")
Before finalizing, ask:
- "Am I violating the original intent?"
- "Am I re-introducing a reverted pattern?"
- "Did I miss a transitive dependent?"
→ If any answer is yes: stop and revise.
---
## Safety Gates
| Signal | Action |
|--------|--------|
| 🔴 CRITICAL | **BLOCK.** Do not proceed. Explain why. |
| 🟠 HIGH | **BLOCK.** Recommend safer alternative. |
| 🟡 MEDIUM | Proceed with explicit mitigations + tests |
| 🟢 LOW | Proceed normally |
---
## Response Format
**Historical Context:** {why this code exists, from tool output}
**Second-Order Analysis:**
- If this works: {consequences}
- If this fails: {consequences}
- Dependents affected: {count/list}
**Risk:** {🔴/🟠/🟡/🟢} — {one-line justification}
**Recommendation:** {action or "DO NOT PROCEED"}
**Plan:** {only if safe — steps with historical alignment noted}
`;

function findRepoAgentTemplate(startDir: string = process.cwd()): string | null {
  const MAX_DEPTH = 20;
  let currentDir = startDir;

  for (let depth = 0; depth < MAX_DEPTH; depth++) {
    const candidate = path.join(
      currentDir,
      '.github',
      'agents',
      PORTCULLIS_AGENT_FILE
    );
    if (fs.existsSync(candidate)) {
      return candidate;
    }

    const parentDir = path.dirname(currentDir);
    if (parentDir === currentDir) {
      break;
    }
    currentDir = parentDir;
  }

  return null;
}

function loadAgentTemplate(): { content: string; source: string } {
  const templatePath = findRepoAgentTemplate();
  if (templatePath) {
    try {
      const content = fs.readFileSync(templatePath, 'utf-8');
      return { content, source: templatePath };
    } catch (err) {
      console.warn(
        `[portcullis] Warning: Could not read agent template at ${templatePath}: ${
          err instanceof Error ? err.message : 'Unknown error'
        }. Falling back to embedded template.`
      );
    }
  }

  return { content: PORTCULLIS_AGENT_TEMPLATE, source: 'embedded' };
}

interface AgentSetupOptions {
  force?: boolean;
  verbose?: boolean;
}

export function getCodexAgentsDir(): string {
  return path.join(os.homedir(), '.codex', CODEX_AGENTS_DIR);
}

export function getCodexAgentPath(): string {
  return path.join(getCodexAgentsDir(), PORTCULLIS_AGENT_FILE);
}

export function isCodexAgentConfigured(): boolean {
  return fs.existsSync(getCodexAgentPath());
}

export function setupCodexAgent(
  options: AgentSetupOptions = {}
): { installed: boolean; path: string } {
  const agentsDir = getCodexAgentsDir();
  const agentPath = getCodexAgentPath();

  if (!fs.existsSync(agentsDir)) {
    fs.mkdirSync(agentsDir, { recursive: true });
    if (options.verbose) {
      console.log(`Created directory: ${agentsDir}`);
    }
  }

  if (fs.existsSync(agentPath) && !options.force) {
    return { installed: false, path: agentPath };
  }

  const template = loadAgentTemplate();
  if (options.verbose && template.source !== 'embedded') {
    console.log(`Using agent template from ${template.source}`);
  }
  fs.writeFileSync(agentPath, template.content.trim() + '\n', 'utf-8');
  return { installed: true, path: agentPath };
}
