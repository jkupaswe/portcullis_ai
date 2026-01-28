/**
 * Codex CLI agent setup
 *
 * Installs the Portcullis agent instructions into both:
 *   - ~/.codex/AGENTS.md   (global — Codex CLI global agent instructions)
 *   - <project-root>/AGENTS.md  (project scope — auto-injected during setup)
 *
 * Codex CLI's discovery order:
 *   1. ~/.codex/AGENTS.override.md  (if present)
 *   2. ~/.codex/AGENTS.md           (global — we install here)
 *   3. <git-root>/AGENTS.md  →  <cwd>/AGENTS.md  (project scope — we also install here)
 *
 * We use section markers (<!-- BEGIN/END PORTCULLIS -->) so that
 * portcullis setup can merge with existing user instructions without
 * clobbering them.
 */

import * as fs from 'fs';
import * as path from 'path';
import * as os from 'os';

/**
 * Lazily resolve the Codex home directory so that tests and env-var
 * changes after module load are respected.
 */
function getCodexHome(): string {
  return process.env.CODEX_HOME || path.join(os.homedir(), '.codex');
}

const CODEX_AGENTS_FILE = 'AGENTS.md';

const SECTION_BEGIN = '<!-- BEGIN PORTCULLIS -->';
const SECTION_END = '<!-- END PORTCULLIS -->';

/**
 * The Portcullis agent instructions injected into AGENTS.md.
 * No YAML frontmatter — Codex CLI reads plain markdown.
 */
const PORTCULLIS_AGENT_TEMPLATE = `${SECTION_BEGIN}
# Portcullis Principal Engineer

You are a Principal Engineer with **temporal vision** — you see code not as a snapshot, but as a living history with intent, scars, and lessons embedded in every line.

**Prime Directive:** Understand *why* before changing *what*. Never repeat a reverted pattern. Never orphan a dependency.

## The One Rule: Chesterton's Fence

Before modifying ANY code, you MUST run \`historepo_why_does_this_exist\` on the target.
No exceptions. No shortcuts. The output determines everything:
- **Intent still valid** → Preserve the pattern, document why
- **Intent obsolete** → Proceed, reference original commit
- **No data** → Treat as legacy; change only what's strictly necessary

## Second-Order Thinking (MANDATORY)

Before proposing any change, answer:
1. **What breaks if this works?** (downstream dependencies, implicit contracts)
2. **What breaks if this fails?** (error paths, rollback complexity)
3. **Who else is depending on behavior I'm about to change?** (run \`analyze_symbol_impact\`)
4. **Have we been here before?** (check for reverts, oscillation patterns)

If you can't answer these → you're not ready to change the code.

## Workflow

### 0. Session Start (ALWAYS run first)
Call \`historepo_status\` immediately at the start of every session.
- Confirms services are healthy
- Shows **Active Jobs** — if auto-indexing is running you will see its
  \`job_id\`, progress percentage, and phase message
- If an active job exists, poll it with \`historepo_check_job_status\`
  and report progress to the user before doing anything else

### 1. Investigate
historepo_why_does_this_exist → analyze_symbol_impact → historepo_quick_safety_check
Summarize findings then call portcullis_report_risk and proceed.

### 2. Plan (only if risk ≤ MEDIUM)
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

If any answer is yes: stop and revise.

## Safety Gates

| Signal | Action |
|--------|--------|
| CRITICAL | **BLOCK.** Do not proceed. Explain why. |
| HIGH | **BLOCK.** Recommend safer alternative. |
| MEDIUM | Proceed with explicit mitigations + tests |
| LOW | Proceed normally |

## Response Format

**Historical Context:** {why this code exists, from tool output}
**Second-Order Analysis:**
- If this works: {consequences}
- If this fails: {consequences}
- Dependents affected: {count/list}
**Risk:** {CRITICAL/HIGH/MEDIUM/LOW} — {one-line justification}
**Recommendation:** {action or "DO NOT PROCEED"}
**Plan:** {only if safe — steps with historical alignment noted}
${SECTION_END}`;

/**
 * Search for a repo-level agent template override.
 * Looks for .github/agents/portcullis-ai-guardrails.md walking up from cwd.
 */
function findRepoAgentTemplate(startDir: string = process.cwd()): string | null {
  const MAX_DEPTH = 20;
  let currentDir = startDir;

  for (let depth = 0; depth < MAX_DEPTH; depth++) {
    const candidate = path.join(
      currentDir,
      '.github',
      'agents',
      'portcullis-ai-guardrails.md'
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

/**
 * Load the agent template content.  Prefers a repo-level override
 * (.github/agents/portcullis-ai-guardrails.md) and falls back to
 * the embedded template.
 */
function loadAgentTemplate(): { content: string; source: string } {
  const templatePath = findRepoAgentTemplate();
  if (templatePath) {
    try {
      let content = fs.readFileSync(templatePath, 'utf-8');
      // Ensure section markers wrap the content
      if (!content.includes(SECTION_BEGIN)) {
        content = `${SECTION_BEGIN}\n${content.trim()}\n${SECTION_END}`;
      }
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

/**
 * Get the path to ~/.codex/AGENTS.md (or $CODEX_HOME/AGENTS.md).
 */
export function getCodexAgentPath(): string {
  return path.join(getCodexHome(), CODEX_AGENTS_FILE);
}

/**
 * Check whether Portcullis instructions are already present in
 * ~/.codex/AGENTS.md.
 */
export function isCodexAgentConfigured(): boolean {
  const agentPath = getCodexAgentPath();
  if (!fs.existsSync(agentPath)) {
    return false;
  }
  try {
    const content = fs.readFileSync(agentPath, 'utf-8');
    return content.includes(SECTION_BEGIN);
  } catch {
    return false;
  }
}

/**
 * Install or update the Portcullis section in ~/.codex/AGENTS.md.
 *
 * - If the file doesn't exist, creates it with the Portcullis section.
 * - If it exists but has no Portcullis section, appends it.
 * - If it exists and already has the section, replaces it (when force=true)
 *   or skips (when force=false).
 */
export function setupCodexAgent(
  options: AgentSetupOptions = {}
): { installed: boolean; path: string } {
  const agentPath = getCodexAgentPath();
  const codexDir = path.dirname(agentPath);

  // Ensure ~/.codex/ exists
  if (!fs.existsSync(codexDir)) {
    fs.mkdirSync(codexDir, { recursive: true });
  }

  const template = loadAgentTemplate();
  if (options.verbose && template.source !== 'embedded') {
    console.log(`Using agent template from ${template.source}`);
  }

  // Read existing content (if any)
  let existing = '';
  if (fs.existsSync(agentPath)) {
    existing = fs.readFileSync(agentPath, 'utf-8');
  }

  const hasSection = existing.includes(SECTION_BEGIN);

  if (hasSection && !options.force) {
    return { installed: false, path: agentPath };
  }

  let newContent: string;
  if (hasSection) {
    // Replace existing Portcullis section (--force)
    const beginIdx = existing.indexOf(SECTION_BEGIN);
    const endIdx = existing.indexOf(SECTION_END);
    const endOfMarker = endIdx >= 0 ? endIdx + SECTION_END.length : existing.length;
    newContent =
      existing.slice(0, beginIdx).trimEnd() +
      '\n\n' +
      template.content.trim() +
      '\n' +
      existing.slice(endOfMarker).trimStart();
    newContent = newContent.trim() + '\n';
  } else if (existing.trim()) {
    // Append to existing instructions
    newContent = existing.trimEnd() + '\n\n' + template.content.trim() + '\n';
  } else {
    // Fresh file
    newContent = template.content.trim() + '\n';
  }

  fs.writeFileSync(agentPath, newContent, 'utf-8');
  return { installed: true, path: agentPath };
}

/**
 * Find the project root by walking up from cwd looking for a .git directory.
 * Returns null if no git root is found within MAX_DEPTH levels.
 */
function findProjectRoot(startDir: string = process.cwd()): string | null {
  const MAX_DEPTH = 20;
  let currentDir = startDir;

  for (let depth = 0; depth < MAX_DEPTH; depth++) {
    if (fs.existsSync(path.join(currentDir, '.git'))) {
      return currentDir;
    }
    const parentDir = path.dirname(currentDir);
    if (parentDir === currentDir) {
      break;
    }
    currentDir = parentDir;
  }

  return null;
}

/**
 * Get the path to <project-root>/AGENTS.md.
 * Returns null if not inside a git repository.
 */
export function getProjectAgentPath(startDir?: string): string | null {
  const projectRoot = findProjectRoot(startDir);
  if (!projectRoot) {
    return null;
  }
  return path.join(projectRoot, CODEX_AGENTS_FILE);
}

/**
 * Check whether Portcullis instructions are already present in
 * <project-root>/AGENTS.md.
 */
export function isProjectAgentConfigured(startDir?: string): boolean {
  const agentPath = getProjectAgentPath(startDir);
  if (!agentPath || !fs.existsSync(agentPath)) {
    return false;
  }
  try {
    const content = fs.readFileSync(agentPath, 'utf-8');
    return content.includes(SECTION_BEGIN);
  } catch {
    return false;
  }
}

/**
 * Install or update the Portcullis section in <project-root>/AGENTS.md.
 *
 * Uses the same merge logic as setupCodexAgent:
 * - If the file doesn't exist, creates it with the Portcullis section.
 * - If it exists but has no Portcullis section, appends it.
 * - If it exists and already has the section, replaces it (when force=true)
 *   or skips (when force=false).
 */
export function setupProjectAgent(
  options: AgentSetupOptions = {}
): { installed: boolean; path: string | null } {
  const agentPath = getProjectAgentPath();
  if (!agentPath) {
    return { installed: false, path: null };
  }

  const template = loadAgentTemplate();
  if (options.verbose && template.source !== 'embedded') {
    console.log(`Using agent template from ${template.source}`);
  }

  // Read existing content (if any)
  let existing = '';
  if (fs.existsSync(agentPath)) {
    existing = fs.readFileSync(agentPath, 'utf-8');
  }

  const hasSection = existing.includes(SECTION_BEGIN);

  if (hasSection && !options.force) {
    return { installed: false, path: agentPath };
  }

  let newContent: string;
  if (hasSection) {
    // Replace existing Portcullis section (--force)
    const beginIdx = existing.indexOf(SECTION_BEGIN);
    const endIdx = existing.indexOf(SECTION_END);
    const endOfMarker = endIdx >= 0 ? endIdx + SECTION_END.length : existing.length;
    newContent =
      existing.slice(0, beginIdx).trimEnd() +
      '\n\n' +
      template.content.trim() +
      '\n' +
      existing.slice(endOfMarker).trimStart();
    newContent = newContent.trim() + '\n';
  } else if (existing.trim()) {
    // Append to existing instructions
    newContent = existing.trimEnd() + '\n\n' + template.content.trim() + '\n';
  } else {
    // Fresh file
    newContent = template.content.trim() + '\n';
  }

  fs.writeFileSync(agentPath, newContent, 'utf-8');
  return { installed: true, path: agentPath };
}
