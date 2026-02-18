"""
TypeScript/JavaScript SCIP extractor using scip-typescript.

scip-typescript provides:
- Full type information from TypeScript compiler
- JSDoc parsing
- Module resolution
- Declaration file (.d.ts) support
"""
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict

from .base_scip_extractor import SCIPExtractor, SCIPIndexerConfig
from models.scip_schemas import (
    Language, Document, SymbolInformation, Occurrence, SymbolRole,
    Index, Metadata, Range, Position, SCIPSymbol
)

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

    Uses SCIP when available and produces documents. Falls back to
    Tree-sitter structural extraction when SCIP is unavailable or
    produces empty output (e.g. missing node_modules in worktrees).

    Smart tsconfig resolution:
    - Monorepos often have auxiliary tsconfig files (e.g. dev-docs/, website/)
      that extend packages not available in worktrees (no node_modules).
    - ``--infer-tsconfig`` discovers ALL tsconfig files and fails if any
      cannot be resolved, causing SCIP to fail entirely.
    - We prefer ``--tsconfig tsconfig.json`` (root) when available, which
      typically covers all source packages without touching auxiliary dirs.
    - Falls back to ``--infer-tsconfig`` only when no root tsconfig exists.
    """

    # Directories whose tsconfig.json files commonly break --infer-tsconfig
    # because they extend external packages (e.g. @tsconfig/docusaurus).
    _AUXILIARY_TSCONFIG_DIRS = frozenset({
        'dev-docs', 'docs', 'website', 'docusaurus', 'storybook',
        '.storybook', 'examples', 'e2e', 'cypress',
    })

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
                pass
        return self._tree_sitter_fallback

    def _resolve_tsconfig_args(self) -> List[str]:
        """
        Determine the best scip-typescript indexer args for this repo.

        scip-typescript CLI:
            scip-typescript index [options] [projects...]
        where ``[projects...]`` are positional tsconfig paths.

        Strategy:
        1. If a root tsconfig.json exists AND there are auxiliary tsconfig
           dirs that could break ``--infer-tsconfig``, pass the root
           tsconfig.json as a positional project arg instead.
        2. Otherwise use ``--infer-tsconfig`` for automatic discovery.
        3. Preserves extra flags from the original config (e.g.
           ``--no-global-caches`` for JavaScript extractor).

        Returns:
            List of indexer args (e.g. ["index", "tsconfig.json"]).
        """
        # Collect extra flags from original config that aren't tsconfig-related
        original = self._get_config().indexer_args
        extra_flags = [
            arg for arg in original
            if arg not in ("index", "--infer-tsconfig") and not arg.startswith("tsconfig")
        ]

        root_tsconfig = os.path.join(self.repo_path, "tsconfig.json")

        if os.path.exists(root_tsconfig):
            # Check if the repo has auxiliary directories with tsconfig files
            # that could break --infer-tsconfig in a worktree (no node_modules).
            has_auxiliary = False
            try:
                for entry in os.listdir(self.repo_path):
                    if entry.lower() in self._AUXILIARY_TSCONFIG_DIRS:
                        candidate = os.path.join(self.repo_path, entry, "tsconfig.json")
                        if os.path.exists(candidate):
                            has_auxiliary = True
                            print(
                                f"[TypeScriptSCIP] Found auxiliary tsconfig in {entry}/ "
                                f"- using explicit root tsconfig instead of --infer-tsconfig",
                                file=sys.stderr,
                            )
                            break
            except OSError:
                pass

            if has_auxiliary:
                # Positional project arg — NOT a flag
                return ["index"] + extra_flags + ["tsconfig.json"]

        # No auxiliary risk or no root tsconfig — use auto-discovery
        return ["index", "--infer-tsconfig"] + extra_flags

    async def index_repository(
        self,
        commit_hash: Optional[str] = None,
        incremental: bool = True
    ) -> Index:
        """Index with SCIP, falling back to Tree-sitter if empty/unavailable."""
        import traceback

        # Try SCIP first if available
        if self.is_available():
            try:
                self._using_fallback = False

                # Dynamically resolve the best tsconfig strategy for this repo
                resolved_args = self._resolve_tsconfig_args()
                self.config.indexer_args = resolved_args

                print(f"[TypeScriptSCIP] Using SCIP indexer (full semantic analysis)",
                      file=sys.stderr)
                print(f"[TypeScriptSCIP] Indexer args: {resolved_args}",
                      file=sys.stderr)
                result = await super().index_repository(commit_hash, incremental)
                # Check if SCIP actually produced documents
                if result and hasattr(result, 'documents') and len(result.documents) > 0:
                    return result
                print(f"[TypeScriptSCIP] SCIP produced empty output, "
                      f"falling back to tree-sitter", file=sys.stderr)
            except Exception as e:
                print(f"[TypeScriptSCIP] SCIP failed: {e}, "
                      f"falling back to tree-sitter", file=sys.stderr)
                traceback.print_exc(file=sys.stderr)

        # Fall back to Tree-sitter
        self._using_fallback = True
        return await self._index_with_tree_sitter(commit_hash)

    async def _index_with_tree_sitter(
        self, commit_hash: Optional[str] = None
    ) -> Index:
        """Index all TypeScript/JavaScript files using Tree-sitter."""
        fallback = self._get_tree_sitter_fallback()

        if commit_hash is None:
            commit_hash = self._get_head_commit()

        documents: List[Document] = []
        repo_path = Path(self.repo_path)

        ignore_dirs = {
            'node_modules', 'dist', 'build', '.git', '.next',
            'coverage', '.turbo', '.cache', 'out', '__pycache__',
        }

        ts_files: List[Path] = []
        for ext in self.config.supported_extensions:
            for f in repo_path.rglob(f"*{ext}"):
                if not any(ignored in f.parts for ignored in ignore_dirs):
                    ts_files.append(f)

        print(f"[TypeScriptSCIP] Tree-sitter fallback: "
              f"indexing {len(ts_files)} TypeScript/JS files", file=sys.stderr)

        for file_path in ts_files:
            try:
                content = file_path.read_text(encoding='utf-8', errors='ignore')
                relative_path = str(file_path.relative_to(repo_path))

                if fallback:
                    try:
                        symbols = fallback.extract_symbols(content)
                        doc = self._symbols_to_document(relative_path, content, symbols)
                    except Exception as e:
                        print(f"[TypeScriptSCIP] Tree-sitter extraction failed "
                              f"for {relative_path}: {e}", file=sys.stderr)
                        doc = Document(
                            relative_path=relative_path,
                            language=Language.TYPESCRIPT,
                            text=content
                        )
                else:
                    doc = Document(
                        relative_path=relative_path,
                        language=Language.TYPESCRIPT,
                        text=content
                    )

                documents.append(doc)
            except Exception as e:
                print(f"[TypeScriptSCIP] Error indexing {file_path}: {e}",
                      file=sys.stderr)
                continue

        print(f"[TypeScriptSCIP] Tree-sitter produced "
              f"{len(documents)} documents", file=sys.stderr)

        return Index(
            metadata=Metadata(
                version=1,
                tool_info={"name": "tree-sitter", "version": "fallback-ts"},
                project_root=str(repo_path)
            ),
            documents=documents,
            external_symbols=[],
            commit_hash=commit_hash or "",
            indexed_at=datetime.utcnow(),
            parent_index_hash=""
        )

    def _symbols_to_document(
        self,
        file_path: str,
        content: str,
        symbols: dict
    ) -> Document:
        """
        Convert Tree-sitter extracted symbols to a SCIP Document.

        Extraction priority: imports > functions/classes > variables/constants.
        Partial results are always emitted — never discard a document because
        one category failed.
        """
        occurrences: List[Occurrence] = []
        symbol_infos: List[SymbolInformation] = []

        # Functions (includes methods via tree-sitter)
        for func in symbols.get("functions", []):
            symbol_str = SCIPSymbol.create(
                "scip-typescript",
                "typescript local",
                f"`{file_path}`/",
                f"{func.name}()."
            )
            col = getattr(func, 'column', 0)
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(func.line_number - 1, col),
                    end=Position(func.line_number - 1, col + len(func.name))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.DEFINITION
            ))
            symbol_infos.append(SymbolInformation(
                symbol=symbol_str,
                documentation=[func.docstring] if getattr(func, 'docstring', None) else [],
                display_name=func.name
            ))

        # Classes (includes interfaces, type aliases, enums from TS extractor)
        for cls in symbols.get("classes", []):
            symbol_str = SCIPSymbol.create(
                "scip-typescript",
                "typescript local",
                f"`{file_path}`/",
                f"`{cls.name}`#"
            )
            col = getattr(cls, 'column', 0)
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(cls.line_number - 1, col),
                    end=Position(cls.line_number - 1, col + len(cls.name))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.DEFINITION
            ))
            symbol_infos.append(SymbolInformation(
                symbol=symbol_str,
                documentation=[cls.docstring] if getattr(cls, 'docstring', None) else [],
                display_name=cls.name
            ))

        # Imports — CRITICAL for package graph cross-package edges
        for imp in symbols.get("imports", []):
            # TypeScriptExtractor._extract_import returns SymbolInfo objects
            # with name (imported symbol name) and line_number/column
            name = getattr(imp, 'name', None) or str(imp)
            col = getattr(imp, 'column', 0)
            line = getattr(imp, 'line_number', 1)

            import_symbol = SCIPSymbol.create(
                "scip-typescript",
                "typescript local",
                f"`{file_path}`/",
                f"`{name}`."
            )
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(line - 1, col),
                    end=Position(line - 1, col + len(name))
                ),
                symbol=import_symbol,
                symbol_roles=SymbolRole.IMPORT | SymbolRole.READ_ACCESS
            ))

        # Constants
        for const in symbols.get("constants", []):
            symbol_str = SCIPSymbol.create(
                "scip-typescript",
                "typescript local",
                f"`{file_path}`/",
                f"{const.name}."
            )
            col = getattr(const, 'column', 0)
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(const.line_number - 1, col),
                    end=Position(const.line_number - 1, col + len(const.name))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.DEFINITION
            ))
            symbol_infos.append(SymbolInformation(
                symbol=symbol_str,
                documentation=[],
                display_name=const.name
            ))

        # Variables
        for var in symbols.get("variables", []):
            symbol_str = SCIPSymbol.create(
                "scip-typescript",
                "typescript local",
                f"`{file_path}`/",
                f"{var.name}."
            )
            col = getattr(var, 'column', 0)
            occurrences.append(Occurrence(
                range=Range(
                    start=Position(var.line_number - 1, col),
                    end=Position(var.line_number - 1, col + len(var.name))
                ),
                symbol=symbol_str,
                symbol_roles=SymbolRole.DEFINITION
            ))

        return Document(
            relative_path=file_path,
            language=Language.TYPESCRIPT,
            occurrences=occurrences,
            symbols=symbol_infos,
            text=content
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