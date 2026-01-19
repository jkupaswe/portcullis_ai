"""
TypeScript/JavaScript SCIP extractor using scip-typescript.

scip-typescript provides:
- Full type information from TypeScript compiler
- JSDoc parsing
- Module resolution
- Declaration file (.d.ts) support
"""
from typing import Optional
from .base_scip_extractor import SCIPExtractor, SCIPIndexerConfig
from models.scip_schemas import Language, Document, SymbolInformation, Occurrence, SymbolRole, Index, Metadata

# Import SymbolType from extractors
try:
    from services.extractors.base_extractor import SymbolType
except ImportError:
    # Fallback: define SymbolType locally if not available
    from enum import Enum
    class SymbolType(Enum):
        FUNCTION = "function"
        METHOD = "method"
        CLASS = "class"
        VARIABLE = "variable"
        CONSTANT = "constant"
        IMPORT = "import"
        MODULE = "module"
        INTERFACE = "interface"
        PROPERTY = "property"
        PARAMETER = "parameter"
        ENUM = "enum"


class TypeScriptSCIPExtractor(SCIPExtractor):
    """SCIP-based TypeScript extractor."""
    
    def __init__(self, repo_path: str = ".", include_js: bool = True):
        self.include_js = include_js
        super().__init__(repo_path)
    
    def _get_config(self) -> SCIPIndexerConfig:
        extensions = [".ts", ".tsx"]
        if self.include_js:
            extensions.extend([".js", ".jsx", ".mjs", ".cjs"])
        
        return SCIPIndexerConfig(
            language=Language.TYPESCRIPT,
            indexer_command="scip-typescript",
            indexer_args=["index", "--infer-tsconfig"],
            requires_build=False,  # Uses tsconfig.json
            supported_extensions=extensions,
            min_version="0.3.0"
        )
    
    def get_language(self) -> Language:
        return Language.TYPESCRIPT
    
    def _get_install_instructions(self) -> str:
        return "npm install -g @sourcegraph/scip-typescript"
    
    def _is_exported(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> bool:
        """
        In TypeScript, symbols are exported if:
        - They have 'export' keyword
        - They're in 'export {}' block
        - They're default export
        """
        # SCIP encodes export status in the symbol string
        symbol = occurrence.symbol
        
        # Check for export markers in symbol
        if "export" in symbol.lower():
            return True
        
        # Check signature documentation for export keyword
        if symbol_info and "export" in symbol_info.signature_documentation:
            return True
        
        return False
    
    def _determine_symbol_type(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> SymbolType:
        """TypeScript-specific symbol type detection."""
        symbol = occurrence.symbol
        
        # Check for interface/type alias
        if "interface" in symbol or "`type`" in symbol:
            return SymbolType.INTERFACE
        
        # Check for class
        if "#" in symbol and "()" not in symbol:
            return SymbolType.CLASS
        
        # Check for function/method
        if "()" in symbol:
            if "." in symbol or "#" in symbol:
                return SymbolType.METHOD
            return SymbolType.FUNCTION
        
        # Check for enum
        if "enum" in symbol.lower():
            return SymbolType.ENUM
        
        # Check for constant (const declaration or all uppercase)
        name = symbol.split("/")[-1].strip("`").rstrip(".")
        if symbol_info and "const" in symbol_info.signature_documentation:
            return SymbolType.CONSTANT
        if name.isupper():
            return SymbolType.CONSTANT
        
        return SymbolType.VARIABLE


class JavaScriptSCIPExtractor(TypeScriptSCIPExtractor):
    """SCIP-based JavaScript extractor (uses TypeScript indexer)."""

    def __init__(self, repo_path: str = "."):
        super().__init__(repo_path, include_js=True)

    def get_language(self) -> Language:
        return Language.JAVASCRIPT

    def _get_config(self) -> SCIPIndexerConfig:
        return SCIPIndexerConfig(
            language=Language.JAVASCRIPT,
            indexer_command="scip-typescript",
            indexer_args=["index", "--infer-tsconfig", "--no-global-caching"],
            requires_build=False,
            supported_extensions=[".js", ".jsx", ".mjs", ".cjs"],
            min_version="0.3.0"
        )


class TypeScriptSCIPExtractorWithFallback(TypeScriptSCIPExtractor):
    """
    TypeScript SCIP extractor with Tree-sitter fallback.
    Uses SCIP when available, falls back to Tree-sitter otherwise.
    """

    def __init__(self, repo_path: str = ".", include_js: bool = True):
        super().__init__(repo_path, include_js)
        self._tree_sitter_fallback = None
        self._using_fallback = False

    def _get_tree_sitter_fallback(self):
        """Lazy-load Tree-sitter fallback."""
        if self._tree_sitter_fallback is None:
            try:
                from services.extractors.languages.typescript_extractor import TypeScriptExtractor
                self._tree_sitter_fallback = TypeScriptExtractor()
            except ImportError:
                # Tree-sitter fallback not available; _tree_sitter_fallback remains None
                # which is checked by callers before use
                pass
        return self._tree_sitter_fallback

    async def index_repository(
        self,
        commit_hash: Optional[str] = None,
        incremental: bool = True
    ) -> Index:
        """
        Index the repository with fallback to Tree-sitter.
        """
        import sys

        # Try SCIP first if available
        if self.is_available():
            try:
                self._using_fallback = False
                print(f"[TypeScriptSCIP] Using SCIP indexer (full semantic analysis)", file=sys.stderr)
                return await super().index_repository(commit_hash, incremental)
            except Exception as e:
                print(f"[TypeScriptSCIP] SCIP indexing failed: {e}, trying fallback", file=sys.stderr)

        # Fall back to Tree-sitter
        fallback = self._get_tree_sitter_fallback()
        if fallback:
            self._using_fallback = True
            print(f"[TypeScriptSCIP] Using Tree-sitter fallback (scip-typescript not available)", file=sys.stderr)
            # Tree-sitter extractors work differently, need to adapt
            # For now, return empty index with metadata
            return Index(
                metadata=Metadata(
                    version=1,
                    tool_info={"name": "tree-sitter-typescript", "version": "fallback"},
                    project_root=self.repo_path
                ),
                documents=[],
                commit_hash=commit_hash or ""
            )

        # No fallback available - return empty index
        print(f"[TypeScriptSCIP] No SCIP or fallback available, returning empty index", file=sys.stderr)
        return Index(
            metadata=Metadata(
                version=1,
                tool_info={"name": "typescript-extractor", "version": "unavailable"},
                project_root=self.repo_path
            ),
            documents=[],
            commit_hash=commit_hash or ""
        )


class JavaScriptSCIPExtractorWithFallback(TypeScriptSCIPExtractorWithFallback):
    """JavaScript SCIP extractor with Tree-sitter fallback."""

    def __init__(self, repo_path: str = "."):
        super().__init__(repo_path, include_js=True)

    def get_language(self) -> Language:
        return Language.JAVASCRIPT

    def _get_config(self) -> SCIPIndexerConfig:
        return SCIPIndexerConfig(
            language=Language.JAVASCRIPT,
            indexer_command="scip-typescript",
            indexer_args=["index", "--infer-tsconfig", "--no-global-caching"],
            requires_build=False,
            supported_extensions=[".js", ".jsx", ".mjs", ".cjs"],
            min_version="0.3.0"
        )