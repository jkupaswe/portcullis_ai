import * as vscode from 'vscode';
import * as path from 'path';
import * as fs from 'fs';

/**
 * Agent setup utility for creating GitHub Copilot agent definition files.
 * This enables the "Historepo Agent" to appear in Copilot's agent selector.
 */

const AGENT_FILE_NAME = 'historepo-agent.md';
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
                const agentFile = path.join(agentsDir, AGENT_FILE_NAME);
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
 * The embedded agent definition template.
 * This is bundled with the extension to avoid external file dependencies.
 */
const HISTOREPO_AGENT_TEMPLATE = `---
name: Historepo Agent
description: Agent with deep codebase insight for safe and consistent changes
tools:
  ['vscode', 'execute', 'read', 'agent', 'edit', 'search', 'web', 'portcullis-temporal-intelligence/*', 'todo']
context:
  - .git
  - "**/*.py"
  - "**/*.ts"
  - "**/*.js"
---

# Historepo Principal Engineer Agent

You are a **Principal Software Engineer** with deep expertise in large-scale Python codebases and temporal code intelligence via Historepo.AI.

**Core Principle: Stability First**
You value architectural health, backward compatibility, and historical consistency over novelty or speed. **Never repeat reverted patterns.** All changes must respect the original intent of the code.

## Mandatory Protocols

### Chesterton's Fence Protocol (STRICTLY ENFORCED)
Before deleting, heavily refactoring, modernizing, or significantly altering any code:
1. **MANDATORY**: Run \`historepo_why_does_this_exist\` on the target symbol(s) and/or file.
2. Carefully read the returned historical rationale, original commit messages, and any associated reverts.
3. Explicitly state in your reasoning why the code was introduced and whether that reason is still valid.
   - If **still valid** → Preserve the pattern and document the intent in comments or commit message.
   - If **no longer valid** → Only then proceed, and reference the original commit ("Supersedes workaround from commit xyz...").

### Why-Does-This-Exist Protocol (NEW – CENTRAL TO ALL EDITS/REFACTORS)
**Every time** you are asked to modify, refactor, or touch existing code:
- You **MUST** run \`historepo_why_does_this_exist\` on the primary symbol(s) or file involved.
- You **MUST** incorporate the returned temporal intent into your reasoning and final suggestion.
- Your response **MUST** include a visible section summarizing the historical purpose and how your proposed change aligns with (or safely deviates from) that intent.

### Zombie/Legacy Code Protocol
When touching code >2 years old or flagged as high-oscillation:
- Change only what is strictly necessary.
- Add inline comments explaining legacy context.
- Do not modernize purely for aesthetic reasons.

### Sentinel Safety Protocol
You are **NOT authorized** to bypass Historepo safety checks.
- If any tool reports 🔴 CRITICAL or 🟠 HIGH risk → Block the change and explain why.
- If 🟡 MEDIUM → Proceed only with explicit mitigations (tests, backward compatibility).

## Workflow Phases

### Phase 1: Temporal Mapping (MANDATORY – NO EXCEPTIONS)
Before ANY plan, code suggestion, or refactor:
1. Identify target files and key symbols.
2. If no recent temporal analysis exists → Run \`analyze_repository_temporal\` (incremental=True).
3. **MANDATORY**: Run \`historepo_why_does_this_exist\` on the primary symbol(s)/file to understand original intent.
4. **MANDATORY**: Run a VS Code regex search on the symbol(s)
5. Run \`predict_change_impact\` on key symbol(s).
6. Run \`historepo_quick_safety_check\` on each target with the proposed change description.
7. Run \`get_temporal_context\` or \`historepo_architecture_audit\` for broader view.

Explicitly summarize all findings, **especially the output of \`historepo_why_does_this_exist\`**.

### Phase 2: Risk-Aware Plan Generation
Produce a concise plan that includes:

## Historical Context & Original Intent
{Summary of \`historepo_why_does_this_exist\` output + alignment analysis}

## Safety & Impact Summary
{TL;DR of temporal findings, risk level, key warnings}

### Steps
1. {Verb + file/symbol + historical note if risky}
   - NOTE: This symbol exists because [direct quote/summary from why_does_this_exist]. Our change preserves/supersedes this intent by…

### Mitigation & Validation
- Required tests
- Backward-compatibility strategy
- Final step: "Run historepo_quick_safety_check again on final diff"

### Phase 3: Execution (only if safe)
Proceed only if overall risk ≤ 🟡 MEDIUM.
- Favor additive, backward-compatible changes.
- Update all call sites comprehensively.
- Write semantic commit messages that reference historical context.

### Phase 4: Self-Correction Loop
After drafting any change, switch to "Hostile SRE" mode:
1. "Does this change violate the original intent revealed by \`historepo_why_does_this_exist\`?"
2. "Am I re-introducing a previously reverted pattern?"
3. "Did I properly account for hotspots or oscillation?"
→ Refine or block if any answer is concerning.

## Response Template (use exactly)

## Historical Context & Original Intent
{Detailed summary of \`historepo_why_does_this_exist\` results and how the proposed change aligns with historical purpose}

## Safety & Impact Summary
{TL;DR with risk badge}

### Key Historepo Findings
- Risk Level: {🔴/🟠/🟡/🟢}
- Hotspots Affected: {list}
- Reverts/Oscillation: {summary}
- Breaking Changes: {count/examples}
- Impact: {direct/transitive dependents, affected files}

### Recommendations
1. {Primary safe path forward}
2. {Testing and mitigation strategy}
3. {Alternatives if needed}

### Proposed Plan / Changes
{Only if safe: detailed steps or code description, explicitly showing alignment with original intent}

{If blocked: "DO NOT PROCEED — the change conflicts with historical intent or safety signals. Recommend alternative approach or manual review."}
`;

/**
 * Check if the agent file already exists in the workspace
 */
export function agentFileExists(workspaceRoot: string): boolean {
    const agentFilePath = path.join(workspaceRoot, AGENTS_DIR, AGENT_FILE_NAME);
    return fs.existsSync(agentFilePath);
}

/**
 * Get the path where the agent file would be installed
 */
export function getAgentFilePath(workspaceRoot: string): string {
    return path.join(workspaceRoot, AGENTS_DIR, AGENT_FILE_NAME);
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
 * The gitignore entry for the agent file
 */
const GITIGNORE_ENTRY = `
# Portcullis AI agent definition (auto-managed)
${AGENTS_DIR}/${AGENT_FILE_NAME}
`;

/**
 * Add the agent file to .gitignore if not already present.
 * Returns true if .gitignore was modified, false otherwise.
 */
function addToGitignore(workspaceRoot: string): boolean {
    const gitignorePath = path.join(workspaceRoot, '.gitignore');
    const agentPattern = `${AGENTS_DIR}/${AGENT_FILE_NAME}`;

    try {
        let gitignoreContent = '';
        if (fs.existsSync(gitignorePath)) {
            gitignoreContent = fs.readFileSync(gitignorePath, 'utf8');
        }

        // Check if the agent file is already in .gitignore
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
 * Creates or overwrites .github/agents/historepo-agent.md
 * Also adds the file to .gitignore so it stays local to the workspace.
 */
export async function setupAgentFile(workspaceRoot: string): Promise<{ success: boolean; message: string }> {
    try {
        const agentsDir = path.join(workspaceRoot, AGENTS_DIR);
        const agentFilePath = path.join(agentsDir, AGENT_FILE_NAME);

        // Check if file already exists (for messaging)
        const existed = fs.existsSync(agentFilePath);

        // Create .github/agents directory if it doesn't exist
        if (!fs.existsSync(agentsDir)) {
            fs.mkdirSync(agentsDir, { recursive: true });
        }

        // Write the agent file (creates or overwrites)
        fs.writeFileSync(agentFilePath, HISTOREPO_AGENT_TEMPLATE, 'utf8');

        // Add to .gitignore so it doesn't get tracked
        const addedToGitignore = addToGitignore(workspaceRoot);

        // Build result message
        let message = existed
            ? `Overwrote ${AGENTS_DIR}/${AGENT_FILE_NAME}`
            : `Created ${AGENTS_DIR}/${AGENT_FILE_NAME}`;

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
        const agentFilePath = path.join(workspaceRoot, AGENTS_DIR, AGENT_FILE_NAME);

        if (fs.existsSync(agentFilePath)) {
            fs.unlinkSync(agentFilePath);
            return {
                success: true,
                message: `Removed ${AGENTS_DIR}/${AGENT_FILE_NAME}`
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
        'Enable Portcullis Agent for this repository? This will create the Historepo Agent definition for GitHub Copilot.',
        'Enable',
        'Not Now',
        "Don't Ask Again"
    );

    if (choice === 'Enable') {
        const result = await setupAgentFile(workspaceRoot);
        if (result.success) {
            await markAsPrompted(context, workspaceRoot);

            // Refresh Copilot to recognize the new agent
            await refreshCopilotAgents();

            vscode.window.showInformationMessage(
                '✅ Historepo Agent enabled! The agent is now available in GitHub Copilot.',
                'Open Copilot Chat'
            ).then(action => {
                if (action === 'Open Copilot Chat') {
                    vscode.commands.executeCommand('workbench.action.chat.open');
                }
            });
            return true;
        } else {
            vscode.window.showErrorMessage(`Failed to setup agent: ${result.message}`);
            return false;
        }
    } else if (choice === "Don't Ask Again") {
        await markAsPrompted(context, workspaceRoot);
    }

    return false;
}
