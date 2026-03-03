"""
Syntactic Context Classifier

Takes SCIP occurrence coordinates (file, line, column) and determines the
syntactic context using Tree-sitter AST analysis. This replaces the heuristic
edge type classification that infers edge types from SCIP symbol ID patterns.

Architecture:
- SCIP provides: "Symbol X is referenced at file F, line L, column C"
- This classifier provides: "At (F, L, C), the syntactic context is CALL /
  INSTANTIATION / INHERITANCE / TYPE_REFERENCE / etc."
- The combination of SCIP's symbol type + this classifier's syntactic context
  produces deterministic edge type classification.
"""

from __future__ import annotations

import logging
import time
from enum import Enum
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from tree_sitter import Language, Parser, Node

# Import language modules — pre-compiled grammar packages (v0.22+ API)
# These are optional: only the installed grammars will be registered.
import tree_sitter_python

try:
    import tree_sitter_typescript
except ImportError:
    tree_sitter_typescript = None  # type: ignore[assignment]

try:
    import tree_sitter_java
except ImportError:
    tree_sitter_java = None  # type: ignore[assignment]

try:
    import tree_sitter_go
except ImportError:
    tree_sitter_go = None  # type: ignore[assignment]

try:
    import tree_sitter_rust
except ImportError:
    tree_sitter_rust = None  # type: ignore[assignment]

try:
    import tree_sitter_c
except ImportError:
    tree_sitter_c = None  # type: ignore[assignment]

from portcullis_engine.enrichment.edge_types import EdgeType
from portcullis_engine.enrichment.node_types import (
    PARAMETER_NODE_TYPES,
    FUNCTION_LIKE_NODES,
    GENERIC_ARGUMENT_NODES,
)
from portcullis_engine.enrichment.scip_symbol_utils import determine_symbol_type, SymbolType

logger = logging.getLogger(__name__)


class SyntacticContext(Enum):
    """
    The syntactic context in which a symbol reference appears.

    This is distinct from the edge type (InteractionType). The edge type is
    determined by COMBINING the syntactic context with SCIP's symbol kind.

    Example:
    - SyntacticContext.CALL_EXPRESSION + SCIP symbol is a class -> INSTANTIATION
    - SyntacticContext.CALL_EXPRESSION + SCIP symbol is a function -> CALL
    - SyntacticContext.TYPE_ANNOTATION + any SCIP symbol -> TYPE_REFERENCE
    - SyntacticContext.BASE_CLASS_LIST + SCIP symbol is a class -> INHERITANCE
    """
    CALL_EXPRESSION = "call_expression"
    TYPE_ANNOTATION = "type_annotation"
    BASE_CLASS_LIST = "base_class_list"
    IMPLEMENTS_CLAUSE = "implements_clause"
    ASSIGNMENT_TARGET = "assignment_target"
    ARGUMENT = "argument"
    PARAMETER_TYPE = "parameter_type"
    RETURN_TYPE = "return_type"
    DECORATOR = "decorator"
    IMPORT_STATEMENT = "import_statement"
    ATTRIBUTE_ACCESS = "attribute_access"
    GENERIC_REFERENCE = "generic_reference"


# ─── Language Registry ───────────────────────────────────────────────────────

LANGUAGE_REGISTRY: dict[str, Language] = {}


def _init_language_registry():
    """Initialize the language registry with all available grammars."""
    global LANGUAGE_REGISTRY

    registry = {}

    # Python
    py_lang = Language(tree_sitter_python.language())
    registry["py"] = py_lang
    registry["pyi"] = py_lang

    # TypeScript — separate grammars for .ts and .tsx
    if tree_sitter_typescript is not None:
        registry["ts"] = Language(tree_sitter_typescript.language_typescript())
        registry["mts"] = registry["ts"]
        registry["tsx"] = Language(tree_sitter_typescript.language_tsx())

        # JavaScript — uses TypeScript grammar (superset)
        registry["js"] = registry["ts"]
        registry["mjs"] = registry["ts"]
        registry["jsx"] = registry["tsx"]

    # Java
    if tree_sitter_java is not None:
        registry["java"] = Language(tree_sitter_java.language())

    # Go
    if tree_sitter_go is not None:
        registry["go"] = Language(tree_sitter_go.language())

    # Rust
    if tree_sitter_rust is not None:
        registry["rs"] = Language(tree_sitter_rust.language())

    # C
    if tree_sitter_c is not None:
        c_lang = Language(tree_sitter_c.language())
        registry["c"] = c_lang
        registry["h"] = c_lang

    LANGUAGE_REGISTRY = registry


_init_language_registry()


# ─── File-Level AST Cache ────────────────────────────────────────────────────

@dataclass
class ParsedFile:
    """Cached parse result for a single source file."""
    tree: object          # tree_sitter.Tree
    source_bytes: bytes
    language_key: str


class FileASTCache:
    """
    LRU-bounded cache of parsed Tree-sitter ASTs during a single graph
    construction pass.

    One cache per _build_graph_from_index() call. Each concurrent worker gets
    its own instance (do NOT share across workers — different commits have
    different file contents for the same path).

    THREAD SAFETY: Tree-sitter's Parser object is NOT thread-safe. Each worker
    MUST have its own FileASTCache.
    """

    def __init__(self, max_size: int = 4, telemetry=None):
        """
        Args:
            max_size: Maximum parsed files to hold in memory simultaneously.
            telemetry: Optional EnrichmentTelemetry for metrics.
        """
        self._cache: dict[str, ParsedFile] = {}
        self._access_order: list[str] = []
        self._max_size = max_size
        self._parser = Parser()
        self._telemetry = telemetry

    def get_or_parse(self, file_path: str, repo_root: str) -> Optional[ParsedFile]:
        """
        Get the parsed AST for a file, parsing it if not cached.

        Args:
            file_path: Repo-relative path (e.g., "src/services/user_service.py")
            repo_root: Absolute path to the repository root
        """
        if file_path in self._cache:
            self._access_order.remove(file_path)
            self._access_order.append(file_path)
            if self._telemetry:
                self._telemetry.record_cache_hit()
            return self._cache[file_path]

        if self._telemetry:
            self._telemetry.record_cache_miss()

        # Determine language from extension
        ext = Path(file_path).suffix.lstrip(".")
        if ext not in LANGUAGE_REGISTRY:
            logger.debug(f"Unsupported language extension: .{ext} for {file_path}")
            if self._telemetry:
                self._telemetry.files_unsupported_language += 1
            return None

        language = LANGUAGE_REGISTRY[ext]

        # Read source file
        abs_path = Path(repo_root) / file_path
        try:
            source_bytes = abs_path.read_bytes()
        except (FileNotFoundError, PermissionError, OSError) as e:
            logger.warning(f"Cannot read file for AST parsing: {file_path}: {e}")
            if self._telemetry:
                self._telemetry.files_unreadable += 1
            return None

        # Parse with Tree-sitter
        self._parser.language = language
        parse_start = time.perf_counter()
        tree = self._parser.parse(source_bytes)
        parse_elapsed_ms = (time.perf_counter() - parse_start) * 1000
        if self._telemetry:
            self._telemetry.record_parse(parse_elapsed_ms)

        # TSX Fallback for .ts files that contain JSX
        if tree.root_node.has_error and ext in ("ts", "mts") and "tsx" in LANGUAGE_REGISTRY:
            tsx_language = LANGUAGE_REGISTRY["tsx"]
            self._parser.language = tsx_language
            tsx_tree = self._parser.parse(source_bytes)
            if not tsx_tree.root_node.has_error:
                logger.info(f"File {file_path} parsed with TSX fallback grammar")
                tree = tsx_tree
                ext = "tsx"
                if self._telemetry:
                    self._telemetry.tsx_fallback_used += 1
            else:
                logger.debug(f"File {file_path} has parse errors in both TS and TSX grammars")

        if tree.root_node.has_error:
            if self._telemetry:
                self._telemetry.files_parse_errors += 1

        parsed = ParsedFile(tree=tree, source_bytes=source_bytes, language_key=ext)

        # Evict LRU entry if at capacity
        if len(self._cache) >= self._max_size:
            evict_key = self._access_order.pop(0)
            del self._cache[evict_key]
            if self._telemetry:
                self._telemetry.record_cache_eviction()

        self._cache[file_path] = parsed
        self._access_order.append(file_path)
        return parsed

    def evict(self, file_path: str):
        """Explicitly evict a file from the cache."""
        if file_path in self._cache:
            del self._cache[file_path]
            self._access_order.remove(file_path)

    def clear(self):
        """Clear all cached parse results."""
        self._cache.clear()
        self._access_order.clear()


# ─── Syntactic Context Classification ────────────────────────────────────────

# Language-specific AST node type mappings.

# Parent node types that indicate a CALL context
CALL_PARENTS: dict[str, set[str]] = {
    "py":   {"call"},
    "ts":   {"call_expression", "arguments", "new_expression"},
    "tsx":  {"call_expression", "arguments", "new_expression"},
    "js":   {"call_expression", "arguments", "new_expression"},
    "jsx":  {"call_expression", "arguments", "new_expression"},
    "java": {"method_invocation", "object_creation_expression", "argument_list"},
    "go":   {"call_expression", "argument_list"},
    "rs":   {"call_expression", "arguments"},
    "c":    {"call_expression", "argument_list"},
}

# Parent node types that indicate a TYPE ANNOTATION context
TYPE_ANNOTATION_PARENTS: dict[str, set[str]] = {
    "py":   {"type"},
    "ts":   {"type_annotation", "type_reference", "type_identifier", "generic_type",
             "intersection_type", "union_type", "predefined_type"},
    "tsx":  {"type_annotation", "type_reference", "type_identifier", "generic_type",
             "intersection_type", "union_type", "predefined_type"},
    "js":   set(),
    "jsx":  set(),
    "java": {"type_identifier", "generic_type", "array_type", "scoped_type_identifier"},
    "go":   {"type_identifier", "qualified_type", "pointer_type", "slice_type", "array_type"},
    "rs":   {"type_identifier", "scoped_type_identifier", "generic_type", "reference_type"},
    "c":    {"type_identifier"},
}

# Ancestor patterns for INHERITANCE classification
INHERITANCE_ANCESTOR_PATTERNS: dict[str, list[tuple[str, ...]]] = {
    "py":   [("argument_list", "class_definition")],
    "ts":   [("extends_clause",)],
    "tsx":  [("extends_clause",)],
    "js":   [("extends_clause",)],
    "jsx":  [("extends_clause",)],
    "java": [("superclass",), ("super_interfaces",)],
    "go":   [],
    "rs":   [("trait_bounds",)],
    "c":    [],
}

# Node types that indicate IMPLEMENTS clause (distinct from EXTENDS)
IMPLEMENTS_ANCESTOR_PATTERNS: dict[str, list[tuple[str, ...]]] = {
    "ts":   [("implements_clause",)],
    "tsx":  [("implements_clause",)],
    "java": [("super_interfaces",)],
}

# Node types for DECORATOR context
DECORATOR_PARENTS: dict[str, set[str]] = {
    "py":   {"decorator"},
    "ts":   {"decorator"},
    "tsx":  {"decorator"},
    "java": {"annotation", "marker_annotation"},
    "rs":   {"attribute_item"},
}

# Return type annotation contexts
RETURN_TYPE_PARENTS: dict[str, set[str]] = {
    "py":   {"return_type"},
    "ts":   {"return_type"},
    "tsx":  {"return_type"},
    "java": set(),
    "go":   {"result"},
    "rs":   {"return_type"},
}

# Miss indicators for soft retry
MISS_INDICATORS = frozenset({
    "module", "program", "comment", "line_comment", "block_comment",
    "expression_statement", "ERROR"
})


def classify_syntactic_context(
    parsed_file: ParsedFile,
    line: int,
    column: int,
    telemetry=None,
) -> SyntacticContext:
    """
    Determine the syntactic context of a symbol reference at a given position.

    Args:
        parsed_file: The pre-parsed Tree-sitter AST and source bytes.
        line: 0-indexed line number of the reference.
        column: 0-indexed column number of the reference.
        telemetry: Optional EnrichmentTelemetry for soft retry metrics.

    Returns:
        A SyntacticContext enum value describing how the symbol is used.
    """
    tree = parsed_file.tree
    lang_key = parsed_file.language_key

    # Find the leaf node at the given position
    point = (line, column)
    node: Optional[Node] = tree.root_node.descendant_for_point_range(point, point)

    if node is None:
        logger.debug(f"No AST node at ({line}, {column}) in {lang_key} file")
        return SyntacticContext.GENERIC_REFERENCE

    # ── Soft Retry for Offset Drift ──────────────────────────────────────
    if node.type in MISS_INDICATORS:
        retried = False
        if column > 0:
            prev_point = (line, column - 1)
            retry_node = tree.root_node.descendant_for_point_range(prev_point, prev_point)
            if retry_node is not None and retry_node.type not in MISS_INDICATORS:
                node = retry_node
                retried = True
            else:
                next_point = (line, column + 1)
                retry_node = tree.root_node.descendant_for_point_range(next_point, next_point)
                if retry_node is not None and retry_node.type not in MISS_INDICATORS:
                    node = retry_node
                    retried = True
        else:
            next_point = (line, column + 1)
            retry_node = tree.root_node.descendant_for_point_range(next_point, next_point)
            if retry_node is not None and retry_node.type not in MISS_INDICATORS:
                node = retry_node
                retried = True

        if telemetry:
            telemetry.record_soft_retry(succeeded=retried)

    # ── Walk the ancestry chain ──────────────────────────────────────────
    MAX_ANCESTOR_DEPTH = 6

    ancestors: list[Node] = []
    current = node.parent
    for _ in range(MAX_ANCESTOR_DEPTH):
        if current is None:
            break
        ancestors.append(current)
        current = current.parent

    ancestor_types = [a.type for a in ancestors]

    # ── Priority 1: IMPORT ───────────────────────────────────────────────
    import_node_types = {
        "import_statement", "import_from_statement",  # Python
        "import_declaration", "import_specifier",      # TS/JS
    }
    for at in ancestor_types:
        if at in import_node_types:
            return SyntacticContext.IMPORT_STATEMENT

    # ── Priority 2: DECORATOR ────────────────────────────────────────────
    decorator_set = DECORATOR_PARENTS.get(lang_key, set())
    for at in ancestor_types:
        if at in decorator_set:
            return SyntacticContext.DECORATOR

    # ── Priority 3: RETURN TYPE ──────────────────────────────────────────
    is_inside_generic = any(a.type in GENERIC_ARGUMENT_NODES for a in ancestors)
    if not is_inside_generic:
        if lang_key in ("py", "pyi"):
            for i, ancestor in enumerate(ancestors):
                if ancestor.type == "type" and ancestor.parent is not None:
                    parent = ancestor.parent
                    if parent.type in ("function_definition", "async_function_definition"):
                        ret_field = parent.child_by_field_name("return_type")
                        if ret_field is not None and ret_field.id == ancestor.id:
                            return SyntacticContext.RETURN_TYPE
        elif lang_key in ("ts", "tsx", "js", "jsx", "mts", "mjs"):
            for i, ancestor in enumerate(ancestors):
                if ancestor.type == "type_annotation" and ancestor.parent is not None:
                    parent = ancestor.parent
                    if parent.type in ("function_declaration", "method_definition",
                                       "arrow_function", "function", "function_signature"):
                        ret_field = parent.child_by_field_name("return_type")
                        if ret_field is not None and ret_field.id == ancestor.id:
                            return SyntacticContext.RETURN_TYPE
        else:
            return_type_set = RETURN_TYPE_PARENTS.get(lang_key, set())
            for at in ancestor_types:
                if at in return_type_set:
                    return SyntacticContext.RETURN_TYPE

    # ── Priority 3b: PARAMETER TYPE (Contract Surface) ─────────────────
    lang_param_containers = PARAMETER_NODE_TYPES.get(lang_key, set())
    if lang_param_containers:
        is_inside_generic = False
        for ancestor in ancestors:
            if ancestor.type in GENERIC_ARGUMENT_NODES:
                is_inside_generic = True
                break
            if ancestor.type in lang_param_containers:
                return SyntacticContext.PARAMETER_TYPE

    # ── Priority 4: IMPLEMENTS ──────────────────────────────────────────
    implements_patterns = IMPLEMENTS_ANCESTOR_PATTERNS.get(lang_key, [])
    for pattern in implements_patterns:
        for i, at in enumerate(ancestor_types):
            if at == pattern[0]:
                return SyntacticContext.IMPLEMENTS_CLAUSE

    # ── Priority 4b: INHERITANCE ─────────────────────────────────────────
    inheritance_patterns = INHERITANCE_ANCESTOR_PATTERNS.get(lang_key, [])
    for pattern in inheritance_patterns:
        for i, at in enumerate(ancestor_types):
            if at == pattern[0]:
                if len(pattern) == 1:
                    return SyntacticContext.BASE_CLASS_LIST
                if i + 1 < len(ancestor_types) and ancestor_types[i + 1] == pattern[1]:
                    return SyntacticContext.BASE_CLASS_LIST

    # ── Priority 5: TYPE ANNOTATION ──────────────────────────────────────
    type_set = TYPE_ANNOTATION_PARENTS.get(lang_key, set())
    for at in ancestor_types:
        if at in type_set:
            return SyntacticContext.TYPE_ANNOTATION

    # ── Priority 6: CALL EXPRESSION ──────────────────────────────────────
    call_set = CALL_PARENTS.get(lang_key, set())
    for i, at in enumerate(ancestor_types):
        if at in call_set:
            if _is_callee_position(node, ancestors[i], lang_key):
                if _is_callee_qualifier(node, ancestors, i):
                    return SyntacticContext.ATTRIBUTE_ACCESS
                return SyntacticContext.CALL_EXPRESSION
            else:
                return SyntacticContext.ARGUMENT

    # ── Priority 7: ASSIGNMENT TARGET ────────────────────────────────────
    assignment_types = {
        "assignment", "augmented_assignment",
        "assignment_expression", "variable_declarator",
        "local_variable_declaration",
        "short_var_declaration", "assignment_statement",
        "let_declaration", "static_item",
        "declaration", "init_declarator",
    }
    for i, at in enumerate(ancestor_types):
        if at in assignment_types:
            if _is_lhs_of_assignment(node, ancestors[i], lang_key):
                return SyntacticContext.ASSIGNMENT_TARGET

    # ── Priority 8: ATTRIBUTE ACCESS ─────────────────────────────────────
    attribute_types = {
        "attribute", "member_expression", "field_expression",
        "field_access", "selector_expression",
    }
    for at in ancestor_types:
        if at in attribute_types:
            return SyntacticContext.ATTRIBUTE_ACCESS

    # ── Fallback ─────────────────────────────────────────────────────────
    return SyntacticContext.GENERIC_REFERENCE


# ─── Edge Type Resolution ────────────────────────────────────────────────────

def resolve_edge_type(
    syntactic_context: SyntacticContext,
    target_symbol: str,
    symbol_roles: int,
) -> str:
    """
    Determine the final edge type by combining syntactic context (Tree-sitter)
    with SCIP symbol kind (from symbol ID patterns).

    Args:
        syntactic_context: The AST-derived context from classify_syntactic_context()
        target_symbol: The SCIP symbol ID string of the referenced symbol
        symbol_roles: The SCIP symbol_roles bitmask

    Returns:
        Edge type string from EdgeType constants.
    """
    # IMPORT takes absolute precedence — SCIP's signal is authoritative
    ROLE_IMPORT = 2  # bit 1
    if symbol_roles & ROLE_IMPORT:
        return EdgeType.IMPORT

    # Determine symbol kind from canonical SCIP parser
    symbol_type = determine_symbol_type(target_symbol)
    is_class_symbol = symbol_type == SymbolType.CLASS
    is_function_symbol = symbol_type in (SymbolType.FUNCTION, SymbolType.METHOD)

    # Direct mapping for contexts that don't depend on symbol kind
    context_to_edge = {
        SyntacticContext.IMPORT_STATEMENT: EdgeType.IMPORT,
        SyntacticContext.BASE_CLASS_LIST: EdgeType.INHERITANCE,
        SyntacticContext.IMPLEMENTS_CLAUSE: EdgeType.IMPLEMENTATION,
        SyntacticContext.TYPE_ANNOTATION: EdgeType.TYPE_REFERENCE,
        SyntacticContext.PARAMETER_TYPE: EdgeType.PARAMETER_TYPE,
        SyntacticContext.RETURN_TYPE: EdgeType.RETURN_TYPE,
        SyntacticContext.DECORATOR: EdgeType.CALL,
        SyntacticContext.ASSIGNMENT_TARGET: EdgeType.ASSIGNMENT,
        SyntacticContext.ARGUMENT: EdgeType.ARGUMENT,
        SyntacticContext.ATTRIBUTE_ACCESS: EdgeType.ATTRIBUTE_ACCESS,
    }

    if syntactic_context in context_to_edge:
        return context_to_edge[syntactic_context]

    # CALL_EXPRESSION: depends on whether target is a class or function
    if syntactic_context == SyntacticContext.CALL_EXPRESSION:
        if is_class_symbol:
            return EdgeType.INSTANTIATION
        return EdgeType.CALL

    # GENERIC_REFERENCE: fall back to safe defaults
    if is_class_symbol:
        return EdgeType.TYPE_REFERENCE
    if is_function_symbol:
        return EdgeType.REFERENCE
    return EdgeType.REFERENCE


# ─── Helper Functions ────────────────────────────────────────────────────────

def _is_callee_position(node: Node, call_node: Node, lang_key: str) -> bool:
    """
    Determine if `node` is in the callee (function) position of a call,
    as opposed to being an argument.
    """
    for child in call_node.children:
        if child.type in ("argument_list", "arguments", "actual_parameters",
                          "generator_expression"):
            if _is_descendant_of(node, child):
                return False
    return True


def _is_callee_qualifier(node: Node, ancestors: list, call_ancestor_idx: int) -> bool:
    """
    Check if node is a namespace qualifier in a callee expression, not the
    function/method being called.
    """
    _attribute_types = {
        "attribute", "member_expression", "field_expression",
        "field_access", "selector_expression",
    }
    for i in range(call_ancestor_idx):
        if ancestors[i].type in _attribute_types:
            attr_node = ancestors[i]
            obj = attr_node.child_by_field_name("object")
            if obj is not None:
                return _is_descendant_of(node, obj)
            if attr_node.child_count > 0:
                return _is_descendant_of(node, attr_node.children[0])
    return False


def _is_descendant_of(node: Node, potential_ancestor: Node) -> bool:
    """Check if node is a descendant of potential_ancestor."""
    current = node
    while current is not None:
        if current.id == potential_ancestor.id:
            return True
        current = current.parent
    return False


def _is_lhs_of_assignment(node: Node, assignment_node: Node, lang_key: str) -> bool:
    """Check if node is on the left-hand side of an assignment."""
    left = assignment_node.child_by_field_name("left")
    if left is not None:
        return _is_descendant_of(node, left)

    # Fallback: first child is LHS
    if assignment_node.child_count > 0:
        first_child = assignment_node.children[0]
        return _is_descendant_of(node, first_child)

    return False


# ─── Scope Resolution ────────────────────────────────────────────────────────

_SCOPE_TYPES: dict[str, set[str]] = {
    "py":   {"function_definition", "class_definition"},
    "pyi":  {"function_definition", "class_definition"},
    "ts":   {"function_declaration", "class_declaration", "method_definition",
             "variable_declarator"},
    "tsx":  {"function_declaration", "class_declaration", "method_definition",
             "variable_declarator"},
    "js":   {"function_declaration", "class_declaration", "method_definition",
             "variable_declarator"},
    "jsx":  {"function_declaration", "class_declaration", "method_definition",
             "variable_declarator"},
    "java": {"method_declaration", "class_declaration", "constructor_declaration"},
    "go":   {"function_declaration", "method_declaration"},
    "rs":   {"function_item", "impl_item"},
    "c":    {"function_definition"},
    "h":    {"function_definition"},
}


@dataclass
class ScopeResolution:
    """Result of AST-based enclosing scope resolution."""
    enclosing_scope_line: Optional[int]   # 0-indexed start line; None = module level
    enclosing_scope_name: str             # Raw name from AST (e.g., "process_data")


def resolve_enclosing_scope(
    parsed_file: ParsedFile,
    line: int,
    column: int = 0,
) -> ScopeResolution:
    """
    Walk the AST upward from (line, column) to find the enclosing scope.

    Returns the start line and name of the enclosing function/class definition,
    or (None, "module") if the reference is at module level.
    """
    tree = parsed_file.tree
    lang_key = parsed_file.language_key

    scope_types = _SCOPE_TYPES.get(lang_key, set())
    if not scope_types:
        return ScopeResolution(enclosing_scope_line=None, enclosing_scope_name="module")

    point = (line, column)
    node: Optional[Node] = tree.root_node.descendant_for_point_range(point, point)
    if node is None:
        return ScopeResolution(enclosing_scope_line=None, enclosing_scope_name="module")

    current = node
    while current is not None:
        if current.type in scope_types:
            if current.type == "variable_declarator":
                has_function_child = any(
                    child.type in ("arrow_function", "function", "function_expression")
                    for child in current.children
                )
                if not has_function_child:
                    current = current.parent
                    continue

            name_node = current.child_by_field_name("name")
            if name_node:
                return ScopeResolution(
                    enclosing_scope_line=current.start_point[0],
                    enclosing_scope_name=name_node.text.decode("utf-8"),
                )

        current = current.parent

    return ScopeResolution(enclosing_scope_line=None, enclosing_scope_name="module")
