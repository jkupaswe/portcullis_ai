import * as vscode from 'vscode';
import * as path from 'path';
import * as fs from 'fs';
import { HistorepoMCPClient } from './client';
import { Logger } from '../utils/logger';
import { getConfig } from '../utils/config';

export class MCPLifecycleManager implements vscode.Disposable {
    private isStarting = false;
    private currentWorkspace: string | undefined;

    constructor(
        private context: vscode.ExtensionContext,
        private client: HistorepoMCPClient,
        private logger: Logger
    ) {}

    async start(workspaceRoot: string): Promise<void> {
        if (this.isStarting) {
            this.logger.warn('MCP server is already starting');
            return;
        }

        if (this.client.isConnected() && this.currentWorkspace === workspaceRoot) {
            this.logger.info('MCP server already connected to this workspace');
            return;
        }

        this.isStarting = true;
        this.currentWorkspace = workspaceRoot;

        try {
            const pythonPath = await this.resolvePythonPath();
            const serverPath = this.resolveServerPath();

            this.logger.info(`Python path: ${pythonPath}`);
            this.logger.info(`Server path: ${serverPath}`);

            const config = getConfig();
            await this.client.connect(
                pythonPath,
                serverPath,
                workspaceRoot,
                config.serverTimeout
            );

            this.logger.info('MCP server started successfully');
        } catch (error) {
            this.logger.error('Failed to start MCP server', error);
            throw error;
        } finally {
            this.isStarting = false;
        }
    }

    async stop(): Promise<void> {
        await this.client.disconnect();
        this.currentWorkspace = undefined;
    }

    async restart(): Promise<void> {
        if (this.currentWorkspace) {
            await this.stop();
            await this.start(this.currentWorkspace);
        }
    }

    private async resolvePythonPath(): Promise<string> {
        const config = getConfig();

        // 1. Check extension-specific setting
        if (config.pythonPath && fs.existsSync(config.pythonPath)) {
            return config.pythonPath;
        }

        // 2. Check for bundled Python
        const bundledPython = this.getBundledPythonPath();
        if (bundledPython && fs.existsSync(bundledPython)) {
            return bundledPython;
        }

        // 3. Try to get from Python extension
        try {
            const pythonExt = vscode.extensions.getExtension('ms-python.python');
            if (pythonExt) {
                if (!pythonExt.isActive) {
                    await pythonExt.activate();
                }
                const pythonApi = pythonExt.exports;
                const activeEnv = await pythonApi?.environments?.getActiveEnvironmentPath?.();
                if (activeEnv?.path && fs.existsSync(activeEnv.path)) {
                    return activeEnv.path;
                }
            }
        } catch (error) {
            this.logger.debug('Could not get Python from Python extension', error);
        }

        // 4. Fall back to system Python
        const systemPython = process.platform === 'win32' ? 'python' : 'python3';
        return systemPython;
    }

    private getBundledPythonPath(): string | undefined {
        const platform = process.platform;
        const arch = process.arch;
        
        let pythonBin: string;
        if (platform === 'win32') {
            pythonBin = 'python.exe';
        } else {
            pythonBin = 'python3';
        }

        // Check for platform-specific bundled Python
        const platformDir = `${platform}-${arch}`;
        const bundledPath = path.join(
            this.context.extensionPath,
            'bundled',
            platformDir,
            'python',
            'bin',
            pythonBin
        );

        if (fs.existsSync(bundledPath)) {
            return bundledPath;
        }

        // Check for generic bundled Python
        const genericPath = path.join(
            this.context.extensionPath,
            'bundled',
            'python',
            'bin',
            pythonBin
        );

        if (fs.existsSync(genericPath)) {
            return genericPath;
        }

        return undefined;
    }

    private resolveServerPath(): string {
        // First, check for bundled server
        const bundledServer = path.join(
            this.context.extensionPath,
            'bundled',
            'historepo_ai',
            'run_server.py'
        );

        if (fs.existsSync(bundledServer)) {
            return bundledServer;
        }

        // Fall back to development path (relative to workspace)
        // This allows development without bundling
        const devPaths = [
            path.join(this.context.extensionPath, '..', 'historepo_ai', 'run_server.py'),
            path.join(this.context.extensionPath, '..', '..', 'historepo_ai', 'run_server.py'),
        ];

        for (const devPath of devPaths) {
            if (fs.existsSync(devPath)) {
                return devPath;
            }
        }

        throw new Error(
            'Historepo MCP server not found. Please ensure the extension is properly installed.'
        );
    }

    dispose(): void {
        this.stop().catch((error) => {
            this.logger.error('Error stopping MCP server during disposal', error);
        });
    }
}