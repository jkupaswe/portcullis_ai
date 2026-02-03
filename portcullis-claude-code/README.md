# @portcullis-ai/claude-code-cli

Portcullis AI Code Guardian integration for Claude Code CLI.

## Overview

This package provides an MCP (Model Context Protocol) server that integrates Portcullis's code intelligence and safety analysis tools with Claude Code CLI. It enables Claude to perform safety checks, risk assessments, and historical code analysis before making changes.

**Key Features:**
- **Lite+ Mode**: Optimized for CLI usage with async job support for long-running analysis
- **Temporal Code Intelligence**: Understand code history, patterns, and risks
- **Safety Guardrails**: Risk assessment, revert detection, zombie code detection
- **CLAUDE.md Integration**: Automatic agent instructions for consistent behavior

## Installation

```bash
npm install -g @portcullis-ai/claude-code-cli
```

## Setup

### 1. Install Python Dependencies

Portcullis requires Python 3.10+ and several dependencies:

```bash
portcullis-claude install
```

### 2. Configure Claude Code CLI

Add Portcullis as an MCP server:

```bash
portcullis-claude setup
```

This creates `.mcp.json` in your project (or `~/.claude.json` with `--global`) and installs the Portcullis agent instructions in `CLAUDE.md`.

### 3. Verify Installation

Run diagnostics to ensure everything is configured correctly:

```bash
portcullis-claude doctor
```

## Usage

Once configured, Portcullis launches automatically when Claude Code CLI connects to your project. The following MCP tools become available in **Lite+ Mode**:

### Agentic Tools (High-Level)
- `historepo_quick_safety_check` - Pre-flight safety assessment
- `historepo_why_does_this_exist` - Chesterton's Fence analysis
- `historepo_search_then_impact` - Two-phase cross-file impact analysis
- `historepo_get_edit_context` - Pre-task context injection

### Async Job Tools (Background Analysis)
- `historepo_start_full_analysis` - Start comprehensive temporal analysis
- `historepo_check_job_status` - Poll for job completion
- `historepo_cancel_job` - Cancel running analysis

### Sentinel Tools (Safety)
- `analyze_patch_risk` - Diff risk assessment
- `get_symbol_risk_profile` - Historical risk analysis
- `check_zombie_pattern` - Reintroduced code detection
- `get_revert_history` - Past revert tracking
- `get_chestertons_fences` - Load-bearing code detection

### Semantic Tools (Code Intelligence)
- `find_symbol` - Symbol lookup
- `get_dependents` - Dependent symbol discovery
- `analyze_symbol_impact` - Impact analysis

## CLI Commands

```bash
portcullis-claude serve      # Start MCP server (used by Claude Code)
portcullis-claude install    # Install Python dependencies
portcullis-claude setup      # Configure Claude Code CLI
portcullis-claude doctor     # Diagnose installation
portcullis-claude version    # Show version
```

### Setup Options

```bash
portcullis-claude setup --global      # Configure ~/.claude.json instead of .mcp.json
portcullis-claude setup --force       # Overwrite existing configuration
portcullis-claude setup --skip-agent  # Skip CLAUDE.md installation
```

### Serve Options

```bash
portcullis-claude serve --full-mode   # Enable all tools (including full temporal)
portcullis-claude serve --lite-mode   # Use lite mode (no async jobs)
portcullis-claude serve --verbose     # Enable verbose logging
```

## Lite+ Mode vs Full Mode

**Lite+ Mode (Default)**: Optimized for CLI usage
- Fast startup, no blocking temporal analysis
- Async job support for full analysis via `historepo_start_full_analysis`
- 50-second tool timeout (stricter for CLI reliability)
- 25+ tools available

**Full Mode**: All features enabled
- Full temporal analysis pipeline
- May cause timeout issues with long-running analysis
- 35+ tools available
- Use with `--full-mode` flag

## Configuration Files

### .mcp.json (Project-level, default)

```json
{
  "mcpServers": {
    "portcullis-ai": {
      "command": "portcullis-claude",
      "args": ["serve"],
      "env": {
        "PORTCULLIS_LITE_PLUS_MODE": "true",
        "PORTCULLIS_AUTO_INDEX": "true"
      }
    }
  }
}
```

### ~/.claude.json (User-level, with --global)

Same structure as above, but applies to all projects.

### CLAUDE.md (Agent Instructions)

Portcullis adds a section to `CLAUDE.md` with:
- Chesterton's Fence workflow
- Risk interpretation guidelines
- Available tools documentation
- Response format templates

## Python Runtime

Portcullis requires Python 3.10+ to run the MCP server backend. The CLI resolves Python in this order:

1. **System Python** - Checks `python3`, `python`, and well-known paths
2. **Bundled Python** - Uses pre-bundled runtime from `python/runtime/`
3. **Auto-download** - Downloads Python 3.10.13 from [python-build-standalone](https://github.com/indygreg/python-build-standalone)

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `PORTCULLIS_LITE_PLUS_MODE` | Enable lite+ mode with async jobs | `true` |
| `PORTCULLIS_LITE_MODE` | Enable lite mode (legacy) | `false` |
| `PORTCULLIS_AUTO_INDEX` | Auto-index HEAD on startup | `true` |
| `PORTCULLIS_MAX_TOOL_TIMEOUT` | Maximum tool execution time (seconds) | `50` |
| `PORTCULLIS_TELEMETRY_ENABLED` | Enable anonymous telemetry | `true` |

## Requirements

- Node.js 18+
- Python 3.10+ (auto-downloaded if not available)
- Git (for repository analysis)

## License

MIT
