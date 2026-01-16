# Portcullis AI: The Architectural Constable for AI-Assisted Development

**Agents optimize locally, destroy globally. Portcullis enforces what no LLM can see.**

[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![VS Code](https://img.shields.io/badge/VS%20Code-Extension-007ACC.svg)](https://marketplace.visualstudio.com/)

Portcullis AI (formerly Historepo.AI) provides an **independent security and validation layer** for AI-generated code. Before any change is applied, Portcullis validates it against historical patterns, dependency graphs, and architectural rules—enabling AI agents to self-correct with actionable feedback.

Built as an MCP (Model Context Protocol) server with a VS Code extension, it integrates seamlessly with GitHub Copilot and other AI coding assistants, exposing 35+ tools for safety checks, impact analysis, and temporal code intelligence.

---

## The Core Thesis

> **Agents optimize locally, destroy globally.** Portcullis is the Architectural Constable, using graph theory and temporal intelligence to enforce what no LLM can see: the historical patterns, dependency structures, and evolutionary context that make code safe to change.

### Why Post-Hoc Validation?

Research shows agents ignore approximately **30% of system prompt instructions**. Rather than trying to prevent bad changes through pre-hoc instructions, Portcullis validates after the agent writes code and provides actionable feedback:

- **More reliable**: No instruction-following variance
- **Self-correcting**: Agents can retry with specific feedback
- **Measurable**: Validation results are binary (pass/fail with reasons)

---

## Quick Start

### Option 1: VS Code Extension (Recommended)

1. **Install the Extension**: Search "Portcullis" in VS Code Marketplace
2. **Open a Git Repository**: Extension auto-detects and connects
3. **Start Analysis**: Use `@portcullis /analyze` in Copilot Chat
4. **Query**: `@portcullis /safety` before making changes

### Option 2: Manual Setup

1. **Install**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Set up SCIP indexers**:
   ```bash
   ./scripts/install_indexers.sh
   ```

3. **Configure environment**:
   ```bash
   cp .env.example .env
   # Add your GROQ_API_KEY (or OPENAI_API_KEY)
   ```

4. **Start server**:
   ```bash
   python run_server.py  # Auto-detects git repo
   ```

5. **In VS Code** (add to `settings.json`):
   ```json
   {
     "mcp.servers": {
       "portcullis": {
         "command": "python",
         "args": ["run_server.py"],
         "env": { "GROQ_API_KEY": "your-key" }
       }
     }
   }
   ```

---

## Core Capabilities

### Four-Layer Architecture

| Layer | Component | Purpose |
|-------|-----------|---------|
| **4. Agentic** | Composite Tools | One-click workflows for AI agents |
| **3. Sentinel** | History Guardian | Risk detection, zombie patterns, Chesterton's Fences |
| **2. Temporal** | Evolution Analysis | Symbol timelines, dependency graphs, breaking changes |
| **1. Foundation** | SCIP + Git + Ripgrep | Semantic indexing, git history, fast text search |

### Key Features

| Feature | Description | Primary Tool |
|---------|-------------|--------------|
| **Safety Checks** | Pre-flight validation before code changes | `historepo_quick_safety_check` |
| **Chesterton's Fence** | Understand why code exists before removing | `historepo_why_does_this_exist` |
| **Impact Analysis** | Dependency graphs with blast radius | `historepo_search_then_impact` |
| **Breaking Changes** | Detect risky refactors proactively | `get_breaking_changes_since` |
| **Living Legends** | LLM-generated file narratives | `historepo_file_deep_dive` |
| **Zombie Detection** | Find reintroduced deleted code | `check_zombie_pattern` |
| **Oscillation Tracking** | Detect flip-flop code patterns | `get_symbol_risk_profile` |

---

## Quick Reference: Which Tool to Use

| Scenario | Recommended Tool |
|----------|------------------|
| Before modifying any code | `historepo_quick_safety_check` |
| Before deleting "unused" code | `historepo_why_does_this_exist` |
| Understanding a file's history | `historepo_file_deep_dive` |
| Checking refactor safety | `validate_refactor_safety` |
| Comprehensive impact analysis | `historepo_search_then_impact` |
| Architectural review | `historepo_architecture_audit` |
| Initial repository setup | `install_scip_indexer` → `historepo_start_full_analysis` |
| Checking for breaking changes | `get_breaking_changes_since` |

---

## The Validation Loop

When an AI agent proposes a code change, Portcullis intercepts and validates:

```
Step 1: AGENT REQUEST
    Developer asks AI assistant to modify code
                    ↓
Step 2: CONTEXT INJECTION
    Portcullis provides historical context:
    • Current architectural state
    • Symbol stability scores
    • Chesterton's Fence warnings
                    ↓
Step 3: AGENT WRITES CODE
    AI generates the proposed changes
                    ↓
Step 4: VALIDATE DIFF
    Portcullis checks against:
    • Cycle detection
    • Historical patterns (reverted before?)
    • Zombie detection
    • Dependency impact
                    ↓
Step 5: RESULT
    ✅ APPROVED  → Commit the change
    🔄 FIXABLE   → Agent retries with feedback
    🚫 BLOCKED   → Requires human review
```

---

## Example Queries

### Safety Check Before Changes
```
@portcullis /safety
```
Output: Risk assessment with dependents, historical reverts, and recommendations.

### Understanding Code History
```
@portcullis /why does UserAuthenticator exist?
```
Output: When it was added, what bug prompted it, whether removal was attempted before.

### Impact Analysis
```
@portcullis Analyze the impact of modifying the CompressionEngine class
```
Output: 🔴 Critical risk (29 usages, 14 files), affected files, migration tips.

### Breaking Changes
```
@portcullis Show breaking changes in the last 20 commits
```
Output: Critical deletions, signature changes, and migration steps.

---

## The Calibrated Baseline Principle

Portcullis does **not impose arbitrary rules**. Instead, it learns thresholds from each repository's own history:

```
Threshold = average + 1 standard deviation (learned from repo history)
```

**Examples:**
- "You had 0 cycles, now you have 1" → **Regression (actionable)**
- "Cycles are bad" → **Dogma (not actionable)**

This makes enforcement **defensible** and **adoption-friendly**.

---

## Technology Stack

| Layer | Technology |
|-------|------------|
| **Frontend** | VS Code Extension (TypeScript) |
| **Protocol** | MCP (Model Context Protocol) |
| **Backend** | Python 3.10+ (AsyncIO) |
| **Indexing** | SCIP (scip-python, scip-typescript, etc.) |
| **Graphs** | Rustworkx (5-50x faster) / NetworkX |
| **LLM** | Groq (default), OpenAI, Anthropic, Ollama |
| **Storage** | JSON + gzip (~/.historepo) |
| **Telemetry** | PostHog (optional, privacy-respecting) |

---

## Installation Details

### Prerequisites
- **Python 3.10+** with pip
- **Git 2.20+** (worktree support required)
- **Node.js 16+** (for SCIP indexers)
- **LLM API Key**: Groq (free tier) or OpenAI

### Install SCIP Indexers

```bash
# Bash script (Linux/macOS)
./scripts/install_indexers.sh

# Or Python fallback
python scripts/setup_indexers.py --languages python typescript
```

### Environment Configuration

Create `.env` file:
```bash
GROQ_API_KEY=your-groq-key           # Or OPENAI_API_KEY
HISTOREPO_STORAGE_PATH=~/.historepo  # Default storage
MAX_PARALLEL_INDEXERS=4              # Concurrent worktrees
```

### Troubleshooting

| Issue | Solution |
|-------|----------|
| SCIP Not Found | Ensure `scip-python` in PATH; re-run installer |
| Worktree Errors | Git <2.20; upgrade or set `USE_WORKTREES=False` |
| LLM Rate Limits | Switch to local models or Ollama |

---

## Architecture Overview

```
VS Code Extension (portcullis-vscode)
    ↓ stdio (JSON-RPC 2.0)
MCP Server (mcp_server.py)
    ├── Agentic Tools (8)   → One-click workflows
    ├── Temporal Tools (10) → Symbol evolution
    ├── Sentinel Tools (6)  → Safety guardrails
    ├── Semantic Tools (4)  → Code queries
    ├── SCIP Tools (4)      → Indexing
    └── Installer Tools (3) → Setup
    ↓
Services Layer:
    ├── TemporalSCIPService  → 8-phase analysis pipeline
    ├── SentinelService      → Risk detection
    ├── DependencyTracker    → Graph building
    └── LegendService        → LLM narratives
    ↓
Storage (~/.historepo):
    ├── SCIP indices (.gz)
    ├── Dependency graphs
    └── Living Legends (JSON)
```

---

## Performance

| Operation | Time | Notes |
|-----------|------|-------|
| Full index (100 commits) | 60-90s | 4 parallel worktrees |
| Incremental index | 2-5s | Changed files only |
| Safety check query | <500ms | Cached graphs |
| Impact analysis | <1s | BFS traversal |

---

## Developer Setup (Local Development & Testing)

This section is for developers who want to run the MCP server locally for debugging, testing, or contributing to Portcullis.

### Prerequisites

- **Python 3.10+** with pip
- **Node.js 18+** with npm
- **Git 2.20+**
- **VS Code** with GitHub Copilot extension
- **SCIP Indexers** for your target language(s) - see Step 1 below

### 1. Install SCIP Indexers (Required)

SCIP indexers are **required** for local development. They provide the semantic code analysis that powers Portcullis's temporal intelligence features. Without them, `analyze_repository_temporal` cannot perform proper symbol extraction.

**For Python repositories:**
```bash
npm install -g @sourcegraph/scip-python
```

**For TypeScript/JavaScript repositories:**
```bash
npm install -g @sourcegraph/scip-typescript
```

**For multiple languages**, use the install script:
```bash
cd historepo_ai
./scripts/install_indexers.sh
# or for specific languages:
python scripts/setup_indexers.py --languages python typescript java go
```

Verify installation:
```bash
scip-python --version   # Should output version number
scip-typescript --version
```

### 2. Running the MCP Server Locally

The MCP server is the backend that provides temporal code intelligence tools.

```bash
# Navigate to the MCP server directory
cd historepo_ai

# Create and activate a virtual environment (recommended)
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Copy and configure environment variables
cp .env.example .env
# Edit .env to add your API keys (optional - defaults to proxy)

# Run the server
python run_server.py
```

The server will auto-detect the git repository from the current working directory.

**Note on SCIP Protobuf:** The SCIP protocol buffer file (`scip_pb2.py`) is pre-generated and committed to the repo. No additional protobuf compilation is required.

**Environment Configuration Options:**

| Variable | Description | Default |
|----------|-------------|---------|
| `LLM_PROVIDER` | LLM provider (`proxy`, `groq`, `openai`, `ollama`) | `proxy` |
| `GROQ_API_KEY` | Groq API key (free tier available) | - |
| `OPENAI_API_KEY` | OpenAI API key | - |
| `DEBUG` | Enable debug logging | `False` |
| `LOG_LEVEL` | Logging level (`debug`, `info`, `warn`) | `info` |

### 3. Connecting VS Code to Local MCP Server

To test the MCP server with VS Code and GitHub Copilot, configure your VS Code settings:

**Option A: Using settings.json**

Add to your VS Code `settings.json` (Cmd/Ctrl+Shift+P → "Preferences: Open User Settings (JSON)"):

```json
{
  "mcp.servers": {
    "portcullis-dev": {
      "command": "python",
      "args": ["/absolute/path/to/portcullis_ai/historepo_ai/run_server.py"],
      "cwd": "/path/to/your/test/repository",
      "env": {
        "DEBUG": "True",
        "LOG_LEVEL": "debug"
      }
    }
  }
}
```

**Option B: Using VS Code MCP extension UI**

1. Open VS Code Command Palette (Cmd/Ctrl+Shift+P)
2. Run "MCP: Add Server"
3. Select "Command" as transport type
4. Enter the path to `run_server.py`

### 4. Packaging the VS Code Extension (.vsix)

To build a local `.vsix` package for testing the full end-to-end flow:

```bash
# Navigate to the VS Code extension directory
cd historepo-vscode

# Install dependencies
npm install

# Package the extension (compiles TypeScript, bundles Python server, creates .vsix)
npm run package
```

This will create a file like `portcullis-vscode-0.1.5.vsix` in the `historepo-vscode` directory.

### 5. Installing the Local Extension

**Option A: Via VS Code UI**

1. Open VS Code
2. Go to Extensions view (Cmd/Ctrl+Shift+X)
3. Click the `...` menu (top-right of Extensions panel)
4. Select "Install from VSIX..."
5. Navigate to and select the `.vsix` file

**Option B: Via Command Line**

```bash
code --install-extension historepo-vscode/portcullis-vscode-0.1.5.vsix
```

### 6. Testing the Full E2E Flow

After installing the extension:

1. **Open a Git repository** in VS Code
2. **Initialize Portcullis**: Click the Portcullis icon in the Activity Bar → "Initialize Portcullis"
3. **Analysis runs automatically**: Once initialized, repository analysis starts automatically — no manual action required
4. **Test in Copilot Chat**: Type `@portcullis /status` to verify connection
5. **Run Safety Check**: Open a file and type `@portcullis /safety`

**Troubleshooting Analysis Issues:**

If analysis fails or you need to re-run it, use the Command Palette (Cmd/Ctrl+Shift+P):
- **Re-run analysis**: `Portcullis: Start Full Analysis`
- **Clear cache and re-run**: `Portcullis: Clear Cache` then `Portcullis: Start Full Analysis`

### 7. Development Scripts Reference

| Script | Directory | Purpose |
|--------|-----------|---------|
| `npm run compile` | historepo-vscode | Compile TypeScript (dev mode) |
| `npm run watch` | historepo-vscode | Watch mode for development |
| `npm run package` | historepo-vscode | Build .vsix for distribution |
| `python run_server.py` | historepo_ai | Start MCP server |
| `./scripts/install_indexers.sh` | historepo_ai | Install SCIP language indexers |
| `python scripts/setup_indexers.py` | historepo_ai | Python-based indexer setup |

### 8. Debugging Tips

- **View MCP logs**: In VS Code, open Output panel → select "Portcullis" from dropdown
- **Enable debug logging**: Set `portcullis.debugLogging: true` in VS Code settings
- **Test MCP tools directly**: Use VS Code's MCP debugging capabilities
- **Check server startup**: Look for `[Historepo.AI] Using repo:` messages in stderr

---

## Contributing

1. Fork → Branch (`feat/your-feature`)
2. Install dev deps: `pip install -r requirements-dev.txt`
3. Run tests: `pytest tests/ --cov=src`
4. Lint: `ruff check src/`
5. Submit PR with changelog entry

See [CONTRIBUTING.md](CONTRIBUTING.md) for detailed guidelines.

---

## Documentation

- **[ARCHITECTURE.md](ARCHITECTURE.md)** - System architecture for CTO onboarding
- **[TECHNICAL_WHITEPAPER.md](TECHNICAL_WHITEPAPER.md)** - Exhaustive technical reference
- **[PRIVACY_POLICY.md](PRIVACY_POLICY.md)** - Data handling practices

---

## License

MIT License — use freely, attribute back.

Inspired by SCIP (Sourcegraph), MCP (Anthropic), and the principle that **understanding history prevents repeating mistakes**.

---

## Support

- **Issues**: [GitHub Issues](https://github.com/jkupaswe/portcullis_ai/issues)
- **Documentation**: See ARCHITECTURE.md and TECHNICAL_WHITEPAPER.md
