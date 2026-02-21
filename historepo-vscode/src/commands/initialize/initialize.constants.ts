/**
 * String constants for the `portcullis.initialize` command.
 *
 * Centralised here so that the command implementation and its unit tests
 * always reference the same values — changing a message in one place
 * automatically keeps the assertions in sync.
 */
export const INITIALIZE_MESSAGES = {
    NO_WORKSPACE_ERROR: 'Portcullis requires an open workspace with an initialized git repository.',
    PROGRESS_TITLE: 'Initializing Portcullis...',
    SUCCESS: 'Portcullis initialized successfully!',
    FAILURE_PREFIX: 'Failed to initialize Portcullis',
} as const;

export const INITIALIZE_TELEMETRY = {
    COMMAND_NAME: 'initialize',
    ERROR_NO_WORKSPACE: 'no_workspace',
    EVENT_COMPLETED: 'command_completed',
} as const;
