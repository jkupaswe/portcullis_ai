#!/usr/bin/env node
/**
 * Portcullis Claude Code CLI - Main entry point
 *
 * Commands:
 *   serve    - Start MCP server (used by Claude Code CLI)
 *   install  - Install Python dependencies
 *   setup    - Configure Claude Code CLI with MCP server
 *   doctor   - Diagnose installation and list available tools
 *   version  - Show version information
 */

import { Command } from 'commander';
import { createRequire } from 'module';

// Import command handlers
import { serveCommand } from './server/launcher.js';
import { installCommand } from './python/installer.js';
import { setupCommand } from './config/claudeCodeSetup.js';
import { doctorCommand } from './commands/doctor.js';

const require = createRequire(import.meta.url);
const packageJson = require('../package.json');

const program = new Command();

program
  .name('portcullis-claude')
  .description('Portcullis AI Code Guardian integration for Claude Code CLI')
  .version(packageJson.version);

program
  .command('serve')
  .description('Start MCP server (used by Claude Code CLI)')
  .option('--repo <path>', 'Override repository path (default: auto-detect from cwd)')
  .option('--no-auto-index', 'Disable auto-start incremental indexing on startup')
  .option('--full-mode', 'Disable lite+ mode and expose all tools (including full temporal analysis)')
  .option('--lite-mode', 'Use lite mode instead of lite+ mode (no async job support)')
  .option('--verbose', 'Enable verbose logging')
  .action(async (options) => {
    await serveCommand(options);
  });

program
  .command('install')
  .description('Install Python dependencies')
  .option('--force', 'Force reinstall even if dependencies are present')
  .option('--verbose', 'Enable verbose logging')
  .action(async (options) => {
    await installCommand(options);
  });

program
  .command('setup')
  .description('Configure Claude Code CLI with Portcullis MCP server')
  .option('--force', 'Overwrite existing configuration')
  .option('--global', 'Configure globally in ~/.claude.json instead of project .mcp.json')
  .option('--skip-agent', 'Skip installing the Portcullis agent definition in CLAUDE.md')
  .option('--verbose', 'Enable verbose logging')
  .action(async (options) => {
    await setupCommand(options);
  });

program
  .command('doctor')
  .description('Diagnose installation and list available tools')
  .option('--verbose', 'Enable verbose logging')
  .action(async (options) => {
    await doctorCommand(options);
  });

program
  .command('version')
  .description('Show version information')
  .action(() => {
    console.log(`@portcullis-ai/claude-code-cli v${packageJson.version}`);
  });

export async function run(args: string[]): Promise<void> {
  try {
    await program.parseAsync(['node', 'portcullis-claude', ...args]);
  } catch (error) {
    if (error instanceof Error) {
      console.error(`Error: ${error.message}`);
    }
    process.exit(1);
  }
}

// Run if executed directly
if (import.meta.url === `file://${process.argv[1]}`) {
  run(process.argv.slice(2));
}
