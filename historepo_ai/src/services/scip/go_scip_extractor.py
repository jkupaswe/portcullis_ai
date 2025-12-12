"""
Go SCIP extractor using scip-go.

scip-go provides:
- Full type resolution from go.mod
- Interface implementation detection
- Package-level symbol visibility
- Embedded struct handling
"""
from typing import Optional
from ..scip_extractor import SCIPExtractor, SCIPIndexerConfig
from ..scip_types import Language, SymbolInformation, Occurrence
from ...base_extractor import SymbolType


class GoSCIPExtractor(SCIPExtractor):
    """SCIP-based Go extractor."""
    
    def _get_config(self) -> SCIPIndexerConfig:
        return SCIPIndexerConfig(
            language=Language.GO,
            indexer_command="scip-go",
            indexer_args=["--module-root", self.repo_path],
            requires_build=False,  # Go modules are analyzed directly
            supported_extensions=[".go"],
            min_version="0.1.0"
        )
    
    def get_language(self) -> Language:
        return Language.GO
    
    def _get_install_instructions(self) -> str:
        return "go install github.com/sourcegraph/scip-go@latest"
    
    def _is_exported(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> bool:
        """
        In Go, symbols are exported if they start with uppercase.
        This is a language-level rule, not a convention.
        """
        name = occurrence.symbol.split("/")[-1].strip("`").rstrip("().")
        return len(name) > 0 and name[0].isupper()
    
    def _determine_symbol_type(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> SymbolType:
        """Go-specific symbol type detection."""
        symbol = occurrence.symbol
        
        # Check for interface
        if symbol_info:
            sig = symbol_info.signature_documentation
            if "interface" in sig:
                return SymbolType.INTERFACE
            if "struct" in sig:
                return SymbolType.CLASS
        
        # Check for type (struct/interface/alias)
        if "#" in symbol and "()" not in symbol:
            return SymbolType.CLASS
        
        # Check for function/method
        if "()" in symbol:
            # Method has receiver in symbol
            if ")." in symbol:  # e.g., (Type).Method()
                return SymbolType.METHOD
            return SymbolType.FUNCTION
        
        # Check for constant
        name = symbol.split("/")[-1].strip("`").rstrip(".")
        if name.isupper() or (symbol_info and "const" in symbol_info.signature_documentation):
            return SymbolType.CONSTANT
        
        return SymbolType.VARIABLE