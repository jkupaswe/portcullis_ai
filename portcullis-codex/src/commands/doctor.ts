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
import { isCodexConfigured, getCodexConfigPath } from '../config/codexSetup.js';
import { isCodexAgentConfigured, getCodexAgentPath } from '../config/agentSetup.js';
import { isScipPythonAvailable, isScipTypeScriptAvailable } from '../python/scipInstaller.js';
import { DiagnosticResult, MCPTool } from '../types/index.js';

interface DoctorOptions {
  verbose?: boolean;
}

/**
 * Query MCP server for available tools by inspecting the Python module directly.
 * This avoids the complexity of the MCP protocol handshake.
 */
async function listMCPTools(pythonPath: string): Promise<MCPTool[]> {
  return new Promise((resolve, reject) => {
    const historepoPath = getHistorepoPath();
    const timeout = 30000; // 30 second timeout

    // Python script to list tools from ALL tool definition modules.
    // Each import is wrapped in try/except for better diagnostics.
    const pythonScript = `
import sys
import json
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
 * Group tools by category based on naming conventions.
 */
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
 * Group tools by category based on module origin and naming conventions.
 */
function groupToolsByCategory(
  tools: MCPTool[]
): Record<string, MCPTool[]> {
  const groups: Record<string, MCPTool[]> = {
    Original: [],
    Agentic: [],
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
    codexConfig: { configured: false },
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
      result.dependencies.error = 'Run "portcullis install" to install dependencies';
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
      const tools = await listMCPTools(python.path);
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

  // 4. Check Codex configuration
  try {
    const configured = await isCodexConfigured();
    result.codexConfig = {
      configured,
      path: getCodexConfigPath(),
    };

    if (!configured) {
      result.codexConfig.error = 'Run "portcullis setup" to configure Codex';
    }
  } catch (error) {
    result.codexConfig = {
      configured: false,
      error: error instanceof Error ? error.message : 'Unknown error',
    };
  }

  // 5. Check Codex agent configuration
  try {
    const configured = isCodexAgentConfigured();
    result.agentConfig = {
      configured,
      path: getCodexAgentPath(),
    };

    if (!configured) {
      result.agentConfig.error = 'Run "portcullis setup" to install the agent';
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
 * CLI command handler for 'portcullis doctor'.
 */
export async function doctorCommand(options: DoctorOptions): Promise<void> {
  console.log('🔍 Portcullis Diagnostics\n');

  const result = await runDiagnostics(options);

  // 1. Python
  console.log('Python Environment:');
  if (result.python.found && result.python.info) {
    const source = result.python.info.isSystem ? 'system' : 'bundled';
    console.log(
      `  ✓ Python ${formatVersion(result.python.info.version)} (${source}) at ${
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
    console.log(`  ✗ ${result.python.error}`);
  }

  // 2. Dependencies
  console.log('\nDependencies:');
  if (result.dependencies.installed) {
    console.log('  ✓ All required packages installed');
  } else {
    console.log(`  ✗ ${result.dependencies.error}`);
  }

  // 3. SCIP Indexers
  console.log('\nSCIP Indexers:');
  const scipPy = isScipPythonAvailable();
  const scipTs = isScipTypeScriptAvailable();
  if (scipPy) {
    console.log('  ✓ scip-python available');
  } else {
    console.log('  ✗ scip-python not found — run "portcullis setup" to install');
  }
  if (scipTs) {
    console.log('  ✓ scip-typescript available');
  } else {
    console.log('  ✗ scip-typescript not found — run "portcullis setup" to install');
  }

  // 4. Historepo path
  console.log('\nHistorepo AI:');
  try {
    const historepoPath = getHistorepoPath();
    console.log(`  ✓ Found at ${historepoPath}`);
  } catch (error) {
    console.log(
      `  ✗ ${error instanceof Error ? error.message : 'Not found'}`
    );
  }

  // 5. Codex configuration
  console.log('\nCodex CLI Configuration:');
  if (result.codexConfig.configured) {
    console.log(`  ✓ Configured at ${result.codexConfig.path}`);
  } else {
    console.log(`  ✗ ${result.codexConfig.error}`);
    if (result.codexConfig.path) {
      console.log(`    Path: ${result.codexConfig.path}`);
    }
  }

  // 6. Codex agent configuration
  console.log('\nCodex Agent Configuration:');
  if (result.agentConfig?.configured) {
    console.log(`  ✓ Portcullis agent installed at ${result.agentConfig.path}`);
  } else {
    console.log(`  ✗ ${result.agentConfig?.error ?? 'Agent not configured'}`);
    if (result.agentConfig?.path) {
      console.log(`    Path: ${result.agentConfig.path}`);
    }
  }

  // 7. MCP Tools (only show if server works)
  console.log('\nMCP Tools:');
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
    console.log(`  ✗ ${result.server.error}`);
  }

  // Summary
  console.log('\n' + '─'.repeat(50));

  const allGood =
    result.python.found &&
    result.dependencies.installed &&
    result.server.running &&
    result.codexConfig.configured &&
    result.agentConfig?.configured;

  if (allGood) {
    console.log('✅ All checks passed! Portcullis is ready to use.');
  } else {
    console.log('⚠️  Some checks failed. Follow the suggestions above.');

    if (!result.dependencies.installed) {
      console.log('\n  Next step: Run "portcullis install"');
    } else if (!result.codexConfig.configured) {
      console.log('\n  Next step: Run "portcullis setup"');
    } else if (!result.agentConfig?.configured) {
      console.log('\n  Next step: Run "portcullis setup"');
    }
  }
}
