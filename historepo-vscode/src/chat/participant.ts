/**
 * Chat Participant for GitHub Copilot integration.
 * Enables @portcullis mentions in Copilot Chat.
 */
import * as vscode from "vscode";
import { PortcullisMCPClient } from "../mcp/client";
import { MCPLifecycleManager } from "../mcp/lifecycle";
import { Logger } from "../utils/logger";
import { JobManager } from '../jobs/jobManager';
import { telemetry } from '../telemetry';
import { getWorkspaceEditTracker } from '../extension';

const PARTICIPANT_ID = "portcullis.participant";

/**
 * Attempt to detect the Copilot model being used.
 * Uses VS Code's language model API to query available models.
 */
async function detectCopilotModel(): Promise<string> {
  try {
    // Try to get available language models from VS Code
    const models = await vscode.lm.selectChatModels({
      vendor: 'copilot'
    });

    if (models && models.length > 0) {
      // Return the first model's ID (usually the selected one)
      const model = models[0];
      return model.id || model.family || 'copilot-unknown';
    }

    // Fallback: check VS Code settings for model preference
    const config = vscode.workspace.getConfiguration('github.copilot');
    const preferredModel = config.get<string>('chat.model');
    if (preferredModel) {
      return preferredModel;
    }
  } catch {
    // API might not be available or permission denied
  }

  return 'unknown';
}

function getWorkspaceRoot(): string | undefined {
  const workspaceFolders = vscode.workspace.workspaceFolders;
  if (workspaceFolders && workspaceFolders.length > 0) {
    return workspaceFolders[0].uri.fsPath;
  }
  return undefined;
}

export function registerChatParticipant(
  context: vscode.ExtensionContext,
  mcpClient: PortcullisMCPClient,
  lifecycleManager: MCPLifecycleManager,
  jobManager: JobManager,
  logger: Logger
): vscode.Disposable {
  const handler: vscode.ChatRequestHandler = async (
    request: vscode.ChatRequest,
    _context: vscode.ChatContext,
    stream: vscode.ChatResponseStream,
    token: vscode.CancellationToken
  ): Promise<vscode.ChatResult> => {
    const startTime = Date.now();

    // Set Copilot context for telemetry tracking
    // We know this is invoked via @portcullis chat participant
    telemetry.setCopilotContext({
      agentMode: 'portcullis-participant',
      invocationSource: 'chat_participant',
      // Model detection: try to infer from VS Code's language model API
      model: await detectCopilotModel()
    });

    telemetry.chatParticipantInvoked(request.prompt.length, request.command);

    // Record chat interaction for Copilot edit correlation
    const editTracker = getWorkspaceEditTracker();
    if (editTracker) {
      editTracker.recordChatInteraction();
    }

    // Auto-connect if not already connected
    if (!mcpClient.isConnected()) {
      const workspaceRoot = getWorkspaceRoot();
      if (!workspaceRoot) {
        stream.markdown(
          "⚠️ No workspace folder open. Please open a Git repository first."
        );
        return { metadata: { command: "" } };
      }

      stream.markdown("🔌 Connecting to Portcullis backend...\n\n");

      try {
        await lifecycleManager.start(workspaceRoot);
      } catch (error) {
        logger.error("Failed to start MCP server from chat", error);
        stream.markdown(
          `❌ Failed to connect: ${
            error instanceof Error ? error.message : "Unknown error"
          }\n\nTry running \`Portcullis: Initialize\` from the command palette.`
        );
        return { metadata: { command: "" } };
      }

      // Verify connection succeeded
      if (!mcpClient.isConnected()) {
        stream.markdown(
          "❌ Failed to connect to Portcullis backend. Try running `Portcullis: Initialize` from the command palette."
        );
        return { metadata: { command: "" } };
      }

      stream.markdown("✅ Connected!\n\n");
    }

    const command = request.command;

    try {
      switch (command) {
        case "safety": {
          stream.markdown("🔍 Running safety check...\n\n");
          const editor = vscode.window.activeTextEditor;
          if (!editor) {
            stream.markdown("No active file to check. Open a file first.");
            break;
          }
          const result = await mcpClient.quickSafetyCheck(
            editor.document.uri.fsPath
          );
          stream.markdown(result);
          break;
        }

        case "why": {
          stream.markdown("🔎 Analyzing code history...\n\n");
          const editor = vscode.window.activeTextEditor;
          if (!editor) {
            stream.markdown("No active file to analyze. Open a file first.");
            break;
          }
          const result = await mcpClient.whyDoesThisExist(
            editor.document.uri.fsPath
          );
          stream.markdown(result);
          break;
        }

        case "history": {
          const symbolName = request.prompt.trim();
          if (!symbolName) {
            stream.markdown(
              "Please provide a symbol name: `@portcullis /history MyFunction`"
            );
            break;
          }
          stream.markdown(`📜 Getting history for \`${symbolName}\`...\n\n`);
          const result = await mcpClient.getSymbolEvolution(symbolName);
          stream.markdown(result);
          break;
        }

        case "analyze": {
          stream.markdown('🚀 Starting full repository analysis...\n\n');
            const jobId = await jobManager.startFullAnalysis(100);
            stream.markdown(`Analysis started! Job ID: \`${jobId}\`\n\nUse \`Portcullis: Check Job Status\` to monitor progress.`);
            break;
        }

        case "status": {
          stream.markdown("📊 Checking server status...\n\n");
          const status = await mcpClient.getServerStatus();
          stream.markdown(status);
          break;
        }

        case "jobs": {
          stream.markdown("🔄 Refreshing job statuses...\n\n");
          await jobManager.refreshAllJobStatuses();
          const allJobs = jobManager.getAllJobs();
          const activeJobs = jobManager.getActiveJobs();

          if (allJobs.length === 0) {
            stream.markdown("No analysis jobs found. Use `/analyze` to start one.");
          } else {
            stream.markdown(`## Job Status\n\n`);
            stream.markdown(`**Active Jobs:** ${activeJobs.length}\n`);
            stream.markdown(`**Total Jobs:** ${allJobs.length}\n\n`);

            if (activeJobs.length > 0) {
              stream.markdown("### Active Jobs\n\n");
              for (const job of activeJobs) {
                const percent = Math.round(job.status.progress * 100);
                stream.markdown(`- **${job.type}** (${job.id.slice(0, 8)}): ${percent}% - ${job.status.message || 'Running...'}\n`);
              }
            }

            const recentJobs = jobManager.getRecentJobs(3);
            if (recentJobs.length > 0) {
              stream.markdown("\n### Recent Completed Jobs\n\n");
              for (const job of recentJobs) {
                stream.markdown(`- **${job.type}** (${job.id.slice(0, 8)}): ${job.status.state}\n`);
              }
            }
          }
          break;
        }

        case "cancel": {
          const activeJobs = jobManager.getActiveJobs();
          if (activeJobs.length === 0) {
            stream.markdown("ℹ️ No active analysis jobs to cancel.");
          } else {
            stream.markdown(`🛑 Cancelling ${activeJobs.length} active job(s)...\n\n`);
            for (const job of activeJobs) {
              try {
                await jobManager.cancelJob(job.id);
                stream.markdown(`✅ Cancelled job \`${job.id.slice(0, 8)}\` (${job.type})\n`);
              } catch (error) {
                stream.markdown(`❌ Failed to cancel job \`${job.id.slice(0, 8)}\`: ${error instanceof Error ? error.message : 'Unknown error'}\n`);
              }
            }
          }
          break;
        }

        default: {
          // No command - use the prompt for general questions
          const prompt = request.prompt.trim();
          if (!prompt) {
            stream.markdown(`## Portcullis Commands

| Command | Description |
|---------|-------------|
| \`@portcullis /safety\` | Check if current file is safe to modify |
| \`@portcullis /why\` | Understand why code exists (Chesterton's Fence) |
| \`@portcullis /history <symbol>\` | View symbol evolution history |
| \`@portcullis /analyze\` | Start full repository analysis |
| \`@portcullis /status\` | Check backend connection status |
| \`@portcullis /jobs\` | Refresh and show analysis job statuses |
| \`@portcullis /cancel\` | Cancel running analysis job |

**Examples:**
- \`@portcullis is it safe to remove this function?\`
- \`@portcullis /history processData\`
- \`@portcullis /cancel\`
`);
          } else {
            // Handle natural language queries
            stream.markdown(`Processing: "${prompt}"\n\n`);

            const editor = vscode.window.activeTextEditor;

            // Try to determine intent and call appropriate tool
            if (
              prompt.toLowerCase().includes("safe") ||
              prompt.toLowerCase().includes("risk")
            ) {
              if (editor) {
                stream.markdown("🔍 Running safety check...\n\n");
                const result = await mcpClient.quickSafetyCheck(
                  editor.document.uri.fsPath
                );
                stream.markdown(result);
              } else {
                stream.markdown("No active file. Open a file and try again.");
              }
            } else if (
              prompt.toLowerCase().includes("why") ||
              prompt.toLowerCase().includes("exist")
            ) {
              if (editor) {
                stream.markdown("🔎 Analyzing code history...\n\n");
                const result = await mcpClient.whyDoesThisExist(
                  editor.document.uri.fsPath
                );
                stream.markdown(result);
              } else {
                stream.markdown("No active file. Open a file and try again.");
              }
            } else if (
              prompt.toLowerCase().includes("history") ||
              prompt.toLowerCase().includes("evolution")
            ) {
              // Try to extract a symbol name from the prompt
              const words = prompt.split(/\s+/);
              const symbolName = words.find(
                (w) => /^[A-Z][a-zA-Z0-9_]*$/.test(w) || w.includes("(")
              );
              if (symbolName) {
                stream.markdown(
                  `📜 Getting history for \`${symbolName}\`...\n\n`
                );
                const result = await mcpClient.getSymbolEvolution(
                  symbolName.replace("()", "")
                );
                stream.markdown(result);
              } else {
                stream.markdown(
                  "Please specify a symbol name: `@portcullis /history MyFunction`"
                );
              }
            } else {
              stream.markdown(`I can help with:
- **Safety checks**: "is it safe to modify this?"
- **Code history**: "why does this code exist?"
- **Symbol evolution**: "/history SymbolName"

Try being more specific or use a slash command.`);
            }
          }
        }
      }
    } catch (error) {
      logger.error("Chat participant error:", error);
      telemetry.error("chat_participant_error", command ?? "no_command");
      stream.markdown(
        `\n\n❌ Error: ${
          error instanceof Error ? error.message : "Unknown error"
        }`
      );
    }

    telemetry.chatResponseSent(command ?? "general", Date.now() - startTime);
    return { metadata: { command: command ?? "" } };
  };

  const participant = vscode.chat.createChatParticipant(
    PARTICIPANT_ID,
    handler
  );
  participant.iconPath = vscode.Uri.joinPath(
    context.extensionUri,
    "resources",
    "icons",
    "portcullis.png"
  );

  return participant;
}
