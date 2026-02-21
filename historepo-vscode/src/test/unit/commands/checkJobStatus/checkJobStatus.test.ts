import { describe, it, expect, vi, beforeEach } from 'vitest';
import {
    executeCheckJobStatus,
    CheckJobStatusDeps,
    JobSnapshot,
} from '../../../../commands/checkJobStatus/checkJobStatus';
import { CHECK_JOB_STATUS_MESSAGES } from '../../../../commands/checkJobStatus/checkJobStatus.constants';

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function makeJob(
    state: string,
    progress = 0,
    message?: string
): JobSnapshot {
    return { id: `job-${Math.random()}`, status: { state, progress, message } };
}

function makeDeps(
    jobs: JobSnapshot[],
    overrides: Partial<CheckJobStatusDeps> = {}
): CheckJobStatusDeps {
    return {
        getAllJobs: vi.fn().mockReturnValue(jobs),
        telemetry: { commandExecuted: vi.fn() },
        showInformationMessage: vi.fn(),
        ...overrides,
    };
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('executeCheckJobStatus', () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    // Test 1 — No jobs at all
    it('shows "No analysis jobs found." when there are no jobs', () => {
        const deps = makeDeps([]);

        executeCheckJobStatus(deps);

        expect(deps.showInformationMessage).toHaveBeenCalledOnce();
        expect(deps.showInformationMessage).toHaveBeenCalledWith(CHECK_JOB_STATUS_MESSAGES.NO_JOBS);
    });

    // Test 2 — All jobs terminal (completed)
    it('shows last job state and message when all jobs are terminal', () => {
        const job = makeJob('completed', 1, 'Analysis done');
        const deps = makeDeps([job]);

        executeCheckJobStatus(deps);

        expect(deps.showInformationMessage).toHaveBeenCalledOnce();
        expect(deps.showInformationMessage).toHaveBeenCalledWith(
            `Last analysis: completed - Analysis done`
        );
    });

    // Test 3 — All jobs terminal, last job has no message
    it('falls back to "No details" when all jobs are terminal and last job has no message', () => {
        const job = makeJob('failed', 0);
        const deps = makeDeps([job]);

        executeCheckJobStatus(deps);

        expect(deps.showInformationMessage).toHaveBeenCalledWith(
            `Last analysis: failed - ${CHECK_JOB_STATUS_MESSAGES.NO_DETAILS_FALLBACK}`
        );
    });

    // Test 4 — One active job with message
    it('shows progress percentage and message for an active job', () => {
        const job = makeJob('running', 0.7, 'Analyzing commits...');
        const deps = makeDeps([job]);

        executeCheckJobStatus(deps);

        expect(deps.showInformationMessage).toHaveBeenCalledWith(
            'Analysis in progress: 70% - Analyzing commits...'
        );
    });

    // Test 5 — One active job with no message
    it('falls back to "Running..." when an active job has no message', () => {
        const job = makeJob('running', 0.3);
        const deps = makeDeps([job]);

        executeCheckJobStatus(deps);

        expect(deps.showInformationMessage).toHaveBeenCalledWith(
            `Analysis in progress: 30% - ${CHECK_JOB_STATUS_MESSAGES.RUNNING_FALLBACK}`
        );
    });

    // Test 6 — Active job at exactly 45%
    it('rounds and displays 45% when job progress is 0.45', () => {
        const job = makeJob('running', 0.45, 'Processing');
        const deps = makeDeps([job]);

        executeCheckJobStatus(deps);

        expect(deps.showInformationMessage).toHaveBeenCalledWith(
            expect.stringContaining('45%')
        );
    });

    // Test 7 — Multiple jobs; first active is picked, not the terminal one
    it('reports the first active job when both terminal and active jobs exist', () => {
        const terminal = makeJob('completed', 1, 'Done');
        const active = makeJob('running', 0.5, 'Still going');
        const deps = makeDeps([terminal, active]);

        executeCheckJobStatus(deps);

        expect(deps.showInformationMessage).toHaveBeenCalledWith(
            'Analysis in progress: 50% - Still going'
        );
    });

    // Test 8 — Multiple active jobs; first one is reported
    it('reports the first active job when multiple active jobs exist', () => {
        const first = makeJob('running', 0.2, 'First job');
        const second = makeJob('running', 0.8, 'Second job');
        const deps = makeDeps([first, second]);

        executeCheckJobStatus(deps);

        expect(deps.showInformationMessage).toHaveBeenCalledOnce();
        expect(deps.showInformationMessage).toHaveBeenCalledWith(
            'Analysis in progress: 20% - First job'
        );
    });

    // Test 9 — All four terminal states are treated as non-active
    it.each(['completed', 'failed', 'timeout', 'cancelled'])(
        'treats "%s" as a terminal state',
        (state) => {
            const job = makeJob(state, 1, 'Done');
            const deps = makeDeps([job]);

            executeCheckJobStatus(deps);

            expect(deps.showInformationMessage).toHaveBeenCalledWith(
                expect.stringContaining(`Last analysis: ${state}`)
            );
        }
    );

    // Test 10 — Telemetry is always called
    it('always calls telemetry.commandExecuted with "check_job_status"', () => {
        const deps = makeDeps([]);

        executeCheckJobStatus(deps);

        expect(deps.telemetry.commandExecuted).toHaveBeenCalledOnce();
        expect(deps.telemetry.commandExecuted).toHaveBeenCalledWith('check_job_status');
    });
});
