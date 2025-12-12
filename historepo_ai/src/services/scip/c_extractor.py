"""
C SCIP extractor using clangd/scip-clang.

scip-clang provides:
- Full type resolution via compilation database
- Macro expansion tracking
- Header file relationships
- Cross-translation-unit analysis
"""
import os
import json
import subprocess
from pathlib import Path
from typing import Optional, List, Dict, Any

from .base_scip_extractor import SCIPExtractor, SCIPIndexerConfig
from ...models.scip_schemas import (
    Language, Document, SymbolInformation, Occurrence, 
    SymbolRole, SyntaxKind, Range, Position, SCIPSymbol
)
from ..base_extractor import SymbolType


class CSCIPExtractor(SCIPExtractor):
    """
    SCIP-based C extractor using scip-clang.
    
    Requires a compile_commands.json for accurate analysis.
    Falls back to basic parsing if compilation database not available.
    """
    
    def _get_config(self) -> SCIPIndexerConfig:
        return SCIPIndexerConfig(
            language=Language.C,
            indexer_command="scip-clang",
            indexer_args=self._build_indexer_args(),
            requires_build=True,  # Needs compile_commands.json
            build_command=self._detect_build_command(),
            supported_extensions=[".c", ".h"],
            min_version="0.1.0"
        )
    
    def get_language(self) -> Language:
        return Language.C
    
    def _get_install_instructions(self) -> str:
        return (
            "Install scip-clang:\n"
            "  - Download from: https://github.com/nicovank/scip-clang/releases\n"
            "  - Or build from source: https://github.com/nicovank/scip-clang\n"
            "\n"
            "For best results, generate compile_commands.json:\n"
            "  - CMake: cmake -DCMAKE_EXPORT_COMPILE_COMMANDS=ON ..\n"
            "  - Make: bear -- make\n"
            "  - Meson: meson compile -C build --ninja-args=-t,compdb > compile_commands.json"
        )
    
    def _build_indexer_args(self) -> List[str]:
        """Build command-line arguments for scip-clang."""
        args = []
        
        # Look for compile_commands.json
        compile_db = self._find_compile_commands()
        if compile_db:
            args.extend(["-p", str(compile_db.parent)])
        
        return args
    
    def _find_compile_commands(self) -> Optional[Path]:
        """Find compile_commands.json in the repository."""
        search_locations = [
            Path(self.repo_path) / "compile_commands.json",
            Path(self.repo_path) / "build" / "compile_commands.json",
            Path(self.repo_path) / "cmake-build-debug" / "compile_commands.json",
            Path(self.repo_path) / "cmake-build-release" / "compile_commands.json",
            Path(self.repo_path) / "out" / "compile_commands.json",
        ]
        
        for location in search_locations:
            if location.exists():
                return location
        
        return None
    
    def _detect_build_command(self) -> str:
        """Detect how to generate compile_commands.json."""
        repo = Path(self.repo_path)
        
        # CMake
        if (repo / "CMakeLists.txt").exists():
            return "cmake -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -B build && cp build/compile_commands.json ."
        
        # Meson
        if (repo / "meson.build").exists():
            return "meson setup build && meson compile -C build --ninja-args=-t,compdb > compile_commands.json"
        
        # Makefile with bear
        if (repo / "Makefile").exists():
            return "bear -- make"
        
        # Autotools
        if (repo / "configure.ac").exists() or (repo / "configure").exists():
            return "./configure && bear -- make"
        
        return ""
    
    def _is_exported(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> bool:
        """
        In C, symbols are exported (have external linkage) if:
        - They are not declared static
        - They are in a header file (.h)
        """
        # Check for static keyword in documentation
        if symbol_info and symbol_info.signature_documentation:
            if "static" in symbol_info.signature_documentation:
                return False
        
        # Symbols in header files are typically exported
        symbol = occurrence.symbol
        if ".h" in symbol or "/h/" in symbol:
            return True
        
        # Default to external linkage
        return True
    
    def _determine_symbol_type(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> SymbolType:
        """C-specific symbol type detection."""
        symbol = occurrence.symbol
        sig = symbol_info.signature_documentation if symbol_info else ""
        
        # Check for struct
        if "struct" in sig or "struct " in symbol:
            return SymbolType.STRUCT
        
        # Check for union
        if "union" in sig or "union " in symbol:
            return SymbolType.CLASS  # Use CLASS for union
        
        # Check for enum
        if "enum" in sig or "enum " in symbol:
            return SymbolType.ENUM
        
        # Check for typedef
        if "typedef" in sig:
            return SymbolType.TYPE
        
        # Check for function
        if "()" in symbol or "()." in symbol:
            return SymbolType.FUNCTION
        
        # Check for macro (#define)
        if occurrence.syntax_kind == SyntaxKind.IDENTIFIER_MACRO_DEFINITION:
            return SymbolType.CONSTANT
        
        # Check for constant (all uppercase or const qualifier)
        name = SCIPSymbol.get_display_name(symbol)
        if name.isupper() or "const " in sig:
            return SymbolType.CONSTANT
        
        return SymbolType.VARIABLE
    
    def is_available(self) -> bool:
        """Check if scip-clang is available."""
        try:
            result = subprocess.run(
                ["scip-clang", "--version"],
                capture_output=True,
                text=True,
                timeout=10
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            # Try alternative: use clangd with SCIP output
            try:
                result = subprocess.run(
                    ["clangd", "--version"],
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                # clangd exists but doesn't directly output SCIP
                # Would need a wrapper - mark as unavailable for now
                return False
            except (subprocess.TimeoutExpired, FileNotFoundError):
                return False
    
    def generate_compile_commands(self) -> bool:
        """
        Attempt to generate compile_commands.json if it doesn't exist.
        
        Returns True if successful or already exists.
        """
        if self._find_compile_commands():
            return True
        
        build_cmd = self._detect_build_command()
        if not build_cmd:
            return False
        
        try:
            result = subprocess.run(
                build_cmd,
                shell=True,
                cwd=self.repo_path,
                capture_output=True,
                timeout=300  # 5 minute timeout
            )
            return result.returncode == 0 and self._find_compile_commands() is not None
        except (subprocess.TimeoutExpired, Exception):
            return False


class CSCIPExtractorWithFallback(CSCIPExtractor):
    """
    C SCIP extractor with Tree-sitter fallback.
    
    Uses SCIP when available, falls back to Tree-sitter otherwise.
    """
    
    def __init__(self, repo_path: str = "."):
        super().__init__(repo_path)
        self._tree_sitter_fallback = None
    
    def _get_tree_sitter_fallback(self):
        """Lazy-load Tree-sitter fallback."""
        if self._tree_sitter_fallback is None:
            try:
                from ..languages.c_extractor import CExtractor
                self._tree_sitter_fallback = CExtractor()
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
            print(f"[CSCIP] SCIP indexing failed: {e}, falling back to Tree-sitter")
        
        # Fallback to Tree-sitter
        fallback = self._get_tree_sitter_fallback()
        if fallback and content:
            symbols = fallback.extract_symbols(content)
            return self._symbols_to_document(file_path, content, symbols)
        
        # Return empty document
        return Document(
            relative_path=file_path,
            language=Language.C,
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
            symbol_str = SCIPSymbol.create(
                "scip-c",
                "c local",
                f"`{file_path}`/",
                f"{func.name}()."
            )
            
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(func.line_number - 1, 0),
                    end=Position(func.line_number - 1, len(func.name))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.DEFINITION
            ))
            
            symbol_infos.append(SymbolInformation(
                symbol=symbol_str,
                display_name=func.name,
                signature_documentation=func.return_type or ""
            ))
        
        for struct in symbols.get("classes", []):  # Structs stored as classes
            symbol_str = SCIPSymbol.create(
                "scip-c",
                "c local",
                f"`{file_path}`/",
                f"`{struct.name}`#"
            )
            
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(struct.line_number - 1, 0),
                    end=Position(struct.line_number - 1, len(struct.name))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.DEFINITION
            ))
            
            symbol_infos.append(SymbolInformation(
                symbol=symbol_str,
                display_name=struct.name
            ))
        
        for const in symbols.get("constants", []):
            symbol_str = SCIPSymbol.create(
                "scip-c",
                "c local",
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
                syntax_kind=SyntaxKind.IDENTIFIER_MACRO_DEFINITION
            ))
            
            symbol_infos.append(SymbolInformation(
                symbol=symbol_str,
                display_name=const.name
            ))
        
        return Document(
            relative_path=file_path,
            language=Language.C,
            occurrences=occurrences,
            symbols=symbol_infos,
            text=content
        )