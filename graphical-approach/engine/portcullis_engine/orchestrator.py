"""Engine orchestrator – the central pipeline that ties every stage together.

Sequence (mirrors engine_workflow.md):

1. Parse source code with Tree-sitter and SCIP.
2. Start Memgraph (Docker container).
3. Ingest parsed data into the graph.
4. Create a snapshot.
5. Run analysis algorithms.
6. Write Markdown report.
7. Destroy the container.
"""

from __future__ import annotations

import logging
import shutil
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
from portcullis_engine.enrichment import SymbolTableExtractor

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
    ) -> None:
        self.repo_path = repo_path
        self.github_repo = github_repo
        self.branch = branch
        self.memgraph_port = memgraph_port
        self.output_path = output_path.resolve()
        self.keep_container = keep_container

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

        # ── Pass 1.5: Extract import bindings ─────────────────────────
        logger.info("── Pass 1.5: Extracting import bindings ──")
        file_bindings = {}  # {file_path: {local_name: ImportBinding}}
        try:
            symbol_table = SymbolTableExtractor()
            for py_file in repo.rglob("*.py"):
                rel_path = str(py_file.relative_to(repo))
                bindings = symbol_table.extract_bindings_for_file(
                    rel_path, source_root=str(repo)
                )
                if bindings:
                    file_bindings[rel_path] = bindings

            if file_bindings:
                total_bindings = sum(len(b) for b in file_bindings.values())
                logger.info(
                    "Import bindings: %d bindings from %d files",
                    total_bindings, len(file_bindings),
                )
        except Exception as e:
            logger.warning("Import binding extraction failed: %s", e)
            file_bindings = {}

        # ── Step 2: Start Memgraph ────────────────────────────────────
        logger.info("── Step 2/6: Starting Memgraph ──")
        self._memgraph.start()

        try:
            # ── Step 3: Ingest data ───────────────────────────────────
            logger.info("── Step 3/6: Ingesting into graph ──")
            ingester = GraphIngester(self._memgraph.bolt_uri)

            try:
                ingester.setup_schema()
                ingester.ingest_code_nodes(code_nodes)
                ingester.ingest_containment_edges(code_nodes)
                ingester.ingest_import_edges(import_nodes)
                ingester.ingest_inheritance_edges(code_nodes)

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
                        file_bindings=file_bindings,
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
