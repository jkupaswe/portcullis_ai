# Portcullis Code Analysis Engine

A CLI tool that builds a **knowledge graph** of a Python codebase using **Tree-sitter** and **SCIP**, ingests it into an ephemeral **Memgraph** Docker container, runs graph analysis algorithms (betweenness centrality, PageRank, community detection, cycle detection, architectural drift), and produces a structured **Markdown report** with findings and recommendations.

## Prerequisites

| Dependency | Purpose |
|------------|---------|
| **Python ≥ 3.10** | Runtime |
| **Docker** | Memgraph container lifecycle |
| **Node.js ≥ 16** | Required by `scip-python` indexer |
| `scip-python` | Cross-file code intelligence (`npm i -g @sourcegraph/scip-python`) |

> `scip-python` is optional — the engine will still run Tree-sitter–only analysis if it's missing.

## Installation

```bash
cd graphical-approach/engine
pip install -e .
```

## Usage

```bash
# Auto-detect the current repo, default branch
portcullis-engine

# Specify a local repo and branch
portcullis-engine --local /path/to/repo --branch develop

# Clone a GitHub repo (shallow clone)
portcullis-engine --repo pallets/flask --branch main

# Custom output path, verbose logging
portcullis-engine -o ./reports/analysis.md -v
```

### CLI Flags

| Flag | Default | Description |
|------|---------|-------------|
| `--repo` | *(auto-detect)* | GitHub `owner/name` to clone |
| `--local` | *(auto-detect)* | Local Git repository path |
| `--branch` | `main` / `master` | Branch to check out |
| `-o, --output` | `./portcullis_report.md` | Markdown report output path |
| `--memgraph-port` | `7687` | Host port for Memgraph Bolt |
| `--keep-container` | `false` | Don't destroy Memgraph after run |
| `-v, --verbose` | `false` | Debug-level logging |

## How It Works

1. **Parse** — Tree-sitter extracts modules, classes, functions, methods, and imports. SCIP indexes cross-file definitions and references.
2. **Start Memgraph** — An ephemeral `memgraph-mage` Docker container is spun up with WAL disabled and in-memory transactional mode for speed.
3. **Ingest** — Parsed entities become graph nodes (`:Module`, `:Class`, `:Function`, `:Method`). Edges capture `:CONTAINS` (AST hierarchy), `:REFERENCES` (symbol-level cross-file coupling — the primary architectural signal), `:IMPORTS` (module-to-external-module), `:IMPLEMENTS`, and `:INHERITS` relationships.
4. **Snapshot** — `CREATE SNAPSHOT;` persists the graph to the mounted volume.
5. **Analyse** — MAGE algorithms run: betweenness centrality, PageRank, degree centrality, Louvain community detection, cycle detection. Architectural drift is computed as cross-community edges.
6. **Report** — Results are rendered into a Markdown file with tables, recommendations, and an executive summary.
7. **Destroy** — The Docker container is killed and removed.

## Graph Schema

```
(:Module)  -[:CONTAINS]->  (:Class)          # AST hierarchy
(:Class)   -[:CONTAINS]->  (:Method)         # AST hierarchy
(:Module)  -[:CONTAINS]->  (:Function)       # AST hierarchy
(:Module)  -[:IMPORTS]->   (:Module)         # module→external module (stdlib/3rd-party)
(:Class)   -[:INHERITS]->  (:Class)          # class→base class
(:Class)   -[:IMPLEMENTS]->(:Class)          # class→interface / abstract base
(:Method)  -[:IMPLEMENTS]->(:Method)         # method override of parent method
(:Method)  -[:REFERENCES]->(:Function)       # symbol-level cross-file coupling
(:Function)-[:REFERENCES]->(:Class)          # symbol-level cross-file coupling
```

> **Architectural note:** REFERENCES edges are the primary signal for
> boundary analysis. They capture every symbol-level dependency (calls,
> instantiations, attribute access, type references) resolved by SCIP.
> IMPORTS edges target external/stdlib stubs and are useful for dependency
> auditing but do not participate in architectural deny-rule evaluation.

## Project Structure

```
engine/
├── pyproject.toml
├── requirements.txt
├── README.md
└── portcullis_engine/
    ├── __init__.py
    ├── __main__.py          # CLI entry-point
    ├── orchestrator.py      # Pipeline coordinator
    ├── docker_manager.py    # Memgraph Docker lifecycle
    ├── git_utils.py         # Repo detection, clone, branch
    ├── tree_sitter_parser.py# Tree-sitter AST extraction
    ├── scip_parser.py       # SCIP indexer runner & parser
    ├── scip_pb2.py          # SCIP protobuf bindings
    ├── graph_ingester.py    # Memgraph Bolt ingestion
    ├── graph_analyzer.py    # MAGE algorithm runner
    └── report_writer.py     # Markdown report generator
```
