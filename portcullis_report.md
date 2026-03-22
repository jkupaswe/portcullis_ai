# Portcullis Code Analysis Report

**Repository:** `portcullis-ai-inc/portcullis_ai`  
**Branch:** `main`  
**Generated:** 2026-03-15 19:36 UTC

---
## Executive Summary

The knowledge graph contains **3558** nodes and **4386** edges.  The codebase is composed of **424** modules, **430** classes, **347** top-level functions, and **2357** methods.

Of these, **1773** nodes are test-related and are excluded from centrality / community analysis summaries below.

Community detection identified **54** architectural communities (module clusters), suggesting a well-modularised codebase.

**2** cross-community edge(s) were found that may indicate architectural drift.

---
## Graph Properties

| Property | Value |
|----------|-------|
| Average degree | 1.2327150084317031 |
| Is DAG | True |
| Is biconnected | False |
| Is bipartite | False |
| Is eulerian | False |
| Is forest | False |
| Is planar | False |
| Is strongly connected | False |
| Is tree | False |
| Is weakly connected | False |
| Number of articulation points | 551 |
| Number of bridges | 3169 |
| Number of edges | 4386 |
| Number of nodes | 3558 |
| Number of strongly connected components | 3558 |
| Number of weakly connected components | 28 |
| Self loops | 0 |
| Sorted nodes degree | [(<mgp.Vertex object at 0x787df1827280>, 112), (<mgp.Vertex object at 0x787df16c9d20>, 99), (<mgp.Vertex object at 0x787df1826440>, 76), (<mgp.Vertex object at 0x787df18271c0>, 67), (<mgp.Vertex object at 0x787df1825ea0>, 60), (<mgp.Vertex object at 0x787df1827460>, 53), (<mgp.Vertex object at 0x787df1826170>, 53), (<mgp.Vertex object at 0x787df1826ec0>, 52), (<mgp.Vertex object at 0x787df16b3d90>, 50), (<mgp.Vertex object at 0x787df18268c0>, 48)] |

---
## Betweenness Centrality (Top 15)

Nodes that sit on many shortest paths between other nodes.  Modifications to these nodes carry the highest **blast radius** – a failure here can disconnect major subsystems.

| Rank | Name | Kind | File | Score |
|------|------|------|------|-------|
| 1 | `temporal_scip_service` | MODULE | `historepo_ai/src/services/temporal/temporal_scip_service.py` | 387264.967661 |
| 2 | `TemporalSCIPService` | CLASS | `historepo_ai/src/services/temporal/temporal_scip_service.py` | 329424.000000 |
| 3 | `scip_store` | MODULE | `historepo_ai/src/storage/scip_store.py` | 185560.944283 |
| 4 | `base_scip_extractor` | MODULE | `historepo_ai/src/services/scip/base_scip_extractor.py` | 176695.263147 |
| 5 | `SCIPStore` | CLASS | `historepo_ai/src/storage/scip_store.py` | 167343.177689 |
| 6 | `sentinel_service` | MODULE | `historepo_ai/src/services/sentinel/sentinel_service.py` | 152732.300077 |
| 7 | `collector` | MODULE | `historepo_ai/src/telemetry/collector.py` | 144780.412294 |
| 8 | `incremental_dependency_graph` | MODULE | `historepo_ai/src/services/graph/incremental_dependency_graph.py` | 133429.340801 |
| 9 | `tree_sitter_extractor` | MODULE | `historepo_ai/src/services/extractors/tree_sitter_extractor.py` | 131266.350285 |
| 10 | `SCIPExtractor` | CLASS | `historepo_ai/src/services/scip/base_scip_extractor.py` | 129206.904662 |
| 11 | `TreeSitterExtractor` | CLASS | `historepo_ai/src/services/extractors/tree_sitter_extractor.py` | 127380.288547 |
| 12 | `dependency_graph` | MODULE | `historepo_ai/src/services/graph/dependency_graph.py` | 127306.266824 |
| 13 | `llm_service` | MODULE | `historepo_ai/src/services/llm_service.py` | 125426.288469 |
| 14 | `IncrementalDependencyGraph` | CLASS | `historepo_ai/src/services/graph/incremental_dependency_graph.py` | 124614.000000 |
| 15 | `HistoricalSentinelService` | CLASS | `historepo_ai/src/services/sentinel/sentinel_service.py` | 121170.000000 |

> **Recommendation:** `temporal_scip_service` (module in `historepo_ai/src/services/temporal/temporal_scip_service.py`) is the most critical bridge in the codebase.  Any change should require senior review and comprehensive test coverage.

---
## PageRank (Top 15)

PageRank measures recursive influence – nodes that are depended on by other influential nodes score higher.

| Rank | Name | Kind | File | Score |
|------|------|------|------|-------|
| 1 | `Config` | CLASS | `historepo_ai/src/config/settings.py` | 0.000796 |
| 2 | `is_valid` | METHOD | `graphical-approach/engine/portcullis_engine/enrichment/edge_types.py` | 0.000626 |
| 3 | `BaseLLMProvider` | CLASS | `historepo_ai/src/services/llm_service.py` | 0.000459 |
| 4 | `BaseAdapter` | CLASS | `historepo_ai/src/adapters/base_adapter.py` | 0.000450 |
| 5 | `AnalysisCancelled` | CLASS | `historepo_ai/src/services/temporal/cancellation.py` | 0.000450 |
| 6 | `EdgeType` | CLASS | `graphical-approach/engine/portcullis_engine/enrichment/edge_types.py` | 0.000450 |
| 7 | `BaseTool` | CLASS | `historepo_ai/src/tools/base_tool.py` | 0.000450 |
| 8 | `TreeSitterExtractor` | CLASS | `historepo_ai/src/services/extractors/tree_sitter_extractor.py` | 0.000438 |
| 9 | `CopilotAdapter` | CLASS | `historepo_ai/src/adapters/copilot_adapter.py` | 0.000420 |
| 10 | `TypeScriptSCIPExtractor` | CLASS | `historepo_ai/src/services/scip/typescript_scip_extractor.py` | 0.000388 |
| 11 | `get_model_name` | METHOD | `historepo_ai/src/services/llm_service.py` | 0.000373 |
| 12 | `complete` | METHOD | `historepo_ai/src/services/llm_service.py` | 0.000373 |
| 13 | `SCIPExtractor` | CLASS | `historepo_ai/src/services/scip/base_scip_extractor.py` | 0.000372 |
| 14 | `generate_code` | METHOD | `historepo_ai/src/adapters/copilot_adapter.py` | 0.000369 |
| 15 | `__init__` | METHOD | `historepo_ai/src/adapters/copilot_adapter.py` | 0.000362 |
---
## Degree Centrality (Top 15)

The total number of incoming and outgoing dependency edges for each node.

| Rank | Name | Kind | File | Score |
|------|------|------|------|-------|
| 1 | `TreeSitterExtractor` | CLASS | `historepo_ai/src/services/extractors/tree_sitter_extractor.py` | 0.002530 |
| 2 | `BaseLLMProvider` | CLASS | `historepo_ai/src/services/llm_service.py` | 0.001406 |
| 3 | `SCIPExtractor` | CLASS | `historepo_ai/src/services/scip/base_scip_extractor.py` | 0.001406 |
| 4 | `BaseStore` | CLASS | `historepo_ai/src/storage/base_store.py` | 0.000843 |
| 5 | `TypeScriptSCIPExtractor` | CLASS | `historepo_ai/src/services/scip/typescript_scip_extractor.py` | 0.000843 |
| 6 | `Config` | CLASS | `historepo_ai/src/config/settings.py` | 0.000843 |
| 7 | `TypeScriptSCIPExtractorWithFallback` | CLASS | `historepo_ai/src/services/scip/typescript_scip_extractor.py` | 0.000562 |
| 8 | `_analyze_evolution_patterns` | METHOD | `historepo_ai/src/services/temporal/temporal_scip_service.py` | 0.000562 |
| 9 | `PythonSCIPExtractor` | CLASS | `historepo_ai/src/services/scip/python_scip_extractor.py` | 0.000562 |
| 10 | `TypeScriptExtractor` | CLASS | `historepo_ai/src/services/extractors/languages/typescript_extractor.py` | 0.000562 |
| 11 | `CSharpSCIPExtractor` | CLASS | `historepo_ai/src/services/scip/csharp_scip_extractor.py` | 0.000562 |
| 12 | `enrich_snapshot_with_dependencies` | METHOD | `historepo_ai/src/services/temporal/temporal_scip_service.py` | 0.000562 |
| 13 | `CppSCIPExtractor` | CLASS | `historepo_ai/src/services/scip/cpp_extractor.py` | 0.000562 |
| 14 | `BaseExtractor` | CLASS | `historepo_ai/src/services/extractors/base_extractor.py` | 0.000562 |
| 15 | `CSCIPExtractor` | CLASS | `historepo_ai/src/services/scip/c_extractor.py` | 0.000562 |
---
## Hub Nodes (High In-Degree)

Nodes with an exceptionally high number of dependents.  These are core utilities or base classes that many other components rely on.

| Rank | Name | Kind | File | Score |
|------|------|------|------|-------|
| 1 | `TreeSitterExtractor` | CLASS | `historepo_ai/src/services/extractors/tree_sitter_extractor.py` | 9.000000 |
| 2 | `BaseLLMProvider` | CLASS | `historepo_ai/src/services/llm_service.py` | 5.000000 |
| 3 | `SCIPExtractor` | CLASS | `historepo_ai/src/services/scip/base_scip_extractor.py` | 5.000000 |

> **Recommendation:** Hub nodes are prime candidates for extensive unit testing and interface stability contracts.  Breaking changes to these nodes will cascade through the system.

---
## Architectural Communities

Community detection (Louvain modularity) groups nodes that are densely interconnected.  Each community roughly corresponds to an architectural module or bounded context.

| Community | Size | Sample Members |
|-----------|------|----------------|
| -1 | 11 | `__init__` (module), `__init__` (module), `_analyze_evolution_patterns` (method), `enrich_snapshot_with_dependencies` (method), `__init__` (module), … (+6 more) |
| 0 | 32 | `_check_role_expectation_rules` (function), `_check_threshold_rules` (function), `_check_deny_rules` (function), `evaluate` (function), `rules` (module), … (+27 more) |
| 1 | 3 | `main` (function), `_build_parser` (function), `__main__` (module) |
| 2 | 49 | `get_stats` (method), `create_snapshot` (method), `create_enriched_reference_edges` (method), `create_scip_reference_edges` (method), `enrich_nodes_with_scip` (method), … (+44 more) |
| 3 | 71 | `config` (module), `collector` (module), `sentinel_store` (module), `scip_store` (module), `json_store` (module), … (+66 more) |
| 4 | 238 | `cleanup_stale_worktrees` (function), `worktree_gc` (module), `symbol_timeline` (module), `SymbolCategory` (class), `symbol_name_resolver` (module), … (+233 more) |
| 5 | 1 | `__main__` (module) |
| 7 | 1 | `__init__` (module) |
| 8 | 3 | `is_valid` (method), `EdgeType` (class), `edge_types` (module) |
| 9 | 10 | `_is_module_alias` (method), `_find_original_for_alias` (method), `_process_captures` (method), `_get_query` (method), `_get_language_object` (method), … (+5 more) |
| 10 | 171 | `_find_children_by_type` (method), `_find_child_by_type` (method), `_get_text` (method), `_traverse_tree` (method), `extract_symbols` (method), … (+166 more) |
| 11 | 6 | `_resolve_repo` (method), `cleanup` (method), `run` (method), `__init__` (method), `EngineOrchestrator` (class), … (+1 more) |
| 12 | 5 | `_short` (function), `_centrality_table` (function), `_render` (function), `write_report` (function), `report_writer` (module) |
| 13 | 8 | `_parse_index_fallback` (method), `_relationship_kind` (method), `_extract_display_name` (method), `_determine_kind` (method), `parse_index` (method), … (+3 more) |
| 14 | 2 | `scip_pb2` (module), `scip_pb2` (module) |
| 15 | 3 | `analyze_commits` (function), `get_commit_history` (function), `handlers` (module) |
| 17 | 6 | `receive_response` (method), `send_request` (method), `initialize` (method), `__init__` (method), `BaseAdapter` (class), … (+1 more) |
| 18 | 90 | `delete_commit_graph` (method), `get_cached_commit_hashes_with_graphs` (method), `load_commit_graph` (method), `save_commit_graph` (method), `_get_commit_graph_path` (method), … (+85 more) |
| 19 | 1 | `__init__` (module) |
| 20 | 12 | `cleanup_old_jobs` (method), `get_active_jobs` (method), `is_job_cancelled` (method), `cancel_job` (method), `update_job_progress` (method), … (+7 more) |
| 21 | 85 | `_merge_incremental_index` (method), `_group_files_by_language` (method), `_detect_languages_from_files` (method), `_index_files_individually` (method), `_run_indexer_in_worktree_files` (method), … (+80 more) |
| 22 | 13 | `_resolve_symbol_name` (function), `_format_basic_impact_response` (function), `_format_enhanced_impact_response` (function), `_format_confidence_badge` (function), `_format_risk_badge` (function), … (+8 more) |
| 23 | 65 | `build_graph_at_commit_legacy` (method), `track_dependency_evolution` (method), `get_coupling_metrics` (method), `predict_impact` (method), `_build_qualified_name` (method), … (+60 more) |
| 24 | 1 | `__init__` (module) |
| 25 | 10 | `clear` (method), `get_registered_hash_count` (method), `persist_reverted_hash` (method), `load_reverted_hashes` (method), `check_zombie` (method), … (+5 more) |
| 26 | 9 | `analyze_impact` (method), `get_graph_stats` (method), `get_coupled_files` (method), `_should_ignore_file` (method), `_save_graph_to_store` (method), … (+4 more) |
| 27 | 37 | `to_dependency_graph` (method), `from_dict` (method), `to_dict` (method), `count_edges_by_type` (method), `_normalize_dependency_type` (method), … (+32 more) |
| 28 | 37 | `get_change_summary` (method), `from_dict` (method), `to_dict` (method), `to_dependency_graph` (method), `remove_dependency` (method), … (+32 more) |
| 29 | 32 | `_deserialize_legend` (method), `_serialize_legend` (method), `_is_legend_fresh` (method), `_determine_complexity_trend` (method), `_determine_evolution_arc` (method), … (+27 more) |
| 30 | 99 | `_get_config` (method), `get_language` (method), `__init__` (method), `_determine_symbol_type` (method), `_is_exported` (method), … (+94 more) |
| 31 | 14 | `_symbols_to_document` (method), `index_file` (method), `_get_tree_sitter_fallback` (method), `__init__` (method), `_is_virtual_method` (method), … (+9 more) |
| 32 | 15 | `_determine_symbol_type` (method), `_is_exported` (method), `_detect_build_command` (method), `_get_install_instructions` (method), `get_language` (method), … (+10 more) |
| 33 | 9 | `get_install_instructions` (method), `clear_cache` (method), `get_supported_extensions` (method), `get_all_registered_languages` (method), `get_available_languages` (method), … (+4 more) |
| 34 | 17 | `_hash_scip_id` (method), `_normalize_path` (method), `_paths_match` (method), `_find_definition_line` (method), `_determine_kind` (method), … (+12 more) |
| 35 | 16 | `handle_tool_command` (method), `_read_file` (method), `_detect_file_language` (method), `find_symbol_references` (method), `_determine_kind_from_symbol` (method), … (+11 more) |
| 36 | 39 | `build_revert_index` (method), `register_reverted_signature` (method), `_generate_llm_insight` (method), `_generate_guidance` (method), `_score_to_level` (method), … (+34 more) |
| 37 | 8 | `get_contentious_files` (method), `get_volatile_symbols` (method), `_calculate_friction_churn` (method), `_calculate_impact` (method), `calculate_oscillation` (method), … (+3 more) |
| 38 | 16 | `get_revert_chain` (method), `is_commit_reverted` (method), `get_reverts_for_file` (method), `get_reverts_for_symbol` (method), `_mark_revert_of_reverts` (method), … (+11 more) |
| 39 | 36 | `_assess_refactor_safety` (method), `_estimate_blast_radius` (method), `_find_similar_reverted_refactors` (method), `validate_refactor_safety` (method), `_get_last_modification_info` (method), … (+31 more) |
| 40 | 2 | `AnalysisCancelled` (class), `cancellation` (module) |
| 41 | 12 | `compute_diff_stats` (method), `_get_file_at_commit` (method), `_extract_symbols_regex` (method), `_extract_symbols` (method), `_analyze_content_diff` (method), … (+7 more) |
| 42 | 8 | `get_change_summary` (method), `get_files_at_commit` (method), `merge_indices` (method), `_build_plan_from_diff` (method), `get_changed_files_sync` (method), … (+3 more) |
| 43 | 8 | `get_symbol_info` (method), `search_symbols` (method), `get_dependents` (method), `_calculate_risk` (method), `analyze_impact` (method), … (+3 more) |
| 44 | 23 | `from_dict` (method), `to_dict` (method), `get_all_resolved` (method), `_find_enclosing_symbol` (method), `_extract_parent_from_symbol` (method), … (+18 more) |
| 45 | 23 | `get_recent_changes` (method), `get_unstable_symbols` (method), `get_timeline` (method), `_compute_signature_diff` (method), `_determine_visibility` (method), … (+18 more) |
| 46 | 97 | `_index_to_dict` (method), `_cache_index` (method), `_get_repo_info` (method), `_get_head_commit` (method), `_get_commits_to_analyze` (method), … (+92 more) |
| 47 | 8 | `_get_dir_size` (method), `_prune_git_worktrees` (method), `_remove_directory` (method), `find_stale_worktrees` (method), `collect_for_repo` (method), … (+3 more) |
| 48 | 12 | `__del__` (method), `list_worktrees` (method), `get_active_count` (method), `force_cleanup_all` (method), `cleanup` (method), … (+7 more) |
| 49 | 29 | `cleanup_old_data` (method), `save_analysis_state` (method), `get_last_analysis_state` (method), `get_cached_risk_assessment` (method), `cache_risk_assessment` (method), … (+24 more) |
| 50 | 38 | `__exit__` (method), `__enter__` (method), `__init__` (method), `analysis_failed` (method), `tool_call_failed` (method), … (+33 more) |
| 51 | 6 | `set_name` (method), `get_name` (method), `execute` (method), `__init__` (method), `BaseTool` (class), … (+1 more) |
| 52 | 7 | `fetch_issues` (method), `fetch_pull_requests` (method), `fetch_commit_data` (method), `get_repo` (method), `__init__` (method), … (+2 more) |
| 53 | 4 | `get_commit_summary` (function), `filter_commits_by_author` (function), `format_commit_history` (function), `history_tools` (module) |
| 54 | 4 | `calculate_commit_statistics` (function), `extract_commit_data` (function), `format_commit_message` (function), `helpers` (module) |

---
## Architectural Drift Warnings

The following edges cross community boundaries.  While some cross-community communication is expected (e.g. via well-defined APIs), unexpected edges may indicate **layer violations** or **tight coupling**.

| Source | Community | → | Target | Community | Edge Type |
|--------|-----------|---|--------|-----------|-----------|
| `…ractors.tree_sitter_extractor.TreeSitterExtractor` (CLASS) | 10 | → | `….services.extractors.base_extractor.BaseExtractor` (CLASS) | 18 | INHERITS |
| `…cip_extractor.TypeScriptSCIPExtractorWithFallback` (CLASS) | 4 | → | `…typescript_scip_extractor.TypeScriptSCIPExtractor` (CLASS) | 30 | INHERITS |

> **Recommendation:** Review cross-community IMPORTS and REFERENCES edges.  Consider introducing facade modules or dependency-injection to enforce architectural boundaries.

---
## Recommendations Summary

1. **Protect hub nodes** – The top hub (`TreeSitterExtractor`) has 9 dependents.  Mandate tests + senior review.
3. **Address architectural drift** – 2 cross-community edges suggest layer violations.
5. **Monitor chokepoint `temporal_scip_service`** – This node has the highest betweenness centrality (387264.9677); failures cascade widely.

---
*Report generated by Portcullis Code Analysis Engine.*
