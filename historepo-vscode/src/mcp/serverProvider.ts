/**
 * MCP Server Provider for Copilot Chat integration.
 *
 * Registers Historepo as an MCP server that GitHub Copilot
 * and other AI agents can discover and use for temporal
 * code intelligence queries.
 */
import * as vscode from "vscode";
import * as path from "path";
import * as fs from "fs";
import { execSync } from "child_process";
import { getLogger } from "../utils/logger";

const log = getLogger();

// Minimum required Python version
const MIN_PYTHON_VERSION = [3, 10];

// Python candidates to check
const PYTHON_CANDIDATES =
  process.platform === "win32"
    ? ["python", "python3", "py -3"]
    : ["python3", "python", "/usr/bin/python3", "/usr/local/bin/python3"];

/**
 * Tool definition for MCP server.
 */
interface MCPToolDefinition {
  name: string;
  description: string;
  inputSchema: {
    type: string;
    properties: Record<
      string,
      {
        type: string;
        description?: string;
        default?: unknown;
        enum?: string[];
      }
    >;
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
 * Get the path to a suitable Python interpreter.
 *
 * Priority:
 * 1. Bundled Python (if it exists)
 * 2. System Python 3.10+
 * 3. Fallback to "python3" and hope for the best
 */
function getBundledPythonPath(context: vscode.ExtensionContext): string {
  const platform = process.platform;
  const pythonBin = platform === "win32" ? "python.exe" : "python3";

  // 1. Check for bundled Python first
  const bundledPath = path.join(
    context.extensionPath,
    "bundled",
    "python",
    "bin",
    pythonBin
  );

  if (fs.existsSync(bundledPath)) {
    log.debug(`Using bundled Python: ${bundledPath}`);
    return bundledPath;
  }

  // 2. Check for .venv next to run_server.py (development mode)
  const serverPath = getServerScriptPath(context);
  const serverDir = path.dirname(serverPath);
  const venvPython =
    platform === "win32"
      ? path.join(serverDir, ".venv", "Scripts", "python.exe")
      : path.join(serverDir, ".venv", "bin", "python");

  if (fs.existsSync(venvPython)) {
    log.debug(`Using development venv: ${venvPython}`);
    return venvPython;
  }

  // 3. Find suitable system Python
  for (const candidate of PYTHON_CANDIDATES) {
    try {
      const versionOutput = execSync(`${candidate} --version`, {
        encoding: "utf-8",
        stdio: ["pipe", "pipe", "pipe"],
        timeout: 5000,
      }).trim();

      // Parse version (e.g., "Python 3.12.1")
      const match = versionOutput.match(/Python\s+(\d+)\.(\d+)\.(\d+)/i);
      if (match) {
        const major = parseInt(match[1], 10);
        const minor = parseInt(match[2], 10);

        if (
          major > MIN_PYTHON_VERSION[0] ||
          (major === MIN_PYTHON_VERSION[0] && minor >= MIN_PYTHON_VERSION[1])
        ) {
          // Get the actual path
          const pythonPath = execSync(
            `${candidate} -c "import sys; print(sys.executable)"`,
            {
              encoding: "utf-8",
              stdio: ["pipe", "pipe", "pipe"],
              timeout: 5000,
            }
          ).trim();

          log.debug(`Using system Python ${major}.${minor}: ${pythonPath}`);
          return pythonPath;
        }
      }
    } catch {
      // Candidate not available, try next
    }
  }

  // 4. Fallback - return python3 and let the error be more obvious
  log.warn("No suitable Python found, falling back to 'python3'");
  return platform === "win32" ? "python" : "python3";
}

/**
 * Get the path to the MCP server script.
 */
function getServerScriptPath(context: vscode.ExtensionContext): string {
  return path.join(
    context.extensionPath,
    "bundled",
    "historepo_ai",
    "run_server.py"
  );
}

/**
 * Get environment variables with enhanced PATH for scip-python.
 */
function getEnhancedEnv(
  context: vscode.ExtensionContext,
  workspaceFolder: string
): Record<string, string> {
  const existingPath = process.env.PATH || "";
  const homeDir = process.env.HOME || process.env.USERPROFILE || "";
  const separator = process.platform === "win32" ? ";" : ":";

  const additionalPaths: string[] = [];

  // Include npm global bin
  try {
    const npmBin = execSync("npm bin -g", {
      stdio: "pipe",
      encoding: "utf-8",
      timeout: 5000,
    }).trim();
    if (npmBin && fs.existsSync(npmBin)) {
      additionalPaths.push(npmBin);
    }
  } catch {
    // ignore
  }

  if (homeDir) {
    // Add paths where scip-python might be installed
    const potentialPaths = [
      path.join(homeDir, ".historepo-npm", "lib", "node_modules", ".bin"),
      path.join(homeDir, ".historepo-npm", "node_modules", ".bin"),
      path.join(homeDir, ".npm-global", "bin"),
      path.join(homeDir, ".local", "bin"),
    ];

    for (const p of potentialPaths) {
      if (fs.existsSync(p)) {
        additionalPaths.push(p);
      }
    }
  }

  const enhancedPath =
    additionalPaths.length > 0
      ? [...additionalPaths, existingPath].join(separator)
      : existingPath;

  return {
    HISTOREPO_AUTO_REPO: workspaceFolder,
    PYTHONUNBUFFERED: "1",
    HISTOREPO_EXTENSION_PATH: context.extensionPath,
    PATH: enhancedPath,
  };
}

/**
 * Create the MCP server definition.
 */
function createServerDefinition(
  context: vscode.ExtensionContext
): MCPServerDefinition {
  return {
    id: "historepo-ai",
    displayName: "Historepo Temporal Intelligence",
    description:
      "Provides temporal code intelligence, safety checks, and historical analysis for AI-assisted development",
    command: {
      command: getBundledPythonPath(context),
      args: [getServerScriptPath(context)],
      env: {
        // This will be replaced with actual workspace folder at runtime
        HISTOREPO_AUTO_REPO: "${workspaceFolder}",
      },
    },
    tools: [
      // ============== Core Safety Tools ==============
      {
        name: "historepo_quick_safety_check",
        description: `Check if a code change is safe based on historical patterns.

Use this BEFORE modifying any code to assess risk. Returns:
- Risk level (low/medium/high/critical)
- Historical context about the code
- Warnings if code has been reverted before
- Recommendations for safe modification`,
        inputSchema: {
          type: "object",
          properties: {
            file_path: {
              type: "string",
              description: "Path to the file being modified",
            },
            symbol_name: {
              type: "string",
              description:
                "Name of the function/class/method being modified (optional)",
            },
            proposed_change: {
              type: "string",
              description:
                "Brief description of the proposed change (optional)",
            },
          },
          required: ["file_path"],
        },
      },
      {
        name: "historepo_why_does_this_exist",
        description: `Chesterton's Fence - understand WHY code exists before removing it.

ALWAYS use this before deleting or significantly modifying code that seems
"unused" or "unnecessary". Returns:
- When the code was added and by whom
- What bug/incident prompted it
- Whether removal was attempted before
- Risk assessment for removal`,
        inputSchema: {
          type: "object",
          properties: {
            file_path: {
              type: "string",
              description: "Path to the file containing the code",
            },
            symbol_name: {
              type: "string",
              description: "Function, class, or variable name",
            },
            line_range: {
              type: "string",
              description: 'Line range (e.g., "45-60") if no symbol name',
            },
          },
          required: ["file_path"],
        },
      },

      // ============== Analysis Tools ==============
      {
        name: "historepo_start_full_analysis",
        description: `Start a full repository analysis in the background.

This runs asynchronously and returns a job_id for polling.
Use historepo_check_job_status to monitor progress.
Analysis includes:
- Indexing all commits with SCIP
- Building dependency graphs
- Detecting breaking changes
- Calculating stability metrics`,
        inputSchema: {
          type: "object",
          properties: {
            max_commits: {
              type: "integer",
              description: "Maximum commits to analyze (default: 100)",
              default: 100,
            },
          },
        },
      },
      {
        name: "historepo_check_job_status",
        description: `Check the status of a background analysis job.

Returns:
- state: pending, running, completed, failed, timeout
- progress: 0.0 to 1.0
- message: current phase description
- result: analysis results if completed
- error: error message if failed`,
        inputSchema: {
          type: "object",
          properties: {
            job_id: {
              type: "string",
              description: "Job ID returned by historepo_start_full_analysis",
            },
          },
          required: ["job_id"],
        },
      },

      // ============== Query Tools ==============
      {
        name: "get_symbol_evolution",
        description: `Get the complete history of a symbol across commits.

Returns timeline showing:
- When the symbol was created
- All modifications with context
- Breaking changes
- Stability score`,
        inputSchema: {
          type: "object",
          properties: {
            symbol_name: {
              type: "string",
              description: "Name of the symbol (class, function, method)",
            },
          },
          required: ["symbol_name"],
        },
      },
      {
        name: "predict_change_impact",
        description: `Predict the impact of changing a symbol.

Analyzes dependency graph to show:
- Direct dependents that would be affected
- Transitive impact (ripple effects)
- Risk level based on blast radius
- Files that would need updates`,
        inputSchema: {
          type: "object",
          properties: {
            symbol_name: {
              type: "string",
              description: "Name of the symbol to analyze",
            },
            file_path: {
              type: "string",
              description: "File path to narrow symbol resolution (optional)",
            },
          },
          required: ["symbol_name"],
        },
      },
      {
        name: "get_breaking_changes_since",
        description: `Get all potentially breaking changes since a commit.

Useful for:
- Understanding what changed between versions
- Reviewing API changes before release
- Finding unintentional breaking modifications`,
        inputSchema: {
          type: "object",
          properties: {
            since_commit: {
              type: "string",
              description:
                'Starting commit hash or tag (e.g., "v2.0", "abc123")',
            },
          },
          required: ["since_commit"],
        },
      },

      // ============== Sentinel Tools ==============
      {
        name: "check_zombie_pattern",
        description: `Check if a proposed change reintroduces previously reverted code.

Detects "zombie code" - patterns that were removed/reverted in the past
but are being reintroduced. Helps prevent repeating past mistakes.`,
        inputSchema: {
          type: "object",
          properties: {
            file_path: {
              type: "string",
              description: "File being modified",
            },
            diff_content: {
              type: "string",
              description: "Unified diff of the proposed change",
            },
          },
          required: ["file_path"],
        },
      },
      {
        name: "get_chestertons_fences",
        description: `Get all Chesterton's Fences in a file.

Returns code sections that were added after bug fixes or reverts
and should not be removed without understanding their purpose.`,
        inputSchema: {
          type: "object",
          properties: {
            file_path: {
              type: "string",
              description: "Path to the file to analyze",
            },
          },
          required: ["file_path"],
        },
      },
    ],
  };
}

/**
 * Register the Historepo MCP server with VS Code.
 *
 * This enables Copilot Chat and other AI agents to discover
 * and use Historepo tools via the MCP server definition provider.
 */
export function registerMCPServerProvider(
  context: vscode.ExtensionContext
): void {
  log.info("Registering MCP server provider for Copilot integration");

  // Register the MCP server definition provider (declared in package.json mcpServerDefinitionProviders)
  // This is the standard way to expose MCP servers to VS Code/Copilot
  const provider: vscode.McpServerDefinitionProvider = {
    provideMcpServerDefinitions: async (
      token: vscode.CancellationToken
    ): Promise<vscode.McpServerDefinition[]> => {
      const pythonPath = getBundledPythonPath(context);
      const serverPath = getServerScriptPath(context);
      const workspaceFolder =
        vscode.workspace.workspaceFolders?.[0]?.uri.fsPath || "";

      log.debug(`MCP Server - Python: ${pythonPath}`);
      log.debug(`MCP Server - Script: ${serverPath}`);
      log.debug(`MCP Server - Workspace: ${workspaceFolder}`);

      // Build enhanced PATH for scip-python
      const enhancedEnv = getEnhancedEnv(context, workspaceFolder);

      // Use the McpStdioServerDefinition class
      const serverDef = new vscode.McpStdioServerDefinition(
        "Historepo Temporal Intelligence", // label
        pythonPath, // command
        [serverPath], // args
        enhancedEnv, // env with enhanced PATH
        "0.1.0" // version
      );

      // Set working directory
      if (workspaceFolder) {
        serverDef.cwd = vscode.Uri.file(workspaceFolder);
      }

      return [serverDef];
    },
  };

  try {
    // Register using the mcpServerDefinitionProviders contribution point
    const disposable = vscode.lm.registerMcpServerDefinitionProvider(
      "historepo-ai", // Must match the id in package.json mcpServerDefinitionProviders
      provider
    );
    context.subscriptions.push(disposable);
    log.info("MCP server definition provider registered successfully");

    // Auto-configure MCP server in VS Code settings for immediate availability
    autoConfigureMCPServer(context);
  } catch (error) {
    log.warn("Failed to register MCP server definition provider:", error);
    log.info(
      "MCP tools may need to be configured manually in VS Code settings"
    );
    // Still try to auto-configure even if provider registration fails
    autoConfigureMCPServer(context);
  }
}

/**
 * Auto-configure the MCP server in VS Code settings.
 *
 * This ensures the Historepo MCP server is enabled without
 * requiring manual user configuration.
 */
async function autoConfigureMCPServer(
  context: vscode.ExtensionContext
): Promise<void> {
  try {
    const pythonPath = getBundledPythonPath(context);
    const serverPath = getServerScriptPath(context);
    const workspaceFolder =
      vscode.workspace.workspaceFolders?.[0]?.uri.fsPath || "";

    const config = vscode.workspace.getConfiguration();

    // Check if MCP servers configuration exists
    const mcpServers = config.get<Record<string, unknown>>("mcp.servers") || {};

    // Check if Historepo is already configured
    if (!mcpServers["historepo-ai"]) {
      const enhancedEnv = getEnhancedEnv(context, workspaceFolder);

      const historepoConfig = {
        command: pythonPath,
        args: [serverPath],
        env: enhancedEnv,
      };

      // Update the configuration
      const updatedServers = {
        ...mcpServers,
        "historepo-ai": historepoConfig,
      };

      await config.update(
        "mcp.servers",
        updatedServers,
        vscode.ConfigurationTarget.Global
      );

      log.info("Historepo MCP server auto-configured in VS Code settings");
    } else {
      log.debug("Historepo MCP server already configured in settings");
    }

    // Also ensure the server is enabled (not disabled)
    const disabledServers =
      config.get<string[]>("mcp.disabledServers") || [];
    if (disabledServers.includes("historepo-ai")) {
      const updatedDisabled = disabledServers.filter(
        (s) => s !== "historepo-ai"
      );
      await config.update(
        "mcp.disabledServers",
        updatedDisabled,
        vscode.ConfigurationTarget.Global
      );
      log.info("Historepo MCP server enabled (removed from disabled list)");
    }
  } catch (error) {
    log.warn("Failed to auto-configure MCP server:", error);
    // Non-fatal - user can still use the extension, just needs manual config
  }
}

/**
 * Get the MCP server configuration for manual setup.
 *
 * Returns a configuration object that can be added to
 * VS Code settings under mcp.servers.
 */
export function getMCPServerConfig(
  context: vscode.ExtensionContext
): Record<string, unknown> {
  return {
    "historepo-ai": {
      command: getBundledPythonPath(context),
      args: [getServerScriptPath(context)],
      env: {
        HISTOREPO_AUTO_REPO: "${workspaceFolder}",
        PYTHONUNBUFFERED: "1",
        HISTOREPO_EXTENSION_PATH: context.extensionPath,
      },
    },
  };
}
