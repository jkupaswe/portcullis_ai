/**
 * Portcullis Claude Code CLI
 *
 * Command-line interface for managing Portcullis integration with Claude Code.
 * Supports Hybrid Mode which exposes all tools with intelligent timeout handling.
 */

import { Command } from 'commander';
import { readFileSync } from 'fs';
import { fileURLToPath } from 'url';
import { dirname, join } from 'path';

const __dirname = dirname(fileURLToPath(import.meta.url));
const packageJson = JSON.parse(
  readFileSync(join(__dirname, '..', 'package.json'), 'utf-8')
);

const program = new Command();

program
  .name('portcullis-claude')
  .description(
    'Portcullis AI Code Guardian - Claude Code CLI Integration\n\n' +
      'Provides temporal code intelligence and safety guardrails for Claude Code.\n' +
      'Uses Hybrid Mode to expose all tools with intelligent timeout handling.'
  )
  .version(packageJson.version);

// ============================================================================
// serve command - Start MCP server
// ============================================================================
program
  .command('serve')
  .description('Start the Portcullis MCP server for Claude Code')
  .option('--repo <path>', 'Override the repository path')
  .option('--no-auto-index', 'Disable automatic background indexing')
  .option('--lite-mode', 'Use lite mode (reduced tools, faster startup)')
  .option('--verbose', 'Enable verbose logging')
  .action(async (options) => {
    const { serveCommand } = await import('./server/launcher.js');
    await serveCommand(options);
  });

// ============================================================================
// install command - Install Python dependencies
// ============================================================================
program
  .command('install')
  .description('Install Python dependencies for Portcullis')
  .option('--force', 'Force reinstall even if already installed')
  .option('--verbose', 'Enable verbose logging')
  .action(async (options) => {
    const { installCommand } = await import('./python/installer.js');
    await installCommand(options);
  });

// ============================================================================
// setup command - Configure Claude Code
// ============================================================================
program
  .command('setup')
  .description('Configure Claude Code to use Portcullis MCP server')
  .option('--force', 'Overwrite existing configuration')
  .option('--skip-agent', 'Skip CLAUDE.md agent installation')
  .option('--scope <scope>', 'Configuration scope: local, project, or user', 'local')
  .option('--verbose', 'Enable verbose logging')
  .action(async (options) => {
    const { setupCommand } = await import('./config/claudeSetup.js');
    await setupCommand(options);
  });

// ============================================================================
// doctor command - Diagnose installation
// ============================================================================
program
  .command('doctor')
  .description('Diagnose Portcullis installation and list available tools')
  .option('--verbose', 'Show detailed tool information')
  .action(async (options) => {
    const { doctorCommand } = await import('./commands/doctor.js');
    await doctorCommand(options);
  });

// ============================================================================
// add command - Quick add to Claude Code via claude mcp add
// ============================================================================
program
  .command('add')
  .description('Generate the claude mcp add command for quick setup')
  .option('--scope <scope>', 'Configuration scope: local, project, or user', 'local')
  .action(async (options) => {
    const { addCommand } = await import('./commands/add.js');
    await addCommand(options);
  });

// ============================================================================
// version command (explicit)
// ============================================================================
program
  .command('version')
  .description('Show version information')
  .action(() => {
    console.log(`Portcullis Claude Code CLI v${packageJson.version}`);
    console.log(`Package: ${packageJson.name}`);
    console.log(`Mode: Hybrid (all tools with intelligent timeout handling)`);
  });

/**
 * Main entry point
 */
export async function run(args: string[]): Promise<void> {
  try {
    await program.parseAsync(args, { from: 'user' });
  } catch (error) {
    if (error instanceof Error) {
      console.error(`Error: ${error.message}`);
      if (process.env.DEBUG) {
        console.error(error.stack);
      }
    }
    process.exit(1);
  }
}

export { program };
