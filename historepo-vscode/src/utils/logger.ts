/**
 * Logging utility for the Historepo extension.
 * 
 * Provides structured logging to the VS Code Output channel
 * and optionally to the debug console.
 */
import * as vscode from 'vscode';
import { getConfig } from './config';

export enum LogLevel {
    DEBUG = 0,
    INFO = 1,
    WARN = 2,
    ERROR = 3,
}

const LOG_LEVEL_NAMES: Record<LogLevel, string> = {
    [LogLevel.DEBUG]: 'DEBUG',
    [LogLevel.INFO]: 'INFO',
    [LogLevel.WARN]: 'WARN',
    [LogLevel.ERROR]: 'ERROR',
};

/**
 * Logger for the Historepo extension.
 */
export class Logger {
    private _outputChannel: vscode.OutputChannel;
    private _minLevel: LogLevel = LogLevel.INFO;

    constructor(channelName: string = 'Historepo') {
        this._outputChannel = vscode.window.createOutputChannel(channelName);
    }

    /**
     * Set the minimum log level.
     */
    setLevel(level: LogLevel): void {
        this._minLevel = level;
    }

    /**
     * Update log level from configuration.
     */
    updateFromConfig(): void {
        const config = getConfig();
        this._minLevel = config.debugLogging ? LogLevel.DEBUG : LogLevel.INFO;
    }

    /**
     * Log a message at the specified level.
     */
    log(level: LogLevel, message: string, ...args: unknown[]): void {
        if (level < this._minLevel) {
            return;
        }

        const timestamp = new Date().toISOString();
        const levelName = LOG_LEVEL_NAMES[level];
        
        // Format additional arguments
        let formattedMessage = message;
        if (args.length > 0) {
            const argsStr = args.map(arg => {
                if (arg instanceof Error) {
                    return `${arg.message}\n${arg.stack}`;
                }
                if (typeof arg === 'object') {
                    try {
                        return JSON.stringify(arg, null, 2);
                    } catch {
                        return String(arg);
                    }
                }
                return String(arg);
            }).join(' ');
            formattedMessage = `${message} ${argsStr}`;
        }

        const logLine = `[${timestamp}] [${levelName}] ${formattedMessage}`;
        this._outputChannel.appendLine(logLine);

        // Also log to console in debug mode
        if (getConfig().debugLogging) {
            switch (level) {
                case LogLevel.DEBUG:
                    console.debug(logLine);
                    break;
                case LogLevel.INFO:
                    console.info(logLine);
                    break;
                case LogLevel.WARN:
                    console.warn(logLine);
                    break;
                case LogLevel.ERROR:
                    console.error(logLine);
                    break;
            }
        }
    }

    /**
     * Log a debug message.
     */
    debug(message: string, ...args: unknown[]): void {
        this.log(LogLevel.DEBUG, message, ...args);
    }

    /**
     * Log an info message.
     */
    info(message: string, ...args: unknown[]): void {
        this.log(LogLevel.INFO, message, ...args);
    }

    /**
     * Log a warning message.
     */
    warn(message: string, ...args: unknown[]): void {
        this.log(LogLevel.WARN, message, ...args);
    }

    /**
     * Log an error message.
     */
    error(message: string, ...args: unknown[]): void {
        this.log(LogLevel.ERROR, message, ...args);
    }

    /**
     * Show the output channel.
     */
    show(): void {
        this._outputChannel.show();
    }

    /**
     * Clear the output channel.
     */
    clear(): void {
        this._outputChannel.clear();
    }

    /**
     * Dispose the output channel.
     */
    dispose(): void {
        this._outputChannel.dispose();
    }
}

// Singleton instance
let _logger: Logger | undefined;

/**
 * Get the global logger instance.
 */
export function getLogger(): Logger {
    if (!_logger) {
        _logger = new Logger();
        _logger.updateFromConfig();
    }
    return _logger;
}

/**
 * Convenience logging functions.
 */
export const log = {
    debug: (message: string, ...args: unknown[]) => getLogger().debug(message, ...args),
    info: (message: string, ...args: unknown[]) => getLogger().info(message, ...args),
    warn: (message: string, ...args: unknown[]) => getLogger().warn(message, ...args),
    error: (message: string, ...args: unknown[]) => getLogger().error(message, ...args),
};