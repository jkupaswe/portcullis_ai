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
    :REFERENCES     — symbol occurrence → symbol definition (SCIP-resolved;
                      captures calls, instantiations, attribute access, type refs)
    :IMPORTS        — module → imported module (targets are typically external stubs)
    :INHERITS       — class → base class
    :IMPLEMENTS     — class → interface / abstract class; method → overridden method
"""

from __future__ import annotations

import logging
from typing import Dict, List, Optional, Tuple

from neo4j import GraphDatabase, Driver, Session  # type: ignore[import-untyped]

from portcullis_engine.tree_sitter_parser import CodeNode, ImportNode
from portcullis_engine.scip_parser import SCIPSymbolInfo, SCIPOccurrence, SCIPRelationship
from portcullis_engine.enrichment import (
    EdgeType,
    EnrichmentTelemetry,
    FileASTCache,
    classify_syntactic_context,
    resolve_edge_type,
)
from portcullis_engine.enrichment.import_visibility import (
    _path_to_module,
    _resolve_relative_import,
    build_file_to_package_map,
    build_import_path_pairs,
    ImportVisibilityFilter,
    resolve_import_visible_file,
)
from portcullis_engine.enrichment.node_types import CONTAINER_NODE_TYPES
from portcullis_engine.enrichment.scip_symbol_utils import determine_symbol_type, SymbolType

logger = logging.getLogger(__name__)

# Batch sizes for efficient ingestion
NODE_BATCH = 500
EDGE_BATCH = 500

# Allowlist for Cypher edge type labels (prevents injection via string interpolation).
# Includes SCIP relationship kinds and all enrichment edge types.
import re

_VALID_EDGE_TYPE_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,49}$")

_ALLOWED_EDGE_TYPES = frozenset({
    # SCIP relationship kinds
    "IMPLEMENTS", "TYPE_DEFINES", "REFERENCES", "DEFINES",
    # Enrichment edge types (uppercased)
    "IMPORT", "CALL", "INSTANTIATION", "INHERITANCE",
    "TYPE_REFERENCE", "PARAMETER_TYPE", "IMPLEMENTATION",
    "RETURN_TYPE", "ARGUMENT", "ASSIGNMENT", "ATTRIBUTE_ACCESS",
    "CONTAINS", "OVERRIDES", "REFERENCE", "UNKNOWN",
    # Structural
    "IMPORTS", "INHERITS",
})


def _validate_edge_type(edge_type: str) -> str:
    """Validate and return an edge type safe for Cypher interpolation.

    Raises ValueError if the edge type is not in the allowlist and does
    not match the safe pattern (uppercase alphanumeric + underscores).
    """
    upper = edge_type.upper().replace(" ", "_")
    if upper in _ALLOWED_EDGE_TYPES:
        return upper
    if _VALID_EDGE_TYPE_RE.match(upper):
        logger.warning("Edge type '%s' not in allowlist but matches safe pattern.", upper)
        return upper
    raise ValueError(f"Unsafe edge type rejected: {edge_type!r}")


class GraphIngester:
    """Push parsed data into Memgraph via the Bolt protocol."""

    def __init__(self, bolt_uri: str) -> None:
        self._driver: Driver = GraphDatabase.driver(bolt_uri, auth=("", ""))
        # (qualified_name, language) → Memgraph internal id
        self._node_id_map: Dict[Tuple[str, str], int] = {}

    def close(self) -> None:
        self._driver.close()

    # ------------------------------------------------------------------
    # Schema setup
    # ------------------------------------------------------------------

    def wipe_graph(self) -> None:
        """Delete all nodes and edges to ensure idempotent re-runs."""
        with self._driver.session() as session:
            session.run("MATCH (n) DETACH DELETE n")
        logger.info("Wiped existing graph data.")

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
                    "language": n.language,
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
                    is_test:        $is_test,
                    language:       $language
                }})
                RETURN id(n) AS nid
                """
                result = session.run(create_q, rec)
                record = result.single()
                if record:
                    self._node_id_map[(rec["qualified_name"], rec["language"])] = record["nid"]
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
                lang = node.language
                if parent_qname and (parent_qname, lang) in self._node_id_map:
                    q = """
                    MATCH (parent) WHERE id(parent) = $pid
                    MATCH (child) WHERE id(child) = $cid
                    CREATE (parent)-[:CONTAINS]->(child)
                    """
                    parent_id = self._node_id_map[(parent_qname, lang)]
                    child_id = self._node_id_map.get((node.qualified_name, lang))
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
                lang = imp.language
                # Resolve the source module from the file path
                source_module = self._file_path_to_module(imp.file_path)

                target_module = imp.module

                if (source_module, lang) in self._node_id_map:
                    # Try to find target in existing nodes (same language)
                    target_id = self._node_id_map.get((target_module, lang))
                    source_id = self._node_id_map[(source_module, lang)]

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
                                decorators: '', scip_symbol: '',
                                language: $language
                            })
                            RETURN id(ext) AS eid
                            """,
                            name=target_module.rsplit(".", 1)[-1] if target_module else "",
                            qname=target_module,
                            language=lang,
                        )
                        rec = res.single()
                        if rec:
                            ext_id = rec["eid"]
                            self._node_id_map[(target_module, lang)] = ext_id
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

    @staticmethod
    def _file_path_to_module(file_path: str) -> str:
        """Convert a file path to a dotted module name.

        Handles both Python and TypeScript/JavaScript extensions.
        """
        module = file_path.replace("/", ".").replace("\\", ".")
        # Python
        if module.endswith(".py"):
            module = module[:-3]
        if module.endswith(".__init__"):
            module = module[: -len(".__init__")]
        # TypeScript / JavaScript
        for ext in (".ts", ".tsx", ".js", ".jsx", ".mts", ".mjs"):
            if module.endswith(ext):
                module = module[: -len(ext)]
                break
        if module.endswith(".index"):
            module = module[: -len(".index")]
        return module

    # ------------------------------------------------------------------
    # Edge ingestion – inheritance
    # ------------------------------------------------------------------

    def ingest_inheritance_edges(
        self, nodes: List[CodeNode], import_nodes: Optional[List[ImportNode]] = None,
    ) -> int:
        """Create INHERITS edges from class nodes to their base classes.

        Uses *import_nodes* to resolve base class names through import
        bindings.  For example, ``from enum import Enum`` followed by
        ``class Colour(Enum)`` needs to map the bare name ``Enum`` back
        to the ``enum`` module's External stub in ``_node_id_map``.
        """
        # Build per-file import binding map: {file_path: {name: module}}
        import_bindings: dict[str, dict[str, str]] = {}
        if import_nodes:
            for imp in import_nodes:
                if not imp.module:
                    continue
                bindings = import_bindings.setdefault(imp.file_path, {})
                for name in imp.names:
                    bindings[name] = imp.module

        # Collect all known file paths for relative import resolution
        all_file_paths: set[str] = {n.file_path for n in nodes}

        count = 0
        with self._driver.session() as session:
            for node in nodes:
                if node.kind != "CLASS" or not node.base_classes:
                    continue
                lang = node.language
                child_id = self._node_id_map.get((node.qualified_name, lang))
                if child_id is None:
                    continue

                file_bindings = import_bindings.get(node.file_path, {})

                for base in node.base_classes:
                    # 1. Direct lookup (same-file class or already-qualified)
                    base_id = self._node_id_map.get((base, lang))

                    # 2. Same-module qualified: module.BaseClass
                    if base_id is None:
                        parent_module = node.qualified_name.rsplit(".", 1)[0] if "." in node.qualified_name else ""
                        base_qname = f"{parent_module}.{base}" if parent_module else base
                        base_id = self._node_id_map.get((base_qname, lang))

                    # 3. Resolve through import bindings
                    if base_id is None and base in file_bindings:
                        src_module = file_bindings[base]
                        # Resolve relative imports to absolute module paths
                        if src_module.startswith("."):
                            resolved_file = _resolve_relative_import(
                                node.file_path, src_module, all_file_paths,
                            )
                            if resolved_file:
                                src_module = _path_to_module(resolved_file)
                        # Try module.ClassName (project-internal class)
                        base_id = self._node_id_map.get((f"{src_module}.{base}", lang))
                        # Fall back to module stub (external like enum, abc)
                        if base_id is None:
                            base_id = self._node_id_map.get((src_module, lang))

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
                safe_kind = _validate_edge_type(rel.kind)
                q = """
                MATCH (src) WHERE src.scip_symbol = $src_sym
                MATCH (tgt) WHERE tgt.scip_symbol = $tgt_sym
                CREATE (src)-[:%s]->(tgt)
                """ % safe_kind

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
        repo_root: str = ".",
    ) -> int:
        """Match tree-sitter code nodes to SCIP symbols and update properties.

        Also hydrates end_line from Tree-sitter AST when SCIP provides only
        a single-line range (which gives end COLUMN, not end LINE).
        """

        # Build a lookup: (file_path, line) → list of definition symbols
        def_lookup: Dict[Tuple[str, int], List[str]] = {}
        for occ in occurrences:
            if occ.is_definition:
                key = (occ.file_path, occ.line)
                def_lookup.setdefault(key, []).append(occ.symbol)

        # Initialize AST cache for range hydration
        ast_cache = FileASTCache(max_size=4)

        # Miss indicators for soft retry during range hydration
        _MISS_INDICATORS = {
            "module", "program", "comment", "line_comment",
            "block_comment", "expression_statement", "ERROR",
        }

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
                node_id = self._node_id_map.get((node.qualified_name, node.language))
                if node_id is not None:
                    # Range hydration via Tree-sitter
                    hydrated_end_line = node.end_line  # default from Tree-sitter parser
                    parsed = ast_cache.get_or_parse(node.file_path, repo_root)
                    if parsed is not None:
                        lang_key = parsed.language_key
                        container_types = CONTAINER_NODE_TYPES.get(lang_key, set())
                        if container_types:
                            point = (node.start_line, node.start_col)
                            ts_node = parsed.tree.root_node.descendant_for_point_range(
                                point, point
                            )
                            # Soft retry for offset drift
                            if ts_node is not None and ts_node.type in _MISS_INDICATORS:
                                if node.start_col > 0:
                                    retry = parsed.tree.root_node.descendant_for_point_range(
                                        (node.start_line, node.start_col - 1),
                                        (node.start_line, node.start_col - 1),
                                    )
                                    if retry and retry.type not in _MISS_INDICATORS:
                                        ts_node = retry
                                    else:
                                        retry = parsed.tree.root_node.descendant_for_point_range(
                                            (node.start_line, node.start_col + 1),
                                            (node.start_line, node.start_col + 1),
                                        )
                                        if retry and retry.type not in _MISS_INDICATORS:
                                            ts_node = retry

                            # Walk up to container
                            if ts_node is not None:
                                container = ts_node
                                for _ in range(10):
                                    if container is None:
                                        break
                                    if container.type in container_types:
                                        hydrated_end_line = container.end_point[0]
                                        break
                                    container = container.parent

                    session.run(
                        "MATCH (n) WHERE id(n) = $nid "
                        "SET n.scip_symbol = $sym, n.end_line = $end_line",
                        nid=node_id,
                        sym=best,
                        end_line=hydrated_end_line,
                    )
                    enriched += 1

        ast_cache.clear()
        logger.info("Enriched %d nodes with SCIP symbols + hydrated ranges.", enriched)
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
    # Enriched SCIP reference edges (classified + filtered)
    # ------------------------------------------------------------------

    def create_enriched_reference_edges(
        self,
        occurrences: List[SCIPOccurrence],
        code_nodes: List[CodeNode],
        repo_root: str,
        import_nodes: list | None = None,
    ) -> int:
        """Create classified reference edges using Tree-sitter syntactic context.

        For every non-definition SCIP occurrence:
        1. Determine the containing code node (the caller/source)
        2. Classify the syntactic context via Tree-sitter AST
        3. Resolve the edge type (INSTANTIATION, CALL, TYPE_REFERENCE, etc.)
        4. Check import visibility for cross-file edges
        5. Write the classified edge to Memgraph

        This replaces create_scip_reference_edges() with enriched edge types.
        """

        # Initialize telemetry and AST cache
        telemetry = EnrichmentTelemetry()
        ast_cache = FileASTCache(max_size=4, telemetry=telemetry)

        # Build definition lookup: symbol → SCIPOccurrence
        defs: Dict[str, SCIPOccurrence] = {}
        for occ in occurrences:
            if occ.is_definition and occ.symbol not in defs:
                defs[occ.symbol] = occ

        # Build per-file container lookup for enclosing scope resolution
        file_containers: Dict[str, List[Tuple[int, int, int, str]]] = {}
        for node in code_nodes:
            if node.kind in ("FUNCTION", "METHOD", "CLASS"):
                nid = self._node_id_map.get((node.qualified_name, node.language))
                if nid is not None:
                    file_containers.setdefault(node.file_path, []).append(
                        (node.start_line, node.end_line, nid, node.kind)
                    )
        for fp in file_containers:
            file_containers[fp].sort()

        # Build scip_symbol → Memgraph node id lookup
        scip_to_nid: Dict[str, int] = {}
        for node in code_nodes:
            if node.scip_symbol:
                nid = self._node_id_map.get((node.qualified_name, node.language))
                if nid is not None:
                    scip_to_nid[node.scip_symbol] = nid

        # Build import visibility filter
        all_files: set = set()
        for occ in occurrences:
            all_files.add(occ.file_path)
        file_to_package_map = build_file_to_package_map(all_files, repo_root)

        # Build cross-file pairs from SCIP symbol resolution.
        # For every reference occurrence, if the symbol resolves to a
        # definition in a different file, record the (source, def) pair.
        # This replaces the previous two sources (Memgraph IMPORTS query
        # and Tree-sitter binding name matching) which produced zero and
        # 63% erroneous pairs respectively.
        scip_cross_file_pairs: set = set()
        for occ in occurrences:
            if occ.is_definition:
                continue
            def_occ = defs.get(occ.symbol)
            if def_occ is None:
                continue
            if not def_occ.file_path or not occ.file_path:
                continue
            if occ.file_path != def_occ.file_path:
                scip_cross_file_pairs.add((occ.file_path, def_occ.file_path))

        logger.info(
            "Import visibility: %d SCIP cross-file pairs from %d files",
            len(scip_cross_file_pairs), len(all_files),
        )

        # Build AST-derived import path pairs for barrel re-export detection
        import_path_pairs: set | None = None
        if import_nodes is not None:
            import_path_pairs = build_import_path_pairs(import_nodes, all_files)
            init_count = sum(1 for _, t in import_path_pairs if t.endswith("__init__.py"))
            logger.info(
                "Import path pairs: %d AST-derived pairs (%d to __init__.py, %d to .py modules)",
                len(import_path_pairs), init_count, len(import_path_pairs) - init_count,
            )

        visibility_filter = ImportVisibilityFilter(scip_cross_file_pairs, file_to_package_map)

        # Process all reference occurrences
        count = 0
        previous_file = None

        with self._driver.session() as session:
            for occ in occurrences:
                if occ.is_definition:
                    continue
                if occ.symbol not in defs:
                    continue

                # Evict previous file from AST cache when moving to next file
                if previous_file and previous_file != occ.file_path:
                    ast_cache.evict(previous_file)
                previous_file = occ.file_path

                # Find the containing code node (the caller)
                containers = file_containers.get(occ.file_path)
                if not containers:
                    continue

                best_container_nid = None
                best_start = -1
                for start, end, nid, kind in containers:
                    if start <= occ.line <= end and start > best_start:
                        best_start = start
                        best_container_nid = nid

                if best_container_nid is None:
                    continue

                target_nid = scip_to_nid.get(occ.symbol)
                if target_nid is None:
                    continue

                # Skip self-references
                if best_container_nid == target_nid:
                    continue

                # Classify edge type using Tree-sitter AST
                classification_source = "heuristic"
                edge_type = EdgeType.REFERENCE  # fallback

                parsed_file = ast_cache.get_or_parse(occ.file_path, repo_root)
                if parsed_file is not None:
                    syntactic_ctx = classify_syntactic_context(
                        parsed_file, occ.line, occ.start_col,
                        telemetry=telemetry,
                    )
                    edge_type = resolve_edge_type(
                        syntactic_ctx, occ.symbol, 0
                    )
                    classification_source = "tree_sitter"
                else:
                    # Heuristic fallback based on SCIP symbol ID pattern
                    sym_type = determine_symbol_type(occ.symbol)
                    if sym_type == SymbolType.CLASS:
                        edge_type = EdgeType.INSTANTIATION
                    elif sym_type in (SymbolType.FUNCTION, SymbolType.METHOD):
                        edge_type = EdgeType.CALL
                    else:
                        edge_type = EdgeType.REFERENCE

                telemetry.record_classification(edge_type, classification_source)

                # Import visibility check for cross-file non-import edges
                import_visible_file = ""
                if edge_type != EdgeType.IMPORT:
                    source_file = occ.file_path
                    target_occ = defs.get(occ.symbol)
                    target_file = target_occ.file_path if target_occ else ""

                    if target_file and source_file != target_file:
                        if not visibility_filter.check(
                            source_file, target_file,
                            edge_type, symbol_name=occ.symbol,
                        ):
                            continue  # Filtered out: no import visibility
                        import_visible_file = resolve_import_visible_file(
                            source_file, target_file,
                            scip_cross_file_pairs, file_to_package_map,
                            import_path_pairs,
                        ) or ""

                # Write classified edge to Memgraph
                memgraph_edge_type = _validate_edge_type(edge_type)

                q = f"""
                MATCH (container) WHERE id(container) = $src_id
                MATCH (target) WHERE id(target) = $tgt_id
                CREATE (container)-[:{memgraph_edge_type} {{
                    line: $line,
                    classification: $classification,
                    import_visible_file: $import_visible_file
                }}]->(target)
                """
                try:
                    result = session.run(
                        q,
                        src_id=best_container_nid,
                        tgt_id=target_nid,
                        line=occ.line,
                        classification=classification_source,
                        import_visible_file=import_visible_file,
                    )
                    summary = result.consume()
                    if summary.counters.relationships_created > 0:
                        count += 1
                except Exception:
                    pass

        # Log telemetry
        ast_cache.clear()
        telemetry.log_summary(logger, repo_root=repo_root)
        visibility_filter.log_summary(logger)

        logger.info(
            "Created %d enriched reference edges (replacing generic REFERENCES).",
            count,
        )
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
        """Return basic graph statistics.

        ``enriched_edges`` counts edges created by the SCIP enrichment
        pipeline (they carry a ``classification`` property).
        """
        with self._driver.session() as session:
            node_count = session.run("MATCH (n) RETURN count(n) AS c").single()["c"]
            edge_count = session.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
            enriched_count = session.run(
                "MATCH ()-[r]->() WHERE r.classification IS NOT NULL "
                "RETURN count(r) AS c"
            ).single()["c"]
        return {"nodes": node_count, "edges": edge_count, "enriched_edges": enriched_count}
