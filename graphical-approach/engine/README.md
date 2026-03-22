# Portcullis Code Analysis Engine

A CLI tool that builds a **knowledge graph** of a Python or TypeScript codebase using **Tree-sitter** and **SCIP**, ingests it into an ephemeral **Memgraph** Docker container, runs graph analysis algorithms (betweenness centrality, PageRank, community detection, cycle detection, architectural drift), evaluates **ontology-driven architectural rules**, and produces structured **Markdown reports** with findings and recommendations.

## Prerequisites

| Dependency | Purpose |
|------------|---------|
| **Python ≥ 3.10** | Runtime |
| **Docker** | Memgraph container lifecycle |
| **Node.js ≥ 16** | Required by SCIP indexers |
| `scip-python` | Python cross-file code intelligence (`npm i -g @sourcegraph/scip-python`) |
| `scip-typescript` | TypeScript/JS cross-file code intelligence (`npm i -g @anthropic-ai/scip-typescript`) |

> SCIP indexers are optional — the engine will still run Tree-sitter–only analysis if they're missing.

### Optional

| Dependency | Purpose |
|------------|---------|
| `ANTHROPIC_API_KEY` env var | Required for LLM-powered ontology generation and report synthesis |

## Installation

```bash
cd graphical-approach/engine
pip install -e .

# With LLM support (ontology generation + report synthesis)
pip install -e ".[llm]"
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

# Generate ontology config only (requires ANTHROPIC_API_KEY)
portcullis-engine --ontology-only --local /path/to/repo

# CI mode: auto-approve generated ontology without prompting
portcullis-engine --auto-approve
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
| `--ontology-only` | `false` | Generate `portcullis.ontology.yaml` and exit (no analysis) |
| `--auto-approve` | `false` | Auto-approve generated ontology without prompting (for CI) |

### Ontology CLI

The ontology layer can also be run standalone against pre-exported CSVs:

```bash
python -m ontology --nodes nodes.csv --edges edges.csv --config portcullis.ontology.yaml
python -m ontology --nodes nodes.csv --edges edges.csv --config portcullis.ontology.yaml --format markdown -o report.md
python -m ontology --nodes nodes.csv --edges edges.csv --config portcullis.ontology.yaml --classify-only
```

## How It Works

1. **Parse** — Tree-sitter extracts modules, classes, functions, methods, and imports for both Python and TypeScript/JavaScript. SCIP indexes cross-file definitions and references.
2. **Start Memgraph** — An ephemeral `memgraph-mage` Docker container is spun up with WAL disabled and in-memory transactional mode for speed.
3. **Ingest** — Parsed entities become graph nodes (`:Module`, `:Class`, `:Function`, `:Method`). Edges are enriched using Tree-sitter syntactic context classification and import visibility filtering, producing fine-grained typed edges (`:CALL`, `:INSTANTIATION`, `:TYPE_REFERENCE`, `:INHERITANCE`, etc.) rather than generic `:REFERENCES`.
4. **Snapshot** — `CREATE SNAPSHOT;` persists the graph to the mounted volume.
5. **Analyse** — MAGE algorithms run: betweenness centrality, PageRank, degree centrality, Louvain community detection, cycle detection. Architectural drift is computed as cross-community edges.
6. **Report** — Results are rendered into a Markdown file with tables, recommendations, and an executive summary.
7. **CSV Export** — The enriched graph is exported to `nodes.csv` and `edges.csv` for downstream consumption.
8. **Ontology Check** — If no `portcullis.ontology.yaml` exists and `ANTHROPIC_API_KEY` is set, the engine uses an LLM to propose an initial ontology configuration by scanning the directory structure and sampling file headers.
9. **Ontology Evaluation** — Nodes are classified into architectural layers (interface, service, persistence, schema, integration, infrastructure) using YAML-driven rules. Deny rules, threshold rules, and role expectation rules are evaluated against the classified graph to detect architectural violations.
10. **LLM Report Synthesis** — If `ANTHROPIC_API_KEY` is set, raw ontology violations and coupling data are transformed into a human-readable governance report by Claude. Graph metrics from step 5 are included as supporting context.
11. **Cleanup** — The Docker container is killed and removed (unless `--keep-container`).

## Edge Enrichment

The engine uses a two-pass enrichment pipeline to classify edges beyond generic `REFERENCES`:

1. **Syntactic Context Classification** — Tree-sitter AST analysis determines whether a SCIP occurrence appears in a call expression, type annotation, base class list, parameter type, return type, etc.
2. **Import Visibility Filtering** — Cross-file edges are only created when SCIP confirms a reference between the source and target files, eliminating false positives from common symbol name collisions.

### Edge Types

| Edge Type | Description |
|-----------|-------------|
| `CONTAINS` | AST hierarchy (module→class, class→method) |
| `CALL` | Function/method invocation |
| `INSTANTIATION` | Class constructor call |
| `INHERITANCE` | Class→base class |
| `TYPE_REFERENCE` | Type annotation reference |
| `PARAMETER_TYPE` | Function parameter type |
| `RETURN_TYPE` | Function return type |
| `IMPLEMENTATION` | Interface/abstract method implementation |
| `ATTRIBUTE_ACCESS` | Attribute/property access |
| `IMPORT` | Module-level import dependency |
| `ARGUMENT` | Passed as function argument |
| `ASSIGNMENT` | Assigned to variable |
| `OVERRIDES` | Method override of parent method |
| `REFERENCE` | Unclassified coupling (enrichment fallback) |

## Ontology Layer

The ontology layer provides YAML-driven architectural governance. A `portcullis.ontology.yaml` file defines:

- **Layer rules** — Map directory prefixes to architectural layers (interface, service, persistence, schema, integration, infrastructure)
- **Deny rules** — Forbidden dependency directions between layers (e.g. interface → persistence)
- **Threshold rules** — Coupling limits per module or role (cross-layer fan-out counted by unique target files)
- **Role rules** — Classify nodes by name/kind heuristics (e.g. orchestrator, utility)
- **Role expectation rules** — Context-aware constraints for specific roles (e.g. max direct persistence edges for an orchestrator)

### Outputs

The pipeline produces these artifacts in the output directory:

| File | Description |
|------|-------------|
| `portcullis_report.md` | Graph analysis report (centrality, communities, cycles) |
| `nodes.csv` | Enriched graph nodes with language tags |
| `edges.csv` | Enriched graph edges with classification and line numbers |
| `ontology_report.json` | Raw ontology evaluation results |
| `dashboard_payload.json` | Render-ready JSON for the frontend dashboard |
| `portcullis_llm_report.md` | LLM-synthesized governance report (if API key set) |

## Graph Schema

```
(:Module)  -[:CONTAINS]->     (:Class)          # AST hierarchy
(:Class)   -[:CONTAINS]->     (:Method)         # AST hierarchy
(:Module)  -[:CONTAINS]->     (:Function)       # AST hierarchy
(:Module)  -[:IMPORT]->       (:Module)         # module-level import
(:Class)   -[:INHERITANCE]->  (:Class)          # class→base class
(:Class)   -[:IMPLEMENTATION]->(:Class)         # class→interface / abstract base
(:Method)  -[:OVERRIDES]->    (:Method)         # method override of parent method
(:Method)  -[:CALL]->         (:Function)       # function/method invocation
(:Function)-[:INSTANTIATION]->(:Class)          # class constructor call
(:Function)-[:TYPE_REFERENCE]->(:Class)         # type annotation reference
(:Function)-[:PARAMETER_TYPE]->(:Class)         # parameter type reference
(:Function)-[:RETURN_TYPE]->  (:Class)          # return type reference
(:Function)-[:ATTRIBUTE_ACCESS]->(:Class)       # attribute/property access
```

> **Note:** The enrichment pipeline classifies every SCIP occurrence into
> a specific edge type using Tree-sitter syntactic context analysis.
> The generic `REFERENCES` edge type is only used as a fallback when
> classification is not possible.

## Language Support

| Language | Tree-sitter Parser | SCIP Indexer | Extensions |
|----------|-------------------|--------------|------------|
| Python | `tree_sitter_parser.py` | `scip-python` | `.py` |
| TypeScript | `tree_sitter_parser_ts.py` | `scip-typescript` | `.ts`, `.tsx`, `.mts` |
| JavaScript | `tree_sitter_parser_ts.py` | `scip-typescript` | `.js`, `.jsx`, `.mjs` |

Language detection is automatic — the engine scans for `.py` files and `package.json` to determine which parsers to run. Both languages can be analyzed in a single run for mixed-language repositories.

## Project Structure

```
engine/
├── pyproject.toml
├── requirements.txt
├── README.md
├── portcullis_engine/
│   ├── __init__.py
│   ├── __main__.py              # CLI entry-point
│   ├── orchestrator.py          # Pipeline coordinator (10-step)
│   ├── docker_manager.py        # Memgraph Docker lifecycle
│   ├── git_utils.py             # Repo detection, clone, branch
│   ├── tree_sitter_parser.py    # Tree-sitter AST extraction (Python)
│   ├── tree_sitter_parser_ts.py # Tree-sitter AST extraction (TypeScript/JS)
│   ├── scip_parser.py           # SCIP indexer runner & parser
│   ├── scip_pb2.py              # SCIP protobuf bindings
│   ├── graph_ingester.py        # Memgraph Bolt ingestion + enrichment
│   ├── graph_analyzer.py        # MAGE algorithm runner
│   ├── report_writer.py         # Markdown report generator
│   ├── export_graph.py          # CSV export (bolt or parse mode)
│   ├── enrichment/              # Edge enrichment pipeline
│   │   ├── edge_types.py        # Edge type constants (single source of truth)
│   │   ├── node_types.py        # Tree-sitter node type mappings (polyglot)
│   │   ├── syntactic_context_classifier.py  # AST-based edge classification
│   │   ├── import_visibility.py # Cross-file edge false-positive filter
│   │   ├── symbol_table_extractor.py  # Polyglot import binding extraction
│   │   ├── scip_symbol_utils.py # SCIP symbol ID parsing
│   │   ├── enrichment_telemetry.py # Classification metrics & cache stats
│   │   └── queries/             # Tree-sitter S-expression query files
│   │       ├── python_imports.scm
│   │       └── typescript_imports.scm
│   └── llm/                     # LLM integration (optional)
│       ├── client.py            # Anthropic API wrapper
│       ├── ontology_generator.py# Ontology YAML proposal from codebase scan
│       └── report_generator.py  # Governance report synthesis
└── ontology/                    # Architectural governance layer
    ├── __main__.py              # Standalone CLI (python -m ontology)
    ├── cli.py                   # Argument parsing
    ├── schema.py                # Data classes (nodes, edges, violations, config)
    ├── loader.py                # CSV + YAML loading
    ├── classifier.py            # YAML-driven node→layer classification
    ├── rules.py                 # Deny, threshold, role expectation evaluation
    ├── report.py                # Text/markdown/JSON report output
    └── dashboard_export.py      # Dashboard JSON payload export
```
