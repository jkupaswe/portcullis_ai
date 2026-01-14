# Temporal SCIP Service - Comprehensive Workflow Documentation

> **Purpose**: This document provides a comprehensive overview of the temporal SCIP analysis workflow for CTO onboarding. It details each phase, service dependencies, data structures, and debugging entry points to facilitate investigation of indexing bugs.

## Table of Contents

1. [End-to-End Flow: VS Code → Analysis](#end-to-end-flow-vs-code--analysis)
2. [Architecture Overview](#architecture-overview)
3. [Service Directory Structure](#service-directory-structure)
4. [Core Data Structures](#core-data-structures)
5. [Analysis Workflow Phases](#analysis-workflow-phases)
6. [Service Dependency Graph](#service-dependency-graph)
7. [Key Configuration Constants](#key-configuration-constants)
8. [Debugging Entry Points](#debugging-entry-points)
9. [Common Indexing Issues](#common-indexing-issues)

---

## End-to-End Flow: VS Code → Analysis

This section documents the complete call chain from VS Code extension to the temporal SCIP service.

### Entry Points (Where Analysis is Triggered)

#### 1. Extension Activation (Automatic on Startup)

**File**: `historepo-vscode/src/extension.ts:173-195`

```typescript
// Auto-start analysis (in a separate try-catch so server failures don't conflate with analysis failures)
if (config.autoStartAnalysis && mcpClient.isConnected()) {
  try {
    logger.info("Auto-starting analysis...");
    await jobManager.startFullAnalysis(config.maxCommitsToAnalyze);  // LINE 177
  } catch (analysisError) {
    logger.warn("Auto-start analysis failed (extension will still work)", analysisError);
    telemetry.error("auto_analysis_failed", "activation");
  }
}
```

**Configuration** (`historepo-vscode/src/utils/config.ts:45-56`):
- `autoStartAnalysis: true` (enabled by default)
- `maxCommitsToAnalyze: 100`
- `jobPollingInterval: 3000` (3 seconds)

#### 2. Command Palette: "Portcullis: Start Full Analysis"

**File**: `historepo-vscode/src/commands/index.ts:83-114`

```typescript
context.subscriptions.push(
    vscode.commands.registerCommand('portcullis.startAnalysis', async () => {
        telemetry.commandExecuted('start_analysis');

        if (!mcpClient.isConnected()) {
            const action = await vscode.window.showWarningMessage(
                'Portcullis is not connected. Initialize now?',
                'Initialize', 'Cancel'
            );
            if (action === 'Initialize') {
                await vscode.commands.executeCommand('portcullis.initialize');
            }
            // ...
        }

        try {
            const config = getConfig();
            await jobManager.startFullAnalysis(config.maxCommitsToAnalyze);  // LINE 105
        } catch (error) {
            logger.error('Failed to start analysis', error);
        }
    })
);
```

**Command ID**: `portcullis.startAnalysis`

#### 3. GitHub Copilot Chat: @portcullis /analyze

**File**: `historepo-vscode/src/chat/participant.ts:127-132`

```typescript
case "analyze": {
  stream.markdown('🚀 Starting full repository analysis...\n\n');
  const jobId = await jobManager.startFullAnalysis(100);  // LINE 129 - hardcoded 100
  stream.markdown(`Analysis started! Job ID: \`${jobId}\`\n\n`);
  break;
}
```

**Chat Command**: `@portcullis /analyze`

---

### Complete Call Chain Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           VS CODE EXTENSION                                  │
│                                                                             │
│  [1] Extension Activation        [2] Command Palette       [3] Copilot Chat │
│      extension.ts:177            commands/index.ts:105     participant.ts:129│
│             │                           │                        │          │
│             └───────────────────────────┼────────────────────────┘          │
│                                         ▼                                    │
│                    jobManager.startFullAnalysis(maxCommits)                  │
│                              jobManager.ts:31-66                             │
└─────────────────────────────────────────┬───────────────────────────────────┘
                                          │
                                          ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              MCP CLIENT                                      │
│                                                                             │
│         mcpClient.startFullAnalysis(maxCommits, forceFull)                  │
│                           client.ts:654-756                                 │
│                                   │                                          │
│                                   ▼                                          │
│            callTool("historepo_start_full_analysis", {                      │
│                max_commits: maxCommits,                                      │
│                force_full: forceFull                                        │
│            })                                                                │
│                           client.ts:613-650                                 │
│                                   │                                          │
│                                   ▼                                          │
│               sendRequest("tools/call", {name, arguments})                  │
│                    [JSON-RPC 2.0 over stdio]                                │
└─────────────────────────────────────────┬───────────────────────────────────┘
                                          │
                    ═══════════════════════════════════════
                         (Process Boundary - stdio pipe)
                    ═══════════════════════════════════════
                                          │
                                          ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                          PYTHON MCP SERVER                                   │
│                                                                             │
│            handle_agentic_tool("historepo_start_full_analysis")             │
│                        agentic_tools.py:355+                                │
│                                   │                                          │
│                                   ▼                                          │
│                         Tool Handler Logic:                                  │
│                    ┌────────────────────────────┐                           │
│                    │ max_commits = args.get("max_commits", 100)             │
│                    │ force_full = args.get("force_full", False)             │
│                    │ incremental = not force_full                            │
│                    │                                                        │
│                    │ job_id = router.create_job("full_analysis")            │
│                    │ router.start_job(job_id, async_analysis_fn)            │
│                    └────────────────────────────┘                           │
│                                   │                                          │
│                                   ▼                                          │
│    services["temporal"].analyze_repository(                                  │
│        max_commits=max_commits,                                              │
│        languages=languages,           # auto-detect if None                  │
│        incremental=incremental,       # True unless force_full              │
│        progress_callback=callback     # Reports progress to VS Code          │
│    )                                                                         │
│                  temporal_scip_service.py:423                                │
└─────────────────────────────────────────┬───────────────────────────────────┘
                                          │
                                          ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                      TEMPORAL SCIP SERVICE                                   │
│                                                                             │
│                         analyze_repository()                                 │
│                    temporal_scip_service.py:423-941                         │
│                                                                             │
│    Phase 1 → Phase 2 → Phase 3 → ... → Phase 8 → Phase 9                    │
│    (See detailed phase breakdown below)                                      │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

### Parameters at Each Layer

| Layer | Parameter | Default | Source |
|-------|-----------|---------|--------|
| **VS Code Config** | `autoStartAnalysis` | `true` | `config.ts:47` |
| **VS Code Config** | `maxCommitsToAnalyze` | `100` | `config.ts:49` |
| **JobManager** | `maxCommits` | `100` | `jobManager.ts:31` |
| **JobManager** | `forceFull` | `false` | `jobManager.ts:31` |
| **MCP Tool** | `max_commits` | `100` | `agentic_tools.py:263` |
| **MCP Tool** | `force_full` | `false` | `agentic_tools.py:277` |
| **MCP Tool** | `languages` | `null` (auto) | `agentic_tools.py:268` |
| **Temporal Service** | `max_commits` | `100` | `temporal_scip_service.py:425` |
| **Temporal Service** | `languages` | `None` | `temporal_scip_service.py:426` |
| **Temporal Service** | `incremental` | `True` | `temporal_scip_service.py:427` |
| **Temporal Service** | `cleanup_worktrees` | `True` | `temporal_scip_service.py:428` |

---

### MCP Tool Definition

**File**: `historepo_ai/src/server/agentic_tools.py:257-296`

```python
Tool(
    name="historepo_start_full_analysis",
    description="""Start a full repository analysis (async).

For large repositories, this runs in the background:
1. Indexes all commits
2. Builds complete dependency graph
3. Calculates all metrics
4. Generates insights

Returns a job_id to poll for status.
Use historepo_check_job_status to monitor progress.

Note: By default, uses incremental analysis (only new commits since last run).
Set force_full=true to re-analyze all commits from scratch.
    """,
    inputSchema={
        "type": "object",
        "properties": {
            "max_commits": {
                "type": "integer",
                "description": "Maximum commits to analyze",
                "default": 100
            },
            "languages": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Languages to analyze (auto-detect if empty)"
            },
            "force_full": {
                "type": "boolean",
                "description": "Force full re-analysis (ignore cached results)",
                "default": False
            },
            "repo_path": {
                "type": "string",
                "default": "."
            }
        }
    }
),
```

---

### Key Files Reference (E2E)

| Component | File | Key Lines | Purpose |
|-----------|------|-----------|---------|
| Extension Entry | `historepo-vscode/src/extension.ts` | 26-256 | `activate()` function |
| Auto-Start | `historepo-vscode/src/extension.ts` | 173-195 | Triggers on startup |
| Command Palette | `historepo-vscode/src/commands/index.ts` | 83-114 | `portcullis.startAnalysis` |
| Copilot Chat | `historepo-vscode/src/chat/participant.ts` | 127-132 | `/analyze` command |
| Config Defaults | `historepo-vscode/src/utils/config.ts` | 45-56 | Settings |
| Job Manager | `historepo-vscode/src/jobs/jobManager.ts` | 31-66 | `startFullAnalysis()` |
| MCP Client | `historepo-vscode/src/mcp/client.ts` | 654-756 | Tool invocation |
| MCP Tool Call | `historepo-vscode/src/mcp/client.ts` | 613-650 | JSON-RPC send |
| Tool Definition | `historepo_ai/src/server/agentic_tools.py` | 257-296 | Schema |
| Tool Handler | `historepo_ai/src/server/agentic_tools.py` | 355+ | Handler logic |
| Temporal Service | `historepo_ai/src/services/temporal/temporal_scip_service.py` | 423-941 | Core analysis |

---

### Job Polling (Status Updates)

After `analyze_repository()` starts, the VS Code extension polls for status:

**Polling Loop** (`historepo-vscode/src/jobs/jobManager.ts:68-100`):
```typescript
private startPolling(jobId: string): void {
    const intervalMs = this.config.jobPollingInterval;  // Default: 3000ms

    const interval = setInterval(async () => {
        const status = await this.client.checkJobStatus(jobId);
        // Update internal state, fire events
        if (status.state === JobState.COMPLETED || status.state === JobState.FAILED) {
            clearInterval(interval);
        }
    }, intervalMs);
}
```

**Progress Callback** (Python side - `agentic_tools.py`):
```python
def progress_callback(progress: float, message: str = ""):
    """Thread-safe callback to update job progress."""
    router.update_job_progress(job_id, progress, message)
```

---

## Architecture Overview

The Temporal SCIP Service (`TemporalSCIPService`) is the main orchestrator for temporal code intelligence. It implements a **Full Parallel Indexing Strategy** using git worktrees to build a 3D understanding of code: **structure × time × intent**.

### Core Philosophy

```
Index ALL commits → Build complete semantic understanding → Track evolution → Detect risks
```

### Key Design Decisions

1. **Parallel Worktree Indexing**: Uses isolated git worktrees to enable true parallel SCIP indexing without checkout conflicts
2. **Incremental Indexing**: Only indexes changed files when possible (10-100x faster for typical commit sequences)
3. **Architectural Filtering**: Only tracks meaningful symbols (class, function, method, module) - excludes parameters/variables
4. **Persistent Caching**: Uses `SCIPStore` for commit-based caching with gzip compression

---

## Service Directory Structure

```
historepo_ai/src/services/temporal/
├── temporal_scip_service.py       # Main orchestrator (~3,600 lines) - START HERE
├── worktree_indexer.py            # Parallel SCIP indexing (~1,500 lines)
├── worktree_manager.py            # Git worktree lifecycle (~400 lines)
├── incremental_indexer.py         # Changed-file detection (~300 lines)
├── symbol_timeline.py             # Symbol evolution tracking (~500 lines)
├── dependency_tracker.py          # Dependency relationship tracking (~800 lines)
├── breaking_change_detector.py    # Breaking change detection (~700 lines)
├── symbol_name_resolver.py        # Symbol identification (~600 lines)
├── insight_accumulator.py         # LLM-based insights (~400 lines)
├── diff_analyzer.py               # Commit diff analysis (~400 lines)
├── git_diff_utils.py              # Git diff utilities (~300 lines)
├── source_resolver.py             # Source code resolution (~400 lines)
├── semantic_query_service.py      # Impact analysis queries (~400 lines)
├── scip_confidence.py             # SCIP confidence assessment (~200 lines)
├── cross_file_pattern_generator.py # Pattern analysis (~300 lines)
├── worktree_gc.py                 # Worktree garbage collection (~300 lines)
└── __init__.py                    # Module exports (~150 lines)
```

### Related Files

- **Storage**: `historepo_ai/src/storage/scip_store.py` - Persistent caching layer
- **Models**: `historepo_ai/src/models/temporal_schemas.py` - Data structures
- **Graph**: `historepo_ai/src/services/graph/` - Dependency graph implementations

---

## Core Data Structures

### Location: `historepo_ai/src/models/temporal_schemas.py`

### SymbolSnapshot
Represents a symbol at a specific commit:

```python
@dataclass
class SymbolSnapshot:
    symbol_id: str          # SCIP identifier (e.g., "scip-python python local MyClass#method().")
    name: str               # Display name (e.g., "method")
    qualified_name: str     # Full path (e.g., "module.MyClass.method")
    kind: str               # "class" | "function" | "method" | "module"
    file_path: str          # Source file location
    line_number: int        # Line in source
    signature: str          # Function/method signature
    documentation: str      # Docstring if available
    visibility: str         # "public" | "private" | "protected"
    dependencies: List[str] # Symbols this depends on (populated on-demand from graph)
    dependents: List[str]   # Symbols depending on this
    commit_hash: str        # Commit where this snapshot exists
    timestamp: datetime     # When created
```

### SymbolChange
Represents a change between commits:

```python
@dataclass
class SymbolChange:
    symbol_id: str
    change_type: ChangeType  # CREATED | MODIFIED | RENAMED | MOVED | SIGNATURE_CHANGED | DELETED | VISIBILITY_CHANGED
    old_signature: Optional[str]
    new_signature: Optional[str]
    risk_level: str          # "none" | "low" | "medium" | "high" | "critical"
    before: Optional[SymbolSnapshot]
    after: Optional[SymbolSnapshot]
    dependent_count: int
    transitive_dependent_count: int
    affected_files: List[str]
```

### Internal Types (in `temporal_scip_service.py`)

```python
@dataclass
class IndexedCommit:
    """A commit with full SCIP index and extracted semantics."""
    commit_hash: str
    timestamp: datetime
    message: str
    author: str
    index: Dict[str, Any]           # Full SCIP index data
    symbols: Dict[str, SymbolSnapshot]
    dependencies: List[DependencyEdge]
    changes_from_previous: List[SymbolChange] = field(default_factory=list)

@dataclass
class SemanticDelta:
    """Semantic changes between two commits."""
    from_commit: str
    to_commit: str
    symbols_added: List[SymbolSnapshot]
    symbols_removed: List[SymbolSnapshot]
    symbols_modified: List[Tuple[SymbolSnapshot, SymbolSnapshot]]
    dependencies_added: List[DependencyEdge]
    dependencies_removed: List[DependencyEdge]
    breaking_changes: List[SymbolChange]
```

---

## Analysis Workflow Phases

The main entry point is `analyze_repository()` in `temporal_scip_service.py:423`.

### Phase 1: Build Commit History (0-5%)

**Method**: `_get_commits_to_analyze()`
**File**: `temporal_scip_service.py`

**Purpose**: Establish analysis scope and commit ordering.

**Input**:
- `max_commits`: Maximum commits to analyze (default: 100)
- `incremental`: Whether to skip already-indexed commits

**Output**: List of commit hashes in chronological order (oldest first)

**Dependencies**: `GitService`

**Debug Log Pattern**:
```
[TemporalSCIP] Phase 1: Building commit history...
[TemporalSCIP] Found {N} commits to analyze
```

---

### Phase 2: Full Parallel SCIP Indexing (5-50%)

**Method**: `_index_all_commits_parallel()` → `_index_with_worktrees()`
**File**: `temporal_scip_service.py:1036-1196`

**Purpose**: Index all uncached commits using parallel worktrees.

**Sub-steps**:
1. **Cache Check** (`temporal_scip_service.py:1070-1108`): Check `SCIPStore` for existing indices
2. **Worktree Creation** (`worktree_manager.py:126-176`): Create isolated worktrees for each commit
3. **Parallel Indexing** (`worktree_indexer.py:143-253`): Run SCIP indexers concurrently
4. **Index Caching** (`temporal_scip_service.py:1142`): Save new indices to `SCIPStore`

**Dependencies**:
- `WorktreeIndexer` → `WorktreeManager` → `GitService`
- `SCIPService` (Python extractor)
- `SCIPStore` (caching)

**Key Configuration** (`temporal_scip_service.py:148-152`):
```python
MAX_PARALLEL_INDEXERS = 4   # Concurrent workers
INDEX_TIMEOUT_SECONDS = 1800 # 30 min per index
MAX_COMMITS_DEFAULT = 100
```

**Debug Log Pattern**:
```
[TemporalSCIP] Phase 2: Full parallel SCIP indexing...
[TemporalSCIP] ✓ Cache hit: {commit_hash}
[TemporalSCIP] ✗ Cache miss: {commit_hash}
[WorktreeIndexer] Indexing {commit_hash} in worktree: {path}
[WorktreeIndexer] ✓ Indexed {commit_hash} (incremental/full) in {N}s
```

**Critical Bug Investigation Points**:
- Cache hit/miss at `temporal_scip_service.py:1073-1102`
- Worktree creation failure at `worktree_manager.py:154-163`
- Indexer timeout at `worktree_indexer.py:238`

---

### Phase 3: Extract Symbol Snapshots (50-60%)

**Method**: `_extract_all_symbol_snapshots()` → `_extract_symbols_from_index()`
**File**: `temporal_scip_service.py:1777-1605`

**Purpose**: Build semantic representation of code entities from SCIP indices.

**Key Logic** (`temporal_scip_service.py:1383-1605`):
1. Parse SCIP documents and occurrences
2. Filter to **architectural symbols only** (class, function, method, module)
3. Resolve symbol names using `SymbolNameResolver`
4. Determine visibility from naming conventions (_private, __mangled)

**Architectural Filtering** (`temporal_scip_service.py:1517-1519`):
```python
# Only these kinds pass through
kind in ('class', 'function', 'method', 'module')
```

**Symbol Kind Detection** (`temporal_scip_service.py:1607-1648`):
```python
def _determine_kind_from_scip_id(self, symbol_id: str) -> str:
    # Pattern matching on SCIP ID format:
    # - Parameter: ().(name) at end
    # - Method: #name(). pattern
    # - Class: ends with #
    # - Function: has () but no #
    # - Module: ends with /
```

**Debug Log Pattern**:
```
[TemporalSCIP] Symbol extraction for {commit_hash}:
[TemporalSCIP]   Documents: {N}
[TemporalSCIP]   Occurrences seen: {N}
[TemporalSCIP]   Definitions: {N}
[TemporalSCIP]   Architectural symbols: {N}
[TemporalSCIP]   Skipped non-architectural: {N}
```

---

### Phase 4: Compute Semantic Deltas (60-70%)

**Method**: `_compute_all_semantic_deltas()` → `_compute_semantic_delta()`
**File**: `temporal_scip_service.py:2692-2848`

**Purpose**: Track changes between consecutive commits.

**Logic Flow**:
1. Filter to architectural symbols in both commits
2. Compute set differences (added, removed, common)
3. For common symbols, check for modifications (signature, visibility, file, name)
4. Track dependency edge changes
5. Detect breaking changes via `BreakingChangeDetector`

**Debug Log Pattern**:
```
[SemanticDelta] {prev_commit} -> {curr_commit}
[SemanticDelta]   Prev symbols: {N} total, {M} architectural
[SemanticDelta]   Added: {N}
[SemanticDelta]   Removed: {N}
[SemanticDelta]   Modified: {N}
[SemanticDelta]   Breaking changes detected: {N}
```

---

### Phase 5: Build Symbol Timelines (70-75%)

**Method**: `_build_complete_timelines()`
**File**: `temporal_scip_service.py:2872-2899`

**Purpose**: Build complete evolution history for each symbol.

**Output**: `Dict[str, SymbolTimeline]` containing:
- First/last seen commits
- All changes over time
- Stability score (0.0 = volatile, 1.0 = stable)
- Evolution narrative

**Dependencies**: `SymbolTimelineService`

---

### Phase 6: Track Dependency Evolution (75-85%)

**Method**: `_track_dependency_evolution()`
**File**: `temporal_scip_service.py:2002-2237`

**Purpose**: Build and track the dependency graph across all commits.

**Key Logic**:
1. **Single-commit path** (`temporal_scip_service.py:2034-2095`): Build snapshot graph
2. **Multi-commit path** (`temporal_scip_service.py:2100-2237`): Build incrementally from deltas

**Graph Building** (`temporal_scip_service.py:2055-2078`):
```python
# For each symbol
current_graph._graph.add_symbol(
    symbol_id=sym_id,
    name=snap.name,
    kind=snap.kind,
    file_path=snap.file_path,
    ...
)
# For each dependency
current_graph._graph.add_dependency(
    source_symbol=edge.source_symbol,
    target_symbol=edge.target_symbol,
    dependency_type=edge.dependency_type,
    ...
)
```

**Dependencies**:
- `DependencyTracker` (extraction from SCIP)
- `CommitGraphManager` (optional persistence)
- `IncrementalDependencyGraph` / `RustworkxDependencyGraph`

**Debug Log Pattern**:
```
[TemporalSCIP] _track_dependency_evolution: Processing {N} commits
[TemporalSCIP] Stored graph: {nodes} nodes, {edges} edges
```

---

### Phase 7: Detect Breaking Changes (85-90%)

**Method**: `_detect_all_breaking_changes()`
**File**: `temporal_scip_service.py:756-781`

**Purpose**: Identify changes that may break dependent code.

**Detection Types** (`breaking_change_detector.py:37-46`):
```python
CHANGE_RISK_WEIGHTS = {
    ChangeType.DELETED: 1.0,           # Highest risk
    ChangeType.SIGNATURE_CHANGED: 0.8,
    ChangeType.RENAMED: 0.6,
    ChangeType.MOVED: 0.5,
    ChangeType.VISIBILITY_CHANGED: 0.4,
    ChangeType.DEPRECATED: 0.2,
    ChangeType.MODIFIED: 0.1,
    ChangeType.CREATED: 0.0
}
```

**Risk Calculation** (`breaking_change_detector.py:123-155`):
- Base risk from change type
- Adjusted by dependent count (>20 = +0.3, >10 = +0.2, >5 = +0.1)
- Boosted if symbol is a hotspot (+0.15)

**Dependencies**: `BreakingChangeDetector`, dependency graph from Phase 6

---

### Phase 8: Generate Deep Insights (90-98%)

**Method**: `_generate_deep_insights()`
**File**: `temporal_scip_service.py:796-832`

**Purpose**: Generate LLM-enhanced analysis of evolution patterns.

**Insight Categories**:
- Architecture insights
- Pattern insights
- Risk insights
- Evolution insights

**Dependencies**: `InsightAccumulator` → `LLMService`

---

### Phase 9: Cleanup (98-100%)

**Method**: `_cleanup_worktrees()`
**File**: `temporal_scip_service.py:993-1033`

**Purpose**: Remove temporary git worktrees and free resources.

**Dependencies**: `WorktreeGarbageCollector`

---

## Service Dependency Graph

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         TemporalSCIPService                                  │
│                    (Main Orchestrator - Phases 1-9)                         │
└───────────────────────────────┬─────────────────────────────────────────────┘
                                │
         ┌──────────────────────┼──────────────────────┐
         │                      │                      │
         ▼                      ▼                      ▼
┌─────────────────┐  ┌─────────────────────┐  ┌─────────────────────┐
│   GitService    │  │   WorktreeIndexer   │  │    SCIPStore        │
│  (Commit data)  │  │  (Parallel index)   │  │   (Caching)         │
└────────┬────────┘  └─────────┬───────────┘  └─────────────────────┘
         │                     │
         │           ┌─────────┴───────────┐
         │           ▼                     ▼
         │  ┌─────────────────┐  ┌─────────────────────┐
         │  │ WorktreeManager │  │  IncrementalIndexer │
         │  │ (Git worktrees) │  │  (Changed files)    │
         │  └─────────────────┘  └─────────────────────┘
         │
         ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                        Symbol & Dependency Processing                        │
├──────────────────┬──────────────────────┬──────────────────────────────────┤
│SymbolTimeline    │ DependencyTracker    │ BreakingChangeDetector           │
│Service           │ → NetworkX Graph     │ → Risk Assessment                │
│(Evolution)       │ (Build & Query)      │ (Alert Generation)               │
└──────────────────┴──────────────────────┴──────────────────────────────────┘
                                │
                                ▼
                   ┌─────────────────────┐
                   │ InsightAccumulator  │
                   │   → LLMService      │
                   │ (Pattern Analysis)  │
                   └─────────────────────┘
```

---

## Key Configuration Constants

### TemporalSCIPService (`temporal_scip_service.py:148-152`)
```python
MAX_PARALLEL_INDEXERS = 4      # Concurrent SCIP indexers (= max worktrees)
INDEX_TIMEOUT_SECONDS = 1800   # 30 minutes per full index
MAX_COMMITS_DEFAULT = 100      # Analyze this many commits by default
BATCH_SIZE = 10                # Process commits in batches
USE_WORKTREES = True           # Enable worktree-based parallel indexing
```

### WorktreeIndexer (`worktree_indexer.py:84-91`)
```python
DEFAULT_MAX_WORKERS = 4
DEFAULT_TIMEOUT_SECONDS = 1800
BATCH_SIZE = 10
MAX_FILES_FOR_INCREMENTAL = 100  # Fall back to full if >100 files changed
MIN_REUSE_RATIO = 0.5            # Use incremental if >50% documents reused
```

### Architectural Categories (`dependency_tracker.py:148`)
```python
ARCHITECTURAL_CATEGORIES = frozenset({'module', 'class', 'function', 'method'})
```

---

## Debugging Entry Points

### Indexing Issues

| Symptom | Investigation Location | Key Log Pattern |
|---------|----------------------|-----------------|
| No indices created | `worktree_indexer.py:371-400` | `[WorktreeIndexer] ✗ Failed` |
| Incorrect symbol count | `temporal_scip_service.py:1383-1605` | `[TemporalSCIP] Symbol extraction` |
| Missing dependencies | `temporal_scip_service.py:1808-1999` | `[DepExtract]` |
| Cache not working | `temporal_scip_service.py:1070-1108` | `[TemporalSCIP] ✗ Cache miss` |
| Worktree creation fails | `worktree_manager.py:126-176` | `[WorktreeManager] Failed` |

### Symbol Resolution Issues

| Symptom | Investigation Location | Key Log Pattern |
|---------|----------------------|-----------------|
| Wrong symbol kind | `temporal_scip_service.py:1607-1648` | N/A (add logging) |
| Symbols not filtered | `temporal_scip_service.py:1517-1519` | `[TemporalSCIP] Skipped non-architectural` |
| Name resolution fails | `temporal_scip_service.py:1677-1744` | `[TemporalSCIP] Name resolver failed` |

### Dependency Graph Issues

| Symptom | Investigation Location | Key Log Pattern |
|---------|----------------------|-----------------|
| Empty graph | `temporal_scip_service.py:2002-2095` | `[TemporalSCIP] _track_dependency_evolution` |
| Missing edges | `temporal_scip_service.py:1832-1999` | `[DepExtract]` lines |
| Wrong enclosing symbol | `temporal_scip_service.py:2239-2275` | N/A (add logging) |

### Telemetry Events

The workflow emits structured telemetry via `telemetry.analysis_phase_started/completed()`:
- Phase name, number, duration
- Items processed/output
- Error type/message on failure

---

## Common Indexing Issues

### 1. SCIP Extractor Not Found

**Symptom**: No index data returned for commits

**Investigation**:
```python
# Check extractor factory at temporal_scip_service.py:378-413
# Verify PythonSCIPExtractorWithFallback can be imported
```

**Fix**: Ensure SCIP tooling is installed (`scip-python` for Python projects)

### 2. Incremental Indexing Fails to Find Parent

**Symptom**: Full reindex when incremental expected

**Investigation**:
```python
# Check worktree_indexer.py:294-345
# Verify store is passed to extractor at temporal_scip_service.py:396-402
```

**Log Pattern**:
```
[ExtractorFactory] ⚠ No store - extractor won't find cached parents!
```

### 3. Symbol Kind Misclassification

**Symptom**: Parameters counted as functions, or methods as classes

**Investigation**:
```python
# Check _determine_kind_from_scip_id at temporal_scip_service.py:1607-1648
# SCIP ID patterns:
#   Parameter: ().(name)
#   Method: #name().
#   Class: ends with #
#   Function: () without #
```

### 4. Worktree Cleanup Failure

**Symptom**: Disk space fills up with stale worktrees

**Investigation**:
```python
# Check worktree_gc.py
# Manual cleanup: git worktree prune
```

**Location**: Temp directory with pattern `historepo_worktrees_{repo_hash}`

### 5. Graph Shows Zero Dependencies

**Symptom**: Dependency evolution returns empty graph

**Investigation**:
```python
# Check _extract_dependencies_from_index at temporal_scip_service.py:1808-1999
# Verify SCIP index has occurrences with symbol_roles != DEFINITION
```

**Debug Commands**:
```python
# In debugger, check:
len(index.get("documents", []))  # Should be > 0
for doc in index["documents"][:1]:
    print(len(doc.get("occurrences", [])))  # Should be > 0
```

---

## Quick Reference: File → Responsibility

| File | Primary Responsibility |
|------|----------------------|
| `temporal_scip_service.py` | Main orchestrator, all 8 phases |
| `worktree_indexer.py` | Parallel commit indexing |
| `worktree_manager.py` | Git worktree lifecycle |
| `dependency_tracker.py` | Graph building from SCIP |
| `breaking_change_detector.py` | Risk assessment |
| `symbol_timeline.py` | Evolution history |
| `scip_store.py` | Persistent caching |
| `temporal_schemas.py` | Data structures |

---

## Next Steps for Bug Investigation

1. **Enable verbose logging**: Most debug logging is controlled by `print(..., file=sys.stderr)`
2. **Check telemetry**: Look at phase timing to identify slow/failing phases
3. **Inspect cache**: Look in `~/.historepo/scip_indices/{repo_id}/commits/` for stored indices
4. **Manual SCIP test**: Run `scip-python index` directly on a file to verify tooling
5. **Add breakpoints**: Key locations listed in "Debugging Entry Points" table above

---

*Document generated from codebase analysis. Last updated: January 2026*
