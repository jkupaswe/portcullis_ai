/**
 * Portcullis MCP Server Launcher
 *
 * Manages the lifecycle of the Python MCP server and proxies
 * STDIO between Codex CLI and the Python process.
 */

import { spawn, ChildProcess } from 'child_process';
import * as path from 'path';
import * as fs from 'fs';
import * as os from 'os';
import { fileURLToPath } from 'url';
import { findSuitablePython } from '../python/detector.js';
import { areDependenciesInstalled } from '../python/installer.js';
import { getEnhancedPath } from '../python/scipInstaller.js';
import { buildTelemetryContext } from '../telemetry/context.js';
import { ServerOptions } from '../types/index.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

/**
 * Simple startup logger that always writes to a temp file.
 * Helps diagnose issues when the server is launched by Codex
 * (where stderr is not visible to the user).
 */
class StartupLog {
  private logPath: string;
  private lines: string[] = [];

  constructor() {
    this.logPath = path.join(os.tmpdir(), 'portcullis-startup.log');
  }

  log(message: string): void {
    const ts = new Date().toISOString();
    this.lines.push(`[${ts}] ${message}`);
  }

  flush(): void {
    try {
      fs.writeFileSync(this.logPath, this.lines.join('\n') + '\n');
    } catch {
      // Best-effort; don't crash if we can't write the log
    }
  }
}

interface ServeOptions {
  repo?: string;
  verbose?: boolean;
  autoIndex?: boolean;
  /** Run in full mode (disables lite mode). Default: false (lite mode on). */
  fullMode?: boolean;
}

/**
 * Get the path to the run_server.py entry point.
 *
 * Resolution order (sibling first for development, bundled for npm):
 *   1. Sibling directory — when running from the monorepo via npm link,
 *      the real historepo_ai/ sits next to portcullis-codex/.  Using it
 *      directly means Python changes take effect without re-bundling.
 *   2. Bundled location — the copy shipped inside the npm package
 *      (python/historepo_ai/run_server.py).  Only used for published
 *      packages where the sibling doesn't exist.
 */
function getServerPath(): string {
  const packageRoot = path.resolve(__dirname, '..', '..');

  // 1. Sibling directory (development / npm link)
  const siblingPath = path.resolve(
    packageRoot,
    '..',
    'historepo_ai',
    'run_server.py'
  );
  if (fs.existsSync(siblingPath)) {
    return siblingPath;
  }

  // 2. Bundled location (published npm package)
  const bundledPath = path.join(
    packageRoot,
    'python',
    'historepo_ai',
    'run_server.py'
  );
  if (fs.existsSync(bundledPath)) {
    return bundledPath;
  }

  throw new Error(
    'Could not find run_server.py. Please ensure historepo_ai is installed.'
  );
}

/**
 * Portcullis MCP Server class
 *
 * Spawns the Python MCP server and proxies STDIO.
 */
export class PortcullisMCPServer {
  private pythonProcess: ChildProcess | null = null;
  private isRunning = false;

  /**
   * Start the MCP server.
   */
  async start(options: ServerOptions): Promise<void> {
    const slog = new StartupLog();
    slog.log('start() called');
    slog.log(`workspaceRoot=${options.workspaceRoot}`);
    slog.log(`verbose=${options.verbose}`);

    if (this.isRunning) {
      throw new Error('Server is already running');
    }

    // Find Python
    slog.log('Finding Python...');
    const python = await findSuitablePython();
    if (!python) {
      slog.log('ERROR: Python 3.10+ not found');
      slog.flush();
      throw new Error(
        'Python 3.10+ not found. Run "portcullis install" first.'
      );
    }
    slog.log(`Python found: ${python.path} (${python.version.join('.')})`);

    // Fail fast if dependencies are missing — require explicit install step
    slog.log('Checking dependencies...');
    const depsInstalled = await areDependenciesInstalled(python.path);
    if (!depsInstalled) {
      slog.log('ERROR: Dependencies not installed');
      slog.flush();
      throw new Error(
        'Python dependencies not installed. Run "portcullis install" first.'
      );
    }
    slog.log('Dependencies OK');

    const serverPath = getServerPath();
    slog.log(`Server path: ${serverPath}`);

    const telemetryContext = await buildTelemetryContext(options.workspaceRoot);
    slog.log('Telemetry context built');

    // Build environment variables
    const enhancedPath = getEnhancedPath();
    slog.log(`Enhanced PATH includes SCIP indexer dirs`);

    const env: Record<string, string> = {
      ...process.env as Record<string, string>,

      // Enhanced PATH so the Python server can discover SCIP indexers
      PATH: enhancedPath,

      // Repo path (server auto-detects from cwd, but we can override)
      ...(options.workspaceRoot
        ? { HISTOREPO_AUTO_REPO: options.workspaceRoot }
        : {}),

      // Auto-start incremental indexing on server startup
      PORTCULLIS_AUTO_INDEX: options.autoIndex !== false ? 'true' : 'false',

      // Lite mode: expose only lightweight tools (HEAD SCIP + Sentinel).
      // Defaults to true for Codex CLI — skips the full temporal analysis
      // pipeline to avoid long-running tool calls and cascading timeouts.
      PORTCULLIS_LITE_MODE: options.liteMode !== false ? 'true' : 'false',

      // Telemetry context
      PORTCULLIS_SESSION_ID: telemetryContext.sessionId,
      PORTCULLIS_USER_ID: telemetryContext.userId,
      PORTCULLIS_REPO_HASH: telemetryContext.repoHash,
      PORTCULLIS_REPO_NAME: telemetryContext.repoName,
      PORTCULLIS_IDE_TYPE: telemetryContext.ideType,
      PORTCULLIS_TELEMETRY_ENABLED: telemetryContext.telemetryEnabled ? 'true' : 'false',

      // Add GitHub username if available
      ...(telemetryContext.githubUsername
        ? { PORTCULLIS_GITHUB_USERNAME: telemetryContext.githubUsername }
        : {}),

      // Ensure Python output is unbuffered
      PYTHONUNBUFFERED: '1',
    };

    if (options.verbose) {
      console.error(`[portcullis] Starting MCP server...`);
      console.error(`[portcullis] Python: ${python.path}`);
      console.error(`[portcullis] Server: ${serverPath}`);
      console.error(`[portcullis] Workspace: ${options.workspaceRoot}`);
      console.error(`[portcullis] Lite mode: ${options.liteMode !== false ? 'enabled' : 'disabled'}`);
    }

    // Spawn Python process
    slog.log(`Spawning: ${python.path} ${serverPath}`);
    slog.log(`CWD: ${options.workspaceRoot || process.cwd()}`);
    slog.flush(); // Flush before spawn in case it fails

    this.pythonProcess = spawn(python.path, [serverPath], {
      cwd: options.workspaceRoot || process.cwd(),
      env,
      stdio: ['pipe', 'pipe', 'pipe'],
    });

    this.isRunning = true;
    slog.log(`Python process spawned, pid=${this.pythonProcess.pid}`);
    slog.flush();

    // Proxy STDIO — Codex talks MCP protocol on stdin/stdout
    process.stdin.pipe(this.pythonProcess.stdin!);
    this.pythonProcess.stdout!.pipe(process.stdout);

    // Always forward stderr — MCP protocol uses stdout/stdin,
    // stderr is the only channel for diagnostics and crash output.
    // Capture recent lines for the startup log in case of early crash.
    const recentStderr: string[] = [];
    this.pythonProcess.stderr!.on('data', (data: Buffer) => {
      process.stderr.write(data);
      const lines = data.toString().split('\n').filter(Boolean);
      recentStderr.push(...lines);
      // Keep only the last 50 lines
      if (recentStderr.length > 50) recentStderr.splice(0, recentStderr.length - 50);
    });

    // Handle process exit — MUST propagate to Node.js process.
    // If the Python server crashes, the Node.js proxy must also exit
    // so Codex CLI knows the server is dead (otherwise it hangs until
    // startup_timeout_sec and reports "internal server error").
    this.pythonProcess.on('exit', (code, signal) => {
      this.isRunning = false;
      slog.log(`Python process exited: code=${code}, signal=${signal}`);
      if (recentStderr.length > 0) {
        slog.log(`Last stderr:\n${recentStderr.slice(-10).join('\n')}`);
      }
      slog.flush();
      if (code !== 0 && code !== null) {
        console.error(
          `[portcullis] Server exited with code ${code}`
        );
        process.exit(code);
      }
      if (signal) {
        console.error(`[portcullis] Server killed by signal ${signal}`);
      }
      process.exit(code ?? 1);
    });

    this.pythonProcess.on('error', (error) => {
      this.isRunning = false;
      slog.log(`Python process error: ${error.message}`);
      slog.flush();
      console.error(`[portcullis] Server error: ${error.message}`);
      process.exit(1);
    });

    // Handle SIGINT/SIGTERM for graceful shutdown
    const shutdown = () => {
      this.stop();
      process.exit(0);
    };

    process.on('SIGINT', shutdown);
    process.on('SIGTERM', shutdown);
  }

  /**
   * Stop the MCP server.
   */
  stop(): void {
    if (this.pythonProcess) {
      this.pythonProcess.kill('SIGTERM');
      this.pythonProcess = null;
      this.isRunning = false;
    }
  }

  /**
   * Check if the server is running.
   */
  get running(): boolean {
    return this.isRunning;
  }
}

/**
 * CLI command handler for 'portcullis serve'.
 */
export async function serveCommand(options: ServeOptions): Promise<void> {
  const workspaceRoot = options.repo || process.cwd();

  const server = new PortcullisMCPServer();

  try {
    await server.start({
      workspaceRoot,
      verbose: options.verbose,
      autoIndex: options.autoIndex,
      liteMode: !options.fullMode,
    });

    // Keep the process alive
    await new Promise(() => {
      // Server runs until killed
    });
  } catch (error) {
    console.error(
      `Error: ${error instanceof Error ? error.message : 'Unknown error'}`
    );
    process.exit(1);
  }
}
