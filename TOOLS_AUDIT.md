# Historepo Tools Audit & Specification

**Date:** 2026-01-03
**Repository:** historepo_ai
**Total Tools:** 44 MCP tools across 6 categories

---

## Executive Summary

Historepo provides a comprehensive MCP server with 44 tools organized into 6 functional categories. The architecture follows a modular design with clear separation of concerns, but there are opportunities to reduce overlap and improve the logical organization of tools for better agent UX.

### Key Findings

1. **Tool Distribution:**
   - Agentic (Composite): 8 tools
   - Temporal Analysis: 9 tools
   - Sentinel (Safety): 6 tools
   - SCIP Indexing: 4 tools
   - Semantic Query: 4 tools
   - Installer: 3 tools
   - Original/Legacy: 10 tools

2. **Overlap Areas:**
   - Impact analysis (3 different tools: `analyze_symbol_impact`, `predict_change_impact`, `historepo_search_then_impact`)
   - Risk assessment (4 different approaches)
   - Status checking (4 different tools)

3. **Tool Quality:**
   - ✅ Well-documented with clear descriptions
   - ✅ Consistent input schemas
   - ⚠️ Some functional overlap between categories
   - ⚠️ Complexity hierarchy not always clear to agents

---

## Tool Categories & Architecture

```
MCP Server (mcp_server.py)
│
├─ SCIP Tools (scip_tools.py) ─────────────┐
│  └─ SCIP Service                         │
│                                           │
├─ Installer Tools (installer_tools.py)    │
│  └─ IndexerInstaller                     │
│                                           │
├─ Temporal Tools (temporal_tools.py) ─────┤ Dependencies
│  └─ TemporalSCIPService                  │
│                                           │
├─ Semantic Tools (semantic_tools.py)      │
│  └─ SemanticQueryService                 │
│                                           │
├─ Sentinel Tools (sentinel_tools.py) ─────┘
│  └─ HistoricalSentinelService
│
└─ Agentic Tools (agentic_tools.py)
   └─ Orchestrates all above services
```

---

## Detailed Tool Specifications

### Category 1: SCIP Tools (4 tools)
**Purpose:** Low-level SCIP indexing and symbol resolution
**File:** `historepo_ai/src/server/scip_tools.py`

#### 1.1 `find_symbol_definition`
```yaml
Purpose: Find symbol definition at specific commit
Input:
  symbol_name: string (required)
  commit_hash: string (optional, defaults to HEAD)
  repo_path: string (optional)
Output: Symbol definition with file, line, kind, docs
Use Cases:
  - "Show me User.validate() as it was in v2.0"
  - Historical code archaeology
Calling Pattern: Direct SCIP index query
```

#### 1.2 `find_symbol_usages`
```yaml
Purpose: Find all usages of a symbol at specific commit
Input:
  symbol_name: string (required)
  commit_hash: string (optional)
  repo_path: string (optional)
Output: List of usages grouped by file
Use Cases:
  - "Where was this function called before migration?"
  - Understanding historical dependencies
Calling Pattern: SCIP occurrence lookup
```

#### 1.3 `index_repository`
```yaml
Purpose: Generate SCIP indices for repository
Input:
  languages: array[string] (optional, auto-detect)
  repo_path: string (optional)
Output: Indexing results per language
Use Cases:
  - Initial setup
  - Re-indexing after major changes
Calling Pattern: Spawns scip-python/scip-typescript/etc
Side Effects: Creates .scip index files
```

#### 1.4 `get_scip_status`
```yaml
Purpose: Check SCIP indexing status
Input:
  repo_path: string (optional)
Output: Available indexers, indexed commits, stats
Use Cases:
  - Diagnostics
  - Verify index availability before queries
Calling Pattern: Storage layer query
```

---

### Category 2: Installer Tools (3 tools)
**Purpose:** Manage SCIP indexer installation
**File:** `historepo_ai/src/server/installer_tools.py`

#### 2.1 `setup_indexers`
```yaml
Purpose: Install SCIP indexers for code intelligence
Input:
  languages: array[string] (optional)
  repo_path: string (optional)
Output: Installation status per language
Use Cases:
  - Initial environment setup
  - Adding support for new language
Calling Pattern: npm install -g scip-*
Side Effects: Installs global npm packages
```

#### 2.2 `get_indexer_status`
```yaml
Purpose: Check which indexers are installed
Input: None
Output: List of available/missing indexers
Use Cases:
  - Troubleshooting missing features
  - Pre-flight checks
Calling Pattern: which scip-python, etc.
```

#### 2.3 `install_single_indexer`
```yaml
Purpose: Install indexer for specific language
Input:
  language: string (required - python|typescript|java|go|rust|csharp)
Output: Installation result
Use Cases:
  - Targeted installation
  - Fixing missing indexer
Calling Pattern: npm install -g scip-{language}
```

---

### Category 3: Temporal Tools (9 tools)
**Purpose:** Track code evolution over time
**File:** `historepo_ai/src/server/temporal_tools.py`

#### 3.1 `analyze_repository_temporal`
```yaml
Purpose: Build temporal analysis (symbol timelines, dependencies, breaking changes)
Input:
  max_commits: integer (default: 100)
  languages: array[string] (optional)
  incremental: boolean (default: true)
  repo_path: string (optional)
Output: Analysis statistics
Use Cases:
  - Initial temporal setup
  - Periodic refresh
Calling Pattern:
  1. Creates git worktrees for each commit
  2. Indexes each commit via SCIP
  3. Builds dependency graph
  4. Detects breaking changes
Side Effects:
  - Creates temporary worktrees
  - Heavy disk/CPU usage
  - Can run async via agentic_tools
```

#### 3.2 `get_symbol_evolution`
```yaml
Purpose: Get complete evolution history of a symbol
Input:
  symbol_name: string (required)
  include_usages: boolean (default: true)
  repo_path: string (optional)
Output:
  - First seen / last modified commits
  - Stability score (0.0-1.0)
  - Change history with commit details
  - LLM-generated purpose summary
Use Cases:
  - "How has User.validate() evolved?"
  - "Is this symbol stable or frequently modified?"
Calling Pattern: Query temporal graph + timeline DB
```

#### 3.3 `find_symbol_renames`
```yaml
Purpose: Track symbol renames over time
Input:
  symbol_name: string (required)
  repo_path: string (optional)
Output: List of old_name → new_name with commits
Use Cases:
  - Finding historical references
  - Understanding naming evolution
Calling Pattern: Temporal timeline tracking
```

#### 3.4 `get_unstable_symbols`
```yaml
Purpose: Find frequently-modified symbols (hotspots)
Input:
  threshold: number (0.0-1.0, default: 0.5)
  repo_path: string (optional)
Output: Symbols with stability < threshold
Use Cases:
  - Identifying refactoring targets
  - Finding volatile code
Calling Pattern: Temporal graph metrics
```

#### 3.5 `predict_change_impact`
```yaml
Purpose: Predict impact of changing a symbol
Input:
  symbol_name: string (required)
  file_path: string (optional, helps resolution)
  include_transitive: boolean (default: true)
  additional_references: array[object] (optional, from IDE search)
  repo_path: string (optional)
Output:
  - Direct dependents
  - Transitive dependents
  - Affected files
  - Risk level
  - Combined SCIP + IDE results
Use Cases:
  - Pre-refactoring safety check
  - Understanding blast radius
Calling Pattern:
  - Phase 1: SCIP dependency graph query
  - Phase 2: Merge with IDE search results
Note: Overlaps with semantic/agentic tools
```

#### 3.6 `get_breaking_changes_since`
```yaml
Purpose: Find breaking changes since commit/tag
Input:
  since_commit: string (required - commit hash or tag)
  repo_path: string (optional)
Output:
  - Deleted APIs
  - Signature changes
  - Renamed symbols
  - Visibility changes
Use Cases:
  - Version diff analysis
  - Migration planning
Calling Pattern: Temporal graph diff
```

#### 3.7 `get_dependency_metrics`
```yaml
Purpose: Get current dependency metrics
Input:
  repo_path: string (optional)
Output:
  - Total dependencies/symbols
  - Average coupling (in-degree/out-degree)
  - Most depended-on symbols
  - Circular dependencies
Use Cases:
  - Architecture health check
  - Identifying hotspots
Calling Pattern: Graph statistics computation
```

#### 3.8 `get_temporal_context`
```yaml
Purpose: Get complete temporal understanding of codebase
Input:
  repo_path: string (optional)
Output:
  - Repository age, commits analyzed
  - Symbol timeline summary
  - Dependency structure
  - High-risk symbols
  - Architectural insights
Use Cases:
  - Holistic view of code evolution
  - Context for LLM conversations
Calling Pattern: Aggregates temporal graph + timelines
```

#### 3.9 `cleanup_worktrees`
```yaml
Purpose: Clean up stale git worktree directories
Input:
  max_age_hours: integer (default: 2)
  dry_run: boolean (default: false)
  repo_path: string (optional)
Output: Cleanup statistics
Use Cases:
  - Disk space management
  - Cleaning up after crashed analysis
Calling Pattern: File system scan + removal
Side Effects: Deletes temporary directories
```

---

### Category 4: Semantic Tools (4 tools)
**Purpose:** Human-friendly semantic analysis
**File:** `historepo_ai/src/server/semantic_tools.py`

#### 4.1 `analyze_symbol_impact`
```yaml
Purpose: Analyze impact of modifying a symbol
Input:
  name: string (required - human-friendly name)
  kind: enum (optional - class|function|method|variable|module)
  file_path: string (optional)
  repo_path: string (optional)
Output:
  - Risk level (CRITICAL/HIGH/MEDIUM/LOW/NONE)
  - Risk score
  - Dependency breakdown (direct, instantiations, calls, imports, type refs)
  - Affected files
  - Recommendations
Use Cases:
  - "What would break if I change this class?"
  - "Is it safe to refactor this?"
Calling Pattern: SCIP index → SemanticQueryService
Note: Overlaps with predict_change_impact (temporal) and historepo_search_then_impact (agentic)
```

#### 4.2 `find_symbol`
```yaml
Purpose: Find symbol by name and get metadata
Input:
  name: string (required)
  kind: enum (optional)
  file_path: string (optional)
  repo_path: string (optional)
Output:
  - Symbol kind, file, line
  - Dependent count
  - Used in files
  - Alternative matches
Use Cases:
  - Locate symbol definition
  - Prepare for detailed analysis
Calling Pattern: SCIP symbol lookup
```

#### 4.3 `get_dependents`
```yaml
Purpose: Get all code locations using a symbol
Input:
  name: string (required)
  kind: enum (optional)
  file_path: string (optional)
  repo_path: string (optional)
Output:
  - Usages grouped by file
  - Line numbers
  - Interaction type (import, call, instantiate)
  - Code snippets
Use Cases:
  - "Who uses this function?"
  - Dependency exploration
Calling Pattern: SCIP occurrence lookup
```

#### 4.4 `search_symbols`
```yaml
Purpose: Search for symbols by partial name
Input:
  query: string (required)
  kind: enum (optional)
  limit: integer (default: 20)
  repo_path: string (optional)
Output: List of matching symbols with file/line
Use Cases:
  - Exploring codebase
  - Finding symbols with incomplete name
Calling Pattern: SCIP index fuzzy search
```

---

### Category 5: Sentinel Tools (6 tools)
**Purpose:** Safety guardrails for code changes
**File:** `historepo_ai/src/server/sentinel_tools.py`

#### 5.1 `analyze_patch_risk`
```yaml
Purpose: PRIMARY GUARDRAIL - Check if change has been reverted before
Input:
  file_path: string (required)
  diff_content: string (required - unified diff)
  symbol_name: string (optional)
  commit_message: string (optional)
  repo_path: string (optional)
Output:
  - Risk level (CRITICAL/HIGH/MEDIUM/LOW/NONE)
  - Risk score
  - Historical reverts
  - Zombie detection (reintroduced code)
  - Oscillation index
  - LLM insight
  - Recommendations
  - Graph context (dependents)
Use Cases:
  - Pre-commit safety check
  - AI suggestion validation
Calling Pattern:
  1. Check revert history
  2. Detect zombie patterns
  3. Check oscillation
  4. LLM analysis
  5. Dependency graph lookup
```

#### 5.2 `get_symbol_risk_profile`
```yaml
Purpose: Get complete risk profile for symbol
Input:
  symbol_name: string (required)
  file_path: string (optional)
  repo_path: string (optional)
Output:
  - Oscillation index
  - Revert history
  - Stability score
  - Modification count
  - Dependents
Use Cases:
  - "Is this symbol safe to modify?"
  - Risk assessment
Calling Pattern: Temporal + Sentinel services
```

#### 5.3 `check_zombie_pattern`
```yaml
Purpose: Detect if change reintroduces reverted code
Input:
  file_path: string (required)
  diff_content: string (optional)
  new_code: string (optional - alternative to diff)
Output:
  - is_zombie: boolean
  - risk_level
  - patterns (similarity score, explanation, original revert)
  - reverts_checked count
Use Cases:
  - Preventing zombie code
  - Detecting repeated mistakes
Calling Pattern:
  1. Structural hashing of code
  2. Compare with revert history
  3. Similarity scoring (60% threshold)
```

#### 5.4 `get_revert_history`
```yaml
Purpose: Get complete revert history for file/symbol
Input:
  file_path: string (required)
  symbol_name: string (optional)
  limit: integer (default: 20)
  repo_path: string (optional)
Output:
  - List of RevertEvents with:
    - revert_commit, target_commit
    - timestamp, author
    - reason
    - affected files/symbols
    - similarity score
Use Cases:
  - Understanding "trauma history" of code
  - Pre-modification research
Calling Pattern: Git history + revert detection
```

#### 5.5 `get_chestertons_fences`
```yaml
Purpose: Identify code that exists for non-obvious historical reasons
Input:
  file_path: string (required)
  repo_path: string (optional)
Output:
  - List of "fences" with:
    - line_number, code_snippet
    - reason for flag
    - related_commit
    - bug_keywords
Use Cases:
  - "Why does this code exist?"
  - Pre-deletion safety check
Calling Pattern:
  1. Analyze commit messages for bug keywords
  2. Detect defensive patterns
  3. Find code added after reverts
Detection Patterns:
  - Added after bug fix/revert
  - Comments mentioning bugs/issues
  - Defensive patterns (try/except, null checks)
```

#### 5.6 `validate_refactor_safety`
```yaml
Purpose: Validate if refactoring is safe based on history
Input:
  file_path: string (required)
  refactor_type: enum (required - rename|move|extract|inline|simplify|other)
  affected_symbols: array[string] (optional)
  diff_content: string (optional)
  repo_path: string (optional)
Output:
  - is_safe: boolean
  - risk_level
  - blockers, warnings
  - affected_fences
  - similar_failed_refactors
  - recommendations
Use Cases:
  - Pre-refactoring validation
  - Understanding historical failures
Calling Pattern:
  1. Check for similar past refactors
  2. Check symbol stability
  3. Check Chesterton's fences
  4. Assess blast radius
```

---

### Category 6: Agentic Tools (8 tools)
**Purpose:** High-level composite tools for IDE integration
**File:** `historepo_ai/src/server/agentic_tools.py`

#### 6.1 `historepo_quick_safety_check`
```yaml
Purpose: One-click safety analysis before changes
Input:
  file_path: string (required)
  symbol_name: string (optional)
  proposed_change: string (optional)
  diff_content: string (optional)
  repo_path: string (optional)
Output:
  - Risk level (with emoji indicators)
  - Warnings (from revert history, oscillation)
  - Recommendations
  - Symbol risk profile summary
  - Chesterton's fences
  - Refactor validation
Use Cases:
  - Pre-commit check
  - AI safety guardrail
Calling Pattern: Composite of:
  1. get_symbol_risk_profile (sentinel)
  2. find_chestertons_fences (sentinel)
  3. validate_refactor_safety (sentinel)
```

#### 6.2 `historepo_architecture_audit`
```yaml
Purpose: Comprehensive architecture audit
Input:
  since_commit: string (default: HEAD~50)
  focus_directory: string (optional)
  repo_path: string (optional)
Output:
  - Dependency metrics
  - Unstable symbols
  - Breaking changes
  - Circular dependencies
  - Hotspots
Use Cases:
  - Architectural review
  - Pre-refactoring planning
Calling Pattern: Composite of:
  1. get_dependency_metrics (temporal)
  2. get_unstable_symbols (temporal)
  3. get_breaking_changes_since (temporal)
  4. find_circular_dependencies (graph)
  5. find_hotspots (graph)
```

#### 6.3 `historepo_file_deep_dive`
```yaml
Purpose: Complete historical analysis of a file
Input:
  file_path: string (required)
  repo_path: string (optional)
Output:
  - Living Legend (LLM narrative)
  - Symbol evolution
  - Chesterton's fences
  - Revert history
  - Risk verdict
Use Cases:
  - Understanding file context
  - Pre-modification research
Calling Pattern: Composite of:
  1. get_living_legend (legend service)
  2. get_symbol_evolution (temporal)
  3. find_chestertons_fences (sentinel)
  4. get_revert_history (sentinel)
```

#### 6.4 `historepo_why_does_this_exist`
```yaml
Purpose: Implement Chesterton's Fence principle
Input:
  file_path: string (required)
  symbol_name: string (optional)
  line_range: string (optional - e.g., "45-60")
  repo_path: string (optional)
Output:
  - Living Legend
  - Chesterton's Fences detected
  - Symbol evolution (if symbol provided)
  - Risk assessment
  - Classification (Sacred/Load-Bearing/Defensive/Removable)
Use Cases:
  - "Why does this code exist?"
  - Pre-deletion investigation
Calling Pattern: Composite of:
  1. get_living_legend
  2. find_chestertons_fences
  3. get_symbol_evolution (if symbol)
  4. get_symbol_risk_profile (if symbol)
```

#### 6.5 `historepo_search_then_impact`
```yaml
Purpose: Two-phase impact analysis with IDE search integration
Input:
  symbol_name: string (required)
  file_path: string (optional)
  search_phase_only: boolean (default: false)
  additional_references: array[object] (optional - from IDE)
  include_transitive: boolean (default: true)
  repo_path: string (optional)

Phase 1 (search_phase_only=true):
  Output: Regex patterns for IDE search

Phase 2 (with additional_references):
  Output:
    - SCIP static analysis
    - IDE search results
    - Combined blast radius
    - Risk assessment (escalates if IDE found more)
    - Recommendations

Use Cases:
  - Complete blast radius analysis
  - Finding dynamic references SCIP misses
Calling Pattern:
  Phase 1: Generate search patterns
  Phase 2: Merge SCIP + IDE results
```

#### 6.6 `historepo_start_full_analysis`
```yaml
Purpose: Start async full repository analysis
Input:
  max_commits: integer (default: 100)
  languages: array[string] (optional)
  repo_path: string (optional)
Output:
  - job_id (for polling)
Use Cases:
  - Large repository analysis
  - Background processing
Calling Pattern:
  1. Create job in AgenticRouter
  2. Spawn background thread
  3. Run analyze_repository_temporal
  4. Update progress via callback
Side Effects: Heavy CPU/disk usage
```

#### 6.7 `historepo_check_job_status`
```yaml
Purpose: Check status of async analysis job
Input:
  job_id: string (required)
Output:
  - state (pending|running|completed|failed|timeout)
  - progress (0.0-1.0)
  - elapsed_seconds
  - message
  - result (if completed)
  - error (if failed)
Use Cases:
  - Poll job progress
  - Get analysis results
Calling Pattern: AgenticRouter status lookup
```

#### 6.8 `historepo_get_edit_context`
```yaml
Purpose: Get temporal context for edit session
Input:
  file_paths: array[string] (required)
  repo_path: string (optional)
Output:
  - Safety alerts (Chesterton's fences)
  - Recommended checks
Use Cases:
  - Session initialization
  - Context injection for AI
Calling Pattern: Composite check on multiple files
```

---

### Category 7: Original/Legacy Tools (10 tools)
**Purpose:** Basic history and impact analysis
**File:** `historepo_ai/src/server/mcp_server.py`

#### 7.1 `get_file_history`
```yaml
Purpose: Get commit history for a file
Input:
  file_path: string (required)
Output: Commit history with evolution story
Calling Pattern: Git log + LLM narrative
```

#### 7.2 `get_commit_intent`
```yaml
Purpose: Analyze specific commit, explain intent
Input:
  commit_hash: string (required)
Output: Business intent, files changed with stats
Calling Pattern: Git show + LLM analysis
```

#### 7.3 `get_recent_changes`
```yaml
Purpose: Narrative summary of recent commits
Input:
  limit: integer (default: 10)
Output: Commit summaries
Calling Pattern: Git log
```

#### 7.4 `get_impact_analysis`
```yaml
Purpose: Analyze temporal coupling
Input:
  file_path: string (required)
  threshold: number (optional)
Output: Files that frequently change together
Calling Pattern: Coupling service
```

#### 7.5 `get_living_legend`
```yaml
Purpose: AI-generated narrative of file evolution
Input:
  file_path: string (required)
Output: Story of file's evolution
Calling Pattern: Git log + LLM synthesis
```

#### 7.6 `get_file_summary`
```yaml
Purpose: One-line summary of file's history
Input:
  file_path: string (required)
Output: Quick summary
Calling Pattern: Git log + LLM
```

#### 7.7 `get_coupling_stats`
```yaml
Purpose: Statistics about file coupling
Input:
  repo_path: string (optional)
Output: Coupling statistics
Calling Pattern: Coupling service metrics
```

#### 7.8 `historepo_status`
```yaml
Purpose: Check status of all services
Input:
  repo_path: string (optional)
Output:
  - Git service status
  - Storage status
  - LLM service status
  - Coupling service status
  - Legend service status
  - SCIP index status
  - Temporal service status
  - Sentinel service status
Use Cases:
  - Diagnostics
  - Pre-flight check
Calling Pattern: Service health checks
```

#### 7.9 `search_commits_by_author`
```yaml
Purpose: Search commits by author
Input:
  author_name: string (required)
  limit: integer (optional)
Output: Commits by author
Calling Pattern: Git log --author
```

#### 7.10 `get_file_blame`
```yaml
Purpose: Get blame/annotation for file
Input:
  file_path: string (required)
Output: Line-by-line attribution
Calling Pattern: Git blame
```

---

## Tool Overlap Analysis

### 🔴 HIGH OVERLAP: Impact Analysis (3 tools)

| Tool | Category | Input | Primary Strength | Weakness |
|------|----------|-------|------------------|----------|
| `analyze_symbol_impact` | Semantic | Human-friendly name | Easy to use, SCIP-based | No temporal data, no IDE integration |
| `predict_change_impact` | Temporal | Symbol name | Temporal evolution, transitive deps | Complex SCIP ID resolution |
| `historepo_search_then_impact` | Agentic | Symbol name + IDE refs | Complete blast radius | Two-phase workflow |

**Recommendation:**
- Keep all three but clarify usage hierarchy:
  1. Agents should use `historepo_search_then_impact` (most complete)
  2. `predict_change_impact` for temporal-only analysis
  3. `analyze_symbol_impact` deprecated or simplified

### 🟡 MEDIUM OVERLAP: Risk Assessment (4 tools)

| Tool | Category | Focus | Use Case |
|------|----------|-------|----------|
| `analyze_patch_risk` | Sentinel | Code diff | Pre-commit check |
| `get_symbol_risk_profile` | Sentinel | Symbol volatility | Symbol safety |
| `validate_refactor_safety` | Sentinel | Refactoring type | Pre-refactor check |
| `historepo_quick_safety_check` | Agentic | Composite | One-click safety |

**Recommendation:**
- Clear hierarchy exists (agentic wraps sentinel)
- Keep all - they serve different granularities
- Document when to use which

### 🟢 LOW OVERLAP: Status Checking (4 tools)

| Tool | Scope |
|------|-------|
| `historepo_status` | All services |
| `get_scip_status` | SCIP indexer only |
| `get_indexer_status` | Installer status |
| `get_temporal_context` | Temporal analysis state |

**Recommendation:**
- No action needed - scopes are distinct
- `historepo_status` should reference the others

---

## Calling Patterns Summary

### Pattern 1: Direct Service Call
```
Tool → Service → Storage/Git → Result
```
Examples: `find_symbol_definition`, `get_file_history`

### Pattern 2: Graph Query
```
Tool → TemporalService → DependencyGraph → Result
```
Examples: `predict_change_impact`, `get_dependency_metrics`

### Pattern 3: Multi-Service Composition
```
Tool → Multiple Services → Aggregate → Result
```
Examples: `historepo_quick_safety_check`, `historepo_architecture_audit`

### Pattern 4: Two-Phase Search
```
Phase 1: Tool → Generate Patterns → Agent
Phase 2: Agent + IDE Results → Tool → Combined Analysis
```
Example: `historepo_search_then_impact`

### Pattern 5: Async Job
```
Tool → JobRouter → Background Thread → Progress Callbacks
```
Example: `historepo_start_full_analysis`

---

## Tool Usage Recommendations

### For AI Agents

**Starting a session:**
1. `historepo_status` - Check all services available
2. `get_scip_status` - Verify indexing (run `index_repository` if needed)
3. `analyze_repository_temporal` - Build temporal understanding (if not done)

**Before any code change:**
1. `historepo_quick_safety_check` - One-click safety
2. `historepo_search_then_impact` (two-phase) - Complete blast radius
3. `historepo_why_does_this_exist` - If removing code

**For architecture reviews:**
1. `historepo_architecture_audit` - Comprehensive audit
2. `get_dependency_metrics` - Specific metrics
3. `get_breaking_changes_since` - Version diff

**For understanding code:**
1. `historepo_file_deep_dive` - Complete file analysis
2. `get_symbol_evolution` - Symbol timeline
3. `get_living_legend` - Narrative history

### Tool Selection Decision Tree

```
Need impact analysis?
├─ Have IDE search capability? → historepo_search_then_impact
├─ Need temporal evolution? → predict_change_impact
└─ Quick SCIP lookup? → analyze_symbol_impact

Need safety check?
├─ Before commit (with diff)? → analyze_patch_risk
├─ General symbol safety? → get_symbol_risk_profile
├─ Before refactor? → validate_refactor_safety
└─ One-click composite? → historepo_quick_safety_check

Need to understand code?
├─ Why does it exist? → historepo_why_does_this_exist
├─ Complete file context? → historepo_file_deep_dive
├─ Symbol timeline? → get_symbol_evolution
└─ Quick narrative? → get_living_legend
```

---

## Improvement Recommendations

### 1. Reduce Overlap ⚠️ MEDIUM PRIORITY

**Proposal:**
- Mark `analyze_symbol_impact` as "Simple" in description
- Mark `predict_change_impact` as "Temporal" in description
- Mark `historepo_search_then_impact` as "Comprehensive (Recommended)" in description
- Add usage hints in tool descriptions pointing to alternatives

### 2. Create Tool Tiers 🔥 HIGH PRIORITY

**Tier 1: Essential (Always use these)**
- `historepo_quick_safety_check`
- `historepo_search_then_impact`
- `historepo_file_deep_dive`
- `historepo_status`

**Tier 2: Specialized (Use for specific needs)**
- All temporal tools
- All sentinel tools
- Semantic tools

**Tier 3: Low-level (Only when needed)**
- SCIP tools
- Installer tools
- Legacy tools

### 3. Add Tool Metadata 🟡 LOW PRIORITY

Add to each tool:
```yaml
metadata:
  tier: "essential" | "specialized" | "low-level"
  complexity: "simple" | "moderate" | "advanced"
  alternatives: ["tool_name"]
  supercedes: ["deprecated_tool"]
  requires_services: ["temporal", "scip", "sentinel"]
```

### 4. Consolidate Legacy Tools ⚠️ MEDIUM PRIORITY

Consider deprecating:
- `get_file_summary` → Use `get_living_legend` instead
- `get_impact_analysis` → Use `historepo_search_then_impact` instead
- Individual status tools → Use `historepo_status` for overview

### 5. Add Quick Reference Tool 🔥 HIGH PRIORITY

Create `historepo_help`:
```yaml
Input:
  task: string (e.g., "check safety", "impact analysis", "understand code")
Output:
  - Recommended tool(s) for the task
  - Example usage
  - Prerequisites
```

---

## Service Dependency Map

```
Git Service (foundation)
├─ SCIP Service
│  ├─ Temporal Service
│  │  ├─ Semantic Query Service
│  │  └─ Sentinel Service
│  └─ Installer Service
└─ Storage Service
   ├─ Coupling Service
   ├─ Legend Service (requires LLM)
   └─ All above services
```

**Graceful Degradation:**
- Missing LLM → Skip narrative generation
- Missing SCIP → Skip semantic queries
- Missing Temporal → Skip evolution analysis
- Tools return informative errors guiding setup

---

## Performance Characteristics

### Fast (<1s)
- Status tools
- Symbol lookup tools
- SCIP query tools

### Medium (1-10s)
- Single file analysis
- Symbol evolution
- Impact analysis

### Slow (10s-1m)
- Temporal analysis (100 commits)
- Architecture audit
- Full repository indexing

### Very Slow (1m+)
- analyze_repository_temporal (incremental)
- Full repository analysis (use async)

---

## Testing Coverage

**Current State:**
- Legacy tools have unit tests (`test_tools.py`)
- Modern tools tested via integration tests
- No systematic tool contract tests

**Recommendation:**
- Add MCP tool contract tests
- Test error handling paths
- Test graceful degradation scenarios

---

## Conclusion

The historepo toolset is comprehensive and well-architected with clear separation of concerns. The main opportunities for improvement are:

1. **Clarify tool hierarchy** - Make it clear when to use which tool
2. **Reduce cognitive load** - 44 tools is overwhelming; group into tiers
3. **Better documentation** - Add decision trees and quick references
4. **Consolidate overlaps** - Deprecate redundant tools
5. **Add metadata** - Help agents make better tool selection

The agentic tools represent the best pattern - composite tools that hide complexity while providing complete functionality. Consider expanding this pattern to other domains.
