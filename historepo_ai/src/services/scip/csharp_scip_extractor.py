"""
C# SCIP extractor using scip-dotnet.

scip-dotnet provides:
- Full type resolution from .NET SDK
- Roslyn-based semantic analysis
- NuGet dependency resolution
- Cross-project references
- Generic type handling
- LINQ expression analysis
"""
import os
import subprocess
from pathlib import Path
from typing import Optional, List, Set

from .base_scip_extractor import SCIPExtractor, SCIPIndexerConfig
from ...models.scip_schemas import (
    Language, Document, SymbolInformation, Occurrence,
    SymbolRole, SyntaxKind, Range, Position, SCIPSymbol
)
from ..extractors.base_extractor import SymbolType


class CSharpSCIPExtractor(SCIPExtractor):
    """
    SCIP-based C# extractor using scip-dotnet.
    
    Requires:
    - .NET SDK 6.0 or later
    - scip-dotnet global tool
    - Valid .csproj or .sln file
    """
    
    def __init__(self, repo_path: str = "."):
        super().__init__(repo_path)
        self._solution_file: Optional[Path] = None
        self._project_files: List[Path] = []
    
    def _get_config(self) -> SCIPIndexerConfig:
        return SCIPIndexerConfig(
            language=Language.CSHARP,
            indexer_command="scip-dotnet",
            indexer_args=self._build_indexer_args(),
            requires_build=True,  # Needs dotnet restore/build
            build_command=self._detect_build_command(),
            supported_extensions=[".cs"],
            min_version="0.3.0"
        )
    
    def get_language(self) -> Language:
        return Language.CSHARP
    
    def _get_install_instructions(self) -> str:
        return (
            "Install scip-dotnet:\n"
            "  dotnet tool install --global scip-dotnet\n"
            "\n"
            "Requirements:\n"
            "  - .NET SDK 6.0 or later\n"
            "  - Valid .csproj or .sln file in the repository\n"
            "\n"
            "For best results:\n"
            "  - Run 'dotnet restore' before indexing\n"
            "  - Ensure all NuGet packages are available\n"
            "\n"
            "Download/docs: https://github.com/sourcegraph/scip-dotnet"
        )
    
    def _build_indexer_args(self) -> List[str]:
        """Build command-line arguments for scip-dotnet."""
        args = ["index"]
        
        # Find solution or project file
        solution = self._find_solution_file()
        if solution:
            args.extend(["--solution", str(solution)])
            self._solution_file = solution
        else:
            # Find project files
            projects = self._find_project_files()
            if projects:
                self._project_files = projects
                # scip-dotnet can index without explicit project if run from repo root
        
        return args
    
    def _find_solution_file(self) -> Optional[Path]:
        """Find .sln file in the repository."""
        repo = Path(self.repo_path)
        
        # Check root first
        sln_files = list(repo.glob("*.sln"))
        if sln_files:
            # Prefer non-test solutions
            for sln in sln_files:
                if "test" not in sln.name.lower():
                    return sln
            return sln_files[0]
        
        # Check one level deep
        for subdir in repo.iterdir():
            if subdir.is_dir() and not subdir.name.startswith('.'):
                sln_files = list(subdir.glob("*.sln"))
                if sln_files:
                    return sln_files[0]
        
        return None
    
    def _find_project_files(self) -> List[Path]:
        """Find .csproj files in the repository."""
        repo = Path(self.repo_path)
        return list(repo.rglob("*.csproj"))
    
    def _detect_build_command(self) -> str:
        """Detect the appropriate build command."""
        solution = self._find_solution_file()
        if solution:
            return f"dotnet restore {solution} && dotnet build {solution} --no-restore"
        
        projects = self._find_project_files()
        if projects:
            return "dotnet restore && dotnet build --no-restore"
        
        return "dotnet build"
    
    def is_available(self) -> bool:
        """Check if scip-dotnet is available."""
        try:
            # Check for scip-dotnet
            result = subprocess.run(
                ["scip-dotnet", "--version"],
                capture_output=True,
                text=True,
                timeout=10
            )
            if result.returncode == 0:
                return True
            
            # Try as dotnet tool
            result = subprocess.run(
                ["dotnet", "tool", "run", "scip-dotnet", "--", "--version"],
                capture_output=True,
                text=True,
                timeout=10
            )
            return result.returncode == 0
            
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False
    
    def _is_exported(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> bool:
        """
        In C#, symbols are exported if:
        - They have 'public' or 'internal' access modifier
        - They're not explicitly 'private' or 'protected'
        """
        if symbol_info and symbol_info.signature_documentation:
            sig = symbol_info.signature_documentation.lower()
            
            if "public " in sig:
                return True
            if "internal " in sig:
                return True  # Visible within assembly
            if "private " in sig or "protected " in sig:
                return False
        
        # Default: check naming conventions
        # In C#, public members typically use PascalCase
        name = SCIPSymbol.get_display_name(occurrence.symbol)
        if name and len(name) > 0:
            # PascalCase suggests public
            return name[0].isupper()
        
        return True
    
    def _determine_symbol_type(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> SymbolType:
        """C#-specific symbol type detection."""
        symbol = occurrence.symbol
        sig = symbol_info.signature_documentation if symbol_info else ""
        
        # Check for interface
        if "interface " in sig:
            return SymbolType.INTERFACE
        
        # Check for enum
        if "enum " in sig:
            return SymbolType.ENUM
        
        # Check for struct
        if "struct " in sig:
            return SymbolType.STRUCT
        
        # Check for record
        if "record " in sig:
            return SymbolType.CLASS  # Records are reference types
        
        # Check for delegate
        if "delegate " in sig:
            return SymbolType.TYPE
        
        # Check for class
        if "class " in sig:
            return SymbolType.CLASS
        
        # Check for namespace
        if occurrence.syntax_kind == SyntaxKind.IDENTIFIER_NAMESPACE:
            return SymbolType.MODULE
        
        # Check for property (has get/set)
        if "get;" in sig or "set;" in sig or "{ get" in sig or "{ set" in sig:
            return SymbolType.VARIABLE
        
        # Check for method/function
        if "()" in symbol or "()." in symbol:
            name = SCIPSymbol.get_display_name(symbol)
            
            # Constructor
            if "#" in symbol:
                # Check if name matches class name
                class_part = symbol.split("#")[0].split("/")[-1].strip("`")
                if name == class_part:
                    return SymbolType.CONSTRUCTOR
            
            return SymbolType.METHOD
        
        # Check for event
        if "event " in sig:
            return SymbolType.VARIABLE
        
        # Check for constant
        if "const " in sig or "readonly " in sig:
            return SymbolType.CONSTANT
        
        name = SCIPSymbol.get_display_name(symbol)
        if name and name.isupper():
            return SymbolType.CONSTANT
        
        return SymbolType.VARIABLE
    
    def _extract_generic_parameters(
        self,
        symbol_info: Optional[SymbolInformation]
    ) -> List[str]:
        """Extract generic type parameters from signature."""
        if not symbol_info or not symbol_info.signature_documentation:
            return []
        
        sig = symbol_info.signature_documentation
        
        # Look for <T, U, ...> pattern
        import re
        match = re.search(r'<([^>]+)>', sig)
        if match:
            params_str = match.group(1)
            return [p.strip() for p in params_str.split(',')]
        
        return []
    
    def _is_async_method(
        self,
        symbol_info: Optional[SymbolInformation]
    ) -> bool:
        """Check if a method is async."""
        if not symbol_info:
            return False
        
        sig = symbol_info.signature_documentation.lower()
        return "async " in sig or "task<" in sig or "valuetask<" in sig
    
    def _is_extension_method(
        self,
        symbol_info: Optional[SymbolInformation]
    ) -> bool:
        """Check if a method is an extension method."""
        if not symbol_info:
            return False
        
        sig = symbol_info.signature_documentation
        # Extension methods have 'this' as first parameter
        return "(this " in sig
    
    def _get_base_types(
        self,
        symbol_info: Optional[SymbolInformation]
    ) -> List[str]:
        """Extract base class and implemented interfaces."""
        if not symbol_info:
            return []
        
        bases = []
        
        for rel in symbol_info.relationships:
            if rel.is_implementation:
                bases.append(rel.symbol)
            if rel.is_type_definition:
                bases.append(rel.symbol)
        
        return bases


class CSharpSCIPExtractorWithFallback(CSharpSCIPExtractor):
    """
    C# SCIP extractor with Tree-sitter fallback.
    
    Uses SCIP when available, falls back to Tree-sitter otherwise.
    """
    
    def __init__(self, repo_path: str = "."):
        super().__init__(repo_path)
        self._tree_sitter_fallback = None
    
    def _get_tree_sitter_fallback(self):
        """Lazy-load Tree-sitter fallback."""
        if self._tree_sitter_fallback is None:
            try:
                from ..extractors.languages.csharp_extractor import CSharpExtractor
                self._tree_sitter_fallback = CSharpExtractor()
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
            if self.is_available():
                # Check for solution/project file
                if self._solution_file or self._project_files:
                    return await super().index_file(file_path, content, commit_hash)
        except Exception as e:
            print(f"[CSharpSCIP] SCIP indexing failed: {e}, falling back to Tree-sitter")
        
        # Fallback to Tree-sitter
        fallback = self._get_tree_sitter_fallback()
        if fallback and content:
            symbols = fallback.extract_symbols(content)
            return self._symbols_to_document(file_path, content, symbols)
        
        return Document(
            relative_path=file_path,
            language=Language.CSHARP,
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
        
        # Process functions/methods
        for func in symbols.get("functions", []):
            is_method = hasattr(func, 'modifiers') and func.modifiers
            symbol_suffix = f"{func.name}()."
            
            symbol_str = SCIPSymbol.create(
                "scip-dotnet",
                "csharp local",
                f"`{file_path}`/",
                symbol_suffix
            )
            
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(func.line_number - 1, 0),
                    end=Position(func.line_number - 1, len(func.name))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.DEFINITION
            ))
            
            sig_parts = []
            if hasattr(func, 'modifiers') and func.modifiers:
                sig_parts.extend(sorted(func.modifiers))
            if func.return_type:
                sig_parts.append(func.return_type)
            sig_parts.append(func.name)
            if hasattr(func, 'parameters') and func.parameters:
                sig_parts.append(f"({', '.join(func.parameters)})")
            else:
                sig_parts.append("()")
            
            symbol_infos.append(SymbolInformation(
                symbol=symbol_str,
                display_name=func.name,
                signature_documentation=" ".join(sig_parts)
            ))
        
        # Process classes/interfaces/structs
        for cls in symbols.get("classes", []):
            name = cls.name
            
            # Handle namespace prefix
            if name.startswith("namespace "):
                name = name[10:]
                syntax_kind = SyntaxKind.IDENTIFIER_NAMESPACE
            else:
                syntax_kind = SyntaxKind.IDENTIFIER_TYPE
            
            symbol_str = SCIPSymbol.create(
                "scip-dotnet",
                "csharp local",
                f"`{file_path}`/",
                f"`{name}`#"
            )
            
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(cls.line_number - 1, 0),
                    end=Position(cls.line_number - 1, len(name))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.DEFINITION,
                syntax_kind=syntax_kind
            ))
            
            sig = name
            if hasattr(cls, 'modifiers') and cls.modifiers:
                sig = f"{' '.join(sorted(cls.modifiers))} {sig}"
            
            symbol_infos.append(SymbolInformation(
                symbol=symbol_str,
                display_name=name,
                signature_documentation=sig
            ))
        
        # Process imports (using directives)
        for imp in symbols.get("imports", []):
            symbol_str = SCIPSymbol.create(
                "scip-dotnet",
                "csharp local",
                f"`{imp.name}`/"
            )
            
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(imp.line_number - 1, 0),
                    end=Position(imp.line_number - 1, len(imp.name))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.IMPORT
            ))
        
        # Process constants
        for const in symbols.get("constants", []):
            symbol_str = SCIPSymbol.create(
                "scip-dotnet",
                "csharp local",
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
                display_name=const.name,
                signature_documentation="const"
            ))
        
        # Process variables/fields
        for var in symbols.get("variables", []):
            symbol_str = SCIPSymbol.create(
                "scip-dotnet",
                "csharp local",
                f"`{file_path}`/",
                f"`{var.name}`."
            )
            
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(var.line_number - 1, 0),
                    end=Position(var.line_number - 1, len(var.name))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.DEFINITION
            ))
            
            symbol_infos.append(SymbolInformation(
                symbol=symbol_str,
                display_name=var.name
            ))
        
        return Document(
            relative_path=file_path,
            language=Language.CSHARP,
            occurrences=occurrences,
            symbols=symbol_infos,
            text=content
        )