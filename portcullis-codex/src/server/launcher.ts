/**
 * Portcullis MCP Server Launcher
 *
 * Manages the lifecycle of the Python MCP server and proxies
 * STDIO between Codex CLI and the Python process.
 */

import { spawn, ChildProcess } from 'child_process';
import * as path from 'path';
import * as fs from 'fs';
import { fileURLToPath } from 'url';
import { findSuitablePython } from '../python/detector.js';
import {
  areDependenciesInstalled,
  installDependencies,
} from '../python/installer.js';
import { buildTelemetryContext } from '../telemetry/context.js';
import { ServerOptions } from '../types/index.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

interface ServeOptions {
  repo?: string;
  verbose?: boolean;
  autoIndex?: boolean;
}

/**
 * Get the path to the run_server.py entry point.
 */
function getServerPath(): string {
  const packageRoot = path.resolve(__dirname, '..', '..');

  // Check bundled location first
  const bundledPath = path.join(
    packageRoot,
    'python',
    'historepo_ai',
    'run_server.py'
  );
  if (fs.existsSync(bundledPath)) {
    return bundledPath;
  }

  // Fall back to sibling directory (development)
  const siblingPath = path.resolve(
    packageRoot,
    '..',
    'historepo_ai',
    'run_server.py'
  );
  if (fs.existsSync(siblingPath)) {
    return siblingPath;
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
    if (this.isRunning) {
      throw new Error('Server is already running');
    }

    // Find Python
    const python = await findSuitablePython();
    if (!python) {
      throw new Error(
        'Python 3.10+ not found. Run "portcullis install" first.'
      );
    }

    // Auto-install dependencies if missing (first-run experience)
    const depsInstalled = await areDependenciesInstalled(python.path);
    if (!depsInstalled) {
      console.error('[portcullis] Dependencies not installed. Auto-installing...');
      try {
        await installDependencies(python.path);
        console.error('[portcullis] Dependencies installed successfully.');
      } catch (error) {
        console.error(
          `[portcullis] Auto-install failed: ${
            error instanceof Error ? error.message : 'Unknown error'
          }`
        );
        console.error('[portcullis] Run "portcullis install" manually.');
      }
    }

    const serverPath = getServerPath();
    const telemetryContext = await buildTelemetryContext(options.workspaceRoot);

    // Build environment variables
    const env: Record<string, string> = {
      ...process.env as Record<string, string>,

      // Repo path (server auto-detects from cwd, but we can override)
      ...(options.workspaceRoot
        ? { HISTOREPO_AUTO_REPO: options.workspaceRoot }
        : {}),

      // Auto-start incremental indexing on server startup
      PORTCULLIS_AUTO_INDEX: options.autoIndex !== false ? 'true' : 'false',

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
    }

    // Spawn Python process
    this.pythonProcess = spawn(python.path, [serverPath], {
      cwd: options.workspaceRoot || process.cwd(),
      env,
      stdio: ['pipe', 'pipe', 'pipe'],
    });

    this.isRunning = true;

    // Proxy STDIO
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
      if (options.verbose) {
        console.error(
          `[portcullis] Server exited with code ${code}, signal ${signal}`
        );
      }
    });

    this.pythonProcess.on('error', (error) => {
      this.isRunning = false;
      console.error(`[portcullis] Server error: ${error.message}`);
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
