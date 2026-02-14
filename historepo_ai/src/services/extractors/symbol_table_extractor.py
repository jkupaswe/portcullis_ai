"""
Polyglot Symbol Table Extractor.

Extracts per-file import bindings using tree-sitter S-expression queries.
One engine, many configs — adding a language means adding a .scm query file.

Output: { "local_name": ImportBinding } per file.

Integration: Used in Pass 2 of dependency_tracker._build_graph_from_index()
to resolve bare SCIP references through per-file import context.
"""
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import os
import sys

try:
    from tree_sitter import Language, Parser, Query, QueryCursor
    HAS_TREE_SITTER = True
except ImportError:
    HAS_TREE_SITTER = False


@dataclass
class ImportBinding:
    """A single import binding: local name -> source module."""
    local_name: str       # Name used in this file (e.g., "pd", "Logger")
    module_path: str      # Source module (e.g., "pandas", "./utils/logger")
    original_name: str    # Original exported name if aliased (e.g., "pandas" for "pd")
    line: int             # Import line number (0-indexed)
    is_namespace: bool = False   # True for `import * as X` or `import X`


# Map of file extensions to language names
_EXT_TO_LANG = {
    ".py": "python",
    ".ts": "typescript", ".tsx": "tsx",
    ".js": "javascript", ".jsx": "jsx",
}

# Map language name to query filename
_LANG_TO_QUERY_FILE = {
    "python": "python_imports.scm",
    "typescript": "typescript_imports.scm",
    "tsx": "typescript_imports.scm",
    "javascript": "typescript_imports.scm",
    "jsx": "typescript_imports.scm",
}

# Import statement node types (for parent grouping)
_IMPORT_NODE_TYPES = frozenset({
    "import_statement",
    "import_from_statement",
})


def _find_import_ancestor(node) -> Optional[object]:
    """Walk up from a capture node to the import statement."""
    cur = node
    while cur is not None:
        if cur.type in _IMPORT_NODE_TYPES:
            return cur
        cur = cur.parent
    return None


class SymbolTableExtractor:
    """
    Language-agnostic import binding extractor.

    Uses tree-sitter S-expression queries to extract import bindings
    from source files. Each language has a .scm query file that defines
    the import patterns for that language's grammar.

    Usage:
        extractor = SymbolTableExtractor()
        bindings = extractor.extract_bindings(source_code, "python")
        # Returns: {"pd": ImportBinding(local_name="pd", module_path="pandas", ...)}
    """

    def __init__(self):
        if not HAS_TREE_SITTER:
            raise ImportError("tree-sitter required for SymbolTableExtractor")

        self._parsers: Dict[str, Parser] = {}
        self._queries: Dict[str, Query] = {}
        self._languages: Dict[str, Language] = {}

        # Query file directory (sibling to this module)
        self._query_dir = Path(__file__).parent / "queries"

    def extract_bindings(
        self, source_code: bytes, language: str
    ) -> Dict[str, ImportBinding]:
        """
        Extract import bindings from source code.

        Args:
            source_code: Raw source bytes
            language: Language name ("python", "typescript", etc.)

        Returns:
            Dict mapping local names to ImportBinding objects.
        """
        parser = self._get_parser(language)
        query = self._get_query(language)

        if not parser or not query:
            return {}

        tree = parser.parse(source_code)
        cursor = QueryCursor(query)
        captures = cursor.captures(tree.root_node)

        return self._process_captures(captures)

    def extract_bindings_for_file(
        self, file_path: str, source_root: str = "."
    ) -> Dict[str, ImportBinding]:
        """
        Extract bindings from a file on disk.

        Args:
            file_path: Repo-relative file path
            source_root: Root directory containing the file
        """
        ext = os.path.splitext(file_path)[1]
        language = _EXT_TO_LANG.get(ext)
        if not language:
            return {}

        full_path = os.path.join(source_root, file_path)
        try:
            with open(full_path, "rb") as f:
                source = f.read()
        except (FileNotFoundError, PermissionError, OSError):
            return {}

        return self.extract_bindings(source, language)

    def _get_parser(self, language: str) -> Optional[Parser]:
        """Get or create a parser for a language."""
        if language in self._parsers:
            return self._parsers[language]

        lang_obj = self._get_language_object(language)
        if not lang_obj:
            return None

        # Handle tree-sitter API version differences
        try:
            parser = Parser(lang_obj)
        except TypeError:
            parser = Parser()
            if hasattr(parser, 'set_language'):
                parser.set_language(lang_obj)
            elif hasattr(parser, 'language'):
                parser.language = lang_obj
            else:
                return None

        self._parsers[language] = parser
        return parser

    def _get_language_object(self, language: str) -> Optional[Language]:
        """Load tree-sitter language grammar."""
        if language in self._languages:
            return self._languages[language]

        try:
            if language == "python":
                import tree_sitter_python as mod
                lang = Language(mod.language())
            elif language in ("typescript", "tsx"):
                import tree_sitter_typescript as mod
                if language == "tsx":
                    lang = Language(mod.language_tsx())
                else:
                    lang = Language(mod.language_typescript())
            elif language in ("javascript", "jsx"):
                import tree_sitter_typescript as mod
                lang = Language(mod.language_typescript())
            else:
                return None

            self._languages[language] = lang
            return lang
        except ImportError:
            return None

    def _get_query(self, language: str) -> Optional[Query]:
        """Load S-expression query for a language."""
        if language in self._queries:
            return self._queries[language]

        lang_obj = self._get_language_object(language)
        if not lang_obj:
            return None

        query_filename = _LANG_TO_QUERY_FILE.get(language)
        if not query_filename:
            return None

        query_path = self._query_dir / query_filename
        if not query_path.exists():
            return None

        try:
            query_text = query_path.read_text()
            query = Query(lang_obj, query_text)
            self._queries[language] = query
            return query
        except Exception as e:
            print(
                f"[SymbolTable] Failed to compile query for {language}: {e}",
                file=sys.stderr,
            )
            return None

    def _process_captures(
        self, captures: dict
    ) -> Dict[str, ImportBinding]:
        """
        Process tree-sitter query captures into ImportBinding map.

        Groups captures by parent import statement to avoid reliance
        on capture ordering (dict-based API destroys order).
        """
        # Flatten captures to (node, tag) list
        flat: List[Tuple[object, str]] = []
        if isinstance(captures, dict):
            for tag, nodes in captures.items():
                for node in nodes:
                    flat.append((node, tag))
        elif isinstance(captures, list):
            # Old API: list of (node, tag_string)
            flat = list(captures)

        # Group by parent import statement node
        groups: Dict[int, List[Tuple[object, str]]] = defaultdict(list)
        for node, tag in flat:
            parent = _find_import_ancestor(node)
            if parent is not None:
                groups[parent.id].append((node, tag))

        bindings: Dict[str, ImportBinding] = {}

        for _parent_id, items in groups.items():
            module = None
            module_node = None
            names: List[Tuple[str, int]] = []  # (text, line)
            originals: List[str] = []
            module_as_name = None
            module_as_name_line = 0

            for node, tag in items:
                text = node.text.decode("utf-8")
                line = node.start_point[0]
                if tag == "import.module":
                    module = text
                    module_node = node
                elif tag == "import.name":
                    names.append((text, line))
                elif tag == "import.original":
                    originals.append(text)
                elif tag == "import.module_as_name":
                    module_as_name = text
                    module_as_name_line = line

            if module_as_name:
                # `import os` or `import os.path`
                local = module_as_name.split(".")[0]
                bindings[local] = ImportBinding(
                    local_name=local,
                    module_path=module_as_name,
                    original_name=module_as_name,
                    line=module_as_name_line,
                    is_namespace=True,
                )
            elif module is not None and self._is_module_alias(module_node) and names:
                # Python `import pandas as pd` — @import.module node is inside
                # aliased_import, meaning the module name IS the original name.
                name_text, name_line = names[0]
                bindings[name_text] = ImportBinding(
                    local_name=name_text,
                    module_path=module,
                    original_name=module,
                    line=name_line,
                    is_namespace=True,
                )
            elif module is not None:
                # `from X import Y` or `from X import Y as Z`
                orig_set = set(originals)
                for name_text, name_line in names:
                    if name_text not in orig_set:
                        original_for_this = name_text
                        if originals:
                            original_for_this = self._find_original_for_alias(
                                name_text, items
                            ) or name_text

                        bindings[name_text] = ImportBinding(
                            local_name=name_text,
                            module_path=module,
                            original_name=original_for_this,
                            line=name_line,
                        )

        return bindings

    def _find_original_for_alias(
        self, alias_text: str, items: List[Tuple[object, str]]
    ) -> Optional[str]:
        """
        For an aliased import, find the original name that pairs with the alias.

        Uses AST parent identity: both the @import.original and @import.name
        nodes share the same import_specifier (Python) or aliased_import parent.
        """
        # Find the alias node
        alias_node = None
        for node, tag in items:
            if tag == "import.name" and node.text.decode("utf-8") == alias_text:
                alias_node = node
                break

        if alias_node is None:
            return None

        # Find the @import.original that shares a parent with this alias
        alias_parent = alias_node.parent
        for node, tag in items:
            if tag == "import.original" and node.parent == alias_parent:
                return node.text.decode("utf-8")

        return None

    @staticmethod
    def _is_module_alias(module_node) -> bool:
        """
        Check if @import.module is inside an aliased_import node.

        This detects Python's `import pandas as pd` pattern where
        @import.module captures the dotted_name inside aliased_import.
        TypeScript imports never use aliased_import — their @import.module
        is inside a string node.
        """
        if module_node is None:
            return False
        cur = module_node.parent
        while cur is not None:
            if cur.type == "aliased_import":
                return True
            if cur.type in _IMPORT_NODE_TYPES:
                break
            cur = cur.parent
        return False
