import { ChildProcess, spawn } from 'child_process';
import { EventEmitter } from 'events';
import * as readline from 'readline';
import {
    MCPConnectionStatus,
    MCPToolResult,
    JobStatus,
    JsonRpcRequest,
    JsonRpcResponse,
    parseJobStatusFromText,
    extractJobIdFromText
} from './protocol';
import { Logger } from '../utils/logger';

interface PendingRequest {
    resolve: (result: unknown) => void;
    reject: (error: Error) => void;
    timeout: NodeJS.Timeout;
}

export class HistorepoMCPClient extends EventEmitter {
    private process: ChildProcess | null = null;
    private requestId = 0;
    private pendingRequests: Map<number, PendingRequest> = new Map();
    private status: MCPConnectionStatus = 'disconnected';
    private workspaceRoot: string = '';
    private readline: readline.Interface | null = null;
    private buffer: string = '';

    constructor(private logger: Logger) {
        super();
    }

    // Event emitter typed methods
    onStatusChange(listener: (status: MCPConnectionStatus) => void): void {
        this.on('statusChange', listener);
    }

    onNotification(listener: (method: string, params: unknown) => void): void {
        this.on('notification', listener);
    }

    getConnectionStatus(): MCPConnectionStatus {
        return this.status;
    }

    isConnected(): boolean {
        return this.status === 'connected';
    }

    async connect(
        pythonPath: string,
        serverPath: string,
        workspaceRoot: string,
        timeout: number = 30000
    ): Promise<void> {
        if (this.process) {
            await this.disconnect();
        }

        this.workspaceRoot = workspaceRoot;
        this.setStatus('connecting');

        return new Promise((resolve, reject) => {
            const timeoutId = setTimeout(() => {
                this.setStatus('error');
                reject(new Error('MCP server startup timeout'));
            }, timeout);

            try {
                this.logger.info(`Starting MCP server: ${pythonPath} ${serverPath}`);
                this.logger.debug(`Workspace root: ${workspaceRoot}`);

                this.process = spawn(pythonPath, [serverPath], {
                    cwd: workspaceRoot,
                    env: {
                        ...process.env,
                        HISTOREPO_AUTO_REPO: workspaceRoot,
                        PYTHONUNBUFFERED: '1'
                    },
                    stdio: ['pipe', 'pipe', 'pipe']
                });

                // Handle stdout with line-based reading for JSON-RPC
                if (this.process.stdout) {
                    this.readline = readline.createInterface({
                        input: this.process.stdout,
                        crlfDelay: Infinity
                    });

                    this.readline.on('line', (line) => {
                        this.handleServerLine(line);
                    });
                }

                // Handle stderr for logging
                if (this.process.stderr) {
                    this.process.stderr.on('data', (data: Buffer) => {
                        const text = data.toString().trim();
                        if (text) {
                            this.logger.debug(`[MCP Server] ${text}`);
                        }
                    });
                }

                // Handle process events
                this.process.on('error', (error) => {
                    clearTimeout(timeoutId);
                    this.logger.error('MCP process error', error);
                    this.setStatus('error');
                    reject(error);
                });

                this.process.on('exit', (code, signal) => {
                    this.logger.info(`MCP process exited: code=${code}, signal=${signal}`);
                    this.cleanup();
                    this.setStatus('disconnected');
                });

                // Give the server a moment to start, then try initialization
                setTimeout(async () => {
                    try {
                        // Send initialize request to verify connection
                        const result = await this.sendRequest('initialize', {
                            protocolVersion: '2024-11-05',
                            capabilities: {},
                            clientInfo: {
                                name: 'historepo-vscode',
                                version: '0.1.0'
                            }
                        }, 10000);
                        
                        clearTimeout(timeoutId);
                        this.logger.info('MCP server initialized successfully');
                        this.setStatus('connected');
                        resolve();
                    } catch (error) {
                        // If initialize fails, the server might use a different protocol
                        // Try calling a simple tool to verify connectivity
                        try {
                            await this.callTool('historepo_status', {}, 5000);
                            clearTimeout(timeoutId);
                            this.logger.info('MCP server connected (tool call verification)');
                            this.setStatus('connected');
                            resolve();
                        } catch (toolError) {
                            clearTimeout(timeoutId);
                            this.logger.error('MCP server verification failed', toolError);
                            this.setStatus('error');
                            reject(new Error('Failed to verify MCP server connection'));
                        }
                    }
                }, 1000);

            } catch (error) {
                clearTimeout(timeoutId);
                this.logger.error('Failed to spawn MCP process', error);
                this.setStatus('error');
                reject(error);
            }
        });
    }

    async disconnect(): Promise<void> {
        if (this.process) {
            this.logger.info('Disconnecting MCP server...');
            
            // Give the process a chance to exit gracefully
            this.process.kill('SIGTERM');
            
            await new Promise<void>((resolve) => {
                const timeout = setTimeout(() => {
                    if (this.process) {
                        this.process.kill('SIGKILL');
                    }
                    resolve();
                }, 5000);

                if (this.process) {
                    this.process.once('exit', () => {
                        clearTimeout(timeout);
                        resolve();
                    });
                } else {
                    clearTimeout(timeout);
                    resolve();
                }
            });

            this.cleanup();
        }
    }

    private cleanup(): void {
        if (this.readline) {
            this.readline.close();
            this.readline = null;
        }

        // Reject all pending requests
        for (const [id, pending] of this.pendingRequests) {
            clearTimeout(pending.timeout);
            pending.reject(new Error('Connection closed'));
        }
        this.pendingRequests.clear();

        this.process = null;
        this.buffer = '';
    }

    private setStatus(status: MCPConnectionStatus): void {
        if (this.status !== status) {
            this.status = status;
            this.emit('statusChange', status);
        }
    }

    private handleServerLine(line: string): void {
        if (!line.trim()) {
            return;
        }

        try {
            const message = JSON.parse(line) as JsonRpcResponse;
            
            if ('id' in message && message.id !== null) {
                // Response to a request
                const pending = this.pendingRequests.get(message.id as number);
                if (pending) {
                    clearTimeout(pending.timeout);
                    this.pendingRequests.delete(message.id as number);

                    if (message.error) {
                        pending.reject(new Error(message.error.message));
                    } else {
                        pending.resolve(message.result);
                    }
                }
            } else if ('method' in message) {
                // Notification from server
                this.emit('notification', (message as unknown as { method: string }).method, message);
            }
        } catch (error) {
            // Not valid JSON, might be debug output
            this.logger.debug(`[MCP Raw] ${line}`);
        }
    }

    private async sendRequest(method: string, params: unknown, timeout: number = 30000): Promise<unknown> {
        if (!this.process || !this.process.stdin) {
            throw new Error('MCP server not connected');
        }

        const id = ++this.requestId;
        const request: JsonRpcRequest = {
            jsonrpc: '2.0',
            id,
            method,
            params
        };

        return new Promise((resolve, reject) => {
            const timeoutId = setTimeout(() => {
                this.pendingRequests.delete(id);
                reject(new Error(`Request timeout: ${method}`));
            }, timeout);

            this.pendingRequests.set(id, {
                resolve,
                reject,
                timeout: timeoutId
            });

            const message = JSON.stringify(request) + '\n';
            this.process!.stdin!.write(message, (error) => {
                if (error) {
                    clearTimeout(timeoutId);
                    this.pendingRequests.delete(id);
                    reject(error);
                }
            });
        });
    }

    async callTool(name: string, args: Record<string, unknown>, timeout: number = 60000): Promise<MCPToolResult> {
        const result = await this.sendRequest('tools/call', {
            name,
            arguments: args
        }, timeout) as MCPToolResult;

        return result;
    }

    // ============== High-Level Tool Methods ==============

    async startFullAnalysis(maxCommits: number = 100): Promise<string> {
        const result = await this.callTool('historepo_start_full_analysis', {
            max_commits: maxCommits
        }, 10000);

        const text = result.content?.[0]?.text || '';
        const jobId = extractJobIdFromText(text);
        
        if (!jobId) {
            throw new Error('Failed to get job ID from analysis start response');
        }

        return jobId;
    }

    async checkJobStatus(jobId: string): Promise<JobStatus> {
        const result = await this.callTool('historepo_check_job_status', {
            job_id: jobId
        }, 10000);

        const text = result.content?.[0]?.text || '';
        const parsed = parseJobStatusFromText(text);

        return {
            state: parsed.state || 'pending',
            progress: parsed.progress || 0,
            message: parsed.message,
            error: parsed.error,
            elapsed_seconds: parsed.elapsed_seconds || 0
        };
    }

    async quickSafetyCheck(filePath: string, symbolName?: string): Promise<string> {
        const result = await this.callTool('historepo_quick_safety_check', {
            file_path: filePath,
            symbol_name: symbolName
        }, 30000);

        return result.content?.[0]?.text || '';
    }

    async whyDoesThisExist(filePath: string, symbolName?: string): Promise<string> {
        const result = await this.callTool('historepo_why_does_this_exist', {
            file_path: filePath,
            symbol_name: symbolName
        }, 30000);

        return result.content?.[0]?.text || '';
    }

    async getSymbolEvolution(symbolName: string): Promise<string> {
        const result = await this.callTool('get_symbol_evolution', {
            symbol_name: symbolName
        }, 30000);

        return result.content?.[0]?.text || '';
    }

    async getBreakingChangesSince(sinceCommit: string): Promise<string> {
        const result = await this.callTool('get_breaking_changes_since', {
            since_commit: sinceCommit
        }, 30000);

        return result.content?.[0]?.text || '';
    }

    async getServerStatus(): Promise<string> {
        const result = await this.callTool('historepo_status', {}, 10000);
        return result.content?.[0]?.text || '';
    }
}