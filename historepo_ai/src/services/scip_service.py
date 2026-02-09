"""
SCIP Integration Service - Orchestrates code intelligence indexing.

Provides:
- Automatic language detection and indexer selection
- Incremental indexing on git commits
- Historical symbol lookups
- Cross-repository navigation
"""
import hashlib
import os
import sys
import time
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Any, Tuple, Union
from dataclasses import dataclass

from telemetry import telemetry

from services.git_service import GitService
from storage.scip_store import SCIPStore, SCIPIndexMetadata, IncrementalIndexDelta

# Import source resolver
try:
    from services.temporal.source_resolver import DocumentSourceResolver, enrich_index_with_resolved_names
    HAS_SOURCE_RESOLVER = True
except ImportError:
    HAS_SOURCE_RESOLVER = False
    DocumentSourceResolver = None
    enrich_index_with_resolved_names = None

# Import SCIP extractors conditionally
try:
    from services.scip.base_scip_extractor import SCIPExtractor
    from services.scip import (
        get_scip_extractor,
        get_available_scip_languages,
        SCIPExtractorFactory
    )
    HAS_SCIP = True
except ImportError:
    HAS_SCIP = False
    SCIPExtractor = None


@dataclass
class SymbolAtCommit:
    """Represents a symbol as it existed at a specific commit."""
    symbol_name: str
    qualified_name: str
    kind: str
    file_path: str
    line: int
    commit_hash: str
    documentation: Optional[str] = None


@dataclass
class SymbolUsageHistory:
    """Tracks how a symbol's usage changed over time."""
    symbol_name: str
    usage_counts: Dict[str, int]  # commit_hash -> usage_count
    first_seen: str  # commit_hash
    last_modified: str  # commit_hash
    files_using: Dict[str, List[str]]  # commit_hash -> list of files


@dataclass
class CrossRepoReference:
    """Reference to a symbol in another repository."""
    source_repo: str
    source_file: str
    source_line: int
    target_repo: str
    target_symbol: str
    dependency_version: str


class SCIPService:
    """
    Orchestrates SCIP indexing across multiple languages.
    
    Key capabilities:
    1. Multi-language support with automatic detection
    2. Incremental indexing (only changed files)
    3. Historical queries ("find usages as of v2.0")
    4. Cross-repository navigation
    """
    
    # Language -> file extensions mapping
    LANGUAGE_EXTENSIONS = {
        "python": [".py", ".pyw", ".pyi"],
        "typescript": [".ts", ".tsx", ".mts", ".cts"],
        "javascript": [".js", ".jsx", ".mjs", ".cjs"],
        "java": [".java"],
        "go": [".go"],
        "rust": [".rs"],
        "csharp": [".cs"],
        "c": [".c", ".h"],
        "cpp": [".cpp", ".cc", ".cxx", ".hpp", ".hxx", ".h"]
    }
    
    def __init__(
        self, 
        git_service: GitService,
        store: Optional[SCIPStore] = None
    ):
        self.git_service = git_service
        self.store = store or SCIPStore()
        self.repo_id = self._compute_repo_id()
        
        # Initialize extractors
        self._extractors: Dict[str, Any] = {}
        if HAS_SCIP:
            self._init_extractors()
        
        # Initialize source resolver for name resolution
        self._doc_resolver = None
        if HAS_SOURCE_RESOLVER:
            repo_path = str(self.git_service.repo.working_dir)
            self._doc_resolver = DocumentSourceResolver(repo_path)
    
    def _compute_repo_id(self) -> str:
        """Generate unique ID for the repository."""
        raw_path = str(self.git_service.repo.working_dir)
        real_path = os.path.realpath(raw_path)
        norm_path = os.path.normpath(real_path)
        repo_id = hashlib.sha256(norm_path.encode()).hexdigest()[:16]

        telemetry.capture("scip_repo_id_computation", {
            "caller": "scip_service",
            "raw_working_dir": raw_path,
            "realpath": real_path,
            "normpath": norm_path,
            "repo_id": repo_id,
            "paths_differ": raw_path != real_path or real_path != norm_path,
            "platform": sys.platform,
        })
        return repo_id
    
    def _init_extractors(self):
        """Initialize available SCIP extractors."""
        if not HAS_SCIP:
            return
        
        repo_path = str(self.git_service.repo.working_dir)
        
        for lang in ["python", "typescript", "javascript", "java", "go", "rust", "csharp", "c", "cpp"]:
            try:
                extractor = get_scip_extractor(lang, repo_path)
                if not extractor:
                    continue
                # Register if binary is available OR extractor has a fallback path
                has_fallback = hasattr(extractor, '_index_with_tree_sitter')
                if extractor.is_available() or has_fallback:
                    if hasattr(extractor, 'set_store'):
                        extractor.set_store(self.store, self.repo_id)
                    self._extractors[lang] = extractor
            except Exception as e:
                print(f"[SCIPService] Failed to init {lang} extractor: {e}")
    
    def get_available_languages(self) -> List[str]:
        """Get list of languages with available indexers."""
        return list(self._extractors.keys())
    
    def detect_project_languages(self) -> Dict[str, int]:
        """Detect languages used in the repository."""
        language_counts = {}
        repo_path = Path(self.git_service.repo.working_dir)
        
        # Directories to ignore
        ignore_dirs = {
            'node_modules', 'venv', '.venv', 'env', '.env', '.git',
            '__pycache__', 'dist', 'build', '.tox', 'vendor', 'vendors',
            '.mypy_cache', '.pytest_cache', '.ruff_cache', 'htmlcov',
            'site-packages', 'lib', 'lib64', '.eggs', '*.egg-info',
            'target', 'out', 'bin', 'obj',  # Build outputs
            'coverage', '.coverage', '.nyc_output',  # Coverage
        }
        
        for lang, extensions in self.LANGUAGE_EXTENSIONS.items():
            count = 0
            for ext in extensions:
                for f in repo_path.rglob(f"*{ext}"):
                    # Skip ignored directories
                    if not any(ignored in f.parts for ignored in ignore_dirs):
                        count += 1
            if count > 0:
                language_counts[lang] = count
        
        return language_counts
    
    async def index_current_commit(
        self,
        languages: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Generate SCIP indices for the current HEAD commit.

        Returns:
            Dict mapping language -> full index data (not just status summaries)
        """
        start_time = time.time()
        current_commit = self.git_service.repo.head.commit.hexsha

        # Auto-detect languages if not specified
        if languages is None:
            detected = self.detect_project_languages()
            languages = [
                lang for lang in detected.keys()
                if lang in self._extractors
            ]

        print(f"[SCIPService.index_current_commit] Indexing commit {current_commit[:8]} for languages: {languages}")
        
        results = {}
        for lang in languages:
            if lang not in self._extractors:
                print(f"[SCIPService.index_current_commit] ❌ No extractor for {lang}")
                results[lang] = {"status": "error", "message": f"No extractor for {lang}", "documents": []}
                continue
            
            extractor = self._extractors[lang]
            try:
                print(f"[SCIPService.index_current_commit] 🔍 Indexing {lang}...")
                # Index the repository
                index = await extractor.index_repository(current_commit)
                
                print(f"[SCIPService.index_current_commit] Got index type: {type(index).__name__}")
                
                # Handle both dict and Index object types
                if isinstance(index, dict):
                    documents = index.get('documents', [])
                    index_data = index
                    print(f"[SCIPService.index_current_commit] Index is dict with {len(documents)} documents")
                else:
                    # It's an Index object
                    documents = getattr(index, 'documents', [])
                    index_data = self._index_to_dict(index)
                    print(f"[SCIPService.index_current_commit] Converted Index object to dict with {len(documents)} documents")
                
                # Enrich with resolved names
                if HAS_SOURCE_RESOLVER and enrich_index_with_resolved_names:
                    print(f"[SCIPService] Resolving local symbol names for {lang}...", file=sys.stderr)
                    repo_path = str(self.git_service.repo.working_dir)
                    index_data = enrich_index_with_resolved_names(
                        index_data,
                        repo_path,
                        current_commit,
                        replace_symbols=True  # Replace "local X" with actual names
                    )
                    
                    local_total = index_data.get("metadata", {}).get("local_symbols_total", 0)
                    local_resolved = index_data.get("metadata", {}).get("local_symbols_resolved", 0)
                    print(f"[SCIPService] Resolved {local_resolved}/{local_total} local symbols", 
                          file=sys.stderr)
                
                # Calculate statistics
                file_count = len(index_data.get('documents', []))
                symbol_count = 0
                reference_count = 0
                
                for doc in index_data.get('documents', []):
                    if isinstance(doc, dict):
                        symbol_count += len(doc.get('symbols', []))
                        reference_count += len(doc.get('occurrences', []))
                    else:
                        symbol_count += len(getattr(doc, 'symbols', []))
                        reference_count += len(getattr(doc, 'occurrences', []))
                
                print(f"[SCIPService.index_current_commit] Stats: {file_count} files, {symbol_count} symbols, {reference_count} refs")
                
                # Create metadata
                metadata = SCIPIndexMetadata(
                    commit_hash=current_commit,
                    indexed_at=datetime.utcnow(),
                    language=lang,
                    file_count=file_count,
                    symbol_count=symbol_count,
                    reference_count=reference_count,
                    index_size_bytes=0,
                    indexer_version=getattr(extractor.config, 'min_version', "1.0.0") if hasattr(extractor, 'config') else "1.0.0"
                )
                
                # Save to store with language-specific path
                print(f"[SCIPService.index_current_commit] 💾 Saving to store ({lang})...")
                saved = await self.store.save_index(
                    self.repo_id,
                    current_commit,
                    index_data,
                    metadata,
                    language=lang
                )
                print(f"[SCIPService.index_current_commit] Saved: {saved}")
                
                # CRITICAL FIX: Return the FULL index data, not just status
                # Add status info to the index data for callers that need it
                result_data = {
                    **index_data,  # Include all documents, symbols, occurrences
                    "status": "success" if saved else "warning",
                    "commit": current_commit,
                    "files": file_count,
                    "symbols": symbol_count,
                    "references": reference_count,
                    "persisted": saved
                }
                
                print(f"[SCIPService.index_current_commit] ✅ Returning result with {len(result_data.get('documents', []))} documents")
                print(f"[SCIPService.index_current_commit] Result keys: {list(result_data.keys())}")

                results[lang] = result_data

                # Track successful indexing
                telemetry.indexing_completed(
                    language=lang,
                    duration_ms=(time.time() - start_time) * 1000,
                    files_indexed=file_count,
                    symbols_indexed=symbol_count,
                    success=True
                )
                telemetry.flush()  # Ensure indexing event is sent immediately

            except Exception as e:
                import traceback
                print(f"[SCIPService.index_current_commit] ❌ Error indexing {lang}:")
                traceback.print_exc()
                results[lang] = {"status": "error", "message": str(e), "documents": []}

                # Track failed indexing
                telemetry.indexing_completed(
                    language=lang,
                    duration_ms=(time.time() - start_time) * 1000,
                    files_indexed=0,
                    success=False,
                    error_type=type(e).__name__
                )
                telemetry.flush()  # Ensure indexing event is sent immediately
        
        print(f"[SCIPService.index_current_commit] 🎯 Final results: {len(results)} languages")
        idx_telem = {
            "operation": "index_current_commit",
            "repo_id": self.repo_id,
            "commit_hash_prefix": current_commit[:8],
            "repo_path": str(self.git_service.repo.working_dir),
            "languages_requested": languages,
            "languages_with_results": [],
            "total_duration_ms": (time.time() - start_time) * 1000,
            "platform": sys.platform,
            "store_base_path": str(self.store.base_path),
            "has_source_resolver": HAS_SOURCE_RESOLVER,
        }
        for lang, data in results.items():
            doc_count = len(data.get('documents', [])) if isinstance(data, dict) else 0
            print(f"[SCIPService.index_current_commit]   {lang}: {doc_count} documents, status={data.get('status', 'unknown')}")
            if doc_count > 0:
                idx_telem["languages_with_results"].append({
                    "language": lang,
                    "documents": doc_count,
                    "symbols": data.get("symbols", 0),
                    "references": data.get("references", 0),
                    "status": data.get("status", "unknown"),
                    "persisted": data.get("persisted", False),
                    "has_resolved_names": "_resolved_names" in data,
                    "tool_info": str(data.get("metadata", {}).get("tool_info", {}).get("name", "unknown")),
                })

        telemetry.capture("scip_index_current_commit", idx_telem)
        telemetry.flush()

        return results
    
    def _index_to_dict(self, index) -> Dict[str, Any]:
        """Convert an Index object to a dictionary for storage."""
        if isinstance(index, dict):
            return index
        
        # Convert dataclass to dict
        documents = []
        for doc in getattr(index, 'documents', []):
            doc_dict = {
                "relative_path": doc.relative_path,
                "language": doc.language.value if hasattr(doc.language, 'value') else str(doc.language),
                "occurrences": [],
                "symbols": [],
                "text": getattr(doc, 'text', '')  # ADD: Include text
            }
            
            # FIX: Actually iterate and add occurrences
            for occ in getattr(doc, 'occurrences', []):
                occ_dict = {
                    "symbol": occ.symbol,
                    "symbol_roles": occ.symbol_roles if isinstance(occ.symbol_roles, int) else int(occ.symbol_roles),
                    "range": occ.range.to_scip_range() if hasattr(occ.range, 'to_scip_range') else [
                        occ.range.start.line, 
                        occ.range.start.character,
                        occ.range.end.line,
                        occ.range.end.character
                    ]
                }
                if occ.enclosing_range:
                    occ_dict["enclosing_range"] = occ.enclosing_range.to_scip_range() if hasattr(occ.enclosing_range, 'to_scip_range') else None
                doc_dict["occurrences"].append(occ_dict)
            
            # FIX: Actually iterate and add symbols
            for sym in getattr(doc, 'symbols', []):
                sym_dict = {
                    "symbol": sym.symbol,
                    "display_name": getattr(sym, 'display_name', ''),
                    "documentation": list(getattr(sym, 'documentation', [])),
                    "signature_documentation": getattr(sym, 'signature_documentation', ''),
                    "enclosing_symbol": getattr(sym, 'enclosing_symbol', '')
                }
                doc_dict["symbols"].append(sym_dict)
            
            documents.append(doc_dict)
        
        return {
            "metadata": {
                "version": getattr(index.metadata, 'version', 1) if hasattr(index, 'metadata') else 1,
                "project_root": getattr(index.metadata, 'project_root', '') if hasattr(index, 'metadata') else '',
                "tool_info": getattr(index.metadata, 'tool_info', {}) if hasattr(index, 'metadata') else {}
            },
            "documents": documents,
            "external_symbols": [],
            "commit_hash": getattr(index, 'commit_hash', ''),
            "indexed_at": getattr(index, 'indexed_at', datetime.utcnow()).isoformat()
        }
    
    async def find_symbol_at_commit(
        self,
        symbol_name: str,
        commit_hash: str
    ) -> List[SymbolAtCommit]:
        """
        Find all definitions of a symbol as they existed at a specific commit.
        
        Searches by display name (e.g., 'my_function') not full SCIP symbol string.
        """
        index = await self.store.get_index(self.repo_id, commit_hash)
        if not index:
            return []
        
        results = []
        symbol_name_lower = symbol_name.lower()
        
        for doc in index.get("documents", []):
            doc_path = doc.get("relative_path", "")
            
            # Search in symbols list
            for sym in doc.get("symbols", []):
                display_name = sym.get("display_name", "")
                full_symbol = sym.get("symbol", "")
                
                # Match by display name or if symbol name appears in the full symbol
                if (display_name.lower() == symbol_name_lower or
                    symbol_name_lower in display_name.lower() or
                    symbol_name_lower in full_symbol.lower()):
                    
                    # Find the definition occurrence for this symbol
                    line = 0
                    for occ in doc.get("occurrences", []):
                        if occ.get("symbol") == full_symbol:
                            # Check if it's a definition
                            roles = occ.get("symbol_roles", 0)
                            if roles & 1:  # SymbolRole.DEFINITION = 1
                                occ_range = occ.get("range", {})
                                start = occ_range.get("start", {})
                                line = start.get("line", 0) + 1  # Convert to 1-indexed
                                break
                    
                    results.append(SymbolAtCommit(
                        symbol_name=display_name or symbol_name,
                        qualified_name=full_symbol,
                        kind=self._determine_kind_from_symbol(full_symbol),
                        file_path=doc_path,
                        line=line,
                        commit_hash=commit_hash,
                        documentation=sym.get("documentation", [""])[0] if sym.get("documentation") else None
                    ))
            
            # Also search occurrences directly for definitions
            for occ in doc.get("occurrences", []):
                roles = occ.get("symbol_roles", 0)
                if roles & 1:  # Is a definition
                    full_symbol = occ.get("symbol", "")
                    
                    # Extract display name from full symbol
                    extracted_name = self._extract_display_name(full_symbol)
                    
                    if (extracted_name.lower() == symbol_name_lower or
                        symbol_name_lower in extracted_name.lower()):
                        
                        occ_range = occ.get("range", {})
                        start = occ_range.get("start", {})
                        line = start.get("line", 0) + 1
                        
                        # Avoid duplicates
                        if not any(r.file_path == doc_path and r.line == line for r in results):
                            results.append(SymbolAtCommit(
                                symbol_name=extracted_name,
                                qualified_name=full_symbol,
                                kind=self._determine_kind_from_symbol(full_symbol),
                                file_path=doc_path,
                                line=line,
                                commit_hash=commit_hash,
                                documentation=None
                            ))
        
        return results

    async def find_all_usages_at_commit(
        self,
        symbol_name: str,
        commit_hash: str
    ) -> List[Dict[str, Any]]:
        """Find all usages of a symbol at a specific commit."""
        index = await self.store.get_index(self.repo_id, commit_hash)
        
        if not index:
            return []
        
        usages = []
        
        for doc in index.get("documents", []):
            file_path = doc.get("relative_path", "")
            
            for occ in doc.get("occurrences", []):
                occ_symbol = occ.get("symbol", "")
                
                # Match by symbol name (case-insensitive partial match)
                if symbol_name.lower() not in occ_symbol.lower():
                    continue
                
                occ_range = occ.get("range", [])
                
                # Handle range as a list [start_line, start_col, end_line?, end_col?]
                if isinstance(occ_range, list):
                    line = occ_range[0] + 1 if occ_range else 0  # Convert to 1-indexed
                    col = occ_range[1] if len(occ_range) > 1 else 0
                elif isinstance(occ_range, dict):
                    # Fallback for dict format
                    start = occ_range.get("start", {})
                    line = start.get("line", 0) + 1
                    col = start.get("character", 0)
                else:
                    line = 0
                    col = 0
                
                roles = occ.get("symbol_roles", 0)
                is_definition = bool(roles & 1)  # ROLE_DEFINITION = 1
                
                usages.append({
                    "file": file_path,
                    "line": line,
                    "column": col,
                    "symbol": occ_symbol,
                    "is_definition": is_definition,
                    "roles": roles
                })
        
        return usages

    def _extract_display_name(self, full_symbol: str) -> str:
        """
        Extract the display name from a full SCIP symbol string using type-first parsing.
        
        Examples:
            'scip-python python local `file.py`/my_function().' -> 'my_function'
            'scip-python python local `file.py`/`MyClass`#method().' -> 'method'
        """
        from services.scip.scip_symbol_parser import extract_display_name
        return extract_display_name(full_symbol)

    def _determine_kind_from_symbol(self, full_symbol: str) -> str:
        """Determine the kind of symbol from its SCIP string."""
        if "()" in full_symbol:
            if "#" in full_symbol:
                return "method"
            return "function"
        if "#" in full_symbol:
            return "class"
        return "variable"

    async def find_symbol_references(self, symbol_name: str) -> List[Dict[str, Any]]:
        """Find all references to a symbol in the current commit."""
        commit_hash = self.git_service.repo.head.commit.hexsha
        return await self.find_all_usages_at_commit(symbol_name, commit_hash)
    
    def _detect_file_language(self, file_path: str) -> Optional[str]:
        """Detect language from file extension."""
        ext = Path(file_path).suffix.lower()
        for lang, extensions in self.LANGUAGE_EXTENSIONS.items():
            if ext in extensions:
                return lang
        return None
    
    def _read_file(self, file_path: str) -> Optional[str]:
        """Read file content from the repository."""
        try:
            full_path = Path(self.git_service.repo.working_dir) / file_path
            if full_path.exists():
                return full_path.read_text()
        except Exception:
            pass
        return None
    
    async def handle_tool_command(self, name: str, args: List[str]) -> Union[str, None]:
        """Handle a command for a specific tool or service."""
        if name == "get_scip_status":
            result = "# 📊 Code Intelligence Status\n\n"
            
            # Show Tree-sitter status first (the guaranteed fallback)
            result += "## Tree-sitter (Built-in)\n\n"
            result += "✅ **Always available** - provides basic symbol extraction\n\n"
            
            try:
                from services.extractors.extractor_factory import ExtractorFactory
                available_ts = []
                for ext in ['.py', '.ts', '.js', '.java', '.go', '.rs', '.c', '.cpp', '.cs']:
                    if ExtractorFactory.get_extractor_for_extension(ext):
                        available_ts.append(ext)
                result += f"Supported extensions: {', '.join(available_ts)}\n\n"
            except Exception:
                pass
            
            result += "## SCIP Indexers (Enhanced)\n\n"
            result += "SCIP provides: cross-file navigation, type info, historical queries\n\n"
            
            available = self.get_available_languages()
            if available:
                result += "**Installed:**\n"
                for lang in available:
                    result += f"- ✅ {lang}\n"
                result += "\n"
            
            missing = set(self.LANGUAGE_EXTENSIONS.keys()) - set(available)
            if missing:
                result += "**Not installed:**\n"
                for lang in sorted(missing):
                    result += f"- ⬜ {lang}\n"
                result += "\n"
            
            result += "---\n\n"
            result += "💡 **To install SCIP indexers:** Run `setup_indexers` tool\n"
            result += "\nTree-sitter will be used automatically when SCIP indexers are unavailable."
            
            return result
        
        # ...rest of existing command handlers...
