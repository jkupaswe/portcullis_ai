import {
    CHECK_JOB_STATUS_MESSAGES,
    CHECK_JOB_STATUS_TELEMETRY,
    TERMINAL_STATES,
} from './checkJobStatus.constants';

/**
 * A minimal view of a tracked job required by {@link executeCheckJobStatus}.
 *
 * Keeping this narrow prevents the implementation from coupling to the full
 * `TrackedJob` type and makes it straightforward to stub in tests.
 */
export interface JobSnapshot {
    /** Unique job identifier. */
    id: string;
    /** Current status containing the state, progress fraction, and optional message. */
    status: {
        /** String state value (e.g. `"completed"`, `"running"`, `"failed"`). */
        state: string;
        /** Progress expressed as a fraction from 0.0 to 1.0. */
        progress: number;
        /** Optional human-readable progress message. */
        message?: string;
    };
}

/**
 * Dependencies injected into {@link executeCheckJobStatus}.
 *
 * All VS Code interactions are expressed as plain function signatures so the
 * command body can be exercised in unit tests without a VS Code host process.
 */
export interface CheckJobStatusDeps {
    /**
     * Returns all known jobs (active and terminal).
     * Maps to `jobManager.getAllJobs()` in production.
     */
    getAllJobs: () => JobSnapshot[];
    /**
     * Telemetry hook called once at command entry.
     * Maps to `telemetry.commandExecuted(commandName)` in production.
     */
    telemetry: {
        commandExecuted: (commandName: string) => void;
    };
    /**
     * Displays a transient information notification to the user.
     * Maps to `vscode.window.showInformationMessage` in production.
     */
    showInformationMessage: (message: string) => void;
}

/**
 * Pure implementation of the `portcullis.checkJobStatus` command.
 *
 * Retrieves all tracked jobs from the job manager and reports the current
 * state to the user:
 * - If no jobs exist, informs the user there are no jobs.
 * - If all jobs have reached a terminal state (`completed`, `failed`,
 *   `timeout`, or `cancelled`), reports the state and message of the most
 *   recently added job.
 * - If one or more jobs are still active, reports the progress percentage and
 *   message of the first active job.
 *
 * All VS Code interactions are provided through {@link CheckJobStatusDeps} so
 * the function is fully testable without a running VS Code host.
 *
 * @param deps - Injected dependencies; in production these wrap the real
 *   `vscode.window.*` and service instances, in tests they are plain stubs.
 */
export function executeCheckJobStatus(deps: CheckJobStatusDeps): void {
    const { getAllJobs, telemetry, showInformationMessage } = deps;

    telemetry.commandExecuted(CHECK_JOB_STATUS_TELEMETRY.COMMAND_NAME);

    const jobs = getAllJobs();

    if (jobs.length === 0) {
        showInformationMessage(CHECK_JOB_STATUS_MESSAGES.NO_JOBS);
        return;
    }

    const activeJobs = jobs.filter(
        (j) => !(TERMINAL_STATES as readonly string[]).includes(j.status.state)
    );

    if (activeJobs.length === 0) {
        const lastJob = jobs[jobs.length - 1];
        showInformationMessage(
            `Last analysis: ${lastJob.status.state} - ${lastJob.status.message ?? CHECK_JOB_STATUS_MESSAGES.NO_DETAILS_FALLBACK}`
        );
    } else {
        const job = activeJobs[0];
        const percent = Math.round(job.status.progress * 100);
        showInformationMessage(
            `Analysis in progress: ${percent}% - ${job.status.message ?? CHECK_JOB_STATUS_MESSAGES.RUNNING_FALLBACK}`
        );
    }
}
