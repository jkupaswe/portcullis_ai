import * as vscode from 'vscode';
import * as path from 'path';
import * as fs from 'fs';
import { execSync } from 'child_process';
import { getLogger } from './logger';

const log = getLogger();

/**
 * Cursor IDE setup utility.
 *
 * Cursor has different integration requirements than VS Code:
 * 1. Uses .cursorrules file (workspace root) instead of .github/agents/*.md
 * 2. Uses .cursor/mcp.json for MCP server registration instead of vscode.lm API
 *
 * This module handles automatic setup of both to ensure Portcullis
 * works immediately upon extension installation in Cursor.
 */

const CURSOR_DIR = '.cursor';
const MCP_CONFIG_FILE = 'mcp.json';
const CURSORRULES_FILE = '.cursorrules';

// Minimum required Python version
const MIN_PYTHON_VERSION = [3, 10];

// Python candidates to check
const PYTHON_CANDIDATES =
    process.platform === 'win32'
        ? ['python', 'python3', 'py -3']
        : ['python3', 'python', '/usr/bin/python3', '/usr/local/bin/python3'];

/**
 * The Cursor rules template - adapted from portcullis-agent.md for Cursor's format.
 * Cursor rules don't use YAML frontmatter - just plain text/markdown rules.
 */
const CURSORRULES_TEMPLATE = `# Portcullis Principal Engineer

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
 * Detect if we're running in Cursor IDE.
 *
 * Cursor is a VS Code fork that uses the same extension API but has
 * different product naming and some unique features.
 */
export function isCursorIDE(): boolean {
    // Check app name (Cursor sets this differently)
    const appName = vscode.env.appName?.toLowerCase() || '';
    if (appName.includes('cursor')) {
        return true;
    }

    // Check for Cursor-specific commands
    // Cursor registers some unique commands
    const cursorCommands = [
        'cursor.newChat',
        'cursor.openComposer',
        'aichat.newchataction'
    ];

    // We can't synchronously check commands, so also check env
    const appHost = vscode.env.appHost?.toLowerCase() || '';
    if (appHost.includes('cursor')) {
        return true;
    }

    // Check for Cursor's unique URI scheme
    const uriScheme = vscode.env.uriScheme?.toLowerCase() || '';
    if (uriScheme === 'cursor') {
        return true;
    }

    return false;
}

/**
 * Get the best Python path for the MCP server.
 */
function getBestPythonPath(context: vscode.ExtensionContext): string {
    const platform = process.platform;
    const pythonBin = platform === 'win32' ? 'python.exe' : 'python3';

    // 1. Check for bundled Python first
    const bundledPath = path.join(
        context.extensionPath,
        'bundled',
        'python',
        'bin',
        pythonBin
    );

    if (fs.existsSync(bundledPath)) {
        return bundledPath;
    }

    // 2. Check for .venv next to run_server.py (development mode)
    const serverPath = path.join(
        context.extensionPath,
        'bundled',
        'portcullis_ai',
        'run_server.py'
    );
    const serverDir = path.dirname(serverPath);
    const venvPython =
        platform === 'win32'
            ? path.join(serverDir, '.venv', 'Scripts', 'python.exe')
            : path.join(serverDir, '.venv', 'bin', 'python');

    if (fs.existsSync(venvPython)) {
        return venvPython;
    }

    // 3. Find suitable system Python
    for (const candidate of PYTHON_CANDIDATES) {
        try {
            const versionOutput = execSync(`${candidate} --version`, {
                encoding: 'utf-8',
                stdio: ['pipe', 'pipe', 'pipe'],
                timeout: 5000,
            }).trim();

            const match = versionOutput.match(/Python\s+(\d+)\.(\d+)\.(\d+)/i);
            if (match) {
                const major = parseInt(match[1], 10);
                const minor = parseInt(match[2], 10);

                if (
                    major > MIN_PYTHON_VERSION[0] ||
                    (major === MIN_PYTHON_VERSION[0] && minor >= MIN_PYTHON_VERSION[1])
                ) {
                    const pythonPath = execSync(
                        `${candidate} -c "import sys; print(sys.executable)"`,
                        {
                            encoding: 'utf-8',
                            stdio: ['pipe', 'pipe', 'pipe'],
                            timeout: 5000,
                        }
                    ).trim();

                    return pythonPath;
                }
            }
        } catch {
            // Candidate not available, try next
        }
    }

    // 4. Fallback
    return platform === 'win32' ? 'python' : 'python3';
}

/**
 * Build the MCP server configuration for Cursor.
 *
 * Cursor uses a different format than VS Code's MCP server definition provider.
 * The config is stored in .cursor/mcp.json
 */
export function buildCursorMCPConfig(
    context: vscode.ExtensionContext,
    workspaceFolder: string
): Record<string, unknown> {
    const pythonPath = getBestPythonPath(context);
    const serverPath = path.join(
        context.extensionPath,
        'bundled',
        'portcullis_ai',
        'run_server.py'
    );

    // Build enhanced PATH
    const existingPath = process.env.PATH || '';
    const homeDir = process.env.HOME || process.env.USERPROFILE || '';
    const separator = process.platform === 'win32' ? ';' : ':';
    const additionalPaths: string[] = [];

    if (homeDir) {
        const potentialPaths = [
            path.join(homeDir, '.portcullis-npm', 'lib', 'node_modules', '.bin'),
            path.join(homeDir, '.portcullis-npm', 'node_modules', '.bin'),
            path.join(homeDir, '.npm-global', 'bin'),
            path.join(homeDir, '.local', 'bin'),
        ];

        for (const p of potentialPaths) {
            if (fs.existsSync(p)) {
                additionalPaths.push(p);
            }
        }
    }

    const enhancedPath =
        additionalPaths.length > 0
            ? [...additionalPaths, existingPath].join(separator)
            : existingPath;

    return {
        mcpServers: {
            'portcullis-temporal-intelligence': {
                command: pythonPath,
                args: [serverPath],
                env: {
                    PORTCULLIS_AUTO_REPO: workspaceFolder,
                    PYTHONUNBUFFERED: '1',
                    PORTCULLIS_EXTENSION_PATH: context.extensionPath,
                    PATH: enhancedPath,
                },
                // Explicitly mark as not disabled (Cursor may respect this)
                disabled: false,
            },
        },
    };
}

/**
 * Check if .cursor/mcp.json exists and contains Portcullis config.
 */
export function hasCursorMCPConfig(workspaceRoot: string): boolean {
    const mcpConfigPath = path.join(workspaceRoot, CURSOR_DIR, MCP_CONFIG_FILE);

    if (!fs.existsSync(mcpConfigPath)) {
        return false;
    }

    try {
        const content = fs.readFileSync(mcpConfigPath, 'utf8');
        const config = JSON.parse(content);
        return config?.mcpServers?.['portcullis-temporal-intelligence'] !== undefined;
    } catch {
        return false;
    }
}

/**
 * Setup .cursor/mcp.json for MCP server registration in Cursor.
 *
 * This ensures the Portcullis MCP server is immediately available
 * when the extension is installed in Cursor.
 */
export async function setupCursorMCPConfig(
    context: vscode.ExtensionContext,
    workspaceRoot: string
): Promise<{ success: boolean; message: string }> {
    try {
        const cursorDir = path.join(workspaceRoot, CURSOR_DIR);
        const mcpConfigPath = path.join(cursorDir, MCP_CONFIG_FILE);

        // Create .cursor directory if it doesn't exist
        if (!fs.existsSync(cursorDir)) {
            fs.mkdirSync(cursorDir, { recursive: true });
        }

        // Build the config
        const portcullisConfig = buildCursorMCPConfig(context, workspaceRoot);

        // Merge with existing config if present
        let existingConfig: Record<string, unknown> = {};
        if (fs.existsSync(mcpConfigPath)) {
            try {
                const content = fs.readFileSync(mcpConfigPath, 'utf8');
                existingConfig = JSON.parse(content);
            } catch (e) {
                log.warn('Failed to parse existing mcp.json, will overwrite:', e);
            }
        }

        // Merge mcpServers
        const mergedConfig = {
            ...existingConfig,
            mcpServers: {
                ...(existingConfig.mcpServers as Record<string, unknown> || {}),
                ...(portcullisConfig.mcpServers as Record<string, unknown>),
            },
        };

        // Write the config
        fs.writeFileSync(mcpConfigPath, JSON.stringify(mergedConfig, null, 2), 'utf8');

        log.info(`Created/updated Cursor MCP config at ${mcpConfigPath}`);

        return {
            success: true,
            message: `Created ${CURSOR_DIR}/${MCP_CONFIG_FILE}`,
        };
    } catch (error) {
        const errorMessage = error instanceof Error ? error.message : 'Unknown error';
        log.error(`Failed to setup Cursor MCP config: ${errorMessage}`);
        return {
            success: false,
            message: `Failed to setup Cursor MCP config: ${errorMessage}`,
        };
    }
}

/**
 * Setup global Cursor MCP config at ~/.cursor/mcp.json
 *
 * This makes Portcullis available in ALL Cursor workspaces.
 */
export async function setupGlobalCursorMCPConfig(
    context: vscode.ExtensionContext
): Promise<{ success: boolean; message: string }> {
    try {
        const homeDir = process.env.HOME || process.env.USERPROFILE;
        if (!homeDir) {
            return {
                success: false,
                message: 'Could not determine home directory',
            };
        }

        const cursorDir = path.join(homeDir, CURSOR_DIR);
        const mcpConfigPath = path.join(cursorDir, MCP_CONFIG_FILE);

        // Create ~/.cursor directory if it doesn't exist
        if (!fs.existsSync(cursorDir)) {
            fs.mkdirSync(cursorDir, { recursive: true });
        }

        // For global config, use a placeholder for workspace folder
        const pythonPath = getBestPythonPath(context);
        const serverPath = path.join(
            context.extensionPath,
            'bundled',
            'portcullis_ai',
            'run_server.py'
        );

        const globalConfig = {
            mcpServers: {
                'portcullis-temporal-intelligence': {
                    command: pythonPath,
                    args: [serverPath],
                    env: {
                        PYTHONUNBUFFERED: '1',
                        PORTCULLIS_EXTENSION_PATH: context.extensionPath,
                    },
                    // Explicitly mark as not disabled (Cursor may respect this)
                    disabled: false,
                },
            },
        };

        // Merge with existing config
        let existingConfig: Record<string, unknown> = {};
        if (fs.existsSync(mcpConfigPath)) {
            try {
                const content = fs.readFileSync(mcpConfigPath, 'utf8');
                existingConfig = JSON.parse(content);
            } catch (e) {
                log.warn('Failed to parse existing global mcp.json, will merge carefully:', e);
            }
        }

        // Merge mcpServers
        const mergedConfig = {
            ...existingConfig,
            mcpServers: {
                ...(existingConfig.mcpServers as Record<string, unknown> || {}),
                ...(globalConfig.mcpServers as Record<string, unknown>),
            },
        };

        fs.writeFileSync(mcpConfigPath, JSON.stringify(mergedConfig, null, 2), 'utf8');

        log.info(`Created/updated global Cursor MCP config at ${mcpConfigPath}`);

        return {
            success: true,
            message: `Created global Cursor MCP config at ~/.cursor/mcp.json`,
        };
    } catch (error) {
        const errorMessage = error instanceof Error ? error.message : 'Unknown error';
        log.error(`Failed to setup global Cursor MCP config: ${errorMessage}`);
        return {
            success: false,
            message: `Failed to setup global Cursor MCP config: ${errorMessage}`,
        };
    }
}

/**
 * Check if .cursorrules file exists.
 */
export function hasCursorRules(workspaceRoot: string): boolean {
    const rulesPath = path.join(workspaceRoot, CURSORRULES_FILE);
    return fs.existsSync(rulesPath);
}

/**
 * Check if .cursorrules contains Portcullis configuration.
 */
export function hasPortcullisCursorRules(workspaceRoot: string): boolean {
    const rulesPath = path.join(workspaceRoot, CURSORRULES_FILE);

    if (!fs.existsSync(rulesPath)) {
        return false;
    }

    try {
        const content = fs.readFileSync(rulesPath, 'utf8');
        return content.includes('Portcullis') || content.includes('historepo');
    } catch {
        return false;
    }
}

/**
 * Setup .cursorrules file for Cursor IDE.
 *
 * Options:
 * - overwrite: Replace existing .cursorrules entirely
 * - append: Add Portcullis rules to existing .cursorrules
 * - skip: Don't modify if .cursorrules already exists
 */
export async function setupCursorRules(
    workspaceRoot: string,
    mode: 'overwrite' | 'append' | 'skip' = 'skip'
): Promise<{ success: boolean; message: string; skipped?: boolean }> {
    try {
        const rulesPath = path.join(workspaceRoot, CURSORRULES_FILE);
        const exists = fs.existsSync(rulesPath);

        if (exists && mode === 'skip') {
            // Check if it already has Portcullis rules
            if (hasPortcullisCursorRules(workspaceRoot)) {
                return {
                    success: true,
                    message: 'Portcullis rules already present in .cursorrules',
                    skipped: true,
                };
            }
            // Has other rules but not Portcullis - suggest append
            return {
                success: true,
                message: '.cursorrules exists with other rules. Use append mode to add Portcullis rules.',
                skipped: true,
            };
        }

        if (exists && mode === 'append') {
            // Append Portcullis rules to existing file
            const existingContent = fs.readFileSync(rulesPath, 'utf8');

            // Check if already has Portcullis
            if (existingContent.includes('Portcullis Principal Engineer')) {
                return {
                    success: true,
                    message: 'Portcullis rules already present in .cursorrules',
                    skipped: true,
                };
            }

            const separator = '\n\n---\n\n# Additional Rules from Portcullis Extension\n\n';
            const newContent = existingContent + separator + CURSORRULES_TEMPLATE;
            fs.writeFileSync(rulesPath, newContent, 'utf8');

            return {
                success: true,
                message: 'Appended Portcullis rules to .cursorrules',
            };
        }

        // Create or overwrite
        fs.writeFileSync(rulesPath, CURSORRULES_TEMPLATE, 'utf8');

        return {
            success: true,
            message: exists ? 'Replaced .cursorrules with Portcullis rules' : 'Created .cursorrules',
        };
    } catch (error) {
        const errorMessage = error instanceof Error ? error.message : 'Unknown error';
        return {
            success: false,
            message: `Failed to setup .cursorrules: ${errorMessage}`,
        };
    }
}

/**
 * Add .cursorrules and .cursor/mcp.json to .gitignore.
 */
export function addCursorFilesToGitignore(workspaceRoot: string): boolean {
    const gitignorePath = path.join(workspaceRoot, '.gitignore');
    const entries = [
        '\n# Cursor IDE configuration (auto-managed by Portcullis)',
        '.cursorrules',
        '.cursor/',
    ];

    try {
        let gitignoreContent = '';
        if (fs.existsSync(gitignorePath)) {
            gitignoreContent = fs.readFileSync(gitignorePath, 'utf8');
        }

        const newEntries: string[] = [];
        for (const entry of entries) {
            if (!gitignoreContent.includes(entry.trim())) {
                newEntries.push(entry);
            }
        }

        if (newEntries.length > 0) {
            fs.appendFileSync(gitignorePath, newEntries.join('\n') + '\n');
            return true;
        }

        return false;
    } catch {
        return false;
    }
}

/**
 * Full Cursor setup - creates all necessary files for immediate integration.
 *
 * This should be called on extension activation when running in Cursor.
 */
export async function setupCursorIntegration(
    context: vscode.ExtensionContext,
    workspaceRoot: string,
    options: {
        setupMCP?: boolean;
        setupRules?: boolean;
        rulesMode?: 'overwrite' | 'append' | 'skip';
        updateGitignore?: boolean;
    } = {}
): Promise<{ success: boolean; messages: string[] }> {
    const {
        setupMCP = true,
        setupRules = true,
        rulesMode = 'skip',
        updateGitignore = true,
    } = options;

    const messages: string[] = [];
    let success = true;

    // Setup MCP config
    if (setupMCP) {
        const mcpResult = await setupCursorMCPConfig(context, workspaceRoot);
        messages.push(mcpResult.message);
        if (!mcpResult.success) {
            success = false;
        }
    }

    // Setup .cursorrules
    if (setupRules) {
        const rulesResult = await setupCursorRules(workspaceRoot, rulesMode);
        messages.push(rulesResult.message);
        if (!rulesResult.success) {
            success = false;
        }
    }

    // Update .gitignore
    if (updateGitignore) {
        const gitignoreUpdated = addCursorFilesToGitignore(workspaceRoot);
        if (gitignoreUpdated) {
            messages.push('Added Cursor files to .gitignore');
        }
    }

    return { success, messages };
}

/**
 * Prompt user to setup Cursor integration.
 */
export async function promptCursorSetup(
    context: vscode.ExtensionContext,
    workspaceRoot: string
): Promise<boolean> {
    // Check if already setup
    const hasMCP = hasCursorMCPConfig(workspaceRoot);
    const hasRules = hasPortcullisCursorRules(workspaceRoot);

    if (hasMCP && hasRules) {
        log.info('Cursor integration already configured');
        return true;
    }

    const setupItems: string[] = [];
    if (!hasMCP) setupItems.push('MCP server config');
    if (!hasRules) setupItems.push('.cursorrules');

    const choice = await vscode.window.showInformationMessage(
        `Setup Portcullis for Cursor? This will create: ${setupItems.join(', ')}`,
        'Setup',
        'Not Now',
        "Don't Ask Again"
    );

    if (choice === 'Setup') {
        const result = await setupCursorIntegration(context, workspaceRoot, {
            setupMCP: !hasMCP,
            setupRules: !hasRules,
            rulesMode: hasRules ? 'skip' : 'overwrite',
        });

        if (result.success) {
            vscode.window.showInformationMessage(
                'Portcullis Cursor integration configured! The MCP server is now available.'
            );
            return true;
        } else {
            vscode.window.showErrorMessage(
                `Setup failed: ${result.messages.join('; ')}`
            );
            return false;
        }
    } else if (choice === "Don't Ask Again") {
        const dontAskWorkspaces = context.globalState.get<string[]>('portcullis.cursor.dontAskAgainWorkspaces') || [];
        if (!dontAskWorkspaces.includes(workspaceRoot)) {
            dontAskWorkspaces.push(workspaceRoot);
            await context.globalState.update('portcullis.cursor.dontAskAgainWorkspaces', dontAskWorkspaces);
        }
    }

    return false;
}

/**
 * Check if we should prompt for Cursor setup.
 */
export function shouldPromptForCursorSetup(
    context: vscode.ExtensionContext,
    workspaceRoot: string
): boolean {
    // Only prompt in Cursor IDE
    if (!isCursorIDE()) {
        return false;
    }

    // Check if user declined
    const dontAskWorkspaces = context.globalState.get<string[]>('portcullis.cursor.dontAskAgainWorkspaces') || [];
    if (dontAskWorkspaces.includes(workspaceRoot)) {
        return false;
    }

    // Check if already fully configured
    const hasMCP = hasCursorMCPConfig(workspaceRoot);
    const hasRules = hasPortcullisCursorRules(workspaceRoot);

    return !hasMCP || !hasRules;
}
