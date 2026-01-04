import * as vscode from "vscode";
import { HistorepoMCPClient } from "./mcp/client";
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

let mcpClient: HistorepoMCPClient | undefined;
let lifecycleManager: MCPLifecycleManager | undefined;
let jobManager: JobManager | undefined;
let mcpStatusBar: MCPStatusBar | undefined;
let jobProgressStatusBar: JobProgressStatusBar | undefined;
let logger: Logger | undefined;

export async function activate(
  context: vscode.ExtensionContext
): Promise<void> {
  // IMMEDIATE VISIBLE FEEDBACK
  console.log("🕰️ HISTOREPO: activate() function called!");

  try {
    logger = new Logger("Historepo");
    logger.info("Activating Historepo extension...");

    const contextManager = new ContextManager();
    context.subscriptions.push(contextManager);

    mcpStatusBar = new MCPStatusBar();
    jobProgressStatusBar = new JobProgressStatusBar();
    context.subscriptions.push(mcpStatusBar, jobProgressStatusBar);

    mcpClient = new HistorepoMCPClient(logger);
    lifecycleManager = new MCPLifecycleManager(context, mcpClient, logger);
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

    // Register MCP Server Provider for Copilot tool discovery
    registerMCPServerProvider(context);

    // Register TreeView providers
    const jobStatusProvider = new JobStatusTreeProvider(jobManager);
    context.subscriptions.push(
      vscode.window.registerTreeDataProvider(
        "historepo.jobs",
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
          `✅ Historepo analysis complete! Analyzed ${
            job.status.message || "repository"
          }.`
        );
        contextManager.setContext(CONTEXT_KEYS.HAS_ANALYSIS, true);
      } else if (job.status.state === "failed") {
        vscode.window.showErrorMessage(
          `❌ Historepo analysis failed: ${job.status.error || "Unknown error"}`
        );
      } else if (job.status.state === "cancelled") {
        vscode.window.showInformationMessage(
          `🛑 Analysis job cancelled.`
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

      try {
        logger.info(`Connecting to MCP server for workspace: ${workspaceRoot}`);
        await lifecycleManager.start(workspaceRoot);

        if (config.autoStartAnalysis && mcpClient.isConnected()) {
          logger.info("Auto-starting analysis...");
          await jobManager.startFullAnalysis(config.maxCommitsToAnalyze);
        }
      } catch (error) {
        logger.error("Failed to start MCP server on activation", error);

        const choice = await vscode.window.showErrorMessage(
          "Historepo failed to start the analysis server. The extension will have limited functionality.",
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
            vscode.window.showErrorMessage(
              "Retry failed. Check the Output panel for details."
            );
          }
        }
        // Don't throw - extension should still work, just without MCP
      }
    }

    logger.info("Historepo extension activated successfully!");
    vscode.window.showInformationMessage("🕰️ Historepo extension activated!");
  } catch (error) {
    console.error("🕰️ HISTOREPO: Activation failed!", error);
    logger?.error("Extension activation failed, running in degraded mode", error);
    vscode.window.showWarningMessage(
      "Historepo loaded with limited functionality. Check the Output panel for details.",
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
  logger?.info("Deactivating Historepo extension...");

  if (lifecycleManager) {
    await lifecycleManager.stop();
  }

  logger?.info("Historepo extension deactivated");
}

function getWorkspaceRoot(): string | undefined {
  const workspaceFolders = vscode.workspace.workspaceFolders;
  if (workspaceFolders && workspaceFolders.length > 0) {
    return workspaceFolders[0].uri.fsPath;
  }
  return undefined;
}

export function getMCPClient(): HistorepoMCPClient | undefined {
  return mcpClient;
}

export function getJobManager(): JobManager | undefined {
  return jobManager;
}

export function getLogger(): Logger | undefined {
  return logger;
}
