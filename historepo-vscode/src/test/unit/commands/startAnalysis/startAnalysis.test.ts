import { describe, it, expect, vi, beforeEach } from 'vitest';
import { executeStartAnalysis, StartAnalysisDeps } from '../../../../commands/startAnalysis/startAnalysis';
import { START_ANALYSIS_MESSAGES } from '../../../../commands/startAnalysis/startAnalysis.constants';

function makeStartAnalysisDeps(overrides: Partial<StartAnalysisDeps> = {}): StartAnalysisDeps {
    return {
        mcpClient: { isConnected: vi.fn().mockReturnValue(true) } as StartAnalysisDeps['mcpClient'],
        jobManager: { startFullAnalysis: vi.fn().mockResolvedValue(undefined) } as StartAnalysisDeps['jobManager'],
        getConfig: vi.fn().mockReturnValue({ maxCommitsToAnalyze: 100 }),
        logger: { error: vi.fn() } as StartAnalysisDeps['logger'],
        telemetry: {
            commandExecuted: vi.fn(),
            error: vi.fn(),
        },
        showWarningMessage: vi.fn(),
        showErrorMessage: vi.fn(),
        executeCommand: vi.fn(),
        ...overrides,
    };
}

describe('executeStartAnalysis', () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    // 1. Happy path — client connected
    it('calls startFullAnalysis and telemetry when client is connected', async () => {
        const deps = makeStartAnalysisDeps();
        await executeStartAnalysis(deps);
        expect(deps.telemetry.commandExecuted).toHaveBeenCalledWith('start_analysis');
        expect(deps.jobManager.startFullAnalysis).toHaveBeenCalledWith(100);
    });

    // 2. Error path — client not connected, user clicks "Cancel"
    it('shows warning and does not call startFullAnalysis when user cancels', async () => {
        const deps = makeStartAnalysisDeps({
            mcpClient: { isConnected: vi.fn().mockReturnValue(false) },
            showWarningMessage: vi.fn().mockResolvedValue('Cancel'),
        });
        await executeStartAnalysis(deps);
        expect(deps.telemetry.commandExecuted).toHaveBeenCalledWith('start_analysis');
        expect(deps.showWarningMessage).toHaveBeenCalledWith(
            START_ANALYSIS_MESSAGES.NOT_CONNECTED,
            'Initialize',
            'Cancel'
        );
        expect(deps.jobManager.startFullAnalysis).not.toHaveBeenCalled();
    });

    // 3. Happy path — client not connected, user clicks "Initialize", connect succeeds
    it('executes initialize and calls startFullAnalysis when user chooses Initialize and client connects', async () => {
        const deps = makeStartAnalysisDeps({
            mcpClient: { isConnected: vi.fn()
                .mockReturnValueOnce(false)
                .mockReturnValueOnce(true) },
            showWarningMessage: vi.fn().mockResolvedValue('Initialize'),
            executeCommand: vi.fn().mockResolvedValue(undefined),
        });
        await executeStartAnalysis(deps);
        expect(deps.telemetry.commandExecuted).toHaveBeenCalledWith('start_analysis');
        expect(deps.showWarningMessage).toHaveBeenCalledWith(
            START_ANALYSIS_MESSAGES.NOT_CONNECTED,
            'Initialize',
            'Cancel'
        );
        expect(deps.executeCommand).toHaveBeenCalledWith('portcullis.initialize');
        expect(deps.jobManager.startFullAnalysis).toHaveBeenCalledWith(100);
    });

    // 4. Error path — client not connected, user clicks "Initialize", still not connected after
    it('executes initialize and does not call startFullAnalysis if client still not connected', async () => {
        const deps = makeStartAnalysisDeps({
            mcpClient: { isConnected: vi.fn().mockReturnValue(false) },
            showWarningMessage: vi.fn().mockResolvedValue('Initialize'),
            executeCommand: vi.fn().mockResolvedValue(undefined),
        });
        await executeStartAnalysis(deps);
        expect(deps.telemetry.commandExecuted).toHaveBeenCalledWith('start_analysis');
        expect(deps.showWarningMessage).toHaveBeenCalledWith(
            START_ANALYSIS_MESSAGES.NOT_CONNECTED,
            'Initialize',
            'Cancel'
        );
        expect(deps.executeCommand).toHaveBeenCalledWith('portcullis.initialize');
        expect(deps.jobManager.startFullAnalysis).not.toHaveBeenCalled();
    });

    // 5. Error path — jobManager.startFullAnalysis throws
    it('shows error message and logs when startFullAnalysis throws', async () => {
        const thrownError = new Error('analysis failed');
        const deps = makeStartAnalysisDeps({
            jobManager: { startFullAnalysis: vi.fn().mockRejectedValue(thrownError) },
        });
        await executeStartAnalysis(deps);
        expect(deps.telemetry.commandExecuted).toHaveBeenCalledWith('start_analysis');
        expect(deps.showErrorMessage).toHaveBeenCalledWith(
            `Failed to start analysis: ${thrownError.message}`
        );
        expect(deps.logger.error).toHaveBeenCalledWith('Failed to start analysis', thrownError);
    });
});
