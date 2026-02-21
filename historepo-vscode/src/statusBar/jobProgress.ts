import * as vscode from 'vscode';
import { TrackedJob } from '../jobs/jobManager';

export class JobProgressStatusBar implements vscode.Disposable {
    private statusBarItem: vscode.StatusBarItem;
    private currentJobId: string | undefined;

    constructor() {
        this.statusBarItem = vscode.window.createStatusBarItem(
            vscode.StatusBarAlignment.Left,
            99
        );
        // Click to reveal the Jobs view in the sidebar
        this.statusBarItem.command = 'portcullis.showJobsView';
        this.statusBarItem.name = 'Portcullis Analysis Progress';
    }

    update(job: TrackedJob | null): void {
        if (!job) {
            this.statusBarItem.hide();
            this.currentJobId = undefined;
            return;
        }

        this.currentJobId = job.id;
        const percent = Math.round(job.status.progress * 100);

        switch (job.status.state) {
            case 'running':
                this.statusBarItem.text = `$(sync~spin) Analysis: ${percent}%`;
                this.statusBarItem.tooltip = this.formatTooltip(job) as vscode.MarkdownString;
                this.statusBarItem.backgroundColor = undefined;
                this.statusBarItem.show();
                break;
            case 'pending':
                this.statusBarItem.text = '$(clock) Analysis: Pending...';
                this.statusBarItem.tooltip = 'Waiting for analysis to start';
                this.statusBarItem.backgroundColor = undefined;
                this.statusBarItem.show();
                break;
            case 'completed':
                this.statusBarItem.text = '$(check) Analysis: Complete';
                this.statusBarItem.tooltip = `Completed in ${job.status.elapsed_seconds.toFixed(1)}s`;
                this.statusBarItem.backgroundColor = undefined;
                this.statusBarItem.show();
                // Auto-hide after a few seconds
                setTimeout(() => {
                    if (this.currentJobId === job.id) {
                        this.statusBarItem.hide();
                    }
                }, 5000);
                break;
            case 'failed':
                this.statusBarItem.text = '$(error) Analysis: Failed';
                this.statusBarItem.tooltip = job.status.error || 'Unknown error';
                this.statusBarItem.backgroundColor = new vscode.ThemeColor(
                    'statusBarItem.errorBackground'
                );
                this.statusBarItem.show();
                break;
            case 'timeout':
                this.statusBarItem.text = '$(warning) Analysis: Timeout';
                this.statusBarItem.tooltip = 'Analysis timed out';
                this.statusBarItem.backgroundColor = new vscode.ThemeColor(
                    'statusBarItem.warningBackground'
                );
                this.statusBarItem.show();
                break;
            case 'cancelled':
                this.statusBarItem.hide();
                break;
        }
    }

    private formatTooltip(job: TrackedJob): vscode.MarkdownString {
        const lines = [
            `Job ID: ${job.id}`,
            `Type: ${job.type}`,
            `Progress: ${Math.round(job.status.progress * 100)}%`,
            `Elapsed: ${job.status.elapsed_seconds.toFixed(1)}s`
        ];

        if (job.status.message) {
            lines.push(`Status: ${job.status.message}`);
        }

        lines.push('', '$(info) Click to show details');

        const tooltip = new vscode.MarkdownString(lines.join('\n\n'));
        tooltip.supportThemeIcons = true;
        return tooltip;
    }

    dispose(): void {
        this.statusBarItem.dispose();
    }
}