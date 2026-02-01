#!/usr/bin/env node
/**
 * Post-install script for @portcullis-ai/codex-cli
 *
 * Displays helpful information after npm install.
 * Only shows the message for top-level (intentional) installs,
 * not when installed as a transitive dependency.
 */

// INIT_CWD is the directory where `npm install` was invoked; if it
// differs from the package's own directory, this is a transitive install.
const initCwd = process.env.INIT_CWD;
const isGlobal = process.env.npm_config_global === 'true';
const isTopLevel = isGlobal || !initCwd || initCwd === process.cwd();

if (!isTopLevel) {
  process.exit(0);
}

console.log(`
╔══════════════════════════════════════════════════════════════════════╗
║                                                                      ║
║   @portcullis-ai/codex-cli installed successfully!                      ║
║                                                                      ║
║   Next steps:                                                        ║
║                                                                      ║
║   1. Install Python dependencies:                                    ║
║      npx @portcullis-ai/codex-cli install                               ║
║                                                                      ║
║   2. Configure Codex CLI:                                            ║
║      npx @portcullis-ai/codex-cli setup                                 ║
║                                                                      ║
║   3. Verify installation:                                            ║
║      npx @portcullis-ai/codex-cli doctor                                ║
║                                                                      ║
║   Once configured, start Codex CLI and Portcullis will               ║
║   launch automatically as an MCP server.                             ║
║                                                                      ║
╚══════════════════════════════════════════════════════════════════════╝
`);
