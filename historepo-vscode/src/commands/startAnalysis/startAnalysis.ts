import { START_ANALYSIS_MESSAGES } from './startAnalysis.constants';

/**
 * Dependencies injected into {@link executeStartAnalysis}.
 *
 * All VS Code interactions are expressed as plain function signatures so the
 * command body can be exercised in unit tests without a VS Code host process.
 */
export interface StartAnalysisDeps {
    /** Checks if the MCP client is currently connected. */
    mcpClient: { isConnected: () => boolean };
    /** Starts a full analysis job for the given number of commits. */
    jobManager: { startFullAnalysis: (maxCommits: number) => Promise<void> };
    /** Returns the config object containing maxCommitsToAnalyze. */
    getConfig: () => { maxCommitsToAnalyze: number };
    /** Logger used for error output. */
    logger: { error: (msg: string, err: unknown) => void };
    /** Telemetry hooks for command usage and outcomes. */
    telemetry: {
        /** Called when the command is executed. */
        commandExecuted: (commandName: string) => void;
        /** Called when an error occurs. */
        error: (event: string, commandName: string) => void;
    };
    /** Displays a warning notification to the user (maps to `vscode.window.showWarningMessage`). */
    showWarningMessage: (message: string, ...buttons: string[]) => Promise<string | undefined>;
    /** Displays an error notification to the user (maps to `vscode.window.showErrorMessage`). */
    showErrorMessage: (message: string) => void;
    /** Executes a VS Code command (maps to `vscode.commands.executeCommand`). */
    executeCommand: (commandName: string) => Promise<void>;
}

/**
 * Pure implementation of the `portcullis.startAnalysis` command.
 *
 * Checks if the MCP client is connected. If not, prompts the user to initialize.
 * If the user chooses "Initialize", executes the initialize command and checks
 * connection again. If connected, starts a full analysis job for the configured
 * number of commits. Errors are logged and shown to the user.
 *
 * All VS Code interactions are provided through {@link StartAnalysisDeps} so the
 * function is fully testable without a running VS Code host.
 *
 * @param deps - Injected dependencies; in production these wrap the real
 *   `vscode.window.*` and service instances, in tests they are plain stubs.
 * @returns A promise that resolves when the command has finished (either
 *   successfully or after showing an error message on failure).
 */
export async function executeStartAnalysis(deps: StartAnalysisDeps): Promise<void> {
    deps.telemetry.commandExecuted('start_analysis');

    if (!deps.mcpClient.isConnected()) {
        const action = await deps.showWarningMessage(
            START_ANALYSIS_MESSAGES.NOT_CONNECTED,
            'Initialize',
            'Cancel'
        );
        if (action === 'Initialize') {
            await deps.executeCommand('portcullis.initialize');
            if (!deps.mcpClient.isConnected()) {
                return;
            }
        } else {
            return;
        }
    }

    try {
        const config = deps.getConfig();
        await deps.jobManager.startFullAnalysis(config.maxCommitsToAnalyze);
    } catch (error) {
        deps.logger.error('Failed to start analysis', error);
        deps.showErrorMessage(
            `${START_ANALYSIS_MESSAGES.ERROR} ${error instanceof Error ? error.message : 'Unknown error'}`
        );
    }
}
