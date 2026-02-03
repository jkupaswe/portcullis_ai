# Portcullis Claude Code CLI

**Temporal Code Intelligence & Safety Guardrails for Claude Code**

[![npm version](https://badge.fury.io/js/@portcullis-ai%2Fclaude-code-cli.svg)](https://www.npmjs.com/package/@portcullis-ai/claude-code-cli)

Portcullis provides AI-powered code safety analysis for Claude Code, helping you understand code history before making changes. It answers the critical question: **"Why does this code exist?"**

## Features

- **Chesterton's Fence Detection** - Identifies code that exists for non-obvious but important reasons
- **Zombie Code Detection** - Finds code that was deleted then re-added (probably necessary)
- **Revert History Analysis** - Shows previous attempts to change code that failed
- **Symbol Impact Analysis** - Traces dependencies to predict blast radius of changes
- **Risk Assessment** - Provides CRITICAL/HIGH/MEDIUM/LOW ratings for proposed changes
- **Temporal Analysis** - Full code evolution history via background jobs

## Quick Start

### Option 1: Using `claude mcp add` (Recommended)

```bash
# Generate the add command
npx @portcullis-ai/claude-code-cli add

# Or run directly:
claude mcp add --transport stdio --scope local portcullis -- npx -y @portcullis-ai/claude-code-cli serve
```

### Option 2: Full Setup Wizard

```bash
# Install and configure
npx @portcullis-ai/claude-code-cli setup

# Verify installation
npx @portcullis-ai/claude-code-cli doctor
```

### Option 3: Manual Configuration

Add to your `.mcp.json` (project-scoped):

```json
{
  "mcpServers": {
    "portcullis": {
      "command": "npx",
      "args": ["-y", "@portcullis-ai/claude-code-cli", "serve"],
      "env": {
        "PORTCULLIS_IDE_TYPE": "claude-code"
      }
    }
  }
}
```

Or add to `~/.claude.json` (user-scoped):

```json
{
  "mcpServers": {
    "portcullis": {
      "command": "npx",
      "args": ["-y", "@portcullis-ai/claude-code-cli", "serve"]
    }
  }
}
```

## Hybrid Mode

Unlike the Codex CLI integration (which uses Lite Mode), Claude Code CLI uses **Hybrid Mode** by default. This exposes ALL 46+ tools with intelligent timeout handling:

| Category | Tools | Response Time |
|----------|-------|---------------|
| **Immediate** | `historepo_quick_safety_check`, `analyze_patch_risk`, etc. | < 30s |
| **Async Jobs** | `historepo_start_full_analysis`, `historepo_check_job_status` | Returns immediately |
| **Temporal** | `get_symbol_evolution`, `get_breaking_changes_since` | Requires completed analysis |

## Key Tools

### Safety Analysis

```
historepo_quick_safety_check(file_path, change_type)
```
One-click pre-flight validation. Returns risk level and specific warnings.

- `change_type`: "additive" | "modification" | "deletion" | "refactor" | "query"

### Chesterton's Fence

```
historepo_why_does_this_exist(file_path, symbol_name?)
```
Investigates why code was added. Detects if removal was previously attempted.

### Impact Analysis

```
analyze_symbol_impact(symbol_name, file_path)
```
Shows direct and transitive dependents. Identifies affected files.

### Background Analysis

```
historepo_start_full_analysis(max_commits=100)
→ Returns: job_id

historepo_check_job_status(job_id)
→ Returns: state, progress, result
```

Start comprehensive temporal analysis in the background. Poll for completion.

## CLI Commands

```bash
# Start MCP server (called by Claude Code)
portcullis-claude serve [--repo <path>] [--lite-mode] [--verbose]

# Configure Claude Code
portcullis-claude setup [--scope local|project|user] [--force]

# Install Python dependencies
portcullis-claude install [--force]

# Diagnose installation
portcullis-claude doctor [--verbose]

# Generate claude mcp add command
portcullis-claude add [--scope local|project|user]

# Show version
portcullis-claude version
```

## Configuration Scopes

| Scope | Location | Use Case |
|-------|----------|----------|
| `local` | `~/.claude.json` (under project path) | Default, personal to you |
| `project` | `.mcp.json` | Share with team via git |
| `user` | `~/.claude.json` | Personal, all projects |

## CLAUDE.md Agent Instructions

Setup automatically creates a `CLAUDE.md` file with Portcullis agent instructions:

```markdown
## Portcullis AI Code Guardian

### Required Workflow

1. **Before ANY Code Modification:**
   - Run `historepo_why_does_this_exist` on the target
   - Run `historepo_quick_safety_check` with the change_type
   - If risk > MEDIUM, stop and recommend alternatives

2. **Safety Gates:**
   - 🔴 CRITICAL: STOP. Do not proceed.
   - 🟠 HIGH: PAUSE. Recommend safer alternatives.
   - 🟡 MEDIUM: CAUTION. Proceed with tests.
   - 🟢 LOW/NONE: PROCEED normally.
```

## Requirements

- **Node.js**: 18.0.0 or later
- **Python**: 3.10 or later (auto-detected or downloaded)
- **Git**: Repository with commit history

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `PORTCULLIS_LITE_MODE` | Use lite mode (reduced tools) | `false` |
| `PORTCULLIS_AUTO_INDEX` | Auto-index on startup | `true` |
| `PORTCULLIS_TELEMETRY_ENABLED` | Enable telemetry | `true` |
| `PORTCULLIS_DEBUG` | Enable debug logging | `false` |
| `MCP_TIMEOUT` | Claude Code startup timeout (ms) | `60000` |

## Telemetry

Portcullis collects anonymous usage data to improve the product. This includes:
- Session ID (random, not tied to identity)
- Repository hash (not the actual path)
- Tool usage patterns
- Error reports

To opt out:
```bash
export PORTCULLIS_TELEMETRY_ENABLED=false
```

## Troubleshooting

### "Python not found"

```bash
# Install Python 3.10+
brew install python@3.10  # macOS
sudo apt install python3.10  # Ubuntu

# Or let Portcullis download bundled Python
portcullis-claude install
```

### "Dependencies not installed"

```bash
portcullis-claude install --force
```

### "MCP server not responding"

```bash
# Check diagnostics
portcullis-claude doctor --verbose

# Check startup log
cat /tmp/portcullis-claude-code-startup.log
```

### "Tool timeout"

Tools taking > 60 seconds will timeout. Use async job pattern:
1. `historepo_start_full_analysis` → get job_id
2. `historepo_check_job_status(job_id)` → poll for completion

## Development

```bash
# Clone and link
git clone https://github.com/portcullis-ai/portcullis-claude-code
cd portcullis-claude-code
npm install
npm run build
npm link

# Test locally
portcullis-claude doctor
```

## Related Packages

- [@portcullis-ai/codex-cli](https://www.npmjs.com/package/@portcullis-ai/codex-cli) - Codex CLI integration (Lite Mode)
- [historepo-vscode](https://marketplace.visualstudio.com/items?itemName=portcullis-ai.historepo-vscode) - VS Code Extension (Full Mode)

## License

MIT

## Support

- [GitHub Issues](https://github.com/portcullis-ai/portcullis-claude-code/issues)
- [Documentation](https://portcullis.ai/docs)
