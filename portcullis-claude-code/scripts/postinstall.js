#!/usr/bin/env node

/**
 * Postinstall script for @portcullis-ai/claude-code-cli
 *
 * Displays setup instructions after npm install.
 * Only shows for top-level installs (not transitive dependencies).
 */

// Check if this is a top-level install
const isTopLevel = process.env.INIT_CWD === process.cwd();

// Also check npm_config_global for global installs
const isGlobal = process.env.npm_config_global === 'true';

// Only show message for top-level or global installs
if (!isTopLevel && !isGlobal) {
  process.exit(0);
}

const message = `
╔══════════════════════════════════════════════════════════════════╗
║                                                                  ║
║   🛡️  Portcullis AI Code Guardian - Claude Code CLI              ║
║                                                                  ║
║   Quick Setup:                                                   ║
║   npx @portcullis-ai/claude-code-cli setup                       ║
║                                                                  ║
║   Or use claude mcp add directly:                                ║
║   npx @portcullis-ai/claude-code-cli add                         ║
║                                                                  ║
║   Verify installation:                                           ║
║   npx @portcullis-ai/claude-code-cli doctor                      ║
║                                                                  ║
║   Mode: Hybrid (all tools with intelligent timeout handling)     ║
║                                                                  ║
╚══════════════════════════════════════════════════════════════════╝
`;

console.log(message);
