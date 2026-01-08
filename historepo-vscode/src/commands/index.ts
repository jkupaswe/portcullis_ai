import * as vscode from 'vscode';
import { PortcullisMCPClient } from '../mcp/client';
import { MCPLifecycleManager } from '../mcp/lifecycle';
import { JobManager } from '../jobs/jobManager';
import { Logger } from '../utils/logger';
import { ContextManager } from '../utils/context';
import { getConfig } from '../utils/config';
import { getMCPServerConfig } from '../mcp/serverProvider';
import { setupAgentFile, agentFileExists, refreshCopilotAgents } from '../utils/agentSetup';
import { telemetry } from '../telemetry';

/**
 * Set Copilot context for command invocations.
 * Commands can be invoked directly from the command palette, keybindings, or the UI.
 */
function setCommandContext(): void {
    telemetry.setCopilotContext({
        agentMode: 'direct-command',
        invocationSource: 'command',
        // Model is unknown when invoked directly from command palette
        model: telemetry.copilotContext.model !== 'unknown'
            ? telemetry.copilotContext.model
            : 'unknown'
    });
}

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
            setCommandContext();
            const startTime = Date.now();
            telemetry.commandExecuted('initialize');

            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Portcullis requires an open workspace with a git repository.'
                );
                telemetry.error('no_workspace', 'initialize');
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

                telemetry.capture('command_completed', {
                    command_name: 'initialize',
                    duration_ms: Date.now() - startTime,
                    success: true
                });
                vscode.window.showInformationMessage('Portcullis initialized successfully!');
            } catch (error) {
                logger.error('Failed to initialize Portcullis', error);
                telemetry.capture('command_completed', {
                    command_name: 'initialize',
                    duration_ms: Date.now() - startTime,
                    success: false,
                    error_type: error instanceof Error ? error.name : 'unknown'
                });
                vscode.window.showErrorMessage(
                    `Failed to initialize Portcullis: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Start analysis command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.startAnalysis', async () => {
            setCommandContext();
            telemetry.commandExecuted('start_analysis');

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
                telemetry.error('start_analysis_failed', 'start_analysis');
                vscode.window.showErrorMessage(
                    `Failed to start analysis: ${error instanceof Error ? error.message : 'Unknown error'}`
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
            telemetry.commandExecuted('cancel_job');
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

    // Cancel job from tree view inline button
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.cancelJobFromTree', async (treeItem: { id?: string; job?: { id: string } }) => {
            telemetry.commandExecuted('cancel_job_from_tree', { source: 'tree' });
            // The treeItem can be a JobTreeItem with job property or just have an id
            const jobId = treeItem?.job?.id || treeItem?.id;

            if (!jobId) {
                logger.warn('Cancel from tree: No job ID found in tree item');
                vscode.window.showWarningMessage('Unable to identify the job to cancel.');
                return;
            }

            const job = jobManager.getJob(jobId);
            if (!job) {
                vscode.window.showWarningMessage(`Job ${jobId} not found.`);
                return;
            }

            // Confirm if job has made significant progress
            if (job.status.progress > 0.5) {
                const confirm = await vscode.window.showWarningMessage(
                    `This job is ${Math.round(job.status.progress * 100)}% complete. Cancel anyway?`,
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
            setCommandContext();
            const startTime = Date.now();
            telemetry.commandExecuted('quick_safety_check');

            if (!mcpClient.isConnected()) {
                vscode.window.showWarningMessage('Portcullis is not initialized. Run "Portcullis: Initialize" first.');
                telemetry.error('not_connected', 'quick_safety_check');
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
                    `Safety check failed: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Why Does This Exist command - explains code purpose
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.whyDoesThisExist', async () => {
            setCommandContext();
            const startTime = Date.now();
            telemetry.commandExecuted('why_does_this_exist');

            if (!mcpClient.isConnected()) {
                vscode.window.showWarningMessage('Portcullis is not initialized. Run "Portcullis: Initialize" first.');
                telemetry.error('not_connected', 'why_does_this_exist');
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
                    `Analysis failed: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Show Symbol History command
    context.subscriptions.push(
        vscode.commands.registerCommand('portcullis.showSymbolHistory', async () => {
            telemetry.commandExecuted('show_symbol_history');

            if (!mcpClient.isConnected()) {
                vscode.window.showWarningMessage('Portcullis is not initialized. Run "Portcullis: Initialize" first.');
                telemetry.error('not_connected', 'show_symbol_history');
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
            telemetry.commandExecuted('refresh_jobs');
            try {
                await jobManager.refreshAllJobStatuses();
                vscode.window.showInformationMessage('Job statuses refreshed.');
            } catch (error) {
                logger.error('Failed to refresh jobs', error);
                telemetry.error('refresh_jobs_failed', 'refresh_jobs');
                vscode.window.showErrorMessage(
                    `Failed to refresh jobs: ${error instanceof Error ? error.message : 'Unknown error'}`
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
            telemetry.commandExecuted('enable_mcp_tools');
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
            telemetry.commandExecuted('setup_repository');

            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Portcullis requires an open workspace to setup.'
                );
                telemetry.error('no_workspace', 'setup_repository');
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
            telemetry.commandExecuted('setup_agent');

            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Portcullis requires an open workspace to setup the agent.'
                );
                telemetry.error('no_workspace', 'setup_agent');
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
