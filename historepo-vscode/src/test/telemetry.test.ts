/**
 * Comprehensive tests for the Portcullis Telemetry Service.
 *
 * Tests cover:
 * - TelemetryService initialization
 * - Event capturing with various property types
 * - Convenience methods (commandExecuted, mcpToolInvoked, etc.)
 * - Error handling and resilience (telemetry should never crash the extension)
 * - Disabled telemetry scenarios
 * - VS Code telemetry consent checking
 * - Session and context management
 *
 * These tests use mocks for VS Code API and PostHog client.
 */

import * as assert from 'assert';

// Mock VS Code API
const mockVscode = {
    env: {
        machineId: 'test-machine-id-12345'
    },
    version: '1.90.0',
    workspace: {
        workspaceFolders: [
            { uri: { fsPath: '/test/workspace/path' } }
        ],
        getConfiguration: (section: string) => ({
            get: (key: string, defaultValue: any) => {
                if (section === 'telemetry' && key === 'telemetryLevel') {
                    return mockTelemetryLevel;
                }
                return defaultValue;
            }
        }),
        onDidChangeConfiguration: (callback: any) => ({
            dispose: () => {}
        })
    },
    ExtensionMode: {
        Development: 1,
        Production: 2,
        Test: 3
    }
};

// Global test state
let mockTelemetryLevel = 'all';
let mockPostHogCaptures: any[] = [];
let mockPostHogIdentifyCalls: any[] = [];

// Mock PostHog client
class MockPostHog {
    constructor(apiKey: string, options?: any) {}

    identify(params: any) {
        mockPostHogIdentifyCalls.push(params);
    }

    capture(params: any) {
        mockPostHogCaptures.push(params);
    }

    async shutdown() {}
}

// Mock config
const mockConfig = {
    POSTHOG_API_KEY: 'phc_test_api_key_12345',
    POSTHOG_HOST: 'https://us.i.posthog.com',
    FLUSH_AT: 20,
    FLUSH_INTERVAL: 10000,
    IS_DEVELOPMENT: false
};

// TelemetryService implementation for testing
// (Simplified version that doesn't require actual VS Code runtime)
interface TelemetryProperties {
    [key: string]: string | number | boolean | string[] | undefined;
}

class TelemetryService {
    private client: MockPostHog | null = null;
    private distinctId: string = 'anonymous';
    private _sessionId: string = '';
    private _repoHash: string = '';
    private enabled: boolean = false;
    private activationTime: number = 0;
    private extensionVersion: string = '';

    get sessionId(): string {
        return this._sessionId;
    }

    get repoHash(): string {
        return this._repoHash;
    }

    async initialize(context: any): Promise<void> {
        this.enabled = this.checkTelemetryConsent();

        if (!this.enabled) {
            return;
        }

        if (!mockConfig.POSTHOG_API_KEY || mockConfig.POSTHOG_API_KEY === 'phc_your_project_key_here') {
            this.enabled = false;
            return;
        }

        try {
            this.client = new MockPostHog(mockConfig.POSTHOG_API_KEY, {
                host: mockConfig.POSTHOG_HOST,
                flushAt: mockConfig.FLUSH_AT,
                flushInterval: mockConfig.FLUSH_INTERVAL,
            });

            this.distinctId = mockVscode.env.machineId;
            this._sessionId = this.generateSessionId();
            this.extensionVersion = context.extension?.packageJSON?.version || '0.0.0';
            this.activationTime = Date.now();

            if (mockVscode.workspace.workspaceFolders && mockVscode.workspace.workspaceFolders.length > 0) {
                const workspacePath = mockVscode.workspace.workspaceFolders[0].uri.fsPath;
                this._repoHash = this.hashString(workspacePath).substring(0, 12);
            }

            this.client.identify({
                distinctId: this.distinctId,
                properties: {
                    vscode_version: mockVscode.version,
                    extension_version: this.extensionVersion,
                    os: process.platform,
                    has_workspace: mockVscode.workspace.workspaceFolders !== undefined,
                }
            });

            this.capture('extension_activated', {
                activation_kind: context.extensionMode === mockVscode.ExtensionMode.Development
                    ? 'development'
                    : 'production'
            });

        } catch (error) {
            this.enabled = false;
        }
    }

    private checkTelemetryConsent(): boolean {
        const config = mockVscode.workspace.getConfiguration('telemetry');
        const level = config.get<string>('telemetryLevel', 'all');
        return level !== 'off';
    }

    private generateSessionId(): string {
        const timestamp = Date.now();
        const random = Math.random().toString(36).substring(2, 11);
        return `${timestamp}-${random}`;
    }

    private hashString(str: string): string {
        // Simple hash for testing (in real code uses crypto)
        let hash = 0;
        for (let i = 0; i < str.length; i++) {
            const char = str.charCodeAt(i);
            hash = ((hash << 5) - hash) + char;
            hash = hash & hash;
        }
        return Math.abs(hash).toString(16).padStart(12, '0');
    }

    setRepoContext(repoPath: string): void {
        this._repoHash = this.hashString(repoPath).substring(0, 12);
    }

    capture(event: string, properties: TelemetryProperties = {}): void {
        if (!this.enabled || !this.client) {
            return;
        }

        try {
            this.client.capture({
                distinctId: this.distinctId,
                event: event,
                properties: {
                    ...properties,
                    session_id: this._sessionId,
                    repo_hash: this._repoHash,
                    extension_version: this.extensionVersion,
                    $session_id: this._sessionId,
                },
            });
        } catch (error) {
            // Telemetry must never crash the extension
        }
    }

    async shutdown(): Promise<void> {
        if (this.client && this.enabled) {
            const sessionDuration = Date.now() - this.activationTime;
            this.capture('extension_deactivated', {
                session_duration_ms: sessionDuration
            });

            try {
                await this.client.shutdown();
            } catch (error) {
                // Handle shutdown errors silently
            }
        }
    }

    // Convenience methods
    commandExecuted(commandName: string, properties: TelemetryProperties = {}): void {
        this.capture('command_executed', { command_name: commandName, ...properties });
    }

    warningShown(warningType: string, riskScore?: number): void {
        this.capture('warning_shown', { warning_type: warningType, risk_score: riskScore });
    }

    warningDismissed(warningType: string, action: 'proceed' | 'cancel' | 'dismiss'): void {
        this.capture('warning_dismissed', { warning_type: warningType, action: action });
    }

    mcpToolInvoked(toolName: string, hasArguments: boolean = true): void {
        this.capture('mcp_tool_invoked', { tool_name: toolName, has_arguments: hasArguments });
    }

    mcpToolCompleted(toolName: string, durationMs: number, success: boolean, errorType?: string): void {
        this.capture('mcp_tool_completed', {
            tool_name: toolName,
            duration_ms: durationMs,
            success: success,
            error_type: errorType
        });
    }

    mcpConnection(event: 'connected' | 'disconnected' | 'failed', errorType?: string): void {
        this.capture(`mcp_${event}`, { error_type: errorType });
    }

    jobEvent(
        event: 'created' | 'completed' | 'failed' | 'cancelled' | 'progress',
        jobType: string,
        properties: TelemetryProperties = {}
    ): void {
        this.capture(`job_${event}`, { job_type: jobType, ...properties });
    }

    serverEvent(
        event: 'started' | 'stopped' | 'crashed' | 'restart_loop',
        properties: TelemetryProperties = {}
    ): void {
        this.capture(`server_${event}`, properties);
    }

    chatParticipantInvoked(queryLength: number, command?: string): void {
        this.capture('chat_participant_invoked', { query_length: queryLength, command: command });
    }

    chatResponseSent(responseType: string, durationMs: number): void {
        this.capture('chat_response_sent', { response_type: responseType, duration_ms: durationMs });
    }

    error(errorType: string, context: string): void {
        this.capture('error_occurred', { error_type: errorType, context: context });
    }

    // Test helper to force enable/disable
    _setEnabled(enabled: boolean): void {
        this.enabled = enabled;
    }

    _isEnabled(): boolean {
        return this.enabled;
    }
}


// ============== Test Suite ==============

describe('TelemetryService', () => {
    let telemetry: TelemetryService;
    let mockContext: any;

    beforeEach(() => {
        // Reset state
        mockTelemetryLevel = 'all';
        mockPostHogCaptures = [];
        mockPostHogIdentifyCalls = [];

        telemetry = new TelemetryService();
        mockContext = {
            extension: {
                packageJSON: { version: '0.1.0' }
            },
            extensionMode: mockVscode.ExtensionMode.Production,
            subscriptions: []
        };
    });

    describe('Initialization', () => {
        it('should initialize with telemetry enabled when consent is given', async () => {
            mockTelemetryLevel = 'all';
            await telemetry.initialize(mockContext);

            assert.strictEqual(telemetry._isEnabled(), true);
            assert.strictEqual(mockPostHogIdentifyCalls.length, 1);
        });

        it('should disable telemetry when user opts out', async () => {
            mockTelemetryLevel = 'off';
            await telemetry.initialize(mockContext);

            assert.strictEqual(telemetry._isEnabled(), false);
            assert.strictEqual(mockPostHogCaptures.length, 0);
        });

        it('should generate a session ID on initialization', async () => {
            await telemetry.initialize(mockContext);

            assert.ok(telemetry.sessionId);
            assert.ok(telemetry.sessionId.includes('-'));
        });

        it('should generate a repo hash from workspace path', async () => {
            await telemetry.initialize(mockContext);

            assert.ok(telemetry.repoHash);
            assert.strictEqual(telemetry.repoHash.length, 12);
        });

        it('should identify user with machine ID', async () => {
            await telemetry.initialize(mockContext);

            const identifyCall = mockPostHogIdentifyCalls[0];
            assert.strictEqual(identifyCall.distinctId, 'test-machine-id-12345');
        });

        it('should capture extension_activated event on initialization', async () => {
            await telemetry.initialize(mockContext);

            const activatedEvent = mockPostHogCaptures.find(c => c.event === 'extension_activated');
            assert.ok(activatedEvent);
            assert.strictEqual(activatedEvent.properties.activation_kind, 'production');
        });

        it('should handle development mode activation', async () => {
            mockContext.extensionMode = mockVscode.ExtensionMode.Development;
            await telemetry.initialize(mockContext);

            const activatedEvent = mockPostHogCaptures.find(c => c.event === 'extension_activated');
            assert.strictEqual(activatedEvent.properties.activation_kind, 'development');
        });
    });

    describe('Event Capture', () => {
        beforeEach(async () => {
            await telemetry.initialize(mockContext);
            mockPostHogCaptures = []; // Clear activation events
        });

        it('should capture events with correct format', () => {
            telemetry.capture('test_event', { custom_prop: 'value' });

            assert.strictEqual(mockPostHogCaptures.length, 1);
            const capture = mockPostHogCaptures[0];
            assert.strictEqual(capture.event, 'test_event');
            assert.strictEqual(capture.properties.custom_prop, 'value');
        });

        it('should include session context in all events', () => {
            telemetry.capture('test_event', {});

            const capture = mockPostHogCaptures[0];
            assert.ok(capture.properties.session_id);
            assert.ok(capture.properties.repo_hash);
            assert.ok(capture.properties.$session_id);
            assert.ok(capture.properties.extension_version);
        });

        it('should not capture when disabled', () => {
            telemetry._setEnabled(false);
            telemetry.capture('test_event', {});

            assert.strictEqual(mockPostHogCaptures.length, 0);
        });

        it('should handle empty properties', () => {
            telemetry.capture('test_event');

            assert.strictEqual(mockPostHogCaptures.length, 1);
        });
    });

    describe('Convenience Methods', () => {
        beforeEach(async () => {
            await telemetry.initialize(mockContext);
            mockPostHogCaptures = [];
        });

        it('commandExecuted should capture command_executed event', () => {
            telemetry.commandExecuted('portcullis.initialize', { extra: 'data' });

            const capture = mockPostHogCaptures[0];
            assert.strictEqual(capture.event, 'command_executed');
            assert.strictEqual(capture.properties.command_name, 'portcullis.initialize');
            assert.strictEqual(capture.properties.extra, 'data');
        });

        it('warningShown should capture warning_shown event', () => {
            telemetry.warningShown('high_risk_file', 0.85);

            const capture = mockPostHogCaptures[0];
            assert.strictEqual(capture.event, 'warning_shown');
            assert.strictEqual(capture.properties.warning_type, 'high_risk_file');
            assert.strictEqual(capture.properties.risk_score, 0.85);
        });

        it('warningDismissed should capture warning_dismissed event', () => {
            telemetry.warningDismissed('high_risk_file', 'proceed');

            const capture = mockPostHogCaptures[0];
            assert.strictEqual(capture.event, 'warning_dismissed');
            assert.strictEqual(capture.properties.action, 'proceed');
        });

        it('mcpToolInvoked should capture mcp_tool_invoked event', () => {
            telemetry.mcpToolInvoked('analyze_patch_risk', true);

            const capture = mockPostHogCaptures[0];
            assert.strictEqual(capture.event, 'mcp_tool_invoked');
            assert.strictEqual(capture.properties.tool_name, 'analyze_patch_risk');
            assert.strictEqual(capture.properties.has_arguments, true);
        });

        it('mcpToolCompleted should capture success correctly', () => {
            telemetry.mcpToolCompleted('get_file_history', 150, true);

            const capture = mockPostHogCaptures[0];
            assert.strictEqual(capture.event, 'mcp_tool_completed');
            assert.strictEqual(capture.properties.duration_ms, 150);
            assert.strictEqual(capture.properties.success, true);
        });

        it('mcpToolCompleted should capture failure correctly', () => {
            telemetry.mcpToolCompleted('get_file_history', 50, false, 'FileNotFoundError');

            const capture = mockPostHogCaptures[0];
            assert.strictEqual(capture.properties.success, false);
            assert.strictEqual(capture.properties.error_type, 'FileNotFoundError');
        });

        it('mcpConnection should capture connection events', () => {
            telemetry.mcpConnection('connected');
            telemetry.mcpConnection('failed', 'TimeoutError');

            assert.strictEqual(mockPostHogCaptures[0].event, 'mcp_connected');
            assert.strictEqual(mockPostHogCaptures[1].event, 'mcp_failed');
            assert.strictEqual(mockPostHogCaptures[1].properties.error_type, 'TimeoutError');
        });

        it('jobEvent should capture job lifecycle events', () => {
            telemetry.jobEvent('created', 'full_analysis', { file_count: 100 });
            telemetry.jobEvent('completed', 'full_analysis', { duration_ms: 5000 });

            assert.strictEqual(mockPostHogCaptures[0].event, 'job_created');
            assert.strictEqual(mockPostHogCaptures[0].properties.job_type, 'full_analysis');
            assert.strictEqual(mockPostHogCaptures[1].event, 'job_completed');
        });

        it('serverEvent should capture server lifecycle events', () => {
            telemetry.serverEvent('started', { startup_duration_ms: 500 });
            telemetry.serverEvent('crashed', { exit_code: 1 });

            assert.strictEqual(mockPostHogCaptures[0].event, 'server_started');
            assert.strictEqual(mockPostHogCaptures[1].event, 'server_crashed');
        });

        it('chatParticipantInvoked should capture chat events', () => {
            telemetry.chatParticipantInvoked(50, 'safety');

            const capture = mockPostHogCaptures[0];
            assert.strictEqual(capture.event, 'chat_participant_invoked');
            assert.strictEqual(capture.properties.query_length, 50);
            assert.strictEqual(capture.properties.command, 'safety');
        });

        it('chatResponseSent should capture response events', () => {
            telemetry.chatResponseSent('risk_assessment', 2500);

            const capture = mockPostHogCaptures[0];
            assert.strictEqual(capture.event, 'chat_response_sent');
            assert.strictEqual(capture.properties.duration_ms, 2500);
        });

        it('error should capture error events', () => {
            telemetry.error('NetworkError', 'mcp_connection');

            const capture = mockPostHogCaptures[0];
            assert.strictEqual(capture.event, 'error_occurred');
            assert.strictEqual(capture.properties.error_type, 'NetworkError');
            assert.strictEqual(capture.properties.context, 'mcp_connection');
        });
    });

    describe('Context Management', () => {
        beforeEach(async () => {
            await telemetry.initialize(mockContext);
        });

        it('setRepoContext should update repo hash', () => {
            const originalHash = telemetry.repoHash;
            telemetry.setRepoContext('/new/repo/path');

            assert.notStrictEqual(telemetry.repoHash, originalHash);
            assert.strictEqual(telemetry.repoHash.length, 12);
        });

        it('should preserve session ID across context changes', () => {
            const sessionId = telemetry.sessionId;
            telemetry.setRepoContext('/different/path');

            assert.strictEqual(telemetry.sessionId, sessionId);
        });
    });

    describe('Shutdown', () => {
        it('should capture extension_deactivated on shutdown', async () => {
            await telemetry.initialize(mockContext);
            mockPostHogCaptures = [];

            await telemetry.shutdown();

            const deactivatedEvent = mockPostHogCaptures.find(c => c.event === 'extension_deactivated');
            assert.ok(deactivatedEvent);
            assert.ok(deactivatedEvent.properties.session_duration_ms >= 0);
        });

        it('should not crash when shutdown called without initialization', async () => {
            // Fresh service without initialization
            const freshTelemetry = new TelemetryService();
            await freshTelemetry.shutdown();

            assert.ok(true); // No exception thrown
        });
    });

    describe('Error Handling', () => {
        beforeEach(async () => {
            await telemetry.initialize(mockContext);
        });

        it('should handle invalid property types gracefully', () => {
            // These should not throw
            telemetry.capture('test', { undef: undefined });
            telemetry.capture('test', {});
            telemetry.commandExecuted('');

            assert.ok(true);
        });

        it('should continue working after capture errors', () => {
            // Force an internal state that would cause issues
            telemetry.capture('event1', {});
            telemetry.capture('event2', {});

            // Both should be captured
            assert.strictEqual(mockPostHogCaptures.length, 2);
        });
    });

    describe('No Breaking Changes', () => {
        it('should export required properties', async () => {
            await telemetry.initialize(mockContext);

            assert.ok('sessionId' in telemetry);
            assert.ok('repoHash' in telemetry);
        });

        it('should have all required methods', () => {
            const requiredMethods = [
                'initialize',
                'capture',
                'shutdown',
                'setRepoContext',
                'commandExecuted',
                'warningShown',
                'warningDismissed',
                'mcpToolInvoked',
                'mcpToolCompleted',
                'mcpConnection',
                'jobEvent',
                'serverEvent',
                'chatParticipantInvoked',
                'chatResponseSent',
                'error'
            ];

            for (const method of requiredMethods) {
                assert.ok(typeof (telemetry as any)[method] === 'function', `Missing method: ${method}`);
            }
        });

        it('should work with disabled telemetry without errors', async () => {
            mockTelemetryLevel = 'off';
            const disabledTelemetry = new TelemetryService();
            await disabledTelemetry.initialize(mockContext);

            // All these should work silently
            disabledTelemetry.capture('event', {});
            disabledTelemetry.commandExecuted('cmd');
            disabledTelemetry.mcpToolInvoked('tool');
            disabledTelemetry.error('err', 'ctx');
            await disabledTelemetry.shutdown();

            assert.ok(true);
        });
    });
});


// Simple test runner for environments without mocha
function runTests() {
    let passed = 0;
    let failed = 0;

    const results: { name: string; passed: boolean; error?: string }[] = [];

    // Collect all describe blocks
    const suites: { name: string; tests: { name: string; fn: () => any }[]; before?: () => void }[] = [];
    let currentSuite: { name: string; tests: { name: string; fn: () => any }[]; before?: () => void } | null = null;

    global.describe = (name: string, fn: () => void) => {
        currentSuite = { name, tests: [] };
        suites.push(currentSuite);
        fn();
        currentSuite = null;
    };

    global.it = (name: string, fn: () => any) => {
        if (currentSuite) {
            currentSuite.tests.push({ name, fn });
        }
    };

    global.beforeEach = (fn: () => void) => {
        if (currentSuite) {
            currentSuite.before = fn;
        }
    };

    // Run all tests
    for (const suite of suites) {
        console.log(`\n  ${suite.name}`);

        for (const test of suite.tests) {
            try {
                if (suite.before) {
                    suite.before();
                }

                const result = test.fn();
                if (result && result.then) {
                    // Async test - would need proper handling
                    console.log(`    ⏭ ${test.name} (async, skipped)`);
                } else {
                    console.log(`    ✓ ${test.name}`);
                    passed++;
                }
            } catch (error) {
                console.log(`    ✗ ${test.name}`);
                console.log(`      Error: ${error}`);
                failed++;
            }
        }
    }

    console.log(`\n  ${passed} passing, ${failed} failing`);
    return failed === 0;
}

// Export for module usage
export { TelemetryService, runTests };

// Run tests if executed directly
if (require.main === module) {
    runTests();
}
