/**
 * Doctor Command - Diagnose Portcullis Installation
 *
 * Checks all components and lists available MCP tools.
 */

import { spawnSync } from 'child_process';
import { existsSync, readFileSync } from 'fs';
import * as path from 'path';
import { findSuitablePython, getEnhancedPath } from '../python/detector.js';
import { areDependenciesInstalled, getHistorepoPath, isScipPythonAvailable, isScipTypeScriptAvailable } from '../python/installer.js';
import { isClaudeConfigured, getClaudeConfigPath, isProjectMcpConfigured, getProjectMcpConfigPath } from '../config/claudeSetup.js';
import { DiagnosticResult, MCPToolCategory } from '../types/index.js';

// ============================================================================
// Tool Categories
// ============================================================================

/**
 * Categorize a tool based on its name
 */
function categorizeToolName(name: string): string {
  // Agentic tools (high-level workflows)
  if (name.startsWith('historepo_') || name.startsWith('portcullis_')) {
    return 'Agentic';
  }

  // Temporal tools
  if (
    name.includes('evolution') ||
    name.includes('timeline') ||
    name.includes('breaking_change') ||
    name.includes('coupling') ||
    name.includes('dependency_cycle')
  ) {
    return 'Temporal';
  }

  // Sentinel tools
  if (
    name.includes('risk') ||
    name.includes('zombie') ||
    name.includes('revert') ||
    name.includes('fence') ||
    name.includes('refactor') ||
    name.includes('sentinel')
  ) {
    return 'Sentinel';
  }

  // Semantic tools
  if (
    name.includes('semantic') ||
    name.includes('resolve') ||
    name.includes('dependent') ||
    name.includes('symbol') ||
    name.includes('impact')
  ) {
    return 'Semantic';
  }

  // SCIP tools
  if (name.includes('scip') || name.includes('index')) {
    return 'SCIP';
  }

  // Installer tools
  if (name.includes('install') || name.includes('indexer')) {
    return 'Installer';
  }

  // Default to Original
  return 'Original';
}

/**
 * Discover available MCP tools by running Python
 */
async function discoverTools(pythonPath: string): Promise<MCPToolCategory[]> {
  const historepoPath = getHistorepoPath();
  if (!historepoPath) {
    return [];
  }

  // The historepo_ai modules use imports like `from services.*` which requires
  // the src directory to be in PYTHONPATH
  const srcPath = path.join(historepoPath, 'src');

  // Python script to list all available tools
  const script = `
import sys
import json
sys.path.insert(0, '${srcPath.replace(/\\/g, '\\\\')}')
sys.path.insert(0, '${historepoPath.replace(/\\/g, '\\\\')}')

tools = []

try:
    from src.server.original_tools import get_original_tools
    for tool in get_original_tools():
        tools.append({'name': tool.name, 'description': tool.description})
except Exception as e:
    pass

try:
    from src.server.scip_tools import get_scip_tools
    for tool in get_scip_tools():
        tools.append({'name': tool.name, 'description': tool.description})
except Exception as e:
    pass

try:
    from src.server.installer_tools import get_installer_tools
    for tool in get_installer_tools():
        tools.append({'name': tool.name, 'description': tool.description})
except Exception as e:
    pass

try:
    from src.server.temporal_tools import get_temporal_tools
    for tool in get_temporal_tools():
        tools.append({'name': tool.name, 'description': tool.description})
except Exception as e:
    pass

try:
    from src.server.semantic_tools import get_semantic_tools
    for tool in get_semantic_tools():
        tools.append({'name': tool.name, 'description': tool.description})
except Exception as e:
    pass

try:
    from src.server.sentinel_tools import get_sentinel_tools
    for tool in get_sentinel_tools():
        tools.append({'name': tool.name, 'description': tool.description})
except Exception as e:
    pass

try:
    from src.server.agentic_tools import get_agentic_tools
    for tool in get_agentic_tools():
        tools.append({'name': tool.name, 'description': tool.description})
except Exception as e:
    pass

print(json.dumps(tools))
`;

  try {
    const result = spawnSync(pythonPath, ['-c', script], {
      timeout: 30000,
      encoding: 'utf-8',
      maxBuffer: 1024 * 1024,
      env: {
        ...process.env,
        PATH: getEnhancedPath(),
        PYTHONPATH: historepoPath,
      },
    });

    if (result.status !== 0) {
      return [];
    }

    const toolsList = JSON.parse(result.stdout || '[]') as Array<{
      name: string;
      description?: string;
    }>;

    // Group by category
    const categories = new Map<string, MCPToolCategory>();

    for (const tool of toolsList) {
      const category = categorizeToolName(tool.name);

      if (!categories.has(category)) {
        categories.set(category, { name: category, tools: [] });
      }

      categories.get(category)!.tools.push({
        name: tool.name,
        description: tool.description,
      });
    }

    return Array.from(categories.values()).sort((a, b) =>
      a.name.localeCompare(b.name)
    );
  } catch {
    return [];
  }
}

// ============================================================================
// Doctor Command
// ============================================================================

interface DoctorOptions {
  verbose?: boolean;
}

/**
 * CLI command handler for 'portcullis-claude doctor'
 */
export async function doctorCommand(options: DoctorOptions): Promise<void> {
  console.log('🩺 Portcullis Claude Code CLI - Diagnostics\n');

  const result: DiagnosticResult = {
    python: { found: false },
    dependencies: { installed: false },
    server: {},
    claudeCodeConfig: { configured: false },
    scipIndexers: {
      scipPython: { available: false },
      scipTypeScript: { available: false },
    },
  };

  // 1. Python Environment
  console.log('🐍 Python Environment');
  const python = await findSuitablePython();

  if (python) {
    result.python = { found: true, info: python };
    console.log(`   ✓ Python ${python.version.join('.')} found`);
    console.log(`     Path: ${python.path}`);
    console.log(`     Type: ${python.isSystem ? 'system' : 'bundled'}`);
  } else {
    result.python = { found: false, error: 'Python 3.10+ not found' };
    console.log('   ✗ Python 3.10+ not found');
    console.log('     Run: portcullis-claude install');
  }

  // 2. Python Dependencies
  console.log('\n📦 Python Dependencies');
  if (python) {
    const depsInstalled = await areDependenciesInstalled(python.path);
    result.dependencies = { installed: depsInstalled };

    if (depsInstalled) {
      console.log('   ✓ All dependencies installed');
    } else {
      console.log('   ✗ Dependencies not installed');
      console.log('     Run: portcullis-claude install');
    }
  } else {
    result.dependencies = { installed: false, error: 'Python not available' };
    console.log('   ⚠ Cannot check (Python not found)');
  }

  // 3. Historepo AI Package
  console.log('\n📂 Historepo AI Package');
  const historepoPath = getHistorepoPath();
  if (historepoPath) {
    result.server.path = historepoPath;
    console.log(`   ✓ Found at: ${historepoPath}`);
  } else {
    result.server.error = 'Historepo AI not found';
    console.log('   ✗ Not found');
    console.log('     This is required for the MCP server to work.');
  }

  // 4. SCIP Indexers
  console.log('\n🔬 SCIP Indexers');
  const scipPython = isScipPythonAvailable();
  const scipTypeScript = isScipTypeScriptAvailable();

  result.scipIndexers = {
    scipPython: { available: scipPython },
    scipTypeScript: { available: scipTypeScript },
  };

  if (scipPython) {
    console.log('   ✓ scip-python available');
  } else {
    console.log('   ⚠ scip-python not available (Python will use Tree-sitter fallback)');
  }

  if (scipTypeScript) {
    console.log('   ✓ scip-typescript available');
  } else {
    console.log('   ⚠ scip-typescript not available (TypeScript will use Tree-sitter fallback)');
  }

  if (!scipPython || !scipTypeScript) {
    console.log('     Run: portcullis-claude setup (to install SCIP indexers)');
  }

  // 5. Claude Code Configuration
  console.log('\n⚙️  Claude Code Configuration');
  const userConfigured = isClaudeConfigured();
  const projectConfigured = isProjectMcpConfigured();

  if (userConfigured || projectConfigured) {
    result.claudeCodeConfig = { configured: true };

    if (userConfigured) {
      result.claudeCodeConfig.path = getClaudeConfigPath();
      console.log(`   ✓ User config: ${getClaudeConfigPath()}`);
    }

    const mcpPath = getProjectMcpConfigPath();
    if (projectConfigured && mcpPath) {
      console.log(`   ✓ Project config: ${mcpPath}`);
    }
  } else {
    result.claudeCodeConfig = { configured: false };
    console.log('   ✗ Not configured');
    console.log('     Run: portcullis-claude setup');
  }

  // 6. CLAUDE.md Agent
  console.log('\n📝 CLAUDE.md Agent');
  const claudeMdPath = path.join(process.cwd(), 'CLAUDE.md');
  if (existsSync(claudeMdPath)) {
    const content = readFileSync(claudeMdPath, 'utf-8');
    if (content.includes('BEGIN PORTCULLIS')) {
      result.agentConfig = { configured: true, path: claudeMdPath };
      console.log(`   ✓ Portcullis agent installed: ${claudeMdPath}`);
    } else {
      result.agentConfig = { configured: false, path: claudeMdPath };
      console.log(`   ⚠ CLAUDE.md exists but no Portcullis section`);
      console.log('     Run: portcullis-claude setup');
    }
  } else {
    result.agentConfig = { configured: false };
    console.log('   ⚠ CLAUDE.md not found in current directory');
    console.log('     Run: portcullis-claude setup');
  }

  // 7. Available MCP Tools
  console.log('\n🔧 Available MCP Tools');
  if (python && result.dependencies.installed && historepoPath) {
    const categories = await discoverTools(python.path);

    if (categories.length > 0) {
      let totalTools = 0;
      for (const category of categories) {
        totalTools += category.tools.length;
      }

      result.tools = { total: totalTools, categories };

      console.log(`   ✓ ${totalTools} tools available in ${categories.length} categories:`);

      for (const category of categories) {
        console.log(`     • ${category.name}: ${category.tools.length} tools`);

        if (options.verbose) {
          for (const tool of category.tools) {
            console.log(`       - ${tool.name}`);
          }
        }
      }

      if (!options.verbose) {
        console.log('     (use --verbose to see all tool names)');
      }
    } else {
      console.log('   ⚠ Could not discover tools');
    }
  } else {
    console.log('   ⚠ Cannot discover tools (Python or dependencies not ready)');
  }

  // Summary
  console.log('\n' + '─'.repeat(50));

  const issues: string[] = [];
  if (!result.python.found) issues.push('Install Python 3.10+');
  if (!result.dependencies.installed) issues.push('Install dependencies');
  if (!result.claudeCodeConfig.configured) issues.push('Configure Claude Code');

  if (issues.length === 0) {
    console.log('✅ All systems operational!');
    console.log('\n   Portcullis is ready to use with Claude Code.');
    console.log('   Mode: Hybrid (all tools with intelligent timeout handling)');
  } else {
    console.log('⚠️  Issues found:');
    for (const issue of issues) {
      console.log(`   • ${issue}`);
    }
    console.log('\n   Run: portcullis-claude setup');
  }
}
