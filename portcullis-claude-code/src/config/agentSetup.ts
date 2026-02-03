/**
 * CLAUDE.md Agent Setup
 *
 * Manages Portcullis agent instructions for Claude Code.
 * Claude Code reads CLAUDE.md files for project-specific instructions.
 */

import * as fs from 'fs';
import * as path from 'path';
import { SetupOptions, AgentSetupResult } from '../types/index.js';

// ============================================================================
// Section Markers
// ============================================================================

const BEGIN_MARKER = '<!-- BEGIN PORTCULLIS -->';
const END_MARKER = '<!-- END PORTCULLIS -->';

// ============================================================================
// Agent Template
// ============================================================================

/**
 * Portcullis agent instructions for Claude Code
 *
 * This template defines how Claude should use Portcullis tools
 * for code safety analysis in Hybrid Mode.
 */
const PORTCULLIS_AGENT_TEMPLATE = `${BEGIN_MARKER}
## Portcullis AI Code Guardian

You have access to **Portcullis AI** temporal code intelligence tools via MCP.
These tools help you understand code history and make safer changes.

### Prime Directive

> **"Understand *why* before changing *what*"**

Before modifying any code, you must understand its history and purpose.
Code that seems unnecessary often exists for critical reasons discovered through pain.

### Required Workflow

#### Before ANY Code Modification:

1. **Understand Context**
   \`\`\`
   historepo_why_does_this_exist(file_path, symbol_name?)
   \`\`\`
   - Identifies Chesterton's Fences (code added for non-obvious reasons)
   - Detects if removal was previously attempted and reverted
   - Shows defensive patterns and bug fix history

2. **Check Safety**
   \`\`\`
   historepo_quick_safety_check(file_path, change_type)
   \`\`\`
   - change_type: "additive" | "modification" | "deletion" | "refactor" | "query"
   - Returns risk level and specific warnings

3. **Assess Impact**
   \`\`\`
   analyze_symbol_impact(symbol_name, file_path)
   \`\`\`
   - Shows direct and transitive dependents
   - Identifies affected files

### Safety Gates

| Risk Level | Symbol | Action Required |
|------------|--------|-----------------|
| CRITICAL   | 🔴     | **STOP.** Do not proceed without explicit user approval. |
| HIGH       | 🟠     | **PAUSE.** Explain risks and recommend safer alternatives. |
| MEDIUM     | 🟡     | **CAUTION.** Proceed with additional tests and safeguards. |
| LOW        | 🟢     | **PROCEED.** Apply standard best practices. |
| NONE       | ⚪     | **PROCEED.** No special precautions needed. |

### Background Analysis (Optional)

For comprehensive temporal analysis, start a background job:

\`\`\`
historepo_start_full_analysis(max_commits=100)
→ Returns: job_id

historepo_check_job_status(job_id)
→ Returns: state, progress, result
\`\`\`

Once complete, you can use temporal tools:
- \`get_symbol_evolution\` - Track how a symbol changed over time
- \`get_breaking_changes_since\` - Find breaking changes since a commit
- \`historepo_architecture_audit\` - Full repository analysis

### Two-Phase Impact Search

For comprehensive impact analysis, use the two-phase approach:

**Phase 1: Get search patterns**
\`\`\`
historepo_search_then_impact(symbol_name, file_path, phase=1)
→ Returns: regex patterns for IDE search
\`\`\`

**Phase 2: Combine results**
\`\`\`
historepo_search_then_impact(
  symbol_name, file_path, phase=2,
  ide_search_results="<your search results>"
)
→ Returns: complete impact analysis
\`\`\`

### Key Signals to Watch For

1. **Zombie Code** - Code deleted then re-added (probably necessary)
2. **Oscillation** - Code repeatedly modified back and forth (controversial)
3. **Chesterton's Fence** - Defensive code with non-obvious purpose
4. **Revert History** - Previous attempts to change this failed
5. **High Coupling** - Changes here require changes elsewhere

### Timeout Handling

- **Immediate tools** (< 30s): Safe to use directly
- **Async jobs**: Return immediately with job_id, poll for results
- If a tool times out, retry once or use a simpler alternative

### Self-Correction Protocol

If Portcullis identifies a risk you missed:
1. Acknowledge the signal
2. Re-evaluate your approach
3. Propose a safer alternative
4. Get explicit approval before proceeding with risky changes

${END_MARKER}`;

// ============================================================================
// Path Resolution
// ============================================================================

/**
 * Find the git repository root
 */
function findGitRoot(startDir?: string): string | null {
  let dir = startDir || process.cwd();
  const maxLevels = 20;

  for (let i = 0; i < maxLevels; i++) {
    if (fs.existsSync(path.join(dir, '.git'))) {
      return dir;
    }
    const parent = path.dirname(dir);
    if (parent === dir) break;
    dir = parent;
  }

  return null;
}

/**
 * Get the path to project CLAUDE.md
 */
export function getProjectAgentPath(startDir?: string): string | null {
  const gitRoot = findGitRoot(startDir);
  return gitRoot ? path.join(gitRoot, 'CLAUDE.md') : null;
}

// ============================================================================
// Configuration Checking
// ============================================================================

/**
 * Check if Portcullis section exists in a file
 */
function hasPortcullisSection(filePath: string): boolean {
  if (!fs.existsSync(filePath)) {
    return false;
  }

  try {
    const content = fs.readFileSync(filePath, 'utf-8');
    return content.includes(BEGIN_MARKER);
  } catch {
    return false;
  }
}

/**
 * Remove Portcullis section from content
 */
function removePortcullisSection(content: string): string {
  const startIdx = content.indexOf(BEGIN_MARKER);
  const endIdx = content.indexOf(END_MARKER);

  if (startIdx === -1 || endIdx === -1 || endIdx <= startIdx) {
    return content;
  }

  // Remove section and any extra newlines
  const before = content.substring(0, startIdx).trimEnd();
  const after = content.substring(endIdx + END_MARKER.length).trimStart();

  if (before && after) {
    return before + '\n\n' + after;
  }
  return before || after;
}

// ============================================================================
// Agent Setup
// ============================================================================

/**
 * Get the agent template (check for repo-level override)
 */
function getAgentTemplate(gitRoot?: string): string {
  if (gitRoot) {
    // Check for repo-level override
    const overridePath = path.join(gitRoot, '.github', 'agents', 'portcullis-ai-guardrails.md');
    if (fs.existsSync(overridePath)) {
      try {
        const content = fs.readFileSync(overridePath, 'utf-8');
        // Wrap in markers if not present
        if (!content.includes(BEGIN_MARKER)) {
          return `${BEGIN_MARKER}\n${content}\n${END_MARKER}`;
        }
        return content;
      } catch {
        // Fall back to default template
      }
    }
  }

  return PORTCULLIS_AGENT_TEMPLATE;
}

/**
 * Setup CLAUDE.md agent instructions
 */
export function setupClaudeAgent(options: SetupOptions = {}): AgentSetupResult {
  // For Claude Code, we only use project-level CLAUDE.md
  // (unlike Codex which has both global and project AGENTS.md)
  return setupProjectAgent(options);
}

/**
 * Setup project-level CLAUDE.md agent instructions
 */
export function setupProjectAgent(options: SetupOptions = {}): AgentSetupResult {
  const agentPath = getProjectAgentPath();

  if (!agentPath) {
    return {
      installed: false,
      path: null,
      error: 'Not in a git repository',
    };
  }

  const gitRoot = findGitRoot();
  const template = getAgentTemplate(gitRoot || undefined);

  // Check if file exists
  if (fs.existsSync(agentPath)) {
    const hasSection = hasPortcullisSection(agentPath);

    if (hasSection && !options.force) {
      return {
        installed: false,
        path: agentPath,
      };
    }

    // Read existing content
    let content = fs.readFileSync(agentPath, 'utf-8');

    // Remove existing section if force mode
    if (hasSection && options.force) {
      content = removePortcullisSection(content);
    }

    // Append new section
    const newContent = content.trim() + '\n\n' + template + '\n';
    fs.writeFileSync(agentPath, newContent, 'utf-8');

    return {
      installed: true,
      path: agentPath,
    };
  }

  // Create new file with template
  fs.writeFileSync(agentPath, template + '\n', 'utf-8');

  return {
    installed: true,
    path: agentPath,
  };
}

/**
 * Remove Portcullis section from CLAUDE.md
 */
export function removeAgentInstructions(agentPath: string): boolean {
  if (!fs.existsSync(agentPath)) {
    return false;
  }

  if (!hasPortcullisSection(agentPath)) {
    return false;
  }

  const content = fs.readFileSync(agentPath, 'utf-8');
  const newContent = removePortcullisSection(content);

  if (newContent.trim() === '') {
    // File would be empty, delete it
    fs.unlinkSync(agentPath);
  } else {
    fs.writeFileSync(agentPath, newContent, 'utf-8');
  }

  return true;
}
