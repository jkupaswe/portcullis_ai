/**
 * Portcullis Claude Code CLI
 *
 * Main entry point for programmatic use.
 * Re-exports all public APIs.
 */

// CLI entry point
export { run, program } from './cli.js';

// Types
export * from './types/index.js';

// Python detection and installation
export {
  findSuitablePython,
  checkPythonVersion,
  meetsVersionRequirement,
  formatVersion,
  getEnhancedPath,
  isBundledPythonAvailable,
  downloadBundledPython,
  getPackageRoot,
  getPackageRuntimeDir,
  getUserRuntimeDir,
  getBundledRuntimeDir,
  getWritableRuntimeDir,
  getBundledPythonPath,
} from './python/detector.js';

export {
  areDependenciesInstalled,
  getMissingModules,
  installDependencies,
  getHistorepoPath,
  getRequirementsPath,
  isScipPythonAvailable,
  isScipTypeScriptAvailable,
  ensureScipIndexers,
} from './python/installer.js';

// Claude Code configuration
export {
  getClaudeConfigPath,
  getProjectMcpConfigPath,
  findGitRoot,
  isClaudeConfigured,
  isProjectMcpConfigured,
  generateMcpServerConfig,
  generateClaudeMcpAddCommand,
  setupClaudeUserConfig,
  setupProjectMcpConfig,
} from './config/claudeSetup.js';

// Agent setup
export {
  getProjectAgentPath,
  setupClaudeAgent,
  setupProjectAgent,
  removeAgentInstructions,
} from './config/agentSetup.js';

// Server launcher
export {
  PortcullisMCPServer,
  getServerPath,
} from './server/launcher.js';

// Telemetry
export {
  isTelemetryEnabled,
  getMachineId,
  getGitHubUsername,
  hashRepoPath,
  buildTelemetryContext,
} from './telemetry/context.js';
