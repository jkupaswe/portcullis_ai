/**
 * TreeView provider for displaying active analysis jobs.
 * 
 * Shows real-time status of background analysis jobs with:
 * - Progress percentage
 * - Current phase/message
 * - Elapsed time
 * - Completion/failure status
 */
import * as vscode from 'vscode';
import { JobManager, TrackedJob } from '../jobs/jobManager';
import { JobState } from '../mcp/protocol';
/**
 * Tree item representing a job or status message.
 */
class JobTreeItem extends vscode.TreeItem {
    constructor(
        public readonly job?: TrackedJob,
        label?: string,
        description?: string
    ) {
        super(
            label || (job ? JobTreeItem.formatJobLabel(job) : 'Unknown'),
            vscode.TreeItemCollapsibleState.None
        );

        if (job) {
            this.id = job.id; // Unique ID for this tree item
            this.description = JobTreeItem.formatDescription(job);
            this.tooltip = JobTreeItem.formatTooltip(job);
            this.iconPath = JobTreeItem.getIcon(job);

            // Set contextValue for menu filtering - use 'cancellable' for running/pending jobs
            // Note: Check both enum and string values as MCP protocol responses may serialize states as strings
            const isActive = job.status.state === JobState.RUNNING ||
                           job.status.state === JobState.PENDING ||
                           job.status.state === 'running' ||
                           job.status.state === 'pending';
            this.contextValue = isActive ? 'job-cancellable' : `job-${job.status.state}`;
        } else {
            this.description = description;
            this.iconPath = new vscode.ThemeIcon('info');
            this.contextValue = 'job-empty';
        }
    }

    private static formatJobLabel(job: TrackedJob): string {
        const progress = Math.round(job.status.progress * 100);
        const typeLabel = job.type.replace(/_/g, ' ');
        return `${typeLabel}: ${progress}%`;
    }

    private static formatDescription(job: TrackedJob): string {
        if (job.status.message) {
            // Truncate long messages
            const msg = job.status.message;
            return msg.length > 40 ? msg.substring(0, 37) + '...' : msg;
        }
        return job.status.state;
    }

    private static formatTooltip(job: TrackedJob): string {
        const lines = [
            `Job ID: ${job.id}`,
            `Type: ${job.type}`,
            `State: ${job.status.state}`,
            `Progress: ${Math.round(job.status.progress * 100)}%`,
            `Started: ${job.startedAt.toLocaleTimeString()}`,
            `Elapsed: ${job.status.elapsed_seconds.toFixed(1)}s`,
        ];

        if (job.status.message) {
            lines.push(`Message: ${job.status.message}`);
        }

        if (job.status.error) {
            lines.push(`Error: ${job.status.error}`);
        }

        return lines.join('\n');
    }

    private static getIcon(job: TrackedJob): vscode.ThemeIcon {
        switch (job.status.state) {
            case JobState.PENDING:
                return new vscode.ThemeIcon('clock');
            case JobState.RUNNING:
                return new vscode.ThemeIcon('sync~spin');
            case JobState.COMPLETED:
                return new vscode.ThemeIcon('check', new vscode.ThemeColor('charts.green'));
            case JobState.FAILED:
                return new vscode.ThemeIcon('error', new vscode.ThemeColor('charts.red'));
            case JobState.TIMEOUT:
                return new vscode.ThemeIcon('warning', new vscode.ThemeColor('charts.yellow'));
            default:
                return new vscode.ThemeIcon('question');
        }
    }
}

/**
 * Provider for the Job Status TreeView.
 */
export class JobStatusTreeProvider implements vscode.TreeDataProvider<JobTreeItem> {
    private _onDidChangeTreeData = new vscode.EventEmitter<JobTreeItem | undefined>();
    readonly onDidChangeTreeData = this._onDidChangeTreeData.event;

    constructor(private jobManager: JobManager) {
        // Refresh on job updates
        jobManager.onJobUpdate(() => this.refresh());
        jobManager.onJobComplete(() => this.refresh());
        jobManager.onJobsClear(() => this.refresh());
    }

    /**
     * Refresh the tree view.
     */
    refresh(): void {
        this._onDidChangeTreeData.fire(undefined);
    }

    getTreeItem(element: JobTreeItem): vscode.TreeItem {
        return element;
    }

    getChildren(element?: JobTreeItem): JobTreeItem[] {
        // Only show root-level items (no hierarchy)
        if (element) {
            return [];
        }

        const activeJobs = this.jobManager.getActiveJobs();
        const recentJobs = this.jobManager.getRecentJobs(5);

        // Combine active and recent completed jobs
        const allJobs = [...activeJobs];
        
        // Add recent completed jobs that aren't in active
        for (const job of recentJobs) {
            if (!activeJobs.find(j => j.id === job.id)) {
                allJobs.push(job);
            }
        }

        if (allJobs.length === 0) {
            return [new JobTreeItem(undefined, 'No active jobs', 'Run "Start Analysis" to begin')];
        }

        // Sort: active first, then by start time (newest first)
        allJobs.sort((a, b) => {
            const aActive = a.status.state === JobState.RUNNING || a.status.state === JobState.PENDING;
            const bActive = b.status.state === JobState.RUNNING || b.status.state === JobState.PENDING;
            
            if (aActive && !bActive) return -1;
            if (!aActive && bActive) return 1;
            
            return b.startedAt.getTime() - a.startedAt.getTime();
        });

        return allJobs.map(job => new JobTreeItem(job));
    }

    /**
     * Dispose resources.
     */
    dispose(): void {
        this._onDidChangeTreeData.dispose();
    }
}