/**
 * Core type definitions for Portcullis Claude Code CLI
 */

export interface PythonInfo {
  path: string;
  version: [number, number, number];
  isSystem: boolean;
}

export interface ServerOptions {
  workspaceRoot: string;
  verbose?: boolean;
  /** Auto-start incremental indexing on server startup (default: true). */
  autoIndex?: boolean;
  /**
   * Enable lite mode — exposes only lightweight tools that work with a
   * HEAD-only SCIP index + Sentinel service.  Skips the full temporal
   * analysis pipeline for faster startup and more reliable tool calls.
   * Default: true for Claude Code CLI integration.
   */
  liteMode?: boolean;
  /**
   * Enable lite+ mode — lite mode PLUS async job support for long-running
   * analysis.  This mode adds historepo_start_full_analysis,
   * historepo_check_job_status, and historepo_cancel_job to allow
   * background execution of full temporal analysis.
   * Default: true for Claude Code CLI integration.
   */
  litePlusMode?: boolean;
}

export interface TelemetryContext {
  sessionId: string;
  userId: string;
  githubUsername?: string;
  repoHash: string;
  repoName: string;
  ideType: string;
  extensionVersion: string;
  telemetryEnabled: boolean;
}

export interface MCPTool {
  name: string;
  description?: string;
  inputSchema?: Record<string, unknown>;
}

export interface MCPToolGroup {
  category: string;
  tools: MCPTool[];
}

export interface DiagnosticResult {
  python: {
    found: boolean;
    info?: PythonInfo;
    error?: string;
  };
  dependencies: {
    installed: boolean;
    missing?: string[];
    error?: string;
  };
  server: {
    running: boolean;
    tools?: MCPTool[];
    error?: string;
  };
  claudeCodeConfig: {
    configured: boolean;
    path?: string;
    error?: string;
  };
  agentConfig?: {
    configured: boolean;
    path?: string;
    error?: string;
  };
}

export interface ClaudeCodeConfig {
  mcpServers?: {
    'portcullis-ai'?: {
      command: string;
      args?: string[];
      env?: Record<string, string>;
    };
  };
}

export const MIN_PYTHON_VERSION: [number, number] = [3, 10];

export const BUNDLED_PYTHON_VERSION = '3.10.13';
export const PYTHON_BUILD_STANDALONE_VERSION = '20231002';

export const PYTHON_CANDIDATES =
  process.platform === 'win32'
    ? ['python', 'python3', 'py -3']
    : ['python3', 'python', '/usr/bin/python3', '/usr/local/bin/python3'];

/**
 * Platform-specific download URLs for python-build-standalone.
 * Matches historepo-vscode/src/python/runtimeInstaller.ts
 */
export const PLATFORM_URLS: Record<string, string> = {
  'darwin-x64': `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${BUNDLED_PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-apple-darwin-install_only.tar.gz`,
  'darwin-arm64': `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${BUNDLED_PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-aarch64-apple-darwin-install_only.tar.gz`,
  'linux-x64': `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${BUNDLED_PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-unknown-linux-gnu-install_only.tar.gz`,
  'win32-x64': `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${BUNDLED_PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-pc-windows-msvc-shared-install_only.tar.gz`,
};

/**
 * SHA256 checksums for python-build-standalone tarballs.
 * Empty string means checksum verification is skipped for that platform.
 */
export const PLATFORM_SHA256: Record<string, string> = {
  'darwin-x64': '',
  'darwin-arm64': '',
  'linux-x64': '',
  'win32-x64': '',
};

export const REQUIRED_PYTHON_MODULES = [
  'mcp',
  'networkx',
  'rustworkx',
  'git',
  'pydantic',
];
