/**
 * Context key manager for when-clause visibility control.
 *
 * Sets VS Code context keys that control UI element visibility:
 * - portcullis:initialized - MCP backend is running
 * - portcullis:hasAnalysis - Analysis has been completed
 * - portcullis:hasActiveJobs - Background jobs are running
 * - portcullis:authenticated - User is authenticated (future)
 */
import * as vscode from 'vscode';

/**
 * All context keys used by the Portcullis extension.
 */
export const CONTEXT_KEYS = {
    INITIALIZED: 'portcullis:initialized',
    HAS_ANALYSIS: 'portcullis:hasAnalysis',
    HAS_ACTIVE_JOBS: 'portcullis:hasActiveJobs',
    HAS_ALERTS: 'portcullis:hasAlerts',
    AUTHENTICATED: 'portcullis:authenticated',
    MCP_CONNECTED: 'portcullis:mcpConnected',
    ANALYSIS_IN_PROGRESS: 'portcullis:analysisInProgress',
} as const;

export type ContextKey = typeof CONTEXT_KEYS[keyof typeof CONTEXT_KEYS];

/**
 * Manages VS Code context keys for the extension.
 */
export class ContextManager {
    private _contextValues: Map<ContextKey, boolean> = new Map();

    constructor() {
        // Initialize all context keys to false
        for (const key of Object.values(CONTEXT_KEYS)) {
            this._contextValues.set(key, false);
        }
    }

    setContext(key: string, value: boolean): void {
        vscode.commands.executeCommand('setContext', key, value);
    }

    /**
     * Set a context key value.
     */
    async set(key: ContextKey, value: boolean): Promise<void> {
        this._contextValues.set(key, value);
        await vscode.commands.executeCommand('setContext', key, value);
    }

    /**
     * Get a context key value.
     */
    get(key: ContextKey): boolean {
        return this._contextValues.get(key) ?? false;
    }

    /**
     * Set multiple context keys at once.
     */
    async setMultiple(values: Partial<Record<ContextKey, boolean>>): Promise<void> {
        const promises: Promise<void>[] = [];
        for (const [key, value] of Object.entries(values)) {
            if (value !== undefined) {
                promises.push(this.set(key as ContextKey, value));
            }
        }
        await Promise.all(promises);
    }

    /**
     * Reset all context keys to false.
     */
    async resetAll(): Promise<void> {
        const promises: Promise<void>[] = [];
        for (const key of Object.values(CONTEXT_KEYS)) {
            promises.push(this.set(key, false));
        }
        await Promise.all(promises);
    }

    /**
     * Mark extension as initialized.
     */
    async markInitialized(): Promise<void> {
        await this.set(CONTEXT_KEYS.INITIALIZED, true);
        await this.set(CONTEXT_KEYS.MCP_CONNECTED, true);
    }

    /**
     * Mark extension as not initialized.
     */
    async markNotInitialized(): Promise<void> {
        await this.set(CONTEXT_KEYS.INITIALIZED, false);
        await this.set(CONTEXT_KEYS.MCP_CONNECTED, false);
    }

    /**
     * Update analysis state.
     */
    async updateAnalysisState(hasAnalysis: boolean, hasAlerts: boolean = false): Promise<void> {
        await this.setMultiple({
            [CONTEXT_KEYS.HAS_ANALYSIS]: hasAnalysis,
            [CONTEXT_KEYS.HAS_ALERTS]: hasAlerts,
        });
    }

    /**
     * Update job state.
     */
    async updateJobState(hasActiveJobs: boolean): Promise<void> {
        await this.set(CONTEXT_KEYS.HAS_ACTIVE_JOBS, hasActiveJobs);
        await this.set(CONTEXT_KEYS.ANALYSIS_IN_PROGRESS, hasActiveJobs);
    }

    dispose(): void {
        this.resetAll().catch(err => {
        console.error('Error resetting context keys', err);
    });
    }
}

// Singleton instance
let _contextManager: ContextManager | undefined;

/**
 * Get the global context manager instance.
 */
export function getContextManager(): ContextManager {
    if (!_contextManager) {
        _contextManager = new ContextManager();
    }
    return _contextManager;
}
