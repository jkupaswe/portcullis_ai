"""
Tracks dependency relationships and their evolution over time.

Updated to use NetworkX-based dependency graph and SymbolNameResolver.

ARCHITECTURAL FILTERING:
Only tracks architecturally meaningful symbols:
- module: File/module containers
- class: Class definitions
- function: Standalone functions
- method: Methods within classes

Excludes implementation details:
- parameter: Function/method parameters
- variable: Local/instance variables
- local: Block-scoped variables
- constant: Configuration values
"""
import logging
import os
import sys
from typing import Dict, List, Optional, Set, Tuple, Any
from collections import defaultdict
from datetime import datetime, timezone

from models.temporal_schemas import (
    DependencyEdge, DependencyGraph, SymbolSnapshot,
    BreakingChangeRisk
)
from models.edge_types import EdgeType
from models.node_types import CONTAINER_NODE_TYPES
from services.git_service import GitService
from services.breaking_change.schemas import DependencyType

from services.graph.syntactic_context_classifier import (
    FileASTCache,
    SyntacticContext,
    classify_syntactic_context,
    resolve_edge_type,
    resolve_enclosing_scope,
)
from services.graph.enrichment_telemetry import EnrichmentTelemetry
from services.scip.scip_symbol_parser import get_enclosing_scope

# Import the NetworkX graph from the graph module
from services.graph import (
    NetworkXDependencyGraph,
    create_dependency_graph,
    ImpactAnalysis,
    CouplingMetrics
)

logger = logging.getLogger(__name__)

# Import source resolver
try:
    from .source_resolver import SourceResolver, DocumentSourceResolver
    HAS_SOURCE_RESOLVER = True
except ImportError:
    HAS_SOURCE_RESOLVER = False
    SourceResolver = None
    DocumentSourceResolver = None

# Import symbol table extractor for bare-reference resolution
try:
    from services.extractors.symbol_table_extractor import SymbolTableExtractor, ImportBinding
    HAS_SYMBOL_TABLE = True
except ImportError:
    HAS_SYMBOL_TABLE = False
    SymbolTableExtractor = None
    ImportBinding = None

# Import unified symbol name resolver
try:
    from .symbol_name_resolver import SymbolNameResolver, ResolvedSymbolInfo, SymbolCategory
    HAS_SYMBOL_NAME_RESOLVER = True
except ImportError:
    HAS_SYMBOL_NAME_RESOLVER = False
    SymbolNameResolver = None
    ResolvedSymbolInfo = None
    SymbolCategory = None

# Import visibility check for cross-file edge filtering
from services.graph.import_visibility import (
    build_file_to_package_map,
    build_import_file_pairs,
    ImportVisibilityFilter,
)
    
# SCIP SymbolRole bit flags
class SCIPSymbolRole:
    """SCIP symbol role bitmask values."""
    DEFINITION = 1
    IMPORT = 2
    WRITE_ACCESS = 4
    READ_ACCESS = 8
    GENERATED = 16
    TEST = 32


def is_definition(symbol_roles: int) -> bool:
    """Check if occurrence is a definition."""
    return bool(symbol_roles & SCIPSymbolRole.DEFINITION)


def is_reference(symbol_roles: int) -> bool:
    """Check if occurrence is a reference (not a definition)."""
    return not is_definition(symbol_roles) and symbol_roles > 0


def is_method_or_function_symbol(symbol_id: str) -> bool:
    """
    Check if a SCIP symbol ID refers to a method or function.
    
    Methods: contain '#' followed by name and end with '().'
    Functions: end with '().' but no '#' (standalone functions)
    
    Excludes:
    - Parameters: ...method().(param) - ends with ')'
    - Local variables: ...method().local_var - has content after '().'
    - Class attributes: ...Class#attr. - no '()'
    """
    if not symbol_id:
        return False
    
    # Must end with '().' to be a method/function
    # This excludes parameters ().(x) and locals ().local_var
    if not symbol_id.endswith('().'):
        return False
    
    # Method pattern: ClassName#method_name().
    if '#' in symbol_id:
        return True
    
    # Function pattern: module/function_name().
    if '/' in symbol_id:
        return True
    
    return False


def is_class_symbol(symbol_id: str) -> bool:
    """Check if a SCIP symbol ID refers to a class (ends with #)."""
    if not symbol_id:
        return False
    # Class pattern: ends with # but not followed by method
    return symbol_id.rstrip().endswith('#')

def canonicalize_scip_id(symbol_id: str) -> str:
    """
    Canonicalize a SCIP symbol ID to prevent node splitting.
    
    Fixes common truncation issues:
    - "...#method(" -> "...#method()."
    - "...#method()" -> "...#method()."
    """
    if not symbol_id or not symbol_id.startswith("scip-"):
        return symbol_id
    
    s = symbol_id.rstrip()
    
    # Fix truncated method calls: ends with '(' but missing ').'
    if s.endswith('(') and '#' in s:
        s = s + ').'
    
    # Fix missing trailing dot on methods: ends with ')' but missing '.'
    if s.endswith(')') and not s.endswith(').') and '#' in s:
        # But not if it's a parameter: ...().(param)
        if not ('().(' in s):
            s = s + '.'
    
    return s

# ==================== Symbol Category Constants ====================

# Legacy constant kept for backward compatibility — no longer used as a filter gate.
# All symbol categories now flow through the graph; AST enrichment provides
# fine-grained edge typing that makes architectural-only filtering unnecessary.
ARCHITECTURAL_CATEGORIES = frozenset({'module', 'class', 'function', 'method'})

def is_architectural_symbol(category: str, symbol_id: str = "") -> bool:
    """
    Legacy shim — always returns True.

    Architectural filtering has been removed. All symbol categories (class,
    function, method, module, parameter, variable, property, constant, etc.)
    now flow into the dependency graph. Edge classification is handled by
    tree-sitter AST enrichment via resolve_edge_type().

    Kept for backward compatibility with callers that import this function.
    """
    return True


class DependencyTracker:
    """
    Tracks and analyzes code dependencies over time using NetworkX.

    All local project symbols (any category) are included in the graph.
    Edge classification is handled by tree-sitter AST enrichment which
    provides fine-grained edge types (call, parameter_type, return_type,
    etc.) instead of relying on coarse architectural filtering.

    Locality checks (stdlib / external package exclusion) remain active.
    """
    
    def __init__(self, git_service: GitService, scip_service, emit_structural_edges: bool = False):
        self.git_service = git_service
        self.scip_service = scip_service
        self._emit_structural = emit_structural_edges

        # Cache of graphs by commit hash
        self._graphs: Dict[str, NetworkXDependencyGraph] = {}
        
        # Unified symbol name resolver
        self._name_resolver: Optional[SymbolNameResolver] = None
        
        # Initialize source resolver
        self._source_resolver = None
        self._doc_resolver = None
        
        if HAS_SOURCE_RESOLVER:
            try:
                repo_path = git_service.repo.working_dir if hasattr(git_service, 'repo') else "."
                self._source_resolver = SourceResolver(repo_path)
                self._doc_resolver = DocumentSourceResolver(repo_path)
            except Exception as e:
                print(f"[DependencyTracker] Could not init source resolver: {e}", file=sys.stderr)
    
    def _get_name_resolver(self, index: Dict[str, Any]) -> Optional[SymbolNameResolver]:
        """Get or create symbol name resolver for an index."""
        if not HAS_SYMBOL_NAME_RESOLVER:
            return None

        if self._name_resolver is None:
            self._name_resolver = SymbolNameResolver(index)
        elif self._name_resolver._index is not index:
            self._name_resolver.update_index(index)

        return self._name_resolver
    
    async def build_graph_at_commit(
        self, 
        commit_hash: str
    ) -> NetworkXDependencyGraph:
        """
        Build a NetworkX dependency graph for a specific commit.
        
        Only includes architecturally meaningful symbols:
        - module, class, function, method
        
        Excludes implementation details:
        - parameter, variable, local, constant
        
        Args:
            commit_hash: The git commit to build the graph for
            
        Returns:
            NetworkXDependencyGraph with architectural dependencies only
        """
        # Check cache first
        if commit_hash in self._graphs:
            return self._graphs[commit_hash]
        
        # Get index from store
        index = await self.scip_service.store.get_index(
            self.scip_service.repo_id if hasattr(self.scip_service, 'repo_id') else 'default',
            commit_hash
        )
        
        if not index:
            # Return empty graph if no index
            graph = create_dependency_graph(commit_hash)
            self._graphs[commit_hash] = graph
            return graph
        
        # Build the graph from the index (with architectural filtering)
        graph = self._build_graph_from_index(index, commit_hash)
        
        self._graphs[commit_hash] = graph
        return graph
    
    def _build_graph_from_index(
        self,
        index: Dict[str, Any],
        commit_hash: str,
        source_root: Optional[str] = None,
    ) -> NetworkXDependencyGraph:
        """
        Build dependency graph from SCIP index.

        Two-pass approach:
        1. First pass: Create nodes for all definition occurrences
        2. Second pass: Create edges from reference occurrences

        Args:
            index: The SCIP index data dict.
            commit_hash: Git commit hash for this index.
            source_root: Absolute path to the directory containing source files
                         for AST parsing. For HEAD indexing, this is the main
                         repo root. For historical commit indexing via worktrees,
                         this MUST be the worktree path. If None, falls back to
                         self.git_service.repo.working_dir.
        """
        graph = create_dependency_graph(commit_hash=commit_hash)

        # Resolve source root for AST file reading
        repo_root = source_root or (
            self.git_service.repo.working_dir
            if hasattr(self.git_service, 'repo') and hasattr(self.git_service.repo, 'working_dir')
            else "."
        )

        # Initialize AST cache and telemetry for syntactic context classification
        telemetry = EnrichmentTelemetry()
        ast_cache = FileASTCache(max_size=4, telemetry=telemetry)

        logger.info(f"Building graph from index, source_root={repo_root}")
        
        # Build lookup: file_path -> list of definitions with line numbers
        # Used to find enclosing symbol for a reference
        definitions_by_file: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        
        # ==================== PASS 1: Create Nodes ====================
        for doc in index.get("documents", []):
            file_path = doc.get("relative_path", "")
            doc_symbols = {s.get("symbol", ""): s for s in doc.get("symbols", [])}
            
            for occ in doc.get("occurrences", []):
                symbol_id = occ.get("symbol", "")
                symbol_roles = occ.get("symbol_roles", 0)
                
                # Canonicalize to prevent node splitting
                symbol_id = canonicalize_scip_id(symbol_id)
                
                if not symbol_id or not self._is_local_project_symbol(symbol_id):
                    continue

                # Skip bare local variable symbols (no module-qualified path).
                # These have non-unique IDs like "result", "e", "data" that
                # collide across files, causing first-writer-wins in
                # add_symbol() to assign the wrong file_path.
                if '`' not in symbol_id:
                    continue

                # Only create nodes from definitions
                if not is_definition(symbol_roles):
                    continue
                
                # Determine category and filter non-architectural
                resolved = None
                if HAS_SYMBOL_NAME_RESOLVER and self._get_name_resolver(index):
                    resolver = self._get_name_resolver(index)
                    try:
                        resolved = resolver.resolve(symbol_id)
                    except (AttributeError, Exception):
                        # Resolver may not support all SCIP languages yet
                        resolved = None
                
                category = self._determine_category_from_scip(symbol_id, resolved)
                
                # Extract metadata
                sym_info = doc_symbols.get(symbol_id, {})
                display_name = self._extract_display_name(symbol_id)
                qualified_name = self._build_qualified_name(symbol_id, file_path)
                
                # Get line number from range
                range_data = occ.get("range", [0, 0, 0])
                line_number = range_data[0] if isinstance(range_data, list) else 0
                
                # Add node
                graph.add_symbol(
                    symbol_id=symbol_id,
                    name=display_name,
                    kind=category,
                    file_path=file_path,
                    line_number=line_number,
                    category=category,
                    qualified_name=qualified_name,
                    module_path=self._extract_module_path(symbol_id, file_path),
                    visibility=self._determine_visibility(sym_info),
                    project_root=self._extract_project_root(symbol_id, file_path),
                )
                
                # ── SCIP Range Interpretation ─────────────────────────────
                # SCIP uses a compact range format:
                #   3 elements: [line, startCol, endCol]   — single-line
                #   4 elements: [startLine, startCol, endLine, endCol] — multi-line
                #
                # For single-line ranges, range_data[2] is the end COLUMN
                # of the definition token (e.g. 24 for "def install_language"),
                # NOT the end line. We must ask Tree-sitter for the actual
                # scope boundary.
                if len(range_data) == 4:
                    # Multi-line range: range_data[2] IS the end line.
                    end_line = range_data[2]
                    hydration_source = "scip_multiline"
                else:
                    # Single-line range: range_data[2] is end COLUMN.
                    # Hydrate from Tree-sitter below.
                    end_line = None
                    hydration_source = "pending"

                # ── Tree-sitter Range Hydration ──────────────────────────
                if end_line is None:
                    parsed_file = ast_cache.get_or_parse(file_path, repo_root)
                    if parsed_file is not None:
                        lang_key = parsed_file.language_key
                        container_types = CONTAINER_NODE_TYPES.get(lang_key, set())

                        if container_types:
                            col = range_data[1] if len(range_data) > 1 else 0
                            point = (line_number, col)
                            node = parsed_file.tree.root_node.descendant_for_point_range(
                                point, point
                            )

                            # Soft retry for offset drift between SCIP and
                            # Tree-sitter column encoding.
                            MISS_INDICATORS = {
                                "module", "program", "comment", "line_comment",
                                "block_comment", "expression_statement", "ERROR",
                            }
                            if node is not None and node.type in MISS_INDICATORS:
                                retry_succeeded = False
                                if col > 0:
                                    retry_node = parsed_file.tree.root_node.descendant_for_point_range(
                                        (line_number, col - 1), (line_number, col - 1)
                                    )
                                    if retry_node is not None and retry_node.type not in MISS_INDICATORS:
                                        node = retry_node
                                        retry_succeeded = True
                                if not retry_succeeded:
                                    retry_node = parsed_file.tree.root_node.descendant_for_point_range(
                                        (line_number, col + 1), (line_number, col + 1)
                                    )
                                    if retry_node is not None and retry_node.type not in MISS_INDICATORS:
                                        node = retry_node

                            # Walk up to the nearest container node
                            if node is not None:
                                container = node
                                walk_depth = 0
                                while container is not None and walk_depth < 10:
                                    if container.type in container_types:
                                        end_line = container.end_point[0]
                                        hydration_source = "tree_sitter"
                                        break
                                    container = container.parent
                                    walk_depth += 1

                # Fallback: generous heuristic if hydration failed
                if end_line is None:
                    end_line = line_number + 200
                    hydration_source = "fallback_heuristic"

                # Track definition for enclosing-symbol lookup
                definitions_by_file[file_path].append({
                    "symbol_id": symbol_id,
                    "line": line_number,
                    "end_line": end_line,
                    "category": category,
                    "hydration_source": hydration_source,
                })
        
        # Sort definitions by line for binary search
        for file_path in definitions_by_file:
            definitions_by_file[file_path].sort(key=lambda d: d["line"])

        # ── Hydration Telemetry ──────────────────────────────────────────
        hydration_counts: Dict[str, int] = {}
        for file_defs in definitions_by_file.values():
            for defn in file_defs:
                src = defn.get("hydration_source", "unknown")
                hydration_counts[src] = hydration_counts.get(src, 0) + 1
        total_defs = sum(hydration_counts.values())
        ts_hydrated = hydration_counts.get("tree_sitter", 0)
        logger.info(
            f"[Range Hydration] total_definitions={total_defs} "
            f"tree_sitter={ts_hydrated} ({ts_hydrated / max(total_defs, 1) * 100:.1f}%) "
            f"scip_multiline={hydration_counts.get('scip_multiline', 0)} "
            f"fallback={hydration_counts.get('fallback_heuristic', 0)}"
        )
        if total_defs > 0 and ts_hydrated / total_defs < 0.90:
            logger.warning(
                f"[Range Hydration] LOW HYDRATION: Only {ts_hydrated / total_defs * 100:.1f}% "
                f"of definitions hydrated via Tree-sitter. Expected >90%% for supported languages. "
                f"Check CONTAINER_NODE_TYPES mapping and file readability."
            )

        # ── SCIP Definition Line Map (join table for AST scope resolver) ──
        # Maps {file_path: {start_line: scip_symbol_id}} so that when the
        # tree-sitter AST tells us "the enclosing scope starts at line N",
        # we can look up the SCIP symbol ID for that definition.
        # Both tree-sitter and SCIP use 0-indexed lines.
        scip_def_line_map: Dict[str, Dict[int, str]] = defaultdict(dict)
        for fp, defs in definitions_by_file.items():
            for defn in defs:
                scip_def_line_map[fp][defn["line"]] = defn["symbol_id"]

        scope_resolver_hits = 0
        scope_resolver_misses = 0

        # ==================== PASS 1.5: Extract Import Bindings ====================
        # Build per-file binding tables for bare symbol resolution in Pass 2.
        # Each file's AST is parsed to extract {local_name → module_path}
        # mappings from import statements.
        import re as _re
        file_bindings: Dict[str, Dict[str, 'ImportBinding']] = {}
        module_symbol_index: Dict[str, Dict[str, str]] = defaultdict(dict)
        source_roots: List[str] = [""]
        bare_resolved_count = 0
        bare_dropped_count = 0
        bare_no_table_count = 0

        if HAS_SYMBOL_TABLE and repo_root and os.path.isdir(repo_root):
            symbol_table = SymbolTableExtractor()
            for doc in index.get("documents", []):
                fp = doc.get("relative_path", "")
                if fp:
                    bindings = symbol_table.extract_bindings_for_file(
                        fp, source_root=repo_root
                    )
                    if bindings:
                        file_bindings[fp] = bindings

            if file_bindings:
                total_bindings = sum(len(b) for b in file_bindings.values())
                logger.info(
                    f"[SymbolTable] Extracted {total_bindings} bindings "
                    f"from {len(file_bindings)} files"
                )

            # ==================== PASS 1.75: Source Root Detection + Module-Keyed Index ====================
            # Detect source roots so we can normalize SCIP physical paths to logical paths.
            # SCIP stores: historepo_ai.src.services.graph.dependency_graph
            # Imports use: services.graph
            # Source root "historepo_ai/src" bridges this gap.
            source_roots = self._detect_source_roots(index)

            # Build the normalized, barrel-file-aware index for O(1) resolution.
            # Structure: { "logical_module_path": { "symbol_name": "full_scip_id" } }
            for sym_id in graph._symbol_to_idx:
                backtick_match = _re.search(r'`([^`]+)`', sym_id)
                if not backtick_match:
                    continue

                raw_module = backtick_match.group(1)

                # Extract symbol name from after the backtick section
                after_backtick = sym_id[backtick_match.end():]
                name_part = after_backtick.lstrip("/").rstrip("().#")
                if "#" in name_part:
                    name_part = name_part.split("#")[-1]
                if not name_part:
                    continue

                # Source root normalization: physical → logical paths
                logical_paths = {raw_module}
                for root in source_roots:
                    dotted_root = root.replace("/", ".")
                    if raw_module.startswith(dotted_root + "."):
                        logical_paths.add(raw_module[len(dotted_root) + 1:])
                    elif raw_module == dotted_root:
                        logical_paths.add("")

                # Index under ALL logical path variants
                for logical_module in logical_paths:
                    if not logical_module:
                        continue
                    module_symbol_index[logical_module][name_part] = sym_id
                    slash_path = logical_module.replace(".", "/")
                    if slash_path != logical_module:
                        module_symbol_index[slash_path][name_part] = sym_id

                    # Ancestor package indexing for barrel files (re-exports)
                    # "services.graph.dependency_graph" exports "DependencyGraph"
                    # → also index under "services.graph" and "services"
                    parts = logical_module.split(".")
                    for depth in range(len(parts) - 1, 0, -1):
                        ancestor = ".".join(parts[:depth])
                        if name_part not in module_symbol_index[ancestor]:
                            module_symbol_index[ancestor][name_part] = sym_id

            if module_symbol_index:
                total_entries = sum(len(v) for v in module_symbol_index.values())
                logger.info(
                    f"[SymbolTable] Module-keyed index: "
                    f"{len(module_symbol_index)} modules, {total_entries} entries, "
                    f"{len(source_roots)} source roots"
                )

        # ==================== PASS 2a: Build Import Visibility Set ====================
        # Pre-scan all documents for SCIP ROLE_IMPORT occurrences to build
        # the (source_file, target_file) pairs that have import relationships.
        # This MUST complete before Pass 2b so the visibility check has a
        # complete world-view of all import edges.
        all_file_paths = set()
        for doc in index.get("documents", []):
            fp = doc.get("relative_path", "")
            if fp:
                all_file_paths.add(fp)

        file_to_package_map = build_file_to_package_map(all_file_paths, repo_root)
        import_file_pairs = build_import_file_pairs(
            index, graph, is_definition, canonicalize_scip_id,
        )
        scip_import_pair_count = len(import_file_pairs)

        # Augment with tree-sitter import bindings from Pass 1.5.
        # scip-python does not emit ROLE_IMPORT bits, so the SCIP-only
        # pre-scan typically returns 0 pairs.  The binding table knows
        # which names each file imports and from which modules — resolve
        # each binding to a graph symbol to discover the target file.
        binding_pair_count = 0
        if file_bindings and module_symbol_index:
            for fp, bindings in file_bindings.items():
                for local_name, binding in bindings.items():
                    resolved_id = self._resolve_binding_to_scip_id(
                        binding, local_name, module_symbol_index,
                        importing_file_path=fp,
                        source_roots=source_roots if HAS_SYMBOL_TABLE else None,
                    )
                    if not resolved_id:
                        continue
                    target_data = graph.get_symbol(resolved_id)
                    if not target_data:
                        continue
                    target_file = target_data.get("file_path", "")
                    if target_file and fp != target_file:
                        if (fp, target_file) not in import_file_pairs:
                            binding_pair_count += 1
                        import_file_pairs.add((fp, target_file))

        logger.info(
            f"[IMPORT_FILTER] Pre-scan complete: "
            f"{len(import_file_pairs)} import file pairs from "
            f"{len(all_file_paths)} files "
            f"(scip_role={scip_import_pair_count}, "
            f"binding_table={binding_pair_count}), "
            f"{sum(1 for v in file_to_package_map.values() if v is not None)} "
            f"files with package entries"
        )

        visibility_filter = ImportVisibilityFilter(
            import_file_pairs, file_to_package_map,
        )

        # ==================== PASS 2b: Create Edges from References ====================
        previous_file_path = None
        for doc in index.get("documents", []):
            file_path = doc.get("relative_path", "")
            doc_symbols = {s.get("symbol", ""): s for s in doc.get("symbols", [])}

            # Evict previous file from AST cache when moving to next document
            if previous_file_path and previous_file_path != file_path:
                ast_cache.evict(previous_file_path)
            previous_file_path = file_path

            for occ in doc.get("occurrences", []):
                symbol_id = occ.get("symbol", "")
                symbol_roles = occ.get("symbol_roles", 0)

                # Only process references (not definitions)
                if is_definition(symbol_roles):
                    continue

                # Canonicalize target symbol
                target_symbol = canonicalize_scip_id(symbol_id)

                if not target_symbol:
                    continue

                # ── Three-Outcome Bare Symbol Resolution ──────────────
                # OUTCOME A: Qualified reference (has backtick) — use directly
                # OUTCOME B: Bare reference + binding table — resolve or drop
                # OUTCOME C: No binding table — backtick filter safety net
                if '`' not in target_symbol:
                    bare_name = target_symbol.strip()
                    if file_path in file_bindings:
                        # OUTCOME B: binding table available
                        binding = file_bindings[file_path].get(bare_name)
                        if binding:
                            # Binding HIT — resolve through module-keyed index
                            resolved = self._resolve_binding_to_scip_id(
                                binding, bare_name, module_symbol_index,
                                importing_file_path=file_path,
                                source_roots=source_roots if HAS_SYMBOL_TABLE else None,
                            )
                            if resolved:
                                target_symbol = resolved
                                bare_resolved_count += 1
                            else:
                                # Target module/name not in graph (external)
                                bare_dropped_count += 1
                                continue
                        else:
                            # Binding MISS — local variable, drop it
                            bare_dropped_count += 1
                            continue
                    else:
                        # OUTCOME C: no binding table, backtick filter
                        bare_no_table_count += 1
                        continue

                # Get line and column number of the reference
                range_data = occ.get("range", [0, 0, 0])
                ref_line = range_data[0] if isinstance(range_data, list) else 0
                ref_column = range_data[1] if isinstance(range_data, list) and len(range_data) > 1 else 0

                # Find enclosing source symbol (the caller) using AST scope
                # resolver → SCIP definition line map → heuristic fallback.
                source_symbol = None

                # Parse the current file for AST-based resolution (both scope
                # resolution and edge classification share this parsed file).
                parsed_file = ast_cache.get_or_parse(file_path, repo_root)

                # Preferred path: AST-based structural scope resolution
                if parsed_file is not None:
                    scope = resolve_enclosing_scope(parsed_file, ref_line, ref_column)
                    if scope.enclosing_scope_line is not None:
                        # Look up the SCIP symbol at the scope's start line.
                        # Check range(-1, +2) for decorator/export keyword offset.
                        file_defs = scip_def_line_map.get(file_path, {})
                        for offset in (0, -1, 1):
                            candidate = file_defs.get(scope.enclosing_scope_line + offset)
                            if candidate:
                                source_symbol = candidate
                                scope_resolver_hits += 1
                                break
                        if not source_symbol:
                            scope_resolver_misses += 1
                    # else: module-level → falls through to module symbol below

                # Fallback: old heuristic (line-number nearest definition)
                if not source_symbol:
                    source_symbol = self._find_enclosing_definition(
                        file_path=file_path,
                        line=ref_line,
                        definitions=definitions_by_file.get(file_path, [])
                    )

                if not source_symbol:
                    # Last resort: attribute to module
                    source_symbol = self._make_module_symbol_id(file_path)

                # Don't create self-edges
                if source_symbol == target_symbol:
                    continue

                # Classify edge type using Tree-sitter syntactic context + SCIP symbol kind
                classification_source = "heuristic"
                if parsed_file is not None and ref_column is not None:
                    syntactic_ctx = classify_syntactic_context(
                        parsed_file, ref_line, ref_column, telemetry=telemetry
                    )
                    dep_type = resolve_edge_type(syntactic_ctx, target_symbol, symbol_roles)
                    classification_source = "tree_sitter"
                else:
                    # Fallback to heuristic if file can't be parsed or column unavailable
                    dep_type = self._determine_dependency_type_from_target(target_symbol, symbol_roles)

                telemetry.record_classification(dep_type, classification_source)

                # ── Import Visibility Check ─────────────────────────────
                # For cross-file non-import edges: verify that an import
                # relationship exists between the source and target files.
                # Import edges pass through unconditionally.
                if dep_type == EdgeType.IMPORT:
                    # Update visibility set for tree-sitter-classified imports
                    target_data = graph.get_symbol(target_symbol)
                    if target_data:
                        target_file_resolved = target_data.get("file_path", "")
                        if target_file_resolved and file_path != target_file_resolved:
                            import_file_pairs.add((file_path, target_file_resolved))
                elif file_path:
                    # Non-import cross-file edge: check visibility
                    target_data = graph.get_symbol(target_symbol)
                    target_file_resolved = (
                        target_data.get("file_path", "") if target_data else ""
                    )
                    if target_file_resolved and file_path != target_file_resolved:
                        display_name = graph._extract_display_name(target_symbol)
                        if not visibility_filter.check(
                            file_path,
                            target_file_resolved,
                            dep_type,
                            symbol_name=display_name,
                        ):
                            continue

                # Add edge: caller -> callee
                graph.add_dependency(
                    source_symbol=source_symbol,
                    target_symbol=target_symbol,
                    dependency_type=dep_type,
                    source_file=file_path,
                    source_line=ref_line,
                    source_column=ref_column,
                    classification_source=classification_source,
                )

        # Cleanup and log telemetry
        ast_cache.clear()
        total_scope_attempts = scope_resolver_hits + scope_resolver_misses
        if total_scope_attempts > 0:
            logger.info(
                f"[Scope Resolver] AST hits={scope_resolver_hits} "
                f"({scope_resolver_hits / total_scope_attempts * 100:.1f}%) "
                f"misses={scope_resolver_misses} (fell back to heuristic)"
            )
        telemetry.log_summary(logger, repo_root=repo_root)

        # Log import visibility filter summary (Tier 1 — always on)
        visibility_filter.log_summary(logger)

        # Log bare symbol resolution telemetry
        if bare_resolved_count or bare_dropped_count or bare_no_table_count:
            logger.info(
                f"[SymbolTable] Bare symbol resolution: "
                f"resolved={bare_resolved_count} "
                f"dropped={bare_dropped_count} "
                f"no_table={bare_no_table_count}"
            )

        # ==================== PASS 3: Package Discovery ====================
        # Runs after all symbol nodes and edges are built.
        try:
            from services.graph.package_discovery import discover_packages_and_build_graph_data

            if repo_root and os.path.isdir(repo_root):
                package_data = discover_packages_and_build_graph_data(
                    graph=graph,
                    source_root=repo_root,
                )
                graph.build_package_graph(package_data)
                logger.info(
                    f"[DependencyTracker] Package discovery: "
                    f"{graph.package_count} packages, "
                    f"{graph.package_edge_count} cross-package edges"
                )
        except Exception as e:
            # Package discovery is non-blocking -- log and continue
            logger.warning(f"[DependencyTracker] Package discovery failed: {e}")

        # ==================== PASS 4: Structural Edges (gated) ====================
        if self._emit_structural:
            contains_count = self._emit_containment_edges(graph, index)
            overrides_count = self._emit_override_edges(graph)
            logger.info(
                f"[DependencyTracker] Structural edges: "
                f"{contains_count} CONTAINS, {overrides_count} OVERRIDES"
            )

        return graph

    def _emit_containment_edges(
        self, graph: NetworkXDependencyGraph, index: Dict[str, Any]
    ) -> int:
        """
        Emit CONTAINS edges based on SCIP enclosing symbol relationships.

        Uses TWO sources for enclosing scope (priority order):
        1. SymbolInformation.enclosing_symbol from the SCIP index
           (future-proofing — neither scip-python nor scip-typescript
           currently populate this field, but the SCIP protobuf spec
           defines it and future indexer versions may emit it)
        2. Structural parsing via get_enclosing_scope() from scip_symbol_parser.py
           (sole production path today for both Python and TypeScript)

        Called AFTER all symbols have been added to the graph.

        Returns count of CONTAINS edges emitted.
        """
        count = 0
        stats = {
            "scip_resolved": 0, "fallback_resolved": 0,
            "unresolved": 0, "external_skipped": 0,
        }

        # Build lookup: symbol_id → enclosing_symbol from SCIP SymbolInformation
        scip_enclosing: Dict[str, str] = {}
        for doc in index.get("documents", []):
            for sym_info in doc.get("symbols", []):
                sym_id = sym_info.get("symbol", "")
                enclosing = sym_info.get("enclosing_symbol", "")
                if sym_id and enclosing:
                    scip_enclosing[sym_id] = enclosing

        for symbol_id, symbol_data in graph.iter_symbols():
            if symbol_data.get("is_external", False):
                stats["external_skipped"] += 1
                continue

            # Priority 1: SCIP-provided enclosing_symbol
            enclosing_id = scip_enclosing.get(symbol_id)
            resolution_source = "scip"

            # Priority 2: Structural parsing fallback
            if not enclosing_id:
                enclosing_id = get_enclosing_scope(symbol_id)
                resolution_source = "fallback"

            if not enclosing_id or not graph.has_symbol(enclosing_id):
                stats["unresolved"] += 1
                continue

            enclosing_data = graph.get_symbol(enclosing_id)
            contained_kind = symbol_data.get("kind", "")
            enclosing_kind = enclosing_data.get("kind", "") if enclosing_data else ""

            # Validate containment makes architectural sense
            valid_containment = (
                (enclosing_kind == "module" and contained_kind in ("class", "function")) or
                (enclosing_kind == "class" and contained_kind in ("method", "function"))
            )

            # L2-P2: TypeScript arrow function class fields are typed as "property"
            # by scip-typescript. Include class→property containment for TS symbols
            # so class member counts are accurate. CONTAINS means "is defined within,"
            # not "is a method of" — downstream analyses should filter by kind if
            # they need methods-only.
            if (
                not valid_containment
                and enclosing_kind == "class"
                and contained_kind == "property"
                and symbol_id.startswith(("scip-typescript ", "scip-javascript "))
            ):
                valid_containment = True

            if valid_containment:
                graph.add_dependency(
                    source_symbol=enclosing_id,    # container
                    target_symbol=symbol_id,        # contained
                    dependency_type=EdgeType.CONTAINS,
                )
                count += 1
                stats[f"{resolution_source}_resolved"] += 1

        logger.info(
            f"CONTAINS resolution: {stats['scip_resolved']} via SCIP enclosing_symbol, "
            f"{stats['fallback_resolved']} via ID parsing fallback, "
            f"{stats['unresolved']} unresolved, {stats['external_skipped']} external skipped"
        )
        # Note: enclosing_symbol is universally empty in current scip-python and
        # scip-typescript versions. ID parsing is the sole production path.
        # This warning only fires if a future indexer version starts populating
        # enclosing_symbol but does so incompletely.
        if stats["fallback_resolved"] > stats["scip_resolved"] and stats["scip_resolved"] > 0:
            logger.warning(
                "CONTAINS: ID parsing fallback dominated over SCIP enclosing_symbol. "
                "This may indicate incomplete SCIP indexing — check indexer version."
            )

        return count

    def _emit_override_edges(self, graph: NetworkXDependencyGraph) -> int:
        """
        Emit OVERRIDES edges: SubClass.method() → BaseClass.method()

        Algorithm:
        1. For each INHERITANCE or IMPLEMENTATION edge (child_class → parent_class):
           a. Get all methods in child_class (via get_enclosing_scope)
           b. Get all methods in parent_class
           c. For each method name in BOTH:
              → Emit OVERRIDES edge: child_method → parent_method

        Known limitation (L2): TypeScript override detection requires
        IMPLEMENTATION edges to survive the import filter. Current drop
        rate is ~87% because TS structural typing allows a class to satisfy
        an interface without importing it. Until the import filter policy
        is updated, inheritance-aware impact analysis is Python-only in
        practice.

        Returns count of OVERRIDES edges emitted.
        """
        count = 0

        # Collect methods by class (keyed by method display_name)
        class_methods: Dict[str, Dict[str, str]] = {}  # class_id → {method_name: method_id}

        for symbol_id, data in graph.iter_symbols():
            if data.get("kind") == "method":
                enclosing_class = get_enclosing_scope(symbol_id)
                if enclosing_class and graph.has_symbol(enclosing_class):
                    enclosing_data = graph.get_symbol(enclosing_class)
                    if enclosing_data and enclosing_data.get("kind") == "class":
                        method_name = graph.get_display_name(symbol_id)
                        if enclosing_class not in class_methods:
                            class_methods[enclosing_class] = {}
                        class_methods[enclosing_class][method_name] = symbol_id

        # Track emitted override pairs to prevent duplicates
        emitted_overrides: Set[Tuple[str, str]] = set()

        # For each inheritance/implementation edge, find matching methods
        for child_class, parent_class, edge_data in graph.iter_dependencies():
            dep_type = edge_data.get("dependency_type")
            if dep_type not in (EdgeType.INHERITANCE, EdgeType.IMPLEMENTATION):
                continue

            child_methods = class_methods.get(child_class, {})
            parent_methods = class_methods.get(parent_class, {})

            for method_name, child_method_id in child_methods.items():
                if method_name in parent_methods:
                    parent_method_id = parent_methods[method_name]
                    edge_pair = (child_method_id, parent_method_id)
                    if edge_pair in emitted_overrides:
                        continue
                    graph.add_dependency(
                        source_symbol=child_method_id,   # override
                        target_symbol=parent_method_id,   # base
                        dependency_type=EdgeType.OVERRIDES,
                    )
                    emitted_overrides.add(edge_pair)
                    count += 1

        return count

    def _find_enclosing_definition(
        self,
        file_path: str,
        line: int,
        definitions: List[Dict[str, Any]]
    ) -> Optional[str]:
        """
        Find the enclosing definition (function/method/class) for a line.
        
        Uses the definitions list (sorted by line) to find the innermost
        enclosing scope.
        """
        enclosing = None
        enclosing_line = -1
        
        for defn in definitions:
            if defn["line"] <= line <= defn.get("end_line", defn["line"] + 1000):
                # Prefer more specific (method over class over module)
                if enclosing is None:
                    enclosing = defn["symbol_id"]
                    enclosing_line = defn["line"]
                elif defn["line"] > enclosing_line:
                    # This definition starts later, so it's more nested
                    enclosing = defn["symbol_id"]
                    enclosing_line = defn["line"]
        
        return enclosing
    
    def _make_module_symbol_id(self, file_path: str) -> str:
        """Create a SCIP-style module symbol ID from file path."""
        # Convert path/to/file.py -> `path.to.file`/
        module_path = file_path.replace("/", ".").replace("\\", ".")
        if module_path.endswith(".py"):
            module_path = module_path[:-3]
        return f"scip-python python . 1.0.0 `{module_path}`/"
    
    def _resolve_binding_to_scip_id(
        self,
        binding: 'ImportBinding',
        bare_name: str,
        module_symbol_index: Dict[str, Dict[str, str]],
        importing_file_path: str = "",
        source_roots: Optional[List[str]] = None,
    ) -> Optional[str]:
        """
        Resolve an import binding to a SCIP symbol ID using the
        source-root-normalized, barrel-file-aware module-keyed index.

        O(1) lookup. No fuzzy matching. No prefix guessing.
        Source root normalization and ancestor indexing in Pass 1.75
        ensure that logical import paths match index keys directly.
        """
        module = binding.module_path
        name = binding.original_name or bare_name

        # Handle Python relative imports
        if module.startswith(".") and importing_file_path:
            module = self._resolve_relative_import(
                module, importing_file_path, source_roots=source_roots
            )

        # Direct lookup (handles both direct and barrel/ancestor imports)
        if module in module_symbol_index and name in module_symbol_index[module]:
            return module_symbol_index[module][name]

        # Try dotted <-> slash variants (cross-language normalization)
        slash_module = module.replace(".", "/")
        dotted_module = module.replace("/", ".")
        for variant in (slash_module, dotted_module):
            if variant != module and variant in module_symbol_index:
                if name in module_symbol_index[variant]:
                    return module_symbol_index[variant][name]

        return None

    @staticmethod
    def _detect_source_roots(index: dict) -> List[str]:
        """
        Detect Python source roots from __init__.py boundaries in the SCIP index.

        A source root is a directory that contains Python packages (subdirs with
        __init__.py) but is NOT itself a Python package (no __init__.py in parent).
        """
        # Collect all __init__.py paths from the index
        init_paths = set()
        for doc in index.get("documents", []):
            fp = doc.get("relative_path", "")
            if fp.endswith("__init__.py"):
                init_paths.add(fp)

        # Find directories that contain packages but aren't packages themselves
        roots = set()
        for init_path in init_paths:
            # This directory is a Python package
            pkg_dir = "/".join(init_path.split("/")[:-1])
            if not pkg_dir:
                continue

            # Walk up to find the source root boundary
            parts = pkg_dir.split("/")
            for i in range(len(parts) - 1, -1, -1):
                parent = "/".join(parts[:i]) if i > 0 else ""
                parent_init = f"{parent}/__init__.py" if parent else "__init__.py"
                if parent_init not in init_paths:
                    # Parent is NOT a package → this level is the source root
                    root = "/".join(parts[:i + 1]) if i >= 0 else ""
                    if root:
                        roots.add(root)
                    break

        # Also check common patterns
        py_dirs = set()
        for doc in index.get("documents", []):
            fp = doc.get("relative_path", "")
            if fp.endswith(".py"):
                parts = fp.split("/")
                for i in range(1, len(parts)):
                    py_dirs.add("/".join(parts[:i]))
        for d in py_dirs:
            if d.endswith("/src") or d == "src":
                roots.add(d)

        detected = sorted(roots, key=len)
        if detected:
            logger.info(f"[SourceRoots] Detected: {detected}")
        return detected if detected else [""]

    @staticmethod
    def _resolve_relative_import(
        module: str, importing_file_path: str,
        source_roots: Optional[List[str]] = None,
    ) -> str:
        """
        Resolve Python relative import to absolute LOGICAL module path.

        Source roots are stripped so the output matches the normalized index.

        Examples (with source_root="historepo_ai/src"):
          "."      + "historepo_ai/src/services/temporal/tracker.py" → "services.temporal"
          ".utils" + "historepo_ai/src/services/temporal/tracker.py" → "services.temporal.utils"
          ".."     + "historepo_ai/src/services/temporal/tracker.py" → "services"
        """
        dots = len(module) - len(module.lstrip("."))
        remainder = module[dots:]

        # Strip source root from importing file path to get logical path
        logical_path = importing_file_path.replace("\\", "/")
        if source_roots:
            for root in sorted(source_roots, key=len, reverse=True):
                prefix = root + "/" if root else ""
                if logical_path.startswith(prefix):
                    logical_path = logical_path[len(prefix):]
                    break

        parts = logical_path.split("/")
        parts = parts[:-1]  # Remove filename

        levels_up = dots - 1
        if levels_up > 0 and levels_up < len(parts):
            parts = parts[:-levels_up]

        base = ".".join(parts)
        if remainder:
            return f"{base}.{remainder}" if base else remainder
        return base

    def _determine_dependency_type_from_target(
        self,
        target_symbol: str,
        symbol_roles: int
    ) -> str:
        """Determine dependency type based on target symbol structure (legacy heuristic fallback)."""
        from services.scip.scip_symbol_parser import determine_symbol_type, SymbolType

        # Import
        if symbol_roles & SCIPSymbolRole.IMPORT:
            return EdgeType.IMPORT

        symbol_type = determine_symbol_type(target_symbol)

        # Class instantiation (target is a class) — best guess without AST context
        if symbol_type == SymbolType.CLASS:
            return EdgeType.INSTANTIATION

        # Method/function call
        if symbol_type in (SymbolType.FUNCTION, SymbolType.METHOD):
            return EdgeType.CALL

        # Default to reference
        return EdgeType.REFERENCE
    
    def _extract_display_name(self, symbol_id: str) -> str:
        """Extract human-friendly display name from SCIP symbol ID using type-first parsing."""
        from services.scip.scip_symbol_parser import extract_display_name
        return extract_display_name(symbol_id)
    
    def _find_enclosing_source_symbol(
        self,
        occ: Dict[str, Any],
        definitions: Dict[str, Dict[str, Any]],
        file_path: str,
        doc_symbols: Dict[str, Any]
    ) -> Optional[str]:
        """Find the enclosing definition that contains this reference."""
        ref_line = occ.get("range", {}).get("start", {}).get("line", 0)
        
        # Find the closest definition that starts before this reference
        best_match = None
        best_line = -1
        
        for sym_id, def_occ in definitions.items():
            def_line = def_occ.get("range", {}).get("start", {}).get("line", 0)
            if def_line <= ref_line and def_line > best_line:
                best_line = def_line
                best_match = sym_id
        
        return best_match
    
    def _extract_project_root(self, symbol_id: str, file_path: str) -> str:
        """
        Extract the sub-project root for a symbol.

        For TypeScript: SCIP symbol ID token 3 (npm package name)
          e.g., "scip-typescript npm portcullis-vscode 1.0.0 ..." → "portcullis-vscode"

        For Python: first path component from file_path
          e.g., "historepo_ai/src/services/graph/..." → "historepo_ai"

        This assumes a flat structure of projects at the repo root (historepo_ai,
        historepo-vscode, portcullis-codex, portcullis_ui).
        """
        # TypeScript: extract npm package name from SCIP symbol ID
        if symbol_id.startswith(("scip-typescript npm ", "scip-javascript npm ")):
            parts = symbol_id.split(" ", 4)
            if len(parts) >= 4:
                return parts[2]  # npm package name

        # Python: extract first path component
        if file_path and "/" in file_path:
            return file_path.split("/")[0]

        return "unknown"

    def _is_local_project_symbol(self, symbol_id: str) -> bool:
        """Check if symbol is from the local project (not stdlib/external).

        SCIP symbol prefixes by language:
          Python:     scip-python python . <version> ...   (local project)
                      scip-python python python-stdlib ... (stdlib — excluded)
                      scip-python python <pkg> ...         (third-party — excluded)
          TypeScript: scip-typescript npm <package> ...    (local when package
                      matches a project workspace name, external otherwise)
          JavaScript: scip-javascript npm <package> ...    (same pattern as TS)

        The approach: accept any SCIP symbol whose third token (the package /
        manager field) is NOT a known standard-library or runtime prefix.
        Local variables ("local N") are handled separately — they are accepted
        here but filtered out by the architectural-category check downstream.
        """
        if symbol_id.startswith("local "):
            return True

        # Python local-project symbols
        if symbol_id.startswith("scip-python python . "):
            return True
        if symbol_id.startswith("scip-python python local"):
            return True

        # Reject Python stdlib / well-known third-party
        if symbol_id.startswith("scip-python python python-stdlib"):
            return False
        if symbol_id.startswith("scip-python python "):
            # Third-party packages like "scip-python python pytest ..."
            return False

        # TypeScript / JavaScript project-local symbols.
        # Accept npm workspace packages; reject the language runtime itself.
        _TS_RUNTIME_PREFIXES = (
            "scip-typescript npm typescript ",
            "scip-typescript npm @types/",
            "scip-javascript npm typescript ",
        )
        if symbol_id.startswith(("scip-typescript npm ", "scip-javascript npm ")):
            for rt in _TS_RUNTIME_PREFIXES:
                if symbol_id.startswith(rt):
                    return False
            return True

        # Fallback: accept any SCIP symbol from an unknown indexer
        if symbol_id.startswith("scip-"):
            return True

        return False
    
    def _determine_category_from_scip(
        self, 
        symbol_id: str, 
        resolved: Optional["ResolvedSymbolInfo"] = None
    ) -> str:
        """
        Determine symbol category from SCIP symbol ID structure.
        
        Returns one of:
        - class: Class definitions
        - method: Methods within classes
        - function: Standalone functions
        - module: Module-level symbols
        - parameter: Function/method parameters
        - property: Class attributes
        - variable: Other variables
        - local: Local variables
        - constant: Constants
        """
        import re
        
        if resolved and resolved.category and resolved.category.value != "unknown":
            return resolved.category.value
        
        # Parameter: ends with ().(name)
        if re.search(r'\.\([^)]+\)$', symbol_id):
            return "parameter"
        
        # Method: has # followed by name()
        if re.search(r'#[^#(]+\(\)', symbol_id):
            return "method"
        
        # Class: ends with # (after class name)
        if re.search(r'/[^/]+#$', symbol_id):
            return "class"
        
        # Property: has # but no ()
        if '#' in symbol_id and '()' not in symbol_id:
            return "property"
        
        # Function: has () but no #
        if '()' in symbol_id and '#' not in symbol_id:
            return "function"
        
        # Module: ends with /
        if symbol_id.rstrip().endswith('/'):
            return "module"
        
        # Check for constants (ALL_CAPS)
        name = self._extract_display_name(symbol_id)
        if name.isupper() and '_' in name:
            return "constant"
        
        return "variable"
    
    def _determine_visibility(self, sym: Dict) -> str:
        """
        Determine symbol visibility from Python naming conventions.
        
        Python visibility rules:
        - Names starting with __ (but not ending with __) are private (name-mangled)
        - Names starting with _ are protected/private
        - Names starting with __ and ending with __ are special/magic (public)
        - Everything else is public
        
        Args:
            sym: Symbol dict from SCIP (may have 'symbol' or occurrence data)
            
        Returns:
            'public' or 'private'
        """
        # Try to get the symbol name from various sources
        symbol_id = ""
        if isinstance(sym, dict):
            symbol_id = sym.get('symbol', '') or sym.get('symbol_id', '')
        elif isinstance(sym, str):
            symbol_id = sym
        
        # Extract the display name from the symbol ID
        display_name = self._extract_display_name(symbol_id)
        
        if not display_name:
            # Default to public if we can't determine
            return 'public'
        
        # Check Python naming conventions
        # __name__ (dunder methods) are public
        if display_name.startswith('__') and display_name.endswith('__'):
            return 'public'
        
        # __name (name-mangled) are private
        if display_name.startswith('__'):
            return 'private'
        
        # _name (single underscore) are conventionally private
        if display_name.startswith('_'):
            return 'private'
        
        # Everything else is public
        return 'public'
    
    def _determine_dependency_type(self, occ: Dict[str, Any], target_symbol: str) -> str:
        """Determine the type of dependency from occurrence data."""
        roles = occ.get("symbol_roles", 0)
        ROLE_IMPORT = 1 << 1

        if roles & ROLE_IMPORT:
            return EdgeType.IMPORT

        # Infer from target symbol structure
        if "#" in target_symbol and "()" in target_symbol:
            return EdgeType.CALL
        elif target_symbol.endswith("#"):
            return EdgeType.INSTANTIATION

        return EdgeType.REFERENCE
    
    def _determine_dependency_type_enhanced(
    self,
    source_symbol: str,
    target_symbol: str,
    occ: Dict[str, Any],
    doc_symbols: Dict[str, Any]
    ) -> str:
        """
        Determine dependency type from SCIP occurrence data with enhanced detection.

        NOTE: This method is a legacy heuristic kept for backward compatibility.
        The primary classification path uses Tree-sitter AST context analysis
        via syntactic_context_classifier.py (see Pass 2 in _build_graph_from_index).
        """
        roles = occ.get("symbol_roles", 0)
        ROLE_IMPORT = 0x02
        ROLE_DEFINITION = 0x01

        # === Priority 1: Import (explicit in SCIP) ===
        if roles & ROLE_IMPORT:
            return EdgeType.IMPORT

        # === Priority 2: Inheritance ===
        source_is_class = source_symbol.endswith("#") and "()" not in source_symbol
        target_is_class = target_symbol.endswith("#") and "()" not in target_symbol

        if source_is_class and target_is_class:
            return EdgeType.INHERITANCE

        # === Priority 3: Instantiation ===
        if target_is_class and not (roles & ROLE_DEFINITION):
            return EdgeType.INSTANTIATION

        # === Priority 4: Call ===
        if "()" in target_symbol or "()." in target_symbol:
            return EdgeType.CALL

        # === Default: Type reference ===
        return EdgeType.TYPE_REFERENCE
    
    def _extract_module_path(self, symbol_id: str, file_path: str) -> str:
        """Extract module path from symbol ID or file path.

        For Python, the backtick content in the SCIP ID is the dot-separated
        module path (e.g., ``services.graph.dependency_graph``).

        For TypeScript, the backtick content is just the filename
        (e.g., ``protocol.ts``), so we fall through to the file_path branch
        which builds a full dot-separated path and strips the extension.
        """
        import re

        _TS_EXTENSIONS = ('.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs')

        # Try to extract from backticks in symbol ID
        module_match = re.search(r'`([^`]+)`', symbol_id)
        if module_match:
            backtick_val = module_match.group(1)
            # For TS, the backtick value is just the filename — skip it and
            # fall through to the file_path-based module path below.
            if not any(backtick_val.endswith(ext) for ext in _TS_EXTENSIONS):
                return backtick_val

        # Fall back to file path (works for both Python and TypeScript)
        if file_path:
            module = file_path.replace('/', '.').replace('\\', '.')
            # Strip known source-code extensions
            if module.endswith('.py'):
                module = module[:-3]
            else:
                for ext in _TS_EXTENSIONS:
                    if module.endswith(ext):
                        module = module[:-len(ext)]
                        break
            return module

        return ""
    
    def _build_qualified_name(self, symbol_id: str, file_path: str) -> str:
        """Build fully qualified name for a symbol."""
        parts = []
        
        module_path = self._extract_module_path(symbol_id, file_path)
        if module_path:
            parts.append(module_path)
        
        display_name = self._extract_display_name(symbol_id)
        parts.append(display_name)
        
        return ".".join(parts)
    
    # ==================== Analysis Methods ====================
    
    def predict_impact(
        self,
        symbol: str,
        graph: Any
    ) -> Dict[str, Any]:
        """Predict the impact of changing a symbol."""
        if isinstance(graph, NetworkXDependencyGraph):
            impact = graph.analyze_impact(symbol)
            return {
                "symbol": symbol,
                "direct_dependents": impact.direct_dependents,
                "transitive_dependents": impact.transitive_dependents,
                "affected_files": impact.affected_files,
                "risk_level": impact.risk_level.value if hasattr(impact.risk_level, 'value') else str(impact.risk_level),
                "risk_score": impact.risk_score
            }
        
        # Legacy fallback
        return {
            "symbol": symbol,
            "direct_dependents": 0,
            "transitive_dependents": 0,
            "affected_files": [],
            "risk_level": "unknown",
            "risk_score": 0.0
        }
    
    def get_coupling_metrics(
        self, 
        graph: "NetworkXDependencyGraph"
    ) -> Dict[str, Any]:
        """Get coupling metrics from the graph."""
        metrics = graph.get_coupling_metrics()
        return {
            "total_symbols": metrics.total_symbols,
            "total_dependencies": metrics.total_dependencies,
            "average_in_degree": metrics.average_in_degree,
            "average_out_degree": metrics.average_out_degree,
            "max_in_degree": metrics.max_in_degree,
            "max_out_degree": metrics.max_out_degree,
            "most_depended_on": metrics.most_depended_on[:10] if isinstance(metrics.most_depended_on, list) else [],
            "most_dependent": metrics.most_dependent[:10] if isinstance(metrics.most_dependent, list) else [],
            "hotspots": metrics.hotspots[:10] if isinstance(metrics.hotspots, list) else []
        }
    
    async def track_dependency_evolution(
        self,
        commits: List[str]
    ) -> List[Dict[str, Any]]:
        """Track how dependencies evolve across commits."""
        evolution = []
        
        for commit in commits:
            graph = await self.build_graph_at_commit(commit)
            metrics = self.get_coupling_metrics(graph)
            evolution.append({
                "commit": commit,
                "metrics": metrics
            })
        
        return evolution
    
    # ==================== Legacy Compatibility ====================
    
    async def build_graph_at_commit_legacy(
        self, 
        commit_hash: str
    ) -> DependencyGraph:
        """Build a legacy DependencyGraph for backward compatibility."""
        nx_graph = await self.build_graph_at_commit(commit_hash)
        return nx_graph.to_dependency_graph()