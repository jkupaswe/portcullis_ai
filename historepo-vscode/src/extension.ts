import * as vscode from "vscode";
import { PortcullisMCPClient, MCPDisconnectContext } from "./mcp/client";
import { MCPLifecycleManager } from "./mcp/lifecycle";
import { JobManager } from "./jobs/jobManager";
import { MCPStatusBar } from "./statusBar/mcpStatus";
import { JobProgressStatusBar } from "./statusBar/jobProgress";
import { registerCommands } from "./commands";
import { ContextManager, CONTEXT_KEYS } from "./utils/context";
import { Logger } from "./utils/logger";
import { getConfig } from "./utils/config";
import { JobStatusTreeProvider } from "./views/jobStatusProvider";
import { registerChatParticipant } from "./chat/participant";
import { registerMCPServerProvider } from "./mcp/serverProvider";
import { RuntimePythonInstaller } from "./python/runtimeInstaller";
import {
  isCursorIDE,
  setupCursorIntegration,
  needsAgentSetup,
  promptUnifiedSetup,
} from "./utils/agentSetup";
import { telemetry } from "./telemetry";
import { WorkspaceEditTracker } from "./tracking";

let mcpClient: PortcullisMCPClient | undefined;
let lifecycleManager: MCPLifecycleManager | undefined;
let jobManager: JobManager | undefined;
let mcpStatusBar: MCPStatusBar | undefined;
let jobProgressStatusBar: JobProgressStatusBar | undefined;
let logger: Logger | undefined;
let workspaceEditTracker: WorkspaceEditTracker | undefined;

export async function activate(
  context: vscode.ExtensionContext
): Promise<void> {
  // IMMEDIATE VISIBLE FEEDBACK
  console.log("🏰 PORTCULLIS: activate() function called!");

  try {
    logger = new Logger("Portcullis");
    logger.info("Activating Portcullis extension...");

    // Initialize telemetry early (respects VS Code telemetry consent)
    await telemetry.initialize(context);

    // Initialize workspace edit tracker for Copilot edit detection
    workspaceEditTracker = new WorkspaceEditTracker();
    context.subscriptions.push(workspaceEditTracker);
    logger.info("Workspace edit tracker initialized");

    const contextManager = new ContextManager();
    context.subscriptions.push(contextManager);

    mcpStatusBar = new MCPStatusBar();
    jobProgressStatusBar = new JobProgressStatusBar();
    context.subscriptions.push(mcpStatusBar, jobProgressStatusBar);

    mcpClient = new PortcullisMCPClient(logger);

    // Create a shared RuntimePythonInstaller so that both the lifecycle
    // manager (our own MCP client) and the Copilot MCP server provider
    // use the same Python with dependencies installed.
    const runtimeInstaller = new RuntimePythonInstaller(context, logger);

    lifecycleManager = new MCPLifecycleManager(context, mcpClient, logger, runtimeInstaller);
    context.subscriptions.push(lifecycleManager);

    jobManager = new JobManager(mcpClient, logger);
    context.subscriptions.push(jobManager);

    const chatParticipant = registerChatParticipant(
      context,
      mcpClient,
      lifecycleManager,
      jobManager,
      logger
    );
    context.subscriptions.push(chatParticipant);

    // Register MCP Server Provider for Copilot tool discovery.
    // Pass the shared runtimeInstaller so it uses Python with deps installed.
    registerMCPServerProvider(context, runtimeInstaller);

    // Register TreeView providers
    const jobStatusProvider = new JobStatusTreeProvider(jobManager);
    context.subscriptions.push(
      vscode.window.registerTreeDataProvider(
        "portcullis.jobs",
        jobStatusProvider
      )
    );
    context.subscriptions.push(jobStatusProvider);

    // Wire up status bar updates
    mcpClient.onStatusChange((status) => {
      mcpStatusBar?.update(status);
      contextManager.setContext(
        CONTEXT_KEYS.MCP_CONNECTED,
        status === "connected"
      );
      contextManager.setContext(
        CONTEXT_KEYS.INITIALIZED,
        status === "connected"
      );

      // Track MCP connection events
      // Note: Disconnects are tracked via onDisconnectWithContext for detailed telemetry
      if (status === "connected") {
        telemetry.mcpConnection("connected");
      } else if (status === "error") {
        telemetry.mcpConnection("failed", "connection_error");
      }
      // 'disconnected' status is handled by onDisconnectWithContext below
    });

    // Wire up detailed disconnect telemetry
    mcpClient.onDisconnectWithContext((context: MCPDisconnectContext) => {
      telemetry.mcpDisconnectedWithContext(context);
      logger?.info(
        `MCP disconnected: reason=${context.reason}, intentional=${context.wasIntentional}, ` +
        `exitCode=${context.exitCode ?? 'N/A'}, signal=${context.signal ?? 'N/A'}, ` +
        `duration=${context.connectionDurationMs ?? 'N/A'}ms`
      );
    });

    jobManager.onJobUpdate((job) => {
      jobProgressStatusBar?.update(job);
      const hasActiveJobs = (jobManager?.getActiveJobs().length ?? 0) > 0;
      contextManager.setContext(CONTEXT_KEYS.HAS_ACTIVE_JOBS, hasActiveJobs);
    });

    jobManager.onJobComplete((job) => {
      // Note: Status bar already updated by onJobUpdate which fires before onJobComplete
      // This handler only handles completion-specific logic (notifications, context)

      if (job.status.state === "completed") {
        vscode.window.showInformationMessage(
          `Portcullis: ${
            job.status.message || "repository"
          }.`
        );
        contextManager.setContext(CONTEXT_KEYS.HAS_ANALYSIS, true);
      } else if (job.status.state === "failed") {
        vscode.window.showErrorMessage(
          `Portcullis: ${job.status.error || "Unknown error"}`
        );
      } else if (job.status.state === "cancelled") {
        vscode.window.showInformationMessage(
          `Portcullis: Analysis cancelled.`
        );
      }
      const hasActiveJobs = (jobManager?.getActiveJobs().length ?? 0) > 0;
      contextManager.setContext(CONTEXT_KEYS.HAS_ACTIVE_JOBS, hasActiveJobs);
    });

    registerCommands(context, {
      mcpClient,
      lifecycleManager,
      jobManager,
      logger,
      contextManager,
    });

    // Set initial context - extension is now initialized even without MCP connection
    contextManager.setContext(CONTEXT_KEYS.INITIALIZED, true);

    const workspaceRoot = getWorkspaceRoot();
    if (workspaceRoot) {
      const config = getConfig();

      // Cursor IDE: Auto-setup MCP config immediately (no prompt) for seamless integration
      // This ensures the MCP server is available right after extension install
      if (isCursorIDE()) {
        logger.info("Cursor IDE detected - auto-configuring MCP server...");
        try {
          const cursorResult = await setupCursorIntegration(context, workspaceRoot, {
            setupMCP: true,       // Always setup MCP - critical for Cursor
            setupRules: false,    // Don't auto-create .cursorrules (prompt for this)
            updateGitignore: true,
          });
          if (cursorResult.success) {
            logger.info(`Cursor MCP auto-config: ${cursorResult.messages.join('; ')}`);

            // Show first-run notification for Cursor users (only once)
            const hasShownCursorMCPNotice = context.globalState.get<boolean>('portcullis.cursor.mcpNoticeShown');
            if (!hasShownCursorMCPNotice) {
              await context.globalState.update('portcullis.cursor.mcpNoticeShown', true);

              // Delay slightly to not overwhelm user on first load
              setTimeout(() => {
                vscode.window.showInformationMessage(
                  'Portcullis: Portcullis MCP server configured! If tools are not available, go to Cursor Settings → MCP and enable "portcullis-ai-guardrails".',
                  'Open Settings',
                  'Got it'
                ).then(choice => {
                  if (choice === 'Open Settings') {
                    vscode.commands.executeCommand('workbench.action.openSettings', 'mcp');
                  }
                });
              }, 2000);
            }
          } else {
            logger.warn(`Cursor MCP auto-config partial failure: ${cursorResult.messages.join('; ')}`);
          }
        } catch (err) {
          logger.warn("Failed to auto-configure Cursor MCP", err);
        }
      }

      try {
        logger.info(`Connecting to MCP server for workspace: ${workspaceRoot}`);
        await lifecycleManager.start(workspaceRoot);

        // Prompt user to enable agent integration for this repository
        // Uses unified prompt that handles both Copilot and Cursor
        const needs = needsAgentSetup(context, workspaceRoot);
        if (needs.copilot || needs.cursor) {
          // Use setImmediate to not block extension activation
          setImmediate(async () => {
            try {
              await promptUnifiedSetup(context, workspaceRoot);
            } catch (err) {
              logger?.warn("Failed to prompt for agent setup", err);
            }
          });
        }

        // Auto-start analysis (in a separate try-catch so server failures don't conflate with analysis failures)
        if (config.autoStartAnalysis && mcpClient.isConnected()) {
          try {
            logger.info("Auto-starting analysis...");
            await jobManager.startFullAnalysis(config.maxCommitsToAnalyze);
          } catch (analysisError) {
            // Analysis failed but MCP server is still working - log warning instead of error
            logger.warn("Auto-start analysis failed (extension will still work)", analysisError);
            telemetry.error("auto_analysis_failed", "activation");

            // Show a non-blocking warning that explains the situation
            const errorMessage = analysisError instanceof Error ? analysisError.message : String(analysisError);
            vscode.window.showWarningMessage(
              "Portcullis: Auto-analysis could not start. You can manually trigger analysis later.",
              { detail: errorMessage.substring(0, 100), modal: false },
              "View Logs"
            ).then(choice => {
              if (choice === "View Logs") {
                logger?.show();
              }
            });
            // Don't rethrow - analysis failure shouldn't prevent extension from working
          }
        }
      } catch (error) {
        logger.error("Failed to start MCP server on activation", error);

        // Capture detailed telemetry for MCP server start failure
        const errorObj = error instanceof Error ? error : new Error(String(error));
        telemetry.mcpServerStartFailed({
          phase: "unknown",
          errorMessage: errorObj.message,
          errorName: errorObj.name,
          errorStack: errorObj.stack,
          workspaceRoot: workspaceRoot,
        });

        const choice = await vscode.window.showErrorMessage(
          "Portcullis: Failed to start the analysis server. The extension will have limited functionality.",
          "View Logs",
          "Retry",
          "Dismiss"
        );

        if (choice === "View Logs") {
          logger.show();
        } else if (choice === "Retry") {
          try {
            await lifecycleManager.start(workspaceRoot);
          } catch (retryError) {
            logger.error("Retry failed", retryError);
            const retryErrorObj = retryError instanceof Error ? retryError : new Error(String(retryError));
            telemetry.mcpServerStartFailed({
              phase: "unknown",
              errorMessage: retryErrorObj.message,
              errorName: retryErrorObj.name,
              errorStack: retryErrorObj.stack,
              workspaceRoot: workspaceRoot,
            });
            vscode.window.showErrorMessage(
              "Portcullis: Retry failed. Check the Output panel for more details."
            );
          }
        }
        // Don't throw - extension should still work, just without MCP
      }
    }

    logger.info("Portcullis extension activated successfully!");
    vscode.window.showInformationMessage("Portcullis: Extension activated successfully!");
  } catch (error) {
    console.error("🏰 PORTCULLIS: Activation failed!", error);
    logger?.error("Extension activation failed, running in degraded mode", error);
    telemetry.error("activation_failed", "extension");
    vscode.window.showWarningMessage(
      "Portcullis: Extension loaded with limited functionality. Check the Output panel for more details.",
      "View Logs"
    ).then((choice) => {
      if (choice === "View Logs") {
        logger?.show();
      }
    });
    // Don't throw - let extension load in degraded mode
  }
}

export async function deactivate(): Promise<void> {
  logger?.info("Deactivating Portcullis extension...");

  if (lifecycleManager) {
    await lifecycleManager.stop();
  }

  logger?.info("Portcullis extension deactivated");
}

function getWorkspaceRoot(): string | undefined {
  const workspaceFolders = vscode.workspace.workspaceFolders;
  if (workspaceFolders && workspaceFolders.length > 0) {
    return workspaceFolders[0].uri.fsPath;
  }
  return undefined;
}

export function getMCPClient(): PortcullisMCPClient | undefined {
  return mcpClient;
}

export function getJobManager(): JobManager | undefined {
  return jobManager;
}

export function getLogger(): Logger | undefined {
  return logger;
}

export function getWorkspaceEditTracker(): WorkspaceEditTracker | undefined {
  return workspaceEditTracker;
}
