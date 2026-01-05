# Portcullis AI (Historepo.AI) - System Architecture Document

> **For New CTOs**: This document provides a comprehensive mental model of the Portcullis AI (also known as Historepo.AI) system architecture, key components, workflows, and capabilities.

---

## Table of Contents

1. [Executive Summary](#executive-summary)
2. [High-Level Architecture](#high-level-architecture)
3. [Core Components](#core-components)
4. [Data Flow & Workflows](#data-flow--workflows)
5. [Key Files Reference](#key-files-reference)
6. [Service Layer Deep Dive](#service-layer-deep-dive)
7. [Integration Points](#integration-points)
8. [Storage & Persistence](#storage--persistence)
9. [Extension & Deployment](#extension--deployment)
10. [Key Concepts & Domain Knowledge](#key-concepts--domain-knowledge)

---

## Executive Summary

**Portcullis AI (Historepo.AI)** is a **Temporal Code Intelligence Platform** that transforms Git commit histories into actionable insights for AI-assisted development. It enables:

- **3D Code Understanding**: Structure (semantic graphs) × Time (commit timelines) × Intent (narrative insights)
- **AI Safety Guardrails**: Prevents AI coding assistants from making harmful changes by understanding code history
- **Breaking Change Detection**: Proactive alerts for risky refactors
- **Chesterton's Fence**: Understanding "why" code exists before removing it

### Technology Stack

| Layer | Technology |
|-------|------------|
| **Frontend** | VS Code Extension (TypeScript) |
| **Protocol** | MCP (Model Context Protocol) - Anthropic's standard |
| **Backend** | Python 3.10+ (AsyncIO) |
| **Indexing** | SCIP (Semantic Code Intelligence Protocol) |
| **LLM** | Groq (default), OpenAI, Anthropic, Ollama, or Proxy |
| **Storage** | JSON-based file storage (~/.historepo) |
| **Graphs** | NetworkX / rustworkx |

---

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              VS Code IDE                                     │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                    historepo-vscode Extension                        │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐  │   │
│  │  │ Chat         │  │ Status Bar   │  │ Tree Views               │  │   │
│  │  │ Participant  │  │ & Progress   │  │ (Jobs, History, Alerts)  │  │   │
│  │  │ @historepo   │  │              │  │                          │  │   │
│  │  └──────┬───────┘  └──────────────┘  └──────────────────────────┘  │   │
│  │         │                                                            │   │
│  │  ┌──────▼───────────────────────────────────────────────────────┐   │   │
│  │  │              MCP Client (JSON-RPC over stdio)                 │   │   │
│  │  │              src/mcp/client.ts                                │   │   │
│  │  └──────┬───────────────────────────────────────────────────────┘   │   │
│  └─────────┼────────────────────────────────────────────────────────────┘   │
└────────────┼────────────────────────────────────────────────────────────────┘
             │ stdio (JSON-RPC 2.0)
             ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                         historepo_ai (Python Backend)                        │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                    MCP Server (mcp_server.py)                        │   │
│  │  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐   │   │
│  │  │ Agentic     │ │ Temporal    │ │ Semantic    │ │ Sentinel    │   │   │
│  │  │ Tools       │ │ Tools       │ │ Tools       │ │ Tools       │   │   │
│  │  └──────┬──────┘ └──────┬──────┘ └──────┬──────┘ └──────┬──────┘   │   │
│  └─────────┼───────────────┼───────────────┼───────────────┼────────────┘   │
│            │               │               │               │                 │
│  ┌─────────▼───────────────▼───────────────▼───────────────▼────────────┐   │
│  │                         Services Layer                                │   │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐   │   │
│  │  │ Git      │ │ LLM      │ │ SCIP     │ │ Temporal │ │ Sentinel │   │   │
│  │  │ Service  │ │ Service  │ │ Service  │ │ Service  │ │ Service  │   │   │
│  │  └────┬─────┘ └────┬─────┘ └────┬─────┘ └────┬─────┘ └────┬─────┘   │   │
│  └───────┼────────────┼────────────┼────────────┼────────────┼──────────┘   │
│          │            │            │            │            │               │
│  ┌───────▼────────────▼────────────▼────────────▼────────────▼──────────┐   │
│  │                         Storage Layer                                 │   │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────────────┐    │   │
│  │  │ JSON     │ │ SCIP     │ │ Sentinel │ │ Git Worktrees        │    │   │
│  │  │ Store    │ │ Store    │ │ Store    │ │ (Parallel Indexing)  │    │   │
│  │  └──────────┘ └──────────┘ └──────────┘ └──────────────────────┘    │   │
│  └──────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────┘
             │
             ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              External Services                               │
│  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────────────┐  │
│  │ Git Repository   │  │ LLM Providers    │  │ Cloudflare Worker        │  │
│  │ (Local .git)     │  │ (Groq/OpenAI/    │  │ (LLM Proxy for pilots)   │  │
│  │                  │  │  Anthropic)      │  │                          │  │
│  └──────────────────┘  └──────────────────┘  └──────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Core Components

### 1. VS Code Extension (`historepo-vscode/`)

**Purpose**: Frontend integration providing UI, commands, and GitHub Copilot integration.

| Component | File | Purpose |
|-----------|------|---------|
| **Extension Entry** | `src/extension.ts` | Lifecycle management, component wiring |
| **MCP Client** | `src/mcp/client.ts` | JSON-RPC communication with Python backend |
| **MCP Lifecycle** | `src/mcp/lifecycle.ts` | Spawns/manages Python subprocess |
| **Chat Participant** | `src/chat/participant.ts` | @historepo integration in Copilot Chat |
| **Job Manager** | `src/jobs/jobManager.ts` | Background job tracking & polling |
| **Status Bars** | `src/statusBar/*.ts` | MCP status & job progress indicators |
| **Tree Views** | `src/views/*.ts` | Jobs, History, Alerts panels |

**Key Commands**:
- `historepo.initialize` - Start backend
- `historepo.startAnalysis` - Full repository analysis
- `historepo.quickSafetyCheck` - Safety check before changes
- `historepo.whyDoesThisExist` - Chesterton's Fence analysis

### 2. Python Backend (`historepo_ai/`)

**Purpose**: Core analysis engine, MCP server, and all intelligence services.

| Component | Location | Purpose |
|-----------|----------|---------|
| **Entry Point** | `run_server.py` | Auto-detects git repo, starts MCP server |
| **MCP Server** | `src/server/mcp_server.py` | Tool routing, service initialization |
| **Tool Modules** | `src/server/*_tools.py` | Tool implementations by category |
| **Services** | `src/services/` | Core analysis engines |
| **Models** | `src/models/` | Data structures & schemas |
| **Storage** | `src/storage/` | Persistence layer |

---

## Data Flow & Workflows

### Workflow 1: Full Repository Analysis

```
User clicks "Start Analysis" in VS Code
         │
         ▼
┌────────────────────────┐
│ VS Code Extension      │
│ jobManager.start()     │
└────────┬───────────────┘
         │ MCP call: historepo_start_full_analysis
         ▼
┌────────────────────────────────────────────────────────────────┐
│ MCP Server (agentic_tools.py)                                  │
│   1. Creates background job                                    │
│   2. Returns job_id immediately                                │
└────────────────────────────────────────────────────────────────┘
         │ Async task runs in background
         ▼
┌────────────────────────────────────────────────────────────────┐
│ TemporalSCIPService.analyze_repository()                       │
│   1. Get commit history (GitService)                           │
│   2. For each commit:                                          │
│      a. Create git worktree (parallel indexing)                │
│      b. Run SCIP indexer (scip-python, etc.)                   │
│      c. Extract symbols & dependencies                         │
│      d. Build incremental dependency graph                     │
│   3. Detect breaking changes                                   │
│   4. Accumulate insights                                       │
│   5. Store results                                             │
└────────────────────────────────────────────────────────────────┘
         │
         ▼
┌────────────────────────────────────────────────────────────────┐
│ Storage Layer                                                  │
│   - SCIP indices (.gz) per commit                              │
│   - Dependency graphs (pickle/JSON)                            │
│   - Symbol timelines                                           │
│   - Living Legends (narratives)                                │
└────────────────────────────────────────────────────────────────┘
```

### Workflow 2: Quick Safety Check

```
User right-clicks file → "Quick Safety Check"
         │
         ▼
┌────────────────────────┐
│ MCP call:              │
│ historepo_quick_       │
│ safety_check           │
│ (file_path, symbol)    │
└────────┬───────────────┘
         ▼
┌────────────────────────────────────────────────────────────────┐
│ Sentinel Service (sentinel_service.py)                         │
│                                                                │
│  1. RevertDetector: Check for past reverts                    │
│  2. OscillationTracker: Find flip-flop patterns               │
│  3. RiskAssessor: Evaluate change risk                        │
│  4. DependencyTracker: Count affected dependents              │
│  5. BreakingChangeDetector: Predict impact                    │
│                                                                │
│  Output: RiskAssessment with severity, warnings, guidance     │
└────────────────────────────────────────────────────────────────┘
         │
         ▼
┌────────────────────────┐
│ Formatted Markdown     │
│ Response to User       │
│ 🔴 Critical / 🟢 Safe  │
└────────────────────────┘
```

### Workflow 3: Living Legend Generation

```
User asks: "@historepo tell me the living legend of this file"
         │
         ▼
┌────────────────────────┐
│ MCP call:              │
│ get_living_legend      │
│ (file_path)            │
└────────┬───────────────┘
         ▼
┌────────────────────────────────────────────────────────────────┐
│ LegendService (legend_service.py)                              │
│                                                                │
│  1. Check cache for existing legend                           │
│  2. If stale or missing:                                      │
│     a. Get file commit history (GitService)                   │
│     b. Analyze diffs for each epoch                           │
│     c. Extract function changes, additions, deletions         │
│     d. Call LLM to generate narrative                         │
│  3. Return LivingLegend with:                                 │
│     - Narrative summary                                       │
│     - Epoch breakdowns                                        │
│     - Key functions                                           │
│     - Evolution arc                                           │
└────────────────────────────────────────────────────────────────┘
```

---

## Key Files Reference

### Python Backend Entry Points

| File | Purpose |
|------|---------|
| `historepo_ai/run_server.py:24-69` | Main entry, git auto-detection |
| `historepo_ai/src/server/mcp_server.py:46-414` | MCP server, tool registration |
| `historepo_ai/src/server/mcp_server.py:417-929` | Tool call routing |

### Service Layer

| File | Purpose |
|------|---------|
| `src/services/__init__.py` | Service exports & feature flags |
| `src/services/git_service.py` | Git operations (GitPython wrapper) |
| `src/services/llm_service.py` | LLM abstraction (Groq, OpenAI, etc.) |
| `src/services/scip_service.py` | SCIP indexing orchestration |
| `src/services/coupling_service.py` | Temporal coupling analysis |
| `src/services/legend_service.py` | Living Legend generation |

### Temporal Services

| File | Purpose |
|------|---------|
| `src/services/temporal/__init__.py` | Temporal service factory |
| `src/services/temporal/temporal_scip_service.py` | Main temporal analysis orchestrator |
| `src/services/temporal/symbol_timeline.py` | Symbol evolution tracking |
| `src/services/temporal/dependency_tracker.py` | Dependency graph builder |
| `src/services/temporal/breaking_change_detector.py` | Breaking change detection |
| `src/services/temporal/worktree_manager.py` | Git worktree management |
| `src/services/temporal/worktree_indexer.py` | Parallel commit indexing |

### Sentinel Services (AI Guardrail)

| File | Purpose |
|------|---------|
| `src/services/sentinel/__init__.py` | Sentinel service factory |
| `src/services/sentinel/sentinel_service.py` | Main guardrail orchestrator |
| `src/services/sentinel/revert_detector.py` | Finds past reverts |
| `src/services/sentinel/oscillation_tracker.py` | Detects flip-flop patterns |
| `src/services/sentinel/risk_assessor.py` | Risk evaluation |
| `src/services/sentinel/structural_hasher.py` | Code structure fingerprinting |

### MCP Tools

| File | Tools Provided |
|------|----------------|
| `src/server/agentic_tools.py` | `historepo_quick_safety_check`, `historepo_why_does_this_exist`, `historepo_architecture_audit`, `historepo_file_deep_dive` |
| `src/server/temporal_tools.py` | `analyze_repository_temporal`, `get_symbol_evolution`, `get_breaking_changes_since`, `analyze_symbol_impact` |
| `src/server/semantic_tools.py` | `find_symbol`, `get_dependents`, `get_dependencies` |
| `src/server/sentinel_tools.py` | `historepo_get_chestertons_fences`, `historepo_validate_refactor_safety` |
| `src/server/scip_tools.py` | `index_repository`, `query_symbols` |
| `src/server/installer_tools.py` | `install_scip_indexer`, `check_indexer_status` |

### VS Code Extension

| File | Purpose |
|------|---------|
| `historepo-vscode/src/extension.ts` | Extension activation, lifecycle |
| `historepo-vscode/src/mcp/client.ts` | MCP client implementation |
| `historepo-vscode/src/mcp/lifecycle.ts` | Python process management |
| `historepo-vscode/src/chat/participant.ts` | @historepo chat integration |
| `historepo-vscode/package.json` | Commands, views, configuration |

---

## Service Layer Deep Dive

### GitService (`src/services/git_service.py`)

Wraps GitPython for repository operations:
- `fetch_commits()` - Get commit history
- `get_file_commits()` - Commits affecting a file
- `get_diff()` - Diff between commits
- `get_file_blame()` - Blame information
- `get_current_branch()` - Active branch

### LLMService (`src/services/llm_service.py`)

Abstracted LLM provider with fallback chain:

```python
class LLMProvider(Enum):
    GROQ = "groq"       # Default, free tier
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    OLLAMA = "ollama"   # Local
    PROXY = "proxy"     # Cloudflare Worker for pilots
```

Key features:
- Exponential backoff retry
- Health checks for proxy
- Model-agnostic API

### TemporalSCIPService (`src/services/temporal/temporal_scip_service.py`)

**The brain of the system**. Orchestrates:

1. **Worktree-based parallel indexing** - Creates isolated git worktrees for each commit
2. **SCIP extraction** - Runs language-specific indexers
3. **Symbol timeline construction** - Tracks symbol evolution
4. **Dependency graph building** - Builds and updates dependency graphs
5. **Breaking change detection** - Identifies deletions, signature changes
6. **Insight accumulation** - Aggregates patterns and anomalies

### SentinelService (`src/services/sentinel/sentinel_service.py`)

**The safety guardrail**. Provides:

1. **Revert Detection** - Finds code that was reverted before
2. **Oscillation Tracking** - Identifies flip-flop patterns
3. **Risk Assessment** - Calculates risk scores
4. **Chesterton's Fence** - Identifies defensive code
5. **Zombie Detection** - Finds patterns that keep being reintroduced

### LegendService (`src/services/legend_service.py`)

Generates **Living Legends** - narrative histories:

1. Groups commits into epochs
2. Analyzes actual code diffs
3. Extracts function additions/removals
4. Uses LLM to generate narrative
5. Caches with incremental updates

---

## Integration Points

### 1. MCP (Model Context Protocol)

- **Transport**: stdio (JSON-RPC 2.0)
- **Protocol Version**: 2024-11-05
- **Server**: Python (mcp library)
- **Client**: TypeScript (custom implementation)

The MCP protocol enables GitHub Copilot and other AI assistants to call Historepo tools.

### 2. GitHub Copilot Integration

Via `chatParticipants` in VS Code:
- Participant ID: `historepo.participant`
- Commands: `/safety`, `/why`, `/history`, `/analyze`, `/status`, `/jobs`, `/cancel`

### 3. SCIP Indexers

Supported languages via SCIP:
- Python: `@sourcegraph/scip-python`
- TypeScript: `@sourcegraph/scip-typescript`
- Go: `scip-go`
- Java: `scip-java`
- Rust: `rust-analyzer`
- C#: `scip-dotnet`
- C/C++: Tree-sitter fallback

### 4. LLM Proxy (Cloudflare Worker)

For pilot deployments without API keys:
- URL: `https://portcullis-llm-proxy.jkupa-swe.workers.dev`
- Bundles Groq API key
- Rate-limited per customer

---

## Storage & Persistence

### Storage Locations

| Store | Location | Purpose |
|-------|----------|---------|
| **JSONStore** | `~/.historepo/json/` | Legends, coupling data |
| **SCIPStore** | `~/.historepo/scip/` | SCIP indices (.gz) |
| **SentinelStore** | `~/.historepo/sentinel/` | Risk assessments, patterns |

### Data Models (`src/models/`)

| Model | Purpose |
|-------|---------|
| `SymbolSnapshot` | Symbol state at a commit |
| `SymbolChange` | Change between commits |
| `SymbolTimeline` | Complete symbol history |
| `DependencyEdge` | Dependency relationship |
| `DependencyGraph` | Graph at a commit |
| `BreakingChangeAlert` | Breaking change notification |
| `TemporalInsight` | Accumulated pattern |
| `LivingLegend` | File narrative |
| `RiskAssessment` | Safety analysis result |
| `RevertEvent` | Detected revert |
| `OscillationMetrics` | Flip-flop statistics |

---

## Extension & Deployment

### Configuration

Environment variables (`.env`):
```bash
# LLM Provider (proxy is default for zero-config)
LLM_PROVIDER=proxy  # or groq, openai, anthropic, ollama
GROQ_API_KEY=gsk_...
OPENAI_API_KEY=sk-...

# Storage
HISTOREPO_STORAGE_PATH=~/.historepo

# Debug
DEBUG=False
LOG_LEVEL=info
```

VS Code settings:
```json
{
  "historepo.maxCommitsToAnalyze": 100,
  "historepo.autoStartAnalysis": true,
  "historepo.groqApiKey": "...",
  "historepo.pythonPath": ""
}
```

### Building & Packaging

```bash
# VS Code Extension
cd historepo-vscode
npm install
npm run compile
npm run bundle-server  # Bundles Python server
npm run package        # Creates .vsix

# Python Backend (standalone)
cd historepo_ai
pip install -r requirements.txt
python run_server.py
```

---

## Key Concepts & Domain Knowledge

### 1. Chesterton's Fence

> "Don't remove a fence until you know why it was put there."

The system identifies code that:
- Was added after bug fixes
- Has been reverted before
- Has high oscillation (flip-flopped)
- Is old with low churn (load-bearing legacy)

### 2. Temporal Coupling

Files that frequently change together have "temporal coupling". High coupling (>70%) indicates:
- Hidden dependencies
- Required co-changes
- Test/implementation pairs

### 3. Zombie Patterns

Code patterns that keep being reintroduced after deletion:
- Indicates misunderstood requirements
- Signals need for documentation
- May indicate architectural issues

### 4. Symbol Stability Score

```
stability = 1.0 - (modifications / age_in_days)
```
- **Stable (>0.8)**: Mature, well-understood
- **Moderate (0.5-0.8)**: Active development
- **Volatile (<0.5)**: Hotspot, needs attention

### 5. Risk Levels

| Level | Dependents | Action |
|-------|------------|--------|
| 🟢 Low | 0-2 | Standard review |
| 🟡 Medium | 3-5 | Confirm with user |
| 🟠 High | 6-10 | Team lead approval |
| 🔴 Critical | 11+ | Architecture review |

---

## Quick Start for Development

### Running the Backend Locally

```bash
cd historepo_ai
python run_server.py
# Server starts on stdio, waiting for JSON-RPC
```

### Testing MCP Tools

```bash
# Use the VS Code extension, or manually:
echo '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python run_server.py
```

### Extension Development

```bash
cd historepo-vscode
npm run watch  # Development mode
# Press F5 in VS Code to launch Extension Development Host
```

---

## Architecture Decisions & Rationale

1. **Why MCP?** - Anthropic's standard for AI tool integration, works with Copilot
2. **Why Python backend?** - Rich ecosystem for git/ML, SCIP tools are Python-based
3. **Why worktrees?** - Parallel indexing without blocking the main repo
4. **Why JSON storage?** - Simple, inspectable, no database dependencies
5. **Why multiple LLM providers?** - Flexibility, cost optimization, offline support

---

## Future Considerations

- [ ] Real-time indexing via webhooks
- [ ] Database backend (PostgreSQL) for large repos
- [ ] Multi-repo analysis
- [ ] GUI dashboard
- [ ] More language support (Kotlin, Swift, Ruby)

---

*Document generated for Portcullis AI v0.1.0-beta.1*
*Last updated: January 2026*
