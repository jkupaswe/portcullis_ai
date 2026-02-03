/**
 * Portcullis MCP Server Launcher for Claude Code
 *
 * Manages the lifecycle of the Python MCP server and proxies STDIO
 * between Claude Code and the Python process.
 *
 * Hybrid Mode: Exposes ALL tools (not just lite mode) with intelligent
 * timeout handling for long-running operations.
 */

import { spawn, ChildProcess } from 'child_process';
import * as fs from 'fs';
import * as path from 'path';
import { fileURLToPath } from 'url';
import { findSuitablePython, getEnhancedPath } from '../python/detector.js';
import { areDependenciesInstalled, installDependencies } from '../python/installer.js';
import { buildTelemetryContext } from '../telemetry/context.js';
import { ServerOptions } from '../types/index.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// ============================================================================
// Startup Logging
// ============================================================================

/**
 * Writes diagnostic logs to help debug startup issues
 * Claude Code launches the server via MCP, so stderr may not be visible
 */
class StartupLog {
  private logPath: string;
  private enabled: boolean;

  constructor() {
    this.logPath = '/tmp/portcullis-claude-code-startup.log';
    this.enabled = process.env.PORTCULLIS_DEBUG === 'true';
  }

  log(message: string): void {
    if (!this.enabled) return;

    const timestamp = new Date().toISOString();
    const line = `[${timestamp}] ${message}\n`;

    try {
      fs.appendFileSync(this.logPath, line);
    } catch {
      // Ignore logging errors
    }
  }

  clear(): void {
    if (!this.enabled) return;

    try {
      fs.writeFileSync(this.logPath, '');
    } catch {
      // Ignore
    }
  }
}

const startupLog = new StartupLog();

// ============================================================================
// Server Path Resolution
// ============================================================================

/**
 * Get the path to the Python MCP server entry point
 *
 * Resolution order (sibling first for development):
 * 1. Sibling directory: ../historepo_ai/run_server.py (development via npm link)
 * 2. Bundled location: python/historepo_ai/run_server.py (published npm package)
 */
export function getServerPath(): string | null {
  const packageRoot = path.resolve(__dirname, '..', '..');

  // 1. Sibling directory (development)
  const siblingPath = path.resolve(packageRoot, '..', 'historepo_ai', 'run_server.py');
  if (fs.existsSync(siblingPath)) {
    startupLog.log(`Found server at sibling path: ${siblingPath}`);
    return siblingPath;
  }

  // 2. Bundled location (published package)
  const bundledPath = path.join(packageRoot, 'python', 'historepo_ai', 'run_server.py');
  if (fs.existsSync(bundledPath)) {
    startupLog.log(`Found server at bundled path: ${bundledPath}`);
    return bundledPath;
  }

  startupLog.log('Server not found at any expected location');
  return null;
}

// ============================================================================
// MCP Server Class
// ============================================================================

export class PortcullisMCPServer {
  private process: ChildProcess | null = null;
  private shuttingDown = false;

  /**
   * Start the Python MCP server
   */
  async start(options: ServerOptions): Promise<void> {
    startupLog.clear();
    startupLog.log('Starting Portcullis MCP Server for Claude Code');
    startupLog.log(`Options: ${JSON.stringify(options)}`);

    // Find Python
    const python = await findSuitablePython();
    if (!python) {
      const error = 'Python 3.10+ not found. Run: portcullis-claude install';
      startupLog.log(`ERROR: ${error}`);
      throw new Error(error);
    }

    startupLog.log(`Python found: ${python.path} (v${python.version.join('.')})`);

    // Check dependencies
    const depsInstalled = await areDependenciesInstalled(python.path);
    if (!depsInstalled) {
      startupLog.log('Dependencies not installed, installing...');
      console.error('[Portcullis] Installing Python dependencies...');
      try {
        await installDependencies(python.path);
        startupLog.log('Dependencies installed successfully');
      } catch (error) {
        const msg = `Failed to install dependencies: ${error}`;
        startupLog.log(`ERROR: ${msg}`);
        throw new Error(msg);
      }
    }

    // Find server script
    const serverPath = getServerPath();
    if (!serverPath) {
      const error = 'MCP server script not found (run_server.py)';
      startupLog.log(`ERROR: ${error}`);
      throw new Error(error);
    }

    // Build environment variables
    const telemetryContext = await buildTelemetryContext(options.workspaceRoot);
    const enhancedPath = getEnhancedPath();

    const env: Record<string, string> = {
      ...(process.env as Record<string, string>),
      PATH: enhancedPath,
      PYTHONUNBUFFERED: '1',
      // Repository configuration
      HISTOREPO_AUTO_REPO: options.workspaceRoot,
      // Auto-indexing (default: enabled)
      PORTCULLIS_AUTO_INDEX: options.autoIndex !== false ? 'true' : 'false',
      // Hybrid Mode: NOT lite mode (expose all tools)
      // Only set PORTCULLIS_LITE_MODE if explicitly requested
      ...(options.liteMode ? { PORTCULLIS_LITE_MODE: 'true' } : {}),
      // IDE type
      PORTCULLIS_IDE_TYPE: 'claude-code',
      // Telemetry context
      PORTCULLIS_SESSION_ID: telemetryContext.sessionId,
      PORTCULLIS_USER_ID: telemetryContext.userId,
      PORTCULLIS_REPO_HASH: telemetryContext.repoHash,
      PORTCULLIS_REPO_NAME: telemetryContext.repoName,
      PORTCULLIS_EXTENSION_VERSION: telemetryContext.extensionVersion,
      PORTCULLIS_TELEMETRY_ENABLED: telemetryContext.telemetryEnabled ? 'true' : 'false',
      ...(telemetryContext.githubUsername
        ? { PORTCULLIS_GITHUB_USERNAME: telemetryContext.githubUsername }
        : {}),
    };

    startupLog.log(`Launching: ${python.path} ${serverPath}`);
    startupLog.log(`CWD: ${options.workspaceRoot}`);
    startupLog.log(`Lite mode: ${options.liteMode ? 'yes' : 'no (Hybrid Mode)'}`);

    // Spawn Python process
    this.process = spawn(python.path, [serverPath], {
      cwd: options.workspaceRoot,
      env,
      stdio: ['pipe', 'pipe', 'pipe'],
    });

    // Setup STDIO proxy
    this.setupStdioProxy(options.verbose);

    // Handle process events
    this.process.on('error', (error) => {
      startupLog.log(`Process error: ${error.message}`);
      if (!this.shuttingDown) {
        console.error(`[Portcullis] Server error: ${error.message}`);
      }
    });

    this.process.on('exit', (code, signal) => {
      startupLog.log(`Process exited: code=${code}, signal=${signal}`);
      if (!this.shuttingDown && code !== 0) {
        console.error(`[Portcullis] Server exited with code ${code}`);
      }
      this.process = null;
    });

    // Setup signal handlers for graceful shutdown
    this.setupSignalHandlers();

    startupLog.log('Server started successfully');
  }

  /**
   * Setup STDIO proxy between Node and Python
   */
  private setupStdioProxy(verbose?: boolean): void {
    if (!this.process) return;

    // Proxy stdin from Node to Python
    process.stdin.pipe(this.process.stdin!);

    // Proxy stdout from Python to Node (MCP messages)
    this.process.stdout!.pipe(process.stdout);

    // Handle stderr (diagnostics and errors)
    this.process.stderr!.on('data', (data: Buffer) => {
      const text = data.toString();

      // Always log to startup log
      startupLog.log(`stderr: ${text.trim()}`);

      // Show to user if verbose or if it looks like an error
      if (verbose || text.includes('Error') || text.includes('ERROR') || text.includes('Traceback')) {
        process.stderr.write(data);
      }
    });
  }

  /**
   * Setup signal handlers for graceful shutdown
   */
  private setupSignalHandlers(): void {
    const shutdown = (signal: string) => {
      startupLog.log(`Received ${signal}, shutting down...`);
      this.stop();
      process.exit(0);
    };

    process.on('SIGINT', () => shutdown('SIGINT'));
    process.on('SIGTERM', () => shutdown('SIGTERM'));

    // Handle stdin close (Claude Code disconnected)
    process.stdin.on('end', () => {
      startupLog.log('stdin closed, shutting down...');
      this.stop();
      process.exit(0);
    });
  }

  /**
   * Stop the Python server
   */
  stop(): void {
    this.shuttingDown = true;

    if (this.process) {
      startupLog.log('Stopping server process...');

      // Try graceful shutdown first
      this.process.kill('SIGTERM');

      // Force kill after timeout
      setTimeout(() => {
        if (this.process) {
          this.process.kill('SIGKILL');
        }
      }, 5000);
    }
  }

  /**
   * Check if server is running
   */
  get running(): boolean {
    return this.process !== null && !this.shuttingDown;
  }
}

// ============================================================================
// CLI Command Handler
// ============================================================================

interface ServeCommandOptions {
  repo?: string;
  autoIndex?: boolean;
  liteMode?: boolean;
  verbose?: boolean;
}

/**
 * CLI command handler for 'portcullis-claude serve'
 */
export async function serveCommand(options: ServeCommandOptions): Promise<void> {
  const workspaceRoot = options.repo || process.cwd();

  // Validate workspace
  if (!fs.existsSync(workspaceRoot)) {
    console.error(`Error: Directory not found: ${workspaceRoot}`);
    process.exit(1);
  }

  // Check for git repository
  const gitDir = path.join(workspaceRoot, '.git');
  if (!fs.existsSync(gitDir)) {
    // Not an error, but warn
    console.error(`[Portcullis] Warning: No git repository found at ${workspaceRoot}`);
    console.error('[Portcullis] Some features may not work without git history.');
  }

  const server = new PortcullisMCPServer();

  try {
    await server.start({
      workspaceRoot,
      verbose: options.verbose,
      autoIndex: options.autoIndex !== false,
      liteMode: options.liteMode || false, // Default: Hybrid Mode (not lite)
    });

    // Keep process alive
    await new Promise(() => {
      // Never resolves - keeps the server running
    });
  } catch (error) {
    console.error(`[Portcullis] Failed to start server: ${error instanceof Error ? error.message : 'Unknown error'}`);
    process.exit(1);
  }
}
