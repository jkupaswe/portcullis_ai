/**
 * Type definitions for Portcullis Claude Code CLI
 *
 * Defines interfaces for Python detection, MCP server management,
 * Claude Code configuration, and telemetry.
 */

// ============================================================================
// Python Environment Types
// ============================================================================

export interface PythonInfo {
  path: string;
  version: [number, number, number];
  isSystem: boolean;
}

export const MIN_PYTHON_VERSION: [number, number] = [3, 10];
export const BUNDLED_PYTHON_VERSION = '3.10.13';
export const PYTHON_BUILD_STANDALONE_VERSION = '20231002';

/**
 * Platform-specific Python executable candidates
 */
export const PYTHON_CANDIDATES: Record<string, string[]> = {
  win32: ['python', 'python3', 'py -3'],
  darwin: ['python3', 'python3.12', 'python3.11', 'python3.10', 'python'],
  linux: ['python3', 'python3.12', 'python3.11', 'python3.10', 'python'],
};

/**
 * Python build standalone download URLs by platform
 */
export const PLATFORM_URLS: Record<string, string> = {
  'darwin-x64': `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${BUNDLED_PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-apple-darwin-install_only.tar.gz`,
  'darwin-arm64': `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${BUNDLED_PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-aarch64-apple-darwin-install_only.tar.gz`,
  'linux-x64': `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${BUNDLED_PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-unknown-linux-gnu-install_only.tar.gz`,
  'win32-x64': `https://github.com/indygreg/python-build-standalone/releases/download/${PYTHON_BUILD_STANDALONE_VERSION}/cpython-${BUNDLED_PYTHON_VERSION}+${PYTHON_BUILD_STANDALONE_VERSION}-x86_64-pc-windows-msvc-shared-install_only.tar.gz`,
};

/**
 * Required Python modules for historepo_ai backend
 */
export const REQUIRED_PYTHON_MODULES = [
  'mcp',
  'networkx',
  'rustworkx',
  'git',
  'pydantic',
] as const;

// ============================================================================
// Server Types
// ============================================================================

export interface ServerOptions {
  workspaceRoot: string;
  verbose?: boolean;
  autoIndex?: boolean; // Default: true - auto-start incremental indexing
  liteMode?: boolean; // Default: false for Claude Code (Hybrid Mode)
}

export interface MCPTool {
  name: string;
  description?: string;
  inputSchema?: Record<string, unknown>;
}

export interface MCPToolCategory {
  name: string;
  tools: MCPTool[];
}

// ============================================================================
// Claude Code Configuration Types
// ============================================================================

/**
 * Claude Code MCP server configuration format
 * Stored in ~/.claude.json or .mcp.json
 */
export interface ClaudeCodeMCPConfig {
  mcpServers: {
    [serverName: string]: MCPServerEntry;
  };
}

export interface MCPServerEntry {
  command: string;
  args?: string[];
  env?: Record<string, string>;
  type?: 'stdio' | 'http' | 'sse';
  url?: string;
  headers?: Record<string, string>;
}

/**
 * Configuration scopes for Claude Code
 */
export type ConfigScope = 'local' | 'project' | 'user';

export interface SetupOptions {
  force?: boolean;
  skipAgent?: boolean;
  verbose?: boolean;
  scope?: ConfigScope;
}

export interface InstallOptions {
  force?: boolean;
  verbose?: boolean;
}

// ============================================================================
// Diagnostic Types
// ============================================================================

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
    path?: string;
    error?: string;
  };
  claudeCodeConfig: {
    configured: boolean;
    path?: string;
    scope?: ConfigScope;
    error?: string;
  };
  agentConfig?: {
    configured: boolean;
    path?: string;
    error?: string;
  };
  scipIndexers: {
    scipPython: { available: boolean; error?: string };
    scipTypeScript: { available: boolean; error?: string };
  };
  tools?: {
    total: number;
    categories: MCPToolCategory[];
  };
}

// ============================================================================
// Telemetry Types
// ============================================================================

export interface TelemetryContext {
  sessionId: string;
  userId: string;
  repoHash: string;
  repoName: string;
  ideType: 'claude-code';
  extensionVersion: string;
  telemetryEnabled: boolean;
  githubUsername?: string;
}

// ============================================================================
// SCIP Installer Types
// ============================================================================

export interface ScipStatus {
  scipPython: {
    available: boolean;
    installed: boolean;
    error?: string;
  };
  scipTypeScript: {
    available: boolean;
    installed: boolean;
    error?: string;
  };
}

// ============================================================================
// Agent Setup Types
// ============================================================================

export interface AgentSetupResult {
  installed: boolean;
  path: string | null;
  error?: string;
}

// ============================================================================
// Hybrid Mode Configuration
// ============================================================================

/**
 * Hybrid mode tool categories
 *
 * In hybrid mode, we expose ALL tools but categorize them by response time:
 * - IMMEDIATE: Tools that complete in <30s (safe for MCP timeout)
 * - ASYNC_JOB: Tools that return job IDs for background processing
 * - TEMPORAL: Tools that require completed temporal analysis
 */
export const HYBRID_MODE_TOOL_CATEGORIES = {
  IMMEDIATE: [
    // Agentic tools (backed by HEAD-only SCIP + Sentinel)
    'historepo_quick_safety_check',
    'historepo_why_does_this_exist',
    'historepo_search_then_impact',
    'historepo_request_clearance',
    'historepo_report_risk',
    'historepo_get_edit_context',
    // Semantic tools (HEAD-only SCIP)
    'analyze_symbol_impact',
    'find_symbol',
    'get_dependents',
    'search_symbols',
    // Sentinel tools (git heuristics)
    'analyze_patch_risk',
    'get_symbol_risk_profile',
    'check_zombie_pattern',
    'get_revert_history',
    'get_chestertons_fences',
    'check_refactor_safety',
    // SCIP tools
    'index_repository',
    'get_scip_status',
    // Original tools
    'historepo_status',
    'get_file_history',
    'get_commit_intent',
    'get_recent_changes',
    'get_file_blame',
    'search_commits_by_author',
  ],
  ASYNC_JOB: [
    // These return job_id immediately and run in background
    'historepo_start_full_analysis',
    'historepo_check_job_status',
    'historepo_cancel_job',
  ],
  TEMPORAL: [
    // These require temporal analysis to be completed first
    'get_symbol_evolution',
    'find_dependency_cycles',
    'get_breaking_changes_since',
    'predict_change_impact',
    'get_temporal_coupling',
    'historepo_architecture_audit',
    'historepo_file_deep_dive',
  ],
} as const;
