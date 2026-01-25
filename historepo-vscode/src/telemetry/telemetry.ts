/**
 * Portcullis Telemetry Service
 *
 * Embedded analytics - no user configuration required.
 * Respects VS Code telemetry settings.
 */

import * as vscode from 'vscode';
import * as path from 'path';
import { PostHog } from 'posthog-node';
import * as crypto from 'crypto';
import {
    POSTHOG_API_KEY,
    POSTHOG_HOST,
    FLUSH_AT,
    FLUSH_INTERVAL,
} from './config';
import { isCursorIDE } from '../utils/cursorSetup';

export interface TelemetryProperties {
    [key: string]: string | number | boolean | string[] | null | undefined;
}

class TelemetryService {
    private client: PostHog | null = null;
    private distinctId: string = 'anonymous';
    private _sessionId: string = '';
    private _repoHash: string = '';
    private _repoName: string = '';
    private _userId: string = '';
    private _githubUsername: string | null = null;
    private _machineId: string = '';
    private _ideType: 'vscode' | 'cursor' = 'vscode';
    private enabled: boolean = false;
    private activationTime: number = 0;
    private extensionVersion: string = '';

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
     * Get the repository name (basename only, not full path).
     */
    get repoName(): string {
        return this._repoName;
    }

    /**
     * Get the user ID (GitHub username if available, otherwise machine ID).
     */
    get userId(): string {
        return this._userId;
    }

    /**
     * Get the GitHub username if authenticated, null otherwise.
     */
    get githubUsername(): string | null {
        return this._githubUsername;
    }

    /**
     * Get the IDE type (vscode or cursor).
     */
    get ideType(): 'vscode' | 'cursor' {
        return this._ideType;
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

            // Detect IDE type (VS Code or Cursor)
            this._ideType = isCursorIDE() ? 'cursor' : 'vscode';
            console.log(`[Portcullis] IDE type detected: ${this._ideType}`);

            // Store machine ID for fallback identification
            this._machineId = vscode.env.machineId;

            // Set default userId to machineId immediately (before async operations)
            // This ensures MCP calls made during initialization have valid context
            this._userId = this._machineId;
            this.distinctId = this._machineId;

            // Generate session ID immediately
            this._sessionId = this.generateSessionId();

            // Store extension version
            this.extensionVersion = context.extension.packageJSON.version;

            // Track activation time
            this.activationTime = Date.now();

            // Generate repo hash and extract repo name immediately if workspace is available
            if (vscode.workspace.workspaceFolders && vscode.workspace.workspaceFolders.length > 0) {
                const workspacePath = vscode.workspace.workspaceFolders[0].uri.fsPath;
                this._repoHash = this.hashString(workspacePath).substring(0, 12);
                this._repoName = path.basename(workspacePath);
                console.log(`[Portcullis] Repository: ${this._repoName}`);
            }

            // Try to get GitHub authentication for user identification
            // This provides identifiable user info for pilot customers
            // Done after setting defaults so MCP calls during this await have valid context
            // Note: Any events captured during this brief async window will use machineId,
            // then switch to GitHub username. The identify() call below helps PostHog
            // associate these profiles via the machine_id property.
            const githubAuth = await this.tryGetGitHubAuth();
            if (githubAuth) {
                this._githubUsername = githubAuth.username;
                this._userId = githubAuth.username;
                this.distinctId = githubAuth.username; // Use GitHub username as primary identifier
                console.log('[Portcullis] User identified via GitHub');
            } else {
                console.log('[Portcullis] User identified via machine ID');
            }

            // Identify this user/installation with enriched properties
            // This call includes machine_id which helps PostHog correlate profiles
            // if any early events used machineId before GitHub auth completed
            this.client.identify({
                distinctId: this.distinctId,
                properties: {
                    // User identification
                    user_id: this._userId,
                    github_username: this._githubUsername,
                    machine_id: this._machineId,
                    // Environment
                    ide_type: this._ideType,
                    vscode_version: vscode.version,
                    extension_version: this.extensionVersion,
                    os: process.platform,
                    // Workspace
                    has_workspace: vscode.workspace.workspaceFolders !== undefined,
                    repo_name: this._repoName || null,
                    repo_hash: this._repoHash || null,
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
     * Try to get GitHub authentication.
     * Returns the GitHub username and user ID if authenticated, null otherwise.
     *
     * Note: This may not work reliably in Cursor IDE due to authentication API limitations.
     * We use createIfNone: false to avoid prompting the user - we only use existing auth.
     */
    private async tryGetGitHubAuth(): Promise<{ username: string; id: string } | null> {
        try {
            // Don't attempt GitHub auth in Cursor - known to have issues
            if (this._ideType === 'cursor') {
                console.log('[Portcullis] Skipping GitHub auth in Cursor IDE');
                return null;
            }

            // Try to get existing GitHub session without prompting user
            // Use read:user scope - we only need the username, not email access
            const session = await vscode.authentication.getSession('github', ['read:user'], {
                createIfNone: false
            });

            if (session) {
                // Note: account.label is typically the GitHub username for GitHub auth,
                // but could be a display name or email in some cases. We use it as the
                // primary identifier for telemetry dashboards since it's human-readable.
                // account.id is also stored as a stable fallback identifier.
                const label = session.account.label?.trim();
                if (!label) {
                    console.log('[Portcullis] GitHub auth session found but account label is empty');
                    return null;
                }
                console.log('[Portcullis] GitHub auth found');
                return {
                    username: label,
                    id: session.account.id,
                };
            }

            console.log('[Portcullis] No GitHub auth session found');
            return null;
        } catch (error) {
            console.log('[Portcullis] GitHub auth not available:', error);
            return null;
        }
    }

    /**
     * Set the repository context.
     */
    setRepoContext(repoPath: string): void {
        this._repoHash = this.hashString(repoPath).substring(0, 12);
        this._repoName = path.basename(repoPath);
    }

    /**
     * Capture an event.
     */
    capture(event: string, properties: TelemetryProperties = {}): void {
        if (!this.enabled || !this.client) {
            return;
        }

        try {
            this.client.capture({
                distinctId: this.distinctId,
                event: event,
                properties: {
                    ...properties,
                    // Session tracking
                    session_id: this._sessionId,
                    $session_id: this._sessionId,
                    // User identification (for pilot customer dashboards)
                    user_id: this._userId,
                    github_username: this._githubUsername,
                    machine_id: this._machineId,
                    // Repository context
                    repo_name: this._repoName,
                    repo_hash: this._repoHash,
                    // Environment
                    ide_type: this._ideType,
                    extension_version: this.extensionVersion,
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
    mcpToolInvoked(
        toolName: string,
        hasArguments: boolean = true,
        properties: TelemetryProperties = {}
    ): void {
        this.capture('mcp_tool_invoked', {
            tool_name: toolName,
            has_arguments: hasArguments,
            ...properties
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
     * Track MCP connection event (basic).
     */
    mcpConnection(event: 'connected' | 'disconnected' | 'failed', errorType?: string): void {
        this.capture(`mcp_${event}`, {
            error_type: errorType
        });
    }

    /**
     * Track MCP disconnect with detailed context for debugging.
     */
    mcpDisconnectedWithContext(context: {
        reason: 'intentional' | 'process_exit' | 'process_error' | 'connection_closed' | 'unknown';
        exitCode?: number | null;
        signal?: string | null;
        wasIntentional: boolean;
        connectionDurationMs?: number;
        lastError?: string;
        pendingRequestsAborted?: number;
    }): void {
        this.capture('mcp_disconnected', {
            disconnect_reason: context.reason,
            exit_code: context.exitCode,
            signal: context.signal,
            was_intentional: context.wasIntentional,
            connection_duration_ms: context.connectionDurationMs,
            last_error: context.lastError?.substring(0, 500),
            pending_requests_aborted: context.pendingRequestsAborted,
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

    /**
     * Track MCP server start failure with detailed exception info.
     */
    mcpServerStartFailed(properties: {
        phase: 'spawn' | 'initialize' | 'handshake' | 'unknown';
        errorMessage: string;
        errorName?: string;
        errorStack?: string;
        pythonPath?: string;
        serverPath?: string;
        workspaceRoot?: string;
        connectionTimeoutMs?: number;
        exitCode?: number;
        signal?: string;
    }): void {
        this.capture('mcp_server_start_failed', {
            phase: properties.phase,
            error_message: properties.errorMessage.substring(0, 500),
            error_name: properties.errorName,
            error_stack: properties.errorStack?.substring(0, 1000),
            python_path_hash: properties.pythonPath ? this.hashString(properties.pythonPath).substring(0, 8) : undefined,
            server_path_present: !!properties.serverPath,
            workspace_root_hash: properties.workspaceRoot ? this.hashString(properties.workspaceRoot).substring(0, 8) : undefined,
            connection_timeout_ms: properties.connectionTimeoutMs,
            exit_code: properties.exitCode,
            signal: properties.signal,
        });
    }

    /**
     * Track analysis start failure with detailed context.
     */
    analysisStartFailed(properties: {
        failureReason: 'empty_response' | 'service_unavailable' | 'server_error' | 'no_job_id' | 'timeout' | 'unknown';
        errorMessage: string;
        responsePreview?: string;
        maxCommits?: number;
        forceFull?: boolean;
        toolCallDurationMs?: number;
    }): void {
        this.capture('analysis_start_failed', {
            failure_reason: properties.failureReason,
            error_message: properties.errorMessage.substring(0, 500),
            response_preview: properties.responsePreview?.substring(0, 200),
            max_commits: properties.maxCommits,
            force_full: properties.forceFull,
            tool_call_duration_ms: properties.toolCallDurationMs,
        });
    }

    /**
     * Track MCP tool call failure with detailed context.
     */
    mcpToolCallFailed(properties: {
        toolName: string;
        errorMessage: string;
        errorType: 'timeout' | 'execution' | 'parse' | 'connection' | 'unknown';
        durationMs: number;
        responsePreview?: string;
    }): void {
        this.capture('mcp_tool_call_failed', {
            tool_name: properties.toolName,
            error_message: properties.errorMessage.substring(0, 500),
            error_type: properties.errorType,
            duration_ms: properties.durationMs,
            response_preview: properties.responsePreview?.substring(0, 200),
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

    // -------------------------------------------------------------------------
    // SCIP Indexer Tracking
    // -------------------------------------------------------------------------

    /**
     * Track SCIP indexer availability check at startup.
     * Reports which indexers are already installed vs need installation.
     */
    scipIndexerAvailability(properties: {
        language: 'python' | 'typescript';
        isAvailable: boolean;
        version?: string;
        installedPath?: string;
    }): void {
        this.capture('scip_indexer_availability', {
            language: properties.language,
            is_available: properties.isAvailable,
            version: properties.version,
            installed_path_present: !!properties.installedPath,
        });
    }

    /**
     * Track SCIP indexer installation attempt.
     */
    scipIndexerInstallAttempted(properties: {
        language: 'python' | 'typescript';
        installLocation: 'global' | 'prefix' | 'local';
        npmAvailable: boolean;
    }): void {
        this.capture('scip_indexer_install_attempted', {
            language: properties.language,
            install_location: properties.installLocation,
            npm_available: properties.npmAvailable,
        });
    }

    /**
     * Track SCIP indexer installation result.
     */
    scipIndexerInstallCompleted(properties: {
        language: 'python' | 'typescript';
        success: boolean;
        durationMs: number;
        errorMessage?: string;
        errorType?: string;
        version?: string;
        installLocation?: string;
    }): void {
        this.capture('scip_indexer_install_completed', {
            language: properties.language,
            success: properties.success,
            duration_ms: properties.durationMs,
            error_message: properties.errorMessage?.substring(0, 500),
            error_type: properties.errorType,
            version: properties.version,
            install_location: properties.installLocation,
        });
    }

    /**
     * Track when SCIP indexer is skipped (e.g., npm not available).
     */
    scipIndexerSkipped(properties: {
        language: 'python' | 'typescript';
        reason: 'npm_unavailable' | 'already_installed' | 'install_failed';
        fallback: 'tree_sitter';
    }): void {
        this.capture('scip_indexer_skipped', {
            language: properties.language,
            reason: properties.reason,
            fallback: properties.fallback,
        });
    }
}

// Singleton export
export const telemetry = new TelemetryService();

/**
 * Build telemetry context environment variables for MCP server processes.
 * Returns an object with PORTCULLIS_* env vars that can be spread into process env.
 */
export function buildTelemetryEnvVars(): Record<string, string> {
    const env: Record<string, string> = {};

    if (telemetry.userId) {
        env.PORTCULLIS_USER_ID = telemetry.userId;
    }
    if (telemetry.githubUsername) {
        env.PORTCULLIS_GITHUB_USERNAME = telemetry.githubUsername;
    }
    if (telemetry.repoHash) {
        env.PORTCULLIS_REPO_HASH = telemetry.repoHash;
    }
    if (telemetry.repoName) {
        env.PORTCULLIS_REPO_NAME = telemetry.repoName;
    }
    if (telemetry.sessionId) {
        env.PORTCULLIS_SESSION_ID = telemetry.sessionId;
    }
    if (telemetry.ideType) {
        env.PORTCULLIS_IDE_TYPE = telemetry.ideType;
    }

    return env;
}
