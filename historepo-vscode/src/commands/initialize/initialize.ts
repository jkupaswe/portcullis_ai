import { MCPLifecycleManager } from '../../mcp/lifecycle';
import { Logger } from '../../utils/logger';
import { INITIALIZE_MESSAGES, INITIALIZE_TELEMETRY } from './initialize.constants';

/**
 * Dependencies injected into {@link executeInitialize}.
 *
 * All VS Code interactions are expressed as plain function signatures so the
 * command body can be exercised in unit tests without a VS Code host process.
 */
export interface InitializeDeps {
    /** Returns the absolute path of the git workspace root, or `undefined` if no folder is open. */
    getGitWorkspaceRoot: () => string | undefined;
    /** Subset of {@link MCPLifecycleManager} needed to start the backend server. */
    lifecycleManager: Pick<MCPLifecycleManager, 'start'>;
    /** Returns `true` when the Copilot agent instruction file already exists at `root`. */
    agentFileExists: (root: string) => boolean;
    /** Signals Copilot to reload agent instruction files. Called only when the agent file exists. */
    refreshCopilotAgents: () => Promise<void>;
    /** Logger used for structured error/info output and showing the output channel. */
    logger: Pick<Logger, 'error' | 'info' | 'show'>;
    /** Telemetry hooks for command usage and outcomes. */
    telemetry: {
        commandExecuted: (commandName: string) => void;
        capture: (eventName: string, payload: Record<string, unknown>) => void;
        error: (errorType: string, commandName?: string) => void;
    };
    /** Displays a modal-style error notification to the user (maps to `vscode.window.showErrorMessage`). */
    showErrorMessage: (message: string) => void;
    /** Displays a transient information notification to the user (maps to `vscode.window.showInformationMessage`). */
    showInformationMessage: (message: string) => void;
    /** Runs a task inside a progress notification (maps to `vscode.window.withProgress`). */
    withProgress: (options: unknown, task: () => Promise<void>) => Promise<void>;
}

/**
 * Pure implementation of the `portcullis.initialize` command.
 *
 * Resolves the workspace root, starts the MCP lifecycle server inside a
 * progress notification, and optionally refreshes Copilot agents when the
 * agent instruction file is present. All VS Code interactions are provided
 * through {@link InitializeDeps} so the function is fully testable without
 * a running VS Code host.
 *
 * @param deps - Injected dependencies; in production these wrap the real
 *   `vscode.window.*` and service instances, in tests they are plain stubs.
 * @returns A promise that resolves when the command has finished (either
 *   successfully or after showing an error message on failure).
 */
export async function executeInitialize(deps: InitializeDeps): Promise<void> {
    const {
        getGitWorkspaceRoot,
        lifecycleManager,
        agentFileExists,
        refreshCopilotAgents,
        logger,
        telemetry,
        showErrorMessage,
        showInformationMessage,
        withProgress,
    } = deps;

    const startTime = Date.now();
    telemetry.commandExecuted(INITIALIZE_TELEMETRY.COMMAND_NAME);

    const workspaceRoot = getGitWorkspaceRoot();
    if (!workspaceRoot) {
        showErrorMessage(INITIALIZE_MESSAGES.NO_WORKSPACE_ERROR);
        telemetry.error(INITIALIZE_TELEMETRY.ERROR_NO_WORKSPACE, INITIALIZE_TELEMETRY.COMMAND_NAME);
        return;
    }

    try {
        await withProgress(
            {
                location: 15 /* Notification */,
                title: INITIALIZE_MESSAGES.PROGRESS_TITLE,
                cancellable: false,
            },
            async () => {
                await lifecycleManager.start(workspaceRoot);
            }
        );

        if (agentFileExists(workspaceRoot)) {
            await refreshCopilotAgents();
        }

        telemetry.capture(INITIALIZE_TELEMETRY.EVENT_COMPLETED, {
            command_name: INITIALIZE_TELEMETRY.COMMAND_NAME,
            duration_ms: Date.now() - startTime,
            success: true,
        });
        showInformationMessage(INITIALIZE_MESSAGES.SUCCESS);
    } catch (error) {
        logger.error(INITIALIZE_MESSAGES.FAILURE_PREFIX, error);
        telemetry.capture(INITIALIZE_TELEMETRY.EVENT_COMPLETED, {
            command_name: INITIALIZE_TELEMETRY.COMMAND_NAME,
            duration_ms: Date.now() - startTime,
            success: false,
            error_type: error instanceof Error ? error.name : 'unknown',
        });
        showErrorMessage(
            `${INITIALIZE_MESSAGES.FAILURE_PREFIX}: ${error instanceof Error ? error.message : 'Unknown error'}`
        );
    }
}
