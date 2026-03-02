"""Graph ingestion layer – pushes parsed code nodes into Memgraph.

Uses the Neo4j Python driver (compatible with Memgraph's Bolt endpoint)
to create nodes and edges in the graph database.

Graph Schema
------------
Node labels:
    :Module         — a Python file / package
    :Class          — a class definition
    :Function       — a top-level function
    :Method         — a method inside a class

Edge types:
    :CONTAINS       — parent → child containment  (Module→Class, Class→Method)
    :REFERENCES     — symbol occurrence → symbol definition (primary coupling signal;
                      captures calls, instantiations, attribute access, type refs)
    :IMPORTS        — module → external/stdlib module (dependency auditing;
                      targets are external stubs with no layer classification)
    :INHERITS       — class → base class
    :IMPLEMENTS     — class → interface / abstract class; method → overridden method
"""

from __future__ import annotations

import logging
from typing import Dict, List, Optional, Tuple

from neo4j import GraphDatabase, Driver, Session  # type: ignore[import-untyped]

from portcullis_engine.tree_sitter_parser import CodeNode, ImportNode
from portcullis_engine.scip_parser import SCIPSymbolInfo, SCIPOccurrence, SCIPRelationship

logger = logging.getLogger(__name__)

# Batch sizes for efficient ingestion
NODE_BATCH = 500
EDGE_BATCH = 500


class GraphIngester:
    """Push parsed data into Memgraph via the Bolt protocol."""

    def __init__(self, bolt_uri: str) -> None:
        self._driver: Driver = GraphDatabase.driver(bolt_uri, auth=("", ""))
        self._node_id_map: Dict[str, int] = {}  # qualified_name → internal id

    def close(self) -> None:
        self._driver.close()

    # ------------------------------------------------------------------
    # Schema setup
    # ------------------------------------------------------------------

    def setup_schema(self) -> None:
        """Create indexes and constraints for fast lookups."""
        queries = [
            "CREATE INDEX ON :Module(qualified_name);",
            "CREATE INDEX ON :Class(qualified_name);",
            "CREATE INDEX ON :Function(qualified_name);",
            "CREATE INDEX ON :Method(qualified_name);",
            "CREATE INDEX ON :Module(file_path);",
            "CREATE INDEX ON :Class(file_path);",
            "CREATE INDEX ON :Function(file_path);",
            "CREATE INDEX ON :Method(file_path);",
        ]
        with self._driver.session() as session:
            for q in queries:
                try:
                    session.run(q)
                except Exception as exc:
                    # Ignore if index already exists
                    logger.debug("Schema query skipped: %s (%s)", q, exc)

    # ------------------------------------------------------------------
    # Node ingestion
    # ------------------------------------------------------------------

    def ingest_code_nodes(self, nodes: List[CodeNode]) -> int:
        """Create graph nodes for every code entity.

        Returns the number of nodes created.
        """
        created = 0
        for i in range(0, len(nodes), NODE_BATCH):
            batch = nodes[i : i + NODE_BATCH]
            created += self._create_node_batch(batch)
        logger.info("Ingested %d code nodes into Memgraph.", created)
        return created

    def _create_node_batch(self, batch: List[CodeNode]) -> int:
        """UNWIND a batch of nodes into Memgraph."""
        records = []
        for n in batch:
            records.append(
                {
                    "kind": n.kind,
                    "name": n.name,
                    "qualified_name": n.qualified_name,
                    "file_path": n.file_path,
                    "start_line": n.start_line,
                    "end_line": n.end_line,
                    "start_col": n.start_col,
                    "end_col": n.end_col,
                    "docstring": (n.docstring or "")[:500],
                    "parameters": ",".join(n.parameters),
                    "return_type": n.return_type or "",
                    "base_classes": ",".join(n.base_classes),
                    "is_async": n.is_async,
                    "decorators": ",".join(n.decorators),
                    "scip_symbol": n.scip_symbol or "",
                    "is_test": n.is_test,
                }
            )

        query = """
        UNWIND $records AS r
        CALL {
            WITH r
            WITH r,
                 CASE r.kind
                     WHEN 'MODULE'   THEN ['Module']
                     WHEN 'CLASS'    THEN ['Class']
                     WHEN 'FUNCTION' THEN ['Function']
                     WHEN 'METHOD'   THEN ['Method']
                     ELSE ['Code']
                 END AS labels
            CREATE (n:Code {
                kind:           r.kind,
                name:           r.name,
                qualified_name: r.qualified_name,
                file_path:      r.file_path,
                start_line:     r.start_line,
                end_line:       r.end_line,
                start_col:      r.start_col,
                end_col:        r.end_col,
                docstring:      r.docstring,
                parameters:     r.parameters,
                return_type:    r.return_type,
                base_classes:   r.base_classes,
                is_async:       r.is_async,
                decorators:     r.decorators,
                scip_symbol:    r.scip_symbol,
                is_test:        r.is_test
            })
            RETURN n
        }
        RETURN count(*) AS cnt
        """

        # Memgraph's CALL subquery support varies; fall back to simple CREATE per label
        count = 0
        with self._driver.session() as session:
            for rec in records:
                label = {
                    "MODULE": "Module",
                    "CLASS": "Class",
                    "FUNCTION": "Function",
                    "METHOD": "Method",
                }.get(rec["kind"], "Code")

                create_q = f"""
                CREATE (n:{label} {{
                    kind:           $kind,
                    name:           $name,
                    qualified_name: $qualified_name,
                    file_path:      $file_path,
                    start_line:     $start_line,
                    end_line:       $end_line,
                    start_col:      $start_col,
                    end_col:        $end_col,
                    docstring:      $docstring,
                    parameters:     $parameters,
                    return_type:    $return_type,
                    base_classes:   $base_classes,
                    is_async:       $is_async,
                    decorators:     $decorators,
                    scip_symbol:    $scip_symbol,
                    is_test:        $is_test
                }})
                RETURN id(n) AS nid
                """
                result = session.run(create_q, rec)
                record = result.single()
                if record:
                    self._node_id_map[rec["qualified_name"]] = record["nid"]
                    count += 1
        return count

    # ------------------------------------------------------------------
    # Edge ingestion – containment
    # ------------------------------------------------------------------

    def ingest_containment_edges(self, nodes: List[CodeNode]) -> int:
        """Create CONTAINS edges based on qualified-name hierarchy."""
        count = 0
        with self._driver.session() as session:
            for node in nodes:
                if node.kind == "MODULE":
                    continue  # top level, no parent
                parent_qname = node.qualified_name.rsplit(".", 1)[0]
                if parent_qname and parent_qname in self._node_id_map:
                    q = """
                    MATCH (parent) WHERE id(parent) = $pid
                    MATCH (child) WHERE id(child) = $cid
                    CREATE (parent)-[:CONTAINS]->(child)
                    """
                    parent_id = self._node_id_map[parent_qname]
                    child_id = self._node_id_map.get(node.qualified_name)
                    if child_id is not None:
                        session.run(q, pid=parent_id, cid=child_id)
                        count += 1
        logger.info("Created %d CONTAINS edges.", count)
        return count

    # ------------------------------------------------------------------
    # Edge ingestion – imports
    # ------------------------------------------------------------------

    def ingest_import_edges(self, import_nodes: List[ImportNode]) -> int:
        """Create IMPORTS edges between modules."""
        count = 0
        with self._driver.session() as session:
            for imp in import_nodes:
                # Resolve the source module from the file path
                source_module = imp.file_path.replace("/", ".").replace("\\", ".")
                if source_module.endswith(".py"):
                    source_module = source_module[:-3]
                if source_module.endswith(".__init__"):
                    source_module = source_module[: -len(".__init__")]

                target_module = imp.module

                if source_module in self._node_id_map:
                    # Try to find target in existing nodes
                    target_id = self._node_id_map.get(target_module)
                    source_id = self._node_id_map[source_module]

                    if target_id is not None:
                        q = """
                        MATCH (src) WHERE id(src) = $sid
                        MATCH (tgt) WHERE id(tgt) = $tid
                        CREATE (src)-[:IMPORTS {names: $names}]->(tgt)
                        """
                        session.run(q, sid=source_id, tid=target_id, names=",".join(imp.names))
                        count += 1
                    else:
                        # Create a stub external module node and link to it
                        res = session.run(
                            """
                            CREATE (ext:Module:External {
                                kind: 'MODULE',
                                name: $name,
                                qualified_name: $qname,
                                file_path: '',
                                start_line: 0, end_line: 0,
                                start_col: 0, end_col: 0,
                                docstring: '',
                                parameters: '', return_type: '',
                                base_classes: '', is_async: false,
                                decorators: '', scip_symbol: ''
                            })
                            RETURN id(ext) AS eid
                            """,
                            name=target_module.rsplit(".", 1)[-1] if target_module else "",
                            qname=target_module,
                        )
                        rec = res.single()
                        if rec:
                            ext_id = rec["eid"]
                            self._node_id_map[target_module] = ext_id
                            session.run(
                                """
                                MATCH (s) WHERE id(s) = $sid
                                MATCH (t) WHERE id(t) = $tid
                                CREATE (s)-[:IMPORTS {names: $names}]->(t)
                                """,
                                sid=source_id,
                                tid=ext_id,
                                names=",".join(imp.names),
                            )
                            count += 1
        logger.info("Created %d IMPORTS edges.", count)
        return count

    # ------------------------------------------------------------------
    # Edge ingestion – inheritance
    # ------------------------------------------------------------------

    def ingest_inheritance_edges(self, nodes: List[CodeNode]) -> int:
        """Create INHERITS edges from class nodes to their base classes."""
        count = 0
        with self._driver.session() as session:
            for node in nodes:
                if node.kind != "CLASS" or not node.base_classes:
                    continue
                child_id = self._node_id_map.get(node.qualified_name)
                if child_id is None:
                    continue

                for base in node.base_classes:
                    # Try to resolve the base class in the known nodes
                    base_id = self._node_id_map.get(base)
                    if base_id is None:
                        # Try qualified: parent_module.BaseClass
                        parent_module = node.qualified_name.rsplit(".", 2)[0] if "." in node.qualified_name else ""
                        base_qname = f"{parent_module}.{base}" if parent_module else base
                        base_id = self._node_id_map.get(base_qname)

                    if base_id is not None:
                        session.run(
                            """
                            MATCH (child) WHERE id(child) = $cid
                            MATCH (base) WHERE id(base) = $bid
                            CREATE (child)-[:INHERITS]->(base)
                            """,
                            cid=child_id,
                            bid=base_id,
                        )
                        count += 1
        logger.info("Created %d INHERITS edges.", count)
        return count

    # ------------------------------------------------------------------
    # SCIP cross-file edges
    # ------------------------------------------------------------------

    def ingest_scip_relationships(self, relationships: List[SCIPRelationship]) -> int:
        """Create edges derived from the SCIP index (IMPLEMENTS, REFERENCES, etc.)."""
        count = 0
        with self._driver.session() as session:
            for rel in relationships:
                # Use SCIP symbols to find existing nodes
                q = """
                MATCH (src) WHERE src.scip_symbol = $src_sym
                MATCH (tgt) WHERE tgt.scip_symbol = $tgt_sym
                CREATE (src)-[:%s]->(tgt)
                """ % rel.kind.upper()

                try:
                    result = session.run(
                        q, src_sym=rel.source_symbol, tgt_sym=rel.target_symbol
                    )
                    summary = result.consume()
                    if summary.counters.relationships_created > 0:
                        count += 1
                except Exception as exc:
                    logger.debug("SCIP edge skipped: %s", exc)
        logger.info("Created %d SCIP cross-file edges.", count)
        return count

    def enrich_nodes_with_scip(
        self,
        code_nodes: List[CodeNode],
        scip_symbols: List[SCIPSymbolInfo],
        occurrences: List[SCIPOccurrence],
    ) -> int:
        """Match tree-sitter code nodes to SCIP symbols and update the scip_symbol property."""

        # Build a lookup: (file_path, line) → list of definition symbols
        def_lookup: Dict[Tuple[str, int], List[str]] = {}
        for occ in occurrences:
            if occ.is_definition:
                key = (occ.file_path, occ.line)
                def_lookup.setdefault(key, []).append(occ.symbol)

        enriched = 0
        with self._driver.session() as session:
            for node in code_nodes:
                if node.kind == "MODULE":
                    continue
                candidates = def_lookup.get((node.file_path, node.start_line), [])
                if not candidates:
                    continue
                # Pick the best match (name substring)
                best = None
                for sym in candidates:
                    if node.name in sym:
                        best = sym
                        break
                if best is None:
                    best = candidates[0]

                node.scip_symbol = best
                node_id = self._node_id_map.get(node.qualified_name)
                if node_id is not None:
                    session.run(
                        "MATCH (n) WHERE id(n) = $nid SET n.scip_symbol = $sym",
                        nid=node_id,
                        sym=best,
                    )
                    enriched += 1

        logger.info("Enriched %d nodes with SCIP symbols.", enriched)
        return enriched

    def create_scip_reference_edges(self, occurrences: List[SCIPOccurrence]) -> int:
        """For every non-definition occurrence, create a REFERENCES edge from
        the containing code node to the definition node."""
        # Build definition symbol → list of definition occurrences
        defs: Dict[str, SCIPOccurrence] = {}
        for occ in occurrences:
            if occ.is_definition and occ.symbol not in defs:
                defs[occ.symbol] = occ

        count = 0
        with self._driver.session() as session:
            for occ in occurrences:
                if occ.is_definition:
                    continue
                if occ.symbol not in defs:
                    continue

                # Find the code node whose file_path matches and whose line range
                # contains this occurrence
                q = """
                MATCH (container)
                WHERE container.file_path = $fp
                  AND container.start_line <= $line
                  AND container.end_line >= $line
                  AND container.kind IN ['FUNCTION', 'METHOD', 'CLASS']
                WITH container ORDER BY container.start_line DESC LIMIT 1
                MATCH (target {scip_symbol: $target_sym})
                CREATE (container)-[:REFERENCES {line: $line}]->(target)
                """
                try:
                    result = session.run(
                        q,
                        fp=occ.file_path,
                        line=occ.line,
                        target_sym=occ.symbol,
                    )
                    summary = result.consume()
                    if summary.counters.relationships_created > 0:
                        count += 1
                except Exception:
                    pass
        logger.info("Created %d REFERENCES edges from SCIP occurrences.", count)
        return count

    # ------------------------------------------------------------------
    # Snapshot
    # ------------------------------------------------------------------

    def create_snapshot(self) -> None:
        """Ask Memgraph to persist the in-memory graph to a snapshot file."""
        with self._driver.session() as session:
            try:
                session.run("CREATE SNAPSHOT;")
                logger.info("Memgraph snapshot created.")
            except Exception as exc:
                logger.warning("CREATE SNAPSHOT failed (non-critical): %s", exc)

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------

    def get_stats(self) -> Dict[str, int]:
        """Return basic graph statistics."""
        with self._driver.session() as session:
            node_count = session.run("MATCH (n) RETURN count(n) AS c").single()["c"]
            edge_count = session.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
        return {"nodes": node_count, "edges": edge_count}
