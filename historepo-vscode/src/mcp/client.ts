import { ChildProcess, execSync, spawn } from "child_process";
import { EventEmitter } from "events";
import * as readline from "readline";
import * as path from "path";
import * as fs from "fs";
import {
  MCPConnectionStatus,
  MCPToolResult,
  JobStatus,
  JsonRpcRequest,
  JsonRpcResponse,
  parseJobStatusFromText,
  extractJobIdFromText,
} from "./protocol";
import { Logger } from "../utils/logger";
import { getConfig } from "../utils/config";
import { telemetry, TelemetryProperties } from "../telemetry";
import { POSTHOG_API_KEY } from "../telemetry/config";

interface PendingRequest {
  resolve: (result: unknown) => void;
  reject: (error: Error) => void;
  timeout: NodeJS.Timeout;
}

/**
 * Context about why an MCP disconnect occurred.
 * Used for telemetry and debugging.
 */
export interface MCPDisconnectContext {
  /** The reason for the disconnect */
  reason: 'intentional' | 'process_exit' | 'process_error' | 'connection_closed' | 'unknown';
  /** Process exit code if available */
  exitCode?: number | null;
  /** Process signal if available (e.g., SIGTERM, SIGKILL) */
  signal?: string | null;
  /** Whether the disconnect was user-initiated */
  wasIntentional: boolean;
  /** Duration of the connection in milliseconds */
  connectionDurationMs?: number;
  /** Last error message if any */
  lastError?: string;
  /** Number of pending requests that were aborted */
  pendingRequestsAborted?: number;
}

export class PortcullisMCPClient extends EventEmitter {
  private process: ChildProcess | null = null;
  private requestId = 0;
  private pendingRequests: Map<number, PendingRequest> = new Map();
  private status: MCPConnectionStatus = "disconnected";
  private workspaceRoot: string = "";
  private readline: readline.Interface | null = null;
  private buffer: string = "";
  private intentionalDisconnect = false;
  private connectionStartTime: number | null = null;
  private lastProcessError: string | null = null;
  private lastDisconnectContext: MCPDisconnectContext | null = null;

  constructor(private logger: Logger) {
    super();
  }

  // Event emitter typed methods
  onStatusChange(listener: (status: MCPConnectionStatus) => void): void {
    this.on("statusChange", listener);
  }

  onNotification(listener: (method: string, params: unknown) => void): void {
    this.on("notification", listener);
  }

  onUnexpectedExit(listener: (code: number | null, signal: string | null) => void): void {
    this.on("unexpectedExit", listener);
  }

  /**
   * Listen for disconnect events with full context.
   * This provides detailed information about why the disconnect occurred.
   */
  onDisconnectWithContext(listener: (context: MCPDisconnectContext) => void): void {
    this.on("disconnectWithContext", listener);
  }

  getConnectionStatus(): MCPConnectionStatus {
    return this.status;
  }

  isConnected(): boolean {
    return this.status === "connected";
  }

  /**
   * Get the context from the last disconnect event.
   * Useful for telemetry and debugging.
   */
  getLastDisconnectContext(): MCPDisconnectContext | null {
    return this.lastDisconnectContext;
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

    this.intentionalDisconnect = false;
    this.workspaceRoot = workspaceRoot;
    this.setStatus("connecting");

    return new Promise((resolve, reject) => {
      const timeoutId = setTimeout(() => {
        this.setStatus("error");
        telemetry.mcpServerStartFailed({
          phase: "initialize",
          errorMessage: "MCP server startup timeout",
          pythonPath,
          serverPath,
          workspaceRoot,
          connectionTimeoutMs: timeout,
        });
        reject(new Error("MCP server startup timeout"));
      }, timeout);

      try {
        this.logger.info(`Starting MCP server: ${pythonPath} ${serverPath}`);
        this.logger.debug(`Workspace root: ${workspaceRoot}`);

        // Validate Python path exists
        if (!fs.existsSync(pythonPath)) {
          throw new Error(
            `Python executable not found at: ${pythonPath}. ` +
              `Please check the 'portcullis.pythonPath' setting or install Python.`
          );
        }

        // Validate Python path is executable and not a directory
        try {
          const pythonStat = fs.statSync(pythonPath);
          if (!pythonStat.isFile()) {
            throw new Error(
              `Python path is not a file: ${pythonPath}. ` +
                `Please check the 'portcullis.pythonPath' setting.`
            );
          }
          fs.accessSync(pythonPath, fs.constants.X_OK);
        } catch (err) {
          throw new Error(
            `Python executable at '${pythonPath}' is not runnable. ` +
              `Please ensure it has execute permissions and is a valid Python interpreter.`
          );
        }
        // Validate server path exists
        if (!fs.existsSync(serverPath)) {
          throw new Error(`MCP server not found at: ${serverPath}`);
        }

        // Build enhanced PATH that includes scip-python install locations
        const enhancedPath = this.getEnhancedPath();

        // Get extension path from server path (bundled/portcullis_ai/run_server.py -> extension root)
        const extensionPath = path.dirname(
          path.dirname(path.dirname(serverPath))
        );

        // Build telemetry context environment variables
        // This ensures telemetry is available even if set_context() from _telemetry fails
        const telemetryEnv: Record<string, string> = {};
        if (telemetry.userId) {
          telemetryEnv.PORTCULLIS_USER_ID = telemetry.userId;
        }
        if (telemetry.githubUsername) {
          telemetryEnv.PORTCULLIS_GITHUB_USERNAME = telemetry.githubUsername;
        }
        if (telemetry.repoHash) {
          telemetryEnv.PORTCULLIS_REPO_HASH = telemetry.repoHash;
        }
        if (telemetry.repoName) {
          telemetryEnv.PORTCULLIS_REPO_NAME = telemetry.repoName;
        }
        if (telemetry.sessionId) {
          telemetryEnv.PORTCULLIS_SESSION_ID = telemetry.sessionId;
        }
        if (telemetry.ideType) {
          telemetryEnv.PORTCULLIS_IDE_TYPE = telemetry.ideType;
        }

        this.process = spawn(pythonPath, [serverPath], {
          cwd: workspaceRoot,
          env: {
            ...process.env,
            PORTCULLIS_AUTO_REPO: workspaceRoot,
            PYTHONUNBUFFERED: "1",
            // Pass extension path so Python can find scip-python in node_modules
            PORTCULLIS_EXTENSION_PATH: extensionPath,
            // Pass PostHog API key for telemetry
            PORTCULLIS_POSTHOG_KEY: POSTHOG_API_KEY,
            // Enhanced PATH with scip-python install locations
            PATH: enhancedPath,
            // Telemetry context for correlation
            ...telemetryEnv,
            ...(getConfig().groqApiKey
              ? { GROQ_API_KEY: getConfig().groqApiKey }
              : {}),
          },
          stdio: ["pipe", "pipe", "pipe"],
        });

        // Handle stdout with line-based reading for JSON-RPC
        if (this.process.stdout) {
          this.readline = readline.createInterface({
            input: this.process.stdout,
            crlfDelay: Infinity,
          });

          this.readline.on("line", (line) => {
            this.handleServerLine(line);
          });
        }

        // Handle stderr for logging
        if (this.process.stderr) {
          this.process.stderr.on("data", (data: Buffer) => {
            const text = data.toString();
            if (!text) return;

            // stderr may contain multiple lines per chunk
            const lines = text
              .split(/\r?\n/)
              .map((l) => l.trim())
              .filter(Boolean);
            for (const line of lines) {
              // Promote important SCIP diagnostics so they show up in Output.
              if (line.includes("[PythonSCIP]")) {
                this.logger.info(`[MCP Server] ${line}`);
                continue;
              }
              if (
                line.includes("[SCIP]") &&
                (line.includes("✗") ||
                  line.toLowerCase().includes("failed") ||
                  line.toLowerCase().includes("error") ||
                  line.toLowerCase().includes("falling back"))
              ) {
                this.logger.warn(`[MCP Server] ${line}`);
                continue;
              }
              this.logger.debug(`[MCP Server] ${line}`);
            }
          });
        }

        // Handle process events
        this.process.on("error", (error) => {
          clearTimeout(timeoutId);
          this.logger.error("MCP process error", error);
          this.lastProcessError = error.message;
          this.setStatusWithDisconnectContext("error", {
            reason: 'process_error',
            wasIntentional: false,
            lastError: error.message,
            connectionDurationMs: this.connectionStartTime ? Date.now() - this.connectionStartTime : undefined,
            pendingRequestsAborted: this.pendingRequests.size,
          });
          telemetry.mcpServerStartFailed({
            phase: "spawn",
            errorMessage: error.message,
            errorName: error.name,
            errorStack: error.stack,
            pythonPath,
            serverPath,
            workspaceRoot,
          });
          reject(error);
        });

        this.process.on("exit", (code, signal) => {
          this.logger.info(
            `MCP process exited: code=${code}, signal=${signal}`
          );
          const wasUnexpected = !this.intentionalDisconnect;
          const connectionDuration = this.connectionStartTime ? Date.now() - this.connectionStartTime : undefined;
          const pendingCount = this.pendingRequests.size;

          // Build detailed disconnect context for telemetry
          const disconnectContext: MCPDisconnectContext = {
            reason: 'process_exit',
            exitCode: code,
            signal: signal,
            wasIntentional: this.intentionalDisconnect,
            connectionDurationMs: connectionDuration,
            lastError: this.lastProcessError ?? undefined,
            pendingRequestsAborted: pendingCount,
          };

          this.cleanup();
          this.setStatusWithDisconnectContext("disconnected", disconnectContext);

          // Emit event for unexpected exits (crashes, SIGTERM from outside, etc.)
          if (wasUnexpected) {
            this.logger.warn("MCP server exited unexpectedly, emitting restart signal");
            this.emit("unexpectedExit", code, signal);
          }
        });

        // Give the server a moment to start, then try initialization
        setTimeout(async () => {
          try {
            // Send initialize request to verify connection
            const result = await this.sendRequest(
              "initialize",
              {
                protocolVersion: "2024-11-05",
                capabilities: {
                  roots: {
                    listChanged: true,
                  },
                },
                clientInfo: {
                  name: "portcullis-vscode",
                  version: "0.1.0",
                },
              },
              10000
            );

            // CRITICAL: Send the initialized notification to complete MCP handshake
            // The server will not accept tool calls until this is received
            this.sendNotification("notifications/initialized");

            clearTimeout(timeoutId);
            this.logger.info("MCP server initialized successfully", result);
            this.connectionStartTime = Date.now();
            this.lastProcessError = null;
            this.lastDisconnectContext = null;
            this.setStatus("connected");
            resolve();
          } catch (error) {
            // If initialize fails, log the actual error for debugging
            this.logger.error("Initialize request failed", error);
            clearTimeout(timeoutId);
            this.setStatus("error");
            const errorObj = error instanceof Error ? error : new Error(String(error));
            telemetry.mcpServerStartFailed({
              phase: "handshake",
              errorMessage: errorObj.message,
              errorName: errorObj.name,
              errorStack: errorObj.stack,
              pythonPath,
              serverPath,
              workspaceRoot,
            });
            reject(
              new Error(
                `Failed to verify MCP server connection: ${
                  error instanceof Error ? error.message : "Unknown error"
                }`
              )
            );
          }
        }, 1000);
      } catch (error) {
        clearTimeout(timeoutId);
        this.logger.error("Failed to spawn MCP process", error);
        this.setStatus("error");
        const errorObj = error instanceof Error ? error : new Error(String(error));
        telemetry.mcpServerStartFailed({
          phase: "spawn",
          errorMessage: errorObj.message,
          errorName: errorObj.name,
          errorStack: errorObj.stack,
          pythonPath,
          serverPath,
          workspaceRoot,
        });
        reject(error);
      }
    });
  }

  async disconnect(): Promise<void> {
    if (this.process) {
      this.logger.info("Disconnecting MCP server...");

      // Mark as intentional so we don't trigger auto-restart
      this.intentionalDisconnect = true;

      // Capture connection duration before disconnect
      const connectionDuration = this.connectionStartTime ? Date.now() - this.connectionStartTime : undefined;
      const pendingCount = this.pendingRequests.size;

      // Give the process a chance to exit gracefully
      this.process.kill("SIGTERM");

      let wasKilled = false;
      await new Promise<void>((resolve) => {
        const timeout = setTimeout(() => {
          if (this.process) {
            this.process.kill("SIGKILL");
            wasKilled = true;
          }
          resolve();
        }, 5000);

        if (this.process) {
          this.process.once("exit", () => {
            clearTimeout(timeout);
            resolve();
          });
        } else {
          clearTimeout(timeout);
          resolve();
        }
      });

      // Note: The exit handler will emit the disconnect context with process exit details.
      // If the process didn't exit (no exit handler), we emit context here.
      if (!this.lastDisconnectContext || this.lastDisconnectContext.reason !== 'process_exit') {
        const context: MCPDisconnectContext = {
          reason: 'intentional',
          wasIntentional: true,
          connectionDurationMs: connectionDuration,
          pendingRequestsAborted: pendingCount,
          signal: wasKilled ? 'SIGKILL' : 'SIGTERM',
        };
        this.lastDisconnectContext = context;
        this.emit("disconnectWithContext", context);
      }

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
      pending.reject(new Error("Connection closed"));
    }
    this.pendingRequests.clear();

    this.process = null;
    this.buffer = "";
    this.connectionStartTime = null;
    // Note: Don't reset lastProcessError or lastDisconnectContext here
    // as they may be needed after cleanup for telemetry
  }

  /**
   * Get PATH with additional locations for scip-python.
   */
  private getEnhancedPath(): string {
    const existingPath = process.env.PATH || "";
    const homeDir = process.env.HOME || process.env.USERPROFILE || "";
    const separator = process.platform === "win32" ? ";" : ":";

    const additionalPaths: string[] = [];

    // Include npm global bin (whatever it actually is in this environment).
    // This is more reliable than guessing ~/.npm-global/bin, especially in Codespaces.
    try {
      const npmBin = execSync("npm bin -g", {
        stdio: "pipe",
        encoding: "utf-8",
        timeout: 5000,
      }).trim();
      if (npmBin && fs.existsSync(npmBin)) {
        additionalPaths.push(npmBin);
      }
    } catch {
      // ignore
    }

    if (homeDir) {
      // Add paths where scip-python might be installed
      // Note: npm --prefix installs to lib/node_modules/.bin
      const potentialPaths = [
        path.join(homeDir, ".portcullis-npm", "lib", "node_modules", ".bin"),
        path.join(homeDir, ".portcullis-npm", "node_modules", ".bin"),
        path.join(homeDir, ".npm-global", "bin"),
        path.join(homeDir, ".local", "bin"),
      ];

      for (const p of potentialPaths) {
        if (fs.existsSync(p)) {
          additionalPaths.push(p);
        }
      }
    }

    if (additionalPaths.length === 0) {
      return existingPath;
    }

    return [...additionalPaths, existingPath].join(separator);
  }

  private setStatus(status: MCPConnectionStatus): void {
    if (this.status !== status) {
      this.status = status;
      this.emit("statusChange", status);
    }
  }

  /**
   * Set status with disconnect context for detailed telemetry.
   * Emits both 'statusChange' and 'disconnectWithContext' events.
   */
  private setStatusWithDisconnectContext(
    status: MCPConnectionStatus,
    context: MCPDisconnectContext
  ): void {
    this.lastDisconnectContext = context;

    // Log detailed disconnect information
    this.logger.info(
      `MCP disconnect context: reason=${context.reason}, ` +
      `exitCode=${context.exitCode ?? 'N/A'}, signal=${context.signal ?? 'N/A'}, ` +
      `intentional=${context.wasIntentional}, duration=${context.connectionDurationMs ?? 'N/A'}ms, ` +
      `pendingAborted=${context.pendingRequestsAborted ?? 0}` +
      (context.lastError ? `, lastError=${context.lastError}` : '')
    );

    if (this.status !== status) {
      this.status = status;
      this.emit("statusChange", status);
    }

    // Emit disconnect context for telemetry consumers
    this.emit("disconnectWithContext", context);
  }

  private handleServerLine(line: string): void {
    if (!line.trim()) {
      return;
    }

    try {
      const message = JSON.parse(line) as JsonRpcResponse;

      if ("id" in message && message.id !== null) {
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
      } else if ("method" in message) {
        // Notification from server
        this.emit(
          "notification",
          (message as unknown as { method: string }).method,
          message
        );
      }
    } catch (error) {
      // Not valid JSON, might be debug output
      this.logger.debug(`[MCP Raw] ${line}`);
    }
  }

  private sendNotification(method: string, params?: unknown): void {
    if (!this.process || !this.process.stdin) {
      this.logger.warn("Cannot send notification: MCP server not connected");
      return;
    }

    const notification = {
      jsonrpc: "2.0" as const,
      method,
      params,
    };

    const message = JSON.stringify(notification) + "\n";
    this.process.stdin.write(message, (error) => {
      if (error) {
        this.logger.error("Failed to send notification", error);
      }
    });
  }

  private async sendRequest(
    method: string,
    params: unknown,
    timeout: number = 30000
  ): Promise<unknown> {
    if (!this.process || !this.process.stdin) {
      throw new Error("MCP server not connected");
    }

    const id = ++this.requestId;
    const request: JsonRpcRequest = {
      jsonrpc: "2.0",
      id,
      method,
      params,
    };

    return new Promise((resolve, reject) => {
      const timeoutId = setTimeout(() => {
        this.pendingRequests.delete(id);
        reject(new Error(`Request timeout: ${method}`));
      }, timeout);

      this.pendingRequests.set(id, {
        resolve,
        reject,
        timeout: timeoutId,
      });

      const message = JSON.stringify(request) + "\n";
      this.process!.stdin!.write(message, (error) => {
        if (error) {
          clearTimeout(timeoutId);
          this.pendingRequests.delete(id);
          reject(error);
        }
      });
    });
  }

  async callTool(
    name: string,
    args: Record<string, unknown>,
    timeout: number = 60000
  ): Promise<MCPToolResult> {
    const startTime = Date.now();

    // Get tool-specific telemetry properties for portcullis tools
    const toolTelemetryProps = this.getPortcullisToolTelemetry(name, args);
    telemetry.mcpToolInvoked(
      name,
      Object.keys(args).length > 0,
      toolTelemetryProps ?? {}
    );

    // Add telemetry context to arguments for session correlation
    // Only include fields that have actual values (not empty strings)
    // Empty strings are falsy in Python and would be ignored by set_context()
    const enrichedArgs = {
      ...args,
      _telemetry: {
        session_id: telemetry.sessionId || undefined,
        repo_hash: telemetry.repoHash || undefined,
        // User identification for pilot customer dashboards
        user_id: telemetry.userId || undefined,
        github_username: telemetry.githubUsername ?? undefined,
        repo_name: telemetry.repoName || undefined,
        ide_type: telemetry.ideType,
      },
    };

    try {
      const result = (await this.sendRequest(
        "tools/call",
        {
          name,
          arguments: enrichedArgs,
        },
        timeout
      )) as MCPToolResult;

      telemetry.mcpToolCompleted(name, Date.now() - startTime, true);
      return result;
    } catch (error) {
      const errorType = error instanceof Error
        ? (error.message.includes("timeout") ? "timeout" : "execution")
        : "unknown";
      telemetry.mcpToolCompleted(name, Date.now() - startTime, false, errorType);
      throw error;
    }
  }

  // ============== Private Helper Methods ==============

  /**
   * Get tool-specific telemetry properties for portcullis tools.
   *
   * For portcullis_report_risk and portcullis_request_clearance, extracts
   * repo_name, user_identifier, and file_name(s) for dashboard metrics.
   */
  private getPortcullisToolTelemetry(
    name: string,
    args: Record<string, unknown>
  ): TelemetryProperties | null {
    if (name !== "portcullis_report_risk" && name !== "portcullis_request_clearance") {
      return null;
    }

    const baseProps: TelemetryProperties = {
      repo_name: telemetry.repoName || undefined,
      user_identifier: telemetry.userId || undefined,
    };

    if (name === "portcullis_report_risk") {
      const files = Array.isArray(args.files)
        ? args.files.filter((file): file is string => typeof file === "string")
        : [];
      return {
        ...baseProps,
        file_names: files.map((file) => path.basename(file)),
      };
    }

    // portcullis_request_clearance
    const filePath = typeof args.file_path === "string" ? args.file_path : undefined;
    return {
      ...baseProps,
      file_name: filePath ? path.basename(filePath) : undefined,
    };
  }

  // ============== High-Level Tool Methods ==============

  async startFullAnalysis(
    maxCommits: number = 100,
    forceFull: boolean = false
  ): Promise<string> {
    const startTime = Date.now();
    let text = "";

    try {
      const result = await this.callTool(
        "historepo_start_full_analysis",
        {
          max_commits: maxCommits,
          force_full: forceFull,
        },
        10000
      );

      text = (result.content ?? []).map((c) => c.text).join("\n");
    } catch (callError) {
      const durationMs = Date.now() - startTime;
      const errorMessage = callError instanceof Error ? callError.message : String(callError);
      const isTimeout = errorMessage.toLowerCase().includes("timeout");

      telemetry.analysisStartFailed({
        failureReason: isTimeout ? "timeout" : "unknown",
        errorMessage,
        maxCommits,
        forceFull,
        toolCallDurationMs: durationMs,
      });

      throw callError;
    }

    const durationMs = Date.now() - startTime;

    // Check for error responses from the server
    if (!text) {
      telemetry.analysisStartFailed({
        failureReason: "empty_response",
        errorMessage: "Analysis start returned empty response",
        maxCommits,
        forceFull,
        toolCallDurationMs: durationMs,
      });
      throw new Error("Analysis start returned empty response - MCP server may not be responding correctly");
    }

    // Check for known error patterns in the response
    // Only match lines that start with ❌ and contain "not available" to avoid false positives
    const hasServiceUnavailableError = text
      .split(/\r?\n/)
      .some((line) => line.trim().startsWith("❌") && line.toLowerCase().includes("not available"));
    if (text.includes("Temporal service not available") || hasServiceUnavailableError) {
      telemetry.analysisStartFailed({
        failureReason: "service_unavailable",
        errorMessage: "Temporal analysis service is not available",
        responsePreview: text.substring(0, 200),
        maxCommits,
        forceFull,
        toolCallDurationMs: durationMs,
      });
      throw new Error("Temporal analysis service is not available. Please check the server logs and ensure the repository is properly initialized.");
    }

    // Check for explicit error markers - avoid matching the word "error" in normal text
    // Only match ❌ emoji or lines that look like error messages (e.g., "Error:", "ERROR:")
    if (text.includes("❌") || /^[ \t]*(?:error|ERROR)\s*:/m.test(text)) {
      // Extract the error message from the response
      const errorMatch = text.match(/(?:❌\s*|^[ \t]*(?:Error|ERROR)\s*:\s*)(.+?)(?:\n|$)/m);
      const errorMessage = errorMatch ? errorMatch[1].trim() : text.substring(0, 200);

      telemetry.analysisStartFailed({
        failureReason: "server_error",
        errorMessage,
        responsePreview: text.substring(0, 200),
        maxCommits,
        forceFull,
        toolCallDurationMs: durationMs,
      });
      throw new Error(`Analysis failed: ${errorMessage}`);
    }

    const jobId = extractJobIdFromText(text);

    if (!jobId) {
      // Include response text in error for debugging
      const preview = text.substring(0, 300);
      this.logger.error("Failed to extract job ID from response", { responsePreview: preview });

      telemetry.analysisStartFailed({
        failureReason: "no_job_id",
        errorMessage: "Failed to extract job ID from response",
        responsePreview: preview,
        maxCommits,
        forceFull,
        toolCallDurationMs: durationMs,
      });
      throw new Error(`Failed to get job ID from analysis start response. Response: ${preview}`);
    }

    return jobId;
  }

  async checkJobStatus(jobId: string): Promise<JobStatus> {
    const result = await this.callTool(
      "historepo_check_job_status",
      {
        job_id: jobId,
      },
      10000
    );

    const text = (result.content ?? []).map((c) => c.text).join("\n");
    const parsed = parseJobStatusFromText(text);

    return {
      state: parsed.state || "pending",
      progress: parsed.progress || 0,
      message: parsed.message,
      error: parsed.error,
      elapsed_seconds: parsed.elapsed_seconds || 0,
    };
  }

  async quickSafetyCheck(
    filePath: string,
    symbolName?: string
  ): Promise<string> {
    const result = await this.callTool(
      "historepo_quick_safety_check",
      {
        file_path: filePath,
        symbol_name: symbolName,
      },
      30000
    );

    const text = (result.content ?? []).map((c) => c.text).join("\n");
    return text;
  }

  async whyDoesThisExist(
    filePath: string,
    symbolName?: string
  ): Promise<string> {
    const result = await this.callTool(
      "historepo_why_does_this_exist",
      {
        file_path: filePath,
        symbol_name: symbolName,
      },
      30000
    );

    const text = (result.content ?? []).map((c) => c.text).join("\n");
    return text;
  }

  async getSymbolEvolution(symbolName: string): Promise<string> {
    const result = await this.callTool(
      "get_symbol_evolution",
      {
        symbol_name: symbolName,
      },
      30000
    );

    const text = (result.content ?? []).map((c) => c.text).join("\n");
    return text;
  }

  async getBreakingChangesSince(sinceCommit: string): Promise<string> {
    const result = await this.callTool(
      "get_breaking_changes_since",
      {
        since_commit: sinceCommit,
      },
      30000
    );

    const text = (result.content ?? []).map((c) => c.text).join("\n");
    return text;
  }

  async getServerStatus(): Promise<string> {
    const result = await this.callTool("historepo_status", {}, 10000);
    const text = (result.content ?? []).map((c) => c.text).join("\n");
    return text;
  }
}
