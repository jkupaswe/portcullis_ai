"""Tree-sitter parser for TypeScript and JavaScript source files.

Walks the concrete syntax tree to extract structural nodes:
  - Module (file-level)
  - Class / Interface / Enum definitions
  - Function / method definitions (including arrow functions)
  - Import statements (ESM only)

Each extracted entity is returned as a ``CodeNode`` dataclass (shared with
the Python parser) that the graph ingestion layer converts into a Memgraph
node.  All nodes are stamped with ``language="typescript"``.

v1 limitations:
  - ESM imports only (no CommonJS require())
  - No tsconfig.json path alias resolution (relative imports only)
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import tree_sitter_typescript as ts_mod
from tree_sitter import Language, Parser, Node as TSNode

from portcullis_engine.tree_sitter_parser import CodeNode, ImportNode

logger = logging.getLogger(__name__)

TS_LANGUAGE = Language(ts_mod.language_typescript())
TSX_LANGUAGE = Language(ts_mod.language_tsx())

# Extensions grouped by grammar
_TSX_EXTS = {".tsx", ".jsx"}
_TS_EXTS = {".ts", ".mts"}
_JS_EXTS = {".js", ".mjs"}
ALL_EXTENSIONS = _TSX_EXTS | _TS_EXTS | _JS_EXTS

# Directories to skip during recursive scan
_SKIP_DIRS = frozenset({
    "node_modules", "dist", ".next", "build", "coverage",
    ".git", "__pycache__", ".tox", ".mypy_cache",
})


# ---------------------------------------------------------------------------
# Test detection
# ---------------------------------------------------------------------------

def _is_test_file(rel_path: str) -> bool:
    """Return True if *rel_path* looks like a TS/JS test file."""
    import os
    basename = os.path.basename(rel_path)
    stem, _ = os.path.splitext(basename)
    # foo.test.ts, foo.spec.ts
    if stem.endswith(".test") or stem.endswith(".spec"):
        return True
    # test_foo.ts
    if stem.startswith("test_"):
        return True
    # Directory heuristics
    parts = rel_path.replace("\\", "/").split("/")
    for part in parts:
        if part in ("__tests__", "tests", "test", "testing"):
            return True
    return False


def _is_test_element(name: str, kind: str, parent_is_test: bool) -> bool:
    """Return True if a class/function/method is test-related."""
    if parent_is_test:
        return True
    # Jest/Mocha describe/it/test/beforeEach/afterEach
    if kind in ("FUNCTION", "METHOD") and name in (
        "describe", "it", "test", "beforeEach", "afterEach",
        "beforeAll", "afterAll",
    ):
        return True
    if kind in ("FUNCTION", "METHOD") and name.startswith("test"):
        return True
    if kind == "CLASS" and name.startswith("Test"):
        return True
    return False


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class TreeSitterParserTS:
    """Parse TypeScript/JavaScript files with tree-sitter and extract structural nodes."""

    def __init__(self) -> None:
        self._ts_parser = Parser(TS_LANGUAGE)
        self._tsx_parser = Parser(TSX_LANGUAGE)

    # ----- public ----------------------------------------------------------

    def parse_file(
        self, file_path: Path, repo_root: Path,
    ) -> tuple[list[CodeNode], list[ImportNode]]:
        """Parse a single TS/JS file and return (code_nodes, import_nodes)."""
        try:
            source = file_path.read_bytes()
        except (OSError, UnicodeDecodeError) as exc:
            logger.warning("Skipping %s: %s", file_path, exc)
            return [], []

        # Select grammar by extension
        parser = self._tsx_parser if file_path.suffix in _TSX_EXTS else self._ts_parser
        tree = parser.parse(source)
        rel_path = str(file_path.relative_to(repo_root))
        module_qname = self._path_to_module(rel_path)

        code_nodes: list[CodeNode] = []
        import_nodes: list[ImportNode] = []

        file_is_test = _is_test_file(rel_path)
        code_nodes.append(
            CodeNode(
                kind="MODULE",
                name=file_path.stem,
                qualified_name=module_qname,
                file_path=rel_path,
                start_line=0,
                end_line=tree.root_node.end_point[0],
                start_col=0,
                end_col=0,
                is_test=file_is_test,
                language="typescript",
            )
        )

        self._walk(
            tree.root_node, source, rel_path, module_qname,
            code_nodes, import_nodes,
            parent_is_test=file_is_test,
            parent_kind=None,
        )
        return code_nodes, import_nodes

    def parse_directory(
        self, directory: Path, repo_root: Path,
    ) -> tuple[list[CodeNode], list[ImportNode]]:
        """Recursively parse all TS/JS files under *directory*."""
        all_code: list[CodeNode] = []
        all_imports: list[ImportNode] = []

        ts_files: list[Path] = []
        for p in sorted(directory.rglob("*")):
            # Skip excluded directories
            if any(part in _SKIP_DIRS for part in p.parts):
                continue
            if p.is_file() and p.suffix in ALL_EXTENSIONS:
                ts_files.append(p)

        logger.info(
            "Tree-sitter (TS): found %d TypeScript/JavaScript files under %s",
            len(ts_files), directory,
        )
        for f in ts_files:
            nodes, imports = self.parse_file(f, repo_root)
            all_code.extend(nodes)
            all_imports.extend(imports)
        return all_code, all_imports

    # ----- recursive walk ---------------------------------------------------

    def _walk(
        self,
        node: TSNode,
        source: bytes,
        file_path: str,
        parent_qname: str,
        code_nodes: list[CodeNode],
        import_nodes: list[ImportNode],
        parent_is_test: bool = False,
        parent_kind: Optional[str] = None,
    ) -> None:
        for child in node.children:
            # Unwrap export_statement to get the actual declaration
            actual = child
            if child.type == "export_statement":
                decl = self._find_exported_declaration(child)
                if decl is not None:
                    actual = decl
                else:
                    # Side-effect export or re-export — skip
                    continue

            if actual.type == "class_declaration":
                cls_node = self._extract_class(actual, source, file_path, parent_qname)
                if cls_node:
                    cls_node.is_test = _is_test_element(cls_node.name, cls_node.kind, parent_is_test)
                    code_nodes.append(cls_node)
                    body = self._find_child(actual, "class_body")
                    if body:
                        self._walk(
                            body, source, file_path, cls_node.qualified_name,
                            code_nodes, import_nodes,
                            parent_is_test=cls_node.is_test,
                            parent_kind="CLASS",
                        )

            elif actual.type == "interface_declaration":
                iface_node = self._extract_interface(actual, source, file_path, parent_qname)
                if iface_node:
                    iface_node.is_test = _is_test_element(iface_node.name, iface_node.kind, parent_is_test)
                    code_nodes.append(iface_node)

            elif actual.type == "enum_declaration":
                enum_node = self._extract_enum(actual, source, file_path, parent_qname)
                if enum_node:
                    enum_node.is_test = _is_test_element(enum_node.name, enum_node.kind, parent_is_test)
                    code_nodes.append(enum_node)

            elif actual.type in ("function_declaration", "generator_function_declaration"):
                func_node = self._extract_function(
                    actual, source, file_path, parent_qname, parent_kind,
                )
                if func_node:
                    func_node.is_test = _is_test_element(func_node.name, func_node.kind, parent_is_test)
                    code_nodes.append(func_node)

            elif actual.type in ("method_definition", "method_signature",
                                  "abstract_method_signature"):
                method_node = self._extract_method(actual, source, file_path, parent_qname)
                if method_node:
                    method_node.is_test = _is_test_element(method_node.name, method_node.kind, parent_is_test)
                    code_nodes.append(method_node)

            elif actual.type in ("lexical_declaration", "variable_declaration"):
                # Check for arrow function assignments: const fn = () => {}
                arrow_nodes = self._extract_arrow_functions(
                    actual, source, file_path, parent_qname, parent_kind,
                )
                for fn_node in arrow_nodes:
                    fn_node.is_test = _is_test_element(fn_node.name, fn_node.kind, parent_is_test)
                    code_nodes.append(fn_node)

            elif actual.type == "import_statement":
                imps = self._extract_import(actual, source, file_path)
                import_nodes.extend(imps)

            else:
                # Keep walking for nested declarations
                self._walk(
                    actual, source, file_path, parent_qname,
                    code_nodes, import_nodes,
                    parent_is_test=parent_is_test,
                    parent_kind=parent_kind,
                )

    # ----- extraction helpers ------------------------------------------------

    def _extract_class(
        self, node: TSNode, source: bytes, file_path: str, parent_qname: str,
    ) -> Optional[CodeNode]:
        name_node = self._find_child(node, "type_identifier")
        if not name_node:
            name_node = self._find_child(node, "identifier")
        if not name_node:
            return None
        name = self._text(name_node, source)
        qname = f"{parent_qname}.{name}"

        bases = self._extract_heritage(node, source)

        return CodeNode(
            kind="CLASS",
            name=name,
            qualified_name=qname,
            file_path=file_path,
            start_line=node.start_point[0],
            end_line=node.end_point[0],
            start_col=node.start_point[1],
            end_col=node.end_point[1],
            base_classes=bases,
            language="typescript",
        )

    def _extract_interface(
        self, node: TSNode, source: bytes, file_path: str, parent_qname: str,
    ) -> Optional[CodeNode]:
        name_node = self._find_child(node, "type_identifier")
        if not name_node:
            return None
        name = self._text(name_node, source)
        qname = f"{parent_qname}.{name}"

        bases = self._extract_heritage(node, source)

        return CodeNode(
            kind="CLASS",
            name=name,
            qualified_name=qname,
            file_path=file_path,
            start_line=node.start_point[0],
            end_line=node.end_point[0],
            start_col=node.start_point[1],
            end_col=node.end_point[1],
            base_classes=bases,
            language="typescript",
        )

    def _extract_enum(
        self, node: TSNode, source: bytes, file_path: str, parent_qname: str,
    ) -> Optional[CodeNode]:
        name_node = self._find_child(node, "identifier")
        if not name_node:
            return None
        name = self._text(name_node, source)
        qname = f"{parent_qname}.{name}"

        return CodeNode(
            kind="CLASS",
            name=name,
            qualified_name=qname,
            file_path=file_path,
            start_line=node.start_point[0],
            end_line=node.end_point[0],
            start_col=node.start_point[1],
            end_col=node.end_point[1],
            language="typescript",
        )

    def _extract_function(
        self, node: TSNode, source: bytes, file_path: str,
        parent_qname: str, parent_kind: Optional[str],
    ) -> Optional[CodeNode]:
        name_node = self._find_child(node, "identifier")
        if not name_node:
            return None
        name = self._text(name_node, source)
        qname = f"{parent_qname}.{name}"

        kind = "METHOD" if parent_kind == "CLASS" else "FUNCTION"

        is_async = any(
            c.type == "async" or self._text(c, source) == "async"
            for c in node.children
            if c.type in ("async",)
        )
        # Fallback: check source text
        func_start = source[node.start_byte:node.start_byte + 15]
        if func_start.startswith(b"async"):
            is_async = True

        params = self._extract_parameters(node, source)
        return_type = self._extract_return_type(node, source)

        return CodeNode(
            kind=kind,
            name=name,
            qualified_name=qname,
            file_path=file_path,
            start_line=node.start_point[0],
            end_line=node.end_point[0],
            start_col=node.start_point[1],
            end_col=node.end_point[1],
            parameters=params,
            return_type=return_type,
            is_async=is_async,
            language="typescript",
        )

    def _extract_method(
        self, node: TSNode, source: bytes, file_path: str, parent_qname: str,
    ) -> Optional[CodeNode]:
        # Method name can be property_identifier or computed_property_name
        name_node = self._find_child(node, "property_identifier")
        if not name_node:
            name_node = self._find_child(node, "identifier")
        if not name_node:
            return None
        name = self._text(name_node, source)
        qname = f"{parent_qname}.{name}"

        func_start = source[node.start_byte:node.start_byte + 15]
        is_async = func_start.startswith(b"async")

        params = self._extract_parameters(node, source)
        return_type = self._extract_return_type(node, source)

        return CodeNode(
            kind="METHOD",
            name=name,
            qualified_name=qname,
            file_path=file_path,
            start_line=node.start_point[0],
            end_line=node.end_point[0],
            start_col=node.start_point[1],
            end_col=node.end_point[1],
            parameters=params,
            return_type=return_type,
            is_async=is_async,
            language="typescript",
        )

    def _extract_arrow_functions(
        self, node: TSNode, source: bytes, file_path: str,
        parent_qname: str, parent_kind: Optional[str],
    ) -> list[CodeNode]:
        """Extract arrow functions from variable declarations.

        Pattern: const/let handler = (...) => { ... }
        """
        results: list[CodeNode] = []
        for child in node.children:
            if child.type != "variable_declarator":
                continue
            # Check if the value is an arrow function
            arrow = self._find_child(child, "arrow_function")
            if arrow is None:
                continue

            name_node = self._find_child(child, "identifier")
            if not name_node:
                continue
            name = self._text(name_node, source)
            qname = f"{parent_qname}.{name}"

            kind = "METHOD" if parent_kind == "CLASS" else "FUNCTION"

            func_start = source[arrow.start_byte:arrow.start_byte + 15]
            is_async = func_start.startswith(b"async")

            params = self._extract_parameters(arrow, source)
            return_type = self._extract_return_type(arrow, source)

            results.append(CodeNode(
                kind=kind,
                name=name,
                qualified_name=qname,
                file_path=file_path,
                start_line=node.start_point[0],
                end_line=arrow.end_point[0],
                start_col=node.start_point[1],
                end_col=arrow.end_point[1],
                parameters=params,
                return_type=return_type,
                is_async=is_async,
                language="typescript",
            ))
        return results

    def _extract_import(
        self, node: TSNode, source: bytes, file_path: str,
    ) -> list[ImportNode]:
        """Extract ESM import statements.

        Handles:
          import { A, B } from 'module'
          import A from 'module'         (default)
          import * as A from 'module'    (namespace)
          import 'module'                (side-effect)
        """
        # Find the source string: import ... from 'module'
        source_node = self._find_child(node, "string")
        if source_node is None:
            return []
        # Extract the string content (strip quotes)
        module_text = self._text(source_node, source).strip("'\"")

        import_clause = self._find_child(node, "import_clause")
        if import_clause is None:
            # Side-effect import: import 'module'
            return [ImportNode(
                file_path=file_path,
                module=module_text,
                names=[],
                line=node.start_point[0],
                language="typescript",
            )]

        names: list[str] = []
        alias: Optional[str] = None

        for child in import_clause.children:
            if child.type == "identifier":
                # Default import: import Name from 'module'
                names.append(self._text(child, source))
            elif child.type == "named_imports":
                for spec in child.children:
                    if spec.type == "import_specifier":
                        # import { Name } or import { Original as Alias }
                        spec_name = self._find_child(spec, "identifier")
                        if spec_name:
                            names.append(self._text(spec_name, source))
            elif child.type == "namespace_import":
                # import * as Name from 'module'
                id_node = self._find_child(child, "identifier")
                if id_node:
                    alias = self._text(id_node, source)

        return [ImportNode(
            file_path=file_path,
            module=module_text,
            names=names,
            alias=alias,
            line=node.start_point[0],
            language="typescript",
        )]

    # ----- tiny helpers -------------------------------------------------------

    def _extract_heritage(self, node: TSNode, source: bytes) -> list[str]:
        """Extract base classes/interfaces from extends/implements clauses.

        In the TS grammar, extends/implements clauses may be wrapped in a
        ``class_heritage`` node (classes) or appear as direct children
        (interfaces).
        """
        bases: list[str] = []
        # Collect all candidate nodes — heritage clauses may be direct children
        # or nested inside a class_heritage wrapper.
        candidates: list[TSNode] = []
        for child in node.children:
            if child.type in ("extends_clause", "implements_clause",
                              "extends_type_clause"):
                candidates.append(child)
            elif child.type == "class_heritage":
                for gc in child.children:
                    if gc.type in ("extends_clause", "implements_clause",
                                   "extends_type_clause"):
                        candidates.append(gc)

        for clause in candidates:
            for type_child in clause.children:
                if type_child.type in ("type_identifier", "identifier",
                                        "generic_type", "member_expression"):
                    text = self._text(type_child, source)
                    # For generic_type like Foo<T>, extract just Foo
                    if "<" in text:
                        text = text.split("<")[0]
                    bases.append(text)
        return bases

    def _extract_parameters(self, func_node: TSNode, source: bytes) -> list[str]:
        params: list[str] = []
        param_node = self._find_child(func_node, "formal_parameters")
        if not param_node:
            return params
        for child in param_node.children:
            if child.type in ("required_parameter", "optional_parameter"):
                # Check for rest parameter: required_parameter wrapping rest_pattern
                rest = self._find_child(child, "rest_pattern")
                if rest:
                    id_node = self._find_child(rest, "identifier")
                    if id_node:
                        params.append(f"...{self._text(id_node, source)}")
                else:
                    # Pattern: name: Type or name?: Type
                    id_node = self._find_child(child, "identifier")
                    if id_node:
                        params.append(self._text(id_node, source))
            elif child.type == "identifier":
                params.append(self._text(child, source))
            elif child.type == "rest_pattern":
                id_node = self._find_child(child, "identifier")
                if id_node:
                    params.append(f"...{self._text(id_node, source)}")
        return params

    def _extract_return_type(self, func_node: TSNode, source: bytes) -> Optional[str]:
        for child in func_node.children:
            if child.type == "type_annotation":
                return self._text(child, source).lstrip(":").strip()
        return None

    def _find_exported_declaration(self, export_node: TSNode) -> Optional[TSNode]:
        """Unwrap export_statement to find the inner declaration."""
        for child in export_node.children:
            if child.type in (
                "class_declaration", "interface_declaration",
                "enum_declaration", "function_declaration",
                "generator_function_declaration",
                "lexical_declaration", "variable_declaration",
            ):
                return child
        # export default function() {} or export default class {}
        for child in export_node.children:
            if child.type in ("function_declaration", "class_declaration"):
                return child
        return None

    @staticmethod
    def _find_child(node: TSNode, child_type: str) -> Optional[TSNode]:
        for c in node.children:
            if c.type == child_type:
                return c
        return None

    @staticmethod
    def _text(node: TSNode, source: bytes) -> str:
        return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")

    @staticmethod
    def _path_to_module(rel_path: str) -> str:
        """Convert a TS/JS file path to a dotted module name.

        ``src/utils/logger.ts``         → ``src.utils.logger``
        ``src/components/index.tsx``     → ``src.components``
        ``lib/helpers.js``              → ``lib.helpers``
        """
        module = rel_path.replace("/", ".").replace("\\", ".")
        for ext in (".ts", ".tsx", ".js", ".jsx", ".mts", ".mjs"):
            if module.endswith(ext):
                module = module[: -len(ext)]
                break
        if module.endswith(".index"):
            module = module[: -len(".index")]
        return module
