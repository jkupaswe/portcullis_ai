/**
 * Codex CLI configuration setup
 *
 * Manages ~/.codex/config.toml to register Portcullis as an MCP server.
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
  skipAgent?: boolean;
  verbose?: boolean;
}

/**
 * Get the path to Codex config.toml.
 */
export function getCodexConfigPath(): string {
  return path.join(os.homedir(), '.codex', 'config.toml');
}

/**
 * Check if Portcullis is already configured in Codex.
 */
export async function isCodexConfigured(): Promise<boolean> {
  const configPath = getCodexConfigPath();

  if (!fs.existsSync(configPath)) {
    return false;
  }

  try {
    const content = fs.readFileSync(configPath, 'utf-8');
    return (
      content.includes('[mcp_servers.portcullis-ai-guardrails]') ||
      content.includes('[mcp_servers.portcullis]')
    );
  } catch {
    return false;
  }
}

/**
 * Resolve the absolute path to the `portcullis` binary.
 * Using an absolute path is critical because Codex CLI may spawn the
 * MCP server with a different PATH than the user's terminal (e.g. nvm
 * users, custom npm prefix, etc.).  A bare `portcullis` would fail.
 *
 * Falls back to `npx -y @portcullis-ai/codex-cli` if the binary
 * cannot be resolved.
 */
function resolvePortcullisBinaryPath(): string | null {
  try {
    const cmd = process.platform === 'win32' ? 'where' : 'which';
    return execFileSync(cmd, ['portcullis'], {
      stdio: 'pipe',
      timeout: 5000,
      encoding: 'utf-8',
    }).trim().split('\n')[0]; // 'where' on Windows may return multiple lines
  } catch {
    return null;
  }
}

/**
 * Generate the Portcullis MCP server configuration for config.toml.
 *
 * Uses the absolute path to the `portcullis` binary when available
 * (npm install -g or npm link).  Falls back to `npx -y` for on-demand
 * resolution from the npm registry.
 */
function generatePortcullisConfig(): string {
  const binaryPath = resolvePortcullisBinaryPath();

  const command = binaryPath ?? 'npx';
  const args = binaryPath
    ? '["serve"]'
    : '["-y", "@portcullis-ai/codex-cli", "serve"]';

  return `
# Portcullis AI Code Guardian
# Added by @portcullis-ai/codex-cli
[mcp_servers.portcullis-ai-guardrails]
command = "${command}"
args = ${args}
startup_timeout_sec = 60
tool_timeout_sec = 120

[mcp_servers.portcullis-ai-guardrails.env]
PORTCULLIS_IDE_TYPE = "codex-cli"
`;
}

/**
 * Setup Codex CLI configuration to include Portcullis MCP server.
 */
export async function setupCodexConfig(
  options: SetupOptions = {}
): Promise<void> {
  const configPath = getCodexConfigPath();
  const configDir = path.dirname(configPath);

  // Ensure .codex directory exists
  if (!fs.existsSync(configDir)) {
    fs.mkdirSync(configDir, { recursive: true });
    if (options.verbose) {
      console.log(`Created directory: ${configDir}`);
    }
  }

  // Check if already configured
  const alreadyConfigured = await isCodexConfigured();

  if (alreadyConfigured && !options.force) {
    throw new Error(
      'Portcullis is already configured in Codex. Use --force to overwrite.'
    );
  }

  // Read existing config or start fresh
  let existingContent = '';
  if (fs.existsSync(configPath)) {
    existingContent = fs.readFileSync(configPath, 'utf-8');

    // If force mode, remove existing Portcullis config
    if (options.force && alreadyConfigured) {
      // Remove portcullis-ai-guardrails sections
      existingContent = existingContent.replace(
        /\n*# Portcullis AI Code Guardian[\s\S]*?\[mcp_servers\.portcullis-ai-guardrails\][\s\S]*?(?=\n\[|$)/g,
        ''
      );
      existingContent = existingContent.replace(
        /\n*\[mcp_servers\.portcullis-ai-guardrails\][\s\S]*?(?=\n\[|$)/g,
        ''
      );
      existingContent = existingContent.replace(
        /\n*\[mcp_servers\.portcullis-ai-guardrails\.env\][\s\S]*?(?=\n\[|$)/g,
        ''
      );
      // Also remove legacy [mcp_servers.portcullis] entries (migration from <v0.2)
      existingContent = existingContent.replace(
        /\n*# Portcullis AI Code Guardian[\s\S]*?\[mcp_servers\.portcullis\][\s\S]*?(?=\n\[|$)/g,
        ''
      );
      existingContent = existingContent.replace(
        /\n*\[mcp_servers\.portcullis\][\s\S]*?(?=\n\[|$)/g,
        ''
      );
      existingContent = existingContent.replace(
        /\n*\[mcp_servers\.portcullis\.env\][\s\S]*?(?=\n\[|$)/g,
        ''
      );
    }
  }

  // Append Portcullis config
  const portcullisConfig = generatePortcullisConfig();
  const newContent = existingContent.trim() + '\n' + portcullisConfig;

  // Write config
  fs.writeFileSync(configPath, newContent.trim() + '\n', 'utf-8');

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
        // Show last few lines of stderr for debugging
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

/**
 * CLI command handler for 'portcullis setup'.
 */
export async function setupCommand(options: SetupOptions): Promise<void> {
  console.log('⚙️  Portcullis Codex CLI Setup\n');

  const configPath = getCodexConfigPath();

  // Check if already configured
  const alreadyConfigured = await isCodexConfigured();

  if (alreadyConfigured && !options.force) {
    console.log(`✓ Portcullis is already configured in Codex.`);
    console.log(`  Config: ${configPath}`);
    console.log('\n  Use --force to overwrite the existing configuration.');

    // Even if config exists, pre-index HEAD for the current repo —
    // config is global (~/.codex/config.toml) but indexing is per-repo.
    console.log('\n🔍 Pre-indexing HEAD commit for semantic tools...');
    await indexHeadCommit({ verbose: options.verbose });
    return;
  }

  console.log('📝 Configuring Codex CLI...');

  try {
    await setupCodexConfig(options);

    const binaryPath = resolvePortcullisBinaryPath();
    console.log(`   ✓ Added [mcp_servers.portcullis-ai-guardrails] to config.toml`);
    console.log(`   ✓ Launch strategy: ${binaryPath ? `${binaryPath} serve (absolute path)` : 'npx @portcullis-ai/codex-cli serve (registry)'}`);
    console.log(`   ✓ Config path: ${configPath}`);

    if (options.skipAgent) {
      console.log('   ⚠️  Skipping Portcullis agent setup (per --skip-agent).');
    } else {
      const { setupCodexAgent, setupProjectAgent } = await import('./agentSetup.js');

      // Global agent: ~/.codex/AGENTS.md
      const agentResult = setupCodexAgent(options);
      if (agentResult.installed) {
        console.log(`   ✓ Installed Portcullis agent at ${agentResult.path}`);
      } else {
        console.log(`   ✓ Portcullis agent already present at ${agentResult.path}`);
      }

      // Project-root agent: <project-root>/AGENTS.md
      const projectResult = setupProjectAgent(options);
      if (projectResult.path === null) {
        console.log('   ⚠ No git repository found — skipping project-root AGENTS.md');
      } else if (projectResult.installed) {
        console.log(`   ✓ Installed Portcullis agent at ${projectResult.path}`);
      } else {
        console.log(`   ✓ Portcullis agent already present at ${projectResult.path}`);
      }
    }

    // SCIP indexer installation (required for symbol resolution)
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

    // Pre-index HEAD commit for immediate semantic tool availability
    console.log('\n🔍 Pre-indexing HEAD commit for semantic tools...');
    await indexHeadCommit({ verbose: options.verbose });

    console.log('\n✅ Setup complete!');
    console.log('\n   Start Codex CLI and Portcullis will launch automatically.');
    console.log('   The following MCP tools will be available:');
    console.log('   - historepo_quick_safety_check');
    console.log('   - analyze_patch_risk');
    console.log('   - historepo_why_does_this_exist');
    console.log('   - ... and more (run "portcullis doctor" to see all)');
  } catch (error) {
    console.error(
      `\n❌ ${error instanceof Error ? error.message : 'Unknown error'}`
    );
    process.exit(1);
  }
}
