/**
 * @portcullis-ai/codex-cli
 *
 * Portcullis AI Code Guardian integration for OpenAI Codex CLI
 *
 * This package provides an MCP server that integrates Portcullis's
 * code intelligence and safety analysis tools with the Codex CLI.
 */

export { run } from './cli.js';
export * from './types/index.js';

// Re-export key utilities for programmatic use
export {
  findSuitablePython,
  findSystemPython,
  checkPythonVersion,
  isBundledPythonAvailable,
  getBundledPythonPath,
  getBundledRuntimeDir,
  downloadBundledPython,
} from './python/detector.js';
export { PortcullisMCPServer } from './server/launcher.js';
export { setupCodexConfig, isCodexConfigured } from './config/codexSetup.js';
export { setupCodexAgent, isCodexAgentConfigured, getCodexAgentPath } from './config/agentSetup.js';
export { buildTelemetryContext, isTelemetryEnabled } from './telemetry/context.js';
export {
  ensureScipIndexers,
  isScipPythonAvailable,
  isScipTypeScriptAvailable,
  getEnhancedPath,
} from './python/scipInstaller.js';
