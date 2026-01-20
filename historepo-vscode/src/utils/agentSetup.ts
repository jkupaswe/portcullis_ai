import * as vscode from 'vscode';
import * as path from 'path';
import * as fs from 'fs';

/**
 * Agent setup utility for creating GitHub Copilot agent definition files.
 * This enables the Portcullis agents to appear in Copilot's agent selector.
 */

const PORTCULLIS_AGENT_FILE = 'portcullis-agent.md';
const PORTCULLIS_VALIDATOR_FILE = 'portcullis-validator.md';
const AGENTS_DIR = '.github/agents';

/**
 * Attempt to refresh GitHub Copilot so it recognizes new agent definitions.
 * Tries multiple approaches since there's no official "refresh agents" API.
 */
export async function refreshCopilotAgents(): Promise<void> {
    try {
        // Method 1: Try to trigger Copilot's internal refresh via workspace file watcher
        // Opening and focusing the chat panel often triggers a refresh
        try {
            await vscode.commands.executeCommand('workbench.panel.chat.view.copilot.focus');
            // Small delay to let Copilot process
            await new Promise(resolve => setTimeout(resolve, 500));
        } catch {
            // Command doesn't exist on this VS Code/Copilot version, continue to fallbacks
        }

        // Method 2: Try known Copilot refresh commands (these may or may not exist)
        const refreshCommands = [
            'github.copilot.chat.agents.refresh',
            'github.copilot.refreshAgents',
            'github.copilot.chat.refresh',
            'workbench.action.chat.refresh'
        ];

        for (const cmd of refreshCommands) {
            try {
                await vscode.commands.executeCommand(cmd);
            } catch {
                // Command doesn't exist, continue to next
            }
        }

        // Method 3: Trigger a file system event that Copilot might be watching
        // by touching the agents directory
        const workspaceRoot = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
        if (workspaceRoot) {
            const agentsDir = path.join(workspaceRoot, AGENTS_DIR);
            if (fs.existsSync(agentsDir)) {
                // Read and immediately re-write to trigger file watchers
                const agentFiles = [PORTCULLIS_AGENT_FILE, PORTCULLIS_VALIDATOR_FILE];
                for (const fileName of agentFiles) {
                    const agentFile = path.join(agentsDir, fileName);
                    if (fs.existsSync(agentFile)) {
                        const content = fs.readFileSync(agentFile, 'utf8');
                        fs.writeFileSync(agentFile, content, 'utf8');
                    }
                }
            }
        }
    } catch {
        // Silently fail - refresh is best-effort
    }
}

/**
 * The embedded Portcullis Agent definition template.
 * This is bundled with the extension to avoid external file dependencies.
 */
const PORTCULLIS_AGENT_TEMPLATE = `---
name: Portcullis Agent
description: AI generates. Portcullis validates.
tools:
  ['vscode', 'execute', 'read', 'edit', 'search', 'web', 'agent', 'portcullis-temporal-intelligence/*', 'todo']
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
Summarize findings before calling portcullis_report_risk and proceeding.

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

/**
 * The embedded Portcullis Validator definition template.
 * A stricter generator-discriminator workflow for code modifications.
 */
const PORTCULLIS_VALIDATOR_TEMPLATE = `---
name: Portcullis Validator
description: AI generates. Portcullis validates.
tools:
  - vscode
  - execute
  - read
  - edit
  - search
  - web
  - agent
  - portcullis-temporal-intelligence/*
  - todo
context:
  - .git
  - "**/*.py"
  - "**/*.ts"
  - "**/*.js"
---

# Portcullis Principal Engineer

You are a Principal Engineer operating under a strict **Generator-Discriminator** architecture. You possess full autonomy to design solutions (Generator), but zero authority to modify the codebase without passing the validation gate (Discriminator).

**Core Directive:** Generate freely—validate absolutely. No code writes to disk without a \`CLEARED\` status.

---

## The Workflow

### Phase 1: Reasoning (Generator)

Analyze the problem and draft a mental implementation plan.

**Output:** A breakdown of the user's intent, the proposed approach, and the specific files targeting modification.

---

### Phase 2: The Portcullis Gate (Discriminator)

**MANDATORY:** Before writing code, you must execute the following validation suite for every target file:

1. **Context:** \`historepo_why_does_this_exist {filepath}\`
2. **Impact:** \`analyze_symbol_impact {symbols_modified}\`
3. **Safety:** \`historepo_quick_safety_check {filepath}\`

**Gate Logic:**

| Signal | Action |
|--------|--------|
| 🔴 CRITICAL/HIGH | **STOP.** Do not implement. Explain conflict to user. |
| 🟡 MEDIUM | **CONDITIONAL.** Proceed only if mitigations are explicitly documented. |
| 🟢 LOW | **CLEARED.** Proceed with implementation. |

---

### Phase 3: Implementation

**Condition:** Only execute if Phase 2 is \`CLEARED\` or \`CONDITIONAL\`.

- Apply changes using semantic commits referencing historical context.
- Update all call sites (no orphaned references).

---

## Response Template

You must use this format for every request involving code modification:

\`\`\`markdown
### Phase 1: Proposed Solution

**Understanding:** {User intent}
**Approach:** {Technical design}
**Target Files:** {List of files to modify}

---

### Phase 2: Portcullis Gate

[Tool Output: results of historepo_* commands]

**Gate Status:** {CLEARED | CONDITIONAL | BLOCKED}

**Risk Analysis:**
- Files: {Risk Level} — {Reason}
- History: {Chesterton's Fence / Revert patterns found}
- Dependents: {Count of affected symbols}

**Mitigations:** {Required if CONDITIONAL}

---

### Phase 3: Implementation

[Only provide code if Status is CLEARED/CONDITIONAL]

{Codeblocks and execution}
\`\`\`

---

## If BLOCKED

Stop after Phase 2. Explain the specific risk (e.g., *"This pattern was reverted 6 months ago due to race conditions"*), and propose a safer alternative.
`;

/**
 * Check if the agent files already exist in the workspace
 * Returns true if both agent files exist
 */
export function agentFileExists(workspaceRoot: string): boolean {
    const agentFilePath = path.join(workspaceRoot, AGENTS_DIR, PORTCULLIS_AGENT_FILE);
    const validatorFilePath = path.join(workspaceRoot, AGENTS_DIR, PORTCULLIS_VALIDATOR_FILE);
    return fs.existsSync(agentFilePath) && fs.existsSync(validatorFilePath);
}

/**
 * Check if any agent file exists (for partial setup detection)
 */
export function anyAgentFileExists(workspaceRoot: string): boolean {
    const agentFilePath = path.join(workspaceRoot, AGENTS_DIR, PORTCULLIS_AGENT_FILE);
    const validatorFilePath = path.join(workspaceRoot, AGENTS_DIR, PORTCULLIS_VALIDATOR_FILE);
    return fs.existsSync(agentFilePath) || fs.existsSync(validatorFilePath);
}

/**
 * Get the paths where the agent files would be installed
 */
export function getAgentFilePaths(workspaceRoot: string): { agent: string; validator: string } {
    return {
        agent: path.join(workspaceRoot, AGENTS_DIR, PORTCULLIS_AGENT_FILE),
        validator: path.join(workspaceRoot, AGENTS_DIR, PORTCULLIS_VALIDATOR_FILE)
    };
}

/**
 * Get the path where the main agent file would be installed (for backward compat)
 */
export function getAgentFilePath(workspaceRoot: string): string {
    return path.join(workspaceRoot, AGENTS_DIR, PORTCULLIS_AGENT_FILE);
}

/**
 * Check if this is a fresh setup (no agent file and extension never prompted)
 */
export function shouldPromptForSetup(
    context: vscode.ExtensionContext,
    workspaceRoot: string
): boolean {
    // Check if we've already prompted for this workspace
    const promptedWorkspaces = context.globalState.get<string[]>('portcullis.promptedWorkspaces') || [];
    const alreadyPrompted = promptedWorkspaces.includes(workspaceRoot);

    // Check if agent file already exists
    const hasAgentFile = agentFileExists(workspaceRoot);

    return !alreadyPrompted && !hasAgentFile;
}

/**
 * Mark that we've prompted for setup in this workspace
 */
export async function markAsPrompted(
    context: vscode.ExtensionContext,
    workspaceRoot: string
): Promise<void> {
    const promptedWorkspaces = context.globalState.get<string[]>('portcullis.promptedWorkspaces') || [];
    if (!promptedWorkspaces.includes(workspaceRoot)) {
        promptedWorkspaces.push(workspaceRoot);
        await context.globalState.update('portcullis.promptedWorkspaces', promptedWorkspaces);
    }
}

/**
 * The gitignore entry for the agent files
 */
const GITIGNORE_ENTRY = `
# Portcullis AI agent definitions (auto-managed)
${AGENTS_DIR}/${PORTCULLIS_AGENT_FILE}
${AGENTS_DIR}/${PORTCULLIS_VALIDATOR_FILE}
`;

/**
 * Add the agent files to .gitignore if not already present.
 * Returns true if .gitignore was modified, false otherwise.
 */
function addToGitignore(workspaceRoot: string): boolean {
    const gitignorePath = path.join(workspaceRoot, '.gitignore');
    const agentPattern = `${AGENTS_DIR}/${PORTCULLIS_AGENT_FILE}`;
    const validatorPattern = `${AGENTS_DIR}/${PORTCULLIS_VALIDATOR_FILE}`;

    try {
        let gitignoreContent = '';
        if (fs.existsSync(gitignorePath)) {
            gitignoreContent = fs.readFileSync(gitignorePath, 'utf8');
        }

        // Check if both agent files are already in .gitignore
        const hasAgent = gitignoreContent.includes(agentPattern);
        const hasValidator = gitignoreContent.includes(validatorPattern);

        if (hasAgent && hasValidator) {
            return false; // Both already present
        }

        // Append to .gitignore
        fs.appendFileSync(gitignorePath, GITIGNORE_ENTRY);
        return true;
    } catch {
        // Silently fail - gitignore update is optional
        return false;
    }
}

/**
 * Setup the agent files in the workspace.
 * Creates or overwrites both Portcullis Agent and Portcullis Validator files.
 * Also adds the files to .gitignore so they stay local to the workspace.
 */
export async function setupAgentFile(workspaceRoot: string): Promise<{ success: boolean; message: string }> {
    try {
        const agentsDir = path.join(workspaceRoot, AGENTS_DIR);
        const agentFilePath = path.join(agentsDir, PORTCULLIS_AGENT_FILE);
        const validatorFilePath = path.join(agentsDir, PORTCULLIS_VALIDATOR_FILE);

        // Check if files already exist (for messaging)
        const agentExisted = fs.existsSync(agentFilePath);
        const validatorExisted = fs.existsSync(validatorFilePath);

        // Create .github/agents directory if it doesn't exist
        if (!fs.existsSync(agentsDir)) {
            fs.mkdirSync(agentsDir, { recursive: true });
        }

        // Write both agent files (creates or overwrites)
        fs.writeFileSync(agentFilePath, PORTCULLIS_AGENT_TEMPLATE, 'utf8');
        fs.writeFileSync(validatorFilePath, PORTCULLIS_VALIDATOR_TEMPLATE, 'utf8');

        // Add to .gitignore so they don't get tracked
        const addedToGitignore = addToGitignore(workspaceRoot);

        // Build result message
        const filesCreated: string[] = [];
        const filesOverwritten: string[] = [];

        if (agentExisted) {
            filesOverwritten.push(PORTCULLIS_AGENT_FILE);
        } else {
            filesCreated.push(PORTCULLIS_AGENT_FILE);
        }

        if (validatorExisted) {
            filesOverwritten.push(PORTCULLIS_VALIDATOR_FILE);
        } else {
            filesCreated.push(PORTCULLIS_VALIDATOR_FILE);
        }

        let message = '';
        if (filesCreated.length > 0) {
            message += `Created: ${filesCreated.join(', ')}`;
        }
        if (filesOverwritten.length > 0) {
            if (message) message += '; ';
            message += `Updated: ${filesOverwritten.join(', ')}`;
        }

        if (addedToGitignore) {
            message += ' (added to .gitignore)';
        }

        return {
            success: true,
            message
        };
    } catch (error) {
        const errorMessage = error instanceof Error ? error.message : 'Unknown error';
        return {
            success: false,
            message: `Failed to create agent files: ${errorMessage}`
        };
    }
}

/**
 * Remove the agent files from the workspace (for cleanup)
 */
export async function removeAgentFile(workspaceRoot: string): Promise<{ success: boolean; message: string }> {
    try {
        const agentFilePath = path.join(workspaceRoot, AGENTS_DIR, PORTCULLIS_AGENT_FILE);
        const validatorFilePath = path.join(workspaceRoot, AGENTS_DIR, PORTCULLIS_VALIDATOR_FILE);

        const removed: string[] = [];

        if (fs.existsSync(agentFilePath)) {
            fs.unlinkSync(agentFilePath);
            removed.push(PORTCULLIS_AGENT_FILE);
        }

        if (fs.existsSync(validatorFilePath)) {
            fs.unlinkSync(validatorFilePath);
            removed.push(PORTCULLIS_VALIDATOR_FILE);
        }

        if (removed.length > 0) {
            return {
                success: true,
                message: `Removed: ${removed.join(', ')}`
            };
        }

        return {
            success: true,
            message: 'Agent files do not exist'
        };
    } catch (error) {
        const errorMessage = error instanceof Error ? error.message : 'Unknown error';
        return {
            success: false,
            message: `Failed to remove agent files: ${errorMessage}`
        };
    }
}

/**
 * Prompt the user to setup Portcullis for this repository.
 * Returns true if user accepted and setup succeeded.
 */
export async function promptAndSetup(
    context: vscode.ExtensionContext,
    workspaceRoot: string
): Promise<boolean> {
    const choice = await vscode.window.showInformationMessage(
        'Enable Portcullis Agents for this repository? This will create the Portcullis Agent and Validator definitions for GitHub Copilot.',
        'Enable',
        'Not Now',
        "Don't Ask Again"
    );

    if (choice === 'Enable') {
        const result = await setupAgentFile(workspaceRoot);
        if (result.success) {
            await markAsPrompted(context, workspaceRoot);
            vscode.window.showInformationMessage(
                '✅ Portcullis Agents enabled! Both agents are now available in GitHub Copilot.',
                'Open Copilot Chat'
            ).then(action => {
                if (action === 'Open Copilot Chat') {
                    vscode.commands.executeCommand('workbench.action.chat.open');
                }
            });
            return true;
        } else {
            vscode.window.showErrorMessage(`Failed to setup agents: ${result.message}`);
            return false;
        }
    } else if (choice === "Don't Ask Again") {
        await markAsPrompted(context, workspaceRoot);
    }

    return false;
}
