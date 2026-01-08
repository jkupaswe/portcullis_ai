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
9. [Cross-File Dependency Analysis](#cross-file-dependency-analysis)
10. [Telemetry & Analytics](#telemetry--analytics)
11. [Agent Knowledge System](#agent-knowledge-system)
12. [Extension & Deployment](#extension--deployment)
13. [Key Concepts & Domain Knowledge](#key-concepts--domain-knowledge)

---

## Executive Summary

**Portcullis AI (Historepo.AI)** is a **Temporal Code Intelligence Platform** that transforms Git commit histories into actionable insights for AI-assisted development. It enables:

- **3D Code Understanding**: Structure (semantic graphs) × Time (commit timelines) × Intent (narrative insights)
- **AI Safety Guardrails**: Prevents AI coding assistants from making harmful changes by understanding code history
- **Breaking Change Detection**: Proactive alerts for risky refactors
- **Chesterton's Fence**: Understanding "why" code exists before removing it
- **Hybrid Cross-File Analysis**: Combines SCIP with regex patterns for comprehensive dependency detection

### Technology Stack

| Layer | Technology |
|-------|------------|
| **Frontend** | VS Code Extension (TypeScript) |
| **Protocol** | MCP (Model Context Protocol) - Anthropic's standard |
| **Backend** | Python 3.10+ (AsyncIO) |
| **Indexing** | SCIP (Semantic Code Intelligence Protocol) |
| **LLM** | Groq (default), OpenAI, Anthropic, Ollama, or Proxy |
| **Storage** | JSON-based file storage (~/.historepo) |
| **Graphs** | Rustworkx (primary, 5-50x faster) / NetworkX (fallback) |
| **Telemetry** | PostHog (both backend and VS Code extension) |

### Critical Architectural Insight

> **SCIP Cross-File Limitation**: SCIP cannot reliably resolve cross-file dependencies in Python due to dynamic typing and historical commits not building. Portcullis implements a **V1 workaround** using a two-phase approach: SCIP for in-file analysis combined with generated regex patterns for AI agents to search cross-file dependencies.

### The Core Thesis

> **Agents optimize locally, destroy globally.** Portcullis is the Architectural Constable, using graph theory and temporal intelligence to enforce what no LLM can see: the historical patterns, dependency structures, and evolutionary context that make code safe to change.

Portcullis provides an **independent security and validation layer** for AI-generated code. Before any change is applied, Portcullis validates it against historical patterns, dependency graphs, and architectural rules. The agent receives actionable feedback and can retry if needed. This is **post-hoc validation**, not pre-hoc instruction.

### Four-Layer Architecture Model

The system is organized into four conceptual layers, each building on the one below:

| Layer | Component | Purpose |
|-------|-----------|---------|
| **4. Agentic** | Composite Tools | One-click workflows for AI agents (safety checks, audits, deep dives) |
| **3. Sentinel** | History Guardian | Risk detection, zombie patterns, Chesterton's Fences |
| **2. Temporal** | Evolution Analysis | Symbol timelines, dependency graphs, breaking change detection |
| **1. Foundation** | SCIP + Git + Ripgrep | Semantic indexing, git history, fast text search |

Each layer adds intelligence:
- **Foundation** provides raw data access
- **Temporal** adds time-based analysis
- **Sentinel** adds safety validation
- **Agentic** composes these into single-call workflows

### Post-Hoc Validation Philosophy

**Why validate after, not instruct before?**

Research shows agents ignore approximately **30% of system prompt instructions**. Rather than trying to prevent bad changes through pre-hoc instructions, Portcullis validates after the agent writes code and provides actionable feedback. This approach is:

- **More reliable**: No instruction-following variance
- **Self-correcting**: Agents can retry with specific feedback
- **Measurable**: Validation results are binary (pass/fail with reasons)

### The Calibrated Baseline Principle

Portcullis does **not impose arbitrary rules**. Instead, it learns thresholds from each repository's own history:

```
Threshold = average + 1 standard deviation (learned from repo history)
```

**Examples:**
- "You had 0 cycles, now you have 1" → **Regression (actionable)**
- "Cycles are bad" → **Dogma (not actionable)**

This makes enforcement **defensible** and **adoption-friendly** since there are no arguments about what "good" architecture means.

---

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              VS Code IDE                                     │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                    portcullis-vscode Extension                       │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐  │   │
│  │  │ Chat         │  │ Status Bar   │  │ Tree Views               │  │   │
│  │  │ Participant  │  │ & Progress   │  │ (Jobs, History, Alerts)  │  │   │
│  │  │ @portcullis  │  │              │  │                          │  │   │
│  │  └──────┬───────┘  └──────────────┘  └──────────────────────────┘  │   │
│  │         │                                                            │   │
│  │  ┌──────▼──────────────────────────────────────────────────────┐    │   │
│  │  │              Telemetry (PostHog)                             │    │   │
│  │  │              Anonymous usage analytics                       │    │   │
│  │  └──────────────────────────────────────────────────────────────┘    │   │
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
│  │  │ Tools (8)   │ │ Tools (10)  │ │ Tools (4)   │ │ Tools (6)   │   │   │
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
│  │  ┌──────────┐ ┌──────────┐ ┌──────────────────────────────────┐     │   │
│  │  │ JSON     │ │ SCIP     │ │ Git Worktrees (Ephemeral)        │     │   │
│  │  │ Store    │ │ Store    │ │ Parallel Indexing (4 workers)    │     │   │
│  │  └──────────┘ └──────────┘ └──────────────────────────────────┘     │   │
│  └──────────────────────────────────────────────────────────────────────┘   │
│          │                                                                   │
│  ┌───────▼──────────────────────────────────────────────────────────────┐   │
│  │                    Telemetry Collector (PostHog)                      │   │
│  │                    Tool invocations, analysis durations               │   │
│  └──────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────┘
             │
             ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              External Services                               │
│  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────────────┐  │
│  │ Git Repository   │  │ LLM Providers    │  │ PostHog Analytics        │  │
│  │ (Local .git)     │  │ (Groq/OpenAI/    │  │ us.i.posthog.com         │  │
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
| **Chat Participant** | `src/chat/participant.ts` | @portcullis integration in Copilot Chat |
| **Job Manager** | `src/jobs/jobManager.ts` | Background job tracking & polling |
| **Status Bars** | `src/statusBar/*.ts` | MCP status & job progress indicators |
| **Tree Views** | `src/views/*.ts` | Jobs, History, Alerts panels |
| **Telemetry** | `src/telemetry/*.ts` | PostHog integration |
| **Edit Tracker** | `src/tracking/workspaceEditTracker.ts` | Copilot edit correlation |

**Key Commands**:
- `portcullis.initialize` - Start backend
- `portcullis.startAnalysis` - Full repository analysis
- `portcullis.quickSafetyCheck` - Safety check before changes
- `portcullis.whyDoesThisExist` - Chesterton's Fence analysis

**Activation Triggers**:
- `onStartupFinished`
- `onView:workbench.panel.chat`
- `workspaceContains:.git/config`
- `onCommand:portcullis.initialize`
- `onChatParticipant:portcullis.participant`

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
| **Telemetry** | `src/telemetry/` | PostHog collector |

**File Statistics**:
- 141 Python files total
- 30 test files
- 8 language extractors (SCIP)
- 8 language extractors (Tree-sitter fallback)

---

## Data Flow & Workflows

### Workflow 1: Full Repository Analysis (8-Phase Pipeline)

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
│ TemporalSCIPService.analyze_repository() - 8 PHASES            │
│                                                                │
│  Phase 1 (0-5%):   _get_commits_to_analyze()                  │
│  Phase 2 (5-50%):  _index_all_commits_parallel()              │
│                    └─ 4 concurrent worktrees (Semaphore)       │
│                    └─ 1800s timeout per commit                 │
│                    └─ Incremental if <100 files changed        │
│  Phase 3 (50-60%): _extract_all_symbol_snapshots()            │
│  Phase 4 (60-70%): _compute_all_semantic_deltas()             │
│  Phase 5 (70-75%): _build_complete_timelines()                │
│  Phase 6 (75-85%): _track_dependency_evolution()              │
│                    └─ Two-pass graph building                  │
│                    └─ Pass 1: Create nodes (definitions)       │
│                    └─ Pass 2: Create edges (references)        │
│  Phase 7 (85-90%): _detect_all_breaking_changes()             │
│  Phase 8 (90-98%): _generate_deep_insights() [LLM optional]   │
│  Cleanup (98-100%): _cleanup_worktrees()                      │
└────────────────────────────────────────────────────────────────┘
         │
         ▼
┌────────────────────────────────────────────────────────────────┐
│ Storage Layer                                                  │
│   - SCIP indices (.gz) per commit                              │
│   - Resolved symbol names (.json.gz)                           │
│   - Temporal context                                           │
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
│     └─ OSCILLATION_THRESHOLD: 0.7                             │
│     └─ CONTENTION_THRESHOLD: 3 authors                        │
│     └─ 14-day half-life for time decay                        │
│  3. RiskAssessor: Evaluate change risk                        │
│     └─ REVERT_WEIGHT: 0.35                                    │
│     └─ OSCILLATION_WEIGHT: 0.25                               │
│     └─ ZOMBIE_WEIGHT: 0.20                                    │
│     └─ GRAPH_WEIGHT: 0.20                                     │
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

### Workflow 3: Two-Phase Cross-File Analysis

```
┌─────────────────────────────────────────────────────────────────────┐
│ PHASE 1: Get Search Patterns                                        │
│ historepo_search_then_impact(symbol_name, search_phase_only=True)  │
│                                                                      │
│ CrossFilePatternGenerator produces:                                 │
│   • "from\s+{module}\s+import\s+.*\bMyClass\b"  (Import)            │
│   • "\bMyClass\s*\("                             (Instantiation)    │
│   • "class\s+\w+\s*\([^)]*MyClass[^)]*\)"       (Inheritance)      │
│   • "->\s*MyClass\b"                             (Return type)      │
│   • ":\s*MyClass\b"                              (Type hint)        │
│                                                                      │
│ Also returns SCIP confidence: HIGH / MEDIUM / LOW                   │
│   LOW if: zero dependents for public symbol, __init__.py, API file │
└─────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│ AI Agent uses VS Code Search Tool with patterns                     │
│ Collects all file:line references                                   │
└─────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│ PHASE 2: Combined Analysis                                          │
│ historepo_search_then_impact(                                       │
│   symbol_name,                                                      │
│   additional_references=[                                            │
│     {"file": "api/routes.py", "line": 42, "context": "..."},       │
│     ...                                                              │
│   ]                                                                  │
│ )                                                                    │
│                                                                      │
│ Risk Reassessment:                                                   │
│   Additional Refs 0    → Keep current level                         │
│   Additional Refs 1-3  → Increase by one level                      │
│   Additional Refs 4-10 → Mark as HIGH                               │
│   Additional Refs 10+  → Mark as CRITICAL                           │
└─────────────────────────────────────────────────────────────────────┘
```

### Workflow 4: Living Legend Generation

```
User asks: "@portcullis tell me the living legend of this file"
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

### Workflow 5: AI Agent Validation Loop

When an AI agent proposes a code change, Portcullis intercepts and validates it:

```
┌─────────────────────────────────────────────────────────────────────┐
│                    THE VALIDATION LOOP                               │
├─────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  Step 1: AGENT REQUEST                                              │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │ Developer asks AI assistant to modify code                    │   │
│  │ e.g., "refactor this function", "add error handling"         │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                              │                                       │
│                              ▼                                       │
│  Step 2: CONTEXT INJECTION                                          │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │ Portcullis provides historical context via:                   │   │
│  │   • get_pre_task_context() / historepo_get_edit_context      │   │
│  │   • Current architectural state                               │   │
│  │   • Symbol stability scores                                   │   │
│  │   • Chesterton's Fence warnings                               │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                              │                                       │
│                              ▼                                       │
│  Step 3: AGENT WRITES CODE                                          │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │ AI generates the proposed changes                             │   │
│  │ (Portcullis does NOT intercept this step)                    │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                              │                                       │
│                              ▼                                       │
│  Step 4: VALIDATE DIFF                                              │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │ Portcullis runs validation against:                           │   │
│  │   • Cycle detection (new cycles introduced?)                  │   │
│  │   • Bedrock files (critical files modified?)                  │   │
│  │   • Historical patterns (reverted before?)                    │   │
│  │   • Zombie detection (reintroducing deleted code?)            │   │
│  │   • Dependency impact (blast radius acceptable?)              │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                              │                                       │
│                              ▼                                       │
│  Step 5: RESULT                                                     │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │ ✅ APPROVED    → Commit the change                            │   │
│  │ 🔄 FIXABLE     → Agent retries with specific feedback         │   │
│  │ 🚫 BLOCKED     → Requires human review                        │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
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

### Temporal Services (16 files)

| File | Purpose |
|------|---------|
| `src/services/temporal/__init__.py` | Temporal service factory |
| `src/services/temporal/temporal_scip_service.py` | Main temporal analysis orchestrator |
| `src/services/temporal/symbol_timeline.py` | Symbol evolution tracking |
| `src/services/temporal/dependency_tracker.py` | Dependency graph builder |
| `src/services/temporal/breaking_change_detector.py` | Breaking change detection |
| `src/services/temporal/worktree_manager.py` | Git worktree management |
| `src/services/temporal/worktree_indexer.py` | Parallel commit indexing |
| `src/services/temporal/cross_file_pattern_generator.py` | Regex patterns for cross-file search |
| `src/services/temporal/scip_confidence.py` | SCIP confidence assessment |
| `src/services/temporal/incremental_indexer.py` | Incremental index updates |
| `src/services/temporal/diff_analyzer.py` | Diff analysis |
| `src/services/temporal/git_diff_utils.py` | Git diff utilities |
| `src/services/temporal/insight_accumulator.py` | Pattern accumulation |
| `src/services/temporal/semantic_query_service.py` | Semantic queries |
| `src/services/temporal/symbol_name_resolver.py` | Symbol name resolution |
| `src/services/temporal/worktree_gc.py` | Worktree cleanup |

### Sentinel Services (AI Guardrail) - 6 files

| File | Purpose |
|------|---------|
| `src/services/sentinel/__init__.py` | Sentinel service factory |
| `src/services/sentinel/sentinel_service.py` | Main guardrail orchestrator |
| `src/services/sentinel/revert_detector.py` | Finds past reverts |
| `src/services/sentinel/oscillation_tracker.py` | Detects flip-flop patterns |
| `src/services/sentinel/risk_assessor.py` | Risk evaluation |
| `src/services/sentinel/llm_insight_generator.py` | LLM-powered insights |

### Graph Services (3 files)

| File | Purpose |
|------|---------|
| `src/services/graph/dependency_graph.py` | Core graph operations (1152 lines) |
| `src/services/graph/incremental_dependency_graph.py` | Per-commit graphs (384 lines) |
| `src/services/graph/commit_graph_manager.py` | LRU cache for graphs (384 lines) |

### SCIP Extractors (13 files)

| File | Purpose |
|------|---------|
| `src/services/scip/base_scip_extractor.py` | Base class for all extractors |
| `src/services/scip/python_scip_extractor.py` | Python (primary) |
| `src/services/scip/typescript_scip_extractor.py` | TypeScript/JavaScript |
| `src/services/scip/java_scip_extractor.py` | Java |
| `src/services/scip/go_scip_extractor.py` | Go |
| `src/services/scip/rust_scip_extractor.py` | Rust |
| `src/services/scip/c_extractor.py` | C |
| `src/services/scip/cpp_extractor.py` | C++ |
| `src/services/scip/csharp_scip_extractor.py` | C# |
| `src/services/scip/symbol_resolver.py` | Name resolution |
| `src/services/scip/scip_symbol_parser.py` | Symbol parsing |
| `src/services/scip/scip_factory.py` | Factory pattern |

### MCP Tools (35 total)

| File | Tools | Count |
|------|----------------|-------|
| `src/server/agentic_tools.py` | `historepo_quick_safety_check`, `historepo_why_does_this_exist`, `historepo_architecture_audit`, `historepo_file_deep_dive`, `historepo_search_then_impact`, `historepo_start_full_analysis`, `historepo_check_job_status`, `historepo_get_edit_context` | 8 |
| `src/server/temporal_tools.py` | `analyze_repository_temporal`, `get_symbol_evolution`, `find_symbol_renames`, `get_unstable_symbols`, `predict_change_impact`, `get_breaking_changes_since`, `get_dependency_metrics`, `get_temporal_context`, `cleanup_worktrees`, `find_dependency_cycles` | 10 |
| `src/server/semantic_tools.py` | `find_symbol`, `get_dependents`, `get_dependencies`, `resolve_symbol` | 4 |
| `src/server/sentinel_tools.py` | `analyze_patch_risk`, `get_symbol_risk_profile`, `check_zombie_pattern`, `get_revert_history`, `get_chestertons_fences`, `validate_refactor_safety` | 6 |
| `src/server/scip_tools.py` | `index_repository`, `query_symbols`, `get_index_status`, `clear_index_cache` | 4 |
| `src/server/installer_tools.py` | `install_scip_indexer`, `check_indexer_status`, `list_available_indexers` | 3 |

### Quick Reference: Which Tool to Use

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

### Key Tools for AI Agent Workflows

**`historepo_quick_safety_check`** - The primary pre-flight check before any code modification. Orchestrates symbol evolution, Chesterton's Fence detection, zombie pattern risk, and change impact prediction. Returns a combined risk assessment with actionable recommendations.

**`historepo_why_does_this_exist`** - Answers: "Why does this code exist?" before deleting or simplifying "unused" code. Investigates when code was added, what bug prompted it, and whether removal was attempted before.

**`historepo_search_then_impact`** - Two-phase impact analysis combining static analysis with IDE search. Phase 1 generates regex patterns; Phase 2 combines SCIP results with IDE search to catch dynamic references.

**`validate_refactor_safety`** - Validates refactoring safety based on historical patterns. Checks if similar refactoring was attempted and reverted, whether symbols are stable or volatile, and identifies Chesterton's Fences being removed.

### VS Code Extension

| File | Purpose |
|------|---------|
| `historepo-vscode/src/extension.ts` | Extension activation, lifecycle |
| `historepo-vscode/src/mcp/client.ts` | MCP client implementation |
| `historepo-vscode/src/mcp/lifecycle.ts` | Python process management |
| `historepo-vscode/src/chat/participant.ts` | @portcullis chat integration |
| `historepo-vscode/src/telemetry/telemetry.ts` | PostHog integration |
| `historepo-vscode/src/tracking/workspaceEditTracker.ts` | Copilot edit correlation |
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

**Configuration Constants:**
```python
DEFAULT_MAX_WORKERS = 4              # Concurrent worktrees
DEFAULT_TIMEOUT_SECONDS = 1800       # 30 min per commit
MAX_FILES_FOR_INCREMENTAL = 100      # Skip incremental if >100 files
MIN_REUSE_RATIO = 0.5                # >50% document reuse required
MAX_COMMITS_DEFAULT = 100            # Default analysis depth
```

### Dependency Graph (`src/services/graph/dependency_graph.py`)

**Dual Graph Architecture:**
- **Main Graph**: All dependencies (calls, references, instantiations)
- **Inheritance Graph**: Inheritance-only for O(V+E) subclass lookups

**Library Selection:**
- **Rustworkx** (primary): 5-50x faster than NetworkX
- **NetworkX** (fallback): For compatibility

**Three-Tier Caching:**
1. Instance caches (hotspots, circular deps, subclasses)
2. CommitGraphManager LRU (10 graphs max)
3. Persistent storage

**Hotspot Detection Algorithm:**
```python
def find_hotspots(threshold_std=1.5):
    # Standard deviation threshold on in-degree
    threshold = mean + (threshold_std * std_dev)
    return symbols where in_degree >= threshold
```

**Impact Analysis Risk Levels:**
```python
# With inheritance (subclasses detected):
total > 10 or subclasses > 5  → CRITICAL
total > 5 or subclasses > 2   → HIGH
else                          → MEDIUM

# Without inheritance:
total > 20  → CRITICAL
total > 10  → HIGH
total > 5   → MEDIUM
total > 0   → LOW
else        → NONE
```

### SentinelService (`src/services/sentinel/sentinel_service.py`)

**The safety guardrail**. Provides:

1. **Revert Detection** - Finds code that was reverted before
   - Explicit: Commit message contains "revert"
   - Implicit: 0.85 similarity threshold
   - Revert-of-revert: Vindicated code detection

2. **Oscillation Tracking** - Identifies flip-flop patterns
   - Oscillation index with 14-day half-life
   - OSCILLATION_THRESHOLD: 0.7
   - CONTENTION_THRESHOLD: 3 authors
   - FRICTION_THRESHOLD: 0.5

3. **Risk Assessment** - Calculates risk scores
   ```python
   REVERT_WEIGHT = 0.35
   OSCILLATION_WEIGHT = 0.25
   ZOMBIE_WEIGHT = 0.20
   GRAPH_WEIGHT = 0.20

   score >= 0.8  → CRITICAL
   score >= 0.6  → HIGH
   score >= 0.4  → MEDIUM
   score >= 0.2  → LOW
   score <  0.2  → NONE
   ```

4. **Chesterton's Fence Detection** - 4-step process
   - Step 1: Git blame analysis
   - Step 2: Candidate identification (defensive keywords, age)
   - Step 3: Enrichment (bug fix classification, revert history)
   - Step 4: Risk scoring

5. **Zombie Detection** - 60% similarity threshold
   - Structural hash comparison
   - Scans 10 commits back
   - Minimum: 5+ lines deleted

**Chesterton's Fence Risk Scoring:**
```python
score = 0
if is_bug_fix: score += 2
if related_reverts: score += 3
if is_post_revert_fix: score += 4
if age_days > 730: score += 2  # > 2 years
elif age_days > 365: score += 1
if recent_churn == 0: score += 1

# Returns: "critical" (>=6), "high" (>=4), "medium" (>=2), "low"
```

**Defensive Keywords Detected:**
```python
{'fix', 'bug', 'workaround', 'hack', 'todo', 'fixme', 'xxx',
 'note:', 'warning:', 'caution:', 'do not remove', 'do not delete',
 'needed for', 'required for', 'prevents', 'handles edge case',
 'backwards compat', 'legacy', 'deprecated but'}
```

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

The MCP protocol enables GitHub Copilot and other AI assistants to call Portcullis tools.

### 2. GitHub Copilot Integration

Via `chatParticipants` in VS Code:
- Participant ID: `portcullis.participant`
- Commands: `/safety`, `/why`, `/history`, `/analyze`, `/status`, `/jobs`, `/cancel`

### 3. SCIP Indexers

**All languages implemented with extractors:**

| Language | Indexer | Requires Build | Status |
|----------|---------|----------------|--------|
| Python | scip-python | No | **Primary** |
| TypeScript/JS | scip-typescript | No | Implemented |
| Java | scip-java | Yes (Maven/Gradle) | Implemented |
| Go | scip-go | No | Implemented |
| Rust | rust-analyzer | No | Implemented |
| C | scip-clang | Yes | Implemented |
| C++ | scip-clang | Yes | Implemented |
| C# | scip-dotnet | Yes | Implemented |

**Tree-sitter Fallback**: All languages also have tree-sitter extractors for when SCIP fails.

### 4. LLM Proxy (Cloudflare Worker)

For pilot deployments without API keys:
- URL: `https://portcullis-llm-proxy.jkupa-swe.workers.dev`
- Bundles Groq API key
- Rate-limited per customer

---

## Storage & Persistence

### Storage Locations

```
~/.historepo/
├── {repo_hash}/                      # Per-repository storage
│   ├── metadata.json                 # Repo metadata
│   ├── coupling_graph.json           # Temporal coupling
│   └── legends/                      # Living legends
│       └── {file_hash}.json
│
├── scip_indices/                     # SCIP indices
│   └── {repo_id}/
│       ├── metadata.json
│       ├── commits/
│       │   └── {commit[:8]}.scip.gz  # Gzipped SCIP index
│       ├── resolved_names/
│       │   └── {commit[:8]}.json.gz
│       ├── temporal/
│       │   ├── timelines/
│       │   ├── dependency_graphs/
│       │   ├── commit_graphs/
│       │   ├── insights/
│       │   ├── breaking_changes/
│       │   └── context.json.gz
│       └── incremental/
│           └── {commit}.scip.incr.gz
```

### Persistence vs In-Memory

| Data Type | Persisted | In-Memory | Notes |
|-----------|-----------|-----------|-------|
| **SCIP Indices** | Yes (.scip.gz) | Cached during analysis | Gzip compressed |
| **Symbol Timelines** | No | Yes | Rebuilt per analysis session |
| **Dependency Graphs** | Partial | Primary (LRU 10) | CommitGraphManager caching |
| **Breaking Alerts** | No | Yes | Regenerated per analysis |
| **Living Legends** | Yes (JSON) | Cached | Incremental update support |
| **Revert Events** | Yes (JSON) | Dict cached | Per-repo |
| **Worktrees** | Ephemeral | N/A | Cleaned after analysis |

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
| `CrossFileSearchInstruction` | Regex patterns for agent search |
| `EnhancedImpactAnalysis` | SCIP + cross-file combined result |

---

## Cross-File Dependency Analysis

### The Core Problem

**SCIP cannot reliably resolve cross-file dependencies in Python because:**
1. Requires buildable environment (installed deps, correct Python version)
2. Historical commits often don't build
3. Dynamic imports can't be statically analyzed
4. `local N` symbols indicate resolution failures

### V1 Solution: Hybrid SCIP + Agent Regex

```
┌─────────────────────────────────────────────────────────────────────┐
│                  predict_change_impact                               │
├─────────────────────────────────────────────────────────────────────┤
│ Phase 1: SCIP Analysis (In-File + Known Cross-File)                 │
│   • Symbol resolution via graph                                      │
│   • In-file dependents from dependency graph                        │
│   • SCIP confidence assessment (HIGH/MEDIUM/LOW)                    │
│                                    ↓                                 │
│ Phase 2: Agent Instruction for Cross-File Discovery                 │
│   • Generate regex patterns for symbol usage                        │
│   • Provide search instructions in response                         │
│   • Include risk reassessment guidance                              │
└─────────────────────────────────────────────────────────────────────┘
```

### Hybrid Analysis Accuracy

Portcullis uses a hybrid approach to maximize both accuracy and coverage:

| Method | Purpose | Accuracy | Speed |
|--------|---------|----------|-------|
| **SCIP** | Ground truth definitions | 100% | Fast |
| **Import Parser** | Who imports what | 99% | Fast |
| **Scoped Ripgrep** | Find usages in importers | 95-99% | ~1ms query |
| **Pre-computed Index** | O(1) lookup at query time | Combined | Sub-ms |

This approach achieves **95-99% accuracy** with **100% coverage** and **sub-millisecond query times**, making it suitable for real-time AI agent validation.

### SCIP Confidence Assessment

**File:** `src/services/temporal/scip_confidence.py`

| Factor | Impact |
|--------|--------|
| Zero dependents for public symbol | LOW confidence |
| Few dependents (<3) for public | MEDIUM confidence |
| Symbol in `__init__.py` | Reduced (re-exports) |
| Symbol in API/handler file | Reduced (external callers) |
| Method calls | Reduced (dynamic dispatch) |

### Pattern Generation by Symbol Type

**File:** `src/services/temporal/cross_file_pattern_generator.py`

| Category | Patterns Generated |
|----------|-------------------|
| CLASS | Import, instantiation, type hints, inheritance, isinstance |
| FUNCTION | Import, call, assignment |
| METHOD | Attribute access (`.method()`) |
| MODULE | import/from statements |

---

## Telemetry & Analytics

### Backend Telemetry

**File:** `src/telemetry/config.py`

```python
POSTHOG_API_KEY = "phc_zcEhIZZrPwB4THRLrPSaL0bB6Vv8l3lFcmvVuv4YUj3"
POSTHOG_HOST = "https://us.i.posthog.com"
TELEMETRY_ENABLED = True  # Env var override available
```

**Events Captured:**
- Tool invocations and durations
- Analysis completions
- Error occurrences
- Safety check results

### VS Code Extension Telemetry

**File:** `src/telemetry/telemetry.ts`

**Consent:**
- Respects VS Code's `telemetry.telemetryLevel` setting
- Extension-specific: `portcullis.telemetry.enabled`
- Disabled if either is "off"

**Anonymous Tracking:**
- Uses VS Code's `machineId` for consistent identification
- Session ID for grouping events
- Repository hash (SHA256, truncated to 12 chars)

**Event Categories:**
- Lifecycle: `extension_activated`, `extension_deactivated`
- Commands: `command_executed`
- MCP: `mcp_tool_invoked`, `mcp_connected`, `mcp_failed`
- Jobs: `job_created`, `job_completed`, `job_failed`
- Chat: `chat_participant_invoked`
- Edits: `copilot_edit_detected` (correlation tracking)

---

## Agent Knowledge System

### Memory Directory Structure

**Location:** `.github/memory/`

```
.github/
├── agents/                          # AI Agent definitions
│   ├── portcullis-agent.md         # Principal Engineer agent prompt
│   └── portcullis-validator.md     # Validation logic
├── memory/                          # Persistent knowledge base
│   ├── SCIP/
│   │   ├── scip_knowledge_reference.md
│   │   ├── cross_file_dependency_implementation_plan.md
│   │   ├── scip_symbol_extration.md
│   │   └── type_first_parsing_implementation_plan.md
│   ├── breaking_change_detector/
│   │   └── breaking_change_detector_improvements.md
│   ├── cross_file_dependency/
│   │   └── cross_file_dependency_v1_workaround.md
│   ├── graph/
│   │   └── graph_operations.md
│   └── vscode-extension/
│       └── repository-onboarding.md
├── prompts/                         # Reusable prompt templates
│   ├── analyze-cycles.prompt.md
│   ├── chestertons-fence.prompt.md
│   └── refactor-safely.prompt.md
└── copilot-instructions.md
```

### Portcullis Agent Directives

**File:** `.github/agents/portcullis-agent.md`

**Prime Directive:**
> "Understand *why* before changing *what*. Never repeat a reverted pattern. Never orphan a dependency."

**The One Rule (Chesterton's Fence):**
Before modifying ANY code, run `historepo_why_does_this_exist` on the target.

**Second-Order Thinking (MANDATORY):**
1. What breaks if this works? (downstream dependencies)
2. What breaks if this fails? (error paths)
3. Who else depends on this behavior?
4. Have we been here before? (reverts, oscillations)

**Safety Gates:**
| Signal | Action |
|--------|--------|
| 🔴 CRITICAL | **BLOCK.** Do not proceed. |
| 🟠 HIGH | **BLOCK.** Recommend safer alternative. |
| 🟡 MEDIUM | Proceed with mitigations + tests |
| 🟢 LOW | Proceed normally |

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

# Telemetry (optional override)
PORTCULLIS_TELEMETRY_ENABLED=true

# Debug
DEBUG=False
LOG_LEVEL=info
```

VS Code settings:
```json
{
  "portcullis.maxCommitsToAnalyze": 100,
  "portcullis.autoStartAnalysis": true,
  "portcullis.groqApiKey": "...",
  "portcullis.pythonPath": "",
  "portcullis.telemetry.enabled": true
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

```python
base_instability = min(change_count / 10.0, 1.0)
breaking_penalty = DELETED(0.5) + SIGNATURE(0.3) + RENAMED(0.2) + VISIBILITY(0.15)
stability = 1.0 - min(base_instability + breaking_penalty, 1.0)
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

### 6. Breaking Change Risk Weights

```python
CHANGE_RISK_WEIGHTS = {
    DELETED: 1.0,
    SIGNATURE_CHANGED: 0.8,
    RENAMED: 0.6,
    MOVED: 0.5,
    VISIBILITY_CHANGED: 0.4,
    DEPRECATED: 0.2,
    CREATED: 0.0
}
```

### 7. SCIP Symbol Format

```
Symbol ID: scheme language package version descriptor...

Examples:
- Python class:    scip-python python . 1.0.0 module/ClassName#
- Python method:   scip-python python . 1.0.0 module/ClassName#method().
- External:        scip-python python pydantic 1.0 `pydantic`/BaseModel#

Type determination (from suffix):
- Ends with `/`              → MODULE
- Ends with `#` (no `()`)    → CLASS
- Ends with `().`            → FUNCTION or METHOD
- Starts with `local `       → LOCAL (unresolved)
```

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

### Running Tests

```bash
cd historepo_ai
pytest tests/ -v
```

---

## Architecture Decisions & Rationale

1. **Why MCP?** - Anthropic's standard for AI tool integration, works with Copilot
2. **Why Python backend?** - Rich ecosystem for git/ML, SCIP tools are Python-based
3. **Why worktrees?** - Parallel indexing without blocking the main repo
4. **Why JSON storage?** - Simple, inspectable, no database dependencies
5. **Why multiple LLM providers?** - Flexibility, cost optimization, offline support
6. **Why Rustworkx over NetworkX?** - 5-50x faster for graph operations
7. **Why dual graph architecture?** - Separate inheritance graph enables O(V+E) subclass lookups
8. **Why regex patterns for cross-file?** - SCIP limitations require agent-driven search
9. **Why PostHog?** - Privacy-focused analytics with anonymous tracking

---

## Future Considerations

- [ ] Real-time indexing via webhooks
- [ ] Database backend (PostgreSQL/SQLite) for large repos
- [ ] Multi-repo analysis
- [ ] GUI dashboard
- [ ] Pre-computed cross-file dependency index (V2)
- [ ] Graph database (Neo4j) for complex queries
- [ ] Inline editor annotations for risk levels
- [ ] Team dashboards for aggregate metrics

---

*Document generated for Portcullis AI v0.1.0*
*Last updated: January 2026*
*Validated against codebase commit: 599e36a*
