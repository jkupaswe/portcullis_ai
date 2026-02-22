import * as vscode from "vscode";
import * as path from "path";
import * as fs from "fs";
import { PortcullisMCPClient } from "./client";
import { Logger } from "../utils/logger";
import { getConfig } from "../utils/config";
import { RuntimePythonInstaller } from "../python/runtimeInstaller";
import { telemetry } from "../telemetry";

export class MCPLifecycleManager implements vscode.Disposable {
  private isStarting = false;
  private currentWorkspace: string | undefined;
  private runtimeInstaller: RuntimePythonInstaller;
  private restartCount = 0;
  private lastRestartTime = 0;
  private static readonly MAX_RESTARTS = 3;
  private static readonly RESTART_WINDOW_MS = 60000; // 1 minute

  constructor(
    private context: vscode.ExtensionContext,
    private client: PortcullisMCPClient,
    private logger: Logger,
    runtimeInstaller?: RuntimePythonInstaller
  ) {
    this.runtimeInstaller =
      runtimeInstaller ?? new RuntimePythonInstaller(context, logger);

    // Listen for unexpected server exits and auto-restart
    this.client.onUnexpectedExit((code, signal) => {
      this.handleUnexpectedExit(code, signal);
    });
  }

  private async handleUnexpectedExit(code: number | null, signal: string | null): Promise<void> {
    if (!this.currentWorkspace) {
      this.logger.debug("No workspace set, skipping auto-restart");
      return;
    }

    const now = Date.now();

    // Reset restart count if outside the window
    if (now - this.lastRestartTime > MCPLifecycleManager.RESTART_WINDOW_MS) {
      this.restartCount = 0;
    }

    this.restartCount++;
    this.lastRestartTime = now;

    if (this.restartCount > MCPLifecycleManager.MAX_RESTARTS) {
      this.logger.error(
        `MCP server crashed ${this.restartCount} times in the last minute. ` +
        `Not restarting to prevent restart loop. Use "Portcullis: Restart Server" to try again.`
      );

      // Track restart loop
      telemetry.serverEvent('restart_loop', { restart_count: this.restartCount });

      vscode.window.showErrorMessage(
        `Portcullis: Server has crashed ${this.restartCount} times in the last minute. Click "Restart" to try again.`,
        "Restart"
      ).then(choice => {
        if (choice === "Restart") {
          this.restartCount = 0;
          this.restart();
        }
      });
      return;
    }

    this.logger.info(
      `MCP server exited unexpectedly (code=${code}, signal=${signal}). ` +
      `Auto-restarting (attempt ${this.restartCount}/${MCPLifecycleManager.MAX_RESTARTS})...`
    );

    // Track server crash
    telemetry.serverEvent('crashed', {
      exit_code: code ?? undefined,
      restart_attempt: this.restartCount
    });

    // Brief delay before restart to avoid rapid restart loops
    await new Promise(resolve => setTimeout(resolve, 2000));

    try {
      // Use longer timeout for restarts (60s) since server may need to reinitialize
      await this.start(this.currentWorkspace, 60000);
      this.logger.info("MCP server restarted successfully after crash");
      vscode.window.showInformationMessage(
        "Portcullis: Server restarted automatically after unexpected exit."
      );
    } catch (error) {
      this.logger.error("Failed to restart MCP server after crash", error);
      vscode.window.showErrorMessage(
        `Portcullis: Failed to restart server: ${error instanceof Error ? error.message : 'Unknown error'}`
      );
    }
  }

  async start(workspaceRoot: string, timeout: number = 30000): Promise<void> {
    if (this.isStarting) {
      this.logger.debug("Server start already in progress");
      return;
    }

    this.isStarting = true;
    this.currentWorkspace = workspaceRoot;
    const startTime = Date.now();

    try {
      const serverPath = this.resolveServerPath();
      this.logger.info(`Server path: ${serverPath}`);

      const pythonPath = await this.resolvePythonPath(serverPath);
      this.logger.info(`Python path: ${pythonPath}`);

      // Note: Dependencies are installed by runtimeInstaller.ensurePython()
      // called in resolvePythonPath(). No need for separate verification.

      await this.client.connect(pythonPath, serverPath, workspaceRoot, timeout);
      this.logger.info("MCP server started successfully");

      // Track server start
      telemetry.serverEvent('started', { startup_duration_ms: Date.now() - startTime });
    } catch (error) {
      this.logger.error("Failed to start MCP server", error);
      throw error;
    } finally {
      this.isStarting = false;
    }
  }

  async stop(): Promise<void> {
    await this.client.disconnect();
    this.currentWorkspace = undefined;
    telemetry.serverEvent('stopped');
  }

  async restart(): Promise<void> {
    if (this.currentWorkspace) {
      await this.stop();
      await this.start(this.currentWorkspace);
    }
  }

  /**
   * Resolve Python path with the following priority:
   * 1. User-configured path (portcullis.pythonPath)
   * 2. Bundled Python (installed at runtime if needed)
   * 3. .venv next to run_server.py (development)
   * 4. Python extension's active environment
   * 5. System Python (last resort)
   */
  private async resolvePythonPath(serverPath: string): Promise<string> {
    const config = getConfig();

    // 1. Check extension-specific setting
    if (config.pythonPath && fs.existsSync(config.pythonPath)) {
      this.logger.debug("Using user-configured Python path");
      return config.pythonPath;
    }

    // 2. Try to ensure bundled Python (downloads if needed)
    const bundledPython = await this.runtimeInstaller.ensurePython();
    if (bundledPython && fs.existsSync(bundledPython)) {
      this.logger.debug("Using bundled Python");
      return bundledPython;
    }

    // 3. Check for .venv next to run_server.py (development mode)
    const serverDir = path.dirname(serverPath);
    const devVenvPython = this.getVenvPythonPath(serverDir);
    if (devVenvPython && fs.existsSync(devVenvPython)) {
      this.logger.debug("Using development .venv next to server");
      return devVenvPython;
    }

    // 4. Try to get from Python extension
    try {
      const pythonExt = vscode.extensions.getExtension("ms-python.python");
      if (pythonExt) {
        if (!pythonExt.isActive) {
          await pythonExt.activate();
        }
        const pythonApi = pythonExt.exports;
        const activeEnv =
          await pythonApi?.environments?.getActiveEnvironmentPath?.();
        if (activeEnv?.path && fs.existsSync(activeEnv.path)) {
          this.logger.debug("Using Python extension environment");
          return activeEnv.path;
        }
      }
    } catch (error) {
      this.logger.debug("Could not get Python from Python extension", error);
    }

    // 5. No viable Python found — throw instead of falling back to bare
    //    system Python (which was already rejected by ensurePython or lacks
    //    dependencies, guaranteeing an immediate server crash).
    throw new Error(
      "No suitable Python environment found. Please install Python 3.10+ " +
      "or configure portcullis.pythonPath in VS Code settings."
    );
  }

  /**
   * Get the Python path from a .venv directory.
   */
  private getVenvPythonPath(baseDir: string): string | undefined {
    const isWindows = process.platform === "win32";
    const venvPaths = [
      path.join(
        baseDir,
        ".venv",
        isWindows ? "Scripts" : "bin",
        isWindows ? "python.exe" : "python"
      ),
      path.join(
        baseDir,
        "venv",
        isWindows ? "Scripts" : "bin",
        isWindows ? "python.exe" : "python"
      ),
    ];

    for (const venvPath of venvPaths) {
      if (fs.existsSync(venvPath)) {
        return venvPath;
      }
    }
    return undefined;
  }

  private getBundledPythonPath(): string | undefined {
    const platform = process.platform;
    const arch = process.arch;

    const pythonBin = platform === "win32" ? "python.exe" : "python3";
    const binDir = platform === "win32" ? "Scripts" : "bin";

    // Check for platform-specific bundled Python
    const platformDir = `${platform}-${arch}`;
    const bundledPath = path.join(
      this.context.extensionPath,
      "bundled",
      platformDir,
      "python",
      binDir,
      pythonBin
    );

    if (fs.existsSync(bundledPath)) {
      return bundledPath;
    }

    // Check for generic bundled Python
    const genericPath = path.join(
      this.context.extensionPath,
      "bundled",
      "python",
      binDir,
      pythonBin
    );

    if (fs.existsSync(genericPath)) {
      return genericPath;
    }

    return undefined;
  }
  private resolveServerPath(): string {
    // First, check for bundled server
    const bundledServer = path.join(
      this.context.extensionPath,
      "bundled",
      "portcullis_ai",
      "run_server.py"
    );

    if (fs.existsSync(bundledServer)) {
      return bundledServer;
    }

    // Fall back to development path (relative to extension)
    const devPaths = [
      path.join(
        this.context.extensionPath,
        "..",
        "portcullis_ai",
        "run_server.py"
      ),
      path.join(
        this.context.extensionPath,
        "..",
        "..",
        "portcullis_ai",
        "run_server.py"
      ),
    ];

    for (const devPath of devPaths) {
      const resolved = path.resolve(devPath);
      if (fs.existsSync(resolved)) {
        return resolved;
      }
    }

    throw new Error(
      "Portcullis MCP server not found. Please ensure the extension is properly installed."
    );
  }

  dispose(): void {
    this.stop().catch((error) => {
      this.logger.error("Error stopping MCP server during disposal", error);
    });
  }
}
