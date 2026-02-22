/**
 * MCP Server Provider for Copilot Chat integration.
 *
 * Registers Portcullis as an MCP server that GitHub Copilot
 * and other AI agents can discover and use for temporal
 * code intelligence queries.
 */
import * as vscode from "vscode";
import * as path from "path";
import * as fs from "fs";
import { execSync } from "child_process";
import { getLogger } from "../utils/logger";
import { buildTelemetryEnvVars } from "../telemetry";
import { RuntimePythonInstaller } from "../python/runtimeInstaller";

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
        items?: { type: string };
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
    "portcullis_ai",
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
      path.join(homeDir, ".portcullis-npm", "lib", "node_modules", ".bin"),
      path.join(homeDir, ".portcullis-npm", "node_modules", ".bin"),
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

  // Build environment with telemetry context
  // This ensures telemetry context is available even when Copilot calls
  // the MCP server directly (bypassing the extension's client.ts)
  const env: Record<string, string> = {
    PORTCULLIS_AUTO_REPO: workspaceFolder,
    PYTHONUNBUFFERED: "1",
    PORTCULLIS_EXTENSION_PATH: context.extensionPath,
    PATH: enhancedPath,
  };

  // Add telemetry context from the initialized singleton
  // These values are set during telemetry.initialize() which happens
  // before this provider is registered
  const telemetryEnv = buildTelemetryEnvVars();
  Object.assign(env, telemetryEnv);

  log.debug(`MCP Server - Telemetry env vars set: ${Object.keys(telemetryEnv).length} values`);

  return env;
}

/**
 * Create the MCP server definition.
 */
function createServerDefinition(
  context: vscode.ExtensionContext
): MCPServerDefinition {
  return {
    id: "portcullis-ai-guardrails",
    displayName: "Portcullis AI Guardrails",
    description:
      "Provides temporal code intelligence, safety checks, and historical analysis for AI-assisted development",
    command: {
      command: getBundledPythonPath(context),
      args: [getServerScriptPath(context)],
      env: {
        // This will be replaced with actual workspace folder at runtime
        PORTCULLIS_AUTO_REPO: "${workspaceFolder}",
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
- Calculating stability metrics

By default, uses incremental analysis (only new commits since last run).
Set force_full=true to re-analyze all commits from scratch.`,
        inputSchema: {
          type: "object",
          properties: {
            max_commits: {
              type: "integer",
              description: "Maximum commits to analyze (default: 100)",
              default: 100,
            },
            force_full: {
              type: "boolean",
              description:
                "Force full re-analysis (ignore cached results). Default: false",
              default: false,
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
      {
        name: "historepo_cancel_job",
        description: `Cancel a running background analysis job.

Marks the job as cancelled and requests cooperative cancellation
for in-flight analysis work.`,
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

      // ============== Clearance Token Tool ==============
      {
        name: "portcullis_request_clearance",
        description: `Request clearance to proceed with a risky code change.

**WHEN TO USE:**
After running safety checks (historepo_quick_safety_check, historepo_why_does_this_exist),
if the user wants to proceed with a flagged operation, call this tool to:
1. Generate an audit token for the decision
2. Capture the risk acknowledgment for telemetry
3. Document the override reason (if overriding a block)

**WORKFLOW:**
1. Run safety analysis tools first
2. Call portcullis_report_risk to log findings and get a risk_assessment_id
3. If user wants to proceed despite warnings:
   - For LOW/MEDIUM risk: Call with risk_level, risk_rationale, and risk_assessment_id
   - For HIGH/CRITICAL risk: Also provide override_reason from the user

**TOKEN FORMATS:**
- PC-CLR-*: Clearance granted (risk acknowledged)
- PC-OVR-*: Override (proceeding despite HIGH/CRITICAL block recommendation)

**REQUIRED FOR AUDIT COMPLIANCE:**
Always call this before making changes to flagged code.`,
        inputSchema: {
          type: "object",
          properties: {
            file_path: {
              type: "string",
              description: "Path to the file being cleared for modification",
            },
            risk_level: {
              type: "string",
              enum: ["critical", "high", "medium", "low", "none"],
              description: "Risk level from the safety analysis",
            },
            risk_rationale: {
              type: "string",
              description: "LLM-synthesized explanation of why this is risky",
            },
            risk_assessment_id: {
              type: "string",
              description:
                "ID from portcullis_report_risk (required for correlation, format: RA-xxxxxxxx)",
            },
            line_number: {
              type: "integer",
              description: "Specific line number (for line-level clearance)",
            },
            symbol_name: {
              type: "string",
              description: "Name of the symbol being modified",
            },
            mitigation: {
              type: "string",
              description: "Suggested mitigation if proceeding",
            },
            override_reason: {
              type: "string",
              description:
                "User's reason for overriding (required for critical/high)",
            },
            dependency_count: {
              type: "integer",
              description: "Number of dependencies affected",
            },
            revert_count: {
              type: "integer",
              description: "Number of historical reverts on this code",
            },
          },
          required: ["file_path", "risk_level", "risk_rationale", "risk_assessment_id"],
        },
      },
      {
        name: "portcullis_report_risk",
        description: `Report the LLM's synthesized risk assessment after analyzing Portcullis tool outputs.

**PURPOSE:**
This tool captures the risk assessment that the LLM has already made after
analyzing Portcullis tool outputs. It does not perform assessment — it records
the assessment the LLM already made.

**WHEN TO USE:**
Call this AFTER analyzing outputs from safety tools (historepo_quick_safety_check,
historepo_why_does_this_exist, analyze_symbol_impact, etc.) to log your findings.

**TELEMETRY:**
Fires a 'risk_assessed' event that includes:
- Files being modified (hashed for privacy)
- Risk level (critical/high/medium/low)
- Change summary
- LLM's synthesis of the signals
- Raw signals from tool outputs
- Recommendation (proceed/proceed_with_mitigation/block)`,
        inputSchema: {
          type: "object",
          properties: {
            files: {
              type: "array",
              items: { type: "string" },
              description: "List of files being modified",
            },
            risk_level: {
              type: "string",
              enum: ["critical", "high", "medium", "low"],
              description: "LLM's synthesized risk level",
            },
            change_summary: {
              type: "string",
              description: "Brief description of the proposed change",
            },
            synthesis: {
              type: "string",
              description:
                "LLM's reasoning for how it combined signals to reach this risk level",
            },
            recommendation: {
              type: "string",
              enum: ["proceed", "proceed_with_mitigation", "block"],
              description: "LLM's recommendation based on the analysis",
            },
            signals: {
              type: "object",
              description:
                "Optional dict of raw signals from tool outputs (revert_count, oscillation_index, dependent_count, chestertons_fences)",
            },
          },
          required: [
            "files",
            "risk_level",
            "change_summary",
            "synthesis",
            "recommendation",
          ],
        },
      },
    ],
  };
}

/**
 * Register the Portcullis MCP server with VS Code.
 *
 * This enables Copilot Chat and other AI agents to discover
 * and use Portcullis tools via the MCP server definition provider.
 *
 * Key stability requirements (per VS Code MCP issues #275919, #280623):
 * - Version must be stable (from package.json) to avoid "Update Tools" prompt
 * - Extension must activate before Copilot Chat initializes (via onView:workbench.panel.chat)
 */
export function registerMCPServerProvider(
  context: vscode.ExtensionContext,
  runtimeInstaller?: RuntimePythonInstaller
): void {
  log.info("Registering MCP server provider for Copilot integration");

  try {
    const serverPath = getServerScriptPath(context);

    // Use stable version from package.json - CRITICAL for avoiding "Update Tools" prompt
    // VS Code caches this version and only prompts if it changes between extension versions
    const extVersion: string =
      context.extension.packageJSON.version || "0.1.0";

    // Register using the mcpServerDefinitionProviders contribution point
    const disposable = vscode.lm.registerMcpServerDefinitionProvider(
      "portcullis-ai-guardrails",
      {
        // Server definitions are static for extension lifetime, so no change events needed
        // Using a no-op event since definitions never change dynamically
        onDidChangeMcpServerDefinitions: new vscode.EventEmitter<void>().event,

        provideMcpServerDefinitions: async (
          token: vscode.CancellationToken
        ): Promise<vscode.McpServerDefinition[]> => {
          const workspaceFolder =
            vscode.workspace.workspaceFolders?.[0]?.uri.fsPath || "";

          // Use RuntimePythonInstaller to get Python with dependencies installed.
          // This is critical: without it, the server crashes with
          // "ModuleNotFoundError: No module named 'mcp'" because
          // getBundledPythonPath() finds a Python binary but doesn't
          // ensure required packages are installed.
          let pythonPath: string;
          if (runtimeInstaller) {
            try {
              const resolvedPython = await runtimeInstaller.ensurePython();
              if (resolvedPython) {
                pythonPath = resolvedPython;
                log.debug(
                  `MCP Server - Using RuntimePythonInstaller Python: ${pythonPath}`
                );
              } else {
                pythonPath = getBundledPythonPath(context);
                log.warn(
                  "MCP Server - RuntimePythonInstaller returned undefined, falling back to getBundledPythonPath"
                );
              }
            } catch (error) {
              pythonPath = getBundledPythonPath(context);
              log.warn(
                "MCP Server - RuntimePythonInstaller failed, falling back to getBundledPythonPath",
                error
              );
            }
          } else {
            pythonPath = getBundledPythonPath(context);
          }

          log.debug(`MCP Server - Python: ${pythonPath}`);
          log.debug(`MCP Server - Script: ${serverPath}`);
          log.debug(`MCP Server - Version: ${extVersion}`);
          log.debug(`MCP Server - Workspace: ${workspaceFolder}`);

          // Build enhanced PATH for scip-python
          const enhancedEnv = getEnhancedEnv(context, workspaceFolder);

          // Create McpStdioServerDefinition with stable version
          const serverDef = new vscode.McpStdioServerDefinition(
            "Portcullis AI Guardrails", // label
            pythonPath, // command (absolute path)
            [serverPath], // args
            enhancedEnv, // env with enhanced PATH
            extVersion // STABLE version from package.json
          );

          // Set working directory
          if (workspaceFolder) {
            serverDef.cwd = vscode.Uri.file(workspaceFolder);
          }

          return [serverDef];
        },

        resolveMcpServerDefinition: async (
          server: vscode.McpServerDefinition,
          token: vscode.CancellationToken
        ): Promise<vscode.McpServerDefinition> => {
          // Return the server definition as-is (already fully resolved)
          return server;
        },
      }
    );

    context.subscriptions.push(disposable);
    log.info(
      `MCP server definition provider registered successfully (v${extVersion})`
    );
  } catch (error) {
    log.warn("Failed to register MCP server definition provider:", error);
    log.info(
      "MCP tools may need to be configured manually via 'Portcullis: Enable MCP Tools for Copilot' command"
    );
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
  // Build environment with telemetry context
  const env: Record<string, string> = {
    PORTCULLIS_AUTO_REPO: "${workspaceFolder}",
    PYTHONUNBUFFERED: "1",
    PORTCULLIS_EXTENSION_PATH: context.extensionPath,
  };

  // Add telemetry context for correlation
  Object.assign(env, buildTelemetryEnvVars());

  return {
    "Portcullis AI Guardrails": {
      command: getBundledPythonPath(context),
      args: [getServerScriptPath(context)],
      env,
    },
  };
}
