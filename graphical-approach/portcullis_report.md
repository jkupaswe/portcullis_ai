# Portcullis Code Analysis Report

**Repository:** `portcullis-ai-inc/portcullis_ai`  
**Branch:** `main`  
**Generated:** 2026-03-01 20:53 UTC

---
## Executive Summary

The knowledge graph contains **3258** nodes and **3965** edges.  The codebase is composed of **408** modules, **397** classes, **261** top-level functions, and **2192** methods.

Of these, **1547** nodes are test-related and are excluded from centrality / community analysis summaries below.

Community detection identified **42** architectural communities (module clusters), suggesting a well-modularised codebase.

---
## Graph Properties

| Property | Value |
|----------|-------|
| Average degree | 1.2170042971147943 |
| Is DAG | True |
| Is biconnected | False |
| Is bipartite | False |
| Is eulerian | False |
| Is forest | False |
| Is planar | False |
| Is strongly connected | False |
| Is tree | False |
| Is weakly connected | False |
| Number of articulation points | 505 |
| Number of bridges | 2910 |
| Number of edges | 3965 |
| Number of nodes | 3258 |
| Number of strongly connected components | 3258 |
| Number of weakly connected components | 22 |
| Self loops | 0 |
| Sorted nodes degree | [(<mgp.Vertex object at 0x731c1512eb00>, 99), (<mgp.Vertex object at 0x731c15090730>, 74), (<mgp.Vertex object at 0x731c15093730>, 65), (<mgp.Vertex object at 0x731c15093970>, 53), (<mgp.Vertex object at 0x731c15117cd0>, 50), (<mgp.Vertex object at 0x731c150a67a0>, 45), (<mgp.Vertex object at 0x731c15091630>, 44), (<mgp.Vertex object at 0x731c15093b50>, 40), (<mgp.Vertex object at 0x731c150a7e80>, 38), (<mgp.Vertex object at 0x731c14f5f7c0>, 37)] |

---
## Betweenness Centrality (Top 15)

Nodes that sit on many shortest paths between other nodes.  Modifications to these nodes carry the highest **blast radius** – a failure here can disconnect major subsystems.

| Rank | Name | Kind | File | Score |
|------|------|------|------|-------|
| 1 | `temporal_scip_service` | MODULE | `historepo_ai/src/services/temporal/temporal_scip_service.py` | 367066.984260 |
| 2 | `TemporalSCIPService` | CLASS | `historepo_ai/src/services/temporal/temporal_scip_service.py` | 302448.000000 |
| 3 | `base_scip_extractor` | MODULE | `historepo_ai/src/services/scip/base_scip_extractor.py` | 193108.719023 |
| 4 | `sentinel_service` | MODULE | `historepo_ai/src/services/sentinel/sentinel_service.py` | 173831.834253 |
| 5 | `scip_store` | MODULE | `historepo_ai/src/storage/scip_store.py` | 157288.842929 |
| 6 | `legend_service` | MODULE | `historepo_ai/src/services/legend_service.py` | 154128.981773 |
| 7 | `SCIPStore` | CLASS | `historepo_ai/src/storage/scip_store.py` | 152376.000000 |
| 8 | `collector` | MODULE | `historepo_ai/src/telemetry/collector.py` | 127586.383843 |
| 9 | `incremental_dependency_graph` | MODULE | `historepo_ai/src/services/graph/incremental_dependency_graph.py` | 121874.364884 |
| 10 | `llm_service` | MODULE | `historepo_ai/src/services/llm_service.py` | 121283.676123 |
| 11 | `dependency_graph` | MODULE | `historepo_ai/src/services/graph/dependency_graph.py` | 119924.019927 |
| 12 | `sentinel_store` | MODULE | `historepo_ai/src/storage/sentinel_store.py` | 116025.946091 |
| 13 | `worktree_indexer` | MODULE | `historepo_ai/src/services/temporal/worktree_indexer.py` | 116004.816918 |
| 14 | `IncrementalDependencyGraph` | CLASS | `historepo_ai/src/services/graph/incremental_dependency_graph.py` | 114498.000000 |
| 15 | `HistoricalSentinelService` | CLASS | `historepo_ai/src/services/sentinel/sentinel_service.py` | 111335.000000 |

> **Recommendation:** `temporal_scip_service` (module in `historepo_ai/src/services/temporal/temporal_scip_service.py`) is the most critical bridge in the codebase.  Any change should require senior review and comprehensive test coverage.

---
## PageRank (Top 15)

PageRank measures recursive influence – nodes that are depended on by other influential nodes score higher.

| Rank | Name | Kind | File | Score |
|------|------|------|------|-------|
| 1 | `generate_code` | METHOD | `historepo_ai/src/adapters/copilot_adapter.py` | 0.000541 |
| 2 | `BaseAdapter` | CLASS | `historepo_ai/src/adapters/base_adapter.py` | 0.000493 |
| 3 | `BaseTool` | CLASS | `historepo_ai/src/tools/base_tool.py` | 0.000493 |
| 4 | `AnalysisCancelled` | CLASS | `historepo_ai/src/services/temporal/cancellation.py` | 0.000493 |
| 5 | `__init__` | METHOD | `historepo_ai/src/adapters/copilot_adapter.py` | 0.000404 |
| 6 | `generate_code` | METHOD | `historepo_ai/src/adapters/copilot_adapter.py` | 0.000404 |
| 7 | `__init__` | METHOD | `historepo_ai/src/services/extractors/languages/typescript_extractor.py` | 0.000393 |
| 8 | `get_language_name` | METHOD | `historepo_ai/src/services/extractors/languages/typescript_extractor.py` | 0.000393 |
| 9 | `complete` | METHOD | `historepo_ai/src/services/llm_service.py` | 0.000385 |
| 10 | `get_model_name` | METHOD | `historepo_ai/src/services/llm_service.py` | 0.000385 |
| 11 | `PromptTemplates` | CLASS | `historepo_ai/src/prompts/prompt_templates.py` | 0.000380 |
| 12 | `get_original_tools` | FUNCTION | `historepo_ai/src/server/original_tools.py` | 0.000380 |
| 13 | `AnalysisService` | CLASS | `historepo_ai/src/services/analysis_service.py` | 0.000380 |
| 14 | `GitHubTools` | CLASS | `historepo_ai/src/tools/github_tools.py` | 0.000380 |
| 15 | `get_template` | METHOD | `historepo_ai/src/prompts/prompt_templates.py` | 0.000374 |
---
## Degree Centrality (Top 15)

The total number of incoming and outgoing dependency edges for each node.

| Rank | Name | Kind | File | Score |
|------|------|------|------|-------|
| 1 | `TemporalSCIPService` | CLASS | `historepo_ai/src/services/temporal/temporal_scip_service.py` | 99.000000 |
| 2 | `SCIPStore` | CLASS | `historepo_ai/src/storage/scip_store.py` | 50.000000 |
| 3 | `IncrementalDependencyGraph` | CLASS | `historepo_ai/src/services/graph/incremental_dependency_graph.py` | 37.000000 |
| 4 | `HistoricalSentinelService` | CLASS | `historepo_ai/src/services/sentinel/sentinel_service.py` | 36.000000 |
| 5 | `RustworkxDependencyGraph` | CLASS | `historepo_ai/src/services/graph/dependency_graph.py` | 35.000000 |
| 6 | `mcp_server` | MODULE | `historepo_ai/src/server/mcp_server.py` | 35.000000 |
| 7 | `SCIPExtractor` | CLASS | `historepo_ai/src/services/scip/base_scip_extractor.py` | 35.000000 |
| 8 | `TelemetryCollector` | CLASS | `historepo_ai/src/telemetry/collector.py` | 33.000000 |
| 9 | `temporal_scip_service` | MODULE | `historepo_ai/src/services/temporal/temporal_scip_service.py` | 32.000000 |
| 10 | `LegendService` | CLASS | `historepo_ai/src/services/legend_service.py` | 32.000000 |
| 11 | `sentinel_service` | MODULE | `historepo_ai/src/services/sentinel/sentinel_service.py` | 24.000000 |
| 12 | `LLMInsightGenerator` | CLASS | `historepo_ai/src/services/sentinel/llm_insight_generator.py` | 24.000000 |
| 13 | `WorktreeIndexer` | CLASS | `historepo_ai/src/services/temporal/worktree_indexer.py` | 23.000000 |
| 14 | `SentinelStore` | CLASS | `historepo_ai/src/storage/sentinel_store.py` | 23.000000 |
| 15 | `temporal_tools` | MODULE | `historepo_ai/src/server/temporal_tools.py` | 23.000000 |
---
## Architectural Communities

Community detection (Louvain modularity) groups nodes that are densely interconnected.  Each community roughly corresponds to an architectural module or bounded context.

| Community | Size | Sample Members |
|-----------|------|----------------|
| -1 | 9 | `__init__` (module), `__init__` (module), `_analyze_evolution_patterns` (method), `enrich_snapshot_with_dependencies` (method), `__init__` (module), … (+4 more) |
| 0 | 71 | `create_incremental_graph` (function), `incremental_dependency_graph` (module), `preload_graphs` (method), `clear_cache` (method), `get_persisted_commit_hashes` (method), … (+66 more) |
| 1 | 180 | `config` (module), `sentinel_store` (module), `scip_store` (module), `set_last_processed_commit` (method), `get_last_processed_commit` (method), … (+175 more) |
| 3 | 103 | `SymbolCategory` (class), `symbol_name_resolver` (module), `_get_file_extensions` (method), `_build_rationale` (method), `_build_usage_examples` (method), … (+98 more) |
| 4 | 40 | `get_repo_info` (method), `get_current_branch` (method), `delete_branch` (method), `create_branch` (method), `checkout_branch` (method), … (+35 more) |
| 5 | 52 | `get_change_summary` (method), `from_dict` (method), `to_dict` (method), `to_dependency_graph` (method), `remove_dependency` (method), … (+47 more) |
| 6 | 6 | `_resolve_repo` (method), `cleanup` (method), `run` (method), `__init__` (method), `EngineOrchestrator` (class), … (+1 more) |
| 7 | 48 | `__exit__` (method), `__enter__` (method), `__init__` (method), `analysis_failed` (method), `tool_call_failed` (method), … (+43 more) |
| 8 | 2 | `scip_pb2` (module), `scip_pb2` (module) |
| 11 | 10 | `_check_tree_sitter` (method), `get_status_report` (method), `install_selected` (method), `install_all_detected` (method), `_download_binary` (method), … (+5 more) |
| 12 | 6 | `receive_response` (method), `send_request` (method), `initialize` (method), `__init__` (method), `BaseAdapter` (class), … (+1 more) |
| 13 | 44 | `get_symbol_info` (method), `search_symbols` (method), `get_dependents` (method), `_calculate_risk` (method), `analyze_impact` (method), … (+39 more) |
| 14 | 113 | `get_language_name` (method), `__init__` (method), `_extract_variables` (method), `_extract_import` (method), `_extract_enum` (method), … (+108 more) |
| 15 | 65 | `_generate_fallback_narrative` (method), `_llm_generate_narrative` (method), `_generate_recommendations` (method), `_summarize_oscillation` (method), `_summarize_reverts` (method), … (+60 more) |
| 16 | 24 | `_merge_incremental_index` (method), `_group_files_by_language` (method), `_detect_languages_from_files` (method), `_index_files_individually` (method), `_run_indexer_in_worktree_files` (method), … (+19 more) |
| 17 | 90 | `_assess_refactor_safety` (method), `_estimate_blast_radius` (method), `_find_similar_reverted_refactors` (method), `validate_refactor_safety` (method), `_get_last_modification_info` (method), … (+85 more) |
| 18 | 106 | `delete_commit_graph` (method), `get_cached_commit_hashes_with_graphs` (method), `load_commit_graph` (method), `save_commit_graph` (method), `_get_commit_graph_path` (method), … (+101 more) |
| 20 | 2 | `get_original_tools` (function), `original_tools` (module) |
| 21 | 96 | `temporal_scip_service` (module), `build_graph_at_commit_legacy` (method), `track_dependency_evolution` (method), `get_coupling_metrics` (method), `predict_impact` (method), … (+91 more) |
| 22 | 6 | `calculate_stats` (method), `generate_insight` (method), `analyze_commits` (method), `__init__` (method), `AnalysisService` (class), … (+1 more) |
| 23 | 37 | `to_dependency_graph` (method), `from_dict` (method), `to_dict` (method), `count_edges_by_type` (method), `_normalize_dependency_type` (method), … (+32 more) |
| 24 | 14 | `compute_diff_stats` (method), `_get_file_at_commit` (method), `_extract_symbols_regex` (method), `_extract_symbols` (method), `_analyze_content_diff` (method), … (+9 more) |
| 25 | 10 | `_check_tree_sitter` (method), `get_status_report` (method), `install_selected` (method), `install_all_detected` (method), `_download_binary` (method), … (+5 more) |
| 26 | 32 | `_deserialize_legend` (method), `_serialize_legend` (method), `_is_legend_fresh` (method), `_determine_complexity_trend` (method), `_determine_evolution_arc` (method), … (+27 more) |
| 27 | 35 | `_is_exported` (method), `_determine_symbol_type` (method), `to_base_extractor_format` (method), `_index_single_file` (method), `_read_file_at_commit` (method), … (+30 more) |
| 28 | 40 | `_determine_symbol_type` (method), `_is_exported` (method), `_detect_build_command` (method), `_get_install_instructions` (method), `get_language` (method), … (+35 more) |
| 29 | 7 | `extract_crate_dependencies` (method), `index_file` (method), `_get_cargo_workspace_root` (method), `is_available` (method), `get_language_name` (method), … (+2 more) |
| 30 | 9 | `get_install_instructions` (method), `clear_cache` (method), `get_supported_extensions` (method), `get_all_registered_languages` (method), `get_available_languages` (method), … (+4 more) |
| 31 | 2 | `AnalysisCancelled` (class), `cancellation` (module) |
| 32 | 8 | `get_change_summary` (method), `get_files_to_remove` (method), `get_files_to_index` (method), `_should_track` (method), `_parse_diff_output` (method), … (+3 more) |
| 33 | 8 | `get_change_summary` (method), `get_files_at_commit` (method), `merge_indices` (method), `_build_plan_from_diff` (method), `get_changed_files_sync` (method), … (+3 more) |
| 34 | 11 | `enrich_occurrences_with_names` (method), `resolve_document_names` (method), `__init__` (method), `get_lines_range` (method), `get_line_at_commit` (method), … (+6 more) |
| 35 | 23 | `from_dict` (method), `to_dict` (method), `get_all_resolved` (method), `_find_enclosing_symbol` (method), `_extract_parent_from_symbol` (method), … (+18 more) |
| 36 | 97 | `_index_to_dict` (method), `_cache_index` (method), `_get_repo_info` (method), `_get_head_commit` (method), `_get_commits_to_analyze` (method), … (+92 more) |
| 37 | 8 | `_get_dir_size` (method), `_prune_git_worktrees` (method), `_remove_directory` (method), `find_stale_worktrees` (method), `collect_for_repo` (method), … (+3 more) |
| 38 | 12 | `__del__` (method), `list_worktrees` (method), `get_active_count` (method), `force_cleanup_all` (method), `cleanup` (method), … (+7 more) |
| 39 | 29 | `cleanup_old_data` (method), `save_analysis_state` (method), `get_last_analysis_state` (method), `get_cached_risk_assessment` (method), `cache_risk_assessment` (method), … (+24 more) |
| 40 | 1 | `__init__` (module) |
| 41 | 6 | `set_name` (method), `get_name` (method), `execute` (method), `__init__` (method), `BaseTool` (class), … (+1 more) |
| 42 | 7 | `fetch_issues` (method), `fetch_pull_requests` (method), `fetch_commit_data` (method), `get_repo` (method), `__init__` (method), … (+2 more) |
| 43 | 4 | `get_commit_summary` (function), `filter_commits_by_author` (function), `format_commit_history` (function), `history_tools` (module) |
| 44 | 4 | `calculate_commit_statistics` (function), `extract_commit_data` (function), `format_commit_message` (function), `helpers` (module) |

---
## Recommendations Summary

5. **Monitor chokepoint `temporal_scip_service`** – This node has the highest betweenness centrality (367066.9843); failures cascade widely.

---
*Report generated by Portcullis Code Analysis Engine.*
