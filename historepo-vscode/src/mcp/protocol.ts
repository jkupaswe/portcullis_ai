/**
 * MCP Protocol Types for Portcullis
 *
 * Defines the message formats and types for JSON-RPC communication
 * with the Portcullis MCP server.
 */

// JSON-RPC 2.0 base types
export interface JsonRpcRequest {
    jsonrpc: '2.0';
    id: number | string;
    method: string;
    params?: unknown;
}

export interface JsonRpcResponse {
    jsonrpc: '2.0';
    id: number | string | null;
    result?: unknown;
    error?: JsonRpcError;
}

export interface JsonRpcNotification {
    jsonrpc: '2.0';
    method: string;
    params?: unknown;
}

export interface JsonRpcError {
    code: number;
    message: string;
    data?: unknown;
}

// MCP-specific types
export type MCPConnectionStatus = 'disconnected' | 'connecting' | 'connected' | 'error';

export interface MCPToolCallParams {
    name: string;
    arguments: Record<string, unknown>;
}

export interface MCPToolResult {
    content: Array<{
        type: 'text';
        text: string;
    }>;
    isError?: boolean;
}

// Job status types
export enum JobState {
    PENDING = 'pending',
    RUNNING = 'running',
    COMPLETED = 'completed',
    FAILED = 'failed',
    TIMEOUT = 'timeout',
    CANCELLED = 'cancelled',
}

export interface JobStatus {
    state: JobState | string;  // Allow both enum and string
    progress: number;  // 0.0 to 1.0
    message?: string;
    result?: unknown;
    error?: string;
    elapsed_seconds: number;
}

export interface JobInfo {
    job_id: string;
    status: JobStatus;
}

// Tool-specific argument types
export interface StartFullAnalysisArgs {
    max_commits?: number;
    languages?: string[];
}

export interface CheckJobStatusArgs {
    job_id: string;
}

export interface QuickSafetyCheckArgs {
    file_path: string;
    symbol_name?: string;
    proposed_change?: string;
}

export interface WhyDoesThisExistArgs {
    file_path: string;
    symbol_name?: string;
}

export interface GetSymbolEvolutionArgs {
    symbol_name: string;
}

export interface PredictChangeImpactArgs {
    symbol_name: string;
    file_path?: string;
    include_transitive?: boolean;
}

// Response parsing helpers
function normalizeToolText(text: string): string {
    // Backend outputs markdown like **State:** and `job_id`
    return text.replace(/[`*]/g, '');
}

export function parseJobStatusFromText(text: string): Partial<JobStatus> {
    const normalized = normalizeToolText(text);

    const stateMatch = normalized.match(/State:\s*(\w+)/i);
    const progressMatch = normalized.match(/Progress:\s*([\d.]+)%?/i);
    const messageMatch = normalized.match(/Message:\s*(.+?)(?:\n|$)/i);
    const errorMatch = normalized.match(/Error:\s*(.+?)(?:\n|$)/i);
    const elapsedMatch = normalized.match(/Elapsed:\s*([\d.]+)s?/i);

    return {
        state: stateMatch ? (stateMatch[1].toLowerCase() as JobState) : undefined,
        progress: progressMatch ? parseFloat(progressMatch[1]) / 100 : undefined,
        message: messageMatch ? messageMatch[1].trim() : undefined,
        error: errorMatch ? errorMatch[1].trim() : undefined,
        elapsed_seconds: elapsedMatch ? parseFloat(elapsedMatch[1]) : undefined,
    };
}

export function extractJobIdFromText(text: string): string | undefined {
    const normalized = normalizeToolText(text);

    const patterns: RegExp[] = [
        /job_id[:\s]+["']?([a-zA-Z0-9_-]+)["']?/i,        // job_id: abc
        /job_id\s*=\s*["']?([a-zA-Z0-9_-]+)["']?/i,       // job_id="abc"
        /Job ID[:\s]+([a-zA-Z0-9_-]+)/i,                  // Job ID: abc
    ];

    for (const re of patterns) {
        const match = normalized.match(re);
        if (match) return match[1];
    }

    return undefined;
}
