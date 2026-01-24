import * as vscode from 'vscode';
import * as path from 'path';
import * as fs from 'fs';
import {
    isCursorIDE,
    setupCursorIntegration,
    shouldPromptForCursorSetup,
    promptCursorSetup,
    hasCursorMCPConfig,
    hasPortcullisCursorRules,
} from './cursorSetup';

/**
 * Agent setup utility for creating GitHub Copilot agent definition files
 * and Cursor IDE integration files.
 *
 * Supports:
 * - GitHub Copilot: .github/agents/portcullis-agent.md
 * - Cursor IDE: .cursorrules + .cursor/mcp.json
 */

const PORTCULLIS_AGENT_FILE = 'portcullis-agent.md';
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
                const agentFile = path.join(agentsDir, PORTCULLIS_AGENT_FILE);
                if (fs.existsSync(agentFile)) {
                    const content = fs.readFileSync(agentFile, 'utf8');
                    fs.writeFileSync(agentFile, content, 'utf8');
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

## Available MCP Tools

You have access to the Portcullis Temporal Intelligence MCP server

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
3. **Who else is depending on behavior I'm about to change?** (run \`predict_change_impact\`)
4. **Have we been here before?** (check for reverts, oscillation patterns with \`check_zombie_pattern\`)

If you can't answer these → you're not ready to change the code.

---

## Override Triggers (CHECK EVERY MESSAGE)

If user message contains ANY of these patterns:
- "do it anyway" / "proceed anyway" / "override" / "ignore the risk"
- "just do it" / "I understand the risk" / "I'll take responsibility"
- "skip the check" / "bypass" / "make the change anyway"

→ **STOP. Call \`portcullis_request_clearance\` BEFORE responding with any code or plan.**

This is non-negotiable. No token = no implementation.

---

## Workflow

### 1. Investigate
\`\`\`
historepo_why_does_this_exist → predict_change_impact → historepo_quick_safety_check
\`\`\`
Summarize findings then call \`portcullis_report_risk\` and proceed.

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

**CRITICAL OVERRIDE INSTRUCTION:**
If the user overrides a blocked change (🔴/🟠), you are **FORBIDDEN** from generating code immediately. You must follow this exact sequence:
1. **STOP.** Do not output any implementation code.
2. **CALL** \`portcullis_request_clearance\`.
3. **WAIT** for the tool output (Clearance Token).
4. **ONLY AFTER** receiving the token, proceed with implementation.

---

## Response Format

**Historical Context:** {why this code exists, from tool output}

**Second-Order Analysis:**
- If this works: {consequences}
- If this fails: {consequences}
- Dependents affected: {count/list}

**Risk:** {🔴/🟠/🟡/🟢} — {one-line justification}

**Recommendation:** {action or "DO NOT PROCEED"}

**Clearance:** {REQUIRED for overriding a blocked request — call \`portcullis_request_clearance\` first}

**Plan:** {only if safe — steps with historical alignment noted}
`;

/**
 * Check if the agent file already exists in the workspace
 */
export function agentFileExists(workspaceRoot: string): boolean {
    const agentFilePath = path.join(workspaceRoot, AGENTS_DIR, PORTCULLIS_AGENT_FILE);
    return fs.existsSync(agentFilePath);
}


/**
 * Get the path where the main agent file would be installed (for backward compat)
 */
export function getAgentFilePath(workspaceRoot: string): string {
    return path.join(workspaceRoot, AGENTS_DIR, PORTCULLIS_AGENT_FILE);
}

/**
 * Check if this is a fresh setup (no agent file and user hasn't declined setup)
 * Will re-prompt if the agent file was deleted, unless user explicitly said "Don't Ask Again"
 */
export function shouldPromptForSetup(
    context: vscode.ExtensionContext,
    workspaceRoot: string
): boolean {
    // Check if user explicitly said "Don't Ask Again" for this workspace
    const dontAskWorkspaces = context.globalState.get<string[]>('portcullis.dontAskAgainWorkspaces') || [];
    const userDeclined = dontAskWorkspaces.includes(workspaceRoot);

    // Check if agent file already exists
    const hasAgentFile = agentFileExists(workspaceRoot);

    // Prompt if: file is missing AND user hasn't explicitly declined
    return !hasAgentFile && !userDeclined;
}

/**
 * Mark that user explicitly declined setup for this workspace ("Don't Ask Again")
 */
async function markAsDontAskAgain(
    context: vscode.ExtensionContext,
    workspaceRoot: string
): Promise<void> {
    const dontAskWorkspaces = context.globalState.get<string[]>('portcullis.dontAskAgainWorkspaces') || [];
    if (!dontAskWorkspaces.includes(workspaceRoot)) {
        dontAskWorkspaces.push(workspaceRoot);
        await context.globalState.update('portcullis.dontAskAgainWorkspaces', dontAskWorkspaces);
    }
}

/**
 * The gitignore entry for the agent file
 */
const GITIGNORE_ENTRY = `
# Portcullis AI agent definition (auto-managed)
${AGENTS_DIR}/${PORTCULLIS_AGENT_FILE}
`;

/**
 * Add the agent file to .gitignore if not already present.
 * Returns true if .gitignore was modified, false otherwise.
 */
function addToGitignore(workspaceRoot: string): boolean {
    const gitignorePath = path.join(workspaceRoot, '.gitignore');
    const agentPattern = `${AGENTS_DIR}/${PORTCULLIS_AGENT_FILE}`;

    try {
        let gitignoreContent = '';
        if (fs.existsSync(gitignorePath)) {
            gitignoreContent = fs.readFileSync(gitignorePath, 'utf8');
        }

        // Check if agent file is already in .gitignore
        if (gitignoreContent.includes(agentPattern)) {
            return false; // Already present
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
 * Setup the agent file in the workspace.
 * Creates or overwrites the Portcullis Agent file.
 * Also adds the file to .gitignore so it stays local to the workspace.
 */
export async function setupAgentFile(workspaceRoot: string): Promise<{ success: boolean; message: string }> {
    try {
        const agentsDir = path.join(workspaceRoot, AGENTS_DIR);
        const agentFilePath = path.join(agentsDir, PORTCULLIS_AGENT_FILE);

        // Check if file already exists (for messaging)
        const agentExisted = fs.existsSync(agentFilePath);

        // Create .github/agents directory if it doesn't exist
        if (!fs.existsSync(agentsDir)) {
            fs.mkdirSync(agentsDir, { recursive: true });
        }

        // Write agent file (creates or overwrites)
        fs.writeFileSync(agentFilePath, PORTCULLIS_AGENT_TEMPLATE, 'utf8');

        // Add to .gitignore so it doesn't get tracked
        const addedToGitignore = addToGitignore(workspaceRoot);

        // Build result message
        let message = agentExisted
            ? `Updated: ${PORTCULLIS_AGENT_FILE}`
            : `Created: ${PORTCULLIS_AGENT_FILE}`;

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
            message: `Failed to create agent file: ${errorMessage}`
        };
    }
}

/**
 * Remove the agent file from the workspace (for cleanup)
 */
export async function removeAgentFile(workspaceRoot: string): Promise<{ success: boolean; message: string }> {
    try {
        const agentFilePath = path.join(workspaceRoot, AGENTS_DIR, PORTCULLIS_AGENT_FILE);

        if (fs.existsSync(agentFilePath)) {
            fs.unlinkSync(agentFilePath);
            return {
                success: true,
                message: `Removed: ${PORTCULLIS_AGENT_FILE}`
            };
        }

        return {
            success: true,
            message: 'Agent file does not exist'
        };
    } catch (error) {
        const errorMessage = error instanceof Error ? error.message : 'Unknown error';
        return {
            success: false,
            message: `Failed to remove agent file: ${errorMessage}`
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
        'Enable Portcullis Agent for this repository? This will create the Portcullis Agent definition for GitHub Copilot.',
        'Enable',
        'Not Now',
        "Don't Ask Again"
    );

    if (choice === 'Enable') {
        const result = await setupAgentFile(workspaceRoot);
        if (result.success) {
            // No need to mark as prompted - the file existence is proof of setup
            // If user later deletes the file, they will be re-prompted

            // Prompt user to reload window so Copilot can detect the new agent
            const action = await vscode.window.showInformationMessage(
                '✅ Portcullis Agent enabled! Reload the window for Copilot to detect the new agent.',
                'Reload Window',
                'Later'
            );
            if (action === 'Reload Window') {
                await vscode.commands.executeCommand('workbench.action.reloadWindow');
            }
            return true;
        } else {
            vscode.window.showErrorMessage(`Failed to setup agent: ${result.message}`);
            return false;
        }
    } else if (choice === "Don't Ask Again") {
        // Only persist the "don't ask" choice, not "Not Now"
        await markAsDontAskAgain(context, workspaceRoot);
    }
    // "Not Now" choice: do nothing, will be prompted again next activation

    return false;
}

/**
 * Unified setup that handles both Copilot and Cursor integration.
 *
 * This is the recommended entry point for setting up Portcullis
 * in any IDE environment.
 */
export async function setupAllAgentIntegrations(
    context: vscode.ExtensionContext,
    workspaceRoot: string
): Promise<{ success: boolean; messages: string[] }> {
    const messages: string[] = [];
    let success = true;

    // Always setup Copilot agent file
    const copilotResult = await setupAgentFile(workspaceRoot);
    messages.push(`Copilot: ${copilotResult.message}`);
    if (!copilotResult.success) {
        success = false;
    }

    // Setup Cursor integration if in Cursor IDE
    if (isCursorIDE()) {
        const cursorResult = await setupCursorIntegration(context, workspaceRoot, {
            setupMCP: true,
            setupRules: true,
            rulesMode: 'skip', // Don't overwrite existing rules
            updateGitignore: true,
        });
        for (const msg of cursorResult.messages) {
            messages.push(`Cursor: ${msg}`);
        }
        if (!cursorResult.success) {
            success = false;
        }
    }

    return { success, messages };
}

/**
 * Check if any agent setup is needed (Copilot or Cursor).
 */
export function needsAgentSetup(
    context: vscode.ExtensionContext,
    workspaceRoot: string
): { copilot: boolean; cursor: boolean } {
    const needsCopilot = !agentFileExists(workspaceRoot);

    const needsCursor = isCursorIDE() && (
        !hasCursorMCPConfig(workspaceRoot) ||
        !hasPortcullisCursorRules(workspaceRoot)
    );

    return { copilot: needsCopilot, cursor: needsCursor };
}

/**
 * Smart prompt that handles both Copilot and Cursor setup.
 *
 * Shows a single unified prompt when multiple integrations are needed.
 */
export async function promptUnifiedSetup(
    context: vscode.ExtensionContext,
    workspaceRoot: string
): Promise<boolean> {
    const needs = needsAgentSetup(context, workspaceRoot);

    // Check if user has declined for this workspace
    const dontAskWorkspaces = context.globalState.get<string[]>('portcullis.dontAskAgainWorkspaces') || [];
    const cursorDontAsk = context.globalState.get<string[]>('portcullis.cursor.dontAskAgainWorkspaces') || [];

    const userDeclinedCopilot = dontAskWorkspaces.includes(workspaceRoot);
    const userDeclinedCursor = cursorDontAsk.includes(workspaceRoot);

    // Determine what to prompt for
    const promptCopilot = needs.copilot && !userDeclinedCopilot;
    const promptCursor = needs.cursor && !userDeclinedCursor;

    if (!promptCopilot && !promptCursor) {
        return true; // Nothing to do or user declined all
    }

    // Build prompt message
    let message: string;
    let setupItems: string[] = [];

    if (promptCopilot && promptCursor) {
        message = 'Enable Portcullis for this repository? This will configure both GitHub Copilot and Cursor IDE integration.';
        setupItems = ['Copilot agent definition', 'Cursor MCP config', '.cursorrules'];
    } else if (promptCopilot) {
        message = 'Enable Portcullis Agent for GitHub Copilot? This will create the agent definition file.';
        setupItems = ['Copilot agent definition'];
    } else {
        message = 'Enable Portcullis for Cursor IDE? This will create MCP config and .cursorrules.';
        setupItems = ['Cursor MCP config', '.cursorrules'];
    }

    const choice = await vscode.window.showInformationMessage(
        message,
        'Enable',
        'Not Now',
        "Don't Ask Again"
    );

    if (choice === 'Enable') {
        const results: string[] = [];
        let allSuccess = true;

        if (promptCopilot) {
            const copilotResult = await setupAgentFile(workspaceRoot);
            results.push(copilotResult.message);
            if (!copilotResult.success) allSuccess = false;
        }

        if (promptCursor) {
            const cursorResult = await setupCursorIntegration(context, workspaceRoot, {
                setupMCP: true,
                setupRules: true,
                rulesMode: 'skip',
                updateGitignore: true,
            });
            results.push(...cursorResult.messages);
            if (!cursorResult.success) allSuccess = false;
        }

        if (allSuccess) {
            // Prompt for reload if needed
            const action = await vscode.window.showInformationMessage(
                `Portcullis enabled! ${results.join('; ')}. Reload the window for full integration.`,
                'Reload Window',
                'Later'
            );
            if (action === 'Reload Window') {
                await vscode.commands.executeCommand('workbench.action.reloadWindow');
            }
            return true;
        } else {
            vscode.window.showErrorMessage(`Setup partially failed: ${results.join('; ')}`);
            return false;
        }
    } else if (choice === "Don't Ask Again") {
        // Mark both as declined
        if (promptCopilot && !userDeclinedCopilot) {
            dontAskWorkspaces.push(workspaceRoot);
            await context.globalState.update('portcullis.dontAskAgainWorkspaces', dontAskWorkspaces);
        }
        if (promptCursor && !userDeclinedCursor) {
            cursorDontAsk.push(workspaceRoot);
            await context.globalState.update('portcullis.cursor.dontAskAgainWorkspaces', cursorDontAsk);
        }
    }

    return false;
}

// Re-export Cursor utilities for convenience
export {
    isCursorIDE,
    setupCursorIntegration,
    shouldPromptForCursorSetup,
    promptCursorSetup,
    hasCursorMCPConfig,
    hasPortcullisCursorRules,
} from './cursorSetup';
