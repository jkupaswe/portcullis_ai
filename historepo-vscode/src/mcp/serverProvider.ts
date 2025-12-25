/**
 * MCP Server Provider for Copilot Chat integration.
 * 
 * Registers Historepo as an MCP server that GitHub Copilot
 * and other AI agents can discover and use for temporal
 * code intelligence queries.
 */
import * as vscode from 'vscode';
import * as path from 'path';
import { getLogger } from '../utils/logger';

const log = getLogger();

/**
 * Tool definition for MCP server.
 */
interface MCPToolDefinition {
    name: string;
    description: string;
    inputSchema: {
        type: string;
        properties: Record<string, {
            type: string;
            description?: string;
            default?: unknown;
            enum?: string[];
        }>;
        required?: string[];
    };
}

/**
 * MCP Server definition for VS Code.
 */
interface MCPServerDefinition {
    id: string;
    displayName: string;
    description: string;
    command: {
        command: string;
        args: string[];
        env?: Record<string, string>;
    };
    tools: MCPToolDefinition[];
}

/**
 * Get the path to the bundled Python interpreter.
 */
function getBundledPythonPath(context: vscode.ExtensionContext): string {
    const platform = process.platform;
    const pythonBin = platform === 'win32' ? 'python.exe' : 'python3';
    return path.join(context.extensionPath, 'bundled', 'python', 'bin', pythonBin);
}

/**
 * Get the path to the MCP server script.
 */
function getServerScriptPath(context: vscode.ExtensionContext): string {
    return path.join(context.extensionPath, 'bundled', 'historepo_ai', 'run_server.py');
}

/**
 * Create the MCP server definition.
 */
function createServerDefinition(context: vscode.ExtensionContext): MCPServerDefinition {
    return {
        id: 'historepo-ai',
        displayName: 'Historepo Temporal Intelligence',
        description: 'Provides temporal code intelligence, safety checks, and historical analysis for AI-assisted development',
        command: {
            command: getBundledPythonPath(context),
            args: [getServerScriptPath(context)],
            env: {
                // This will be replaced with actual workspace folder at runtime
                HISTOREPO_AUTO_REPO: '${workspaceFolder}',
            },
        },
        tools: [
            // ============== Core Safety Tools ==============
            {
                name: 'historepo_quick_safety_check',
                description: `Check if a code change is safe based on historical patterns.

Use this BEFORE modifying any code to assess risk. Returns:
- Risk level (low/medium/high/critical)
- Historical context about the code
- Warnings if code has been reverted before
- Recommendations for safe modification`,
                inputSchema: {
                    type: 'object',
                    properties: {
                        file_path: {
                            type: 'string',
                            description: 'Path to the file being modified',
                        },
                        symbol_name: {
                            type: 'string',
                            description: 'Name of the function/class/method being modified (optional)',
                        },
                        proposed_change: {
                            type: 'string',
                            description: 'Brief description of the proposed change (optional)',
                        },
                    },
                    required: ['file_path'],
                },
            },
            {
                name: 'historepo_why_does_this_exist',
                description: `Chesterton's Fence - understand WHY code exists before removing it.

ALWAYS use this before deleting or significantly modifying code that seems
"unused" or "unnecessary". Returns:
- When the code was added and by whom
- What bug/incident prompted it
- Whether removal was attempted before
- Risk assessment for removal`,
                inputSchema: {
                    type: 'object',
                    properties: {
                        file_path: {
                            type: 'string',
                            description: 'Path to the file containing the code',
                        },
                        symbol_name: {
                            type: 'string',
                            description: 'Function, class, or variable name',
                        },
                        line_range: {
                            type: 'string',
                            description: 'Line range (e.g., "45-60") if no symbol name',
                        },
                    },
                    required: ['file_path'],
                },
            },

            // ============== Analysis Tools ==============
            {
                name: 'historepo_start_full_analysis',
                description: `Start a full repository analysis in the background.

This runs asynchronously and returns a job_id for polling.
Use historepo_check_job_status to monitor progress.
Analysis includes:
- Indexing all commits with SCIP
- Building dependency graphs
- Detecting breaking changes
- Calculating stability metrics`,
                inputSchema: {
                    type: 'object',
                    properties: {
                        max_commits: {
                            type: 'integer',
                            description: 'Maximum commits to analyze (default: 100)',
                            default: 100,
                        },
                    },
                },
            },
            {
                name: 'historepo_check_job_status',
                description: `Check the status of a background analysis job.

Returns:
- state: pending, running, completed, failed, timeout
- progress: 0.0 to 1.0
- message: current phase description
- result: analysis results if completed
- error: error message if failed`,
                inputSchema: {
                    type: 'object',
                    properties: {
                        job_id: {
                            type: 'string',
                            description: 'Job ID returned by historepo_start_full_analysis',
                        },
                    },
                    required: ['job_id'],
                },
            },

            // ============== Query Tools ==============
            {
                name: 'get_symbol_evolution',
                description: `Get the complete history of a symbol across commits.

Returns timeline showing:
- When the symbol was created
- All modifications with context
- Breaking changes
- Stability score`,
                inputSchema: {
                    type: 'object',
                    properties: {
                        symbol_name: {
                            type: 'string',
                            description: 'Name of the symbol (class, function, method)',
                        },
                    },
                    required: ['symbol_name'],
                },
            },
            {
                name: 'predict_change_impact',
                description: `Predict the impact of changing a symbol.

Analyzes dependency graph to show:
- Direct dependents that would be affected
- Transitive impact (ripple effects)
- Risk level based on blast radius
- Files that would need updates`,
                inputSchema: {
                    type: 'object',
                    properties: {
                        symbol_name: {
                            type: 'string',
                            description: 'Name of the symbol to analyze',
                        },
                        file_path: {
                            type: 'string',
                            description: 'File path to narrow symbol resolution (optional)',
                        },
                    },
                    required: ['symbol_name'],
                },
            },
            {
                name: 'get_breaking_changes_since',
                description: `Get all potentially breaking changes since a commit.

Useful for:
- Understanding what changed between versions
- Reviewing API changes before release
- Finding unintentional breaking modifications`,
                inputSchema: {
                    type: 'object',
                    properties: {
                        since_commit: {
                            type: 'string',
                            description: 'Starting commit hash or tag (e.g., "v2.0", "abc123")',
                        },
                    },
                    required: ['since_commit'],
                },
            },

            // ============== Sentinel Tools ==============
            {
                name: 'check_zombie_pattern',
                description: `Check if a proposed change reintroduces previously reverted code.

Detects "zombie code" - patterns that were removed/reverted in the past
but are being reintroduced. Helps prevent repeating past mistakes.`,
                inputSchema: {
                    type: 'object',
                    properties: {
                        file_path: {
                            type: 'string',
                            description: 'File being modified',
                        },
                        diff_content: {
                            type: 'string',
                            description: 'Unified diff of the proposed change',
                        },
                    },
                    required: ['file_path'],
                },
            },
            {
                name: 'get_chestertons_fences',
                description: `Get all Chesterton's Fences in a file.

Returns code sections that were added after bug fixes or reverts
and should not be removed without understanding their purpose.`,
                inputSchema: {
                    type: 'object',
                    properties: {
                        file_path: {
                            type: 'string',
                            description: 'Path to the file to analyze',
                        },
                    },
                    required: ['file_path'],
                },
            },
        ],
    };
}

/**
 * Register the Historepo MCP server with VS Code.
 * 
 * This enables Copilot Chat and other AI agents to discover
 * and use Historepo tools.
 */
export function registerMCPServerProvider(context: vscode.ExtensionContext): void {
    log.info('Registering MCP server provider for Copilot integration');

    const serverDefinition = createServerDefinition(context);

    // Check if VS Code has the MCP API available
    // Note: This API may require VS Code Insiders or specific version
    if (vscode.lm && typeof (vscode.lm as any).registerMCPServer === 'function') {
        try {
            const disposable = (vscode.lm as any).registerMCPServer(serverDefinition);
            context.subscriptions.push(disposable);
            log.info('MCP server registered successfully');
        } catch (error) {
            log.warn('Failed to register MCP server:', error);
        }
    } else {
        log.info('MCP server registration API not available (requires VS Code 1.96+ or Insiders)');
        
        // Store the definition for manual registration via settings
        // Users can add this to their mcp.servers settings
        log.debug('MCP server definition available for manual configuration:', serverDefinition);
    }
}

/**
 * Get the MCP server configuration for manual setup.
 * 
 * Returns a configuration object that can be added to
 * VS Code settings under mcp.servers.
 */
export function getMCPServerConfig(context: vscode.ExtensionContext): Record<string, unknown> {
    return {
        'historepo-ai': {
            command: getBundledPythonPath(context),
            args: [getServerScriptPath(context)],
            env: {
                HISTOREPO_AUTO_REPO: '${workspaceFolder}',
            },
        },
    };
}