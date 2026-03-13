"""Tree-sitter parser for Python source files.

Walks the concrete syntax tree to extract structural nodes:
  - Module (file-level)
  - Class definitions
  - Function / method definitions
  - Import statements

Each extracted entity is returned as a ``CodeNode`` dataclass that the
graph ingestion layer will convert into a Memgraph node.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

import tree_sitter_python as tspython
from tree_sitter import Language, Parser, Node as TSNode

logger = logging.getLogger(__name__)

PY_LANGUAGE = Language(tspython.language())


# ---------------------------------------------------------------------------
# Data transfer objects
# ---------------------------------------------------------------------------

@dataclass
class CodeNode:
    """Represents a single structural element extracted from source code."""

    kind: str  # MODULE, CLASS, FUNCTION, METHOD, IMPORT
    name: str
    qualified_name: str  # e.g. "mypackage.module.ClassName.method"
    file_path: str
    start_line: int
    end_line: int
    start_col: int
    end_col: int
    docstring: Optional[str] = None
    parameters: List[str] = field(default_factory=list)
    return_type: Optional[str] = None
    base_classes: List[str] = field(default_factory=list)
    is_async: bool = False
    decorators: List[str] = field(default_factory=list)
    # Will be populated by the SCIP layer
    scip_symbol: Optional[str] = None
    # True for nodes that live inside test files or are test-related
    is_test: bool = False
    # Language identifier for cross-language segregation
    language: str = "python"


@dataclass
class ImportNode:
    """An import statement – used to create IMPORTS edges."""

    file_path: str
    module: str  # e.g. "os.path"
    names: List[str]  # e.g. ["join", "exists"]  (empty for bare ``import x``)
    alias: Optional[str] = None
    line: int = 0
    # Language identifier for cross-language segregation
    language: str = "python"


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def _is_test_file(rel_path: str) -> bool:
    """Return True if *rel_path* looks like a test file."""
    import os
    basename = os.path.basename(rel_path)
    # File-name heuristics
    if basename.startswith("test_"):
        return True
    if basename in ("conftest.py",):
        return True
    if basename.endswith("_test.py"):
        return True
    # Directory heuristics
    parts = rel_path.replace("\\", "/").split("/")
    for part in parts:
        if part in ("tests", "test", "testing"):
            return True
    return False


def _is_test_element(name: str, kind: str, parent_is_test: bool) -> bool:
    """Return True if a class/function/method is test-related."""
    if parent_is_test:
        return True
    if kind in ("FUNCTION", "METHOD") and name.startswith("test_"):
        return True
    if kind == "CLASS" and name.startswith("Test"):
        return True
    return False


class TreeSitterParser:
    """Parse Python files with tree-sitter and extract structural nodes."""

    def __init__(self) -> None:
        self._parser = Parser(PY_LANGUAGE)

    # ----- public ----------------------------------------------------------

    def parse_file(self, file_path: Path, repo_root: Path) -> tuple[list[CodeNode], list[ImportNode]]:
        """Parse a single ``.py`` file and return (code_nodes, import_nodes)."""
        try:
            source = file_path.read_bytes()
        except (OSError, UnicodeDecodeError) as exc:
            logger.warning("Skipping %s: %s", file_path, exc)
            return [], []

        tree = self._parser.parse(source)
        rel_path = str(file_path.relative_to(repo_root))
        module_qname = self._path_to_module(rel_path)

        code_nodes: list[CodeNode] = []
        import_nodes: list[ImportNode] = []

        # Module-level node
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
                docstring=self._extract_module_docstring(tree.root_node, source),
                is_test=file_is_test,
            )
        )

        self._walk(tree.root_node, source, rel_path, module_qname, code_nodes, import_nodes,
                   parent_is_test=file_is_test)
        return code_nodes, import_nodes

    def parse_directory(self, directory: Path, repo_root: Path) -> tuple[list[CodeNode], list[ImportNode]]:
        """Recursively parse all ``.py`` files under *directory*."""
        all_code: list[CodeNode] = []
        all_imports: list[ImportNode] = []
        py_files = sorted(directory.rglob("*.py"))
        logger.info("Tree-sitter: found %d Python files under %s", len(py_files), directory)

        for py_file in py_files:
            nodes, imports = self.parse_file(py_file, repo_root)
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
    ) -> None:
        for child in node.children:
            if child.type == "class_definition":
                cls_node = self._extract_class(child, source, file_path, parent_qname)
                if cls_node:
                    cls_node.is_test = _is_test_element(cls_node.name, cls_node.kind, parent_is_test)
                    code_nodes.append(cls_node)
                    # Recurse into class body
                    body = self._find_child(child, "block")
                    if body:
                        self._walk(body, source, file_path, cls_node.qualified_name, code_nodes, import_nodes,
                                   parent_is_test=cls_node.is_test)

            elif child.type in ("function_definition", "decorated_definition"):
                func_node = self._extract_function(child, source, file_path, parent_qname)
                if func_node:
                    func_node.is_test = _is_test_element(func_node.name, func_node.kind, parent_is_test)
                    code_nodes.append(func_node)

            elif child.type in ("import_statement", "import_from_statement"):
                imp = self._extract_import(child, source, file_path)
                if imp:
                    import_nodes.extend(imp)

            else:
                # Keep walking for nested classes / functions
                self._walk(child, source, file_path, parent_qname, code_nodes, import_nodes,
                           parent_is_test=parent_is_test)

    # ----- extraction helpers ------------------------------------------------

    def _extract_class(self, node: TSNode, source: bytes, file_path: str, parent_qname: str) -> CodeNode | None:
        name_node = self._find_child(node, "identifier")
        if not name_node:
            return None
        name = self._text(name_node, source)
        qname = f"{parent_qname}.{name}"

        bases: list[str] = []
        args_node = self._find_child(node, "argument_list")
        if args_node:
            for arg in args_node.children:
                if arg.type in ("identifier", "attribute"):
                    bases.append(self._text(arg, source))

        decorators = self._extract_decorators(node, source)

        body = self._find_child(node, "block")
        docstring = self._extract_body_docstring(body, source) if body else None

        return CodeNode(
            kind="CLASS",
            name=name,
            qualified_name=qname,
            file_path=file_path,
            start_line=node.start_point[0],
            end_line=node.end_point[0],
            start_col=node.start_point[1],
            end_col=node.end_point[1],
            docstring=docstring,
            base_classes=bases,
            decorators=decorators,
        )

    def _extract_function(self, node: TSNode, source: bytes, file_path: str, parent_qname: str) -> CodeNode | None:
        # ``decorated_definition`` wraps the actual function
        actual = node
        decorators: list[str] = []
        if node.type == "decorated_definition":
            decorators = self._extract_decorators(node, source)
            actual = self._find_child(node, "function_definition")
            if actual is None:
                # Could be a decorated class – skip here
                return None

        name_node = self._find_child(actual, "identifier")
        if not name_node:
            return None
        name = self._text(name_node, source)
        qname = f"{parent_qname}.{name}"
        is_async = actual.type == "function_definition" and any(
            c.type == "async" for c in (node.prev_named_sibling,) if c
        )
        # Better async check: look for the keyword in the parent
        if not is_async and node.type == "decorated_definition":
            for c in node.children:
                if c.type == "function_definition" and c.children:
                    pass  # covered below
        # Simple check: source text starts with "async def"
        func_text_start = source[actual.start_byte : actual.start_byte + 10]
        if func_text_start.startswith(b"async"):
            is_async = True

        # Determine if it's a method (parent_qname contains a class)
        kind = "METHOD" if "." in parent_qname and parent_qname.split(".")[-1][0:1].isupper() else "FUNCTION"
        # Refine: if the parent_qname ends with an uppercase name it's likely a class
        parts = parent_qname.rsplit(".", 1)
        if len(parts) == 2 and parts[1] and parts[1][0].isupper():
            kind = "METHOD"

        params = self._extract_parameters(actual, source)
        return_type = self._extract_return_type(actual, source)
        body = self._find_child(actual, "block")
        docstring = self._extract_body_docstring(body, source) if body else None

        return CodeNode(
            kind=kind,
            name=name,
            qualified_name=qname,
            file_path=file_path,
            start_line=actual.start_point[0],
            end_line=actual.end_point[0],
            start_col=actual.start_point[1],
            end_col=actual.end_point[1],
            docstring=docstring,
            parameters=params,
            return_type=return_type,
            is_async=is_async,
            decorators=decorators,
        )

    def _extract_import(self, node: TSNode, source: bytes, file_path: str) -> list[ImportNode]:
        results: list[ImportNode] = []
        if node.type == "import_statement":
            # ``import foo, bar``
            for child in node.children:
                if child.type == "dotted_name":
                    results.append(
                        ImportNode(
                            file_path=file_path,
                            module=self._text(child, source),
                            names=[],
                            line=node.start_point[0],
                        )
                    )
                elif child.type == "aliased_import":
                    dotted = self._find_child(child, "dotted_name")
                    alias = self._find_child(child, "identifier")
                    if dotted:
                        results.append(
                            ImportNode(
                                file_path=file_path,
                                module=self._text(dotted, source),
                                names=[],
                                alias=self._text(alias, source) if alias else None,
                                line=node.start_point[0],
                            )
                        )
        elif node.type == "import_from_statement":
            # ``from foo import bar, baz``
            # Tree-sitter produces dotted_name for BOTH the module
            # (before ``import``) and each imported name (after ``import``).
            # Use the ``import`` keyword as boundary.
            module_name = ""
            names: list[str] = []
            seen_import_kw = False
            for child in node.children:
                if child.type == "import":
                    seen_import_kw = True
                elif not seen_import_kw and child.type in ("dotted_name", "relative_import"):
                    module_name = self._text(child, source)
                elif seen_import_kw and child.type in ("dotted_name", "identifier"):
                    names.append(self._text(child, source))
                elif child.type == "import_list" or child.type == "wildcard_import":
                    if child.type == "wildcard_import":
                        names = ["*"]
                    else:
                        for imp_child in child.children:
                            if imp_child.type in ("dotted_name", "identifier"):
                                names.append(self._text(imp_child, source))
                            elif imp_child.type == "aliased_import":
                                id_node = self._find_child(imp_child, "identifier") or self._find_child(imp_child, "dotted_name")
                                if id_node:
                                    names.append(self._text(id_node, source))
            if module_name or names:
                results.append(
                    ImportNode(
                        file_path=file_path,
                        module=module_name,
                        names=names,
                        line=node.start_point[0],
                    )
                )
        return results

    # ----- tiny helpers -------------------------------------------------------

    def _extract_decorators(self, node: TSNode, source: bytes) -> list[str]:
        decorators: list[str] = []
        for child in node.children:
            if child.type == "decorator":
                # Skip the '@' character
                text = self._text(child, source).lstrip("@").strip()
                decorators.append(text)
        return decorators

    def _extract_parameters(self, func_node: TSNode, source: bytes) -> list[str]:
        params: list[str] = []
        param_node = self._find_child(func_node, "parameters")
        if not param_node:
            return params
        for child in param_node.children:
            if child.type in ("identifier", "typed_parameter", "default_parameter",
                              "typed_default_parameter", "list_splat_pattern",
                              "dictionary_splat_pattern"):
                name_node = self._find_child(child, "identifier") if child.type != "identifier" else child
                if name_node:
                    params.append(self._text(name_node, source))
        return params

    def _extract_return_type(self, func_node: TSNode, source: bytes) -> str | None:
        ret = self._find_child(func_node, "type")
        if ret:
            return self._text(ret, source)
        return None

    def _extract_module_docstring(self, root: TSNode, source: bytes) -> str | None:
        if root.child_count == 0:
            return None
        first = root.children[0]
        if first.type == "expression_statement" and first.child_count > 0:
            expr = first.children[0]
            if expr.type == "string":
                return self._clean_docstring(self._text(expr, source))
        return None

    def _extract_body_docstring(self, body: TSNode | None, source: bytes) -> str | None:
        if body is None or body.child_count == 0:
            return None
        first = body.children[0]
        if first.type == "expression_statement" and first.child_count > 0:
            expr = first.children[0]
            if expr.type == "string":
                return self._clean_docstring(self._text(expr, source))
        return None

    @staticmethod
    def _clean_docstring(raw: str) -> str:
        """Strip triple-quote delimiters and normalise whitespace."""
        for delim in ('"""', "'''"):
            if raw.startswith(delim) and raw.endswith(delim):
                raw = raw[3:-3]
                break
        return raw.strip()

    @staticmethod
    def _find_child(node: TSNode, child_type: str) -> TSNode | None:
        for c in node.children:
            if c.type == child_type:
                return c
        return None

    @staticmethod
    def _text(node: TSNode, source: bytes) -> str:
        return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")

    @staticmethod
    def _path_to_module(rel_path: str) -> str:
        """Convert a file path like ``src/foo/bar.py`` to ``src.foo.bar``."""
        module = rel_path.replace("/", ".").replace("\\", ".")
        if module.endswith(".py"):
            module = module[:-3]
        if module.endswith(".__init__"):
            module = module[: -len(".__init__")]
        return module
