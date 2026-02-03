/**
 * Add Command - Generate claude mcp add command
 *
 * Provides a quick way to add Portcullis to Claude Code.
 */

import { generateClaudeMcpAddCommand } from '../config/claudeSetup.js';
import { ConfigScope } from '../types/index.js';

interface AddOptions {
  scope?: string;
}

/**
 * CLI command handler for 'portcullis-claude add'
 */
export async function addCommand(options: AddOptions): Promise<void> {
  const scope = (options.scope || 'local') as ConfigScope;

  console.log('🚀 Quick Setup for Claude Code\n');
  console.log('Run the following command to add Portcullis to Claude Code:\n');

  const command = generateClaudeMcpAddCommand(scope);
  console.log(`  ${command}\n`);

  console.log('Or use the full setup wizard:');
  console.log('  portcullis-claude setup\n');

  console.log('Configuration scopes:');
  console.log('  --scope local   (default) Available only to you in current project');
  console.log('  --scope project           Shared with team via .mcp.json');
  console.log('  --scope user              Available to you across all projects');
}
