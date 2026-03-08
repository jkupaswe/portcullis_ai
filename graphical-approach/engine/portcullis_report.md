# Portcullis Code Analysis Report

**Repository:** `portcullis-ai-inc/portcullis_ai`  
**Branch:** `claude/export-memgraph-data-7MTFw`  
**Generated:** 2026-03-03 02:33 UTC

---
## Executive Summary

The knowledge graph contains **526** nodes and **1160** edges.  The codebase is composed of **122** modules, **67** classes, **68** top-level functions, and **269** methods.

Of these, **276** nodes are test-related and are excluded from centrality / community analysis summaries below.

Community detection identified **3** architectural communities (module clusters), suggesting a well-modularised codebase.

**7** cross-community edge(s) were found that may indicate architectural drift.

---
## Graph Properties

| Property | Value |
|----------|-------|
| Average degree | 2.20532319391635 |
| Is DAG | True |
| Is biconnected | False |
| Is bipartite | False |
| Is eulerian | False |
| Is forest | False |
| Is planar | False |
| Is strongly connected | False |
| Is tree | False |
| Is weakly connected | False |
| Number of articulation points | 50 |
| Number of bridges | 108 |
| Number of edges | 1160 |
| Number of nodes | 526 |
| Number of strongly connected components | 526 |
| Number of weakly connected components | 6 |
| Self loops | 0 |
| Sorted nodes degree | [(<mgp.Vertex object at 0x7eb19d8f96c0>, 48), (<mgp.Vertex object at 0x7eb19d8fabf0>, 34), (<mgp.Vertex object at 0x7eb19d8f9f90>, 34), (<mgp.Vertex object at 0x7eb19d8fad40>, 32), (<mgp.Vertex object at 0x7eb19d8bde70>, 29), (<mgp.Vertex object at 0x7eb19d8f90c0>, 28), (<mgp.Vertex object at 0x7eb19d8fb0a0>, 26), (<mgp.Vertex object at 0x7eb19d8fbfa0>, 23), (<mgp.Vertex object at 0x7eb19d8fabc0>, 23), (<mgp.Vertex object at 0x7eb19d8f9840>, 22)] |

---
## Betweenness Centrality (Top 15)

Nodes that sit on many shortest paths between other nodes.  Modifications to these nodes carry the highest **blast radius** – a failure here can disconnect major subsystems.

| Rank | Name | Kind | File | Score |
|------|------|------|------|-------|
| 1 | `TreeSitterParser` | CLASS | `portcullis_engine/tree_sitter_parser.py` | 512.000000 |
| 2 | `SCIPParser` | CLASS | `portcullis_engine/scip_parser.py` | 105.000000 |
| 3 | `parse_file` | METHOD | `portcullis_engine/tree_sitter_parser.py` | 96.000000 |
| 4 | `MemgraphManager` | CLASS | `portcullis_engine/docker_manager.py` | 66.000000 |
| 5 | `run` | METHOD | `portcullis_engine/orchestrator.py` | 64.000000 |
| 6 | `resolve_edge_type` | FUNCTION | `portcullis_engine/enrichment/syntactic_context_classifier.py` | 64.000000 |
| 7 | `generate_report` | FUNCTION | `ontology/report.py` | 51.000000 |
| 8 | `evaluate` | FUNCTION | `ontology/rules.py` | 51.000000 |
| 9 | `GraphAnalyzer` | CLASS | `portcullis_engine/graph_analyzer.py` | 45.000000 |
| 10 | `classify_syntactic_context` | FUNCTION | `portcullis_engine/enrichment/syntactic_context_classifier.py` | 42.000000 |
| 11 | `GraphIngester` | CLASS | `portcullis_engine/graph_ingester.py` | 42.000000 |
| 12 | `create_enriched_reference_edges` | METHOD | `portcullis_engine/graph_ingester.py` | 38.000000 |
| 13 | `EngineOrchestrator` | CLASS | `portcullis_engine/orchestrator.py` | 36.000000 |
| 14 | `determine_symbol_type` | FUNCTION | `portcullis_engine/enrichment/scip_symbol_utils.py` | 33.000000 |
| 15 | `SyntacticContext` | CLASS | `portcullis_engine/enrichment/syntactic_context_classifier.py` | 31.000000 |

> **Recommendation:** `TreeSitterParser` (class in `portcullis_engine/tree_sitter_parser.py`) is the most critical bridge in the codebase.  Any change should require senior review and comprehensive test coverage.

---
## Degree Centrality (Top 15)

The total number of incoming and outgoing dependency edges for each node.

| Rank | Name | Kind | File | Score |
|------|------|------|------|-------|
| 1 | `TreeSitterParser` | CLASS | `portcullis_engine/tree_sitter_parser.py` | 48.000000 |
| 2 | `resolve_edge_type` | FUNCTION | `portcullis_engine/enrichment/syntactic_context_classifier.py` | 34.000000 |
| 3 | `run` | METHOD | `portcullis_engine/orchestrator.py` | 34.000000 |
| 4 | `SyntacticContext` | CLASS | `portcullis_engine/enrichment/syntactic_context_classifier.py` | 32.000000 |
| 5 | `parse_file` | METHOD | `portcullis_engine/tree_sitter_parser.py` | 28.000000 |
| 6 | `syntactic_context_classifier` | MODULE | `portcullis_engine/enrichment/syntactic_context_classifier.py` | 26.000000 |
| 7 | `EdgeType` | CLASS | `portcullis_engine/enrichment/edge_types.py` | 23.000000 |
| 8 | `classify_syntactic_context` | FUNCTION | `portcullis_engine/enrichment/syntactic_context_classifier.py` | 23.000000 |
| 9 | `SCIPParser` | CLASS | `portcullis_engine/scip_parser.py` | 22.000000 |
| 10 | `create_enriched_reference_edges` | METHOD | `portcullis_engine/graph_ingester.py` | 21.000000 |
| 11 | `evaluate` | FUNCTION | `ontology/rules.py` | 20.000000 |
| 12 | `generate_report` | FUNCTION | `ontology/report.py` | 20.000000 |
| 13 | `SymbolType` | CLASS | `portcullis_engine/enrichment/scip_symbol_utils.py` | 19.000000 |
| 14 | `write_report` | FUNCTION | `portcullis_engine/report_writer.py` | 19.000000 |
| 15 | `GraphAnalyzer` | CLASS | `portcullis_engine/graph_analyzer.py` | 18.000000 |
---
## Hub Nodes (High In-Degree)

Nodes with an exceptionally high number of dependents.  These are core utilities or base classes that many other components rely on.

| Rank | Name | Kind | File | Score |
|------|------|------|------|-------|
| 1 | `TreeSitterParser` | CLASS | `portcullis_engine/tree_sitter_parser.py` | 32.000000 |
| 2 | `SyntacticContext` | CLASS | `portcullis_engine/enrichment/syntactic_context_classifier.py` | 31.000000 |
| 3 | `parse_file` | METHOD | `portcullis_engine/tree_sitter_parser.py` | 24.000000 |
| 4 | `EdgeType` | CLASS | `portcullis_engine/enrichment/edge_types.py` | 22.000000 |
| 5 | `SymbolType` | CLASS | `portcullis_engine/enrichment/scip_symbol_utils.py` | 18.000000 |
| 6 | `write_report` | FUNCTION | `portcullis_engine/report_writer.py` | 18.000000 |
| 7 | `generate_report` | FUNCTION | `ontology/report.py` | 17.000000 |
| 8 | `evaluate` | FUNCTION | `ontology/rules.py` | 17.000000 |
| 9 | `_text` | METHOD | `portcullis_engine/tree_sitter_parser.py` | 16.000000 |
| 10 | `SCIPParser` | CLASS | `portcullis_engine/scip_parser.py` | 15.000000 |
| 11 | `_match_layer` | FUNCTION | `ontology/classifier.py` | 15.000000 |
| 12 | `_find_child` | METHOD | `portcullis_engine/tree_sitter_parser.py` | 15.000000 |
| 13 | `_build_parser` | FUNCTION | `portcullis_engine/__main__.py` | 12.000000 |
| 14 | `_match_role` | FUNCTION | `ontology/classifier.py` | 12.000000 |
| 15 | `MemgraphManager` | CLASS | `portcullis_engine/docker_manager.py` | 11.000000 |
| 16 | `EngineOrchestrator` | CLASS | `portcullis_engine/orchestrator.py` | 9.000000 |
| 17 | `_centrality_table` | FUNCTION | `portcullis_engine/report_writer.py` | 8.000000 |
| 18 | `_relationship_kind` | METHOD | `portcullis_engine/scip_parser.py` | 8.000000 |
| 19 | `parse_directory` | METHOD | `portcullis_engine/tree_sitter_parser.py` | 7.000000 |
| 20 | `_short` | FUNCTION | `portcullis_engine/report_writer.py` | 7.000000 |

> **Recommendation:** Hub nodes are prime candidates for extensive unit testing and interface stability contracts.  Breaking changes to these nodes will cascade through the system.

---
## Architectural Communities

Community detection (Louvain modularity) groups nodes that are densely interconnected.  Each community roughly corresponds to an architectural module or bounded context.

| Community | Size | Sample Members |
|-----------|------|----------------|
| 0 | 4 | `export_graph` (module), `export_from_bolt` (function), `export_from_parse` (function), `main` (function) |
| 1 | 30 | `__init__` (module), `__main__` (module), `classifier` (module), `classify_nodes` (function), `build_node_lookup` (function), … (+25 more) |
| 2 | 137 | `__init__` (module), `__main__` (module), `_build_parser` (function), `main` (function), `docker_manager` (module), … (+132 more) |

---
## Architectural Drift Warnings

The following edges cross community boundaries.  While some cross-community communication is expected (e.g. via well-defined APIs), unexpected edges may indicate **layer violations** or **tight coupling**.

| Source | Community | → | Target | Community | Edge Type |
|--------|-----------|---|--------|-----------|-----------|
| `export_graph.export_from_parse` (FUNCTION) | 0 | → | `…cullis_engine.tree_sitter_parser.TreeSitterParser` (CLASS) | 2 | IMPORT |
| `export_graph.export_from_parse` (FUNCTION) | 0 | → | `portcullis_engine.scip_parser.SCIPParser` (CLASS) | 2 | IMPORT |
| `export_graph.export_from_parse` (FUNCTION) | 0 | → | `…cullis_engine.tree_sitter_parser.TreeSitterParser` (CLASS) | 2 | INSTANTIATION |
| `export_graph.export_from_parse` (FUNCTION) | 0 | → | `…ee_sitter_parser.TreeSitterParser.parse_directory` (METHOD) | 2 | CALL |
| `export_graph.export_from_parse` (FUNCTION) | 0 | → | `portcullis_engine.scip_parser.SCIPParser` (CLASS) | 2 | INSTANTIATION |
| `export_graph.export_from_parse` (FUNCTION) | 0 | → | `…tcullis_engine.scip_parser.SCIPParser.run_indexer` (METHOD) | 2 | CALL |
| `export_graph.export_from_parse` (FUNCTION) | 0 | → | `…tcullis_engine.scip_parser.SCIPParser.parse_index` (METHOD) | 2 | CALL |

> **Recommendation:** Review cross-community IMPORTS and REFERENCES edges.  Consider introducing facade modules or dependency-injection to enforce architectural boundaries.

---
## Recommendations Summary

1. **Protect hub nodes** – The top hub (`TreeSitterParser`) has 32 dependents.  Mandate tests + senior review.
3. **Address architectural drift** – 7 cross-community edges suggest layer violations.
5. **Monitor chokepoint `TreeSitterParser`** – This node has the highest betweenness centrality (512.0000); failures cascade widely.

---
*Report generated by Portcullis Code Analysis Engine.*
