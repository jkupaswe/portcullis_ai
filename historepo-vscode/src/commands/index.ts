import * as vscode from 'vscode';
import * as fs from 'fs';
import * as path from 'path';
import * as os from 'os';
import { PortcullisMCPClient } from '../mcp/client';
import { MCPLifecycleManager } from '../mcp/lifecycle';
import { JobManager } from '../jobs/jobManager';
import { Logger } from '../utils/logger';
import { ContextManager } from '../utils/context';
import { getConfig } from '../utils/config';
import { getMCPServerConfig } from '../mcp/serverProvider';
import {
    setupAgentFile,
    agentFileExists,
    refreshCopilotAgents,
    setupCursorIntegration,
    hasCursorMCPConfig,
    hasPortcullisCursorRules,
    isCursorIDE,
} from '../utils/agentSetup';
import { setupCursorRules, setupGlobalCursorMCPConfig } from '../utils/cursorSetup';
import { telemetry } from '../telemetry';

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
            const startTime = Date.now();
            telemetry.commandExecuted('initialize');

            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Portcullis: An open workspace is required to initialize Portcullis.'
                );
                telemetry.error('no_workspace', 'initialize');
                return;
            }

            try {
                await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Portcullis: Initializing Portcullis...',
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

                telemetry.capture('command_completed', {
                    command_name: 'initialize',
                    duration_ms: Date.now() - startTime,
                    success: true
                });
                vscode.window.showInformationMessage('Portcullis: Portcullis initialized successfully!');
            } catch (error) {
                logger.error('Failed to initialize Portcullis', error);
                telemetry.capture('command_completed', {
                    command_name: 'initialize',
                    duration_ms: Date.now() - startTime,
                    success: false,
                    error_type: error instanceof Error ? error.name : 'unknown'
                });
                vscode.window.showErrorMessage(
                    `Portcullis: Failed to initialize Portcullis: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Start analysis command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.startAnalysis', async () => {
            telemetry.commandExecuted('start_analysis');

            if (!mcpClient.isConnected()) {
                const action = await vscode.window.showWarningMessage(
                    'Portcullis: Portcullis Agent is not connected. Initialize now?',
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
                telemetry.error('start_analysis_failed', 'start_analysis');
                vscode.window.showErrorMessage(
                    `Portcullis: Failed to start analysis: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Check job status command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.checkJobStatus', async () => {
            telemetry.commandExecuted('check_job_status');
            const jobs = jobManager.getAllJobs();

            if (jobs.length === 0) {
                vscode.window.showInformationMessage('Portcullis: No analysis jobs found.');
                return;
            }

            const activeJobs = jobs.filter(
                (j) => !['completed', 'failed', 'timeout', 'cancelled'].includes(j.status.state)
            );

            if (activeJobs.length === 0) {
                const lastJob = jobs[jobs.length - 1];
                vscode.window.showInformationMessage(
                    `Portcullis: Status of last analysis: ${lastJob.status.state} - ${lastJob.status.message || 'No details'}`
                );
            } else {
                const job = activeJobs[0];
                const percent = Math.round(job.status.progress * 100);
                vscode.window.showInformationMessage(
                    `Portcullis: Analysis in progress: ${percent}% - ${job.status.message || 'Running...'}`
                );
            }
        })
    );

    // Cancel job command (via command palette / quick pick)
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.cancelJob', async () => {
            telemetry.commandExecuted('cancel_job');
            const activeJobs = jobManager.getActiveJobs();

            if (activeJobs.length === 0) {
                vscode.window.showInformationMessage('Portcullis: No active jobs to cancel.');
                return;
            }

            if (activeJobs.length === 1) {
                await jobManager.cancelJob(activeJobs[0].id);
                vscode.window.showInformationMessage('Portcullis: Job cancelled.');
            } else {
                const items = activeJobs.map((j) => ({
                    label: `${j.type} (${Math.round(j.status.progress * 100)}%)`,
                    description: j.id,
                    jobId: j.id
                }));

                const selected = await vscode.window.showQuickPick(items, {
                    placeHolder: 'Portcullis: Select a job to cancel'
                });

                if (selected) {
                    await jobManager.cancelJob(selected.jobId);
                    vscode.window.showInformationMessage('Portcullis: Job cancelled.');
                }
            }
        })
    );

    // Cancel job from tree view inline button
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.cancelJobFromTree', async (treeItem: { id?: string; job?: { id: string } }) => {
            telemetry.commandExecuted('cancel_job_from_tree', { source: 'tree' });
            // The treeItem can be a JobTreeItem with job property or just have an id
            const jobId = treeItem?.job?.id || treeItem?.id;

            if (!jobId) {
                logger.warn('Cancel from tree: No job ID found in tree item');
                vscode.window.showWarningMessage('Portcullis: Unable to identify the job to cancel.');
                return;
            }

            const job = jobManager.getJob(jobId);
            if (!job) {
                vscode.window.showWarningMessage(`Portcullis: Job ${jobId} not found.`);
                return;
            }

            // Confirm if job has made significant progress
            if (job.status.progress > 0.5) {
                const confirm = await vscode.window.showWarningMessage(
                    `Portcullis: This job is ${Math.round(job.status.progress * 100)}% complete. Cancel anyway?`,
                    'Cancel Job',
                    'Keep Running'
                );
                if (confirm !== 'Cancel Job') {
                    return;
                }
            }

            await jobManager.cancelJob(jobId);
            logger.info(`Job ${jobId} cancelled from sidebar`);
        })
    );

    // Show output command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.showOutput', () => {
            telemetry.commandExecuted('show_output');
            logger.show();
        })
    );

    // Restart server command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.restartServer', async () => {
            telemetry.commandExecuted('restart_server');
            try {
                await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Portcullis: Restarting server...',
                        cancellable: false
                    },
                    async () => {
                        await lifecycleManager.restart();
                    }
                );
                vscode.window.showInformationMessage('Portcullis: Server restarted.');
            } catch (error) {
                logger.error('Failed to restart server', error);
                vscode.window.showErrorMessage(
                    `Portcullis: Failed to restart server: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Quick Safety Check command - works on current file/selection
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.quickSafetyCheck', async () => {
            const startTime = Date.now();
            telemetry.commandExecuted('quick_safety_check');

            if (!mcpClient.isConnected()) {
                vscode.window.showWarningMessage('Portcullis: Portcullis Agent is not initialized. Run "Portcullis: Initialize" first.');
                telemetry.error('not_connected', 'quick_safety_check');
                return;
            }

            const editor = vscode.window.activeTextEditor;
            if (!editor) {
                vscode.window.showWarningMessage('Portcullis: No active editor. Open a file to check.');
                return;
            }

            const filePath = vscode.workspace.asRelativePath(editor.document.uri);
            const selection = editor.selection;
            const lineNumber = selection.isEmpty ? undefined : selection.start.line + 1;

            try {
                const result = await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Portcullis: Running safety check...',
                        cancellable: false
                    },
                    async () => {
                        return await mcpClient.callTool('historepo_quick_safety_check', {
                            file_path: filePath,
                            line_number: lineNumber
                        });
                    }
                );

                telemetry.capture('safety_check_completed', {
                    duration_ms: Date.now() - startTime,
                    has_selection: !selection.isEmpty
                });

                // Show result in output channel
                logger.info(`Safety Check Results:\n${JSON.stringify(result, null, 2)}`);
                logger.show();
            } catch (error) {
                logger.error('Safety check failed', error);
                telemetry.capture('safety_check_failed', {
                    duration_ms: Date.now() - startTime,
                    error_type: error instanceof Error ? error.name : 'unknown'
                });
                vscode.window.showErrorMessage(
                    `Portcullis: Safety check failed: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Why Does This Exist command - explains code purpose
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.whyDoesThisExist', async () => {
            const startTime = Date.now();
            telemetry.commandExecuted('why_does_this_exist');

            if (!mcpClient.isConnected()) {
                vscode.window.showWarningMessage('Portcullis: Portcullis Agent is not initialized. Run "Portcullis: Initialize" first.');
                telemetry.error('not_connected', 'why_does_this_exist');
                return;
            }

            const editor = vscode.window.activeTextEditor;
            if (!editor) {
                vscode.window.showWarningMessage('Portcullis: No active editor. Open a file to analyze.');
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
                        title: 'Portcullis: Analyzing code origin...',
                        cancellable: false
                    },
                    async () => {
                        return await mcpClient.callTool('historepo_why_does_this_exist', {
                            file_path: filePath,
                            symbol_name: symbolName
                        });
                    }
                );

                telemetry.capture('why_exists_completed', {
                    duration_ms: Date.now() - startTime,
                    has_symbol: !!symbolName
                });

                logger.info(`Why Does This Exist:\n${JSON.stringify(result, null, 2)}`);
                logger.show();
            } catch (error) {
                logger.error('Analysis failed', error);
                telemetry.capture('why_exists_failed', {
                    duration_ms: Date.now() - startTime,
                    error_type: error instanceof Error ? error.name : 'unknown'
                });
                vscode.window.showErrorMessage(
                    `Portcullis: Analysis failed: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Show Symbol History command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.showSymbolHistory', async () => {
            telemetry.commandExecuted('show_symbol_history');

            if (!mcpClient.isConnected()) {
                vscode.window.showWarningMessage('Portcullis: Not initialized. Run "Portcullis: Initialize" first.');
                telemetry.error('not_connected', 'show_symbol_history');
                return;
            }

            const editor = vscode.window.activeTextEditor;
            if (!editor) {
                vscode.window.showWarningMessage('Portcullis: No active editor. Open a file to see symbol history.');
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
                    prompt: 'Portcullis: Enter symbol name to look up',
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
                        title: `Portcullis: Loading history for ${symbolName}...`,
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
                    `Portcullis: Failed to get symbol history: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Refresh Jobs command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.refreshJobs', async () => {
            telemetry.commandExecuted('refresh_jobs');
            try {
                await jobManager.refreshAllJobStatuses();
                vscode.window.showInformationMessage('Portcullis: Job statuses refreshed.');
            } catch (error) {
                logger.error('Failed to refresh jobs', error);
                telemetry.error('refresh_jobs_failed', 'refresh_jobs');
                vscode.window.showErrorMessage(
                    `Portcullis: Failed to refresh jobs: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Show Jobs View command - reveals the jobs panel in sidebar
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.showJobsView', async () => {
            telemetry.commandExecuted('show_jobs_view');
            // Reveal the Portcullis view container and focus on jobs view
            // VS Code auto-generates focus commands for tree views as {viewId}.focus
            await vscode.commands.executeCommand('portcullis.jobs.focus');
        })
    );

    // Stop Backend command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.stopBackend', async () => {
            telemetry.commandExecuted('stop_backend');
            try {
                await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Portcullis: Stopping backend...',
                        cancellable: false
                    },
                    async () => {
                        await lifecycleManager.stop();
                    }
                );
                vscode.window.showInformationMessage('Portcullis: Backend stopped.');
            } catch (error) {
                logger.error('Failed to stop backend', error);
                vscode.window.showErrorMessage(
                    `Portcullis: Failed to stop backend: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Enable MCP Tools command - only needed for Cursor, VS Code uses API registration
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.enableMCPTools', async () => {
            telemetry.commandExecuted('enable_mcp_tools');

            // This command is only needed for Cursor - VS Code registers via API
            if (!isCursorIDE()) {
                vscode.window.showInformationMessage(
                    'Portcullis: MCP tools are already available in VS Code. The extension registers automatically via the VS Code API.',
                    'OK'
                );
                return;
            }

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
                if (disabledServers.includes('Portcullis AI Guardrails')) {
                    const updatedDisabled = disabledServers.filter(s => s !== 'Portcullis AI Guardrails');
                    await config.update('mcp.disabledServers', updatedDisabled, vscode.ConfigurationTarget.Global);
                }

                vscode.window.showInformationMessage(
                    'Portcullis: MCP tools enabled! Restart Cursor or reload the window for changes to take effect.',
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
                    `Portcullis: Failed to enable MCP tools: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Setup Repository command - creates the agent file for GitHub Copilot
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.setupRepository', async () => {
            telemetry.commandExecuted('setup_repository');

            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Portcullis: An open workspace is required to setup the repository.'
                );
                telemetry.error('no_workspace', 'setup_repository');
                return;
            }

            // Check if already set up
            if (agentFileExists(workspaceRoot)) {
                const choice = await vscode.window.showInformationMessage(
                    'Portcullis: Portcullis Agent is already configured for this repository.',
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
                        title: 'Portcullis: Initializing Portcullis Agent for this repository...',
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

                    // Prompt user to reload window so Copilot can detect the new agent
                    const action = await vscode.window.showInformationMessage(
                        'Portcullis: Portcullis Agent enabled! Reload the window for changes to take effect.',
                        'Reload Window',
                        'Later'
                    );
                    if (action === 'Reload Window') {
                        await vscode.commands.executeCommand('workbench.action.reloadWindow');
                    }
                } else {
                    throw new Error(result.message);
                }
            } catch (error) {
                logger.error('Failed to setup repository', error);
                vscode.window.showErrorMessage(
                    `Portcullis: Failed to initialize Portcullis Agent for this repository: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Setup Agent command - forcefully creates/overwrites the agent file
    // Use this if the agent.md file is deleted, corrupted, or manipulated incorrectly
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.setupAgent', async () => {
            telemetry.commandExecuted('setup_agent');

            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Portcullis: An open workspace is required to setup the agent.'
                );
                telemetry.error('no_workspace', 'setup_agent');
                return;
            }

            try {
                const result = await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Portcullis: Initializing Portcullis Agent...',
                        cancellable: false
                    },
                    async () => {
                        return await setupAgentFile(workspaceRoot);
                    }
                );

                if (result.success) {
                    const existed = result.message.includes('Updated');
                    logger.info(`Agent file ${existed ? 'updated' : 'created'}: ${result.message}`);

                    // Refresh Copilot to recognize the agent
                    await refreshCopilotAgents();

                    // Prompt user to reload window so Copilot can detect the new agent
                    const action = await vscode.window.showInformationMessage(
                        existed
                            ? 'Portcullis: Portcullis Agent file has been restored! Reload the window for changes to take effect.'
                            : 'Portcullis: Portcullis Agent enabled! Reload the window for changes to take effect.',
                        'Reload Window',
                        'Later'
                    );
                    if (action === 'Reload Window') {
                        await vscode.commands.executeCommand('workbench.action.reloadWindow');
                    }
                } else {
                    throw new Error(result.message);
                }
            } catch (error) {
                logger.error('Failed to setup agent', error);
                vscode.window.showErrorMessage(
                    `Portcullis: Failed to setup Portcullis Agent for this repository: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Clear Cache command - removes Portcullis extension cache stored on this machine
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.clearCache', async () => {
            const startTime = Date.now();
            telemetry.commandExecuted('clear_cache');

            // Confirm with user
            const confirm = await vscode.window.showWarningMessage(
                'Portcullis: This will delete the Portcullis cache data stored on this machine. You will need to re-run analysis after clearing. Continue?',
                { modal: true },
                'Clear Cache',
                'Cancel'
            );

            if (confirm !== 'Clear Cache') {
                return;
            }

            let cacheStats: { directoriesRemoved: number; bytesFreed: number } | undefined;

            try {
                cacheStats = await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Portcullis: Clearing Portcullis cache...',
                        cancellable: false
                    },
                    async (progress) => {
                        // Stop the backend first to avoid file locks
                        if (mcpClient.isConnected()) {
                            progress.report({ message: 'Portcullis: Stopping backend...' });
                            await lifecycleManager.stop();
                        }

                        progress.report({ message: 'Portcullis: Removing cached data...' });

                        const stats = await clearPortcullisCache(logger);

                        logger.info(`Cache cleared: ${stats.directoriesRemoved} directories, ${stats.bytesFreed} bytes freed`);

                        return stats;
                    }
                );

                telemetry.capture('command_completed', {
                    command_name: 'clear_cache',
                    duration_ms: Date.now() - startTime,
                    success: true,
                    directories_removed: cacheStats.directoriesRemoved,
                    bytes_freed: cacheStats.bytesFreed
                });

                const freedMessage = cacheStats.bytesFreed > 0
                    ? `Freed ${formatBytes(cacheStats.bytesFreed)}.`
                    : '';

                const restartChoice = await vscode.window.showInformationMessage(
                    `Portcullis: Cache cleared successfully! ${freedMessage} Would you like to restart the backend?`,
                    'Restart',
                    'Later'
                );

                if (restartChoice === 'Restart') {
                    const workspaceRoot = getWorkspaceRoot();
                    if (workspaceRoot) {
                        await lifecycleManager.start(workspaceRoot);
                        vscode.window.showInformationMessage('Portcullis: Portcullis Agent restarted. Run "Start Full Analysis" to rebuild the index.');
                    }
                }
            } catch (error) {
                logger.error('Failed to clear cache', error);
                telemetry.capture('command_completed', {
                    command_name: 'clear_cache',
                    duration_ms: Date.now() - startTime,
                    success: false,
                    error_type: error instanceof Error ? error.name : 'unknown'
                });
                vscode.window.showErrorMessage(
                    `Portcullis: Failed to clear cache: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Setup Cursor IDE Integration - full setup command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.setupCursor', async () => {
            telemetry.commandExecuted('setup_cursor');

            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Portcullis: An open workspace is required to setup Cursor integration.'
                );
                telemetry.error('no_workspace', 'setup_cursor');
                return;
            }

            // Check current status
            const hasMCP = hasCursorMCPConfig(workspaceRoot);
            const hasRules = hasPortcullisCursorRules(workspaceRoot);

            if (hasMCP && hasRules) {
                const choice = await vscode.window.showInformationMessage(
                    'Portcullis: Cursor integration is already configured. Reinstall?',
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
                        title: 'Portcullis: Initializing Cursor IDE integration...',
                        cancellable: false
                    },
                    async () => {
                        return await setupCursorIntegration(context, workspaceRoot, {
                            setupMCP: true,
                            setupRules: true,
                            rulesMode: 'overwrite',
                            updateGitignore: true,
                        });
                    }
                );

                if (result.success) {
                    logger.info(`Cursor setup complete: ${result.messages.join('; ')}`);

                    vscode.window.showInformationMessage(
                        'Portcullis: Cursor IDE integration configured! The Portcullis MCP server is now available.',
                        'View Files'
                    ).then(choice => {
                        if (choice === 'View Files') {
                            // Open .cursor folder in explorer
                            const cursorUri = vscode.Uri.file(path.join(workspaceRoot, '.cursor'));
                            vscode.commands.executeCommand('revealFileInOS', cursorUri);
                        }
                    });
                } else {
                    throw new Error(result.messages.join('; '));
                }
            } catch (error) {
                logger.error('Failed to setup Cursor integration', error);
                vscode.window.showErrorMessage(
                    `Portcullis: Failed to initialize Cursor integration: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Create .cursorrules File command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.setupCursorRules', async () => {
            telemetry.commandExecuted('setup_cursor_rules');

            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Portcullis: An open workspace is required to create .cursorrules.'
                );
                telemetry.error('no_workspace', 'setup_cursor_rules');
                return;
            }

            // Check if .cursorrules already exists
            const hasRules = hasPortcullisCursorRules(workspaceRoot);
            let mode: 'overwrite' | 'append' | 'skip' = 'overwrite';

            if (hasRules) {
                const choice = await vscode.window.showWarningMessage(
                    'Portcullis: .cursorrules already contains rules for Portcullis. Would you like to overwrite them?',
                    'Overwrite',
                    'Cancel'
                );
                if (choice !== 'Overwrite') {
                    return;
                }
            } else if (fs.existsSync(path.join(workspaceRoot, '.cursorrules'))) {
                const choice = await vscode.window.showWarningMessage(
                    'Portcullis: An existing .cursorrules file was found. How would you like to proceed?',
                    'Append Portcullis Rules',
                    'Replace Entirely',
                    'Cancel'
                );
                if (choice === 'Append Portcullis Rules') {
                    mode = 'append';
                } else if (choice === 'Replace Entirely') {
                    mode = 'overwrite';
                } else {
                    return;
                }
            }

            try {
                const result = await setupCursorRules(workspaceRoot, mode);

                if (result.success) {
                    logger.info(`Portcullis: Cursor rules setup: ${result.message}`);

                    // Open the file
                    const rulesUri = vscode.Uri.file(path.join(workspaceRoot, '.cursorrules'));
                    await vscode.window.showTextDocument(rulesUri);

                    vscode.window.showInformationMessage(
                        `Portcullis: ${result.message}`
                    );
                } else {
                    throw new Error(result.message);
                }
            } catch (error) {
                logger.error('Portcullis: Failed to create .cursorrules', error);
                vscode.window.showErrorMessage(
                    `Portcullis: Failed to create .cursorrules: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Setup Cursor MCP Config command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.setupCursorMCP', async () => {
            telemetry.commandExecuted('setup_cursor_mcp');

            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Portcullis: An open workspace is required to setup Cursor MCP.'
                );
                telemetry.error('no_workspace', 'setup_cursor_mcp');
                return;
            }

            // Ask if they want workspace-level or global config
            const scope = await vscode.window.showQuickPick(
                [
                    {
                        label: 'Workspace Only',
                        description: 'Create .cursor/mcp.json in this workspace',
                        value: 'workspace'
                    },
                    {
                        label: 'Global (All Workspaces)',
                        description: 'Create ~/.cursor/mcp.json for all Cursor workspaces',
                        value: 'global'
                    },
                    {
                        label: 'Both',
                        description: 'Create both workspace and global config',
                        value: 'both'
                    }
                ],
                {
                    placeHolder: 'Where should the MCP server be configured?'
                }
            );

            if (!scope) {
                return;
            }

            try {
                const results: string[] = [];
                let allSuccess = true;

                if (scope.value === 'workspace' || scope.value === 'both') {
                    const workspaceResult = await setupCursorIntegration(context, workspaceRoot, {
                        setupMCP: true,
                        setupRules: false,
                        updateGitignore: true,
                    });
                    results.push(`Workspace: ${workspaceResult.messages.join(', ')}`);
                    if (!workspaceResult.success) {
                        allSuccess = false;
                    }
                }

                if (scope.value === 'global' || scope.value === 'both') {
                    const globalResult = await setupGlobalCursorMCPConfig(context);
                    results.push(`Global: ${globalResult.message}`);
                    if (!globalResult.success) {
                        allSuccess = false;
                    }
                }

                logger.info(`Cursor MCP setup: ${results.join('; ')}`);

                const status = allSuccess ? 'configured' : 'partially configured';
                vscode.window.showInformationMessage(
                    `Portcullis: Cursor MCP ${status}! ${results.join('. ')}`,
                    'View Config'
                ).then(async choice => {
                    if (choice === 'View Config') {
                        const configPath = scope.value === 'global'
                            ? path.join(process.env.HOME || process.env.USERPROFILE || '', '.cursor', 'mcp.json')
                            : path.join(workspaceRoot, '.cursor', 'mcp.json');
                        const configUri = vscode.Uri.file(configPath);
                        await vscode.window.showTextDocument(configUri);
                    }
                });
            } catch (error) {
                logger.error('Failed to setup Cursor MCP config', error);
                vscode.window.showErrorMessage(
                    `Portcullis: Failed to initialize Cursor MCP config: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );
}

/**
 * Clear all Portcullis cached data for a fresh start.
 */
async function clearPortcullisCache(logger: Logger): Promise<{ directoriesRemoved: number; bytesFreed: number }> {
    let directoriesRemoved = 0;
    let bytesFreed = 0;

    // Get the storage path
    const historepoPath = process.env.HISTOREPO_STORAGE_PATH || path.join(os.homedir(), '.historepo');

    // Validate the path is safe to delete
    if (!isValidCachePath(historepoPath)) {
        logger.error(`Refusing to delete unsafe path: ${historepoPath}`);
        throw new Error('Invalid cache path configuration');
    }

    // Clear main storage directory
    if (fs.existsSync(historepoPath)) {
        const stats = getDirectorySize(historepoPath);
        bytesFreed += stats.size;

        await removeDirectoryRecursive(historepoPath);
        directoriesRemoved++;
        logger.info(`Removed cache: ${historepoPath} (${formatBytes(stats.size)})`);
    }

    // Clear temporary directories
    const tempDir = os.tmpdir();
    try {
        const tempEntries = fs.readdirSync(tempDir, { withFileTypes: true });
        for (const entry of tempEntries) {
            if (entry.isDirectory() && entry.name.startsWith('historepo_worktrees_')) {
                const worktreePath = path.join(tempDir, entry.name);
                try {
                    const stats = getDirectorySize(worktreePath);
                    bytesFreed += stats.size;
                    await removeDirectoryRecursive(worktreePath);
                    directoriesRemoved++;
                    logger.info(`Removed temp directory: ${worktreePath}`);
                } catch (err) {
                    logger.warn(`Failed to remove temp directory ${worktreePath}: ${err}`);
                }
            }
        }
    } catch (err) {
        logger.warn(`Failed to scan temp directory: ${err}`);
    }

    return { directoriesRemoved, bytesFreed };
}

/**
 * Validate that a path is safe to delete (not a system directory).
 * Guards against subdirectory attacks and symlink bypasses.
 */
function isValidCachePath(cachePath: string): boolean {
    const resolved = path.resolve(cachePath);
    const homeDir = os.homedir();

    // Resolve symlinks to get the real path (if the path exists)
    let realPath = resolved;
    try {
        realPath = fs.realpathSync(resolved);
    } catch {
        // Path doesn't exist yet, use resolved path
    }

    // Forbidden root directories - the path must not be inside these
    // Note: /home is not included because user home directories are inside /home
    const forbiddenRoots = [
        '/etc',
        '/usr',
        '/bin',
        '/sbin',
        '/var',
        '/tmp',
        '/root',
        '/lib',
        '/lib64',
        '/boot',
        '/dev',
        '/proc',
        '/sys',
        // Windows system paths
        'C:\\Windows',
        'C:\\Program Files',
        'C:\\Program Files (x86)',
    ].map(p => path.resolve(p));

    // Check if real path is inside any forbidden root
    for (const forbidden of forbiddenRoots) {
        if (realPath === forbidden || realPath.startsWith(forbidden + path.sep)) {
            return false;
        }
    }

    // Forbidden exact paths (these specific paths, but not their subdirectories)
    const forbiddenExact = [
        '/',
        '/home',
        homeDir,
        path.join(homeDir, 'Documents'),
        path.join(homeDir, 'Desktop'),
        path.join(homeDir, 'Downloads'),
        // Windows
        'C:\\',
        'C:\\Users',
        process.env.USERPROFILE || '',
    ].filter(p => p.length > 0).map(p => path.resolve(p));

    if (forbiddenExact.includes(realPath)) {
        return false;
    }

    // Path must be a subdirectory of home (not home itself, and not outside home)
    const resolvedHome = path.resolve(homeDir);
    if (!realPath.startsWith(resolvedHome + path.sep)) {
        return false;
    }

    return true;
}

/**
 * Get the total size of a directory recursively.
 */
function getDirectorySize(dirPath: string): { size: number; fileCount: number } {
    let size = 0;
    let fileCount = 0;

    const processDirectory = (currentPath: string) => {
        try {
            const entries = fs.readdirSync(currentPath, { withFileTypes: true });
            for (const entry of entries) {
                const fullPath = path.join(currentPath, entry.name);
                if (entry.isDirectory()) {
                    processDirectory(fullPath);
                } else if (entry.isFile()) {
                    try {
                        const stats = fs.statSync(fullPath);
                        size += stats.size;
                        fileCount++;
                    } catch {
                        // Ignore files we can't stat
                    }
                }
            }
        } catch {
            // Ignore directories we can't read
        }
    };

    processDirectory(dirPath);
    return { size, fileCount };
}

/**
 * Remove a directory and all its contents recursively.
 */
async function removeDirectoryRecursive(dirPath: string): Promise<void> {
    if (!fs.existsSync(dirPath)) {
        return;
    }

    // Use fs.rm with recursive option (Node 14.14+)
    await fs.promises.rm(dirPath, { recursive: true, force: true });
}

/**
 * Format bytes as human-readable string.
 */
function formatBytes(bytes: number): string {
    if (bytes === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
    const i = Math.min(Math.floor(Math.log(bytes) / Math.log(k)), sizes.length - 1);
    return `${parseFloat((bytes / Math.pow(k, i)).toFixed(2))} ${sizes[i]}`;
}

function getWorkspaceRoot(): string | undefined {
    const workspaceFolders = vscode.workspace.workspaceFolders;
    if (workspaceFolders && workspaceFolders.length > 0) {
        return workspaceFolders[0].uri.fsPath;
    }
    return undefined;
}
