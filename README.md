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
