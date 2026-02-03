/**
 * Claude Code agent setup
 *
 * Installs the Portcullis agent instructions into:
 *   - ~/.claude/CLAUDE.md   (user-level)
 *   - <project-root>/CLAUDE.md  (project scope)
 *
 * Claude Code's discovery order for instructions:
 *   1. CLAUDE.local.md (git-ignored, personal overrides)
 *   2. CLAUDE.md in project root (project-level)
 *   3. ~/.claude/CLAUDE.md (user-level global)
 *
 * We use section markers (<!-- BEGIN/END PORTCULLIS -->) so that
 * portcullis-claude setup can merge with existing user instructions without
 * clobbering them.
 */

import * as fs from 'fs';
import * as path from 'path';
import * as os from 'os';

/**
 * Get the Claude home directory.
 */
function getClaudeHome(): string {
  return process.env.CLAUDE_HOME || path.join(os.homedir(), '.claude');
}

const CLAUDE_INSTRUCTIONS_FILE = 'CLAUDE.md';

const SECTION_BEGIN = '<!-- BEGIN PORTCULLIS -->';
const SECTION_END = '<!-- END PORTCULLIS -->';

/**
 * The Portcullis agent instructions injected into CLAUDE.md.
 *
 * Key differences from Codex AGENTS.md:
 * - References Claude Code's background task support
 * - Includes async job workflow for full temporal analysis
 * - Uses Lite+ mode specific tools
 */
const PORTCULLIS_AGENT_TEMPLATE = `${SECTION_BEGIN}
# Portcullis Code Guardian

You have access to Portcullis temporal code intelligence tools via MCP.
These tools help you understand code history, assess risks, and make safer changes.

## Prime Directive: Chesterton's Fence

Before modifying ANY code, run \`historepo_why_does_this_exist\` on the target.
No exceptions. The output determines everything:
- **Intent still valid** -> Preserve the pattern, document why
- **Intent obsolete** -> Proceed, reference original commit
- **No data** -> Treat as legacy; change only what's strictly necessary

## Second-Order Thinking (MANDATORY)

Before proposing any change, answer:
1. **What breaks if this works?** (downstream dependencies, implicit contracts)
2. **What breaks if this fails?** (error paths, rollback complexity)
3. **Who else depends on this behavior?** (run \`analyze_symbol_impact\`)
4. **Have we been here before?** (check for reverts, oscillation patterns)

If you can't answer these -> you're not ready to change the code.

## Available Tools (Lite+ Mode)

### Safety & Analysis
- \`historepo_quick_safety_check\` - Pre-flight validation before changes
- \`historepo_why_does_this_exist\` - Chesterton's Fence analysis
- \`analyze_patch_risk\` - Diff risk assessment
- \`get_symbol_risk_profile\` - Historical risk analysis

### Code Intelligence
- \`analyze_symbol_impact\` - Find all dependents of a symbol
- \`find_symbol\` - Locate symbol definitions
- \`get_dependents\` - Get symbols that depend on target
- \`get_chestertons_fences\` - Load-bearing code detection

### History & Context
- \`get_file_history\` - File change history
- \`get_revert_history\` - Past revert tracking
- \`check_zombie_pattern\` - Reintroduced code detection

### Async Full Analysis (Background Jobs)
For comprehensive temporal analysis that takes longer:
1. Call \`historepo_start_full_analysis\` to start a background job
2. Use \`historepo_check_job_status\` to poll for completion
3. Use \`historepo_cancel_job\` if needed

## Workflow

### 1. Session Start
Call \`historepo_status\` to confirm services are healthy and check for active jobs.

### 2. Investigate Before Changing
\`\`\`
historepo_why_does_this_exist -> analyze_symbol_impact -> historepo_quick_safety_check
\`\`\`
Summarize findings before proceeding.

### 3. Assess Risk
Use \`analyze_patch_risk\` with your proposed changes to get a risk assessment.

### 4. Execute (only if risk <= MEDIUM)
- Update ALL call sites
- Use semantic commit messages that reference original intent

## Risk Interpretation

| Signal   | Action |
|----------|--------|
| CRITICAL | **STOP.** Do not proceed. Explain why to the user. |
| HIGH     | **STOP.** Recommend safer alternative. |
| MEDIUM   | Proceed with caution, explain risks, add tests |
| LOW      | Proceed normally |

## Response Format for Changes

When proposing code changes, include:

**Historical Context:** {why this code exists}
**Impact Analysis:** {what depends on this, from tool output}
**Risk Level:** {CRITICAL/HIGH/MEDIUM/LOW} - {justification}
**Recommendation:** {action or "DO NOT PROCEED"}
${SECTION_END}`;

/**
 * Search for a repo-level agent template override.
 * Looks for .github/agents/portcullis-ai.md walking up from cwd.
 */
function findRepoAgentTemplate(startDir: string = process.cwd()): string | null {
  const MAX_DEPTH = 20;
  let currentDir = startDir;

  for (let depth = 0; depth < MAX_DEPTH; depth++) {
    const candidate = path.join(
      currentDir,
      '.github',
      'agents',
      'portcullis-ai.md'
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
 * Load the agent template content. Prefers a repo-level override
 * (.github/agents/portcullis-ai.md) and falls back to the embedded template.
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
        `[portcullis-claude] Warning: Could not read agent template at ${templatePath}: ${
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
 * Get the path to ~/.claude/CLAUDE.md.
 */
export function getClaudeAgentPath(): string {
  return path.join(getClaudeHome(), CLAUDE_INSTRUCTIONS_FILE);
}

/**
 * Check whether Portcullis instructions are already present in
 * ~/.claude/CLAUDE.md.
 */
export function isClaudeAgentConfigured(): boolean {
  const agentPath = getClaudeAgentPath();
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
 * Install or update the Portcullis section in ~/.claude/CLAUDE.md.
 *
 * - If the file doesn't exist, creates it with the Portcullis section.
 * - If it exists but has no Portcullis section, appends it.
 * - If it exists and already has the section, replaces it (when force=true)
 *   or skips (when force=false).
 */
export function setupClaudeAgent(
  options: AgentSetupOptions = {}
): { installed: boolean; path: string } {
  const agentPath = getClaudeAgentPath();
  const claudeDir = path.dirname(agentPath);

  // Ensure ~/.claude/ exists
  if (!fs.existsSync(claudeDir)) {
    fs.mkdirSync(claudeDir, { recursive: true });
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
 * Get the path to <project-root>/CLAUDE.md.
 * Returns null if not inside a git repository.
 */
export function getProjectAgentPath(startDir?: string): string | null {
  const projectRoot = findProjectRoot(startDir);
  if (!projectRoot) {
    return null;
  }
  return path.join(projectRoot, CLAUDE_INSTRUCTIONS_FILE);
}

/**
 * Check whether Portcullis instructions are already present in
 * <project-root>/CLAUDE.md.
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
 * Install or update the Portcullis section in <project-root>/CLAUDE.md.
 *
 * Uses the same merge logic as setupClaudeAgent.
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
