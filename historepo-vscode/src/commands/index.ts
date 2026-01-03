import * as vscode from 'vscode';
import { HistorepoMCPClient } from '../mcp/client';
import { MCPLifecycleManager } from '../mcp/lifecycle';
import { JobManager } from '../jobs/jobManager';
import { Logger } from '../utils/logger';
import { ContextManager } from '../utils/context';
import { getConfig } from '../utils/config';

interface CommandServices {
    mcpClient: HistorepoMCPClient;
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
        vscode.commands.registerCommand('historepo.initialize', async () => {
            const workspaceRoot = getWorkspaceRoot();
            if (!workspaceRoot) {
                vscode.window.showErrorMessage(
                    'Historepo requires an open workspace with a git repository.'
                );
                return;
            }

            try {
                await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Initializing Historepo...',
                        cancellable: false
                    },
                    async () => {
                        await lifecycleManager.start(workspaceRoot);
                    }
                );
                vscode.window.showInformationMessage('Historepo initialized successfully!');
            } catch (error) {
                logger.error('Failed to initialize Historepo', error);
                vscode.window.showErrorMessage(
                    `Failed to initialize Historepo: ${error instanceof Error ? error.message : 'Unknown error'}`
                );
            }
        })
    );

    // Start analysis command
    context.subscriptions.push(
        vscode.commands.registerCommand('historepo.startAnalysis', async () => {
            if (!mcpClient.isConnected()) {
                const action = await vscode.window.showWarningMessage(
                    'Historepo is not connected. Initialize now?',
                    'Initialize',
                    'Cancel'
                );
                if (action === 'Initialize') {
                    await vscode.commands.executeCommand('historepo.initialize');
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
        vscode.commands.registerCommand('historepo.checkJobStatus', async () => {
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

    // Cancel job command
    context.subscriptions.push(
        vscode.commands.registerCommand('historepo.cancelJob', async () => {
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
        vscode.commands.registerCommand('historepo.showOutput', () => {
            logger.show();
        })
    );

    // Restart server command
    context.subscriptions.push(
        vscode.commands.registerCommand('historepo.restartServer', async () => {
            try {
                await vscode.window.withProgress(
                    {
                        location: vscode.ProgressLocation.Notification,
                        title: 'Restarting Historepo server...',
                        cancellable: false
                    },
                    async () => {
                        await lifecycleManager.restart();
                    }
                );
                vscode.window.showInformationMessage('Historepo server restarted.');
            } catch (error) {
                logger.error('Failed to restart server', error);
                vscode.window.showErrorMessage(
                    `Failed to restart server: ${error instanceof Error ? error.message : 'Unknown error'}`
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