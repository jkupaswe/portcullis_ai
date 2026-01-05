import { PortcullisMCPClient } from '../mcp/client';
import { JobStatus } from '../mcp/protocol';
import { Logger } from '../utils/logger';

/**
 * Polling Service - Handles efficient polling for job status updates
 * 
 * Features:
 * - Adaptive polling intervals (faster when active, slower when idle)
 * - Batch status checks for multiple jobs
 * - Automatic retry with exponential backoff
 */
export class PollingService {
    private activePolls: Map<string, NodeJS.Timeout> = new Map();
    private retryCount: Map<string, number> = new Map();
    
    // Adaptive polling configuration
    private readonly MIN_INTERVAL = 1000;  // 1 second minimum
    private readonly MAX_INTERVAL = 10000; // 10 seconds maximum
    private readonly ACTIVE_INTERVAL = 2000; // 2 seconds when job is actively running
    private readonly IDLE_INTERVAL = 5000;   // 5 seconds when job is pending
    private readonly MAX_RETRIES = 3;

    constructor(
        private client: PortcullisMCPClient,
        private logger: Logger
    ) {}

    startPolling(
        jobId: string,
        callback: (status: JobStatus) => void,
        errorCallback?: (error: Error) => void
    ): void {
        if (this.activePolls.has(jobId)) {
            this.logger.debug(`Already polling job: ${jobId}`);
            return;
        }

        this.retryCount.set(jobId, 0);
        this.poll(jobId, callback, errorCallback);
    }

    private async poll(
        jobId: string,
        callback: (status: JobStatus) => void,
        errorCallback?: (error: Error) => void
    ): Promise<void> {
        // Don't poll if client is disconnected - wait for reconnection
        if (!this.client.isConnected()) {
            this.logger.debug(`Client disconnected, pausing poll for job ${jobId}`);
            // Retry after a longer interval - the auto-restart should reconnect
            const timeout = setTimeout(() => {
                this.poll(jobId, callback, errorCallback);
            }, 5000);
            this.activePolls.set(jobId, timeout);
            return;
        }

        try {
            const status = await this.client.checkJobStatus(jobId);
            
            // Reset retry count on success
            this.retryCount.set(jobId, 0);
            
            callback(status);

            // Check if we should continue polling
            if (['completed', 'failed', 'timeout', 'cancelled'].includes(status.state)) {
                this.stopPolling(jobId);
                return;
            }

            // Schedule next poll with adaptive interval
            const interval = this.getAdaptiveInterval(status);
            const timeout = setTimeout(() => {
                this.poll(jobId, callback, errorCallback);
            }, interval);
            
            this.activePolls.set(jobId, timeout);

        } catch (error) {
            const retries = this.retryCount.get(jobId) || 0;
            
            if (retries < this.MAX_RETRIES) {
                this.retryCount.set(jobId, retries + 1);
                this.logger.warn(`Poll failed for job ${jobId}, retry ${retries + 1}/${this.MAX_RETRIES}`);
                
                // Exponential backoff for retries
                const backoffInterval = Math.min(
                    this.MIN_INTERVAL * Math.pow(2, retries),
                    this.MAX_INTERVAL
                );
                
                const timeout = setTimeout(() => {
                    this.poll(jobId, callback, errorCallback);
                }, backoffInterval);
                
                this.activePolls.set(jobId, timeout);
            } else {
                this.logger.error(`Max retries exceeded for job ${jobId}`, error);
                this.stopPolling(jobId);
                errorCallback?.(error instanceof Error ? error : new Error(String(error)));
            }
        }
    }

    private getAdaptiveInterval(status: JobStatus): number {
        switch (status.state) {
            case 'running':
                // Poll more frequently when actively running
                // Faster at start, slower as we progress
                if (status.progress < 0.1) {
                    return this.ACTIVE_INTERVAL;
                } else if (status.progress < 0.5) {
                    return this.ACTIVE_INTERVAL * 1.5;
                } else {
                    return this.ACTIVE_INTERVAL * 2;
                }
            case 'pending':
                return this.IDLE_INTERVAL;
            default:
                return this.ACTIVE_INTERVAL;
        }
    }

    stopPolling(jobId: string): void {
        const timeout = this.activePolls.get(jobId);
        if (timeout) {
            clearTimeout(timeout);
            this.activePolls.delete(jobId);
            this.retryCount.delete(jobId);
            this.logger.debug(`Stopped polling for job: ${jobId}`);
        }
    }

    stopAll(): void {
        for (const [jobId] of this.activePolls) {
            this.stopPolling(jobId);
        }
    }

    isPolling(jobId: string): boolean {
        return this.activePolls.has(jobId);
    }
}