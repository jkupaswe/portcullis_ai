# Pipeline Accuracy Validation

Four-way comparison of cross-file symbol relationship detection methods.

## Methods

1. **Pass 1: SCIP Only** — Raw SCIP index parsing, extracting definitions and references
2. **Pass 2: Tree-sitter Only** — Independent tree-sitter AST analysis with heuristic cross-file resolution
3. **Pass 3: Combined Pipeline** — The actual Portcullis production pipeline (SCIP + tree-sitter enrichment)
4. **Pass 4: LLM Analysis** — Manual code reading by Claude

## How to Reproduce

```bash
# Prerequisites
pip install protobuf grpcio-tools tree-sitter tree-sitter-python gitpython
pip install -r historepo_ai/requirements.txt
npm install -g @sourcegraph/scip-python

# Generate SCIP index
cd historepo_ai && scip-python index . --output /tmp/scip_validation.scip && cd ..

# Run passes
python3 validation/run_pass1_scip.py
python3 validation/run_pass2_treesitter.py
python3 validation/run_pass3_combined.py

# Generate comparison and report
python3 validation/generate_comparison.py
# accuracy_report.md and pass4_llm_analysis.json are manually created
```

## Output Files

| File | Description |
|------|-------------|
| `target_files.txt` | List of 5 files analyzed |
| `pass1_scip_only.json` | SCIP-only extraction results |
| `pass2_treesitter_only.json` | Tree-sitter-only extraction results |
| `pass3_combined_pipeline.json` | Combined pipeline extraction results |
| `pass4_llm_analysis.json` | LLM analysis results |
| `comparison.csv` | Full comparison spreadsheet |
| `accuracy_report.md` | Detailed scoring, gaps, and recommendations |

## Key Findings

1. **Setup note:** `_is_local_project_symbol()` expects the `.` package convention (produced when indexing from repo root). The analysis script auto-detects the actual package name when indexing from a subdirectory.
2. **Import visibility pre-scan** returns 0 pairs, which causes the visibility filter to drop valid cross-file edges
3. **Tree-sitter enrichment works well** — 100% classification coverage, 0% heuristic fallback
4. **LLM found zero false positives** while tree-sitter had 3 confirmed false positives from name collisions
