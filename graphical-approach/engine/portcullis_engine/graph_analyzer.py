"""Graph analysis module – runs MAGE algorithms on the Memgraph graph.

Executes betweenness centrality, PageRank, community detection (Louvain),
degree centrality, cycle detection, and graph_analyzer to produce
structured analysis results consumed by the report writer.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from neo4j import GraphDatabase, Driver  # type: ignore[import-untyped]

logger = logging.getLogger(__name__)


def _sanitize_mage_value(value: Any) -> Any:
    """Clean MAGE graph_analyzer values for report display.

    Memgraph serialises ``mgp.Vertex`` objects to their ``repr()``
    before sending them over Bolt, so they arrive as strings like
    ``[(<mgp.Vertex object at 0x…>, 52), …]``.  Detect these and
    replace them so CTO-facing reports never show implementation
    internals.
    """
    if isinstance(value, str) and "<mgp.Vertex object" in value:
        return "(see Degree Centrality table)"
    return value


# ---------------------------------------------------------------------------
# Result data classes
# ---------------------------------------------------------------------------

@dataclass
class CentralityResult:
    """A single node's centrality score."""

    qualified_name: str
    name: str
    kind: str
    file_path: str
    score: float


@dataclass
class CommunityResult:
    """A node's community assignment."""

    qualified_name: str
    name: str
    kind: str
    file_path: str
    community_id: int


@dataclass
class CycleInfo:
    """Information about a detected cycle in the graph."""

    nodes: List[str]  # qualified names of nodes in the cycle


@dataclass
class ArchitecturalDriftInfo:
    """A cross-community edge that may indicate architectural drift."""

    source_name: str
    source_community: int
    source_kind: str
    target_name: str
    target_community: int
    target_kind: str
    edge_type: str


@dataclass
class AnalysisResults:
    """Aggregated analysis output."""

    # Graph statistics
    node_count: int = 0
    edge_count: int = 0
    module_count: int = 0
    class_count: int = 0
    function_count: int = 0
    method_count: int = 0
    test_node_count: int = 0

    # Centrality
    betweenness_centrality: List[CentralityResult] = field(default_factory=list)
    pagerank: List[CentralityResult] = field(default_factory=list)
    degree_centrality: List[CentralityResult] = field(default_factory=list)

    # Communities
    communities: List[CommunityResult] = field(default_factory=list)
    community_count: int = 0
    community_sizes: Dict[int, int] = field(default_factory=dict)

    # Structural
    cycles: List[CycleInfo] = field(default_factory=list)
    architectural_drift: List[ArchitecturalDriftInfo] = field(default_factory=list)

    # High-level graph properties
    graph_properties: Dict[str, Any] = field(default_factory=dict)

    # Hub nodes (high in-degree)
    hub_nodes: List[CentralityResult] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Analyzer
# ---------------------------------------------------------------------------

class GraphAnalyzer:
    """Execute MAGE graph algorithms on the Memgraph instance."""

    def __init__(self, bolt_uri: str) -> None:
        self._driver: Driver = GraphDatabase.driver(bolt_uri, auth=("", ""))

    def close(self) -> None:
        self._driver.close()

    def run_full_analysis(self) -> AnalysisResults:
        """Run every analysis pass and return aggregated results."""
        results = AnalysisResults()

        # 1. Basic stats
        self._collect_stats(results)
        logger.info(
            "Graph stats: %d nodes, %d edges (%d modules, %d classes, %d functions, %d methods)",
            results.node_count,
            results.edge_count,
            results.module_count,
            results.class_count,
            results.function_count,
            results.method_count,
        )

        if results.node_count == 0:
            logger.warning("Empty graph – skipping analysis.")
            return results

        # 2. Centrality algorithms
        self._run_betweenness_centrality(results)
        self._run_pagerank(results)
        self._run_degree_centrality(results)

        # 3. Community detection
        self._run_community_detection(results)

        # 4. Cycle detection
        self._run_cycle_detection(results)

        # 5. Architectural-drift detection (cross-community edges)
        self._detect_architectural_drift(results)

        # 6. Hub-node detection
        self._detect_hub_nodes(results)

        # 7. Graph analyzer properties
        self._run_graph_analyzer(results)

        return results

    # ------------------------------------------------------------------
    # 1. Basic stats
    # ------------------------------------------------------------------

    def _collect_stats(self, results: AnalysisResults) -> None:
        with self._driver.session() as s:
            results.node_count = s.run("MATCH (n) RETURN count(n) AS c").single()["c"]
            results.edge_count = s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
            results.module_count = s.run("MATCH (n:Module) RETURN count(n) AS c").single()["c"]
            results.class_count = s.run("MATCH (n:Class) RETURN count(n) AS c").single()["c"]
            results.function_count = s.run("MATCH (n:Function) RETURN count(n) AS c").single()["c"]
            results.method_count = s.run("MATCH (n:Method) RETURN count(n) AS c").single()["c"]
            results.test_node_count = s.run(
                "MATCH (n) WHERE n.is_test = true RETURN count(n) AS c"
            ).single()["c"]

    # ------------------------------------------------------------------
    # 2. Betweenness centrality
    # ------------------------------------------------------------------

    def _run_betweenness_centrality(self, results: AnalysisResults) -> None:
        """Use MAGE betweenness_centrality.get() procedure."""
        query = """
        CALL betweenness_centrality.get(FALSE, FALSE)
        YIELD node, betweenness_centrality
        WITH node, betweenness_centrality
        WHERE NOT node:External AND node.is_test = false
        RETURN node.qualified_name AS qname,
               node.name AS name,
               node.kind AS kind,
               node.file_path AS file_path,
               betweenness_centrality AS score
        ORDER BY score DESC
        LIMIT 30
        """
        try:
            with self._driver.session() as s:
                for rec in s.run(query):
                    results.betweenness_centrality.append(
                        CentralityResult(
                            qualified_name=rec["qname"],
                            name=rec["name"],
                            kind=rec["kind"],
                            file_path=rec["file_path"],
                            score=rec["score"],
                        )
                    )
            logger.info("Betweenness centrality: %d results", len(results.betweenness_centrality))
        except Exception as exc:
            logger.warning("Betweenness centrality failed (MAGE may not be loaded): %s", exc)
            self._fallback_betweenness(results)

    def _fallback_betweenness(self, results: AnalysisResults) -> None:
        """Approximate betweenness by counting shortest-path intermediaries
        using plain Cypher (works without MAGE)."""
        query = """
        MATCH (n)
        WHERE NOT n:External AND n.is_test = false
        OPTIONAL MATCH (n)<-[r]-()
        WITH n, count(r) AS in_deg
        OPTIONAL MATCH (n)-[r2]->()
        WITH n, in_deg, count(r2) AS out_deg
        RETURN n.qualified_name AS qname,
               n.name AS name,
               n.kind AS kind,
               n.file_path AS file_path,
               toFloat(in_deg * out_deg) AS score
        ORDER BY score DESC
        LIMIT 30
        """
        try:
            with self._driver.session() as s:
                for rec in s.run(query):
                    results.betweenness_centrality.append(
                        CentralityResult(
                            qualified_name=rec["qname"],
                            name=rec["name"],
                            kind=rec["kind"],
                            file_path=rec["file_path"],
                            score=rec["score"],
                        )
                    )
        except Exception as exc:
            logger.warning("Fallback betweenness also failed: %s", exc)

    # ------------------------------------------------------------------
    # 3. PageRank
    # ------------------------------------------------------------------

    def _run_pagerank(self, results: AnalysisResults) -> None:
        query = """
        CALL pagerank.get()
        YIELD node, rank
        WITH node, rank
        WHERE NOT node:External AND node.is_test = false
        RETURN node.qualified_name AS qname,
               node.name AS name,
               node.kind AS kind,
               node.file_path AS file_path,
               rank AS score
        ORDER BY score DESC
        LIMIT 30
        """
        try:
            with self._driver.session() as s:
                for rec in s.run(query):
                    results.pagerank.append(
                        CentralityResult(
                            qualified_name=rec["qname"],
                            name=rec["name"],
                            kind=rec["kind"],
                            file_path=rec["file_path"],
                            score=rec["score"],
                        )
                    )
            logger.info("PageRank: %d results", len(results.pagerank))
        except Exception as exc:
            logger.warning("PageRank failed: %s", exc)

    # ------------------------------------------------------------------
    # 4. Degree centrality
    # ------------------------------------------------------------------

    def _run_degree_centrality(self, results: AnalysisResults) -> None:
        query = """
        CALL degree_centrality.get("in")
        YIELD node, degree
        WITH node, degree
        WHERE NOT node:External AND node.is_test = false
        RETURN node.qualified_name AS qname,
               node.name AS name,
               node.kind AS kind,
               node.file_path AS file_path,
               degree AS score
        ORDER BY score DESC
        LIMIT 30
        """
        try:
            with self._driver.session() as s:
                for rec in s.run(query):
                    results.degree_centrality.append(
                        CentralityResult(
                            qualified_name=rec["qname"],
                            name=rec["name"],
                            kind=rec["kind"],
                            file_path=rec["file_path"],
                            score=rec["score"],
                        )
                    )
            logger.info("Degree centrality: %d results", len(results.degree_centrality))
        except Exception as exc:
            logger.warning("Degree centrality failed: %s", exc)
            self._fallback_degree(results)

    def _fallback_degree(self, results: AnalysisResults) -> None:
        query = """
        MATCH (n)
        WHERE NOT n:External AND n.is_test = false
        OPTIONAL MATCH (n)-[r]-()
        WITH n, count(r) AS deg
        RETURN n.qualified_name AS qname,
               n.name AS name,
               n.kind AS kind,
               n.file_path AS file_path,
               toFloat(deg) AS score
        ORDER BY score DESC
        LIMIT 30
        """
        try:
            with self._driver.session() as s:
                for rec in s.run(query):
                    results.degree_centrality.append(
                        CentralityResult(
                            qualified_name=rec["qname"],
                            name=rec["name"],
                            kind=rec["kind"],
                            file_path=rec["file_path"],
                            score=rec["score"],
                        )
                    )
        except Exception as exc:
            logger.warning("Fallback degree centrality failed: %s", exc)

    # ------------------------------------------------------------------
    # 5. Community detection (Louvain)
    # ------------------------------------------------------------------

    def _run_community_detection(self, results: AnalysisResults) -> None:
        query = """
        CALL community_detection.get()
        YIELD node, community_id
        WITH node, community_id
        WHERE NOT node:External AND node.is_test = false
        RETURN node.qualified_name AS qname,
               node.name AS name,
               node.kind AS kind,
               node.file_path AS file_path,
               community_id
        """
        try:
            with self._driver.session() as s:
                for rec in s.run(query):
                    cid = rec["community_id"]
                    results.communities.append(
                        CommunityResult(
                            qualified_name=rec["qname"],
                            name=rec["name"],
                            kind=rec["kind"],
                            file_path=rec["file_path"],
                            community_id=cid,
                        )
                    )
                    results.community_sizes[cid] = results.community_sizes.get(cid, 0) + 1

            results.community_count = len(results.community_sizes)
            logger.info("Community detection: %d communities", results.community_count)
        except Exception as exc:
            logger.warning("Community detection failed: %s", exc)
            self._fallback_communities(results)

    def _fallback_communities(self, results: AnalysisResults) -> None:
        """Assign communities by top-level module (file-based heuristic)."""
        query = """
        MATCH (n)
        WHERE NOT n:External AND n.is_test = false
        RETURN n.qualified_name AS qname,
               n.name AS name,
               n.kind AS kind,
               n.file_path AS file_path
        """
        try:
            community_map: Dict[str, int] = {}
            next_id = 0
            with self._driver.session() as s:
                for rec in s.run(query):
                    fp = rec["file_path"] or ""
                    top_module = fp.split("/")[0] if "/" in fp else fp
                    if top_module not in community_map:
                        community_map[top_module] = next_id
                        next_id += 1
                    cid = community_map[top_module]
                    results.communities.append(
                        CommunityResult(
                            qualified_name=rec["qname"],
                            name=rec["name"],
                            kind=rec["kind"],
                            file_path=rec["file_path"],
                            community_id=cid,
                        )
                    )
                    results.community_sizes[cid] = results.community_sizes.get(cid, 0) + 1
            results.community_count = len(results.community_sizes)
        except Exception as exc:
            logger.warning("Fallback community detection also failed: %s", exc)

    # ------------------------------------------------------------------
    # 6. Cycle detection
    # ------------------------------------------------------------------

    def _run_cycle_detection(self, results: AnalysisResults) -> None:
        """Detect cycles using Cypher path matching.

        MAGE cycles.get() enumerates all elementary circuits (NP-hard) and
        blocks server-side with no way to time it out, so we skip it and go
        straight to a bounded Cypher query for short import cycles.
        """

        # Cypher-only fallback: detect short import cycles (length 2-4)
        query_cypher = """
        MATCH path = (a)-[:IMPORTS*2..4]->(a)
        WHERE NOT a:External
        RETURN [n IN nodes(path) | n.qualified_name] AS cycle_nodes
        LIMIT 20
        """
        try:
            with self._driver.session() as s:
                seen: set[tuple[str, ...]] = set()
                for rec in s.run(query_cypher):
                    cycle_qnames = rec["cycle_nodes"]
                    key = tuple(sorted(set(cycle_qnames)))
                    if key not in seen:
                        seen.add(key)
                        results.cycles.append(CycleInfo(nodes=cycle_qnames))
            logger.info("Cycle detection (fallback): %d cycles found", len(results.cycles))
        except Exception as exc:
            logger.warning("Cycle detection failed: %s", exc)

    # ------------------------------------------------------------------
    # 7. Architectural-drift detection
    # ------------------------------------------------------------------

    def _detect_architectural_drift(self, results: AnalysisResults) -> None:
        """Find edges that cross community boundaries – potential drift."""
        if not results.communities:
            return

        # Build node → community map
        node_community: Dict[str, int] = {}
        node_kind: Dict[str, str] = {}
        for c in results.communities:
            node_community[c.qualified_name] = c.community_id
            node_kind[c.qualified_name] = c.kind

        query = """
        MATCH (a)-[r]->(b)
        WHERE NOT a:External AND NOT b:External
              AND a.is_test = false AND b.is_test = false
        RETURN a.qualified_name AS src, b.qualified_name AS tgt, type(r) AS rel_type
        """
        try:
            with self._driver.session() as s:
                for rec in s.run(query):
                    src = rec["src"]
                    tgt = rec["tgt"]
                    src_comm = node_community.get(src)
                    tgt_comm = node_community.get(tgt)
                    if src_comm is not None and tgt_comm is not None and src_comm != tgt_comm:
                        # Skip CONTAINS edges (they're structural, not drift)
                        if rec["rel_type"] == "CONTAINS":
                            continue
                        results.architectural_drift.append(
                            ArchitecturalDriftInfo(
                                source_name=src,
                                source_community=src_comm,
                                source_kind=node_kind.get(src, "UNKNOWN"),
                                target_name=tgt,
                                target_community=tgt_comm,
                                target_kind=node_kind.get(tgt, "UNKNOWN"),
                                edge_type=rec["rel_type"],
                            )
                        )
            logger.info("Architectural drift: %d cross-community edges", len(results.architectural_drift))
        except Exception as exc:
            logger.warning("Architectural drift detection failed: %s", exc)

    # ------------------------------------------------------------------
    # 8. Hub node detection
    # ------------------------------------------------------------------

    def _detect_hub_nodes(self, results: AnalysisResults) -> None:
        """Find nodes with exceptionally high in-degree (potential blast-radius risks)."""
        query = """
        MATCH (n)<-[r]-()
        WHERE NOT n:External AND n.is_test = false
        WITH n, count(r) AS in_degree
        WHERE in_degree > 3
        RETURN n.qualified_name AS qname,
               n.name AS name,
               n.kind AS kind,
               n.file_path AS file_path,
               toFloat(in_degree) AS score
        ORDER BY in_degree DESC
        LIMIT 20
        """
        try:
            with self._driver.session() as s:
                for rec in s.run(query):
                    results.hub_nodes.append(
                        CentralityResult(
                            qualified_name=rec["qname"],
                            name=rec["name"],
                            kind=rec["kind"],
                            file_path=rec["file_path"],
                            score=rec["score"],
                        )
                    )
            logger.info("Hub nodes: %d high-dependency nodes", len(results.hub_nodes))
        except Exception as exc:
            logger.warning("Hub node detection failed: %s", exc)

    # ------------------------------------------------------------------
    # 9. Graph analyzer (MAGE)
    # ------------------------------------------------------------------

    def _run_graph_analyzer(self, results: AnalysisResults) -> None:
        """Run MAGE graph_analyzer for general graph properties."""
        query = """
        CALL graph_analyzer.analyze() YIELD name, value
        RETURN name, value
        """
        try:
            with self._driver.session() as s:
                for rec in s.run(query):
                    results.graph_properties[rec["name"]] = _sanitize_mage_value(
                        rec["value"]
                    )
            logger.info("Graph analyzer: %d properties", len(results.graph_properties))
        except Exception as exc:
            logger.debug("graph_analyzer not available: %s", exc)
