# Portcullis AI (Historepo.AI) Technical Whitepaper

> **Version:** 1.0
> **Date:** January 2026
> **Classification:** Technical Reference for Architectural Review

---

## Abstract

Portcullis AI (internally named Historepo.AI) is a **Temporal Code Intelligence Platform** that provides AI coding assistants with historical context about codebases. This whitepaper provides an exhaustive technical analysis of the system architecture, data flows, persistence mechanisms, and implementation details to enable architectural evaluation and improvement recommendations.

The system transforms Git commit histories into queryable semantic intelligence by:
1. **SCIP-based semantic indexing** at multiple points in time
2. **Dependency graph construction** with incremental updates
3. **Temporal pattern detection** (reverts, oscillations, zombie code)
4. **LLM-powered narrative generation** for code evolution
5. **MCP protocol integration** with GitHub Copilot and VS Code

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [File Structure](#2-file-structure)
3. [Indexing Pipeline](#3-indexing-pipeline)
4. [Graph Construction & Querying](#4-graph-construction--querying)
5. [Symbol Extraction & Resolution](#5-symbol-extraction--resolution)
6. [Temporal Analysis Services](#6-temporal-analysis-services)
7. [Sentinel Service (AI Guardrail)](#7-sentinel-service-ai-guardrail)
8. [VS Code Extension Architecture](#8-vs-code-extension-architecture)
9. [MCP Tool Capabilities](#9-mcp-tool-capabilities)
10. [Persistence & Caching](#10-persistence--caching)
11. [Async/Sync Execution Patterns](#11-asyncsync-execution-patterns)
12. [Data Flow Diagrams](#12-data-flow-diagrams)
13. [Performance Characteristics](#13-performance-characteristics)
14. [Known Limitations & Future Work](#14-known-limitations--future-work)

---

## 1. System Overview

### 1.1 High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                                  VS Code IDE                                     │
│  ┌─────────────────────────────────────────────────────────────────────────┐    │
│  │                     historepo-vscode Extension                           │    │
│  │  ┌──────────────┐  ┌──────────────┐  ┌─────────────────────────────┐   │    │
│  │  │ @historepo   │  │ Status Bars  │  │ Tree Views                  │   │    │
│  │  │ Chat         │  │ (MCP, Jobs)  │  │ (Jobs, History, Alerts)     │   │    │
│  │  │ Participant  │  │              │  │                             │   │    │
│  │  └──────┬───────┘  └──────────────┘  └─────────────────────────────┘   │    │
│  │         │                                                               │    │
│  │  ┌──────▼──────────────────────────────────────────────────────────┐   │    │
│  │  │              HistorepoMCPClient (JSON-RPC over stdio)            │   │    │
│  │  │                       src/mcp/client.ts                          │   │    │
│  │  └──────────────────────────────┬───────────────────────────────────┘   │    │
│  └─────────────────────────────────┼───────────────────────────────────────┘    │
└────────────────────────────────────┼────────────────────────────────────────────┘
                                     │ stdio (JSON-RPC 2.0)
                                     ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                          historepo_ai (Python Backend)                           │
│  ┌─────────────────────────────────────────────────────────────────────────┐    │
│  │                     MCP Server (src/server/mcp_server.py)               │    │
│  │  ┌────────────┐ ┌────────────┐ ┌────────────┐ ┌────────────┐           │    │
│  │  │ Agentic    │ │ Temporal   │ │ Semantic   │ │ Sentinel   │           │    │
│  │  │ Tools      │ │ Tools      │ │ Tools      │ │ Tools      │           │    │
│  │  │ (13 tools) │ │ (12 tools) │ │ (5 tools)  │ │ (6 tools)  │           │    │
│  │  └─────┬──────┘ └─────┬──────┘ └─────┬──────┘ └─────┬──────┘           │    │
│  └────────┼──────────────┼──────────────┼──────────────┼───────────────────┘    │
│           │              │              │              │                         │
│  ┌────────▼──────────────▼──────────────▼──────────────▼───────────────────┐    │
│  │                          Services Layer                                  │    │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐      │    │
│  │  │ Git      │ │ SCIP     │ │ Temporal │ │ Sentinel │ │ Legend   │      │    │
│  │  │ Service  │ │ Service  │ │ Service  │ │ Service  │ │ Service  │      │    │
│  │  └────┬─────┘ └────┬─────┘ └────┬─────┘ └────┬─────┘ └────┬─────┘      │    │
│  └───────┼────────────┼────────────┼────────────┼────────────┼─────────────┘    │
│          │            │            │            │            │                   │
│  ┌───────▼────────────▼────────────▼────────────▼────────────▼─────────────┐    │
│  │                          Storage Layer                                   │    │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────────────────┐   │    │
│  │  │ JSON     │ │ SCIP     │ │ Sentinel │ │ Git Worktrees            │   │    │
│  │  │ Store    │ │ Store    │ │ Store    │ │ (Ephemeral)              │   │    │
│  │  │ (Legends)│ │ (.gz)    │ │ (LRU)    │ │                          │   │    │
│  │  └──────────┘ └──────────┘ └──────────┘ └──────────────────────────┘   │    │
│  └──────────────────────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Technology Stack

| Layer | Technology | Purpose |
|-------|------------|---------|
| Frontend | VS Code Extension (TypeScript) | IDE integration, UI, Copilot chat |
| Protocol | MCP (Model Context Protocol) | AI assistant communication |
| Backend | Python 3.10+ (AsyncIO) | Core analysis engine |
| Indexing | SCIP (Sourcegraph) | Semantic code intelligence |
| Graphs | rustworkx / NetworkX | Dependency analysis |
| LLM | Groq/OpenAI/Anthropic/Ollama | Narrative generation |
| Storage | JSON + gzip files | Persistence (~/.historepo) |

### 1.3 Core Capabilities

1. **Temporal Code Intelligence**: Track symbol evolution across commits
2. **Dependency Graph Analysis**: Build and query dependency relationships
3. **Breaking Change Detection**: Identify risky modifications
4. **Living Legends**: LLM-generated narrative histories
5. **Sentinel Guardrail**: Prevent harmful AI suggestions
6. **Chesterton's Fence**: Understand why code exists before removing

---

## 2. File Structure

### 2.1 Repository Layout

```
portcullis_ai/
├── historepo_ai/                    # Python Backend
│   ├── run_server.py                # Entry point (auto-detects git repo)
│   ├── src/
│   │   ├── server/                  # MCP Server & Tools
│   │   │   ├── mcp_server.py        # Main server (950 lines)
│   │   │   ├── agentic_tools.py     # High-level composite tools (1500 lines)
│   │   │   ├── temporal_tools.py    # Temporal analysis tools (1200 lines)
│   │   │   ├── semantic_tools.py    # Symbol search tools (500 lines)
│   │   │   ├── sentinel_tools.py    # Safety guardrail tools (900 lines)
│   │   │   ├── scip_tools.py        # SCIP indexing tools (400 lines)
│   │   │   ├── installer_tools.py   # Dependency installer (300 lines)
│   │   │   └── agentic_router.py    # Async job management (500 lines)
│   │   │
│   │   ├── services/                # Core Services
│   │   │   ├── git_service.py       # Git operations wrapper
│   │   │   ├── llm_service.py       # LLM abstraction (500 lines)
│   │   │   ├── scip_service.py      # SCIP orchestration (800 lines)
│   │   │   ├── coupling_service.py  # Temporal coupling (600 lines)
│   │   │   ├── legend_service.py    # Living legends (1200 lines)
│   │   │   │
│   │   │   ├── temporal/            # Temporal Analysis
│   │   │   │   ├── temporal_scip_service.py  # Main orchestrator (1800 lines)
│   │   │   │   ├── worktree_indexer.py       # Parallel indexing (1500 lines)
│   │   │   │   ├── worktree_manager.py       # Worktree lifecycle (415 lines)
│   │   │   │   ├── dependency_tracker.py     # Graph building (815 lines)
│   │   │   │   ├── symbol_timeline.py        # Evolution tracking (550 lines)
│   │   │   │   ├── breaking_change_detector.py # Risk detection (400 lines)
│   │   │   │   ├── incremental_indexer.py    # Incremental updates (350 lines)
│   │   │   │   └── worktree_gc.py            # Cleanup (200 lines)
│   │   │   │
│   │   │   ├── sentinel/            # AI Guardrail
│   │   │   │   ├── sentinel_service.py   # Main orchestrator (800 lines)
│   │   │   │   ├── revert_detector.py    # Revert detection (500 lines)
│   │   │   │   ├── oscillation_tracker.py # Flip-flop detection (400 lines)
│   │   │   │   ├── risk_assessor.py      # Risk scoring (350 lines)
│   │   │   │   └── structural_hasher.py  # Code fingerprinting (250 lines)
│   │   │   │
│   │   │   ├── scip/                # Language Extractors
│   │   │   │   ├── base_scip_extractor.py     # Base class (1100 lines)
│   │   │   │   ├── python_scip_extractor.py   # Python (600 lines)
│   │   │   │   ├── typescript_scip_extractor.py # TS/JS (100 lines)
│   │   │   │   ├── java_scip_extractor.py     # Java (80 lines)
│   │   │   │   ├── go_scip_extractor.py       # Go (90 lines)
│   │   │   │   ├── rust_scip_extractor.py     # Rust (100 lines)
│   │   │   │   ├── symbol_resolver.py         # Name resolution (670 lines)
│   │   │   │   └── scip_factory.py            # Factory pattern (150 lines)
│   │   │   │
│   │   │   ├── graph/               # Graph Operations
│   │   │   │   ├── dependency_graph.py           # Core graph (1100 lines)
│   │   │   │   ├── incremental_dependency_graph.py # Per-commit (400 lines)
│   │   │   │   └── commit_graph_manager.py       # Snapshot manager (400 lines)
│   │   │   │
│   │   │   └── extractors/          # Tree-sitter Fallback
│   │   │       ├── tree_sitter_extractor.py  # Base (115 lines)
│   │   │       └── languages/                 # Per-language
│   │   │
│   │   ├── storage/                 # Persistence
│   │   │   ├── json_store.py        # JSON file storage (220 lines)
│   │   │   ├── scip_store.py        # SCIP index storage (850 lines)
│   │   │   └── sentinel_store.py    # Sentinel data + LRU (500 lines)
│   │   │
│   │   ├── models/                  # Data Structures
│   │   │   ├── __init__.py          # Core models (375 lines)
│   │   │   ├── scip_schemas.py      # SCIP types (350 lines)
│   │   │   ├── temporal_schemas.py  # Temporal types (900 lines)
│   │   │   └── sentinel_schemas.py  # Sentinel types (400 lines)
│   │   │
│   │   └── scip_pb2.py              # Protobuf definitions (87 lines)
│   │
│   ├── cloudflare-worker/           # LLM Proxy for pilots
│   └── tests/                       # Test suite
│
├── historepo-vscode/                # VS Code Extension
│   ├── src/
│   │   ├── extension.ts             # Entry point (206 lines)
│   │   ├── mcp/
│   │   │   ├── client.ts            # MCP client (570 lines)
│   │   │   ├── lifecycle.ts         # Process management (327 lines)
│   │   │   ├── protocol.ts          # JSON-RPC types (145 lines)
│   │   │   └── serverProvider.ts    # Copilot registration (561 lines)
│   │   ├── jobs/
│   │   │   ├── jobManager.ts        # Job tracking (226 lines)
│   │   │   └── pollingService.ts    # Adaptive polling (134 lines)
│   │   ├── chat/
│   │   │   └── participant.ts       # @historepo handler (291 lines)
│   │   ├── commands/
│   │   │   └── index.ts             # 14 commands (477 lines)
│   │   ├── views/
│   │   │   └── jobStatusProvider.ts # Tree view (168 lines)
│   │   ├── statusBar/
│   │   │   ├── mcpStatus.ts         # Connection status (48 lines)
│   │   │   └── jobProgress.ts       # Progress bar (95 lines)
│   │   └── utils/
│   │       ├── config.ts            # Settings (101 lines)
│   │       ├── context.ts           # Context keys (135 lines)
│   │       └── logger.ts            # Output channel (174 lines)
│   │
│   └── package.json                 # Extension manifest
│
└── .github/
    └── copilot-instructions.md      # Copilot safety rules
```

---

## 3. Indexing Pipeline

### 3.1 Pipeline Overview

The indexing pipeline transforms a Git repository into queryable semantic intelligence through a multi-phase async process.

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                    INDEXING PIPELINE - COMPLETE FLOW                             │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                  │
│  ┌──────────────┐                                                               │
│  │ User Request │ historepo_start_full_analysis(max_commits=100)               │
│  └──────┬───────┘                                                               │
│         │                                                                        │
│         ▼                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────┐   │
│  │ Phase 1: COMMIT SELECTION                                                 │   │
│  │ temporal_scip_service.py:473 - _get_commits_to_analyze()                 │   │
│  │                                                                           │   │
│  │ • Get commit history via GitService (SYNC)                               │   │
│  │ • Check last_processed_commit from store                                  │   │
│  │ • Filter to new commits only (incremental) OR all (force_full)           │   │
│  │ • Output: List[str] of commit hashes                                      │   │
│  └──────────────────────────────────────────────────────────────────────────┘   │
│         │                                                                        │
│         ▼                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────┐   │
│  │ Phase 2: PARALLEL SCIP INDEXING (ASYNC)                                  │   │
│  │ temporal_scip_service.py:494 - _index_all_commits_parallel()             │   │
│  │ worktree_indexer.py:142 - index_commits_parallel()                       │   │
│  │                                                                           │   │
│  │ ┌────────────────────────────────────────────────────────────────────┐   │   │
│  │ │ For each commit (up to 4 parallel via Semaphore):                  │   │   │
│  │ │                                                                     │   │   │
│  │ │  1. WorktreeManager.checkout(commit) → Isolated worktree           │   │   │
│  │ │  2. SCIPExtractor.index_repository() → Run scip-python/etc         │   │   │
│  │ │  3. Parse protobuf output → Index dataclass                        │   │   │
│  │ │  4. Optional: Merge with parent index (incremental)                │   │   │
│  │ │  5. SCIPStore.save_index() → Persist as .scip.gz                   │   │   │
│  │ │  6. WorktreeManager.release() → Return worktree to pool            │   │   │
│  │ └────────────────────────────────────────────────────────────────────┘   │   │
│  │                                                                           │   │
│  │ Output: Dict[commit_hash, Index] - Cached in memory during analysis      │   │
│  └──────────────────────────────────────────────────────────────────────────┘   │
│         │                                                                        │
│         ▼                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────┐   │
│  │ Phase 3: SYMBOL SNAPSHOT EXTRACTION (ASYNC)                              │   │
│  │ temporal_scip_service.py:511 - _extract_all_symbol_snapshots()          │   │
│  │                                                                           │   │
│  │ For each Index:                                                          │   │
│  │ • Iterate documents → occurrences with ROLE_DEFINITION                   │   │
│  │ • Create SymbolSnapshot with: id, name, kind, file, line, signature     │   │
│  │ • Filter to ARCHITECTURAL symbols only (class, function, method)        │   │
│  │                                                                           │   │
│  │ Output: Dict[commit, Dict[symbol_id, SymbolSnapshot]]                    │   │
│  └──────────────────────────────────────────────────────────────────────────┘   │
│         │                                                                        │
│         ▼                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────┐   │
│  │ Phase 4: SEMANTIC DELTA COMPUTATION (ASYNC)                              │   │
│  │ temporal_scip_service.py:518 - _compute_all_semantic_deltas()           │   │
│  │                                                                           │   │
│  │ For each pair of consecutive commits (N, N+1):                           │   │
│  │ • Compare symbol sets: added = N+1 - N, removed = N - N+1               │   │
│  │ • Detect signature changes: same id, different signature                 │   │
│  │ • Detect renames: same structure, different name                         │   │
│  │ • Create SemanticDelta with change classification                        │   │
│  │                                                                           │   │
│  │ Output: List[SemanticDelta] - Ordered by commit time                     │   │
│  └──────────────────────────────────────────────────────────────────────────┘   │
│         │                                                                        │
│         ▼                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────┐   │
│  │ Phase 5: SYMBOL TIMELINE CONSTRUCTION (ASYNC)                            │   │
│  │ temporal_scip_service.py:525 - _build_complete_timelines()              │   │
│  │ symbol_timeline.py:36 - build_timelines()                                │   │
│  │                                                                           │   │
│  │ For each unique symbol across all commits:                               │   │
│  │ • Collect all SymbolChange events                                        │   │
│  │ • Calculate stability_score = 1.0 - (changes / age)                      │   │
│  │ • Store: first_seen, last_modified, total_modifications                  │   │
│  │                                                                           │   │
│  │ Output: Dict[symbol_id, SymbolTimeline] - In memory                      │   │
│  └──────────────────────────────────────────────────────────────────────────┘   │
│         │                                                                        │
│         ▼                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────┐   │
│  │ Phase 6: DEPENDENCY EVOLUTION TRACKING (ASYNC)                           │   │
│  │ temporal_scip_service.py:532 - _track_dependency_evolution()            │   │
│  │ dependency_tracker.py:284 - _build_graph_from_index()                    │   │
│  │                                                                           │   │
│  │ For each commit index (TWO-PASS ALGORITHM):                              │   │
│  │                                                                           │   │
│  │ Pass 1 - Create Nodes (SYNC):                                            │   │
│  │ • Scan occurrences with ROLE_DEFINITION                                  │   │
│  │ • Filter to is_architectural_symbol()                                    │   │
│  │ • Add node to rustworkx graph with metadata                              │   │
│  │                                                                           │   │
│  │ Pass 2 - Create Edges (SYNC):                                            │   │
│  │ • Scan occurrences with ROLE_REFERENCE                                   │   │
│  │ • Find enclosing definition (source symbol)                              │   │
│  │ • Add directed edge: source → target                                     │   │
│  │ • Track dependency_type: call, inheritance, instantiation                │   │
│  │                                                                           │   │
│  │ Output: IncrementalDependencyGraph per commit (cached)                   │   │
│  └──────────────────────────────────────────────────────────────────────────┘   │
│         │                                                                        │
│         ▼                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────┐   │
│  │ Phase 7: BREAKING CHANGE DETECTION (ASYNC)                               │   │
│  │ temporal_scip_service.py:552 - _detect_all_breaking_changes()           │   │
│  │ breaking_change_detector.py:269 - _detect_breaking_in_delta()            │   │
│  │                                                                           │   │
│  │ For each SemanticDelta:                                                  │   │
│  │ • Count dependents for deleted/modified symbols                          │   │
│  │ • Apply risk weights: DELETE=1.0, SIGNATURE=0.8, RENAME=0.6             │   │
│  │ • Boost risk if symbol is in hotspots                                    │   │
│  │ • Generate BreakingChangeAlert with affected files                       │   │
│  │                                                                           │   │
│  │ Output: List[BreakingChangeAlert] - In memory                            │   │
│  └──────────────────────────────────────────────────────────────────────────┘   │
│         │                                                                        │
│         ▼                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────┐   │
│  │ Phase 8: INSIGHT GENERATION (ASYNC - Optional LLM)                       │   │
│  │ temporal_scip_service.py:559 - _generate_deep_insights()                │   │
│  │                                                                           │   │
│  │ • Aggregate patterns from timelines                                       │   │
│  │ • Identify architectural hotspots                                        │   │
│  │ • Call LLM for narrative insights (if configured)                        │   │
│  │ • Create TemporalInsight objects                                         │   │
│  │                                                                           │   │
│  │ Output: List[TemporalInsight] - In memory                                │   │
│  └──────────────────────────────────────────────────────────────────────────┘   │
│         │                                                                        │
│         ▼                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────┐   │
│  │ Phase 9: CLEANUP (ASYNC)                                                 │   │
│  │ temporal_scip_service.py:673 - _cleanup_worktrees()                     │   │
│  │                                                                           │   │
│  │ • Remove all temporary worktrees                                         │   │
│  │ • Clear index cache (keep graphs)                                        │   │
│  │ • Update last_processed_commit in store                                  │   │
│  │                                                                           │   │
│  │ Output: TemporalAnalysisResult with statistics                           │   │
│  └──────────────────────────────────────────────────────────────────────────┘   │
│                                                                                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Worktree-Based Parallel Indexing

**File:** `historepo_ai/src/services/temporal/worktree_indexer.py`

The system uses Git worktrees to enable parallel indexing without corrupting the main repository state.

```python
# Key configuration (lines 83-89)
DEFAULT_MAX_WORKERS = 4              # Concurrent worktrees
DEFAULT_TIMEOUT_SECONDS = 1800       # 30 min per commit
MAX_FILES_FOR_INCREMENTAL = 100      # Skip incremental if >100 changed files
MIN_REUSE_RATIO = 0.5                # Require >50% document reuse
```

**Parallelization Pattern (lines 207-242):**
```python
# Semaphore controls concurrency
semaphore = asyncio.Semaphore(self.max_workers)

async def index_with_semaphore(task):
    async with semaphore:
        return await self._index_single_task(task)

# Launch ALL tasks concurrently
async_tasks = [
    asyncio.wait_for(index_with_semaphore(task), timeout=...)
    for task in tasks
]

# Gather with exception handling
results = await asyncio.gather(*async_tasks, return_exceptions=True)
```

**Incremental Indexing Decision (lines 346-368):**
```python
def _should_use_incremental(self, task, changed_files):
    # Skip if too many files changed
    if len(changed_files) > MAX_FILES_FOR_INCREMENTAL:
        return False

    # Calculate reuse ratio
    parent_docs = len(parent_index.documents)
    changed_docs = len(changed_files)
    reuse_ratio = (parent_docs - changed_docs) / parent_docs

    return reuse_ratio >= MIN_REUSE_RATIO
```

### 3.3 SCIP Index Generation

**File:** `historepo_ai/src/services/scip/base_scip_extractor.py`

**Index Flow (lines 110-149):**
```
1. _run_indexer() → Execute scip-python/typescript/etc binary
2. Wait for process completion with timeout
3. Read binary protobuf from output file
4. _parse_scip_output() → Deserialize protobuf
5. _convert_protobuf_index() → Convert to Index dataclass
6. Optional: _merge_documents() with parent index
7. _persist_index_to_disk() → Save as gzipped JSON
```

**Language Support:**

| Language | Indexer | Requires Build | Fallback |
|----------|---------|----------------|----------|
| Python | scip-python | No | Tree-sitter |
| TypeScript/JS | scip-typescript | No | Tree-sitter |
| Java | scip-java | Yes (Maven/Gradle) | Tree-sitter |
| Go | scip-go | No | Tree-sitter |
| Rust | rust-analyzer | No | Tree-sitter |
| C/C++ | scip-clang | Yes (compile_commands.json) | Tree-sitter |
| C# | scip-dotnet | Yes | Tree-sitter |

---

## 4. Graph Construction & Querying

### 4.1 Graph Building Algorithm

**File:** `historepo_ai/src/services/temporal/dependency_tracker.py`

The dependency graph uses a **two-pass algorithm** to build from SCIP indices:

```python
# Pass 1: Create Nodes (lines 302-358)
for doc in index.documents:
    for occ in doc.occurrences:
        if not is_definition(occ.symbol_roles):
            continue

        category = get_symbol_category(occ.symbol)
        if not is_architectural_symbol(category, occ.symbol):
            continue  # Skip variables, parameters, locals

        graph.add_symbol(
            symbol_id=occ.symbol,
            display_name=resolve_name(occ.symbol),
            kind=category,
            file_path=doc.relative_path,
            line_number=occ.range.start.line
        )

# Pass 2: Create Edges (lines 365-416)
for doc in index.documents:
    for occ in doc.occurrences:
        if is_definition(occ.symbol_roles):
            continue  # Only references create edges

        source = find_enclosing_definition(doc, occ.range)
        target = occ.symbol

        graph.add_dependency(
            source_symbol=source,
            target_symbol=target,
            dependency_type=classify_dependency(occ)
        )
```

**Architectural Filtering (lines 148-188):**
```python
ARCHITECTURAL_CATEGORIES = {'module', 'class', 'function', 'method'}

def is_architectural_symbol(category, symbol_id):
    # Allow module, class, function, method
    if category in ARCHITECTURAL_CATEGORIES:
        return True

    # Filter out: parameter, variable, local, constant, property
    return False
```

### 4.2 Graph Data Structures

**File:** `historepo_ai/src/services/graph/dependency_graph.py`

```python
class RustworkxDependencyGraph:
    """Primary dependency graph using rustworkx (5-50x faster than NetworkX)."""

    # Primary graph - all dependencies
    _graph: rx.PyDiGraph  # or nx.DiGraph
    _symbol_to_idx: Dict[str, int]
    _idx_to_symbol: Dict[int, str]

    # Inheritance-only subgraph for fast subclass queries
    _inheritance_graph: rx.PyDiGraph
    _inheritance_symbol_to_idx: Dict[str, int]

    # Caches (invalidated on mutation)
    _hotspots_cache: Optional[List[str]]
    _circular_deps_cache: Optional[List[Tuple[str, str]]]
    _subclasses_cache: Dict[str, List[str]]
```

### 4.3 Hotspot Identification

**Algorithm (lines 675-718):** Standard deviation threshold on in-degree

```python
def find_hotspots(self, threshold_std: float = 1.5) -> List[str]:
    # Check cache first
    if self._hotspots_cache is not None:
        return self._hotspots_cache

    # Calculate in-degrees
    in_degrees = {sym: self.get_in_degree(sym) for sym in self.get_all_symbols()}

    # Statistical threshold
    values = list(in_degrees.values())
    mean = sum(values) / len(values)
    variance = sum((x - mean) ** 2 for x in values) / len(values)
    std_dev = math.sqrt(variance)
    threshold = mean + (threshold_std * std_dev)

    # Filter to hotspots
    hotspots = [sym for sym, degree in in_degrees.items() if degree >= threshold]

    # Cache and return
    self._hotspots_cache = hotspots
    return hotspots
```

### 4.4 Dependency Querying

**Direct Dependents (lines 591-603):**
```python
def get_dependents(self, symbol_id: str) -> List[str]:
    idx = self._symbol_to_idx.get(symbol_id)
    if idx is None:
        return []

    # rustworkx: predecessor_indices
    # networkx: predecessors
    pred_indices = self._graph.predecessor_indices(idx)
    return [self._idx_to_symbol[i] for i in pred_indices]
```

**Transitive Dependents (lines 605-629):**
```python
def get_transitive_dependents(self, symbol_id: str, max_depth: int = 10) -> Set[str]:
    visited = set()
    queue = deque([(symbol_id, 0)])

    while queue:
        current, depth = queue.popleft()
        if depth >= max_depth or current in visited:
            continue

        visited.add(current)

        # Stop at external/boundary nodes
        if self.is_external(current):
            continue

        for dep in self.get_dependents(current):
            queue.append((dep, depth + 1))

    visited.discard(symbol_id)  # Exclude source
    return visited
```

### 4.5 Impact Analysis

**File:** `historepo_ai/src/services/graph/dependency_graph.py:751-817`

```python
def analyze_impact(self, symbol_id: str) -> ImpactAnalysis:
    direct = self.get_dependents(symbol_id)
    transitive = self.get_transitive_dependents(symbol_id)
    subclasses = self.get_subclasses(symbol_id)

    # Risk calculation with inheritance boost
    dependent_count = len(transitive)
    subclass_count = len(subclasses)

    if subclass_count > 0:
        # Inheritance is severe
        if dependent_count > 10 or subclass_count > 5:
            risk_level = "critical"
        elif dependent_count > 5 or subclass_count > 2:
            risk_level = "high"
        else:
            risk_level = "medium"
    else:
        # Standard dependency risk
        if dependent_count > 20:
            risk_level = "critical"
        elif dependent_count > 10:
            risk_level = "high"
        elif dependent_count > 5:
            risk_level = "medium"
        elif dependent_count > 0:
            risk_level = "low"
        else:
            risk_level = "none"

    return ImpactAnalysis(
        symbol_id=symbol_id,
        direct_dependents=direct,
        transitive_dependents=list(transitive),
        subclasses=subclasses,
        risk_level=risk_level,
        affected_files=get_files_for_symbols(transitive | set(subclasses))
    )
```

---

## 5. Symbol Extraction & Resolution

### 5.1 SCIP Symbol Format

**File:** `historepo_ai/src/models/scip_schemas.py:292-349`

```
Symbol ID Format: scheme language descriptor1 descriptor2...

Examples:
- Python class:    scip-python python local `module.py`/`ClassName`#
- Python function: scip-python python local `module.py`/function_name().
- Python method:   scip-python python local `module.py`/`ClassName`#method().
- Java:            scip-java maven com.example:project 1.0.0 src/`MyClass`#method().
```

**Symbol Roles (Bitmask):**
```python
class SymbolRole(IntEnum):
    DEFINITION = 1 << 0       # 1 - Symbol is defined here
    IMPORT = 1 << 1           # 2 - Symbol is imported
    WRITE_ACCESS = 1 << 2     # 4 - Symbol is written to
    READ_ACCESS = 1 << 3      # 8 - Symbol is read from
    GENERATED = 1 << 4        # 16 - Generated code
    TEST = 1 << 5             # 32 - Test code
    FORWARD_DEFINITION = 1 << 6  # 64 - Forward declaration
```

### 5.2 Symbol Resolution

**File:** `historepo_ai/src/services/scip/symbol_resolver.py`

The resolver converts SCIP IDs to human-readable names:

```python
class SymbolResolver:
    def __init__(self, index: Index, repo_path: str):
        # Build lookup tables
        self._symbol_by_name: Dict[str, List[SymbolMatch]]
        self._symbol_by_file: Dict[str, List[SymbolMatch]]
        self._symbol_by_scip: Dict[str, SymbolMatch]

    def resolve(
        self,
        name: str,
        file_path: Optional[str] = None,
        kind: Optional[str] = None,
        line_number: Optional[int] = None
    ) -> Optional[ResolvedSymbol]:
        candidates = self._find_candidates(name)
        scored = self._score_candidates(candidates, file_path, kind, line_number)
        return scored[0] if scored else None
```

**Resolution Strategies:**
1. **EXACT**: Direct display name match
2. **QUALIFIED**: `MyClass.method` style lookup
3. **FUZZY_LOCATION**: Name + file + line proximity
4. **FUZZY_SUBSTRING**: Partial matching

---

## 6. Temporal Analysis Services

### 6.1 TemporalSCIPService

**File:** `historepo_ai/src/services/temporal/temporal_scip_service.py`

**Main Orchestrator - Key State:**
```python
class TemporalSCIPService:
    # Injected services
    git_service: GitService
    scip_service: SCIPService
    llm_service: Optional[LLMService]
    store: SCIPStore

    # Runtime state (IN-MEMORY, per-session)
    _symbol_timelines: Dict[str, SymbolTimeline]
    _dependency_evolution: List[SemanticDelta]
    _current_context: Optional[TemporalContext]
    _nx_dependency_graph: Optional[NetworkXDependencyGraph]
    _worktree_indexer: Optional[WorktreeIndexer]
```

### 6.2 Symbol Timeline Service

**File:** `historepo_ai/src/services/temporal/symbol_timeline.py`

**Timeline Building (lines 36-76):**
```python
async def build_timelines(self, commits: List[str]) -> Dict[str, SymbolTimeline]:
    previous_index = None

    for commit in commits:
        current_index = await self._get_index_for_commit(commit)

        if previous_index:
            # Diff indices to detect changes
            changes = self._diff_indices(previous_index, current_index)
            self._apply_changes(changes)
        else:
            # First commit - initialize all symbols
            self._initialize_from_index(current_index)

        previous_index = current_index

    # Calculate stability scores
    for timeline in self._timelines.values():
        timeline.stability_score = self._calculate_stability(timeline)

    return self._timelines
```

**Change Types Detected:**
- `CREATED`: New symbol appears
- `DELETED`: Symbol removed (with rename detection)
- `SIGNATURE_CHANGED`: Parameters or return type modified
- `MOVED`: File location changed
- `RENAMED`: Name changed in same file
- `VISIBILITY_CHANGED`: Public → Private

**Stability Score Calculation (lines 348-392):**
```python
def _calculate_stability(self, timeline: SymbolTimeline) -> float:
    change_count = len(timeline.changes)

    # Base instability from change frequency
    base_instability = min(change_count / 10.0, 1.0)

    # Breaking change penalties
    breaking_penalty = sum([
        0.5 if change.type == DELETED else 0,
        0.3 if change.type == SIGNATURE_CHANGED else 0,
        0.2 if change.type == RENAMED else 0,
        0.15 if change.type == VISIBILITY_CHANGED else 0
        for change in timeline.changes
    ])

    total_instability = min(base_instability + breaking_penalty, 1.0)
    return 1.0 - total_instability
```

### 6.3 Breaking Change Detection

**File:** `historepo_ai/src/services/temporal/breaking_change_detector.py`

**Risk Weights (lines 37-46):**
```python
CHANGE_RISK_WEIGHTS = {
    ChangeType.DELETED: 1.0,
    ChangeType.SIGNATURE_CHANGED: 0.8,
    ChangeType.RENAMED: 0.6,
    ChangeType.MOVED: 0.5,
    ChangeType.VISIBILITY_CHANGED: 0.4,
    ChangeType.DEPRECATED: 0.2,
    ChangeType.MODIFIED: 0.1,
    ChangeType.CREATED: 0.0
}
```

**Risk Calculation (lines 123-155):**
```python
def _calculate_risk_level(self, change, dependent_count, graph):
    base_risk = CHANGE_RISK_WEIGHTS.get(change.type, 0.0)

    # Adjust for dependent count
    if dependent_count > 20:
        base_risk += 0.3
    elif dependent_count > 10:
        base_risk += 0.2
    elif dependent_count > 5:
        base_risk += 0.1

    # Hotspot boost
    if change.symbol_id in graph.find_hotspots():
        base_risk += 0.15

    return min(base_risk, 1.0)
```

---

## 7. Sentinel Service (AI Guardrail)

### 7.1 Architecture

**File:** `historepo_ai/src/services/sentinel/sentinel_service.py`

The Sentinel Service implements the "Living Legend Protocol" - providing historical context that AI assistants lack.

```python
class HistoricalSentinelService:
    """
    Key capabilities:
    1. Detect explicit and implicit reverts
    2. Track code oscillation patterns
    3. Identify zombie code reintroduction
    4. Assess risk based on historical context
    5. Provide graph-aware impact analysis
    6. Generate LLM insights with temporal context
    """

    # Configuration
    DEFAULT_LOOKBACK_COMMITS = 500
    DEFAULT_LOOKBACK_DAYS = 180
    CACHE_MAX_SIZE = 100
    OSCILLATION_WINDOW_DAYS = 30
    HIGH_RISK_THRESHOLD = 0.7

    # Components
    revert_detector: RevertDetector
    oscillation_tracker: OscillationTracker
    risk_assessor: LivingLegendAssessor
```

### 7.2 Revert Detection

**File:** `historepo_ai/src/services/sentinel/revert_detector.py`

**Detection Methods:**
1. **Explicit Revert**: Commit message contains "revert", "Revert"
2. **Implicit Revert**: Code diff reverses previous changes
3. **Structural Match**: Hash of code structure matches reverted code

### 7.3 Oscillation Tracking

**File:** `historepo_ai/src/services/sentinel/oscillation_tracker.py`

Detects "flip-flop" patterns where code oscillates between states:

```python
def detect_oscillation(self, file_path: str, window_days: int = 30):
    """
    Oscillation score = number of direction changes / total changes

    Example: A→B→A→B→A = 4 direction changes / 4 changes = 1.0 (high oscillation)
    Example: A→B→C→D = 0 direction changes / 3 changes = 0.0 (no oscillation)
    """
```

### 7.4 Chesterton's Fence

The system identifies "defensive code" that should not be removed without understanding why it exists:

**Criteria:**
1. Code older than 2 years with low recent churn → **Load-Bearing Legacy**
2. Code with high oscillation → **Contentious Hotspot**
3. Code with related revert history → **Previously Rejected Pattern**
4. Code added after bug fixes → **Defensive Code**

---

## 8. VS Code Extension Architecture

### 8.1 Extension Lifecycle

**File:** `historepo-vscode/src/extension.ts`

```typescript
// Activation Sequence
export async function activate(context: ExtensionContext): Promise<void> {
    // Phase 1: Bootstrap (lines 25-42)
    logger = new Logger("Historepo");
    contextManager = new ContextManager();
    mcpStatusBar = new MCPStatusBar();
    jobProgressStatusBar = new JobProgressStatusBar();
    mcpClient = new HistorepoMCPClient(logger);
    lifecycleManager = new MCPLifecycleManager(context, mcpClient, logger);
    jobManager = new JobManager(mcpClient, logger);

    // Phase 2: Wiring (lines 46-117)
    registerChatParticipant(context, mcpClient, lifecycleManager, jobManager, logger);
    registerMCPServerProvider(context);
    registerCommands(context, { mcpClient, lifecycleManager, jobManager, ... });

    // Phase 3: Initialization (lines 122-158)
    const workspaceRoot = getWorkspaceRoot();
    await lifecycleManager.start(workspaceRoot);

    if (config.autoStartAnalysis && mcpClient.isConnected()) {
        await jobManager.startFullAnalysis(config.maxCommitsToAnalyze);
    }
}
```

### 8.2 MCP Client Implementation

**File:** `historepo-vscode/src/mcp/client.ts`

**Connection Flow:**
1. Validate Python executable (lines 77-100)
2. Spawn Python process with environment (lines 114-129)
3. Set up readline interface for JSON-RPC (lines 132-141)
4. Send `initialize` request (lines 195-211)
5. Send `notifications/initialized` to complete handshake (line 214)

**Request/Response Pattern:**
```typescript
private async sendRequest(method: string, params: unknown, timeout: number = 30000): Promise<unknown> {
    const id = ++this.requestId;
    const request: JsonRpcRequest = { jsonrpc: "2.0", id, method, params };

    return new Promise((resolve, reject) => {
        const timeoutId = setTimeout(() => {
            this.pendingRequests.delete(id);
            reject(new Error(`Request timeout: ${method}`));
        }, timeout);

        this.pendingRequests.set(id, { resolve, reject, timeout: timeoutId });

        const message = JSON.stringify(request) + "\n";
        this.process.stdin.write(message);
    });
}
```

### 8.3 Job Management

**File:** `historepo-vscode/src/jobs/jobManager.ts`

**Polling Loop (lines 115-139):**
```typescript
private startPolling(jobId: string): void {
    const interval = setInterval(async () => {
        const status = await this.client.checkJobStatus(jobId);

        const job = this.jobs.get(jobId);
        job.status = status;
        this._onJobUpdate.fire(job);

        if (this.isTerminalState(status.state)) {
            this.stopPolling(jobId);
            this._onJobComplete.fire(job);
        }
    }, getConfig().jobPollingInterval);  // Default: 3000ms

    this.pollingIntervals.set(jobId, interval);
}
```

### 8.4 Chat Participant

**File:** `historepo-vscode/src/chat/participant.ts`

**Commands:**
- `/safety` - Quick safety check on current file
- `/why` - Chesterton's Fence analysis
- `/history <symbol>` - Symbol evolution
- `/analyze` - Start full analysis
- `/status` - Backend status
- `/jobs` - List active jobs
- `/cancel` - Cancel running jobs

---

## 9. MCP Tool Capabilities

### 9.1 Tool Categories

| Category | Count | Purpose |
|----------|-------|---------|
| **Agentic** | 13 | High-level composite operations |
| **Temporal** | 12 | Symbol evolution and analysis |
| **Semantic** | 5 | Symbol search and resolution |
| **Sentinel** | 6 | Safety and guardrail checks |
| **SCIP** | 4 | Low-level indexing |
| **Installer** | 3 | Dependency management |

### 9.2 Key Agentic Tools

**File:** `historepo_ai/src/server/agentic_tools.py`

| Tool | Purpose | Key Capabilities |
|------|---------|------------------|
| `historepo_quick_safety_check` | One-click safety analysis | Evolution history, Chesterton's Fence, zombie detection |
| `historepo_why_does_this_exist` | Understand code origin | Living legend, bug-fix detection, revert history |
| `historepo_search_then_impact` | Two-phase impact analysis | SCIP + IDE search integration |
| `historepo_start_full_analysis` | Background analysis | Async job with progress |
| `historepo_check_job_status` | Poll job status | State, progress, result |
| `historepo_get_edit_context` | Context injection | Hotspots, fences, safety recommendations |

### 9.3 Key Temporal Tools

**File:** `historepo_ai/src/server/temporal_tools.py`

| Tool | Purpose |
|------|---------|
| `analyze_repository_temporal` | Full temporal analysis |
| `get_symbol_evolution` | Complete symbol history |
| `find_symbol_renames` | Track rename history |
| `get_unstable_symbols` | Find volatile symbols |
| `predict_change_impact` | Dependency impact |
| `get_breaking_changes_since` | Breaking changes between commits |
| `get_symbol_dependencies` | Direct dependencies |
| `find_dependency_cycles` | Circular dependency detection |

### 9.4 Key Sentinel Tools

**File:** `historepo_ai/src/server/sentinel_tools.py`

| Tool | Purpose |
|------|---------|
| `historepo_get_chestertons_fences` | Identify defensive code |
| `historepo_validate_refactor_safety` | Pre-refactor risk check |
| `historepo_get_revert_history` | Find past reverts |
| `historepo_check_zombie_pattern` | Detect reintroduced code |
| `historepo_get_oscillation_metrics` | Find flip-flop patterns |
| `historepo_assess_symbol_risk` | Full risk assessment |

---

## 10. Persistence & Caching

### 10.1 Storage Locations

```
~/.historepo/
├── {repo_hash}/                      # Per-repository storage
│   ├── metadata.json                 # Repo metadata
│   ├── coupling_graph.json           # Temporal coupling
│   └── legends/                      # Living legends
│       ├── src_main.py.json
│       └── ...
│
├── scip_indices/                     # SCIP indices
│   └── {repo_id}/
│       ├── commits/
│       │   ├── {commit[:8]}.scip.gz  # Gzipped SCIP index
│       │   └── ...
│       ├── resolved_names/
│       │   └── {commit[:8]}.json.gz
│       ├── incremental/
│       │   └── {commit}.scip.incr.gz
│       ├── temporal/
│       │   ├── timelines/
│       │   ├── dependency_graphs/
│       │   ├── insights/
│       │   └── context.json.gz
│       └── metadata.json
│
└── sentinel/                         # Sentinel data
    └── {repo_id}/
        ├── reverts/
        │   ├── index.json.gz
        │   └── {commit[:12]}.json
        ├── oscillation/
        │   ├── files.json.gz
        │   └── symbols.json.gz
        ├── structural_hashes/
        │   └── {file_hash}.json.gz
        └── risk_cache/
            └── {symbol_hash}.json
```

### 10.2 What Gets Persisted vs. In-Memory

| Data Type | Persisted | In-Memory | Notes |
|-----------|-----------|-----------|-------|
| **SCIP Indices** | Yes (.scip.gz) | Cached during analysis | Gzip compressed, ~10-50MB per commit |
| **Symbol Timelines** | No | Yes | Rebuilt per analysis session |
| **Dependency Graphs** | Partial | Primary | Cached in CommitGraphManager (LRU 10) |
| **Breaking Alerts** | No | Yes | Regenerated per analysis |
| **Living Legends** | Yes (JSON) | Cached | Incremental update support |
| **Revert Events** | Yes (JSON) | LRU cached | 500-item LRU cache |
| **Oscillation Metrics** | Yes (gzip) | LRU cached | 200-item LRU cache |
| **Structural Hashes** | Yes (gzip) | LRU cached | 1000-item LRU cache |
| **Risk Assessments** | Partial | TTL cached | 1800s TTL in memory |
| **Worktrees** | Ephemeral | N/A | Cleaned after analysis |

### 10.3 Cache Invalidation

**Dependency Graph Caches:**
```python
# Invalidated on: add_symbol, add_dependency, remove_symbol, remove_dependency
self._hotspots_cache = None
self._circular_deps_cache = None
self._subclasses_cache = {}  # Symbol-keyed
```

**Sentinel Store Caches:**
```python
# LRU with TTL (1 hour default)
class CacheEntry:
    data: Any
    created_at: datetime
    ttl_seconds: int = 3600

    def is_expired(self) -> bool:
        elapsed = (datetime.now(timezone.utc) - self.created_at).total_seconds()
        return elapsed > self.ttl_seconds
```

---

## 11. Async/Sync Execution Patterns

### 11.1 Async Operations (I/O-bound)

| Component | Method | Pattern |
|-----------|--------|---------|
| TemporalSCIPService | `analyze_repository()` | Main async orchestrator |
| WorktreeIndexer | `index_commits_parallel()` | `asyncio.Semaphore` + `gather()` |
| WorktreeManager | `checkout()` | `@asynccontextmanager` |
| SCIPStore | `save_index()`, `get_index()` | Async file I/O |
| LLMService | `complete()` | Async HTTP calls |
| SentinelService | `analyze_repository()` | Async orchestration |

### 11.2 Sync Operations (CPU-bound)

| Component | Method | Reason |
|-----------|--------|--------|
| DependencyTracker | `_build_graph_from_index()` | Graph construction |
| SymbolTimelineService | `_diff_indices()` | In-memory comparison |
| BreakingChangeDetector | `_detect_breaking_in_delta()` | Symbol enumeration |
| SCIPExtractor | `_parse_scip_output()` | Protobuf parsing |
| SCIPExtractor | `_convert_protobuf_index()` | Data transformation |

### 11.3 Hybrid Pattern (Async wrapper over sync)

```python
# IncrementalIndexer.get_changed_files() - lines 128-174
async def get_changed_files(self, from_commit, to_commit):
    # Uses executor to run sync GitDiffUtils in thread pool
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        None,  # Default executor
        self._get_changed_files_sync,
        from_commit,
        to_commit
    )
```

---

## 12. Data Flow Diagrams

### 12.1 Full Analysis Flow

```
User: "@historepo /analyze"
         │
         ▼
┌─────────────────────────────────────────────────────────────────────┐
│ VS Code Extension                                                    │
│ chat/participant.ts:115 → jobManager.startFullAnalysis()            │
│                           jobManager.ts:37 → client.startFullAnalysis()
└──────────────────────────────────┬──────────────────────────────────┘
                                   │ JSON-RPC: tools/call
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│ MCP Server (Python)                                                  │
│ agentic_tools.py → AgenticRouter.start_analysis_job()               │
│ agentic_router.py:create_job() → Returns job_id immediately         │
│                                                                      │
│ Background Task (asyncio.create_task):                               │
│   temporal_scip_service.analyze_repository()                        │
│   ├─ Phase 2: WorktreeIndexer.index_commits_parallel()              │
│   │  └─ 4 concurrent worktrees                                       │
│   │  └─ SCIPExtractor.index_repository() per commit                 │
│   │  └─ SCIPStore.save_index() - Persist                            │
│   ├─ Phase 3-5: Symbol extraction, deltas, timelines (in-memory)    │
│   ├─ Phase 6: DependencyTracker.build_graph_from_index() (in-memory)│
│   ├─ Phase 7: BreakingChangeDetector (in-memory alerts)             │
│   └─ Phase 8-9: Insights, cleanup                                    │
└──────────────────────────────────┬──────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│ Polling Loop                                                         │
│ jobManager.ts:startPolling() → Every 3s                             │
│ client.checkJobStatus(job_id) → agentic_router.get_job_status()     │
│ Fire onJobUpdate → Status bar, Tree view refresh                     │
│                                                                      │
│ On completion:                                                       │
│ Fire onJobComplete → Show notification                               │
│ Set context: historepo:hasAnalysis = true                           │
└─────────────────────────────────────────────────────────────────────┘
```

### 12.2 Safety Check Flow

```
User: Right-click → "Quick Safety Check"
         │
         ▼
┌─────────────────────────────────────────────────────────────────────┐
│ VS Code Extension                                                    │
│ commands/index.ts:215 → mcpClient.quickSafetyCheck(filePath)        │
└──────────────────────────────────┬──────────────────────────────────┘
                                   │ JSON-RPC: tools/call
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│ MCP Server → agentic_tools.py:_handle_quick_safety_check()          │
│                                                                      │
│ 1. Get Sentinel Service                                              │
│ 2. sentinel.get_file_context(file_path)                             │
│    ├─ RevertDetector.find_reverts_for_file()                        │
│    ├─ OscillationTracker.get_oscillation_metrics()                  │
│    └─ RiskAssessor.assess_file_risk()                               │
│                                                                      │
│ 3. If symbol_name provided:                                          │
│    ├─ temporal.get_symbol_timeline(symbol_name)                     │
│    ├─ graph.analyze_impact(symbol_id)                               │
│    └─ graph.get_dependents(symbol_id)                               │
│                                                                      │
│ 4. Format Markdown response with risk level                         │
└──────────────────────────────────┬──────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│ Output: Markdown Response                                            │
│ # 🔍 Safety Check: {file_path}                                      │
│ **Risk Level:** 🟡 MEDIUM                                           │
│ **Dependents:** 7 symbols in 4 files                                │
│ **History:** 3 changes in last 30 days                              │
│ ## ⚠️ Warnings                                                       │
│ - This code was reverted in commit abc123 (2024-01-15)              │
│ - High oscillation detected (0.6)                                    │
│ ## 💡 Recommendations                                                │
│ - Review related revert: "fix: restore validation"                  │
│ - Consider adding tests before modifying                            │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 13. Performance Characteristics

### 13.1 Indexing Performance

| Operation | Time | Notes |
|-----------|------|-------|
| Full index (Python, 100 commits) | 60-90s | Parallel worktrees |
| Incremental index (1-3 files) | 2-5s | 10-100x faster |
| Tree-sitter fallback | 30-40s | No type info |
| Protobuf parse | 1-2s | Per commit |
| Persistence (gzip) | 50-100ms | Per index |

### 13.2 Query Performance

| Query | Complexity | Notes |
|-------|------------|-------|
| `get_dependents()` | O(deg) | Direct predecessors |
| `get_transitive_dependents()` | O(V+E) | BFS with depth limit |
| `find_hotspots()` | O(V) | Cached after first call |
| `find_circular_dependencies()` | O(V+E) | Cached |
| `analyze_impact()` | O(V+E) | Combines multiple queries |

### 13.3 Memory Usage

| Component | Size | Notes |
|-----------|------|-------|
| Single SCIP index | 10-50MB | Depends on repo size |
| Dependency graph | 1-5MB | ~1000 nodes typical |
| Symbol timelines | 500KB-2MB | Per analysis |
| Index cache | 40-200MB | 4 indices max |
| LRU caches | ~50MB total | Sentinel store |

---

## 14. Known Limitations & Future Work

### 14.1 Current Limitations

1. **Single-repo only**: No cross-repository analysis
2. **In-memory graphs**: Rebuilds on server restart
3. **No real-time indexing**: Requires manual re-analysis
4. **Limited language support**: Best for Python/TypeScript
5. **LLM dependency**: Some features require API key

### 14.2 Architectural Improvements to Consider

1. **SQLite/PostgreSQL backend**: Replace JSON files
2. **Incremental graph persistence**: Save per-commit graphs
3. **Webhooks for live indexing**: GitHub/GitLab integration
4. **Distributed indexing**: Multi-worker architecture
5. **Graph database (Neo4j)**: For complex dependency queries

### 14.3 UX Improvements to Consider

1. **Progress visualization**: Show indexing graph in VS Code
2. **Inline annotations**: Show risk levels in editor gutter
3. **Diff view integration**: Highlight risky changes in PR view
4. **Team dashboards**: Aggregate risk metrics across projects
5. **Custom rule engine**: User-defined Chesterton's Fence patterns

---

## Appendix A: Key Method Reference

### Indexing Pipeline

| Method | File | Line | Purpose |
|--------|------|------|---------|
| `analyze_repository()` | temporal_scip_service.py | 422 | Main orchestrator |
| `index_commits_parallel()` | worktree_indexer.py | 142 | Parallel indexing |
| `_build_graph_from_index()` | dependency_tracker.py | 284 | Graph construction |
| `build_timelines()` | symbol_timeline.py | 36 | Timeline building |
| `_detect_breaking_in_delta()` | breaking_change_detector.py | 269 | Breaking detection |

### Graph Operations

| Method | File | Line | Purpose |
|--------|------|------|---------|
| `add_symbol()` | dependency_graph.py | 169 | Add node |
| `add_dependency()` | dependency_graph.py | 278 | Add edge |
| `get_dependents()` | dependency_graph.py | 591 | Direct dependents |
| `get_transitive_dependents()` | dependency_graph.py | 605 | Cascading impact |
| `find_hotspots()` | dependency_graph.py | 675 | High-coupling nodes |
| `analyze_impact()` | dependency_graph.py | 751 | Full impact analysis |

### Storage

| Method | File | Line | Purpose |
|--------|------|------|---------|
| `save_index()` | scip_store.py | 175 | Persist SCIP index |
| `get_index()` | scip_store.py | 208 | Load SCIP index |
| `save_legend()` | json_store.py | 95 | Persist living legend |
| `save_revert_event()` | sentinel_store.py | 165 | Save revert data |

---

*Document generated for Portcullis AI v0.1.0-beta.1*
*Last updated: January 2026*
