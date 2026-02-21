import { describe, it, expect, vi, beforeEach } from 'vitest';
import { executeInitialize, InitializeDeps } from '../../../commands/initialize/initialize';
import { INITIALIZE_MESSAGES } from '../../../commands/initialize/initialize.constants';

function makeInitializeDeps(overrides: Partial<InitializeDeps> = {}): InitializeDeps {
    return {
        getGitWorkspaceRoot: vi.fn().mockReturnValue(undefined),
        lifecycleManager: { start: vi.fn().mockResolvedValue(undefined) } as InitializeDeps['lifecycleManager'],
        agentFileExists: vi.fn().mockReturnValue(false),
        refreshCopilotAgents: vi.fn().mockResolvedValue(undefined),
        logger: { error: vi.fn(), info: vi.fn(), show: vi.fn() } as InitializeDeps['logger'],
        telemetry: {
            commandExecuted: vi.fn(),
            capture: vi.fn(),
            error: vi.fn(),
        },
        showErrorMessage: vi.fn(),
        showInformationMessage: vi.fn(),
        withProgress: vi.fn().mockImplementation((_opts: unknown, task: () => Promise<void>) => task()),
        ...overrides,
    };
}

describe('executeInitialize', () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    // Test 1: No workspace open → showErrorMessage with "open workspace"
    it('shows an error message containing "open workspace" when no workspace is open', async () => {
        const deps = makeInitializeDeps({ getGitWorkspaceRoot: vi.fn().mockReturnValue(undefined) });

        await executeInitialize(deps);

        expect(deps.showErrorMessage).toHaveBeenCalledOnce();
        expect(deps.showErrorMessage).toHaveBeenCalledWith(
            INITIALIZE_MESSAGES.NO_WORKSPACE_ERROR
        );
        expect(deps.telemetry.error).toHaveBeenCalledOnce();
        expect(deps.telemetry.commandExecuted).toHaveBeenCalledOnce();
    });

    // Test 2: Happy path — workspace exists, no agent file
    it('shows success message and does not refresh agents when no agent file exists', async () => {
        const deps = makeInitializeDeps({
            getGitWorkspaceRoot: vi.fn().mockReturnValue('/workspace'),
            agentFileExists: vi.fn().mockReturnValue(false),
        });

        await executeInitialize(deps);

        expect(deps.showInformationMessage).toHaveBeenCalledWith(INITIALIZE_MESSAGES.SUCCESS);
        expect(deps.refreshCopilotAgents).not.toHaveBeenCalled();
        expect(deps.telemetry.commandExecuted).toHaveBeenCalled();
        expect(deps.telemetry.capture).toHaveBeenCalled();
    });

    // Test 3: Happy path — workspace exists, agent file present
    it('shows success message and refreshes agents when agent file exists', async () => {
        const deps = makeInitializeDeps({
            getGitWorkspaceRoot: vi.fn().mockReturnValue('/workspace'),
            agentFileExists: vi.fn().mockReturnValue(true),
        });

        await executeInitialize(deps);

        expect(deps.showInformationMessage).toHaveBeenCalledWith(INITIALIZE_MESSAGES.SUCCESS);
        expect(deps.refreshCopilotAgents).toHaveBeenCalledOnce();
        expect(deps.telemetry.commandExecuted).toHaveBeenCalled();
        expect(deps.telemetry.capture).toHaveBeenCalled();
    });

    // Test 4: Error path — lifecycleManager.start rejects
    it('shows error message and logs when lifecycleManager.start throws', async () => {
        const thrownError = new Error('server failed to start');
        const deps = makeInitializeDeps({
            getGitWorkspaceRoot: vi.fn().mockReturnValue('/workspace'),
            lifecycleManager: { start: vi.fn().mockRejectedValue(thrownError) },
        });

        await executeInitialize(deps);

        expect(deps.showErrorMessage).toHaveBeenCalledWith(
            expect.stringContaining(thrownError.message)
        );
        expect(deps.logger.error).toHaveBeenCalled();
        expect(deps.telemetry.commandExecuted).toHaveBeenCalled();
        expect(deps.telemetry.capture).toHaveBeenCalled();
    });
});
