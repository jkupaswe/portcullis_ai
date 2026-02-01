#!/usr/bin/env node
/**
 * Portcullis Codex CLI - Main entry point
 *
 * Commands:
 *   serve    - Start MCP server (used by Codex CLI)
 *   install  - Install Python dependencies
 *   setup    - Configure ~/.codex/config.toml for Codex CLI
 *   doctor   - Diagnose installation and list available tools
 *   version  - Show version information
 */

import { Command } from 'commander';
import { createRequire } from 'module';

// Import command handlers (will be implemented in subsequent phases)
import { serveCommand } from './server/launcher.js';
import { installCommand } from './python/installer.js';
import { setupCommand } from './config/codexSetup.js';
import { doctorCommand } from './commands/doctor.js';

const require = createRequire(import.meta.url);
const packageJson = require('../package.json');

const program = new Command();

program
  .name('portcullis')
  .description('Portcullis AI Code Guardian integration for OpenAI Codex CLI')
  .version(packageJson.version);

program
  .command('serve')
  .description('Start MCP server (used by Codex CLI)')
  .option('--repo <path>', 'Override repository path (default: auto-detect from cwd)')
  .option('--no-auto-index', 'Disable auto-start incremental indexing on startup')
  .option('--full-mode', 'Disable lite mode and expose all tools (including temporal analysis)')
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
  .description('Configure ~/.codex/config.toml for Codex CLI')
  .option('--force', 'Overwrite existing configuration')
  .option('--skip-agent', 'Skip installing the Portcullis agent definition')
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
    console.log(`@portcullis-ai/codex-cli v${packageJson.version}`);
  });

export async function run(args: string[]): Promise<void> {
  try {
    await program.parseAsync(['node', 'portcullis', ...args]);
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
