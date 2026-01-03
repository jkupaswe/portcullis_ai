/**
 * Chat Participant for GitHub Copilot integration.
 * Enables @historepo mentions in Copilot Chat.
 */
import * as vscode from "vscode";
import { HistorepoMCPClient } from "../mcp/client";
import { MCPLifecycleManager } from "../mcp/lifecycle";
import { Logger } from "../utils/logger";
import { JobManager } from '../jobs/jobManager';

const PARTICIPANT_ID = "historepo.participant";

function getWorkspaceRoot(): string | undefined {
  const workspaceFolders = vscode.workspace.workspaceFolders;
  if (workspaceFolders && workspaceFolders.length > 0) {
    return workspaceFolders[0].uri.fsPath;
  }
  return undefined;
}

export function registerChatParticipant(
  context: vscode.ExtensionContext,
  mcpClient: HistorepoMCPClient,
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
    // Auto-connect if not already connected
    if (!mcpClient.isConnected()) {
      const workspaceRoot = getWorkspaceRoot();
      if (!workspaceRoot) {
        stream.markdown(
          "⚠️ No workspace folder open. Please open a Git repository first."
        );
        return { metadata: { command: "" } };
      }

      stream.markdown("🔌 Connecting to Historepo backend...\n\n");

      try {
        await lifecycleManager.start(workspaceRoot);
      } catch (error) {
        logger.error("Failed to start MCP server from chat", error);
        stream.markdown(
          `❌ Failed to connect: ${
            error instanceof Error ? error.message : "Unknown error"
          }\n\nTry running \`Historepo: Initialize\` from the command palette.`
        );
        return { metadata: { command: "" } };
      }

      // Verify connection succeeded
      if (!mcpClient.isConnected()) {
        stream.markdown(
          "❌ Failed to connect to Historepo backend. Try running `Historepo: Initialize` from the command palette."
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
              "Please provide a symbol name: `@historepo /history MyFunction`"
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
            stream.markdown(`Analysis started! Job ID: \`${jobId}\`\n\nUse \`Historepo: Check Job Status\` to monitor progress.`);
            break;
        }

        case "status": {
          stream.markdown("📊 Checking server status...\n\n");
          const status = await mcpClient.getServerStatus();
          stream.markdown(status);
          break;
        }

        default: {
          // No command - use the prompt for general questions
          const prompt = request.prompt.trim();
          if (!prompt) {
            stream.markdown(`## Historepo Commands

| Command | Description |
|---------|-------------|
| \`@historepo /safety\` | Check if current code is safe to modify |
| \`@historepo /why\` | Understand why code exists |
| \`@historepo /history <symbol>\` | View symbol evolution |
| \`@historepo /analyze\` | Start full analysis |
| \`@historepo /status\` | Check backend status |

**Examples:**
- \`@historepo is it safe to remove this function?\`
- \`@historepo /history processData\`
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
                  "Please specify a symbol name: `@historepo /history MyFunction`"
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
      stream.markdown(
        `\n\n❌ Error: ${
          error instanceof Error ? error.message : "Unknown error"
        }`
      );
    }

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
    "historepo.png"
  );

  return participant;
}
