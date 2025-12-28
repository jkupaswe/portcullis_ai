import * as vscode from 'vscode';
import * as path from 'path';
import * as fs from 'fs';
import { execSync, spawn } from 'child_process';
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
            const serverPath = this.resolveServerPath();
            const pythonPath = await this.resolvePythonPath(serverPath);

            this.logger.info(`Python path: ${pythonPath}`);
            this.logger.info(`Server path: ${serverPath}`);

            // Verify dependencies before attempting to connect
            await this.verifyDependencies(pythonPath, serverPath);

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

    /**
     * Resolve Python path with the following priority:
     * 1. User-configured path (historepo.pythonPath)
     * 2. Bundled Python (production)
     * 3. .venv next to run_server.py (development)
     * 4. Python extension's active environment
     * 5. System Python (last resort)
     */
    private async resolvePythonPath(serverPath: string): Promise<string> {
        const config = getConfig();

        // 1. Check extension-specific setting
        if (config.pythonPath && fs.existsSync(config.pythonPath)) {
            this.logger.debug('Using user-configured Python path');
            return config.pythonPath;
        }

        // 2. Check for bundled Python (production mode)
        const bundledPython = this.getBundledPythonPath();
        if (bundledPython && fs.existsSync(bundledPython)) {
            this.logger.debug('Using bundled Python');
            return bundledPython;
        }

        // 3. Check for .venv next to run_server.py (development mode)
        const serverDir = path.dirname(serverPath);
        const devVenvPython = this.getVenvPythonPath(serverDir);
        if (devVenvPython && fs.existsSync(devVenvPython)) {
            this.logger.debug('Using development .venv next to server');
            return devVenvPython;
        }

        // 4. Try to get from Python extension
        try {
            const pythonExt = vscode.extensions.getExtension('ms-python.python');
            if (pythonExt) {
                if (!pythonExt.isActive) {
                    await pythonExt.activate();
                }
                const pythonApi = pythonExt.exports;
                const activeEnv = await pythonApi?.environments?.getActiveEnvironmentPath?.();
                if (activeEnv?.path && fs.existsSync(activeEnv.path)) {
                    this.logger.debug('Using Python extension environment');
                    return activeEnv.path;
                }
            }
        } catch (error) {
            this.logger.debug('Could not get Python from Python extension', error);
        }

        // 5. Fall back to system Python
        this.logger.warn('No suitable Python environment found, falling back to system Python');
        const systemPython = process.platform === 'win32' ? 'python' : 'python3';
        return systemPython;
    }

    /**
     * Get the Python path from a .venv directory.
     */
    private getVenvPythonPath(baseDir: string): string | undefined {
        const isWindows = process.platform === 'win32';
        const venvPaths = [
            path.join(baseDir, '.venv', isWindows ? 'Scripts' : 'bin', isWindows ? 'python.exe' : 'python'),
            path.join(baseDir, 'venv', isWindows ? 'Scripts' : 'bin', isWindows ? 'python.exe' : 'python'),
        ];

        for (const venvPath of venvPaths) {
            if (fs.existsSync(venvPath)) {
                return venvPath;
            }
        }
        return undefined;
    }

    private getBundledPythonPath(): string | undefined {
        const platform = process.platform;
        const arch = process.arch;
        
        const pythonBin = platform === 'win32' ? 'python.exe' : 'python3';
        const binDir = platform === 'win32' ? 'Scripts' : 'bin';

        // Check for platform-specific bundled Python
        const platformDir = `${platform}-${arch}`;
        const bundledPath = path.join(
            this.context.extensionPath,
            'bundled',
            platformDir,
            'python',
            binDir,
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
            binDir,
            pythonBin
        );

        if (fs.existsSync(genericPath)) {
            return genericPath;
        }

        return undefined;
    }

    /**
     * Verify that required dependencies are installed.
     * If not, offer to install them automatically.
     */
    private async verifyDependencies(pythonPath: string, serverPath: string): Promise<void> {
        const serverDir = path.dirname(serverPath);
        const requirementsPath = path.join(serverDir, 'requirements.txt');

        // Quick check: try importing the mcp module
        try {
            execSync(`"${pythonPath}" -c "import mcp"`, {
                cwd: serverDir,
                stdio: 'pipe',
                timeout: 10000,
            });
            this.logger.debug('Dependencies verified successfully');
            return;
        } catch (error) {
            this.logger.warn('MCP module not found, dependencies may need to be installed');
        }

        // Dependencies missing - offer to install
        if (!fs.existsSync(requirementsPath)) {
            throw new Error(
                `Historepo dependencies are not installed and requirements.txt not found at ${requirementsPath}`
            );
        }

        const choice = await vscode.window.showWarningMessage(
            'Historepo dependencies are not installed. Would you like to install them now?',
            'Install Dependencies',
            'Cancel'
        );

        if (choice !== 'Install Dependencies') {
            throw new Error('Historepo dependencies are required. Please install them manually.');
        }

        // Install dependencies with progress
        await vscode.window.withProgress(
            {
                location: vscode.ProgressLocation.Notification,
                title: 'Installing Historepo dependencies...',
                cancellable: false,
            },
            async (progress) => {
                progress.report({ message: 'This may take a minute...' });

                return new Promise<void>((resolve, reject) => {
                    const installProcess = spawn(
                        pythonPath,
                        ['-m', 'pip', 'install', '-r', requirementsPath],
                        {
                            cwd: serverDir,
                            stdio: 'pipe',
                        }
                    );

                    let stderr = '';
                    installProcess.stderr?.on('data', (data) => {
                        stderr += data.toString();
                    });

                    installProcess.on('close', (code) => {
                        if (code === 0) {
                            this.logger.info('Dependencies installed successfully');
                            vscode.window.showInformationMessage('Historepo dependencies installed successfully!');
                            resolve();
                        } else {
                            this.logger.error('Failed to install dependencies', stderr);
                            reject(new Error(`Failed to install dependencies: ${stderr}`));
                        }
                    });

                    installProcess.on('error', (err) => {
                        reject(new Error(`Failed to run pip: ${err.message}`));
                    });
                });
            }
        );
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

        // Fall back to development path (relative to extension)
        const devPaths = [
            path.join(this.context.extensionPath, '..', 'historepo_ai', 'run_server.py'),
            path.join(this.context.extensionPath, '..', '..', 'historepo_ai', 'run_server.py'),
        ];

        for (const devPath of devPaths) {
            const resolved = path.resolve(devPath);
            if (fs.existsSync(resolved)) {
                return resolved;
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