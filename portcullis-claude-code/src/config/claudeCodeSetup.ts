/**
 * Claude Code CLI configuration setup
 *
 * Manages configuration to register Portcullis as an MCP server:
 * - Project-level: .mcp.json (default)
 * - User-level: ~/.claude.json (with --global flag)
 */

import * as fs from 'fs';
import * as path from 'path';
import * as os from 'os';
import { execFileSync, spawnSync } from 'child_process';
import { fileURLToPath } from 'url';
import { ensureScipIndexers, getEnhancedPath } from '../python/scipInstaller.js';
import { findSuitablePython } from '../python/detector.js';

interface SetupOptions {
  force?: boolean;
  global?: boolean;
  skipAgent?: boolean;
  verbose?: boolean;
}

/**
 * Get the path to Claude Code user config (~/.claude.json).
 */
export function getClaudeUserConfigPath(): string {
  return path.join(os.homedir(), '.claude.json');
}

/**
 * Get the path to project-level MCP config (.mcp.json).
 */
export function getProjectMcpConfigPath(): string {
  return path.join(process.cwd(), '.mcp.json');
}

/**
 * Check whether the `portcullis-claude` binary is reachable in PATH.
 * When the package is installed globally (npm install -g) or linked
 * (npm link), the binary is available directly.
 */
function isPortcullisBinaryInPath(): boolean {
  try {
    const cmd = process.platform === 'win32' ? 'where' : 'which';
    execFileSync(cmd, ['portcullis-claude'], { stdio: 'pipe', timeout: 5000 });
    return true;
  } catch {
    return false;
  }
}

/**
 * Generate the Portcullis MCP server configuration for .mcp.json or ~/.claude.json.
 *
 * Uses the `portcullis-claude` binary directly when available (npm link or
 * global install).  Falls back to `npx -y @portcullis-ai/claude-code-cli` for
 * on-demand resolution from the npm registry.
 */
function generatePortcullisConfig(): Record<string, unknown> {
  const useBinary = isPortcullisBinaryInPath();

  return {
    command: useBinary ? 'portcullis-claude' : 'npx',
    args: useBinary ? ['serve'] : ['-y', '@portcullis-ai/claude-code-cli', 'serve'],
    env: {
      PORTCULLIS_LITE_PLUS_MODE: 'true',
      PORTCULLIS_AUTO_INDEX: 'true',
    },
  };
}

/**
 * Check if Portcullis is already configured in Claude Code.
 */
export async function isClaudeCodeConfigured(options?: { global?: boolean }): Promise<boolean> {
  const configPath = options?.global
    ? getClaudeUserConfigPath()
    : getProjectMcpConfigPath();

  if (!fs.existsSync(configPath)) {
    return false;
  }

  try {
    const content = fs.readFileSync(configPath, 'utf-8');
    const config = JSON.parse(content);
    return !!(config.mcpServers?.['portcullis-ai']);
  } catch {
    return false;
  }
}

/**
 * Setup Claude Code configuration to include Portcullis MCP server.
 */
export async function setupClaudeCodeConfig(
  options: SetupOptions = {}
): Promise<void> {
  const configPath = options.global
    ? getClaudeUserConfigPath()
    : getProjectMcpConfigPath();

  // Check if already configured
  const alreadyConfigured = await isClaudeCodeConfigured({ global: options.global });

  if (alreadyConfigured && !options.force) {
    throw new Error(
      'Portcullis is already configured in Claude Code. Use --force to overwrite.'
    );
  }

  // Read existing config or start fresh
  let config: Record<string, unknown> = {};
  if (fs.existsSync(configPath)) {
    try {
      const content = fs.readFileSync(configPath, 'utf-8');
      config = JSON.parse(content);
    } catch {
      // If parsing fails, start fresh
      config = {};
    }
  }

  // Ensure mcpServers object exists
  if (!config.mcpServers || typeof config.mcpServers !== 'object') {
    config.mcpServers = {};
  }

  // Add/update Portcullis configuration
  (config.mcpServers as Record<string, unknown>)['portcullis-ai'] = generatePortcullisConfig();

  // Write config
  fs.writeFileSync(configPath, JSON.stringify(config, null, 2) + '\n', 'utf-8');

  if (options.verbose) {
    console.log(`Updated config at: ${configPath}`);
  }
}

/**
 * Get the path to index_head.py.
 * Uses the same sibling-first resolution as launcher.ts getServerPath().
 */
function getIndexHeadPath(): string | null {
  const __dirname = path.dirname(fileURLToPath(import.meta.url));
  const packageRoot = path.resolve(__dirname, '..', '..');

  // 1. Sibling directory (development / npm link)
  const siblingPath = path.resolve(packageRoot, '..', 'historepo_ai', 'index_head.py');
  if (fs.existsSync(siblingPath)) return siblingPath;

  // 2. Bundled location (published npm package)
  const bundledPath = path.join(packageRoot, 'python', 'historepo_ai', 'index_head.py');
  if (fs.existsSync(bundledPath)) return bundledPath;

  return null;
}

/**
 * Pre-index the HEAD commit so semantic tools work immediately.
 *
 * Runs index_head.py which indexes the current HEAD and persists
 * the result to ~/.historepo/scip_indices/<repo_id>/commits/<hash>.scip.gz
 *
 * This is non-blocking for setup — if indexing fails, setup still succeeds.
 */
async function indexHeadCommit(options: { verbose?: boolean }): Promise<void> {
  const indexHeadPath = getIndexHeadPath();
  if (!indexHeadPath) {
    console.log('   Warning: index_head.py not found — skipping HEAD pre-indexing');
    return;
  }

  const python = await findSuitablePython();
  if (!python) {
    console.log('   Warning: Python not found — skipping HEAD pre-indexing');
    return;
  }

  const repoPath = process.cwd();
  const gitDir = path.join(repoPath, '.git');
  if (!fs.existsSync(gitDir)) {
    console.log('   Warning: No git repository in current directory — skipping HEAD pre-indexing');
    return;
  }

  console.log(`   Indexing HEAD commit at ${repoPath}...`);

  const enhancedPath = getEnhancedPath();
  const env: Record<string, string> = {
    ...(process.env as Record<string, string>),
    PATH: enhancedPath,
    HISTOREPO_AUTO_REPO: repoPath,
    PYTHONUNBUFFERED: '1',
  };

  try {
    const result = spawnSync(python.path, [indexHeadPath], {
      cwd: repoPath,
      env,
      stdio: ['ignore', 'pipe', 'pipe'],
      timeout: 300_000, // 5 minute timeout
    });

    if (result.error) {
      console.log(`   Warning: HEAD indexing failed: ${result.error.message}`);
      return;
    }

    // Parse JSON output from stdout
    const stdout = result.stdout?.toString().trim();
    if (stdout) {
      try {
        const summary = JSON.parse(stdout);
        const langsList = summary.languages?.length
          ? ` [${summary.languages.join(', ')}]`
          : '';
        if (summary.status === 'already_indexed') {
          console.log(
            `   Done: HEAD already indexed${langsList} (${summary.documents} docs, ${summary.symbols} symbols)`
          );
        } else if (summary.status === 'indexed') {
          console.log(
            `   Done: HEAD indexed in ${summary.duration_s}s${langsList} (${summary.documents} docs, ${summary.symbols} symbols)`
          );
        }
      } catch {
        if (options.verbose) {
          console.log(`   stdout: ${stdout}`);
        }
      }
    }

    if (result.status !== 0) {
      const stderr = result.stderr?.toString().trim();
      if (options.verbose && stderr) {
        // Show last few lines of stderr for debugging
        const lines = stderr.split('\n');
        const tail = lines.slice(-5).join('\n');
        console.log(`   stderr (last 5 lines):\n${tail}`);
      }
      if (result.status === 2) {
        console.log('   Warning: HEAD indexed but persistence failed (will re-index on first use)');
      } else {
        console.log('   Warning: HEAD indexing failed (semantic tools will index on first use)');
      }
    }
  } catch (e) {
    console.log(`   Warning: HEAD indexing error: ${e instanceof Error ? e.message : 'Unknown'}`);
  }
}

/**
 * CLI command handler for 'portcullis-claude setup'.
 */
export async function setupCommand(options: SetupOptions): Promise<void> {
  console.log('Portcullis Claude Code CLI Setup\n');

  const configPath = options.global
    ? getClaudeUserConfigPath()
    : getProjectMcpConfigPath();
  const configType = options.global ? 'user (~/.claude.json)' : 'project (.mcp.json)';

  // Check if already configured
  const alreadyConfigured = await isClaudeCodeConfigured({ global: options.global });

  if (alreadyConfigured && !options.force) {
    console.log(`Done: Portcullis is already configured in Claude Code.`);
    console.log(`  Config: ${configPath}`);
    console.log('\n  Use --force to overwrite the existing configuration.');

    // Even if config exists, pre-index HEAD for the current repo —
    // config is global but indexing is per-repo.
    console.log('\nPre-indexing HEAD commit for semantic tools...');
    await indexHeadCommit({ verbose: options.verbose });
    return;
  }

  console.log(`Configuring Claude Code CLI (${configType})...`);

  try {
    await setupClaudeCodeConfig(options);

    const useBinary = isPortcullisBinaryInPath();
    console.log(`   Done: Added portcullis-ai MCP server to ${options.global ? '~/.claude.json' : '.mcp.json'}`);
    console.log(`   Done: Launch strategy: ${useBinary ? 'portcullis-claude serve (binary)' : 'npx @portcullis-ai/claude-code-cli serve (registry)'}`);
    console.log(`   Done: Config path: ${configPath}`);

    if (options.skipAgent) {
      console.log('   Note: Skipping CLAUDE.md agent setup (per --skip-agent).');
    } else {
      const { setupClaudeAgent, setupProjectAgent } = await import('./agentSetup.js');

      // Global agent: ~/.claude/CLAUDE.md (or project-level)
      const agentResult = setupClaudeAgent(options);
      if (agentResult.installed) {
        console.log(`   Done: Installed Portcullis agent at ${agentResult.path}`);
      } else {
        console.log(`   Done: Portcullis agent already present at ${agentResult.path}`);
      }

      // Project-root agent: <project-root>/CLAUDE.md
      const projectResult = setupProjectAgent(options);
      if (projectResult.path === null) {
        console.log('   Note: No git repository found — skipping project-root CLAUDE.md');
      } else if (projectResult.installed) {
        console.log(`   Done: Installed Portcullis agent at ${projectResult.path}`);
      } else {
        console.log(`   Done: Portcullis agent already present at ${projectResult.path}`);
      }
    }

    // SCIP indexer installation (required for symbol resolution)
    console.log('\nEnsuring SCIP indexers are available...');
    const scipStatus = ensureScipIndexers({ verbose: options.verbose });
    if (scipStatus.scipPython.available) {
      console.log('   Done: scip-python available');
    } else {
      console.log('   Warning: scip-python not available — Python symbol resolution will use Tree-sitter fallback');
      if (scipStatus.scipPython.error) {
        console.log(`     ${scipStatus.scipPython.error}`);
      }
    }
    if (scipStatus.scipTypeScript.available) {
      console.log('   Done: scip-typescript available');
    } else {
      console.log('   Warning: scip-typescript not available — TypeScript symbol resolution will use Tree-sitter fallback');
      if (scipStatus.scipTypeScript.error) {
        console.log(`     ${scipStatus.scipTypeScript.error}`);
      }
    }

    // Pre-index HEAD commit for immediate semantic tool availability
    console.log('\nPre-indexing HEAD commit for semantic tools...');
    await indexHeadCommit({ verbose: options.verbose });

    console.log('\nSetup complete!');
    console.log('\n   Claude Code will automatically use Portcullis for code safety analysis.');
    console.log('   The following MCP tools are available in Lite+ mode:');
    console.log('   - historepo_quick_safety_check');
    console.log('   - historepo_why_does_this_exist');
    console.log('   - analyze_patch_risk');
    console.log('   - historepo_start_full_analysis (async)');
    console.log('   - historepo_check_job_status (async polling)');
    console.log('   - ... and more (run "portcullis-claude doctor" to see all)');
  } catch (error) {
    console.error(
      `\nError: ${error instanceof Error ? error.message : 'Unknown error'}`
    );
    process.exit(1);
  }
}
