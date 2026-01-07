# Portcullis MCP Tools Overview

This document provides a comprehensive overview of all MCP (Model Context Protocol) tools available in the Portcullis/Historepo system. Tools are grouped by functional category.

---

## Table of Contents

1. [Core Git History Tools](#1-core-git-history-tools)
2. [SCIP Code Intelligence Tools](#2-scip-code-intelligence-tools)
3. [Installer Tools](#3-installer-tools)
4. [Temporal Analysis Tools](#4-temporal-analysis-tools)
5. [Semantic Analysis Tools](#5-semantic-analysis-tools)
6. [Sentinel (History Guardian) Tools](#6-sentinel-history-guardian-tools)
7. [Agentic (High-Level Composite) Tools](#7-agentic-high-level-composite-tools)

---

## 1. Core Git History Tools

**Source:** `historepo_ai/src/server/mcp_server.py` (Lines 275-393)

These tools provide direct access to git history and file evolution analysis.

### `historepo_status`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Check the operational status of Historepo services and configuration |
| **How it works** | Queries internal service states and configuration to report what's available |
| **Inputs** | `repo_path` (optional, defaults to `.`) |
| **Returns** | Service availability status, configuration state, and diagnostic info |

### `get_file_history`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get the commit history and evolution story of a specific file |
| **How it works** | Uses GitPython to traverse commit history, extracting commits that touched the file. Aggregates commit metadata (author, date, message) into a chronological narrative |
| **Inputs** | `file_path` (required), `repo_path` (optional) |
| **Returns** | List of commits with metadata showing how the file evolved |

### `get_commit_intent`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Analyze a specific commit and explain the business intent behind it |
| **How it works** | Retrieves commit diff and metadata, then uses LLM analysis (when available) or heuristics to infer the purpose/intent of the change |
| **Inputs** | `commit_hash` (required), `repo_path` (optional) |
| **Returns** | Explanation of what the commit was trying to achieve and why |

### `get_recent_changes`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get a narrative summary of recent commits in the repository |
| **How it works** | Fetches the last N commits from git log, aggregates them, and produces a human-readable summary of recent activity |
| **Inputs** | `repo_path` (optional), `limit` (default: 10) |
| **Returns** | Narrative description of recent repository activity |

### `get_impact_analysis`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Analyze temporal coupling to identify files that frequently change together |
| **How it works** | Examines commit history to find files modified in the same commits as the target file. Calculates coupling percentage based on co-change frequency |
| **Inputs** | `file_path` (required), `repo_path` (optional), `threshold` (default: 50%) |
| **Returns** | List of coupled files with coupling strength percentages |

### `get_living_legend`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Generate an AI-powered narrative story of how a file evolved over time |
| **How it works** | Collects file history data, then uses an LLM (via Groq API) to generate a prose narrative explaining the file's evolution, key contributors, and purpose |
| **Inputs** | `file_path` (required), `repo_path` (optional) |
| **Returns** | Human-readable story about the file's history and evolution |

### `get_file_summary`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get a quick one-line summary of a file's history |
| **How it works** | Extracts key metrics (commit count, age, primary contributors) and compresses into a single-line description |
| **Inputs** | `file_path` (required), `repo_path` (optional) |
| **Returns** | Brief summary string |

### `get_coupling_stats`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get statistics about file coupling across the entire repository |
| **How it works** | Analyzes commit history to build a co-change matrix, then computes coupling metrics across all files |
| **Inputs** | `repo_path` (optional) |
| **Returns** | Repository-wide coupling statistics |

### `search_commits_by_author`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Search for commits by a specific author name |
| **How it works** | Filters git log by author name (partial match supported) |
| **Inputs** | `author_name` (required), `repo_path` (optional), `limit` (default: 20) |
| **Returns** | List of commits by the specified author |

### `get_file_blame`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get blame/annotation information showing who last modified each line |
| **How it works** | Runs `git blame` on the file and parses output to show line-by-line authorship |
| **Inputs** | `file_path` (required), `repo_path` (optional) |
| **Returns** | Per-line attribution (author, commit, date) |

---

## 2. SCIP Code Intelligence Tools

**Source:** `historepo_ai/src/server/scip_tools.py`

SCIP (Source Code Intelligence Protocol) tools provide semantic code understanding through language-specific indexers.

### `find_symbol_definition`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Find the definition of a symbol as it existed at a specific commit |
| **How it works** | Uses SCIP indices to locate symbol definitions. Checks out the specified commit in a worktree, queries the SCIP index for that version, and returns definition location with metadata |
| **Inputs** | `symbol_name` (required), `commit_hash` (optional, defaults to HEAD), `repo_path` (optional) |
| **Returns** | Symbol definition location (file, line), kind (class/function/etc), documentation |
| **Use cases** | "Show me User.validate() as it was in v2.0", "What did this function look like before the refactor?" |

### `find_symbol_usages`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Find all usages/references of a symbol at a specific point in history |
| **How it works** | Queries SCIP index for all occurrences (references and definitions) of the symbol, grouped by file |
| **Inputs** | `symbol_name` (required), `commit_hash` (optional), `repo_path` (optional) |
| **Returns** | List of usage locations with file paths, line numbers, and whether each is a definition or reference |
| **Use cases** | "Where was this function called before the migration?" |

### `index_repository`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Generate SCIP indices for the repository to enable code intelligence |
| **How it works** | Detects project languages, runs appropriate SCIP indexers (scip-python, scip-typescript, etc.), and stores the resulting indices. Supports Python, TypeScript, Java, Go, Rust, C# |
| **Inputs** | `languages` (optional, auto-detect if not specified), `repo_path` (optional) |
| **Returns** | Indexing results per language (files indexed, symbols found, success/failure status) |

### `get_scip_status`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Check the status of SCIP indexing for the repository |
| **How it works** | Queries the SCIP index store to report which indexers are available, which commits have been indexed, and overall statistics |
| **Inputs** | `repo_path` (optional) |
| **Returns** | Available indexers, indexed commits list, statistics |

---

## 3. Installer Tools

**Source:** `historepo_ai/src/server/installer_tools.py`

Tools to install and manage SCIP indexers for various languages.

### `setup_indexers`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Install SCIP indexers for enhanced code intelligence |
| **How it works** | Auto-detects languages in the repository or uses specified list, then runs installation commands for each indexer (e.g., `pip install scip-python`, `npm install -g @sourcegraph/scip-typescript`) |
| **Inputs** | `languages` (optional array, e.g., `['python', 'typescript']`), `repo_path` (optional) |
| **Returns** | Installation results per language with success/failure/already-installed status |

### `get_indexer_status`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Check installation status of all SCIP indexers |
| **How it works** | Checks for presence of each indexer binary and reports availability. Also shows Tree-sitter fallback status |
| **Inputs** | `repo_path` (optional) |
| **Returns** | Status report showing which indexers are installed, missing, or have prerequisites issues |

### `install_single_indexer`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Install a SCIP indexer for a specific language |
| **How it works** | Runs the appropriate installation command for the specified language |
| **Inputs** | `language` (required, e.g., 'python', 'typescript', 'go', 'rust', 'java', 'csharp', 'c', 'cpp') |
| **Returns** | Installation status with command used and success/failure message |

---

## 4. Temporal Analysis Tools

**Source:** `historepo_ai/src/server/temporal_tools.py`

Tools for understanding code evolution over time, including symbol timelines, dependency evolution, and breaking change detection.

### `analyze_repository_temporal`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Perform comprehensive temporal analysis of the repository |
| **How it works** | Traverses commit history, indexes each commit's symbols using SCIP/Tree-sitter, builds symbol timelines tracking when each symbol was created/modified/deleted, constructs dependency graphs, and detects breaking changes. Results are cached for incremental updates |
| **Inputs** | `max_commits` (default: 100), `languages` (optional), `incremental` (default: true), `repo_path` (optional) |
| **Returns** | Analysis statistics: commits analyzed, symbols tracked, dependencies found, breaking changes detected, analysis time |

### `get_symbol_evolution`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get the complete evolution history of a symbol (function, class, variable) |
| **How it works** | Queries the symbol timeline database built by `analyze_repository_temporal`. Returns chronological list of all modifications with commit details, signature changes over time, and a stability score |
| **Inputs** | `symbol_name` (required), `include_usages` (default: true), `repo_path` (optional) |
| **Returns** | First seen date, last modified date, total modifications, stability score (0-1), change history with diffs, evolution narrative |

### `find_symbol_renames`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Find all renames of a symbol over time |
| **How it works** | Analyzes symbol timeline to detect name changes by tracking symbol identity across commits |
| **Inputs** | `symbol_name` (required), `repo_path` (optional) |
| **Returns** | List of rename events with old name, new name, commit hash, and date |

### `get_unstable_symbols`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Find symbols with low stability scores (frequently modified) |
| **How it works** | Queries symbol timelines and filters by stability score. Stability is calculated as inverse of change frequency normalized by time |
| **Inputs** | `threshold` (default: 0.5, range 0.0-1.0), `repo_path` (optional) |
| **Returns** | Table of unstable symbols with stability score, change count, first seen, last modified |

### `predict_change_impact`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Predict the impact of changing a symbol using dependency analysis |
| **How it works** | Uses the dependency graph to find all direct dependents (code that uses this symbol) and transitive dependents (cascading effects up to N levels deep). Calculates risk based on blast radius. Can incorporate additional references from IDE search |
| **Inputs** | `symbol_name` (required), `file_path` (optional), `include_transitive` (default: true), `additional_references` (optional array from IDE search), `repo_path` (optional) |
| **Returns** | Direct/transitive dependent counts, affected files list, risk level (low/medium/high/critical) |

### `get_breaking_changes_since`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get all potentially breaking changes since a specific commit or tag |
| **How it works** | Compares symbol definitions between the specified commit and HEAD, detecting deleted public APIs, changed function signatures, renamed symbols, and visibility changes |
| **Inputs** | `since_commit` (required, e.g., 'v2.0', 'abc123'), `repo_path` (optional) |
| **Returns** | Breaking changes grouped by risk level (critical/high/medium/low), with symbol, change type, explanation, affected files, and suggested actions |

### `get_dependency_metrics`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get current dependency metrics for the repository |
| **How it works** | Analyzes the dependency graph to compute in-degree (dependents), out-degree (dependencies), hotspots, and circular dependencies |
| **Inputs** | `repo_path` (optional) |
| **Returns** | Total dependencies, total symbols, average coupling, most depended-on symbols, most dependent symbols, circular dependencies count |

### `get_temporal_context`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get the complete temporal context for understanding the codebase |
| **How it works** | Aggregates all temporal analysis data into a single holistic view |
| **Inputs** | `repo_path` (optional) |
| **Returns** | Repository age, commit count, symbol timelines summary, dependency structure, high-risk symbols, architectural insights, recent breaking changes |

### `cleanup_worktrees`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Clean up stale worktree directories from previous analyses |
| **How it works** | Scans temp directories for orphaned git worktrees created during analysis, removes those older than the threshold |
| **Inputs** | `max_age_hours` (default: 2), `dry_run` (default: false), `repo_path` (optional) |
| **Returns** | Cleanup statistics: found, removed, failed, bytes freed |

---

## 5. Semantic Analysis Tools

**Source:** `historepo_ai/src/server/semantic_tools.py`

Human-friendly tools for querying code intelligence features.

### `analyze_symbol_impact`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Analyze the impact of modifying a symbol (class, function, method) |
| **How it works** | Resolves human-friendly symbol names to SCIP IDs, then queries the SCIP index for all dependents. Categorizes usage types (imports, calls, instantiations, type references) and calculates risk score |
| **Inputs** | `name` (required), `kind` (optional: class/function/method/variable/module), `file_path` (optional), `repo_path` (optional) |
| **Returns** | Risk level, risk score, direct dependents count, usage breakdown by type, affected files, recommendations |
| **Use cases** | "What would break if I change this class?", "Is it safe to refactor this?" |

### `find_symbol`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Find a symbol by name and get its details |
| **How it works** | Searches SCIP index using fuzzy matching on symbol names, returns best match with metadata |
| **Inputs** | `name` (required), `kind` (optional), `file_path` (optional), `repo_path` (optional) |
| **Returns** | Symbol kind, file location, line number, dependent count, resolution confidence, alternative matches |

### `get_dependents`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get all code locations that depend on a symbol |
| **How it works** | Queries SCIP index for all references to the symbol, categorizes each by interaction type |
| **Inputs** | `name` (required), `kind` (optional), `file_path` (optional), `repo_path` (optional) |
| **Returns** | Usage list grouped by file, with line numbers, interaction type (imported, called, instantiated), and code snippets |

### `search_symbols`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Search for symbols matching a query string |
| **How it works** | Performs partial name matching across the SCIP index |
| **Inputs** | `query` (required), `kind` (optional filter), `limit` (default: 20), `repo_path` (optional) |
| **Returns** | Table of matching symbols with name, kind, file, and line number |

---

## 6. Sentinel (History Guardian) Tools

**Source:** `historepo_ai/src/server/sentinel_tools.py`

AI suggestion guardrail tools that check proposed changes against historical patterns to prevent reintroducing bugs.

### `analyze_patch_risk`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Analyze a proposed code change for historical risk patterns |
| **How it works** | 1) Checks if this exact change was reverted before (zombie detection via structural hashing), 2) Checks if modified code has high oscillation (volatility), 3) Matches against similar past reverts (pattern matching), 4) Uses LLM to generate contextual insight |
| **Inputs** | `file_path` (required), `diff_content` (required), `symbol_name` (optional), `commit_message` (optional), `repo_path` (optional) |
| **Returns** | Risk level (CRITICAL/HIGH/MEDIUM/LOW/NONE), historical reverts list, zombie detection result, oscillation index, LLM insight, recommendations, dependency context |
| **Primary use** | Call BEFORE applying any AI-suggested code change |

### `get_symbol_risk_profile`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get the complete risk profile for a specific symbol |
| **How it works** | Aggregates multiple risk signals: oscillation index (change frequency), revert history, stability score from temporal analysis, and dependent count |
| **Inputs** | `symbol_name` (required), `file_path` (optional), `repo_path` (optional) |
| **Returns** | Oscillation index, stability score, revert count with details, modification count, list of dependents |

### `check_zombie_pattern`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Check if a proposed change reintroduces previously reverted code |
| **How it works** | Computes structural hash of the proposed code, compares against hashes of code removed in past reverts. Uses similarity threshold (60%) to catch near-matches |
| **Inputs** | `file_path` (required), `diff_content` OR `new_code` (one required) |
| **Returns** | is_zombie flag, risk level, matching patterns with similarity scores, detection method, original revert info |

### `get_revert_history`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get the complete revert history for a file or symbol |
| **How it works** | Scans git history for revert commits that affected the specified file/symbol, extracts metadata including reason and affected symbols |
| **Inputs** | `file_path` (required), `symbol_name` (optional), `limit` (default: 20), `repo_path` (optional) |
| **Returns** | List of revert events with: revert commit, original commit, date, author, reason, affected files/symbols, revert type (revert or revert-of-revert) |

### `get_chestertons_fences`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Identify potential "Chesterton's Fences" in the codebase - code that exists for non-obvious historical reasons |
| **How it works** | Analyzes code patterns looking for: 1) Code added after bug fixes or reverts, 2) Comments mentioning bugs/issues, 3) Unusually defensive patterns, 4) Code touched during incident response. Cross-references with git blame and commit messages |
| **Inputs** | `file_path` (required), `repo_path` (optional) |
| **Returns** | List of potential fences with: line number, code snippet, detection reasons, added-in commit, author, risk level, insight, recommendation |
| **Use before** | Removing or simplifying "redundant" code |

### `validate_refactor_safety`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Validate if a refactoring operation is safe based on historical patterns |
| **How it works** | Checks: 1) Has similar refactoring been attempted and reverted?, 2) Are affected symbols stable or volatile?, 3) What's the blast radius?, 4) Are any Chesterton's Fences being removed? |
| **Inputs** | `file_path` (required), `refactor_type` (required: rename/move/extract/inline/simplify/other), `affected_symbols` (optional array), `diff_content` (optional), `repo_path` (optional) |
| **Returns** | is_safe flag, risk level, blockers list, warnings list, affected Chesterton's Fences, similar failed refactors from history, recommendations |

---

## 7. Agentic (High-Level Composite) Tools

**Source:** `historepo_ai/src/server/agentic_tools.py`

High-level tools designed for AI agent workflows, combining multiple lower-level tools into single operations.

### `historepo_quick_safety_check`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | One-click safety analysis before making any code changes |
| **How it works** | Orchestrates multiple checks in a single call: symbol evolution history, Chesterton's Fences detection, zombie pattern risk, refactoring safety validation, and change impact prediction |
| **Inputs** | `file_path` (required), `symbol_name` (optional), `proposed_change` (optional description), `diff_content` (optional), `repo_path` (optional) |
| **Returns** | Combined risk assessment with warnings from all subsystems, overall risk level, and actionable recommendations |
| **When to use** | BEFORE suggesting any code modifications |

### `historepo_architecture_audit`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Comprehensive architecture audit in one click |
| **How it works** | Aggregates: dependency metrics and coupling analysis, unstable/volatile symbols, recent breaking changes, circular dependencies, and hotspots requiring attention |
| **Inputs** | `since_commit` (default: HEAD~50), `focus_directory` (optional), `repo_path` (optional) |
| **Returns** | Full architectural health report with metrics tables, hotspot identification, and risk highlights |
| **When to use** | Architectural reviews, before major refactoring |

### `historepo_file_deep_dive`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Complete historical analysis of a single file |
| **How it works** | Combines: Living Legend narrative, commit timeline, symbol evolution, Chesterton's Fences, revert history, and overall risk verdict |
| **Inputs** | `file_path` (required), `repo_path` (optional) |
| **Returns** | Comprehensive file report with narrative story, evolution data, safety flags, and classification (Sacred Code / Load-Bearing Legacy / Defensive Code / Safely Removable) |

### `historepo_why_does_this_exist`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Answer the Chesterton's Fence question: "Why does this code exist?" |
| **How it works** | Investigates: 1) When code was added and by whom, 2) What bug/incident prompted it, 3) Related commits and discussions, 4) Whether it's been touched after bug fixes, 5) If removal was attempted and reverted before. Uses LLM to synthesize narrative |
| **Inputs** | `file_path` (required), `symbol_name` (optional), `line_range` (optional, e.g., '45-60'), `repo_path` (optional) |
| **Returns** | Living legend, detected fences with insights, symbol evolution, risk assessment, classification guide |
| **When to use** | ALWAYS before deleting "dead" or "unused" code |

### `historepo_search_then_impact`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Two-phase impact analysis with IDE-native search integration |
| **How it works** | **Phase 1** (`search_phase_only=true`): Generates regex patterns for the agent to search using IDE tools. **Phase 2** (with `additional_references`): Combines SCIP static analysis with IDE search results for comprehensive blast radius that catches dynamic references |
| **Inputs** | `symbol_name` (required), `file_path` (optional), `search_phase_only` (default: false), `additional_references` (array of {file, line, context}), `include_transitive` (default: true), `repo_path` (optional) |
| **Returns** | Phase 1: Search patterns with workflow instructions. Phase 2: Combined analysis showing SCIP results, IDE results, files found only by IDE (missed by static analysis), combined blast radius, and risk assessment |
| **Why two phases** | Static analysis misses dynamic imports, string-based references, config files, etc. |

### `historepo_start_full_analysis`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Start a full repository analysis as a background job |
| **How it works** | Creates an async job that: indexes all commits, builds complete dependency graph, calculates all metrics, and generates insights. Uses incremental analysis by default (only new commits since last run) |
| **Inputs** | `max_commits` (default: 100), `languages` (optional array), `force_full` (default: false, set true to re-analyze from scratch), `repo_path` (optional) |
| **Returns** | Job ID for polling |

### `historepo_check_job_status`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Check the status of an async analysis job |
| **How it works** | Queries the job manager for current state and progress |
| **Inputs** | `job_id` (required) |
| **Returns** | State (pending/running/completed/failed), progress (0.0-1.0), elapsed time, result (if completed), error (if failed) |
| **Usage** | Poll every 5 seconds until state is completed or failed |

### `historepo_get_edit_context`
| Attribute | Description |
|-----------|-------------|
| **Purpose** | Get temporal context for the current edit session |
| **How it works** | For each file being edited, checks for Chesterton's Fences, high-churn areas, and recent breaking changes. Provides contextual warnings and recommended safety checks |
| **Inputs** | `file_paths` (required array), `repo_path` (optional) |
| **Returns** | Safety alerts for each file, recommended pre-flight checks |
| **When to use** | At the START of any code editing session |

---

## Tool Registration Architecture

### Pattern
Each tool module exports two functions:
1. `get_[category]_tools() -> List[Tool]` - Returns tool definitions
2. `handle_[category]_tool()` - Async handler for tool execution

### Registration Flow
```
mcp_server.py:list_tools()
├── Core tools (inline)
├── get_scip_tools()
├── get_installer_tools()
├── get_temporal_tools()
├── get_semantic_tools()
├── get_sentinel_tools()
└── get_agentic_tools()
```

### Routing
```
mcp_server.py:call_tool()
├── SCIP tools → handle_scip_tool()
├── Installer tools → handle_installer_tool()
├── Temporal tools → handle_temporal_tool()
├── Semantic tools → handle_semantic_tool()
├── Sentinel tools → handle_sentinel_tool()
├── Agentic tools → handle_agentic_tool()
└── Core tools → inline handlers
```

---

## Summary Statistics

| Category | Tool Count | Primary Use Case |
|----------|------------|------------------|
| Core Git History | 10 | Basic git history queries |
| SCIP Intelligence | 4 | Code navigation and indexing |
| Installer | 3 | Setup and configuration |
| Temporal Analysis | 9 | Code evolution understanding |
| Semantic Analysis | 4 | Human-friendly code queries |
| Sentinel (Guardian) | 6 | Risk detection and safety |
| Agentic (Composite) | 8 | One-click AI workflows |
| **Total** | **44** | |

---

## Quick Reference: Which Tool to Use

| Scenario | Recommended Tool |
|----------|------------------|
| Before modifying any code | `historepo_quick_safety_check` |
| Before deleting "unused" code | `historepo_why_does_this_exist` |
| Understanding a file's history | `historepo_file_deep_dive` |
| Checking refactor safety | `validate_refactor_safety` |
| Finding who uses a function | `get_dependents` or `predict_change_impact` |
| Comprehensive impact analysis | `historepo_search_then_impact` (two-phase) |
| Architectural review | `historepo_architecture_audit` |
| Initial repository setup | `setup_indexers` → `historepo_start_full_analysis` |
| Checking for breaking changes | `get_breaking_changes_since` |
| Finding volatile code | `get_unstable_symbols` |

---

## Consolidation Opportunities

Several tools have overlapping functionality that could potentially be consolidated to reduce complexity and improve maintainability.

### 1. Impact Analysis Tools (High Priority)

**Overlapping tools:**
- `predict_change_impact` (temporal_tools.py)
- `analyze_symbol_impact` (semantic_tools.py)
- `historepo_search_then_impact` (agentic_tools.py)

**Current overlap:**
All three tools answer "what breaks if I change this symbol?" but use different approaches:
- `predict_change_impact`: Uses dependency graph, supports IDE references, calculates blast radius
- `analyze_symbol_impact`: Uses SCIP index directly, categorizes usage types (imports, calls, instantiations)
- `historepo_search_then_impact`: Two-phase approach combining SCIP + IDE search

**Consolidation recommendation:**
Merge into a single `analyze_impact` tool with optional parameters:
- `mode`: "quick" (SCIP only), "comprehensive" (SCIP + transitive), "exhaustive" (two-phase with IDE)
- `categorize_usages`: boolean to include usage type breakdown
- Keep `historepo_search_then_impact` as a thin wrapper for the two-phase workflow

### 2. Dependent Discovery Tools (Medium Priority)

**Overlapping tools:**
- `get_dependents` (semantic_tools.py)
- `find_symbol_usages` (scip_tools.py)
- Dependent lookup in `predict_change_impact`

**Current overlap:**
All find "who uses this symbol" but at different abstraction levels:
- `find_symbol_usages`: Raw SCIP occurrences with file/line
- `get_dependents`: Categorized by interaction type with snippets
- `predict_change_impact`: Integrated with risk assessment

**Consolidation recommendation:**
Keep `get_dependents` as the primary tool, deprecate `find_symbol_usages` or make it internal-only. The raw SCIP query rarely provides value over the categorized version.

### 3. Symbol History/Profile Tools (Medium Priority)

**Overlapping tools:**
- `get_symbol_evolution` (temporal_tools.py)
- `get_symbol_risk_profile` (sentinel_tools.py)

**Current overlap:**
Both provide historical information about a symbol:
- `get_symbol_evolution`: Timeline, modifications, stability score, evolution narrative
- `get_symbol_risk_profile`: Oscillation index, revert history, risk level, dependents

**Consolidation recommendation:**
Merge into `get_symbol_profile` with sections:
- `evolution`: timeline and modification history
- `risk`: oscillation, reverts, risk level
- `dependencies`: dependents list
Use `include` parameter to select which sections to return (default: all).

### 4. File Analysis Tools (Low Priority)

**Overlapping tools:**
- `get_file_history` (mcp_server.py)
- `get_living_legend` (mcp_server.py)
- `historepo_file_deep_dive` (agentic_tools.py)

**Current overlap:**
- `get_file_history`: Raw commit history
- `get_living_legend`: AI-generated narrative
- `historepo_file_deep_dive`: Combines both + fences + reverts + verdict

**Consolidation recommendation:**
Keep all three - they serve different use cases:
- `get_file_history`: Programmatic access to raw data
- `get_living_legend`: Quick narrative for context
- `historepo_file_deep_dive`: Comprehensive analysis

However, `historepo_file_deep_dive` should internally call the other two rather than reimplementing.

### 5. Safety Check Tools (Low Priority)

**Overlapping tools:**
- `historepo_quick_safety_check` (agentic_tools.py)
- `validate_refactor_safety` (sentinel_tools.py)
- `analyze_patch_risk` (sentinel_tools.py)

**Current overlap:**
All assess safety of code changes:
- `analyze_patch_risk`: Diff-based risk analysis with zombie detection
- `validate_refactor_safety`: Refactor-type-aware validation
- `historepo_quick_safety_check`: Orchestrates multiple checks

**Consolidation recommendation:**
Keep the current structure - the agentic tool properly composes the lower-level tools. Ensure `historepo_quick_safety_check` delegates to sentinel tools rather than reimplementing logic.

### 6. Status/Indexing Tools (Low Priority)

**Overlapping tools:**
- `historepo_status` (mcp_server.py)
- `get_scip_status` (scip_tools.py)
- `get_indexer_status` (installer_tools.py)

**Current overlap:**
All report system status but for different subsystems.

**Consolidation recommendation:**
Create unified `get_system_status` that returns structured output with sections for each subsystem. Keep individual status tools for targeted diagnostics.

---

## Consolidation Priority Matrix

| Consolidation | Complexity | Impact | Priority |
|--------------|------------|--------|----------|
| Impact Analysis Tools | High | High - reduces confusion | **P1** |
| Dependent Discovery | Medium | Medium - cleaner API | **P2** |
| Symbol History/Profile | Medium | Medium - better UX | **P2** |
| File Analysis | Low | Low - already composable | P3 |
| Safety Check Tools | Low | Low - proper composition | P3 |
| Status Tools | Low | Low - nice-to-have | P4 |

### Recommended Next Steps

1. **Phase 1**: Consolidate impact analysis tools into unified interface
2. **Phase 2**: Merge symbol evolution + risk profile
3. **Phase 3**: Deprecate `find_symbol_usages` in favor of `get_dependents`
4. **Phase 4**: Add unified status endpoint (optional)
