# Cross-File Inheritance Validation

## Summary

| Metric | Count |
|--------|-------|
| **Pipeline Claims (cross-file)** | 16 |
| **Verified TRUE** | 16 |
| **Verified FALSE** | 0 |
| **Missing (found by grep, missed by pipeline)** | 3 |
| **Pipeline Precision** | 100% (16/16) |
| **Pipeline Recall** | 84.2% (16/19) |

## Cross-File Inheritance Edges (Pipeline Claims)

All 16 edges were verified against source code. Every edge is **TRUE**.

| # | Child Class | Child File | Parent Class | Parent File | Pipeline Found | Verified | Notes |
|---|-------------|-----------|--------------|-------------|:-:|:-:|-------|
| 1 | `TreeSitterExtractor` | `extractors/tree_sitter_extractor.py:30` | `BaseExtractor` | `extractors/base_extractor.py:80` | Y | TRUE | Core extractor base class |
| 2 | `CExtractor` | `extractors/languages/c_extractor.py:14` | `TreeSitterExtractor` | `extractors/tree_sitter_extractor.py:30` | Y | TRUE | |
| 3 | `CppExtractor` | `extractors/languages/cpp_extractor.py:14` | `TreeSitterExtractor` | `extractors/tree_sitter_extractor.py:30` | Y | TRUE | |
| 4 | `CSharpExtractor` | `extractors/languages/csharp_extractor.py:14` | `TreeSitterExtractor` | `extractors/tree_sitter_extractor.py:30` | Y | TRUE | |
| 5 | `GoExtractor` | `extractors/languages/go_extractor.py:14` | `TreeSitterExtractor` | `extractors/tree_sitter_extractor.py:30` | Y | TRUE | |
| 6 | `JavaExtractor` | `extractors/languages/java_extractor.py:14` | `TreeSitterExtractor` | `extractors/tree_sitter_extractor.py:30` | Y | TRUE | |
| 7 | `PythonExtractor` | `extractors/languages/python_extractor.py:14` | `TreeSitterExtractor` | `extractors/tree_sitter_extractor.py:30` | Y | TRUE | |
| 8 | `RustExtractor` | `extractors/languages/rust_extractor.py:14` | `TreeSitterExtractor` | `extractors/tree_sitter_extractor.py:30` | Y | TRUE | |
| 9 | `TypeScriptExtractor` | `extractors/languages/typescript_extractor.py:14` | `TreeSitterExtractor` | `extractors/tree_sitter_extractor.py:30` | Y | TRUE | |
| 10 | `CSCIPExtractor` | `scip/c_extractor.py:23` | `SCIPExtractor` | `scip/base_scip_extractor.py:51` | Y | TRUE | |
| 11 | `CSharpSCIPExtractor` | `scip/csharp_scip_extractor.py:24` | `SCIPExtractor` | `scip/base_scip_extractor.py:51` | Y | TRUE | |
| 12 | `PythonSCIPExtractor` | `scip/python_scip_extractor.py:48` | `SCIPExtractor` | `scip/base_scip_extractor.py:51` | Y | TRUE | |
| 13 | `RustSCIPExtractor` | `scip/rust_scip_extractor.py:8` | `SCIPExtractor` | `scip/base_scip_extractor.py:51` | Y | TRUE | |
| 14 | `TypeScriptSCIPExtractor` | `scip/typescript_scip_extractor.py:41` | `SCIPExtractor` | `scip/base_scip_extractor.py:51` | Y | TRUE | |
| 15 | `JSONStore` | `storage/json_store.py:24` | `BaseStore` | `storage/base_store.py:9` | Y | TRUE | |
| 16 | `SCIPStore` | `storage/scip_store.py:41` | `BaseStore` | `storage/base_store.py:9` | Y | TRUE | |

All file paths relative to `src/services/` (for extractors/scip) or `src/` (for storage).

## Missing Edges (found by grep, missed by pipeline)

3 cross-file inheritance relationships exist in the source code but were NOT found by the pipeline.

| # | Child Class | Child File | Parent Class | Parent File | Root Cause |
|---|-------------|-----------|--------------|-------------|------------|
| M1 | `CppSCIPExtractor` | `scip/cpp_extractor.py:25` | `CSCIPExtractor` | `scip/c_extractor.py:23` | Broken import path |
| M2 | `GoSCIPExtractor` | `scip/go_scip_extractor.py:16` | `SCIPExtractor` | `scip/base_scip_extractor.py:51` | Broken import path |
| M3 | `JavaSCIPExtractor` | `scip/java_scip_extractor.py:17` | `SCIPExtractor` | `scip/base_scip_extractor.py:51` | Broken import path |

### Missing Edge Analysis

**M1: CppSCIPExtractor(CSCIPExtractor)**

- **Source:** `src/services/scip/cpp_extractor.py:17`
  ```python
  from .c_scip_extractor import CSCIPExtractor  # Inherit C functionality
  ```
- **Problem:** The import references `.c_scip_extractor` but the actual file is `c_extractor.py` (not `c_scip_extractor.py`).
- **Impact:** `scip-python` cannot resolve this import, so the SCIP index has no cross-file reference. Tree-sitter sees `class CppSCIPExtractor(CSCIPExtractor)` but cannot determine which file `CSCIPExtractor` is defined in because the import path is invalid.
- **Verdict:** Source code bug, not a pipeline bug. The module `c_scip_extractor` does not exist.

**M2: GoSCIPExtractor(SCIPExtractor)**

- **Source:** `src/services/scip/go_scip_extractor.py:11`
  ```python
  from ..scip_extractor import SCIPExtractor, SCIPIndexerConfig
  ```
- **Problem:** The import references `..scip_extractor` (parent package) but the actual file is `base_scip_extractor.py` in the *same* package (`scip/`). The correct import would be `from .base_scip_extractor import SCIPExtractor, SCIPIndexerConfig`.
- **Impact:** Same as M1 — `scip-python` cannot resolve the import, tree-sitter cannot trace the parent class to its definition file.
- **Verdict:** Source code bug, not a pipeline bug.

**M3: JavaSCIPExtractor(SCIPExtractor)**

- **Source:** `src/services/scip/java_scip_extractor.py:12`
  ```python
  from ..scip_extractor import SCIPExtractor, SCIPIndexerConfig
  ```
- **Problem:** Identical to M2 — references `..scip_extractor` instead of `.base_scip_extractor`.
- **Verdict:** Source code bug, not a pipeline bug.

### Common Pattern

All 3 missing edges share the same root cause: **broken import statements in the source files**. These files were likely written against an earlier directory structure where:
- `c_extractor.py` was named `c_scip_extractor.py`
- `base_scip_extractor.py` was at the parent level as `scip_extractor.py`

The pipeline correctly handles every file whose imports are syntactically valid. The 3 misses are not false negatives — they are unreachable edges due to broken source code.

## Intra-File Inheritance (listed for completeness)

These edges have `child_file == parent_file` and are NOT cross-file dependencies. All 15 were verified as correct.

| # | Child Class | Parent Class | File | Verified |
|---|-------------|-------------|------|:-:|
| 1 | `GitHubCopilotAdapter` | `CopilotAdapter` | `adapters/copilot_adapter.py` | TRUE |
| 2 | `DevelopmentConfig` | `Config` | `config/settings.py` | TRUE |
| 3 | `ProductionConfig` | `Config` | `config/settings.py` | TRUE |
| 4 | `GroqProvider` | `BaseLLMProvider` | `services/llm_service.py` | TRUE |
| 5 | `OpenAIProvider` | `BaseLLMProvider` | `services/llm_service.py` | TRUE |
| 6 | `OllamaProvider` | `BaseLLMProvider` | `services/llm_service.py` | TRUE |
| 7 | `ProxyProvider` | `BaseLLMProvider` | `services/llm_service.py` | TRUE |
| 8 | `JavaScriptExtractor` | `TypeScriptExtractor` | `extractors/languages/typescript_extractor.py` | TRUE |
| 9 | `CSCIPExtractorWithFallback` | `CSCIPExtractor` | `scip/c_extractor.py` | TRUE |
| 10 | `CppSCIPExtractorWithFallback` | `CppSCIPExtractor` | `scip/cpp_extractor.py` | TRUE |
| 11 | `CSharpSCIPExtractorWithFallback` | `CSharpSCIPExtractor` | `scip/csharp_scip_extractor.py` | TRUE |
| 12 | `PythonSCIPExtractorWithFallback` | `PythonSCIPExtractor` | `scip/python_scip_extractor.py` | TRUE |
| 13 | `JavaScriptSCIPExtractor` | `TypeScriptSCIPExtractor` | `scip/typescript_scip_extractor.py` | TRUE |
| 14 | `TypeScriptSCIPExtractorWithFallback` | `TypeScriptSCIPExtractor` | `scip/typescript_scip_extractor.py` | TRUE |
| 15 | `JavaScriptSCIPExtractorWithFallback` | `TypeScriptSCIPExtractorWithFallback` | `scip/typescript_scip_extractor.py` | TRUE |

## Excluded Classes (external base classes)

The following classes inherit from external/stdlib base classes and are correctly excluded from the dependency graph's inheritance edges:

| Class | Base | File | Reason |
|-------|------|------|--------|
| `BaseStore` | `ABC` | `storage/base_store.py` | stdlib `abc.ABC` |
| `BaseExtractor` | `ABC` | `extractors/base_extractor.py` | stdlib `abc.ABC` |
| `SCIPExtractor` | `ABC` | `scip/base_scip_extractor.py` | stdlib `abc.ABC` |
| `WorktreeError` | `Exception` | `temporal/worktree_manager.py` | builtin `Exception` |

## Conclusion

- **Precision: 100%** — Every inheritance edge the pipeline emitted is correct.
- **Recall: 84.2%** (16/19) — 3 edges missed, all due to broken import statements in source code.
- **Zero false positives, zero pipeline bugs.** The 3 misses are correctly attributable to broken source code rather than pipeline defects.
- **All classification sources are `tree_sitter`** — inheritance detection is handled entirely by the tree-sitter pass, which is expected since SCIP does not emit explicit inheritance relationship metadata.
