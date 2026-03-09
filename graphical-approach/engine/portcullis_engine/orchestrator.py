"""Engine orchestrator – the central pipeline that ties every stage together.

Sequence:

1.  Parse source code with Tree-sitter and SCIP.
2.  Start Memgraph (Docker container).
3.  Ingest parsed data into the graph.
4.  Create a snapshot.
5.  Run analysis algorithms.
6.  Write Markdown report.
6b. Export enriched graph to CSV.
7.  Ontology check — generate via LLM if missing.
8.  Ontology evaluation — classify nodes and evaluate rules.
9.  LLM report synthesis — governance-focused markdown report.
10. Cleanup.
"""

from __future__ import annotations

import logging
import os
import shutil
import sys
from pathlib import Path
from typing import Optional

from portcullis_engine.docker_manager import MemgraphManager
from portcullis_engine.git_utils import (
    checkout_branch,
    clone_repo,
    get_current_branch,
    get_repo_name,
    resolve_branch,
)
from portcullis_engine.graph_analyzer import GraphAnalyzer
from portcullis_engine.graph_ingester import GraphIngester
from portcullis_engine.report_writer import write_report
from portcullis_engine.scip_parser import SCIPParser
from portcullis_engine.tree_sitter_parser import TreeSitterParser

logger = logging.getLogger(__name__)


class EngineOrchestrator:
    """Coordinate the end-to-end code analysis pipeline."""

    def __init__(
        self,
        *,
        repo_path: Optional[Path] = None,
        github_repo: Optional[str] = None,
        branch: Optional[str] = None,
        memgraph_port: int = 7687,
        output_path: Path = Path("portcullis_report.md"),
        keep_container: bool = False,
        auto_approve: bool = False,
    ) -> None:
        self.repo_path = repo_path
        self.github_repo = github_repo
        self.branch = branch
        self.memgraph_port = memgraph_port
        self.output_path = output_path.resolve()
        self.keep_container = keep_container
        self.auto_approve = auto_approve

        self._memgraph = MemgraphManager(bolt_port=memgraph_port)
        self._cloned_dir: Optional[Path] = None  # track for cleanup

    # ------------------------------------------------------------------
    # Main entry
    # ------------------------------------------------------------------

    def run(self) -> Path:
        """Execute the full pipeline and return the path to the report."""

        # ── Step 0: Resolve the repository ─────────────────────────────
        repo = self._resolve_repo()
        branch = resolve_branch(repo, self.branch)
        repo_name = (
            self.github_repo
            if self.github_repo
            else get_repo_name(repo)
        )
        current = get_current_branch(repo)
        if current != branch:
            logger.info("Checking out branch %s …", branch)
            checkout_branch(repo, branch)

        logger.info("Analysing %s @ %s", repo_name, branch)

        report_path = self.output_path  # default in case of early failure

        # ── Step 1: Parse with Tree-sitter and SCIP ───────────────────
        logger.info("── Step 1/6: Parsing source code ──")
        ts_parser = TreeSitterParser()
        code_nodes, import_nodes = ts_parser.parse_directory(repo, repo)
        logger.info(
            "Tree-sitter: %d code nodes, %d import records",
            len(code_nodes),
            len(import_nodes),
        )

        scip = SCIPParser(repo)
        scip_available = scip.run_indexer()
        scip_symbols, scip_occurrences, scip_rels = [], [], []
        if scip_available:
            scip_symbols, scip_occurrences, scip_rels = scip.parse_index()

        # ── Step 2: Start Memgraph ────────────────────────────────────
        logger.info("── Step 2/6: Starting Memgraph ──")
        self._memgraph.start()

        try:
            # ── Step 3: Ingest data ───────────────────────────────────
            logger.info("── Step 3/6: Ingesting into graph ──")
            ingester = GraphIngester(self._memgraph.bolt_uri)

            try:
                ingester.wipe_graph()
                ingester.setup_schema()
                ingester.ingest_code_nodes(code_nodes)
                ingester.ingest_containment_edges(code_nodes)
                ingester.ingest_import_edges(import_nodes)
                ingester.ingest_inheritance_edges(code_nodes, import_nodes)

                if scip_available:
                    ingester.enrich_nodes_with_scip(
                        code_nodes, scip_symbols, scip_occurrences,
                        repo_root=str(repo),
                    )
                    ingester.ingest_scip_relationships(scip_rels)
                    ingester.create_enriched_reference_edges(
                        scip_occurrences,
                        code_nodes=code_nodes,
                        repo_root=str(repo),
                        import_nodes=import_nodes,
                    )

                stats = ingester.get_stats()
                logger.info("Graph: %d nodes, %d edges", stats["nodes"], stats["edges"])

                # ── Step 4: Snapshot ──────────────────────────────────
                logger.info("── Step 4/6: Creating snapshot ──")
                ingester.create_snapshot()
            finally:
                ingester.close()

            # ── Step 5: Run analysis ─────────────────────────────────
            logger.info("── Step 5/6: Running analysis ──")
            analyzer = GraphAnalyzer(self._memgraph.bolt_uri)
            try:
                results = analyzer.run_full_analysis()
            finally:
                analyzer.close()

            # ── Step 6: Write report ─────────────────────────────────
            logger.info("── Step 6/6: Writing report ──")
            report_path = write_report(
                results=results,
                output_path=self.output_path,
                repo_name=repo_name,
                branch=branch,
            )

            # ── Step 6b: Export enriched graph to CSV ────────────────
            logger.info("── Exporting enriched graph to CSV ──")
            csv_dir = self.output_path.parent
            try:
                from export_graph import export_from_bolt
                n_csv, e_csv = export_from_bolt(self._memgraph.bolt_uri, csv_dir)
                logger.info(
                    "Exported %d nodes, %d edges to %s",
                    n_csv, e_csv, csv_dir,
                )
            except Exception as exc:
                logger.warning("CSV export failed (non-critical): %s", exc)

            # ── Step 7: Ontology check ────────────────────────────────
            ontology_path = repo / "portcullis.ontology.yaml"

            if not ontology_path.exists():
                api_key = os.environ.get("ANTHROPIC_API_KEY")
                if api_key:
                    logger.info("── Step 7: No ontology config — generating proposal ──")
                    try:
                        from portcullis_engine.llm.ontology_generator import generate_ontology
                        generate_ontology(
                            str(repo),
                            auto_approve=self.auto_approve,
                        )
                    except SystemExit:
                        # User chose "n" at interactive prompt
                        return ontology_path
                    except Exception as exc:
                        logger.error("Ontology generation failed: %s", exc)
                        return report_path
                else:
                    logger.warning(
                        "No portcullis.ontology.yaml found and ANTHROPIC_API_KEY "
                        "not set. Skipping ontology evaluation."
                    )
                    return report_path

            # ── Step 8: Ontology evaluation ───────────────────────────
            logger.info("── Step 8: Running ontology evaluation ──")
            ontology_results = None
            try:
                from ontology.loader import load_config, load_nodes, load_edges
                from ontology.classifier import classify_nodes, build_node_lookup
                from ontology.rules import evaluate
                from ontology.report import (
                    generate_report as onto_report,
                    _coupling_matrix,
                    _violation_summary,
                    _layer_distribution,
                )
                from ontology.schema import DEPENDENCY_EDGE_TYPES

                config = load_config(ontology_path)
                onto_nodes = load_nodes(csv_dir / "nodes.csv")
                onto_edges = load_edges(csv_dir / "edges.csv")
                classified = classify_nodes(onto_nodes, config)
                lookup = build_node_lookup(classified)
                violations = evaluate(onto_edges, lookup, config)
                dep_edges = [
                    e for e in onto_edges if e.edge_type in DEPENDENCY_EDGE_TYPES
                ]
                matrix = _coupling_matrix(dep_edges, lookup)
                vs = _violation_summary(violations)
                layer_dist = dict(_layer_distribution(classified))

                # Print raw ontology report to stderr
                raw_text = onto_report(
                    classified, onto_edges, violations, format="text",
                )
                print(raw_text, file=sys.stderr)

                # Save ontology JSON
                raw_json = onto_report(
                    classified, onto_edges, violations, format="json",
                )
                json_path = csv_dir / "ontology_report.json"
                json_path.write_text(raw_json)
                logger.info("Ontology report saved to %s", json_path)

                # Compute zero cells
                governance_layers = sorted(
                    set(layer_dist.keys()) - {"external", "unclassified"}
                )
                zero_cells = [
                    (sl, tl)
                    for sl in governance_layers
                    for tl in governance_layers
                    if sl != tl and matrix.get((sl, tl), 0) == 0
                ]

                ontology_results = {
                    "config": config,
                    "classified": classified,
                    "violations": violations,
                    "dep_edges": dep_edges,
                    "matrix": matrix,
                    "vs": vs,
                    "layer_dist": layer_dist,
                    "zero_cells": zero_cells,
                }
            except Exception as exc:
                logger.warning("Ontology evaluation failed (non-critical): %s", exc)

            # ── Step 9: LLM report synthesis ──────────────────────────
            if ontology_results and os.environ.get("ANTHROPIC_API_KEY"):
                logger.info("── Step 9: Synthesizing LLM report ──")
                try:
                    from portcullis_engine.llm.report_generator import (
                        generate_report as llm_report,
                    )

                    or_ = ontology_results
                    violation_dicts = [
                        {
                            "source_name": v.source_name,
                            "target_name": v.target_name,
                            "edge_type": v.edge_type,
                            "source_layer": v.source_layer,
                            "target_layer": v.target_layer,
                            "severity": v.severity,
                            "line": v.line,
                            "message": v.message,
                        }
                        for v in or_["violations"]
                    ]

                    clean_count = len(or_["dep_edges"]) - or_["vs"]["total"]
                    clean_rate = (
                        round(clean_count / len(or_["dep_edges"]) * 100, 1)
                        if or_["dep_edges"]
                        else 100.0
                    )

                    # Optional graph context from Step 5
                    graph_context = None
                    if results:
                        top_centrality = [
                            entry.name
                            for entry in (results.betweenness_centrality or [])[:10]
                        ]
                        graph_context = {
                            "high_centrality_nodes": top_centrality,
                            "community_count": len(results.communities or []),
                            "cross_community_edges": len(
                                results.architectural_drift or []
                            ),
                        }

                    llm_report(
                        project_name=or_["config"].project,
                        violations=violation_dicts,
                        coupling_matrix=or_["matrix"],
                        metrics={
                            "total_nodes": len(or_["classified"]),
                            "classified_nodes": len(
                                [n for n in or_["classified"] if n.layer != "unclassified"]
                            ),
                            "enriched_edges": len(or_["dep_edges"]),
                            "clean_rate": clean_rate,
                        },
                        zero_cells=or_["zero_cells"],
                        layer_distribution=or_["layer_dist"],
                        graph_context=graph_context,
                        output_path=str(csv_dir / "portcullis_llm_report.md"),
                    )
                    logger.info(
                        "LLM report written to %s",
                        csv_dir / "portcullis_llm_report.md",
                    )
                except Exception as exc:
                    logger.warning(
                        "LLM report synthesis failed (non-critical): %s", exc,
                    )
            elif ontology_results:
                logger.info(
                    "ANTHROPIC_API_KEY not set — raw ontology JSON saved, "
                    "skipping LLM report."
                )

        finally:
            # ── Step 7: Tear down ────────────────────────────────────
            if not self.keep_container:
                logger.info("── Cleanup: Destroying Memgraph container ──")
                self._memgraph.stop()
            else:
                logger.info(
                    "Keeping Memgraph container %s (--keep-container).",
                    self._memgraph.container_name,
                )

            # Clean up cloned directory
            if self._cloned_dir and self._cloned_dir.exists():
                shutil.rmtree(self._cloned_dir, ignore_errors=True)

        return report_path

    def cleanup(self) -> None:
        """Best-effort cleanup on failure / interrupt."""
        try:
            self._memgraph.stop()
        except Exception:
            pass
        if self._cloned_dir and self._cloned_dir.exists():
            shutil.rmtree(self._cloned_dir, ignore_errors=True)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _resolve_repo(self) -> Path:
        """Return the path to the repository to analyse."""
        if self.repo_path:
            return self.repo_path.resolve()

        if self.github_repo:
            dest = clone_repo(self.github_repo, branch=self.branch)
            self._cloned_dir = dest
            return dest

        raise ValueError(
            "No repository specified. Pass --repo, --local, or run from inside a Git repo."
        )
