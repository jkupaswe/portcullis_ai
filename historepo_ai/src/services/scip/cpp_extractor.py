"""
C++ SCIP extractor using scip-clang.

scip-clang provides:
- Full C++ type resolution including templates
- Namespace and class hierarchy
- Virtual method tracking
- Header file relationships
- Cross-translation-unit analysis
"""
import os
import subprocess
from pathlib import Path
from typing import Optional, List, Set

from .base_scip_extractor import SCIPExtractor, SCIPIndexerConfig
from .c_scip_extractor import CSCIPExtractor  # Inherit C functionality
from ...models.scip_schemas import (
    Language, Document, SymbolInformation, Occurrence,
    SymbolRole, SyntaxKind, Range, Position, SCIPSymbol
)
from ..base_extractor import SymbolType


class CppSCIPExtractor(CSCIPExtractor):
    """
    SCIP-based C++ extractor using scip-clang.
    
    Extends the C extractor with C++-specific features:
    - Class/struct with methods
    - Templates
    - Namespaces
    - Access specifiers
    - Virtual functions
    """
    
    def _get_config(self) -> SCIPIndexerConfig:
        return SCIPIndexerConfig(
            language=Language.CPP,
            indexer_command="scip-clang",
            indexer_args=self._build_indexer_args(),
            requires_build=True,
            build_command=self._detect_build_command(),
            supported_extensions=[".cpp", ".cc", ".cxx", ".hpp", ".hxx", ".h", ".hh"],
            min_version="0.1.0"
        )
    
    def get_language(self) -> Language:
        return Language.CPP
    
    def _get_install_instructions(self) -> str:
        return (
            "Install scip-clang:\n"
            "  - Download from: https://github.com/nicovank/scip-clang/releases\n"
            "  - Or build from source: https://github.com/nicovank/scip-clang\n"
            "\n"
            "For best results, generate compile_commands.json:\n"
            "  - CMake: cmake -DCMAKE_EXPORT_COMPILE_COMMANDS=ON ..\n"
            "  - Make: bear -- make\n"
            "  - Meson: meson compile -C build --ninja-args=-t,compdb > compile_commands.json\n"
            "\n"
            "C++ specific:\n"
            "  - Ensure your compiler flags include -std=c++17 or later\n"
            "  - For header-only projects, create a dummy translation unit"
        )
    
    def _is_exported(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> bool:
        """
        In C++, symbols are exported if:
        - They have public access specifier
        - They are not in an anonymous namespace
        - They are not declared static (for free functions)
        """
        if symbol_info and symbol_info.signature_documentation:
            sig = symbol_info.signature_documentation.lower()
            
            # Check access specifiers
            if "private:" in sig or "private " in sig:
                return False
            if "protected:" in sig or "protected " in sig:
                return False  # Could be True depending on definition
            if "public:" in sig or "public " in sig:
                return True
            
            # Check for static
            if "static " in sig and "#" not in occurrence.symbol:
                # Static free function, not static member
                return False
        
        # Check for anonymous namespace
        symbol = occurrence.symbol
        if "`anonymous`" in symbol or "anonymous namespace" in symbol.lower():
            return False
        
        # Default to exported for class members and global symbols
        return True
    
    def _determine_symbol_type(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> SymbolType:
        """C++-specific symbol type detection."""
        symbol = occurrence.symbol
        sig = symbol_info.signature_documentation if symbol_info else ""
        
        # Check for namespace
        if "namespace " in sig or occurrence.syntax_kind == SyntaxKind.IDENTIFIER_NAMESPACE:
            return SymbolType.MODULE
        
        # Check for class
        if "class " in sig:
            return SymbolType.CLASS
        
        # Check for struct
        if "struct " in sig:
            return SymbolType.STRUCT
        
        # Check for enum (including enum class)
        if "enum " in sig:
            return SymbolType.ENUM
        
        # Check for template
        if "template" in sig:
            # Could be template class, function, or variable
            if "class " in sig or "struct " in sig:
                return SymbolType.CLASS
            if "()" in symbol:
                return SymbolType.FUNCTION
        
        # Check for method vs function
        if "()" in symbol or "()." in symbol:
            # Method has # before the method name (class context)
            if "#" in symbol:
                # Check for special methods
                name = SCIPSymbol.get_display_name(symbol)
                if name.startswith("~"):
                    return SymbolType.METHOD  # Destructor
                if name.startswith("operator"):
                    return SymbolType.METHOD  # Operator overload
                return SymbolType.METHOD
            return SymbolType.FUNCTION
        
        # Check for using declaration/alias
        if "using " in sig:
            return SymbolType.TYPE
        
        # Check for typedef
        if "typedef " in sig:
            return SymbolType.TYPE
        
        # Check for constexpr/const
        if "constexpr " in sig or "const " in sig:
            name = SCIPSymbol.get_display_name(symbol)
            if name.isupper():
                return SymbolType.CONSTANT
        
        # Check for macro
        if occurrence.syntax_kind == SyntaxKind.IDENTIFIER_MACRO_DEFINITION:
            return SymbolType.CONSTANT
        
        return SymbolType.VARIABLE
    
    def _extract_template_parameters(
        self,
        symbol_info: SymbolInformation
    ) -> List[str]:
        """Extract template parameters from a symbol's signature."""
        sig = symbol_info.signature_documentation if symbol_info else ""
        
        # Look for template<...>
        if "template<" not in sig and "template <" not in sig:
            return []
        
        params = []
        # Simple extraction - doesn't handle nested templates well
        import re
        match = re.search(r'template\s*<([^>]+)>', sig)
        if match:
            param_str = match.group(1)
            # Split by comma, handling nested templates is complex
            for param in param_str.split(','):
                param = param.strip()
                # Extract just the name (last word)
                parts = param.split()
                if parts:
                    params.append(parts[-1])
        
        return params
    
    def _is_virtual_method(
        self,
        symbol_info: Optional[SymbolInformation]
    ) -> bool:
        """Check if a method is virtual."""
        if not symbol_info:
            return False
        
        sig = symbol_info.signature_documentation.lower()
        return "virtual " in sig or " override" in sig or "= 0" in sig


class CppSCIPExtractorWithFallback(CppSCIPExtractor):
    """
    C++ SCIP extractor with Tree-sitter fallback.
    """
    
    def __init__(self, repo_path: str = "."):
        super().__init__(repo_path)
        self._tree_sitter_fallback = None
    
    def _get_tree_sitter_fallback(self):
        """Lazy-load Tree-sitter fallback."""
        if self._tree_sitter_fallback is None:
            try:
                from ..languages.cpp_extractor import CppExtractor
                self._tree_sitter_fallback = CppExtractor()
            except ImportError:
                pass
        return self._tree_sitter_fallback
    
    async def index_file(
        self,
        file_path: str,
        content: Optional[str] = None,
        commit_hash: Optional[str] = None
    ) -> Document:
        """Index a file with fallback to Tree-sitter."""
        try:
            if self.is_available() and self._find_compile_commands():
                return await super().index_file(file_path, content, commit_hash)
        except Exception as e:
            print(f"[CppSCIP] SCIP indexing failed: {e}, falling back to Tree-sitter")
        
        # Fallback to Tree-sitter
        fallback = self._get_tree_sitter_fallback()
        if fallback and content:
            symbols = fallback.extract_symbols(content)
            return self._symbols_to_document(file_path, content, symbols)
        
        return Document(
            relative_path=file_path,
            language=Language.CPP,
            text=content or ""
        )
    
    def _symbols_to_document(
        self,
        file_path: str,
        content: str,
        symbols: dict
    ) -> Document:
        """Convert Tree-sitter symbols to SCIP Document."""
        occurrences = []
        symbol_infos = []
        
        for func in symbols.get("functions", []):
            # Determine if it's a method or function based on name
            is_method = "::" in func.name
            symbol_suffix = f"{func.name}()."
            
            symbol_str = SCIPSymbol.create(
                "scip-cpp",
                "cpp local",
                f"`{file_path}`/",
                symbol_suffix
            )
            
            modifiers = getattr(func, 'modifiers', set()) or set()
            
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(func.line_number - 1, 0),
                    end=Position(func.line_number - 1, len(func.name.split("::")[-1]))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.DEFINITION
            ))
            
            symbol_infos.append(SymbolInformation(
                symbol=symbol_str,
                display_name=func.name,
                signature_documentation=f"{func.return_type or 'void'} {func.name}({', '.join(func.parameters or [])})"
            ))
        
        for cls in symbols.get("classes", []):
            # Determine if class, struct, or namespace
            name = cls.name
            prefix = ""
            if name.startswith("struct "):
                prefix = "struct "
                name = name[7:]
            elif name.startswith("namespace "):
                prefix = "namespace "
                name = name[10:]
            elif name.startswith("class "):
                prefix = "class "
                name = name[6:]
            
            symbol_str = SCIPSymbol.create(
                "scip-cpp",
                "cpp local",
                f"`{file_path}`/",
                f"`{name}`#"
            )
            
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(cls.line_number - 1, 0),
                    end=Position(cls.line_number - 1, len(name))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.DEFINITION
            ))
            
            symbol_infos.append(SymbolInformation(
                symbol=symbol_str,
                display_name=name,
                signature_documentation=f"{prefix}{name}"
            ))
        
        for const in symbols.get("constants", []):
            symbol_str = SCIPSymbol.create(
                "scip-cpp",
                "cpp local",
                f"`{file_path}`/",
                f"`{const.name}`."
            )
            
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(const.line_number - 1, 0),
                    end=Position(const.line_number - 1, len(const.name))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.DEFINITION,
                syntax_kind=SyntaxKind.IDENTIFIER_CONSTANT
            ))
            
            symbol_infos.append(SymbolInformation(
                symbol=symbol_str,
                display_name=const.name
            ))
        
        return Document(
            relative_path=file_path,
            language=Language.CPP,
            occurrences=occurrences,
            symbols=symbol_infos,
            text=content
        )