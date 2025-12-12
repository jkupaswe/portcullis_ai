### Historepo.AI: Temporal Code Intelligence for AI-Assisted Development

**Transform Git commit histories into actionable 3D insights: code structure × time × intent.**

[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![GitHub stars](https://img.shields.io/github/stars/jkupaswe/historepo_ai.svg?style=social&label=Star)](https://github.com/jkupaswe/historepo_ai)

Historepo.AI empowers GitHub Copilot and other AI coding assistants with deep temporal understanding of your codebase. Unlike static analyzers that only see the current snapshot, Historepo.AI indexes git history to reveal *how* and *why* code evolved—enabling queries like "What breaks if I refactor this class?" or "What's the story behind this function's changes?"

Built as an MCP (Model Context Protocol) server, it integrates seamlessly into VS Code or any MCP-compatible IDE, exposing tools for semantic search, impact analysis, and narrative generation powered by SCIP indexing and LLMs.

#### Quick Start
1. **Install**: `pip install historepo-ai`
2. **Set up SCIP indexers**: Run `./scripts/install_indexers.sh`
3. **Start server**: `python run_server.py` (auto-detects git repo)
4. **In VS Code**: Add to `settings.json`:
   ```json
   {
     "mcp.servers": {
       "historepo-ai": {
         "command": "python", "args": ["run_server.py"],
         "env": { "GROQ_API_KEY": "your-key" }
       }
     }
   }
   ```
5. **Query via Copilot**: "@historepo-ai Analyze impact of changing WaterfallCompressor"

Expected output: Risk assessment, affected files, and migration tips.

#### Core Features
- **Temporal Analysis**: Track symbol evolution across commits.
- **Dependency Graphs**: Visualize impact with NetworkX (rustworkx-compatible).
- **Living Legends**: LLM-generated narratives for file histories.
- **Breaking Change Detection**: Proactive alerts on risky refactors.
- **MCP Tools**: 20+ tools for Copilot integration.

| Feature | Description | Key Tool |
|---------|-------------|----------|
| Symbol Impact | Transitive dependency analysis | `analyze_symbol_impact` |
| File Evolution | Narrative summaries | `get_living_legend` |
| Coupling Stats | Co-change patterns | `get_impact_analysis` |
| Historical Queries | Commit-specific searches | `get_breaking_changes_since` |

---

### Comprehensive Documentation for Historepo.AI: A Deep Dive into Temporal Code Intelligence

Historepo.AI represents a paradigm shift in developer tooling, bridging the gap between static code analysis and dynamic AI assistance. By leveraging the Semantic Code Intelligence Protocol (SCIP), git worktrees for parallel historical indexing, and large language models (LLMs) for intent inference, it constructs a "3D" view of codebases: structure (semantic graphs), time (commit timelines), and intent (narrative insights). This document expands on the project's core value proposition, providing exhaustive guidance for installation, usage, architecture, extensibility, and maintenance. Drawing from established open-source best practices, it ensures Historepo.AI is accessible to solo developers while scalable for enterprise teams.

#### Project Motivation and Scope
In modern software development, AI tools like GitHub Copilot excel at syntax generation but falter on context—particularly historical context. A function's current implementation might be elegant, but without understanding its evolution (e.g., why a parameter was added in commit #47 to fix a race condition), AI suggestions risk introducing regressions. Historepo.AI addresses this by transforming opaque git logs into queryable intelligence.

**Target Users**:
- **Individual Developers**: Quick impact checks during refactors.
- **Teams**: Architectural reviews via coupling metrics and breaking change alerts.
- **AI Integrators**: MCP-compatible tools for custom agents.

**Non-Goals for MVP**:
- Full polyglot support (Python-first; TypeScript/Go in v2).
- Real-time live indexing (batch-focused; future webhooks planned).
- GUI dashboard (CLI/MCP emphasis).

The project is MIT-licensed, encouraging community contributions while maintaining a lightweight footprint (~50MB installed).

#### Installation and Setup
Historepo.AI requires Python 3.10+ and git 2.20+. It depends on external SCIP indexers (Node.js-based for Python/TypeScript) and an optional LLM provider (Groq recommended for speed).

##### Prerequisites
- **Python Environment**: Use `pyenv` or `conda` for isolation.
- **Git**: Ensure worktree support (`git worktree list`).
- **Node.js 16+**: For SCIP indexers.
- **LLM API Key**: Groq (free tier) or OpenAI.

##### Step-by-Step Installation
1. **Clone and Install**:
   ```bash
   git clone https://github.com/jkupaswe/historepo_ai.git
   cd historepo_ai
   pip install -r requirements.txt  # Or `pip install .` for editable
   ```

2. **Install SCIP Indexers** (one-time):
   ```bash
   # Bash script (Linux/macOS)
   ./scripts/install_indexers.sh
   
   # Or Python fallback
   python scripts/setup_indexers.py --languages python typescript
   ```
   This installs `@sourcegraph/scip-python` via npm and verifies binaries.

3. **Configure Environment**:
   Copy `.env.example` to `.env`:
   ```
   GROQ_API_KEY=your-groq-key
   HISTOREPO_STORAGE_PATH=~/.historepo  # Default
   MAX_PARALLEL_INDEXERS=4
   ```
   For OpenAI: `OPENAI_API_KEY=your-key`.

4. **Verify Setup**:
   ```bash
   python -m historepo_ai status  # In a git repo
   ```
   Output: Services active, storage ready.

##### Troubleshooting
- **SCIP Not Found**: Ensure `scip-python` in PATH; re-run installer.
- **Worktree Errors**: Git <2.20; upgrade or disable `USE_WORKTREES=False`.
- **LLM Rate Limits**: Fallback to local models via `llm_service.py` config.

| Dependency | Version | Purpose | Install Command |
|------------|---------|---------|-----------------|
| networkx | 3.1+ | Dependency graphs | `pip install networkx` |
| pydantic | 2.5+ | Data models | Included in reqs |
| asyncio | stdlib | Parallel indexing | Python 3.10+ |
| groq | 0.4+ | LLM narratives | `pip install groq` |

#### Usage Guide
Historepo.AI runs as an MCP server, exposing tools to GitHub Copilot. Start with `python run_server.py` in your repo root—it auto-detects via `git rev-parse --show-toplevel`.

##### Basic Workflow
1. **Index Repo**: First run triggers full analysis (5-10min for 100 commits).
2. **Query via Copilot**: Prefix with `@historepo-ai` in comments.
3. **CLI Fallback**: `python -m historepo_ai --tool analyze_symbol_impact --name MyClass`.

##### Example Queries (from Demos)
These leverage the tool matrix; responses include Markdown-formatted insights.

- **File History Narrative**:
  ```
  @historepo-ai Tell me the living legend of input_optimizer/engine/waterfall_compressor.py
  ```
  Output: Epoch summaries, evolution arc (e.g., "growing complexity"), key functions.

- **Coupling Analysis**:
  ```
  @historepo-ai What files change together with waterfall_compressor.py?
  ```
  Output: Table of 100% coupled files (e.g., tests, adapters), warnings for unchecked deps.

- **Impact Assessment**:
  ```
  @historepo-ai Analyze the impact of modifying the WaterfallCompressor class
  ```
  Output: 🔴 Critical risk (29 usages, 14 files), recommendations (adapters, deprecations).

- **Breaking Changes**:
  ```
  @historepo-ai Show me any breaking changes from the first commit to the 20th commit
  ```
  Output: 18 critical deletions (e.g., `cached_estimate_tokens`), migration steps.

##### Advanced Usage
- **Scoped Analysis**: `analyze_repository_temporal --scope "src/engine/" --max-commits 50`.
- **Custom LLM**: Swap Groq for Anthropic in `llm_service.py`.
- **Background Mode**: `nohup python run_server.py &` for persistent server.

| Tool Category | Example Prompt | Output Type | Requires Index? |
|---------------|----------------|-------------|-----------------|
| Semantic | "find_symbol WaterfallCompressor" | Locations + docs | Yes |
| Temporal | "get_symbol_evolution compress" | Timeline changes | Yes |
| Original | "get_file_history waterfall_compressor.py" | Commit diffs | No |
| Installer | "install_scip_indexer python" | Binary paths | No |

#### Architecture Overview
Historepo.AI follows a layered design: MCP Server → Services → Storage → Extractors. Core innovation: Worktree-based parallel indexing for historical SCIP snapshots, transformed into incremental timelines and graphs.

##### High-Level Diagram
```
MCP Client (Copilot)
    ↓ stdio
MCP Server (mcp_server.py) → Tool Routing
    ↓
Services Layer:
- TemporalSCIPService: Orchestrates analysis
- DependencyTracker: Builds graphs from deltas
- LegendService: LLM narratives
    ↓
Graph Layer (rustworkx/NetworkX): Nodes (symbols), Edges (deps)
    ↓
Storage (~/.historepo): SCIP .gz, timelines JSON, graphs pickle
    ↓
Extractors: scip-python + Tree-sitter fallback
```

##### Key Workflows
- **Indexing**: Async `worktree_indexer.py` creates isolated checkouts; extracts symbols via `_extract_symbols_from_index` (sync CPU-bound).
- **Graph Building**: From SCIP → snapshots → deltas → incremental updates in `dependency_tracker.py`.
- **Queries**: Sync traversals (e.g., `analyze_impact` BFS) on cached graphs.

**Sync vs. Async**: I/O (indexing, LLM) async; CPU (resolution, traversal) sync.

##### Data Models
Pydantic schemas in `models/`: `SymbolSnapshot`, `SemanticDelta`, `LivingLegend`. Normalized for efficiency (lazy graph queries).

#### Performance and Scaling
- **MVP Limits**: 100 commits, 10k symbols (rustworkx upgrade recommended for 100k+).
- **Optimizations**: Incremental deltas, pre-computed hotspots.
- **Metrics**: Indexing: 1-2s/commit (changed files only); Queries: <500ms.

#### Contributing
1. Fork → Branch (`feat/symbol-rename-tracking`).
2. Install dev deps: `pip install -r requirements-dev.txt`.
3. Run tests: `pytest tests/ --cov=src`.
4. Lint: `ruff check src/`.
5. Submit PR with changelog entry.

**Code of Conduct**: Inclusive, respectful—see [Contributor Covenant](https://www.contributor-covenant.org/).

#### License and Acknowledgments
MIT License—use freely, attribute back.

Inspired by SCIP (Sourcegraph), MCP (Anthropic), and NetworkX. Thanks to jkupaswe for solo development.

For issues: [GitHub Issues](https://github.com/jkupaswe/historepo_ai/issues).

---

### Key Citations
- [Real Python: Creating Great README Files](https://realpython.com/readme-python-project/)
- [freeCodeCamp: How to Structure Your README](https://www.freecodecamp.org/news/how-to-structure-your-readme-file/)
- [GitHub: How to Write a Good README](https://github.com/banesullivan/README)
- [Medium: Ultimate Guide to README.md](https://medium.com/@kc_clintone/the-ultimate-guide-to-writing-a-great-readme-md-for-your-project-3d49c2023357)
- [Cornell: Writing READMEs for Research Code](https://data.research.cornell.edu/data-management/sharing/writing-readmes-for-research-code-software/)
- [Stack Overflow: Python Docstrings to README](https://stackoverflow.com/questions/36237477/python-docstrings-to-github-readme-md)
- [Prosamik: Best Practices for Project README](https://prosamik.com/blogs/best-practices-for-writing-a-clear-and-effective-project-readme)
- [Dev.to: Organizing Python Codebases](https://dev.to/olgabraginskaya/12-steps-to-organize-and-maintain-your-python-codebase-for-beginners-18bb)
- [Reddit: How to Write a README](https://www.reddit.com/r/learnprogramming/comments/vxfku6/how_to_write_a_readme/)
