/**
 * Portcullis MCP Server Launcher for Claude Code CLI
 *
 * Manages the lifecycle of the Python MCP server and proxies
 * STDIO between Claude Code CLI and the Python process.
 *
 * Key differences from Codex CLI launcher:
 * - Default mode is LITE_PLUS_MODE (lite + async job support)
 * - Stricter timeout configuration (50s vs 55s)
 * - IDE type is 'claude-code-cli'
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
 * Helps diagnose issues when the server is launched by Claude Code
 * (where stderr is not visible to the user).
 */
class StartupLog {
  private logPath: string;
  private lines: string[] = [];

  constructor() {
    this.logPath = path.join(os.tmpdir(), 'portcullis-claude-startup.log');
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
  /** Run in full mode (disables lite+ mode). Default: false (lite+ mode on). */
  fullMode?: boolean;
  /** Run in lite mode instead of lite+ mode. Default: false (lite+ mode on). */
  liteMode?: boolean;
}

/**
 * Get the path to the run_server.py entry point.
 *
 * Resolution order (sibling first for development, bundled for npm):
 *   1. Sibling directory — when running from the monorepo via npm link,
 *      the real historepo_ai/ sits next to portcullis-claude-code/.  Using it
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
    slog.log(`liteMode=${options.liteMode}`);
    slog.log(`litePlusMode=${options.litePlusMode}`);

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
        'Python 3.10+ not found. Run "portcullis-claude install" first.'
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
        'Python dependencies not installed. Run "portcullis-claude install" first.'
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

    // Determine mode: lite+, lite, or full
    const useLitePlusMode = options.litePlusMode !== false && !options.liteMode;
    const useLiteMode = options.liteMode === true;
    const modeDescription = useLitePlusMode ? 'lite+' : useLiteMode ? 'lite' : 'full';
    slog.log(`Mode: ${modeDescription}`);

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

      // Lite+ mode: lite mode + async job support for long-running analysis.
      // This is the default for Claude Code CLI — it provides the best balance
      // of responsiveness (no blocking temporal analysis) while still allowing
      // full analysis via background jobs that Claude can poll.
      PORTCULLIS_LITE_PLUS_MODE: useLitePlusMode ? 'true' : 'false',

      // Lite mode: legacy mode for backward compatibility.
      // Only used if --lite-mode flag is explicitly passed.
      PORTCULLIS_LITE_MODE: useLiteMode ? 'true' : 'false',

      // Stricter timeout for Claude Code CLI (50s vs 55s for Codex).
      // Claude Code has tighter constraints on tool execution time.
      PORTCULLIS_MAX_TOOL_TIMEOUT: '50',

      // Telemetry context
      PORTCULLIS_SESSION_ID: telemetryContext.sessionId,
      PORTCULLIS_USER_ID: telemetryContext.userId,
      PORTCULLIS_REPO_HASH: telemetryContext.repoHash,
      PORTCULLIS_REPO_NAME: telemetryContext.repoName,
      PORTCULLIS_IDE_TYPE: 'claude-code-cli',
      PORTCULLIS_TELEMETRY_ENABLED: telemetryContext.telemetryEnabled ? 'true' : 'false',

      // Add GitHub username if available
      ...(telemetryContext.githubUsername
        ? { PORTCULLIS_GITHUB_USERNAME: telemetryContext.githubUsername }
        : {}),

      // Ensure Python output is unbuffered
      PYTHONUNBUFFERED: '1',
    };

    if (options.verbose) {
      console.error(`[portcullis-claude] Starting MCP server...`);
      console.error(`[portcullis-claude] Python: ${python.path}`);
      console.error(`[portcullis-claude] Server: ${serverPath}`);
      console.error(`[portcullis-claude] Workspace: ${options.workspaceRoot}`);
      console.error(`[portcullis-claude] Mode: ${modeDescription}`);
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

    // Proxy STDIO — Claude Code talks MCP protocol on stdin/stdout
    process.stdin.pipe(this.pythonProcess.stdin!);
    this.pythonProcess.stdout!.pipe(process.stdout);

    // Forward stderr (for debugging/logging)
    this.pythonProcess.stderr!.on('data', (data: Buffer) => {
      if (options.verbose) {
        process.stderr.write(data);
      }
    });

    // Handle process exit
    this.pythonProcess.on('exit', (code, signal) => {
      this.isRunning = false;
      slog.log(`Python process exited: code=${code}, signal=${signal}`);
      slog.flush();
      if (options.verbose) {
        console.error(
          `[portcullis-claude] Server exited with code ${code}, signal ${signal}`
        );
      }
    });

    this.pythonProcess.on('error', (error) => {
      this.isRunning = false;
      slog.log(`Python process error: ${error.message}`);
      slog.flush();
      console.error(`[portcullis-claude] Server error: ${error.message}`);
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
 * CLI command handler for 'portcullis-claude serve'.
 */
export async function serveCommand(options: ServeOptions): Promise<void> {
  const workspaceRoot = options.repo || process.cwd();

  const server = new PortcullisMCPServer();

  try {
    await server.start({
      workspaceRoot,
      verbose: options.verbose,
      autoIndex: options.autoIndex,
      liteMode: options.liteMode,
      litePlusMode: !options.fullMode && !options.liteMode,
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
