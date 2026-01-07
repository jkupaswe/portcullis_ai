import * as vscode from 'vscode';
import { PortcullisMCPClient } from '../mcp/client';
import { JobStatus, JobState } from '../mcp/protocol';
import { Logger } from '../utils/logger';
import { getConfig } from '../utils/config';
export { JobState } from '../mcp/protocol';


export interface TrackedJob {
    id: string;
    type: 'full_analysis' | 'safety_check' | 'symbol_evolution';
    startedAt: Date;
    status: JobStatus;
}

export class JobManager implements vscode.Disposable {
    private jobs: Map<string, TrackedJob> = new Map();
    private pollingIntervals: Map<string, NodeJS.Timeout> = new Map();
    private _onJobUpdate = new vscode.EventEmitter<TrackedJob>();
    private _onJobComplete = new vscode.EventEmitter<TrackedJob>();
    private _onJobsClear = new vscode.EventEmitter<void>();

    readonly onJobUpdate = this._onJobUpdate.event;
    readonly onJobComplete = this._onJobComplete.event;
    readonly onJobsClear = this._onJobsClear.event;

    constructor(
        private client: PortcullisMCPClient,
        private logger: Logger
    ) {}

    async startFullAnalysis(maxCommits: number = 100, forceFull: boolean = false): Promise<string> {
        if (!this.client.isConnected()) {
            throw new Error('MCP server not connected. Please initialize Portcullis first.');
        }

        // Log current state before starting
        this.logger.info(`Starting full analysis with max_commits=${maxCommits}, force_full=${forceFull}`);
        this.logger.info(`Current jobs before start: ${this.jobs.size}, active polls: ${this.pollingIntervals.size}`);

        const jobId = await this.client.startFullAnalysis(maxCommits, forceFull);

        const job: TrackedJob = {
            id: jobId,
            type: 'full_analysis',
            startedAt: new Date(),
            status: {
                state: JobState.PENDING,
                progress: 0,
                elapsed_seconds: 0
            }
        };

        this.jobs.set(jobId, job);
        this.startPolling(jobId);

        // Only show progress notification popup if user has enabled it
        // By default, we use the non-obtrusive status bar indicator
        const config = getConfig();
        if (config.showProgressNotifications) {
            this.showProgressNotification(job);
        }

        this.logger.info(`Analysis job started: ${jobId}`);
        return jobId;
    }

    private async showProgressNotification(job: TrackedJob): Promise<void> {
        await vscode.window.withProgress(
            {
                location: vscode.ProgressLocation.Notification,
                title: 'Portcullis Analysis',
                cancellable: true
            },
            async (progress, token) => {
                return new Promise<void>((resolve) => {
                    let lastProgress = 0;

                    const updateHandler = (updated: TrackedJob) => {
                        if (updated.id === job.id) {
                            const increment = (updated.status.progress * 100) - lastProgress;
                            lastProgress = updated.status.progress * 100;

                            progress.report({
                                message: this.formatProgressMessage(updated),
                                increment: increment > 0 ? increment : 0
                            });
                        }
                    };

                    const completeHandler = (completed: TrackedJob) => {
                        if (completed.id === job.id) {
                            this._onJobUpdate.event(updateHandler);
                            this._onJobComplete.event(completeHandler);
                            resolve();
                        }
                    };

                    this._onJobUpdate.event(updateHandler);
                    this._onJobComplete.event(completeHandler);

                    token.onCancellationRequested(() => {
                        this.cancelJob(job.id).catch((error) => {
                            this.logger.error('Failed to cancel job', error);
                        });
                        resolve();
                    });
                });
            }
        );
    }

    private formatProgressMessage(job: TrackedJob): string {
        const percent = Math.round(job.status.progress * 100);
        const message = job.status.message || 'Analyzing...';
        return `${percent}% - ${message}`;
    }

    private startPolling(jobId: string): void {
        const config = getConfig();
        const interval = setInterval(async () => {
            try {
                const status = await this.client.checkJobStatus(jobId);
                const job = this.jobs.get(jobId);

                if (job) {
                    job.status = status;
                    this._onJobUpdate.fire(job);

                    if (this.isTerminalState(status.state)) {
                        this.stopPolling(jobId);
                        this._onJobComplete.fire(job);
                        this.logger.info(`Job ${jobId} completed with state: ${status.state}`);
                    }
                }
            } catch (error) {
                this.logger.error(`Failed to poll job ${jobId}`, error);
                // Don't stop polling on transient errors
            }
        }, config.jobPollingInterval);

        this.pollingIntervals.set(jobId, interval);
    }

    private stopPolling(jobId: string): void {
        const interval = this.pollingIntervals.get(jobId);
        if (interval) {
            clearInterval(interval);
            this.pollingIntervals.delete(jobId);
        }
    }

    /**
     * Check if a job state is terminal (completed/failed/etc).
     * Accepts both JobState enum values and string values.
     */
    private isTerminalState(state: JobState | string): boolean {
        const terminalStates = [
            JobState.COMPLETED,
            JobState.FAILED,
            JobState.TIMEOUT,
            JobState.CANCELLED,
            'completed',
            'failed',
            'timeout',
            'cancelled'
        ];
        return terminalStates.includes(state as JobState);
    }

    async cancelJob(jobId: string): Promise<void> {
        this.logger.info(`Cancelling job: ${jobId}`);
        this.stopPolling(jobId);

        // Tell the backend to cancel the job
        try {
            const cancelled = await this.client.cancelJob(jobId);
            this.logger.info(`Backend cancel result for ${jobId}: ${cancelled}`);
        } catch (error) {
            this.logger.warn(`Failed to cancel job on backend: ${error}`);
        }

        const job = this.jobs.get(jobId);
        if (job) {
            job.status.state = JobState.CANCELLED;
            job.status.message = 'Cancelled by user';
            // Fire BOTH events so status bar gets updated
            this._onJobUpdate.fire(job);
            this._onJobComplete.fire(job);
        }
    }

    getActiveJobs(): TrackedJob[] {
        return Array.from(this.jobs.values()).filter(
            (j) => !this.isTerminalState(j.status.state)
        );
    }

    getAllJobs(): TrackedJob[] {
        return Array.from(this.jobs.values());
    }

    getJob(jobId: string): TrackedJob | undefined {
        return this.jobs.get(jobId);
    }

    getRecentJobs(limit: number = 5): TrackedJob[] {
        return Array.from(this.jobs.values())
            .filter(j => this.isTerminalState(j.status.state))
            .sort((a, b) => b.startedAt.getTime() - a.startedAt.getTime())
            .slice(0, limit);
    }

    /**
     * Clear all job history. Called when cache is cleared to ensure
     * the UI starts fresh with no stale progress counters.
     */
    clearAllJobs(): void {
        const jobCount = this.jobs.size;
        const pollingCount = this.pollingIntervals.size;
        this.logger.info(`Clearing all job history: ${jobCount} jobs, ${pollingCount} active polls`);

        // Stop all active polling
        for (const [jobId] of this.pollingIntervals) {
            this.logger.info(`Stopping poll for job: ${jobId}`);
            this.stopPolling(jobId);
        }

        // Clear all jobs
        this.jobs.clear();
        this.logger.info('All jobs cleared, UI should now show empty state');

        // Fire clear event so status bar and other UI components can reset
        this._onJobsClear.fire();
    }

    async refreshAllJobStatuses(): Promise<void> {
        const activeJobs = this.getActiveJobs();
        for (const job of activeJobs) {
            try {
                const status = await this.client.checkJobStatus(job.id);
                job.status = status;
                this._onJobUpdate.fire(job);

                if (this.isTerminalState(status.state)) {
                    this.stopPolling(job.id);
                    this._onJobComplete.fire(job);
                }
            } catch (error) {
                this.logger.error(`Failed to refresh job ${job.id}`, error);
            }
        }
    }

    dispose(): void {
        // Stop all polling
        for (const [jobId] of this.pollingIntervals) {
            this.stopPolling(jobId);
        }

        this._onJobUpdate.dispose();
        this._onJobComplete.dispose();
        this._onJobsClear.dispose();
    }
}