/**
 * Extension configuration management.
 *
 * Provides typed access to extension settings with defaults.
 */
import * as vscode from 'vscode';

/**
 * Extension configuration interface.
 */
export interface PortcullisConfig {
    /** Maximum number of commits to analyze */
    maxCommitsToAnalyze: number;

    /** Automatically start analysis when opening a repository */
    autoStartAnalysis: boolean;

    /** Interval (ms) for polling job status */
    jobPollingInterval: number;

    /** Path to Python interpreter (optional) */
    pythonPath?: string;

    /** Enable debug logging */
    debugLogging: boolean;

    /** Timeout for MCP operations (ms) */
    mcpTimeout: number;

    /** Maximum parallel worktrees for indexing */
    maxParallelWorktrees: number;

    serverTimeout: number;

    /** Groq API key for LLM services */
    groqApiKey?: string;

    /** Show progress notification popup during analysis (can obstruct UI) */
    showProgressNotifications: boolean;
}

/**
 * Default configuration values.
 */
const DEFAULT_CONFIG: PortcullisConfig = {
    maxCommitsToAnalyze: 100,
    autoStartAnalysis: true,
    jobPollingInterval: 3000,
    pythonPath: undefined,
    debugLogging: false,
    mcpTimeout: 30000,
    maxParallelWorktrees: 4,
    serverTimeout: 30000,
    groqApiKey: undefined,
    showProgressNotifications: false, // Disabled by default - use status bar instead
};

/**
 * Get the extension configuration.
 */
export function getConfig(): PortcullisConfig {
    const config = vscode.workspace.getConfiguration('portcullis');

    return {
        maxCommitsToAnalyze: config.get<number>('maxCommitsToAnalyze', DEFAULT_CONFIG.maxCommitsToAnalyze),
        autoStartAnalysis: config.get<boolean>('autoStartAnalysis', DEFAULT_CONFIG.autoStartAnalysis),
        jobPollingInterval: config.get<number>('jobPollingInterval', DEFAULT_CONFIG.jobPollingInterval),
        pythonPath: config.get<string>('pythonPath') || DEFAULT_CONFIG.pythonPath,
        debugLogging: config.get<boolean>('debugLogging', DEFAULT_CONFIG.debugLogging),
        mcpTimeout: config.get<number>('mcpTimeout', DEFAULT_CONFIG.mcpTimeout),
        maxParallelWorktrees: config.get<number>('maxParallelWorktrees', DEFAULT_CONFIG.maxParallelWorktrees),
        serverTimeout: config.get<number>('serverTimeout', DEFAULT_CONFIG.serverTimeout),
        groqApiKey: config.get<string>('groqApiKey') || DEFAULT_CONFIG.groqApiKey,
        showProgressNotifications: config.get<boolean>('showProgressNotifications', DEFAULT_CONFIG.showProgressNotifications),
    };
}

/**
 * Update a configuration value.
 */
export async function updateConfig<K extends keyof PortcullisConfig>(
    key: K,
    value: PortcullisConfig[K],
    target: vscode.ConfigurationTarget = vscode.ConfigurationTarget.Global
): Promise<void> {
    const config = vscode.workspace.getConfiguration('portcullis');
    await config.update(key, value, target);
}

/**
 * Register configuration change listener.
 */
export function onConfigChange(
    callback: (e: vscode.ConfigurationChangeEvent) => void
): vscode.Disposable {
    return vscode.workspace.onDidChangeConfiguration((e) => {
        if (e.affectsConfiguration('portcullis')) {
            callback(e);
        }
    });
}
