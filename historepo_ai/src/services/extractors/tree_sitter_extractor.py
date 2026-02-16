"""
Tree-sitter based symbol extractor base class.
Provides language-agnostic AST parsing infrastructure.

Supports both old (< 0.21) and new (>= 0.21) tree-sitter API versions.
"""
import sys
from abc import abstractmethod
from typing import Dict, List, Optional

from .base_extractor import BaseExtractor, SymbolInfo, SymbolType

# Try to import tree-sitter and detect API version
try:
    import tree_sitter
    HAS_TREE_SITTER = True
    
    # Detect API version
    # New API (0.21+): Parser takes language in constructor or uses .language property
    # Old API (< 0.21): Parser uses .set_language() method
    _parser_test = tree_sitter.Parser()
    HAS_SET_LANGUAGE = hasattr(_parser_test, 'set_language')
    del _parser_test
    
except ImportError:
    HAS_TREE_SITTER = False
    HAS_SET_LANGUAGE = False
    tree_sitter = None


class TreeSitterExtractor(BaseExtractor):
    """
    Base class for Tree-sitter based extractors.
    
    Subclasses must implement:
    - _get_language(): Return the tree-sitter language object
    - get_language_name(): Return the language name string
    - _traverse_tree(): Walk the AST and extract symbols
    """
    
    def __init__(self):
        if not HAS_TREE_SITTER:
            raise ImportError("tree-sitter is not installed. Install with: pip install tree-sitter")
        
        self.language = self._get_language()
        self.parser = self._create_parser()
    
    @abstractmethod
    def _get_language(self):
        """Return the tree-sitter language object. Subclasses must implement."""
        pass
    
    @abstractmethod
    def get_language_name(self) -> str:
        """Return the language name. Subclasses must implement."""
        pass
    
    def _create_parser(self) -> 'tree_sitter.Parser':
        """Create a parser with the language set, handling API differences."""
        if HAS_SET_LANGUAGE:
            # Old API (tree-sitter < 0.21): Use set_language method
            parser = tree_sitter.Parser()
            parser.set_language(self.language)
        else:
            # New API (tree-sitter >= 0.21): Pass language to constructor or set property
            try:
                # Try constructor first (newest API)
                parser = tree_sitter.Parser(self.language)
            except TypeError:
                # Fall back to property assignment
                parser = tree_sitter.Parser()
                parser.language = self.language
        
        return parser
    
    def extract_symbols(self, code: str) -> Dict[str, List[SymbolInfo]]:
        """Extract symbols from code using Tree-sitter."""
        symbols = {
            "functions": [],
            "classes": [],
            "imports": [],
            "variables": [],
            "constants": []
        }
        
        try:
            tree = self.parser.parse(bytes(code, 'utf-8'))
            self._traverse_tree(tree.root_node, code, symbols)
        except Exception as e:
            print(f"[TreeSitterExtractor] Parse error for {self.get_language_name()}: {e}", file=sys.stderr)
        
        return symbols
    
    @abstractmethod
    def _traverse_tree(self, node, code: str, symbols: Dict[str, List[SymbolInfo]]):
        """Walk the AST and extract symbols. Subclasses must implement."""
        pass
    
    # ==================== Helper Methods ====================
    
    def _get_text(self, node, code: str) -> str:
        """Get the text content of a node.

        Tree-sitter reports byte offsets into the UTF-8 encoded source.
        We must slice the *bytes*, not the Python str, to avoid misalignment
        when the source contains multi-byte characters (e.g. em-dash, box
        drawing chars).
        """
        return code.encode("utf-8")[node.start_byte:node.end_byte].decode("utf-8", errors="replace")
    
    def _find_child_by_type(self, node, type_name: str):
        """Find first child node with given type."""
        for child in node.children:
            if child.type == type_name:
                return child
        return None
    
    def _find_children_by_type(self, node, type_name: str) -> List:
        """Find all children with given type."""
        return [child for child in node.children if child.type == type_name]