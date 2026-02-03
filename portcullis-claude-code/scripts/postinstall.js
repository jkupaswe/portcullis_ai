#!/usr/bin/env node
/**
 * Postinstall script for @portcullis-ai/claude-code-cli
 *
 * This script runs after npm install and prints a friendly message
 * guiding users through the setup process.
 */

const isCI = process.env.CI || process.env.CONTINUOUS_INTEGRATION;
const isNpx = process.env.npm_config_global !== 'true' && !process.env.npm_lifecycle_event;

// Skip in CI environments or when running via npx
if (isCI || isNpx) {
  process.exit(0);
}

console.log(`
╔════════════════════════════════════════════════════════════════════╗
║                 Portcullis AI - Claude Code CLI                    ║
╠════════════════════════════════════════════════════════════════════╣
║                                                                    ║
║  To complete setup, run:                                           ║
║                                                                    ║
║    portcullis-claude install    # Install Python dependencies      ║
║    portcullis-claude setup      # Configure Claude Code CLI        ║
║                                                                    ║
║  After setup, Portcullis tools will be available automatically     ║
║  when using Claude Code CLI.                                       ║
║                                                                    ║
║  For diagnostics, run:                                             ║
║    portcullis-claude doctor                                        ║
║                                                                    ║
╚════════════════════════════════════════════════════════════════════╝
`);
