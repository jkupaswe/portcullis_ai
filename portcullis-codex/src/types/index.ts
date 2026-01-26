/**
 * Core type definitions for Portcullis Codex CLI
 */

export interface PythonInfo {
  path: string;
  version: [number, number, number];
  isSystem: boolean;
}

export interface ServerOptions {
  workspaceRoot: string;
  verbose?: boolean;
}

export interface TelemetryContext {
  sessionId: string;
  userId: string;
  githubUsername?: string;
  repoHash: string;
  repoName: string;
  ideType: string;
  extensionVersion: string;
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
  codexConfig: {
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

export interface CodexConfig {
  mcp_servers?: {
    portcullis?: {
      command: string;
      args: string[];
      startup_timeout_sec?: number;
      tool_timeout_sec?: number;
      env?: Record<string, string>;
      enabled?: boolean;
    };
  };
}

export const MIN_PYTHON_VERSION: [number, number] = [3, 10];

export const PYTHON_CANDIDATES =
  process.platform === 'win32'
    ? ['python', 'python3', 'py -3']
    : ['python3', 'python', '/usr/bin/python3', '/usr/local/bin/python3'];

export const REQUIRED_PYTHON_MODULES = [
  'mcp',
  'networkx',
  'rustworkx',
  'git',
  'pydantic',
];
