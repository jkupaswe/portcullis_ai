"""
TypeScript/JavaScript SCIP extractor using scip-typescript.

scip-typescript provides:
- Full type information from TypeScript compiler
- JSDoc parsing
- Module resolution
- Declaration file (.d.ts) support
"""
from typing import Optional, List
from ..scip_extractor import SCIPExtractor, SCIPIndexerConfig
from ..scip_types import Language, Document, SymbolInformation, Occurrence, SymbolRole
from ...base_extractor import SymbolType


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