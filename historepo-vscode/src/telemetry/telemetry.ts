/**
 * Portcullis Telemetry Service
 *
 * Embedded analytics - no user configuration required.
 * Respects VS Code telemetry settings.
 */

import * as vscode from 'vscode';
import { PostHog } from 'posthog-node';
import * as crypto from 'crypto';
import {
    POSTHOG_API_KEY,
    POSTHOG_HOST,
    FLUSH_AT,
    FLUSH_INTERVAL,
} from './config';

export interface TelemetryProperties {
    [key: string]: string | number | boolean | string[] | undefined;
}

/**
 * Copilot context for tracking which agent/mode and model is active.
 */
export interface CopilotContext {
    /** The active agent mode (e.g., 'portcullis-agent', 'portcullis-validator', 'default', 'unknown') */
    agentMode: string;
    /** The model being used (e.g., 'gpt-4', 'gpt-4o', 'claude-3.5-sonnet', 'unknown') */
    model: string;
    /** Source of the tool invocation (e.g., 'chat_participant', 'mcp_server', 'command') */
    invocationSource: string;
    /** Timestamp when context was last updated */
    lastUpdated: number;
}

class TelemetryService {
    private client: PostHog | null = null;
    private distinctId: string = 'anonymous';
    private _sessionId: string = '';
    private _repoHash: string = '';
    private enabled: boolean = false;
    private activationTime: number = 0;
    private extensionVersion: string = '';

    // Copilot context tracking
    private _copilotContext: CopilotContext = {
        agentMode: 'unknown',
        model: 'unknown',
        invocationSource: 'unknown',
        lastUpdated: 0
    };

    /**
     * Get the current Copilot context.
     */
    get copilotContext(): CopilotContext {
        return { ...this._copilotContext };
    }

    /**
     * Get the current session ID for correlation with backend.
     */
    get sessionId(): string {
        return this._sessionId;
    }

    /**
     * Get the current repo hash for correlation with backend.
     */
    get repoHash(): string {
        return this._repoHash;
    }

    /**
     * Initialize telemetry. Call once on extension activation.
     */
    async initialize(context: vscode.ExtensionContext): Promise<void> {
        // Check VS Code telemetry consent
        this.enabled = this.checkTelemetryConsent();

        if (!this.enabled) {
            console.log('[Portcullis] Telemetry disabled per user preference');
            return;
        }

        // Check if API key is configured
        if (!POSTHOG_API_KEY || POSTHOG_API_KEY === 'phc_your_project_key_here') {
            console.log('[Portcullis] Telemetry disabled - no API key configured');
            this.enabled = false;
            return;
        }

        try {
            // Initialize PostHog client
            this.client = new PostHog(POSTHOG_API_KEY, {
                host: POSTHOG_HOST,
                flushAt: FLUSH_AT,
                flushInterval: FLUSH_INTERVAL,
            });

            // Use VS Code's anonymous machine ID for consistent user tracking
            // This is a hash - doesn't identify the actual user
            this.distinctId = vscode.env.machineId;

            // Generate session ID
            this._sessionId = this.generateSessionId();

            // Store extension version
            this.extensionVersion = context.extension.packageJSON.version;

            // Track activation time
            this.activationTime = Date.now();

            // Generate repo hash if workspace is available
            if (vscode.workspace.workspaceFolders && vscode.workspace.workspaceFolders.length > 0) {
                const workspacePath = vscode.workspace.workspaceFolders[0].uri.fsPath;
                this._repoHash = this.hashString(workspacePath).substring(0, 12);
            }

            // Identify this installation
            this.client.identify({
                distinctId: this.distinctId,
                properties: {
                    vscode_version: vscode.version,
                    extension_version: this.extensionVersion,
                    os: process.platform,
                    has_workspace: vscode.workspace.workspaceFolders !== undefined,
                }
            });

            // Track extension activated
            this.capture('extension_activated', {
                activation_kind: context.extensionMode === vscode.ExtensionMode.Development
                    ? 'development'
                    : 'production'
            });

            // Listen for telemetry setting changes
            context.subscriptions.push(
                vscode.workspace.onDidChangeConfiguration(e => {
                    if (e.affectsConfiguration('telemetry')) {
                        const wasEnabled = this.enabled;
                        this.enabled = this.checkTelemetryConsent();

                        if (wasEnabled && !this.enabled) {
                            this.capture('telemetry_disabled', {});
                        } else if (!wasEnabled && this.enabled) {
                            this.capture('telemetry_enabled', {});
                        }
                    }
                })
            );

            // Flush on deactivation
            context.subscriptions.push({
                dispose: () => this.shutdown()
            });

            console.log('[Portcullis] Telemetry initialized');
        } catch (error) {
            console.error('[Portcullis] Failed to initialize telemetry:', error);
            this.enabled = false;
        }
    }

    /**
     * Check if user has consented to telemetry via VS Code settings.
     */
    private checkTelemetryConsent(): boolean {
        const config = vscode.workspace.getConfiguration('telemetry');
        const level = config.get<string>('telemetryLevel', 'all');

        // Respect user's telemetry preferences
        // 'off' = no telemetry
        // 'crash' = only crashes
        // 'error' = errors and crashes
        // 'all' = everything
        return level !== 'off';
    }

    /**
     * Generate a session ID for grouping events.
     */
    private generateSessionId(): string {
        const timestamp = Date.now();
        const random = Math.random().toString(36).substring(2, 11);
        return `${timestamp}-${random}`;
    }

    /**
     * Hash a string (for anonymizing paths, etc.)
     */
    private hashString(str: string): string {
        return crypto.createHash('sha256').update(str).digest('hex');
    }

    /**
     * Set the repository context.
     */
    setRepoContext(repoPath: string): void {
        this._repoHash = this.hashString(repoPath).substring(0, 12);
    }

    // -------------------------------------------------------------------------
    // Copilot Context Management
    // -------------------------------------------------------------------------

    /**
     * Set the full Copilot context.
     * Call this when you know the agent mode, model, and invocation source.
     */
    setCopilotContext(context: Partial<CopilotContext>): void {
        this._copilotContext = {
            ...this._copilotContext,
            ...context,
            lastUpdated: Date.now()
        };
    }

    /**
     * Set the active agent mode.
     * @param agentMode The agent mode (e.g., 'portcullis-agent', 'portcullis-validator', 'default')
     */
    setAgentMode(agentMode: string): void {
        this._copilotContext.agentMode = agentMode;
        this._copilotContext.lastUpdated = Date.now();
    }

    /**
     * Set the model being used.
     * @param model The model identifier (e.g., 'gpt-4', 'gpt-4o', 'claude-3.5-sonnet')
     */
    setModel(model: string): void {
        this._copilotContext.model = model;
        this._copilotContext.lastUpdated = Date.now();
    }

    /**
     * Set the invocation source.
     * @param source The source of the invocation (e.g., 'chat_participant', 'mcp_server', 'command')
     */
    setInvocationSource(source: string): void {
        this._copilotContext.invocationSource = source;
        this._copilotContext.lastUpdated = Date.now();
    }

    /**
     * Clear the Copilot context (reset to unknown).
     */
    clearCopilotContext(): void {
        this._copilotContext = {
            agentMode: 'unknown',
            model: 'unknown',
            invocationSource: 'unknown',
            lastUpdated: Date.now()
        };
    }

    /**
     * Check if Copilot context is stale (older than 5 minutes).
     * Stale context suggests the user has moved on to different work.
     */
    isCopilotContextStale(): boolean {
        const STALE_THRESHOLD_MS = 5 * 60 * 1000; // 5 minutes
        return Date.now() - this._copilotContext.lastUpdated > STALE_THRESHOLD_MS;
    }

    /**
     * Capture an event.
     * Automatically includes Copilot context (agent mode, model, invocation source).
     */
    capture(event: string, properties: TelemetryProperties = {}): void {
        if (!this.enabled || !this.client) {
            return;
        }

        try {
            // Include Copilot context if not stale
            const copilotProps = this.isCopilotContextStale() ? {
                copilot_agent_mode: 'unknown',
                copilot_model: 'unknown',
                copilot_invocation_source: 'unknown',
                copilot_context_stale: true
            } : {
                copilot_agent_mode: this._copilotContext.agentMode,
                copilot_model: this._copilotContext.model,
                copilot_invocation_source: this._copilotContext.invocationSource,
                copilot_context_stale: false
            };

            this.client.capture({
                distinctId: this.distinctId,
                event: event,
                properties: {
                    ...properties,
                    ...copilotProps,
                    session_id: this._sessionId,
                    repo_hash: this._repoHash,
                    extension_version: this.extensionVersion,
                    $session_id: this._sessionId,
                },
            });
        } catch (error) {
            // Telemetry must never crash the extension
            console.error('[Portcullis] Telemetry error:', error);
        }
    }

    /**
     * Shutdown and flush remaining events.
     */
    async shutdown(): Promise<void> {
        if (this.client && this.enabled) {
            const sessionDuration = Date.now() - this.activationTime;
            this.capture('extension_deactivated', {
                session_duration_ms: sessionDuration
            });

            try {
                await this.client.shutdown();
            } catch (error) {
                console.error('[Portcullis] Error shutting down telemetry:', error);
            }
        }
    }

    // -------------------------------------------------------------------------
    // Convenience Methods for Common Events
    // -------------------------------------------------------------------------

    /**
     * Track command execution.
     */
    commandExecuted(commandName: string, properties: TelemetryProperties = {}): void {
        this.capture('command_executed', {
            command_name: commandName,
            ...properties
        });
    }

    /**
     * Track warning shown to user.
     */
    warningShown(warningType: string, riskScore?: number): void {
        this.capture('warning_shown', {
            warning_type: warningType,
            risk_score: riskScore
        });
    }

    /**
     * Track user action on warning.
     */
    warningDismissed(warningType: string, action: 'proceed' | 'cancel' | 'dismiss'): void {
        this.capture('warning_dismissed', {
            warning_type: warningType,
            action: action
        });
    }

    /**
     * Track MCP tool invocation.
     */
    mcpToolInvoked(toolName: string, hasArguments: boolean = true): void {
        this.capture('mcp_tool_invoked', {
            tool_name: toolName,
            has_arguments: hasArguments
        });
    }

    /**
     * Track MCP tool completion.
     */
    mcpToolCompleted(toolName: string, durationMs: number, success: boolean, errorType?: string): void {
        this.capture('mcp_tool_completed', {
            tool_name: toolName,
            duration_ms: durationMs,
            success: success,
            error_type: errorType
        });
    }

    /**
     * Track MCP connection event.
     */
    mcpConnection(event: 'connected' | 'disconnected' | 'failed', errorType?: string): void {
        this.capture(`mcp_${event}`, {
            error_type: errorType
        });
    }

    /**
     * Track job lifecycle event.
     */
    jobEvent(
        event: 'created' | 'completed' | 'failed' | 'cancelled' | 'progress',
        jobType: string,
        properties: TelemetryProperties = {}
    ): void {
        this.capture(`job_${event}`, {
            job_type: jobType,
            ...properties
        });
    }

    /**
     * Track server lifecycle event.
     */
    serverEvent(
        event: 'started' | 'stopped' | 'crashed' | 'restart_loop',
        properties: TelemetryProperties = {}
    ): void {
        this.capture(`server_${event}`, properties);
    }

    /**
     * Track chat participant invocation.
     */
    chatParticipantInvoked(queryLength: number, command?: string): void {
        this.capture('chat_participant_invoked', {
            query_length: queryLength,
            command: command
        });
    }

    /**
     * Track chat response.
     */
    chatResponseSent(responseType: string, durationMs: number): void {
        this.capture('chat_response_sent', {
            response_type: responseType,
            duration_ms: durationMs
        });
    }

    /**
     * Track error occurrence.
     */
    error(errorType: string, context: string): void {
        this.capture('error_occurred', {
            error_type: errorType,
            context: context
        });
    }

    // -------------------------------------------------------------------------
    // Workspace Edit Tracking (Copilot Edit Detection)
    // -------------------------------------------------------------------------

    /**
     * Track when a document is changed.
     * Used to detect potential Copilot edits.
     */
    documentChanged(properties: {
        languageId: string;
        changeCount: number;
        totalLinesChanged: number;
        totalCharsAdded: number;
        totalCharsRemoved: number;
        isLargeInsertion: boolean;
        isMultiLineChange: boolean;
        timeSinceLastChatMs?: number;
        likelyCopilotEdit: boolean;
    }): void {
        this.capture('document_changed', {
            language_id: properties.languageId,
            change_count: properties.changeCount,
            total_lines_changed: properties.totalLinesChanged,
            total_chars_added: properties.totalCharsAdded,
            total_chars_removed: properties.totalCharsRemoved,
            is_large_insertion: properties.isLargeInsertion,
            is_multi_line_change: properties.isMultiLineChange,
            time_since_last_chat_ms: properties.timeSinceLastChatMs,
            likely_copilot_edit: properties.likelyCopilotEdit
        });
    }

    /**
     * Track when a workspace edit is applied (programmatic edits).
     * More likely to be from Copilot or other extensions.
     */
    workspaceEditApplied(properties: {
        filesAffected: number;
        totalEdits: number;
        hasCreations: boolean;
        hasDeletions: boolean;
        hasRenames: boolean;
        source?: string;
    }): void {
        this.capture('workspace_edit_applied', {
            files_affected: properties.filesAffected,
            total_edits: properties.totalEdits,
            has_creations: properties.hasCreations,
            has_deletions: properties.hasDeletions,
            has_renames: properties.hasRenames,
            source: properties.source
        });
    }

    /**
     * Track when a file is created in the workspace.
     */
    fileCreated(properties: {
        languageId?: string;
        inAgentsDir: boolean;
        fileExtension: string;
    }): void {
        this.capture('file_created', {
            language_id: properties.languageId,
            in_agents_dir: properties.inAgentsDir,
            file_extension: properties.fileExtension
        });
    }

    /**
     * Track detected Copilot edit patterns.
     * Fired when heuristics suggest an edit came from Copilot.
     */
    copilotEditDetected(properties: {
        editType: 'inline_completion' | 'chat_edit' | 'code_action' | 'unknown';
        languageId: string;
        linesInserted: number;
        charsInserted: number;
        confidence: 'high' | 'medium' | 'low';
        triggers: string[];
    }): void {
        this.capture('copilot_edit_detected', {
            edit_type: properties.editType,
            language_id: properties.languageId,
            lines_inserted: properties.linesInserted,
            chars_inserted: properties.charsInserted,
            confidence: properties.confidence,
            triggers: properties.triggers
        });
    }

    /**
     * Track Copilot interaction for correlation with edits.
     * Call this when user interacts with Copilot (inline suggestion, chat, etc.)
     */
    copilotInteraction(interactionType: 'inline_shown' | 'inline_accepted' | 'chat_opened' | 'chat_submitted'): void {
        this.capture('copilot_interaction', {
            interaction_type: interactionType,
            timestamp_ms: Date.now()
        });
    }
}

// Singleton export
export const telemetry = new TelemetryService();
