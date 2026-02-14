"""
Python SCIP extractor using scip-python.

scip-python is the official SCIP indexer for Python, providing:
- Full type inference (using pyright/pylsp)
- Cross-module navigation
- Method resolution order awareness
- Decorator handling
"""
from __future__ import annotations

import os
import sys
import asyncio
import tempfile
from pathlib import Path
from typing import Optional, List, Dict, TYPE_CHECKING
from datetime import datetime

from .base_scip_extractor import SCIPExtractor, SCIPIndexerConfig, SCIPExtractorError
from models.scip_schemas import (
    Language, Document, SymbolInformation, Occurrence, SymbolRole,
    Range, Position, SCIPSymbol, Index, Metadata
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

# Import temporal schemas for type hints (avoid circular imports)
if TYPE_CHECKING:
    from models.temporal_schemas import IndexedCommit


class PythonSCIPExtractor(SCIPExtractor):
    """SCIP-based Python extractor."""
    
    def _get_config(self) -> SCIPIndexerConfig:
        return SCIPIndexerConfig(
            language=Language.PYTHON,
            indexer_command="scip-python",
            # NOTE: scip-python CLI requires a path after `index` (use cwd + ".")
            indexer_args=["index", ".", "--project-version", "1.0.0"],
            requires_build=False,
            supported_extensions=[".py", ".pyw", ".pyi"],
            min_version="0.4.0"
        )
    
    def get_language(self) -> Language:
        return Language.PYTHON
    
    def _get_install_instructions(self) -> str:
        return "npm install -g @sourcegraph/scip-python"
    
    def _is_exported(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> bool:
        """
        In Python, symbols are exported if:
        - They don't start with underscore
        - OR they're in __all__
        """
        name = occurrence.symbol.split("/")[-1] if "/" in occurrence.symbol else occurrence.symbol
        name = name.strip("`").rstrip("().")
        
        # Check for private naming convention
        if name.startswith("_"):
            return False
        
        return True
    
    def _determine_symbol_type(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> SymbolType:
        """Python-specific symbol type detection."""
        symbol = occurrence.symbol
        
        # Check for class
        if "#" in symbol:
            # Could be a class or a method
            if "()" in symbol:
                return SymbolType.METHOD if "." in symbol else SymbolType.FUNCTION
            return SymbolType.CLASS
        
        # Check for function/method
        if "()" in symbol or "()." in symbol:
            # Check if it's a method (has class context)
            if symbol_info and symbol_info.enclosing_symbol:
                return SymbolType.METHOD
            return SymbolType.FUNCTION
        
        # Check for import
        if occurrence.is_import():
            return SymbolType.IMPORT
        
        # Check for constant (all uppercase or in type stub)
        name = symbol.split("/")[-1].strip("`").rstrip(".")
        if name.isupper() or name == name.upper():
            return SymbolType.CONSTANT
        
        return SymbolType.VARIABLE
    
    async def index_files(
        self,
        files: List[str],
        commit_hash: Optional[str] = None
    ) -> Index:
        """
        Index specific files only using --files flag.
        
        This is the key optimization for incremental indexing.
        Instead of indexing the entire repository, only index
        the specified files.
        
        Args:
            files: List of file paths (relative to repo root)
            commit_hash: Git commit hash for metadata
            
        Returns:
            Index containing only the specified files
        """
        if not files:
            # Return empty index
            return Index(
                metadata=Metadata(
                    version=1,
                    tool_info={"name": "scip-python", "version": "incremental"},
                    project_root=self.repo_path
                ),
                documents=[],
                commit_hash=commit_hash or ""
            )
        
        if not self.is_available():
            # Fall back to tree-sitter for individual files
            from telemetry.collector import telemetry
            telemetry.indexer_selected(
                language="python",
                indexer_type="tree-sitter",
                scip_available=False,
                fallback_reason="scip-python not installed (incremental)"
            )
            print(f"[PythonSCIP] Using Tree-sitter for {len(files)} files (scip-python not installed)", file=sys.stderr)
            return await self._index_files_with_tree_sitter(files, commit_hash)

        print(f"[PythonSCIP] Using SCIP to index {len(files)} specific files", file=sys.stderr)
        
        # Create temporary directory for output
        with tempfile.TemporaryDirectory() as tmpdir:
            output_file = os.path.join(tmpdir, "index.scip")
            
            # Build command with --files flag
            cmd = [
                self.config.indexer_command
            ] + self.config.indexer_args + [
                "--output", output_file,
                "--files"
            ] + files
            
            print(f"[PythonSCIP] Running: {' '.join(cmd[:10])}... ({len(files)} files)", file=sys.stderr)
            
            try:
                result = await asyncio.create_subprocess_exec(
                    *cmd,
                    cwd=self.repo_path,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                
                stdout, stderr = await asyncio.wait_for(
                    result.communicate(),
                    timeout=120  # 2 minutes for incremental
                )
                
                if result.returncode != 0:
                    error_msg = stderr.decode()[:500]
                    print(f"[PythonSCIP] Indexer failed, falling back to Tree-sitter: {error_msg}", file=sys.stderr)
                    from telemetry.collector import telemetry
                    telemetry.indexer_selected(
                        language="python",
                        indexer_type="tree-sitter",
                        scip_available=True,
                        fallback_reason=f"scip-python failed: {error_msg[:100]}"
                    )
                    return await self._index_files_with_tree_sitter(files, commit_hash)

                # Parse output
                if os.path.exists(output_file):
                    return self._parse_scip_output(output_file, commit_hash or "", None)
                else:
                    print(f"[PythonSCIP] No output file, falling back to Tree-sitter", file=sys.stderr)
                    from telemetry.collector import telemetry
                    telemetry.indexer_selected(
                        language="python",
                        indexer_type="tree-sitter",
                        scip_available=True,
                        fallback_reason="scip-python produced no output"
                    )
                    return await self._index_files_with_tree_sitter(files, commit_hash)

            except asyncio.TimeoutError:
                print(f"[PythonSCIP] Timeout, falling back to Tree-sitter", file=sys.stderr)
                from telemetry.collector import telemetry
                telemetry.indexer_selected(
                    language="python",
                    indexer_type="tree-sitter",
                    scip_available=True,
                    fallback_reason="scip-python timeout"
                )
                return await self._index_files_with_tree_sitter(files, commit_hash)
            except Exception as e:
                print(f"[PythonSCIP] Error, falling back to Tree-sitter: {e}", file=sys.stderr)
                from telemetry.collector import telemetry
                telemetry.indexer_selected(
                    language="python",
                    indexer_type="tree-sitter",
                    scip_available=True,
                    fallback_reason=f"{type(e).__name__}: {str(e)[:100]}"
                )
                return await self._index_files_with_tree_sitter(files, commit_hash)
    
    async def _index_files_with_tree_sitter(
        self,
        files: List[str],
        commit_hash: Optional[str] = None
    ) -> Index:
        """
        Index specific files using tree-sitter fallback.
        
        Used when scip-python is not available or fails.
        """
        print(f"[PythonSCIP] Using tree-sitter for {len(files)} files", file=sys.stderr)
        
        documents = []
        fallback = self._get_tree_sitter_fallback() if hasattr(self, '_get_tree_sitter_fallback') else None
        
        for file_path in files:
            try:
                full_path = os.path.join(self.repo_path, file_path)
                
                if not os.path.exists(full_path):
                    continue
                
                with open(full_path, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
                
                if fallback:
                    symbols = fallback.extract_symbols(content)
                    doc = self._symbols_to_document(file_path, content, symbols)
                else:
                    # Minimal document without symbol extraction
                    doc = Document(
                        relative_path=file_path,
                        language=Language.PYTHON,
                        text=content
                    )
                
                documents.append(doc)
                
            except Exception as e:
                print(f"[PythonSCIP] Error indexing {file_path}: {e}", file=sys.stderr)
                continue
        
        return Index(
            metadata=Metadata(
                version=1,
                tool_info={"name": "tree-sitter", "version": "fallback-incremental"},
                project_root=self.repo_path
            ),
            documents=documents,
            commit_hash=commit_hash or ""
        )


class PythonSCIPExtractorWithFallback(PythonSCIPExtractor):
    """
    Python SCIP extractor with Tree-sitter fallback.
    Uses SCIP when available, falls back to Tree-sitter otherwise.
    """
    
    def __init__(self, repo_path: str = "."):
        super().__init__(repo_path)
        self._tree_sitter_fallback = None
    
    def _get_tree_sitter_fallback(self):
        """Lazy-load Tree-sitter fallback."""
        if self._tree_sitter_fallback is None:
            try:
                from services.extractors.languages.python_extractor import PythonExtractor
                self._tree_sitter_fallback = PythonExtractor()
            except ImportError:
                pass
        return self._tree_sitter_fallback
    
    async def index_repository(
        self,
        commit_hash: Optional[str] = None,
        incremental: bool = True
    ) -> Index:
        """
        Index the repository with fallback to Tree-sitter.

        Returns an Index object (not a dict) for compatibility.
        """
        import sys
        import shutil
        import traceback
        from telemetry.collector import telemetry

        # Check if scip-python is actually installed
        scip_path = shutil.which("scip-python")
        scip_available = self.is_available()

        # Try SCIP first
        try:
            if scip_available:
                # Track SCIP indexer selection
                telemetry.indexer_selected(
                    language="python",
                    indexer_type="scip",
                    scip_available=True,
                    scip_path=scip_path
                )
                print(f"[PythonSCIP] Using SCIP indexer (full semantic analysis)", file=sys.stderr)
                result = await super().index_repository(commit_hash, incremental)
                return result
        except SCIPExtractorError as e:
            # Track fallback due to SCIP error
            telemetry.indexer_selected(
                language="python",
                indexer_type="tree-sitter",
                scip_available=scip_available,
                scip_path=scip_path,
                fallback_reason=f"SCIPExtractorError: {str(e)[:100]}"
            )
            print(f"[PythonSCIP] SCIP failed, falling back to Tree-sitter: {e}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
        except Exception as e:
            # Track fallback due to unexpected error
            telemetry.indexer_selected(
                language="python",
                indexer_type="tree-sitter",
                scip_available=scip_available,
                scip_path=scip_path,
                fallback_reason=f"{type(e).__name__}: {str(e)[:100]}"
            )
            print(f"[PythonSCIP] SCIP failed, falling back to Tree-sitter: {e}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)

        # Fallback to Tree-sitter (either SCIP not available or SCIP failed)
        if not scip_available:
            telemetry.indexer_selected(
                language="python",
                indexer_type="tree-sitter",
                scip_available=False,
                scip_path=None,
                fallback_reason="scip-python not installed"
            )
            print(f"[PythonSCIP] Using Tree-sitter fallback (scip-python not installed)", file=sys.stderr)

        return await self._index_with_tree_sitter(commit_hash)
    
    async def _index_with_tree_sitter(self, commit_hash: Optional[str] = None) -> Index:
        """Index all Python files using Tree-sitter."""
        import sys
        
        fallback = self._get_tree_sitter_fallback()
        
        if commit_hash is None:
            commit_hash = self._get_head_commit()
        
        documents = []
        
        # Find all Python files
        repo_path = Path(self.repo_path)
        python_files = []
        
        # Directories to ignore
        ignore_dirs = {
            'node_modules', 'venv', '.venv', 'env', '.env', '.git',
            '__pycache__', 'dist', 'build', '.tox', 'vendor',
            '.mypy_cache', '.pytest_cache', '.ruff_cache', 'htmlcov',
            'site-packages', 'lib', 'lib64', '.eggs',
        }
        
        for ext in self.config.supported_extensions:
            for f in repo_path.rglob(f"*{ext}"):
                # Skip ignored directories
                if not any(ignored in f.parts for ignored in ignore_dirs):
                    python_files.append(f)
        
        print(f"[PythonSCIP] Found {len(python_files)} Python files", file=sys.stderr)
        
        # Index each file
        for file_path in python_files:
            try:
                content = file_path.read_text(encoding='utf-8', errors='ignore')
                relative_path = str(file_path.relative_to(repo_path))
                
                if fallback:
                    try:
                        symbols = fallback.extract_symbols(content)
                        print(f"[PythonSCIP] Extracted {len(symbols.get('functions', []))} functions, "
                              f"{len(symbols.get('classes', []))} classes from {relative_path}", file=sys.stderr)
                        doc = self._symbols_to_document(relative_path, content, symbols)
                    except Exception as e:
                        print(f"[PythonSCIP] Tree-sitter extraction failed for {relative_path}: {e}", file=sys.stderr)
                        # Create empty document on error
                        doc = Document(
                            relative_path=relative_path,
                            language=Language.PYTHON,
                            text=content
                        )
                else:
                    print(f"[PythonSCIP] No Tree-sitter fallback available", file=sys.stderr)
                    # Empty document if no fallback available
                    doc = Document(
                        relative_path=relative_path,
                        language=Language.PYTHON,
                        text=content
                    )
                
                documents.append(doc)
                print(f"[PythonSCIP] Added document for {relative_path} with "
                      f"{len(doc.occurrences)} occurrences", file=sys.stderr)
                
            except Exception as e:
                print(f"[PythonSCIP] Error indexing {file_path}: {e}", file=sys.stderr)
                continue
        
        print(f"[PythonSCIP] Created index with {len(documents)} documents", file=sys.stderr)
        
        # Return an Index object
        return Index(
            metadata=Metadata(
                version=1,
                tool_info={"name": "tree-sitter", "version": "fallback"},
                project_root=str(repo_path)
            ),
            documents=documents,
            external_symbols=[],
            commit_hash=commit_hash,
            indexed_at=datetime.utcnow(),
            parent_index_hash=""
        )
    
    async def index_file(
        self,
        file_path: str,
        content: Optional[str] = None,
        commit_hash: Optional[str] = None
    ) -> Document:
        """Index a file with fallback to Tree-sitter."""
        try:
            if self.is_available():
                return await super().index_file(file_path, content, commit_hash)
        except Exception as e:
            print(f"[PythonSCIP] SCIP indexing failed: {e}, falling back to Tree-sitter")
        
        # Fallback to Tree-sitter
        if content is None:
            content = self._read_file_at_commit(file_path, commit_hash)
        
        fallback = self._get_tree_sitter_fallback()
        if fallback and content:
            symbols = fallback.extract_symbols(content)
            return self._symbols_to_document(file_path, content, symbols)
        
        # Return empty document
        return Document(
            relative_path=file_path,
            language=Language.PYTHON,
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
                "scip-python",
                "python local",
                f"`{file_path}`/",
                f"{func.name}()."
            )
            # Use column from symbol info for accurate source positions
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
                documentation=[func.docstring] if hasattr(func, 'docstring') and func.docstring else [],
                display_name=func.name
            ))
        
        for cls in symbols.get("classes", []):
            symbol_str = SCIPSymbol.create(
                "scip-python",
                "python local",
                f"`{file_path}`/",
                f"`{cls.name}`#"
            )
            # Use column from symbol info for accurate source positions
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
                documentation=[cls.docstring] if hasattr(cls, 'docstring') and cls.docstring else [],
                display_name=cls.name
            ))

        # Process imports - CRITICAL for dependency tracking
        for imp in symbols.get("imports", []):
            # Handle both dict and SymbolInfo imports
            if isinstance(imp, dict):
                module_name = imp.get("module", "")
                imported_names = imp.get("names", [])
                line_number = imp.get("line_number", 1)
                column = imp.get("column", 0)
            elif hasattr(imp, "name") and hasattr(imp, "type"):
                # SymbolInfo from PythonExtractor._extract_import()
                # .name is either "os" (plain import) or "from X: Y" (from-import)
                raw_name = getattr(imp, "name", "")
                line_number = getattr(imp, "line_number", 1)
                column = getattr(imp, "column", 0)
                if raw_name.startswith("from ") and ": " in raw_name:
                    # "from services.graph: RustworkxDependencyGraph"
                    parts = raw_name[5:].split(": ", 1)
                    module_name = parts[0]
                    imported_names = [parts[1]] if len(parts) > 1 else []
                else:
                    # Plain import: "os" or "services.graph"
                    module_name = raw_name
                    imported_names = []
            else:
                module_name = getattr(imp, "module", "")
                imported_names = getattr(imp, "names", [])
                line_number = getattr(imp, "line_number", 1)
                column = getattr(imp, "column", 0)

            # Create occurrence for the import statement itself
            if module_name:
                import_symbol = SCIPSymbol.create(
                    "scip-python",
                    "python",
                    f"`{module_name}`/",
                    ""
                )

                occurrences.append(Occurrence(
                    range=Range(
                        start=Position(line_number - 1, column),
                        end=Position(line_number - 1, column + len(module_name))
                    ),
                    symbol=import_symbol,
                    symbol_roles=SymbolRole.IMPORT | SymbolRole.READ_ACCESS
                ))

            # Create occurrences for each imported name (from X import a, b, c)
            for imported_name in imported_names:
                if isinstance(imported_name, str):
                    name = imported_name
                    name_col = column  # Use import column as fallback
                else:
                    name = imported_name.get("name", "")
                    name_col = imported_name.get("column", column)
                if name:
                    name_symbol = SCIPSymbol.create(
                        "scip-python",
                        "python",
                        f"`{module_name}`/" if module_name else "",
                        f"{name}."
                    )

                    occurrences.append(Occurrence(
                        range=Range(
                            start=Position(line_number - 1, name_col),
                            end=Position(line_number - 1, name_col + len(name))
                        ),
                        symbol=name_symbol,
                        symbol_roles=SymbolRole.IMPORT | SymbolRole.READ_ACCESS
                    ))

        return Document(
            relative_path=file_path,
            language=Language.PYTHON,
            occurrences=occurrences,
            symbols=symbol_infos,
            text=content
        )
    
    async def _extract_all_symbol_snapshots(
        self,
        indexed_commits: Dict[str, IndexedCommit]
    ):
        """Extract symbol snapshots from all indexed commits."""
        import sys
        
        for commit_hash, indexed in indexed_commits.items():
            if not indexed.index:
                print(f"[TemporalSCIP] WARNING: No index for commit {commit_hash[:8]}", file=sys.stderr)
                continue
            
            # Handle both Index objects and dicts
            index_data = indexed.index
            if hasattr(index_data, 'documents'):
                # It's an Index object - convert to dict first
                index_data = self._index_to_dict(index_data)
            
            docs = index_data.get("documents", [])
            print(f"[TemporalSCIP] Commit {commit_hash[:8]}: {len(docs)} documents", file=sys.stderr)
            
            symbols = self._extract_symbols_from_index(index_data, commit_hash)
            indexed.symbols = symbols
            
            print(f"[TemporalSCIP] Commit {commit_hash[:8]}: {len(symbols)} symbols extracted", file=sys.stderr)
            
            deps = self._extract_dependencies_from_index(index_data, commit_hash)
            indexed.dependencies = deps
            
            print(f"[TemporalSCIP] Commit {commit_hash[:8]}: {len(deps)} dependencies extracted", file=sys.stderr)