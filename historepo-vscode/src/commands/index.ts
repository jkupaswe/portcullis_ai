import * as vscode from 'vscode';
import { PortcullisMCPClient } from '../mcp/client';
import { MCPLifecycleManager } from '../mcp/lifecycle';
import { JobManager } from '../jobs/jobManager';
import { Logger } from '../utils/logger';
import { ContextManager } from '../utils/context';
import { getConfig } from '../utils/config';
import { getMCPServerConfig } from '../mcp/serverProvider';
import { setupAgentFile, agentFileExists, refreshCopilotAgents } from '../utils/agentSetup';

interface CommandServices {
    mcpClient: PortcullisMCPClient;
    lifecycleManager: MCPLifecycleManager;
    jobManager: JobManager;
    logger: Logger;
    contextManager: ContextManager;
}

export function registerCommands(
    context: vscode.ExtensionContext,
    services: CommandServices
): void {
    const { mcpClient, lifecycleManager, jobManager, logger } = services;

    // Initialize command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.initialize', async () => {
            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Portcullis requires an open workspace with a git repository.'
                );
                return;
            }

            try {
                await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Initializing Portcullis...',
                        cancellable: false
                    },
                    async () => {
                        await lifecycleManager.start(workspaceRoot);
                    }
                );

                // If agent file exists, refresh Copilot to ensure it's recognized
                if (agentFileExists(workspaceRoot)) {
                    await refreshCopilotAgents();
                }

                vscode.window.showInformationMessage('Portcullis initialized successfully!');
            } catch (error) {
                logger.error('Failed to initialize Portcullis', error);
                vscode.window.showErrorMessage(
                    `Failed to initialize Portcullis: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Start analysis command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.startAnalysis', async () => {
            if (!mcpClient.isConnected()) {
                const action = await vscode.window.showWarningMessage(
                    'Portcullis is not connected. Initialize now?',
                    'Initialize',
                    'Cancel'
                );
                if (action === 'Initialize') {
                    await vscode.commands.executeCommand('portcullis.initialize');
                    if (!mcpClient.isConnected()) {
                        return;
                    }
                } else {
                    return;
                }
            }

            try {
                const config = getConfig();
                await jobManager.startFullAnalysis(config.maxCommitsToAnalyze);
            } catch (error) {
                logger.error('Failed to start analysis', error);
                vscode.window.showErrorMessage(
                    `Failed to start analysis: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Check job status command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.checkJobStatus', async () => {
            const jobs = jobManager.getAllJobs();

            if (jobs.length === 0) {
                vscode.window.showInformationMessage('No analysis jobs found.');
                return;
            }

            const activeJobs = jobs.filter(
                (j) => !['completed', 'failed', 'timeout', 'cancelled'].includes(j.status.state)
            );

            if (activeJobs.length === 0) {
                const lastJob = jobs[jobs.length - 1];
                vscode.window.showInformationMessage(
                    `Last analysis: ${lastJob.status.state} - ${lastJob.status.message || 'No details'}`
                );
            } else {
                const job = activeJobs[0];
                const percent = Math.round(job.status.progress * 100);
                vscode.window.showInformationMessage(
                    `Analysis in progress: ${percent}% - ${job.status.message || 'Running...'}`
                );
            }
        })
    );

    // Cancel job command (via command palette / quick pick)
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.cancelJob', async () => {
            const activeJobs = jobManager.getActiveJobs();

            if (activeJobs.length === 0) {
                vscode.window.showInformationMessage('No active jobs to cancel.');
                return;
            }

            if (activeJobs.length === 1) {
                await jobManager.cancelJob(activeJobs[0].id);
                vscode.window.showInformationMessage('Job cancelled.');
            } else {
                const items = activeJobs.map((j) => ({
                    label: `${j.type} (${Math.round(j.status.progress * 100)}%)`,
                    description: j.id,
                    jobId: j.id
                }));

                const selected = await vscode.window.showQuickPick(items, {
                    placeHolder: 'Select a job to cancel'
                });

                if (selected) {
                    await jobManager.cancelJob(selected.jobId);
                    vscode.window.showInformationMessage('Job cancelled.');
                }
            }
        })
    );

    // Show output command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.showOutput', () => {
            logger.show();
        })
    );

    // Clear cache command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.clearCache', async () => {
            if (!mcpClient.isConnected()) {
                vscode.window.showWarningMessage('Portcullis is not connected. Please initialize first.');
                return;
            }

            const confirm = await vscode.window.showWarningMessage(
                'This will delete all cached analysis data for this repository. You will need to run a fresh analysis afterward.',
                'Clear Cache',
                'Cancel'
            );

            if (confirm !== 'Clear Cache') {
                return;
            }

            try {
                await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Clearing cached analysis...',
                        cancellable: false
                    },
                    async () => {
                        const result = await mcpClient.clearCache();
                        logger.info('Cache cleared', result);
                    }
                );
                vscode.window.showInformationMessage('Cached analysis cleared. Run Start Analysis for a fresh analysis.');
            } catch (error) {
                logger.error('Failed to clear cache', error);
                vscode.window.showErrorMessage(`Failed to clear cache: ${error instanceof Error ? error.message : 'Unknown error'}`);
            }
        })
    );

    // Clear worktrees command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.clearWorktrees', async () => {
            if (!mcpClient.isConnected()) {
                vscode.window.showWarningMessage('Portcullis is not connected. Please initialize first.');
                return;
            }

            try {
                const result = await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Cleaning up orphaned worktrees...',
                        cancellable: false
                    },
                    async () => {
                        return await mcpClient.clearWorktrees();
                    }
                );

                // Parse result to show appropriate message
                if (result.includes('No orphaned worktrees found')) {
                    vscode.window.showInformationMessage('No orphaned worktrees found. System is clean!');
                } else if (result.includes('Directories removed')) {
                    // Extract the freed space from the result
                    const match = result.match(/Disk space freed:\*\* ([\d.]+) MB/);
                    const freedMB = match ? match[1] : 'some';
                    vscode.window.showInformationMessage(`Worktrees cleaned up. Freed ${freedMB} MB of disk space.`);
                } else {
                    vscode.window.showInformationMessage('Worktree cleanup complete.');
                }

                logger.info('Worktrees cleared', result);
            } catch (error) {
                logger.error('Failed to clear worktrees', error);
                vscode.window.showErrorMessage(`Failed to clear worktrees: ${error instanceof Error ? error.message : 'Unknown error'}`);
            }
        })
    );

    // Restart server command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.restartServer', async () => {
            try {
                await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Restarting Portcullis server...',
                        cancellable: false
                    },
                    async () => {
                        await lifecycleManager.restart();
                    }
                );
                vscode.window.showInformationMessage('Portcullis server restarted.');
            } catch (error) {
                logger.error('Failed to restart server', error);
                vscode.window.showErrorMessage(
                    `Failed to restart server: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Quick Safety Check command - works on current file/selection
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.quickSafetyCheck', async () => {
            if (!mcpClient.isConnected()) {
                vscode.window.showWarningMessage('Portcullis is not initialized. Run "Portcullis: Initialize" first.');
                return;
            }

            const editor = vscode.window.activeTextEditor;
            if (!editor) {
                vscode.window.showWarningMessage('No active editor. Open a file to check.');
                return;
            }

            const filePath = vscode.workspace.asRelativePath(editor.document.uri);
            const selection = editor.selection;
            const lineNumber = selection.isEmpty ? undefined : selection.start.line + 1;

            try {
                const result = await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Running safety check...',
                        cancellable: false
                    },
                    async () => {
                        return await mcpClient.callTool('historepo_quick_safety_check', {
                            file_path: filePath,
                            line_number: lineNumber
                        });
                    }
                );

                // Show result in output channel
                logger.info(`Safety Check Results:\n${JSON.stringify(result, null, 2)}`);
                logger.show();
            } catch (error) {
                logger.error('Safety check failed', error);
                vscode.window.showErrorMessage(
                    `Safety check failed: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Why Does This Exist command - explains code purpose
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.whyDoesThisExist', async () => {
            if (!mcpClient.isConnected()) {
                vscode.window.showWarningMessage('Portcullis is not initialized. Run "Portcullis: Initialize" first.');
                return;
            }

            const editor = vscode.window.activeTextEditor;
            if (!editor) {
                vscode.window.showWarningMessage('No active editor. Open a file to analyze.');
                return;
            }

            const filePath = vscode.workspace.asRelativePath(editor.document.uri);
            const selection = editor.selection;

            // Try to get symbol name from selection or word at cursor
            let symbolName: string | undefined;
            if (!selection.isEmpty) {
                symbolName = editor.document.getText(selection);
            } else {
                const wordRange = editor.document.getWordRangeAtPosition(selection.active);
                if (wordRange) {
                    symbolName = editor.document.getText(wordRange);
                }
            }

            try {
                const result = await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Analyzing code origin...',
                        cancellable: false
                    },
                    async () => {
                        return await mcpClient.callTool('historepo_why_does_this_exist', {
                            file_path: filePath,
                            symbol_name: symbolName
                        });
                    }
                );

                logger.info(`Why Does This Exist:\n${JSON.stringify(result, null, 2)}`);
                logger.show();
            } catch (error) {
                logger.error('Analysis failed', error);
                vscode.window.showErrorMessage(
                    `Analysis failed: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Show Symbol History command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.showSymbolHistory', async () => {
            if (!mcpClient.isConnected()) {
                vscode.window.showWarningMessage('Portcullis is not initialized. Run "Portcullis: Initialize" first.');
                return;
            }

            const editor = vscode.window.activeTextEditor;
            if (!editor) {
                vscode.window.showWarningMessage('No active editor. Open a file to see symbol history.');
                return;
            }

            // Get symbol name from selection or word at cursor
            const selection = editor.selection;
            let symbolName: string | undefined;

            if (!selection.isEmpty) {
                symbolName = editor.document.getText(selection);
            } else {
                const wordRange = editor.document.getWordRangeAtPosition(selection.active);
                if (wordRange) {
                    symbolName = editor.document.getText(wordRange);
                }
            }

            if (!symbolName) {
                symbolName = await vscode.window.showInputBox({
                    prompt: 'Enter symbol name to look up',
                    placeHolder: 'e.g., MyClass, myFunction'
                });
            }

            if (!symbolName) {
                return;
            }

            try {
                const result = await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: `Loading history for ${symbolName}...`,
                        cancellable: false
                    },
                    async () => {
                        return await mcpClient.callTool('get_symbol_evolution', {
                            symbol_name: symbolName,
                            include_usages: true
                        });
                    }
                );

                logger.info(`Symbol History for ${symbolName}:\n${JSON.stringify(result, null, 2)}`);
                logger.show();
            } catch (error) {
                logger.error('Failed to get symbol history', error);
                vscode.window.showErrorMessage(
                    `Failed to get symbol history: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Refresh Jobs command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.refreshJobs', async () => {
            try {
                await jobManager.refreshAllJobStatuses();
                vscode.window.showInformationMessage('Job statuses refreshed.');
            } catch (error) {
                logger.error('Failed to refresh jobs', error);
                vscode.window.showErrorMessage(
                    `Failed to refresh jobs: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Show Jobs View command - reveals the jobs panel in sidebar
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.showJobsView', async () => {
            // Reveal the Portcullis view container and focus on jobs view
            // VS Code auto-generates focus commands for tree views as {viewId}.focus
            await vscode.commands.executeCommand('portcullis.jobs.focus');
        })
    );

    // Stop Backend command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.stopBackend', async () => {
            try {
                await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Stopping Portcullis backend...',
                        cancellable: false
                    },
                    async () => {
                        await lifecycleManager.stop();
                    }
                );
                vscode.window.showInformationMessage('Portcullis backend stopped.');
            } catch (error) {
                logger.error('Failed to stop backend', error);
                vscode.window.showErrorMessage(
                    `Failed to stop backend: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Enable MCP Tools command - helps users configure MCP server for Copilot
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.enableMCPTools', async () => {
            try {
                const config = vscode.workspace.getConfiguration();
                const mcpServerConfig = getMCPServerConfig(context);

                // Get existing MCP servers config
                const existingServers = config.get<Record<string, unknown>>('mcp.servers') || {};

                // Merge in Portcullis config
                const updatedServers = {
                    ...existingServers,
                    ...mcpServerConfig
                };

                // Update global settings
                await config.update('mcp.servers', updatedServers, vscode.ConfigurationTarget.Global);

                // Remove from disabled list if present
                const disabledServers = config.get<string[]>('mcp.disabledServers') || [];
                if (disabledServers.includes('portcullis-ai')) {
                    const updatedDisabled = disabledServers.filter(s => s !== 'portcullis-ai');
                    await config.update('mcp.disabledServers', updatedDisabled, vscode.ConfigurationTarget.Global);
                }

                vscode.window.showInformationMessage(
                    '✅ Portcullis MCP tools enabled! Restart VS Code or reload the window for changes to take effect.',
                    'Reload Window'
                ).then(choice => {
                    if (choice === 'Reload Window') {
                        vscode.commands.executeCommand('workbench.action.reloadWindow');
                    }
                });

                logger.info('MCP tools enabled via command');
            } catch (error) {
                logger.error('Failed to enable MCP tools', error);
                vscode.window.showErrorMessage(
                    `Failed to enable MCP tools: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Setup Repository command - creates the agent file for GitHub Copilot
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.setupRepository', async () => {
            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Portcullis requires an open workspace to setup.'
                );
                return;
            }

            // Check if already set up
            if (agentFileExists(workspaceRoot)) {
                const choice = await vscode.window.showInformationMessage(
                    'Historepo Agent is already configured for this repository.',
                    'Reinstall',
                    'Cancel'
                );
                if (choice !== 'Reinstall') {
                    return;
                }
            }

            try {
                const result = await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Setting up Portcullis for this repository...',
                        cancellable: false
                    },
                    async () => {
                        return await setupAgentFile(workspaceRoot);
                    }
                );

                if (result.success) {
                    logger.info(`Agent file created: ${result.message}`);

                    // Refresh Copilot to recognize the new agent
                    await refreshCopilotAgents();

                    const action = await vscode.window.showInformationMessage(
                        '✅ Historepo Agent enabled! You can now use @historepo-agent in GitHub Copilot.',
                        'Open Copilot Chat'
                    );
                    if (action === 'Open Copilot Chat') {
                        vscode.commands.executeCommand('workbench.action.chat.open');
                    }
                } else {
                    throw new Error(result.message);
                }
            } catch (error) {
                logger.error('Failed to setup repository', error);
                vscode.window.showErrorMessage(
                    `Failed to setup repository: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Setup Agent command - forcefully creates/overwrites the agent file
    // Use this if the agent.md file is deleted, corrupted, or manipulated incorrectly
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.setupAgent', async () => {
            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Portcullis requires an open workspace to setup the agent.'
                );
                return;
            }

            try {
                const result = await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Setting up Historepo Agent...',
                        cancellable: false
                    },
                    async () => {
                        return await setupAgentFile(workspaceRoot);
                    }
                );

                if (result.success) {
                    const existed = result.message.includes('Overwrote');
                    logger.info(`Agent file ${existed ? 'overwritten' : 'created'}: ${result.message}`);

                    // Refresh Copilot to recognize the agent
                    await refreshCopilotAgents();

                    vscode.window.showInformationMessage(
                        existed
                            ? '✅ Historepo Agent file has been restored!'
                            : '✅ Historepo Agent is now available in GitHub Copilot.'
                    );
                } else {
                    throw new Error(result.message);
                }
            } catch (error) {
                logger.error('Failed to setup agent', error);
                vscode.window.showErrorMessage(
                    `Failed to setup agent: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );
}

function getWorkspaceRoot(): string | undefined {
    const workspaceFolders = vscode.workspace.workspaceFolders;
    if (workspaceFolders && workspaceFolders.length > 0) {
        return workspaceFolders[0].uri.fsPath;
    }
    return undefined;
}
