# Portcullis Integration Guide: Goose, Aider, and Claude Code

This guide provides specific instructions for integrating Portcullis's temporal code intelligence into three popular AI coding agents: **Goose**, **Aider**, and **Claude Code**.

All three agents support the **Model Context Protocol (MCP)**, which is Portcullis's native integration mechanism.

---

## Prerequisites

### 1. Install Portcullis Backend

```bash
# Clone and setup
cd /path/to/your/projects
git clone https://github.com/your-org/portcullis_ai.git
cd portcullis_ai/historepo_ai

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Verify installation
python run_server.py --help
```

### 2. Note the Server Path

You'll need the absolute path to `run_server.py`:

```bash
# Get the full path
realpath historepo_ai/run_server.py
# Example output: /home/user/portcullis_ai/historepo_ai/run_server.py
```

---

## 1. Claude Code Integration

Claude Code has native MCP support via its configuration system.

### Method 1: CLI Configuration (Recommended)

```bash
# Add Portcullis as an MCP server
claude mcp add portcullis \
  --scope user \
  -- python /path/to/portcullis_ai/historepo_ai/run_server.py
```

### Method 2: Direct JSON Configuration

Create or edit `~/.claude/settings.json`:

```json
{
  "mcpServers": {
    "portcullis": {
      "command": "python",
      "args": ["/path/to/portcullis_ai/historepo_ai/run_server.py"],
      "cwd": "/path/to/your/target/repo",
      "env": {
        "HISTOREPO_AUTO_REPO": "/path/to/your/target/repo"
      }
    }
  }
}
```

### Method 3: Project-Specific Configuration

Create `.claude/settings.json` in your project root:

```json
{
  "mcpServers": {
    "portcullis": {
      "command": "python",
      "args": ["/path/to/portcullis_ai/historepo_ai/run_server.py"],
      "env": {}
    }
  }
}
```

### Verify Integration

```bash
# List configured MCP servers
claude mcp list

# Test the connection
claude mcp get portcullis
```

### Using Portcullis in Claude Code

Once configured, Portcullis tools are available with the `mcp__portcullis__` prefix:

```
# In your Claude Code session, you can ask:

"Use mcp__portcullis__quick_safety_check to analyze src/auth.py"

"Before I refactor this function, use mcp__portcullis__historepo_why_does_this_exist
to understand why this code was written"

"Run mcp__portcullis__analyze_patch_risk on my current git diff"
```

### Available Tools in Claude Code

| Tool Name | Description |
|-----------|-------------|
| `mcp__portcullis__quick_safety_check` | Check if file is safe to modify |
| `mcp__portcullis__historepo_why_does_this_exist` | Chesterton's Fence analysis |
| `mcp__portcullis__get_symbol_evolution` | Track symbol history |
| `mcp__portcullis__analyze_patch_risk` | Risk assessment for changes |
| `mcp__portcullis__get_chestertons_fences` | Find defensive code patterns |
| `mcp__portcullis__predict_change_impact` | Dependency impact analysis |
| `mcp__portcullis__check_zombie_pattern` | Detect reintroduced deleted code |
| `mcp__portcullis__architecture_audit` | Full codebase health check |

---

## 2. Goose Integration

Goose (by Block) has first-class MCP support as it's built on the protocol.

### Method 1: Configuration File

Edit `~/.config/goose/config.yaml` (or create it):

```yaml
# Goose configuration with Portcullis MCP server
extensions:
  portcullis:
    type: mcp
    command: python
    args:
      - /path/to/portcullis_ai/historepo_ai/run_server.py
    env:
      HISTOREPO_AUTO_REPO: "${GOOSE_WORKING_DIR}"
```

### Method 2: Per-Project Configuration

Create `goose.yaml` in your project root:

```yaml
extensions:
  portcullis:
    type: mcp
    command: python
    args:
      - /path/to/portcullis_ai/historepo_ai/run_server.py
```

### Method 3: Docker Compose (For Isolation)

Create `docker-compose.goose.yml`:

```yaml
version: '3.8'
services:
  portcullis:
    build:
      context: /path/to/portcullis_ai
      dockerfile: Dockerfile
    volumes:
      - ${PWD}:/workspace:ro
      - ~/.historepo:/root/.historepo
    environment:
      - HISTOREPO_AUTO_REPO=/workspace
    stdin_open: true
    tty: true

  goose:
    image: ghcr.io/block/goose:latest
    depends_on:
      - portcullis
    volumes:
      - ${PWD}:/workspace
    environment:
      - MCP_PORTCULLIS_URL=stdio://portcullis
```

### Using with Goose Hints

Create `.goosehints` in your project:

```markdown
# Project Guidelines

## Code Safety Rules

Before modifying any code:
1. Use the `quick_safety_check` tool to verify the file is safe to modify
2. For functions older than 30 days, use `historepo_why_does_this_exist` first
3. Check `analyze_patch_risk` before committing changes

## Required Checks

- Always run `architecture_audit` before major refactors
- Use `predict_change_impact` when modifying public APIs
- Check `get_symbol_evolution` for any function with >5 changes
```

### Goose Session Example

```
$ goose

🦆 Goose AI Agent
Connected to: portcullis (MCP)

You: I want to refactor the authentication module

Goose: Before refactoring, let me check the safety profile of the auth module.

[Calling portcullis.quick_safety_check with file="src/auth/handler.py"]

Result:
⚠️ MEDIUM RISK
- Symbol `validate_token` was reverted in commit abc123 (2 months ago)
- Reason: "Broke SSO integration"
- Recommendation: Preserve the token validation flow

Let me also check why specific code exists...

[Calling portcullis.historepo_why_does_this_exist]
...
```

---

## 3. Aider Integration

Aider can be integrated with Portcullis through **AiderDesk** (recommended) or the **mcpm-aider** tool.

### Method 1: AiderDesk with MCP (Recommended)

AiderDesk provides a GUI wrapper around Aider with native MCP support.

1. **Install AiderDesk**:
```bash
pip install aiderdesk
```

2. **Configure MCP Server** in AiderDesk settings:

```json
{
  "mcp": {
    "servers": {
      "portcullis": {
        "command": "python",
        "args": ["/path/to/portcullis_ai/historepo_ai/run_server.py"],
        "env": {}
      }
    }
  }
}
```

3. **Launch AiderDesk**:
```bash
aiderdesk --mcp-server portcullis
```

### Method 2: Aider CLI with Custom Commands

Create a wrapper script `aider-with-portcullis.sh`:

```bash
#!/bin/bash

# Start Portcullis MCP server in background
python /path/to/portcullis_ai/historepo_ai/run_server.py &
PORTCULLIS_PID=$!

# Create a named pipe for communication
PIPE=/tmp/portcullis_pipe_$$
mkfifo $PIPE

# Function to call Portcullis tools
portcullis_check() {
    echo '{"method": "tools/call", "params": {"name": "quick_safety_check", "arguments": {"file_path": "'$1'"}}}' | \
    python -c "
import json, sys
from mcp.client import Client
# ... MCP client code
"
}

# Export function for aider
export -f portcullis_check

# Start aider with custom commands
aider --message-file <(cat << 'EOF'
Before modifying any file, run: /run portcullis_check {filename}
Check the output before proceeding with changes.
EOF
)

# Cleanup
kill $PORTCULLIS_PID 2>/dev/null
rm -f $PIPE
```

### Method 3: Aider with Pre-commit Hook

Create `.aider/pre-edit-hook.py`:

```python
#!/usr/bin/env python3
"""
Pre-edit hook that consults Portcullis before Aider modifies files.
"""
import subprocess
import json
import sys

def check_safety(file_path: str) -> dict:
    """Call Portcullis safety check via MCP."""
    # Start MCP server and query
    proc = subprocess.Popen(
        ['python', '/path/to/portcullis_ai/historepo_ai/run_server.py'],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )

    request = json.dumps({
        "jsonrpc": "2.0",
        "method": "tools/call",
        "params": {
            "name": "quick_safety_check",
            "arguments": {"file_path": file_path}
        },
        "id": 1
    })

    stdout, _ = proc.communicate(input=request.encode(), timeout=30)
    return json.loads(stdout)

def main():
    file_path = sys.argv[1] if len(sys.argv) > 1 else None
    if not file_path:
        return 0

    result = check_safety(file_path)
    risk_level = result.get('risk_level', 'UNKNOWN')

    if risk_level in ['CRITICAL', 'HIGH']:
        print(f"⚠️  BLOCKED: {file_path} has {risk_level} risk")
        print(f"Reason: {result.get('reason', 'Unknown')}")
        return 1

    return 0

if __name__ == '__main__':
    sys.exit(main())
```

### Aider Configuration (.aider.conf.yml)

```yaml
# .aider.conf.yml
model: gpt-4
auto-commits: false

# Custom system prompt with Portcullis awareness
system-prompt: |
  You have access to Portcullis temporal code intelligence.
  Before modifying code:
  1. Consider if the code might exist for historical reasons
  2. Check for reverted patterns in the codebase
  3. Be cautious with code marked as "Chesterton's Fence"

  When asked to refactor, first understand WHY the code exists.
```

---

## 4. Universal MCP Integration Pattern

For any MCP-compatible agent, use this pattern:

### MCP Server Manifest

Create `portcullis-mcp-manifest.json`:

```json
{
  "name": "portcullis",
  "version": "1.0.0",
  "description": "Temporal code intelligence for AI coding agents",
  "protocol": "mcp",
  "transport": "stdio",
  "command": {
    "executable": "python",
    "args": ["run_server.py"],
    "cwd": "/path/to/portcullis_ai/historepo_ai"
  },
  "tools": [
    {
      "name": "quick_safety_check",
      "description": "Check if a file is safe to modify based on historical patterns"
    },
    {
      "name": "historepo_why_does_this_exist",
      "description": "Understand why code exists (Chesterton's Fence analysis)"
    },
    {
      "name": "analyze_patch_risk",
      "description": "Assess risk level of proposed changes"
    },
    {
      "name": "get_symbol_evolution",
      "description": "Track how a symbol has changed over time"
    },
    {
      "name": "predict_change_impact",
      "description": "Predict downstream impact of changes"
    },
    {
      "name": "architecture_audit",
      "description": "Full codebase health and architecture check"
    }
  ],
  "capabilities": {
    "temporal_analysis": true,
    "dependency_graphs": true,
    "revert_detection": true,
    "zombie_detection": true
  }
}
```

---

## 5. Recommended Workflows

### Workflow 1: Pre-Edit Safety Check

```mermaid
graph LR
    A[User Request] --> B[Agent Plans Edit]
    B --> C{Portcullis Safety Check}
    C -->|Safe| D[Agent Edits Code]
    C -->|Risky| E[Agent Asks for Context]
    E --> F[Portcullis: Why Does This Exist?]
    F --> G[Agent Makes Informed Decision]
    D --> H[Commit]
    G --> H
```

### Workflow 2: Post-Commit Validation

```mermaid
graph LR
    A[Agent Commits] --> B[Portcullis: Analyze Patch Risk]
    B --> C{Risk Level}
    C -->|Low/Medium| D[Accept Commit]
    C -->|High/Critical| E[Revert & Retry]
    E --> F[Agent Gets Feedback]
    F --> A
```

### Workflow 3: Architecture-Aware Refactoring

```mermaid
graph TD
    A[Refactor Request] --> B[Portcullis: Architecture Audit]
    B --> C[Identify Hot Spots]
    C --> D[Portcullis: Get Chesterton's Fences]
    D --> E[Agent Plans with Constraints]
    E --> F[Portcullis: Predict Impact]
    F --> G{Impact Acceptable?}
    G -->|Yes| H[Execute Refactor]
    G -->|No| I[Narrow Scope]
    I --> E
```

---

## 6. Tool Reference

### Core Safety Tools

| Tool | Use Case | Input | Output |
|------|----------|-------|--------|
| `quick_safety_check` | Before any edit | `file_path` | Risk level + reasons |
| `analyze_patch_risk` | Before commit | `diff` or `file_path` | Detailed risk report |
| `historepo_why_does_this_exist` | Understanding code | `file_path`, `line_range` | Historical context |

### Temporal Analysis Tools

| Tool | Use Case | Input | Output |
|------|----------|-------|--------|
| `get_symbol_evolution` | Track changes | `symbol_name` | Timeline of changes |
| `get_breaking_changes_since` | Impact assessment | `commit_sha` | Breaking changes list |
| `get_chestertons_fences` | Find defensive code | `file_path` | Annotated code blocks |

### Dependency Tools

| Tool | Use Case | Input | Output |
|------|----------|-------|--------|
| `predict_change_impact` | Cascade analysis | `symbol_name` | Affected symbols/files |
| `get_dependency_metrics` | Health check | `file_path` | Coupling scores |
| `check_circular_dependencies` | Architecture | None | Cycle report |

### Agentic Composite Tools

| Tool | Use Case | Input | Output |
|------|----------|-------|--------|
| `architecture_audit` | Full analysis | None | Complete health report |
| `safe_refactor_check` | Pre-refactor | `target`, `plan` | Go/no-go decision |
| `investigate_symbol` | Deep dive | `symbol_name` | Full context package |

---

## 7. Environment Variables

Configure Portcullis behavior via environment variables:

```bash
# Required for target repository
HISTOREPO_AUTO_REPO=/path/to/target/repo

# LLM Provider (for narrative generation)
PORTCULLIS_LLM_PROVIDER=groq  # groq, openai, anthropic, ollama
GROQ_API_KEY=your_key_here

# Optional: Telemetry
PORTCULLIS_TELEMETRY=false  # Disable telemetry

# Optional: Parallel workers
PORTCULLIS_MAX_WORKERS=4  # Parallel SCIP indexing workers
```

---

## 8. Troubleshooting

### Common Issues

| Issue | Cause | Solution |
|-------|-------|----------|
| "No git repo found" | Wrong CWD | Set `HISTOREPO_AUTO_REPO` env var |
| "Tool not found" | Server not started | Check MCP server logs |
| Slow responses | First-time indexing | Wait for SCIP index to complete |
| Memory errors | Large repo | Reduce `PORTCULLIS_MAX_WORKERS` |

### Debug Mode

```bash
# Run with verbose logging
PORTCULLIS_DEBUG=true python run_server.py 2>portcullis.log
```

### Test MCP Connection

```python
# test_mcp.py
import asyncio
from mcp import Client

async def test():
    client = Client()
    await client.connect_stdio(
        command="python",
        args=["/path/to/portcullis_ai/historepo_ai/run_server.py"]
    )

    # List available tools
    tools = await client.list_tools()
    print(f"Available tools: {[t.name for t in tools]}")

    # Test a tool
    result = await client.call_tool("quick_safety_check", {
        "file_path": "src/main.py"
    })
    print(f"Result: {result}")

asyncio.run(test())
```

---

## Summary

| Agent | Integration Method | Complexity | Best For |
|-------|-------------------|------------|----------|
| **Claude Code** | Native MCP config | Low | Claude users, enterprise |
| **Goose** | Config YAML + hints | Low | Open source, Docker users |
| **Aider** | AiderDesk or hooks | Medium | CLI-first developers |

All three agents can leverage Portcullis's full 35-tool suite through MCP, enabling temporal code intelligence to inform AI-assisted coding decisions.
