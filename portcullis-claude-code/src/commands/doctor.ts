/**
 * Doctor command - Diagnose installation and list available tools
 */

import { spawn } from 'child_process';
import {
  findSuitablePython,
  formatVersion,
  isBundledPythonAvailable,
  getBundledPythonPath,
} from '../python/detector.js';
import {
  areDependenciesInstalled,
  getHistorepoPath,
} from '../python/installer.js';
import { isClaudeCodeConfigured, getClaudeUserConfigPath, getProjectMcpConfigPath } from '../config/claudeCodeSetup.js';
import { isClaudeAgentConfigured, getClaudeAgentPath, isProjectAgentConfigured, getProjectAgentPath } from '../config/agentSetup.js';
import { isScipPythonAvailable, isScipTypeScriptAvailable } from '../python/scipInstaller.js';
import { DiagnosticResult, MCPTool } from '../types/index.js';

interface DoctorOptions {
  verbose?: boolean;
}

/**
 * Query MCP server for available tools by inspecting the Python module directly.
 * This avoids the complexity of the MCP protocol handshake.
 */
async function listMCPTools(pythonPath: string, litePlusMode: boolean = true): Promise<MCPTool[]> {
  return new Promise((resolve, reject) => {
    const historepoPath = getHistorepoPath();
    const timeout = 30000; // 30 second timeout

    // Python script to list tools from ALL tool definition modules.
    // Each import is wrapped in try/except for better diagnostics.
    const pythonScript = `
import sys
import os
import json

# Set environment for lite+ mode
os.environ['PORTCULLIS_LITE_PLUS_MODE'] = '${litePlusMode ? 'true' : 'false'}'

sys.path.insert(0, '${historepoPath}/src')

all_tools = []

modules = [
    ('server.original_tools', 'get_original_tools'),
    ('server.scip_tools', 'get_scip_tools'),
    ('server.installer_tools', 'get_installer_tools'),
    ('server.temporal_tools', 'get_temporal_tools'),
    ('server.semantic_tools', 'get_semantic_tools'),
    ('server.sentinel_tools', 'get_sentinel_tools'),
    ('server.agentic_tools', 'get_agentic_tools'),
]

for module_name, func_name in modules:
    try:
        mod = __import__(module_name, fromlist=[func_name])
        getter = getattr(mod, func_name)
        all_tools.extend(getter())
    except Exception as e:
        print(f'Warning: Failed to import {module_name}: {e}', file=sys.stderr)

# Convert to JSON-serializable format
tools = []
for tool in all_tools:
    tool_info = {'name': tool.name}
    if tool.description:
        tool_info['description'] = tool.description.split('\\n')[0]
    tools.append(tool_info)

print(json.dumps(tools))
`;

    const proc = spawn(pythonPath, ['-c', pythonScript], {
      stdio: ['pipe', 'pipe', 'pipe'],
      cwd: historepoPath,
      env: {
        ...process.env,
        PYTHONUNBUFFERED: '1',
        HISTOREPO_AUTO_REPO: process.cwd(),
        PORTCULLIS_LITE_PLUS_MODE: litePlusMode ? 'true' : 'false',
      },
    });

    let stdout = '';
    let stderr = '';
    let resolved = false;
    const MAX_BUFFER = 1024 * 1024; // 1 MB limit per stream

    const timer = setTimeout(() => {
      if (!resolved) {
        resolved = true;
        proc.kill('SIGTERM');
        reject(new Error('Timeout waiting for tool list'));
      }
    }, timeout);

    proc.stdout!.on('data', (data: Buffer) => {
      if (stdout.length < MAX_BUFFER) {
        stdout += data.toString();
      }
    });

    proc.stderr!.on('data', (data: Buffer) => {
      if (stderr.length < MAX_BUFFER) {
        stderr += data.toString();
      }
    });

    proc.on('error', (error) => {
      if (!resolved) {
        resolved = true;
        clearTimeout(timer);
        reject(error);
      }
    });

    proc.on('exit', (code) => {
      if (!resolved) {
        resolved = true;
        clearTimeout(timer);
        if (code === 0) {
          try {
            // Find JSON in output (skip any stderr that might have been mixed in)
            const lines = stdout.trim().split('\n');
            for (const line of lines) {
              if (line.startsWith('[')) {
                const tools = JSON.parse(line);
                resolve(tools);
                return;
              }
            }
            reject(new Error('No tool list found in output'));
          } catch (e) {
            reject(new Error(`Failed to parse tools: ${e}`));
          }
        } else {
          reject(new Error(`Python exited with code ${code}: ${stderr}`));
        }
      }
    });
  });
}

/**
 * Original core tool names (from original_tools.py).
 * Used for accurate categorization.
 */
const ORIGINAL_TOOL_NAMES = new Set([
  'get_file_history',
  'get_commit_intent',
  'get_recent_changes',
  'get_impact_analysis',
  'get_living_legend',
  'get_file_summary',
  'get_coupling_stats',
  'historepo_status',
  'search_commits_by_author',
  'get_file_blame',
]);

/**
 * Lite+ mode additional tools (async job support).
 */
const LITE_PLUS_TOOLS = new Set([
  'historepo_start_full_analysis',
  'historepo_check_job_status',
  'historepo_cancel_job',
]);

/**
 * Group tools by category based on module origin and naming conventions.
 */
function groupToolsByCategory(
  tools: MCPTool[]
): Record<string, MCPTool[]> {
  const groups: Record<string, MCPTool[]> = {
    Original: [],
    Agentic: [],
    'Async Jobs': [],
    Temporal: [],
    Sentinel: [],
    Semantic: [],
    SCIP: [],
    Installer: [],
    Other: [],
  };

  for (const tool of tools) {
    const name = tool.name.toLowerCase();

    if (ORIGINAL_TOOL_NAMES.has(tool.name)) {
      groups['Original'].push(tool);
    } else if (LITE_PLUS_TOOLS.has(tool.name)) {
      groups['Async Jobs'].push(tool);
    } else if (name.startsWith('historepo_') || name.startsWith('portcullis_')) {
      groups['Agentic'].push(tool);
    } else if (
      name.includes('temporal') ||
      name.includes('symbol') ||
      name.includes('dependency') ||
      name.includes('breaking')
    ) {
      groups['Temporal'].push(tool);
    } else if (
      name.includes('risk') ||
      name.includes('zombie') ||
      name.includes('revert') ||
      name.includes('fence') ||
      name.includes('refactor')
    ) {
      groups['Sentinel'].push(tool);
    } else if (
      name.includes('semantic') ||
      name.includes('resolve') ||
      name.includes('dependent')
    ) {
      groups['Semantic'].push(tool);
    } else if (name.includes('scip') || name.includes('index')) {
      groups['SCIP'].push(tool);
    } else if (name.includes('install') || name.includes('indexer')) {
      groups['Installer'].push(tool);
    } else {
      groups['Other'].push(tool);
    }
  }

  // Remove empty groups
  for (const key of Object.keys(groups)) {
    if (groups[key].length === 0) {
      delete groups[key];
    }
  }

  return groups;
}

/**
 * Run full diagnostics.
 */
async function runDiagnostics(
  _options: DoctorOptions
): Promise<DiagnosticResult> {
  const result: DiagnosticResult = {
    python: { found: false },
    dependencies: { installed: false },
    server: { running: false },
    claudeCodeConfig: { configured: false },
    agentConfig: { configured: false },
  };

  // 1. Check Python
  const python = await findSuitablePython();
  if (python) {
    result.python = {
      found: true,
      info: python,
    };
  } else {
    result.python = {
      found: false,
      error: 'Python 3.10+ not found',
    };
    return result; // Can't continue without Python
  }

  // 2. Check dependencies
  try {
    const installed = await areDependenciesInstalled(python.path);
    result.dependencies = { installed };

    if (!installed) {
      result.dependencies.error = 'Run "portcullis-claude install" to install dependencies';
    }
  } catch (error) {
    result.dependencies = {
      installed: false,
      error: error instanceof Error ? error.message : 'Unknown error',
    };
  }

  // 3. Check server / list tools (only if dependencies are installed)
  if (result.dependencies.installed) {
    try {
      const tools = await listMCPTools(python.path, true); // Use lite+ mode
      result.server = {
        running: true,
        tools,
      };
    } catch (error) {
      result.server = {
        running: false,
        error: error instanceof Error ? error.message : 'Unknown error',
      };
    }
  } else {
    result.server = {
      running: false,
      error: 'Dependencies not installed',
    };
  }

  // 4. Check Claude Code configuration (both project and global)
  try {
    const projectConfigured = await isClaudeCodeConfigured({ global: false });
    const globalConfigured = await isClaudeCodeConfigured({ global: true });
    const configured = projectConfigured || globalConfigured;

    result.claudeCodeConfig = {
      configured,
      path: projectConfigured ? getProjectMcpConfigPath() : (globalConfigured ? getClaudeUserConfigPath() : undefined),
    };

    if (!configured) {
      result.claudeCodeConfig.error = 'Run "portcullis-claude setup" to configure Claude Code';
    }
  } catch (error) {
    result.claudeCodeConfig = {
      configured: false,
      error: error instanceof Error ? error.message : 'Unknown error',
    };
  }

  // 5. Check agent configuration (CLAUDE.md)
  try {
    const globalConfigured = isClaudeAgentConfigured();
    const projectConfigured = isProjectAgentConfigured();
    const configured = globalConfigured || projectConfigured;

    result.agentConfig = {
      configured,
      path: projectConfigured ? (getProjectAgentPath() ?? undefined) : (globalConfigured ? getClaudeAgentPath() : undefined),
    };

    if (!configured) {
      result.agentConfig.error = 'Run "portcullis-claude setup" to install the agent';
    }
  } catch (error) {
    result.agentConfig = {
      configured: false,
      error: error instanceof Error ? error.message : 'Unknown error',
    };
  }

  return result;
}

/**
 * CLI command handler for 'portcullis-claude doctor'.
 */
export async function doctorCommand(options: DoctorOptions): Promise<void> {
  console.log('Portcullis Claude Code Diagnostics\n');

  const result = await runDiagnostics(options);

  // 1. Python
  console.log('Python Environment:');
  if (result.python.found && result.python.info) {
    const source = result.python.info.isSystem ? 'system' : 'bundled';
    console.log(
      `  OK: Python ${formatVersion(result.python.info.version)} (${source}) at ${
        result.python.info.path
      }`
    );

    // Show additional info about bundled Python availability
    if (result.python.info.isSystem && isBundledPythonAvailable()) {
      console.log(`    Bundled Python also available at ${getBundledPythonPath()}`);
    } else if (result.python.info.isSystem) {
      console.log('    Bundled Python: not installed (using system Python)');
    }
  } else {
    console.log(`  ERROR: ${result.python.error}`);
  }

  // 2. Dependencies
  console.log('\nDependencies:');
  if (result.dependencies.installed) {
    console.log('  OK: All required packages installed');
  } else {
    console.log(`  ERROR: ${result.dependencies.error}`);
  }

  // 3. SCIP Indexers
  console.log('\nSCIP Indexers:');
  const scipPy = isScipPythonAvailable();
  const scipTs = isScipTypeScriptAvailable();
  if (scipPy) {
    console.log('  OK: scip-python available');
  } else {
    console.log('  WARNING: scip-python not found — run "portcullis-claude setup" to install');
  }
  if (scipTs) {
    console.log('  OK: scip-typescript available');
  } else {
    console.log('  WARNING: scip-typescript not found — run "portcullis-claude setup" to install');
  }

  // 4. Historepo path
  console.log('\nHistorepo AI:');
  try {
    const historepoPath = getHistorepoPath();
    console.log(`  OK: Found at ${historepoPath}`);
  } catch (error) {
    console.log(
      `  ERROR: ${error instanceof Error ? error.message : 'Not found'}`
    );
  }

  // 5. Claude Code configuration
  console.log('\nClaude Code Configuration:');
  if (result.claudeCodeConfig.configured) {
    console.log(`  OK: Configured at ${result.claudeCodeConfig.path}`);
  } else {
    console.log(`  ERROR: ${result.claudeCodeConfig.error}`);
    console.log(`    Project config: ${getProjectMcpConfigPath()}`);
    console.log(`    User config: ${getClaudeUserConfigPath()}`);
  }

  // 6. Agent configuration (CLAUDE.md)
  console.log('\nCLAUDE.md Agent Configuration:');
  if (result.agentConfig?.configured) {
    console.log(`  OK: Portcullis agent installed at ${result.agentConfig.path}`);
  } else {
    console.log(`  ERROR: ${result.agentConfig?.error ?? 'Agent not configured'}`);
    const projectPath = getProjectAgentPath();
    if (projectPath) {
      console.log(`    Project: ${projectPath}`);
    }
    console.log(`    User: ${getClaudeAgentPath()}`);
  }

  // 7. MCP Tools (only show if server works)
  console.log('\nMCP Tools (Lite+ Mode):');
  if (result.server.running && result.server.tools) {
    const groups = groupToolsByCategory(result.server.tools);
    let totalTools = 0;

    for (const [category, tools] of Object.entries(groups)) {
      totalTools += tools.length;
      console.log(`  ${category}: ${tools.length} tools`);

      if (options.verbose) {
        for (const tool of tools) {
          console.log(`    - ${tool.name}`);
        }
      }
    }

    console.log(`\n  Total: ${totalTools} tools available`);
  } else {
    console.log(`  ERROR: ${result.server.error}`);
  }

  // Summary
  console.log('\n' + '-'.repeat(50));

  const allGood =
    result.python.found &&
    result.dependencies.installed &&
    result.server.running &&
    result.claudeCodeConfig.configured &&
    result.agentConfig?.configured;

  if (allGood) {
    console.log('All checks passed! Portcullis is ready to use with Claude Code.');
  } else {
    console.log('Some checks failed. Follow the suggestions above.');

    if (!result.dependencies.installed) {
      console.log('\n  Next step: Run "portcullis-claude install"');
    } else if (!result.claudeCodeConfig.configured || !result.agentConfig?.configured) {
      console.log('\n  Next step: Run "portcullis-claude setup"');
    }
  }
}
