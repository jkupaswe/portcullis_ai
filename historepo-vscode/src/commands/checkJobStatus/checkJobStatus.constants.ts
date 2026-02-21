/**
 * String constants for the `portcullis.checkJobStatus` command.
 *
 * Centralised here so that the command implementation and its unit tests
 * always reference the same values — changing a message in one place
 * automatically keeps the assertions in sync.
 */
export const CHECK_JOB_STATUS_MESSAGES = {
    NO_JOBS: 'No analysis jobs found.',
    NO_DETAILS_FALLBACK: 'No details',
    RUNNING_FALLBACK: 'Running...',
} as const;

export const CHECK_JOB_STATUS_TELEMETRY = {
    COMMAND_NAME: 'check_job_status',
} as const;

/** Job states that are considered terminal (no longer active). */
export const TERMINAL_STATES = ['completed', 'failed', 'timeout', 'cancelled'] as const;
