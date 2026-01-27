/**
 * Codex CLI configuration setup
 *
 * Manages ~/.codex/config.toml to register Portcullis as an MCP server.
 */

import * as fs from 'fs';
import * as path from 'path';
import * as os from 'os';
import { execFileSync } from 'child_process';
import { ensureScipIndexers } from '../python/scipInstaller.js';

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
 * Check whether the `portcullis` binary is reachable in PATH.
 * When the package is installed globally (npm install -g) or linked
 * (npm link), the binary is available directly.  npx v7+ does NOT
 * resolve globally-linked scoped packages, so calling the binary
 * directly is more reliable.
 */
function isPortcullisBinaryInPath(): boolean {
  try {
    const cmd = process.platform === 'win32' ? 'where' : 'which';
    execFileSync(cmd, ['portcullis'], { stdio: 'pipe', timeout: 5000 });
    return true;
  } catch {
    return false;
  }
}

/**
 * Generate the Portcullis MCP server configuration for config.toml.
 *
 * Uses the `portcullis` binary directly when available (npm link or
 * global install).  Falls back to `npx -y @portcullis/codex-cli` for
 * on-demand resolution from the npm registry.
 */
function generatePortcullisConfig(): string {
  const useBinary = isPortcullisBinaryInPath();

  const command = useBinary ? 'portcullis' : 'npx';
  const args = useBinary
    ? '["serve"]'
    : '["-y", "@portcullis/codex-cli", "serve"]';

  return `
# Portcullis AI Code Guardian
# Added by @portcullis/codex-cli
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
    return;
  }

  console.log('📝 Configuring Codex CLI...');

  try {
    await setupCodexConfig(options);

    const useBinary = isPortcullisBinaryInPath();
    console.log(`   ✓ Added [mcp_servers.portcullis-ai-guardrails] to config.toml`);
    console.log(`   ✓ Launch strategy: ${useBinary ? 'portcullis serve (binary)' : 'npx @portcullis/codex-cli serve (registry)'}`);
    console.log(`   ✓ Config path: ${configPath}`);

    if (options.skipAgent) {
      console.log('   ⚠️  Skipping Portcullis agent setup (per --skip-agent).');
    } else {
      const { setupCodexAgent } = await import('./agentSetup.js');
      const agentResult = setupCodexAgent(options);
      if (agentResult.installed) {
        console.log(`   ✓ Installed Portcullis agent at ${agentResult.path}`);
      } else {
        console.log(`   ✓ Portcullis agent already present at ${agentResult.path}`);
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
