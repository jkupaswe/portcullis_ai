#!/usr/bin/env node
/**
 * Post-install script for @portcullis/codex-cli
 *
 * Displays helpful information after npm install.
 */

console.log(`
╔══════════════════════════════════════════════════════════════════════╗
║                                                                      ║
║   📦 @portcullis/codex-cli installed successfully!                   ║
║                                                                      ║
║   Next steps:                                                        ║
║                                                                      ║
║   1. Install Python dependencies:                                    ║
║      npx @portcullis/codex-cli install                               ║
║                                                                      ║
║   2. Configure Codex CLI:                                            ║
║      npx @portcullis/codex-cli setup                                 ║
║                                                                      ║
║   3. Verify installation:                                            ║
║      npx @portcullis/codex-cli doctor                                ║
║                                                                      ║
║   Once configured, start Codex CLI and Portcullis will               ║
║   launch automatically as an MCP server.                             ║
║                                                                      ║
╚══════════════════════════════════════════════════════════════════════╝
`);
