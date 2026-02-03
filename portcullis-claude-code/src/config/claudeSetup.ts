/**
 * Claude Code configuration setup
 *
 * Manages configuration for Claude Code MCP integration:
 * - ~/.claude.json (user-scoped)
 * - .mcp.json (project-scoped)
 * - claude mcp add command generation
 */

import * as fs from 'fs';
import * as path from 'path';
import * as os from 'os';
import { execFileSync, spawnSync } from 'child_process';
import { fileURLToPath } from 'url';
import { findSuitablePython, getEnhancedPath } from '../python/detector.js';
import { ensureScipIndexers } from '../python/installer.js';
import { SetupOptions, ConfigScope, ClaudeCodeMCPConfig } from '../types/index.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// ============================================================================
// Path Resolution
// ============================================================================

/**
 * Get the path to Claude Code user config
 */
export function getClaudeConfigPath(): string {
  return path.join(os.homedir(), '.claude.json');
}

/**
 * Get the path to project MCP config
 */
export function getProjectMcpConfigPath(startDir?: string): string | null {
  const gitRoot = findGitRoot(startDir);
  return gitRoot ? path.join(gitRoot, '.mcp.json') : null;
}

/**
 * Find the git repository root
 */
export function findGitRoot(startDir?: string): string | null {
  let dir = startDir || process.cwd();
  const maxLevels = 20;

  for (let i = 0; i < maxLevels; i++) {
    if (fs.existsSync(path.join(dir, '.git'))) {
      return dir;
    }
    const parent = path.dirname(dir);
    if (parent === dir) break;
    dir = parent;
  }

  return null;
}

// ============================================================================
// Configuration Checking
// ============================================================================

/**
 * Check if Portcullis is configured in Claude Code user config
 */
export function isClaudeConfigured(): boolean {
  const configPath = getClaudeConfigPath();

  if (!fs.existsSync(configPath)) {
    return false;
  }

  try {
    const content = fs.readFileSync(configPath, 'utf-8');
    const config = JSON.parse(content);

    // Check for portcullis in mcpServers
    if (config.mcpServers) {
      return (
        'portcullis' in config.mcpServers ||
        'portcullis-ai' in config.mcpServers ||
        'portcullis-ai-guardrails' in config.mcpServers
      );
    }

    return false;
  } catch {
    return false;
  }
}

/**
 * Check if project .mcp.json has Portcullis configured
 */
export function isProjectMcpConfigured(projectPath?: string): boolean {
  const mcpPath = getProjectMcpConfigPath(projectPath);
  if (!mcpPath || !fs.existsSync(mcpPath)) {
    return false;
  }

  try {
    const content = fs.readFileSync(mcpPath, 'utf-8');
    const config = JSON.parse(content) as ClaudeCodeMCPConfig;

    if (config.mcpServers) {
      return (
        'portcullis' in config.mcpServers ||
        'portcullis-ai' in config.mcpServers ||
        'portcullis-ai-guardrails' in config.mcpServers
      );
    }

    return false;
  } catch {
    return false;
  }
}

// ============================================================================
// Binary Detection
// ============================================================================

/**
 * Check if portcullis-claude binary is in PATH
 */
function isPortcullisBinaryInPath(): boolean {
  try {
    const cmd = process.platform === 'win32' ? 'where' : 'which';
    execFileSync(cmd, ['portcullis-claude'], { stdio: 'pipe', timeout: 5000 });
    return true;
  } catch {
    // Also check for portcullis-cc alias
    try {
      const cmd = process.platform === 'win32' ? 'where' : 'which';
      execFileSync(cmd, ['portcullis-cc'], { stdio: 'pipe', timeout: 5000 });
      return true;
    } catch {
      return false;
    }
  }
}

// ============================================================================
// Configuration Generation
// ============================================================================

/**
 * Generate MCP server configuration for Claude Code
 */
export function generateMcpServerConfig(): {
  command: string;
  args: string[];
  env: Record<string, string>;
} {
  const useBinary = isPortcullisBinaryInPath();

  return {
    command: useBinary ? 'portcullis-claude' : 'npx',
    args: useBinary ? ['serve'] : ['-y', '@portcullis-ai/claude-code-cli', 'serve'],
    env: {
      PORTCULLIS_IDE_TYPE: 'claude-code',
      // Hybrid mode is default for Claude Code (not lite mode)
      // PORTCULLIS_LITE_MODE is NOT set, enabling full tool exposure
    },
  };
}

/**
 * Generate the claude mcp add command
 */
export function generateClaudeMcpAddCommand(scope: ConfigScope = 'local'): string {
  const useBinary = isPortcullisBinaryInPath();

  if (useBinary) {
    return `claude mcp add --transport stdio --scope ${scope} portcullis -- portcullis-claude serve`;
  }

  return `claude mcp add --transport stdio --scope ${scope} portcullis -- npx -y @portcullis-ai/claude-code-cli serve`;
}

// ============================================================================
// Configuration Setup
// ============================================================================

/**
 * Setup Claude Code user configuration (~/.claude.json)
 */
export async function setupClaudeUserConfig(options: SetupOptions = {}): Promise<void> {
  const configPath = getClaudeConfigPath();
  let config: Record<string, unknown> = {};

  // Read existing config
  if (fs.existsSync(configPath)) {
    try {
      config = JSON.parse(fs.readFileSync(configPath, 'utf-8'));
    } catch {
      // Start fresh if invalid JSON
      config = {};
    }

    // Check if already configured
    if (!options.force && isClaudeConfigured()) {
      throw new Error(
        'Portcullis is already configured in Claude Code. Use --force to overwrite.'
      );
    }

    // Remove existing Portcullis entries if force mode
    if (options.force && config.mcpServers) {
      const servers = config.mcpServers as Record<string, unknown>;
      delete servers.portcullis;
      delete servers['portcullis-ai'];
      delete servers['portcullis-ai-guardrails'];
    }
  }

  // Ensure mcpServers exists
  if (!config.mcpServers) {
    config.mcpServers = {};
  }

  // Add Portcullis configuration
  const serverConfig = generateMcpServerConfig();
  (config.mcpServers as Record<string, unknown>).portcullis = serverConfig;

  // Write config
  fs.writeFileSync(configPath, JSON.stringify(config, null, 2) + '\n', 'utf-8');

  if (options.verbose) {
    console.log(`   Updated config at: ${configPath}`);
  }
}

/**
 * Setup project MCP configuration (.mcp.json)
 */
export async function setupProjectMcpConfig(options: SetupOptions = {}): Promise<string | null> {
  const mcpPath = getProjectMcpConfigPath();
  if (!mcpPath) {
    return null;
  }

  let config: ClaudeCodeMCPConfig = { mcpServers: {} };

  // Read existing config
  if (fs.existsSync(mcpPath)) {
    try {
      config = JSON.parse(fs.readFileSync(mcpPath, 'utf-8')) as ClaudeCodeMCPConfig;
    } catch {
      config = { mcpServers: {} };
    }

    // Check if already configured
    if (!options.force && isProjectMcpConfigured()) {
      if (options.verbose) {
        console.log(`   Portcullis already configured in ${mcpPath}`);
      }
      return mcpPath;
    }

    // Remove existing entries if force mode
    if (options.force) {
      delete config.mcpServers.portcullis;
      delete config.mcpServers['portcullis-ai'];
      delete config.mcpServers['portcullis-ai-guardrails'];
    }
  }

  // Add Portcullis configuration
  const serverConfig = generateMcpServerConfig();
  config.mcpServers.portcullis = serverConfig;

  // Write config
  fs.writeFileSync(mcpPath, JSON.stringify(config, null, 2) + '\n', 'utf-8');

  return mcpPath;
}

// ============================================================================
// Pre-indexing
// ============================================================================

/**
 * Get the path to index_head.py
 */
function getIndexHeadPath(): string | null {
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
 * Pre-index HEAD commit for immediate semantic tool availability
 */
async function indexHeadCommit(options: { verbose?: boolean }): Promise<void> {
  const indexHeadPath = getIndexHeadPath();
  if (!indexHeadPath) {
    console.log('   ⚠ index_head.py not found — skipping HEAD pre-indexing');
    return;
  }

  const python = await findSuitablePython();
  if (!python) {
    console.log('   ⚠ Python not found — skipping HEAD pre-indexing');
    return;
  }

  const repoPath = process.cwd();
  const gitDir = path.join(repoPath, '.git');
  if (!fs.existsSync(gitDir)) {
    console.log('   ⚠ No git repository in current directory — skipping HEAD pre-indexing');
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
      console.log(`   ⚠ HEAD indexing failed: ${result.error.message}`);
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
            `   ✓ HEAD already indexed${langsList} (${summary.documents} docs, ${summary.symbols} symbols)`
          );
        } else if (summary.status === 'indexed') {
          console.log(
            `   ✓ HEAD indexed in ${summary.duration_s}s${langsList} (${summary.documents} docs, ${summary.symbols} symbols)`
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
        const lines = stderr.split('\n');
        const tail = lines.slice(-5).join('\n');
        console.log(`   stderr (last 5 lines):\n${tail}`);
      }
      if (result.status === 2) {
        console.log('   ⚠ HEAD indexed but persistence failed (will re-index on first use)');
      } else {
        console.log('   ⚠ HEAD indexing failed (semantic tools will index on first use)');
      }
    }
  } catch (e) {
    console.log(`   ⚠ HEAD indexing error: ${e instanceof Error ? e.message : 'Unknown'}`);
  }
}

// ============================================================================
// Main Setup Command
// ============================================================================

/**
 * CLI command handler for 'portcullis-claude setup'
 */
export async function setupCommand(options: SetupOptions): Promise<void> {
  console.log('⚙️  Portcullis Claude Code CLI Setup\n');

  const scope = options.scope || 'local';

  // Check existing configuration
  const userConfigured = isClaudeConfigured();
  const projectConfigured = isProjectMcpConfigured();

  if ((userConfigured || projectConfigured) && !options.force) {
    console.log('✓ Portcullis is already configured for Claude Code.');
    if (userConfigured) {
      console.log(`  User config: ${getClaudeConfigPath()}`);
    }
    const mcpPath = getProjectMcpConfigPath();
    if (projectConfigured && mcpPath) {
      console.log(`  Project config: ${mcpPath}`);
    }
    console.log('\n  Use --force to overwrite the existing configuration.');

    // Even if config exists, pre-index HEAD for the current repo
    console.log('\n🔍 Pre-indexing HEAD commit for semantic tools...');
    await indexHeadCommit({ verbose: options.verbose });
    return;
  }

  console.log('📝 Configuring Claude Code...');
  console.log(`   Scope: ${scope}`);

  try {
    // Configure based on scope
    if (scope === 'user') {
      await setupClaudeUserConfig(options);
      console.log(`   ✓ Added portcullis to user config: ${getClaudeConfigPath()}`);
    } else if (scope === 'project') {
      const mcpPath = await setupProjectMcpConfig(options);
      if (mcpPath) {
        console.log(`   ✓ Added portcullis to project config: ${mcpPath}`);
        console.log('   ✓ This file can be committed to share with your team');
      } else {
        console.log('   ⚠ No git repository found — using user config instead');
        await setupClaudeUserConfig(options);
        console.log(`   ✓ Added portcullis to user config: ${getClaudeConfigPath()}`);
      }
    } else {
      // Local scope - add to user config under project path
      await setupClaudeUserConfig(options);
      console.log(`   ✓ Added portcullis to local config: ${getClaudeConfigPath()}`);
    }

    const useBinary = isPortcullisBinaryInPath();
    console.log(
      `   ✓ Launch strategy: ${useBinary ? 'portcullis-claude serve (binary)' : 'npx @portcullis-ai/claude-code-cli serve (registry)'}`
    );
    console.log('   ✓ Mode: Hybrid (all tools with intelligent timeout handling)');

    // Install CLAUDE.md agent instructions
    if (!options.skipAgent) {
      const { setupProjectAgent } = await import('./agentSetup.js');

      // Project-root agent: <project-root>/CLAUDE.md
      const projectResult = setupProjectAgent(options);
      if (projectResult.path === null) {
        console.log('   ⚠ No git repository found — skipping CLAUDE.md');
      } else if (projectResult.installed) {
        console.log(`   ✓ Installed Portcullis agent at ${projectResult.path}`);
      } else {
        console.log(`   ✓ Portcullis agent already present at ${projectResult.path}`);
      }
    } else {
      console.log('   ⚠ Skipping agent setup (per --skip-agent)');
    }

    // SCIP indexer installation
    console.log('\n🔬 Ensuring SCIP indexers are available...');
    const scipStatus = ensureScipIndexers({ verbose: options.verbose });
    if (scipStatus.scipPython.available) {
      console.log('   ✓ scip-python available');
    } else {
      console.log('   ⚠ scip-python not available — Python symbol resolution will use Tree-sitter fallback');
      if (scipStatus.scipPython.error) {
        console.log(`     ${scipStatus.scipPython.error}`);
      }
    }
    if (scipStatus.scipTypeScript.available) {
      console.log('   ✓ scip-typescript available');
    } else {
      console.log('   ⚠ scip-typescript not available — TypeScript symbol resolution will use Tree-sitter fallback');
      if (scipStatus.scipTypeScript.error) {
        console.log(`     ${scipStatus.scipTypeScript.error}`);
      }
    }

    // Pre-index HEAD commit
    console.log('\n🔍 Pre-indexing HEAD commit for semantic tools...');
    await indexHeadCommit({ verbose: options.verbose });

    console.log('\n✅ Setup complete!');
    console.log('\n   Claude Code will now use Portcullis for code safety analysis.');
    console.log('   Available tool categories:');
    console.log('   - Immediate: historepo_quick_safety_check, analyze_patch_risk, etc.');
    console.log('   - Async Jobs: historepo_start_full_analysis for deep analysis');
    console.log('   - Temporal: get_symbol_evolution (after full analysis completes)');
    console.log('\n   Run "portcullis-claude doctor" to see all available tools.');

    // Show alternative quick setup method
    console.log('\n💡 Alternative quick setup method:');
    console.log(`   ${generateClaudeMcpAddCommand(scope)}`);
  } catch (error) {
    console.error(
      `\n❌ ${error instanceof Error ? error.message : 'Unknown error'}`
    );
    process.exit(1);
  }
}
