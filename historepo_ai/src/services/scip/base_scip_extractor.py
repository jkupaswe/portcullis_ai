"""
Base SCIP extractor interface.

Provides a unified interface for SCIP-based code indexing,
with fallback to Tree-sitter for languages without SCIP indexers.
"""
import os
import sys
import io
import json
import asyncio
import subprocess
import tarfile
import tempfile
import hashlib
import shutil
import time as _time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field
from datetime import datetime

from telemetry import telemetry

# Use absolute imports instead of relative
from models.scip_schemas import (
    Index, Document, Occurrence, SymbolInformation, 
    Range, Position, Language, SymbolRole, SyntaxKind,
    Relationship, Metadata, SCIPSymbol
)
from services.extractors.base_extractor import BaseExtractor, SymbolInfo, SymbolType


@dataclass
class SCIPIndexerConfig:
    """Configuration for a SCIP indexer."""
    language: Language
    indexer_command: str               # e.g., "scip-python", "scip-typescript"
    indexer_args: List[str] = field(default_factory=list)
    requires_build: bool = False       # Does it need compilation first?
    build_command: Optional[str] = None
    supported_extensions: List[str] = field(default_factory=list)
    min_version: str = "0.1.0"


class SCIPExtractorError(Exception):
    """Error during SCIP extraction."""
    pass


class SCIPExtractor(ABC):
    """
    Abstract base class for SCIP-based extractors.
    """
    
    def __init__(self, repo_path: str = ".", store: Optional[Any] = None):
        self.repo_path = os.path.abspath(repo_path)
        self.config = self._get_config()
        self._index_cache: Dict[str, Index] = {}  # commit_hash -> Index
        self._indexer_available: Optional[bool] = None
        # NEW: Reference to persistent store for finding parent indices
        self._store: Optional[Any] = store
        self._repo_id: Optional[str] = None
    
    def set_store(self, store: Any, repo_id: str):
        """
        Set the persistent store for loading cached indices.
        
        This enables incremental indexing across sessions by checking
        the persistent store for parent indices.
        
        Args:
            store: SCIPStore instance
            repo_id: Repository ID for store lookups
        """
        self._store = store
        self._repo_id = repo_id
        print(f"[SCIP] Store configured for repo_id: {repo_id}", file=sys.stderr)
    
    @abstractmethod
    def _get_config(self) -> SCIPIndexerConfig:
        """Return the configuration for this extractor."""
        pass
    
    @abstractmethod
    def get_language(self) -> Language:
        """Return the language this extractor handles."""
        pass
    
    @abstractmethod
    def _get_install_instructions(self) -> str:
        """Return instructions for installing the SCIP indexer."""
        pass
    
    def is_available(self) -> bool:
        """Check if the SCIP indexer is available."""
        if self._indexer_available is not None:
            return self._indexer_available
        
        try:
            result = subprocess.run(
                [self.config.indexer_command, "--version"],
                capture_output=True,
                timeout=10
            )
            self._indexer_available = result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            self._indexer_available = False
        
        return self._indexer_available
    
    async def index_repository(
        self, 
        commit_hash: Optional[str] = None,
        incremental: bool = True
    ) -> Index:
        """Index the repository at a specific commit."""
        # Get current commit if not specified
        if commit_hash is None:
            commit_hash = self._get_head_commit()
        
        # Check cache first
        if commit_hash in self._index_cache:
            print(f"[SCIP] Cache hit for commit {commit_hash[:8]}", file=sys.stderr)
            return self._index_cache[commit_hash]
        
        # Find parent index for incremental indexing
        parent_index = None
        if incremental:
            parent_index = self._find_parent_index(commit_hash)
            if parent_index:
                print(f"[SCIP] Found parent index: {parent_index.commit_hash[:8]}", file=sys.stderr)
            else:
                print(f"[SCIP] No parent index found, doing full index", file=sys.stderr)
        
        # Run the indexer
        print(f"[SCIP] Starting indexer for commit {commit_hash[:8]}...", file=sys.stderr)
        index = await self._run_indexer(commit_hash, parent_index)
        
        print(f"[SCIP] ✓ Indexing complete for commit {commit_hash[:8]}", file=sys.stderr)
        print(f"[SCIP]   - Documents: {len(index.documents)}", file=sys.stderr)
        
        # Cache in memory (for this worker)
        self._index_cache[commit_hash] = index
        print(f"[SCIP] Cached index in memory for commit {commit_hash[:8]}", file=sys.stderr)
        
        # CRITICAL: Persist to disk IMMEDIATELY (synchronous)
        # This enables other parallel workers to find this index
        self._persist_index_to_disk(commit_hash, index)
        
        return index
    
    def _get_head_commit(self) -> str:
        """Get the current HEAD commit hash."""
        try:
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                cwd=self.repo_path,
                timeout=10
            )
            if result.returncode == 0:
                return result.stdout.strip()
        except Exception:
            pass
        return "unknown"
    
    
    def _persist_index_to_disk(self, commit_hash: str, index: Index):
        """
        Persist index to disk synchronously.

        This MUST be synchronous so other workers can immediately find it.
        The ~50-100ms overhead is negligible compared to 60-90s indexing time.
        """
        persist_telem = {
            "operation": "persist_index_to_disk",
            "commit_hash_prefix": commit_hash[:8] if commit_hash else "",
            "repo_id": self._repo_id or "",
            "language": "",
            "store_configured": self._store is not None,
            "index_path": "",
            "documents_count": len(index.documents) if index else 0,
            "symbols_count": sum(len(d.symbols) for d in index.documents) if index else 0,
            "file_size_bytes": 0,
            "duration_ms": 0.0,
            "atomic_write": True,
            "success": False,
            "error": None,
            "error_type": None,
            "platform": sys.platform,
        }

        if self._store is None or self._repo_id is None:
            persist_telem["error"] = "store_not_configured"
            telemetry.capture("scip_persist_index", persist_telem)
            print(f"[SCIP] ⚠ Cannot persist - store not configured", file=sys.stderr)
            return

        try:
            import gzip
            import json
            from pathlib import Path

            # Convert Index to dict
            index_dict = self._index_to_dict(index)

            language = None
            if hasattr(self.config, "language") and self.config.language:
                language = getattr(self.config.language, "value", str(self.config.language))
                if isinstance(language, str):
                    language = language.lower()
            persist_telem["language"] = language or ""

            # Get the store's index path (language-specific when available)
            if language:
                index_path = (
                    Path(self._store.base_path)
                    / self._repo_id
                    / "commits"
                    / f"{commit_hash[:8]}.{language}.scip.gz"
                )
            else:
                index_path = Path(self._store.base_path) / self._repo_id / "commits" / f"{commit_hash[:8]}.scip.gz"
            persist_telem["index_path"] = str(index_path)
            persist_telem["store_base_path"] = str(self._store.base_path)
            index_path.parent.mkdir(parents=True, exist_ok=True)

            # Write synchronously with atomic replace
            start = _time.time()
            temp_path = index_path.with_suffix('.tmp')
            with gzip.open(temp_path, 'wt', encoding='utf-8') as f:
                json.dump(index_dict, f)
            os.replace(temp_path, index_path)

            duration_ms = (_time.time() - start) * 1000
            file_size = index_path.stat().st_size
            file_size_mb = file_size / (1024 * 1024)

            persist_telem["duration_ms"] = duration_ms
            persist_telem["file_size_bytes"] = file_size
            persist_telem["success"] = True
            telemetry.capture("scip_persist_index", persist_telem)

            print(f"[SCIP] ✓ Persisted to disk: {index_path}", file=sys.stderr)
            print(f"[SCIP]   - Size: {file_size_mb:.1f} MB, Time: {duration_ms:.0f}ms", file=sys.stderr)

        except Exception as e:
            persist_telem["error"] = str(e)[:200]
            persist_telem["error_type"] = type(e).__name__
            persist_telem["duration_ms"] = (_time.time() - start) * 1000 if 'start' in dir() else 0
            telemetry.capture("scip_persist_index", persist_telem)
            print(f"[SCIP] ⚠ Failed to persist index: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc()
            # Best-effort cleanup of temp file to avoid .tmp accumulation
            try:
                if 'temp_path' in dir() and temp_path.exists():
                    temp_path.unlink()
            except Exception:
                pass
    
    def _index_to_dict(self, index: Index) -> Dict[str, Any]:
        """Convert Index object to dictionary for storage."""
        documents = []
        for doc in index.documents:
            doc_dict = {
                "relative_path": doc.relative_path,
                "language": doc.language.value if hasattr(doc.language, 'value') else str(doc.language),
                "occurrences": [],
                "symbols": [],
                "text": getattr(doc, 'text', '')
            }
            
            for occ in doc.occurrences:
                occ_dict = {
                    "symbol": occ.symbol,
                    "symbol_roles": int(occ.symbol_roles) if hasattr(occ.symbol_roles, '__int__') else occ.symbol_roles,
                    "range": occ.range.to_scip_range() if hasattr(occ.range, 'to_scip_range') else [
                        occ.range.start.line,
                        occ.range.start.character,
                        occ.range.end.line if hasattr(occ.range, 'end') else occ.range.start.line,
                        occ.range.end.character if hasattr(occ.range, 'end') else occ.range.start.character
                    ]
                }
                doc_dict["occurrences"].append(occ_dict)
            
            for sym in doc.symbols:
                sym_dict = {
                    "symbol": sym.symbol,
                    "display_name": getattr(sym, 'display_name', ''),
                    "documentation": list(getattr(sym, 'documentation', [])),
                }
                doc_dict["symbols"].append(sym_dict)
            
            documents.append(doc_dict)
        
        return {
            "metadata": {
                "version": getattr(index.metadata, 'version', 1) if hasattr(index, 'metadata') else 1,
                "project_root": getattr(index.metadata, 'project_root', '') if hasattr(index, 'metadata') else '',
                "tool_info": getattr(index.metadata, 'tool_info', {}) if hasattr(index, 'metadata') else {},
                "commit_hash": index.commit_hash,
                "indexed_at": index.indexed_at.isoformat() if index.indexed_at else None,
            },
            "documents": documents,
            "external_symbols": [],
        }
    
    async def _run_indexer(
        self,
        commit_hash: str,
        parent_index: Optional[Index] = None
    ) -> Index:
        """Run the SCIP indexer and parse output."""
        print(f"[SCIP] _run_indexer starting for commit {commit_hash[:8]}", file=sys.stderr)
        
        # IMPORTANT: scip-python does NOT support --files flag
        # For incremental indexing, we must do a full index and merge
        # Only some indexers (like scip-typescript) support file-level indexing
        
        # If we have a parent index, do INCREMENTAL indexing
        changed_files = None
        if parent_index and parent_index.commit_hash:
            changed_files = self._get_changed_files(parent_index.commit_hash, commit_hash)
            if changed_files:
                print(f"[SCIP] INCREMENTAL mode: {len(changed_files)} files changed since {parent_index.commit_hash[:8]}", file=sys.stderr)
                for f in changed_files[:5]:  # Show first 5
                    print(f"[SCIP]   - {f}", file=sys.stderr)
                if len(changed_files) > 5:
                    print(f"[SCIP]   ... and {len(changed_files) - 5} more", file=sys.stderr)
            else:
                print(f"[SCIP] No files changed, copying parent index", file=sys.stderr)
                # No changes - return parent index with updated metadata
                return Index(
                    metadata=parent_index.metadata,
                    documents=parent_index.documents,
                    external_symbols=parent_index.external_symbols,
                    commit_hash=commit_hash,
                    indexed_at=datetime.utcnow(),
                    parent_index_hash=parent_index.commit_hash
                )
        
        # Create temporary directory for output
        with tempfile.TemporaryDirectory() as tmpdir:
            output_file = os.path.join(tmpdir, "index.scip")
            
            print(f"[SCIP] Temporary output file: {output_file}", file=sys.stderr)
            
            # For Python projects: auto-inject pyproject.toml if missing
            pyproject_cleanup = None
            if self.config.language == Language.PYTHON:
                pyproject_cleanup = self._ensure_pyproject_toml()
            
            try:
                # Build command - DO NOT use --files, scip-python doesn't support it
                cmd = [self.config.indexer_command] + self.config.indexer_args + [
                    "--output", output_file
                ]
                
                # NOTE: We do NOT add --files here because scip-python doesn't support it
                # Instead, we do a full index and rely on merging with parent_index
                # in _convert_protobuf_index() to achieve incremental behavior
                
                print(f"[SCIP] Running FULL indexer (scip-python doesn't support --files)", file=sys.stderr)
                print(f"[SCIP] Running indexer command:", file=sys.stderr)
                print(f"[SCIP]   {' '.join(cmd)}", file=sys.stderr)
                print(f"[SCIP]   Working directory: {self.repo_path}", file=sys.stderr)
                
                # Run indexer
                process = await asyncio.create_subprocess_exec(
                    *cmd,
                    cwd=self.repo_path,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                        
                print(f"[SCIP] Waiting for indexer to complete...", file=sys.stderr)
                stdout, stderr = await process.communicate()
                
                print(f"[SCIP] Indexer finished with return code: {process.returncode}", file=sys.stderr)
                
                if stdout:
                    stdout_text = stdout.decode().strip()
                    if stdout_text:
                        print(f"[SCIP] Indexer stdout:", file=sys.stderr)
                        for line in stdout_text.split('\n')[:10]:
                            print(f"[SCIP]   {line}", file=sys.stderr)
                
                if stderr:
                    stderr_text = stderr.decode().strip()
                    if stderr_text:
                        print(f"[SCIP] Indexer stderr:", file=sys.stderr)
                        for line in stderr_text.split('\n')[:10]:
                            print(f"[SCIP]   {line}", file=sys.stderr)
                
                if process.returncode != 0:
                    print(f"[SCIP] ✗ Indexer failed!", file=sys.stderr)
                    raise SCIPExtractorError(
                        f"Indexer failed: {stderr.decode()}"
                    )
                
                print(f"[SCIP] ✓ Indexer completed successfully", file=sys.stderr)
                
                # Check output file exists
                if not os.path.exists(output_file):
                    print(f"[SCIP] ✗ Output file not created: {output_file}", file=sys.stderr)
                    raise SCIPExtractorError(f"Indexer did not create output file")
                
                print(f"[SCIP] ✓ Output file exists: {output_file}", file=sys.stderr)
                print(f"[SCIP]   File size: {os.path.getsize(output_file)} bytes", file=sys.stderr)
                
                # Parse output
                print(f"[SCIP] Parsing indexer output...", file=sys.stderr)
                index = self._parse_scip_output(output_file, commit_hash, parent_index)
                print(f"[SCIP] ✓ Parsing complete", file=sys.stderr)
                
                return index
            
            finally:
                # Cleanup temporary pyproject.toml if we created one
                if pyproject_cleanup:
                    pyproject_cleanup()
    
    def _ensure_pyproject_toml(self) -> Optional[callable]:
        """
        Ensure pyproject.toml exists with pyright config.
        Returns a cleanup function if we created/modified a file.
        """
        pyproject_path = os.path.join(self.repo_path, "pyproject.toml")
        pyrightconfig_path = os.path.join(self.repo_path, "pyrightconfig.json")
        
        cleanup_files = []
        
        # Check if pyproject.toml exists and has pyright config
        if os.path.exists(pyproject_path):
            try:
                with open(pyproject_path, 'r') as f:
                    content = f.read()
                    if '[tool.pyright]' in content:
                        print(f"[SCIP] ✓ Found pyproject.toml with pyright config", file=sys.stderr)
                        return None
                    
                    # Backup and append pyright config
                    print(f"[SCIP] Adding [tool.pyright] to existing pyproject.toml", file=sys.stderr)
                    backup_path = pyproject_path + ".scip-backup"
                    shutil.copy(pyproject_path, backup_path)
                    cleanup_files.append(('restore', pyproject_path, backup_path))
                    
                    with open(pyproject_path, 'a') as f:
                        f.write(self._get_pyright_config())
                        
            except Exception as e:
                print(f"[SCIP] Warning: Could not read pyproject.toml: {e}", file=sys.stderr)
        else:
            # Create minimal pyproject.toml
            print(f"[SCIP] Creating temporary pyproject.toml", file=sys.stderr)
            with open(pyproject_path, 'w') as f:
                f.write(self._get_pyright_config())
            cleanup_files.append(('delete', pyproject_path, None))
        
        # Also create pyrightconfig.json for better resolution
        if not os.path.exists(pyrightconfig_path):
            print(f"[SCIP] Creating temporary pyrightconfig.json", file=sys.stderr)
            pyright_json = self._get_pyrightconfig_json()
            with open(pyrightconfig_path, 'w') as f:
                f.write(pyright_json)
            cleanup_files.append(('delete', pyrightconfig_path, None))
    
        def cleanup():
            for action, path, backup in cleanup_files:
                try:
                    if action == 'delete' and os.path.exists(path):
                        os.remove(path)
                        print(f"[SCIP] ✓ Removed temporary {os.path.basename(path)}", file=sys.stderr)
                    elif action == 'restore' and backup and os.path.exists(backup):
                        shutil.move(backup, path)
                        print(f"[SCIP] ✓ Restored original {os.path.basename(path)}", file=sys.stderr)
                except Exception as e:
                    print(f"[SCIP] Warning: Cleanup failed for {path}: {e}", file=sys.stderr)
        
        return cleanup

    def _get_pyright_config(self) -> str:
        """Get pyright config to append to existing pyproject.toml."""
        python_version = self._detect_python_version()
        venv_path = self._detect_venv()
        
        # Detect source roots (common patterns)
        src_roots = self._detect_source_roots()
        
        config = f"""

    # Auto-generated by historepo-ai for scip-python compatibility
    [tool.pyright]
    pythonVersion = "{python_version}"
    typeCheckingMode = "basic"
    reportMissingImports = false
    reportMissingTypeStubs = false
    reportMissingModuleSource = false
    """
        
        if src_roots:
            # Format as TOML array
            roots_str = ", ".join(f'"{r}"' for r in src_roots)
            config += f'extraPaths = [{roots_str}]\n'
        
        if venv_path:
            venv_dir = os.path.basename(venv_path)
            config += f'venvPath = "."\nvenv = "{venv_dir}"\n'
            
            # Also set pythonPath for better resolution
            python_bin = os.path.join(venv_path, "bin", "python")
            if os.path.exists(python_bin):
                config += f'pythonPath = "{python_bin}"\n'
        
        return config

    def _get_pyrightconfig_json(self) -> str:
        """Create pyrightconfig.json for maximum import resolution."""
        import json
        
        python_version = self._detect_python_version()
        venv_path = self._detect_venv()
        src_roots = self._detect_source_roots()
        
        config = {
            "pythonVersion": python_version,
            "typeCheckingMode": "basic",
            "reportMissingImports": False,
            "reportMissingTypeStubs": False,
            "reportMissingModuleSource": False,
            "useLibraryCodeForTypes": True,
            # Note: autoSearchPaths defaults to true and is omitted to avoid
            # "unrecognized setting" warnings in Cursor IDE's Python support
        }
        
        if src_roots:
            config["extraPaths"] = src_roots
            config["include"] = src_roots
        
        # Exclude common non-code directories
        config["exclude"] = [
            "**/node_modules",
            "**/__pycache__",
            "**/.*",
            "**/build",
            "**/dist",
            "**/venv",
            "**/.venv",
        ]
        
        if venv_path:
            config["venvPath"] = "."
            config["venv"] = os.path.basename(venv_path)
        
        return json.dumps(config, indent=2)

    def _detect_source_roots(self) -> List[str]:
        """Detect common source root directories."""
        candidates = ['src', 'lib', 'app', 'source', '.']
        roots = []
        
        for candidate in candidates:
            path = os.path.join(self.repo_path, candidate)
            if os.path.isdir(path):
                # Check if it contains Python files
                has_python = False
                for item in os.listdir(path):
                    if item.endswith('.py') or os.path.isdir(os.path.join(path, item, '__init__.py')):
                        has_python = True
                        break
                if has_python:
                    roots.append(candidate)
        
        # Also add any directory with __init__.py at repo root
        for item in os.listdir(self.repo_path):
            item_path = os.path.join(self.repo_path, item)
            if os.path.isdir(item_path) and os.path.exists(os.path.join(item_path, '__init__.py')):
                if item not in roots and not item.startswith('.'):
                    roots.append(item)
        
        return roots if roots else ['.']

    def _detect_python_version(self) -> str:
        """Detect Python version in the repository."""
        try:
            # Try to find Python executable
            result = subprocess.run(
                ["python3", "--version"],
                cwd=self.repo_path,
                capture_output=True,
                text=True,
                timeout=5
            )
            version = result.stdout.strip().split()[-1]
            major_minor = '.'.join(version.split('.')[:2])
            return major_minor
        except (subprocess.TimeoutExpired, FileNotFoundError, subprocess.SubprocessError, IndexError, AttributeError, ValueError) as e:
            print(f"[SCIP] Could not detect Python version: {e}, using default 3.10", file=sys.stderr)
            return "3.10"  # Safe default

    def _detect_venv(self) -> Optional[str]:
        """Detect virtual environment in the repository."""
        venv_candidates = ['.venv', 'venv', 'env', '.env']
        for venv in venv_candidates:
            venv_path = os.path.join(self.repo_path, venv)
            if os.path.isdir(venv_path):
                print(f"[SCIP] ✓ Detected venv: {venv}", file=sys.stderr)
                return venv_path
        return None
    
    def _find_parent_index(self, commit_hash: str) -> Optional[Index]:
        """
        Find the closest ancestor commit with a cached index.
        
        Checks both:
        1. In-memory cache (fast, current session)
        2. Persistent store (slower, cross-session)
        """
        print(f"[SCIP] _find_parent_index for commit {commit_hash[:8]}", file=sys.stderr)
        
        # Debug: Log store configuration
        print(f"[SCIP] Store configured: {self._store is not None}", file=sys.stderr)
        print(f"[SCIP] Repo ID: {self._repo_id}", file=sys.stderr)
        
        try:
            result = subprocess.run(
                ["git", "log", "--format=%H", "-n", "10", f"{commit_hash}~1"],
                capture_output=True,
                cwd=self.repo_path,
                timeout=10
            )
            
            if result.returncode != 0:
                print(f"[SCIP] ✗ Git log failed: {result.stderr.decode()}", file=sys.stderr)
                return None
            
            parent_commits = result.stdout.decode().strip().split("\n")
            print(f"[SCIP] Found {len(parent_commits)} parent commits", file=sys.stderr)
            
            for i, parent in enumerate(parent_commits):
                if not parent:
                    continue
                
                print(f"[SCIP] Checking parent {i}: {parent[:8]}", file=sys.stderr)
                    
                # Check in-memory cache first (fast)
                if parent in self._index_cache:
                    print(f"[SCIP] ✓ Found cached parent (in-memory) at position {i}: {parent[:8]}", file=sys.stderr)
                    return self._index_cache[parent]
                
                # Check persistent store (slower, but cross-session)
                if self._store and self._repo_id:
                    try:
                        # Check if the index file exists synchronously
                        index_path = self._store._get_index_path(self._repo_id, parent)
                        print(f"[SCIP] Checking store path: {index_path}", file=sys.stderr)
                        
                        if index_path.exists():
                            print(f"[SCIP] ✓ Found cached parent (persistent store) at position {i}: {parent[:8]}", file=sys.stderr)
                            # Load it synchronously
                            import gzip
                            import json
                            with gzip.open(index_path, 'rt', encoding='utf-8') as f:
                                stored_data = json.load(f)
                            # Convert to Index and cache
                            parent_index = self._dict_to_index(stored_data, parent)
                            self._index_cache[parent] = parent_index
                            return parent_index
                        else:
                            print(f"[SCIP] Store path does not exist for {parent[:8]}", file=sys.stderr)
                            
                    except Exception as e:
                        print(f"[SCIP] Warning: Error checking store for {parent[:8]}: {e}", file=sys.stderr)
                        import traceback
                        traceback.print_exc()
                else:
                    print(f"[SCIP] No store configured, skipping persistent check", file=sys.stderr)
            
            print(f"[SCIP] ✗ No cached parents found among {len(parent_commits)} ancestors", file=sys.stderr)
            return None
            
        except Exception as e:
            print(f"[SCIP] ✗ Error finding parent index: {e}", file=sys.stderr)
            return None
    
    def _dict_to_index(self, data: Dict[str, Any], commit_hash: str) -> Index:
        """
        Convert a stored dict back to an Index object.
        
        This is the reverse of _index_to_dict in SCIPService.
        """
        from models.scip_schemas import (
            Index, Metadata, Document, Occurrence, SymbolInformation,
            Range, Position, Language, SymbolRole
        )
        
        # Parse metadata
        meta_data = data.get("metadata", {})
        metadata = Metadata(
            version=meta_data.get("version", 1),
            tool_info=meta_data.get("tool_info", {}),
            project_root=meta_data.get("project_root", self.repo_path)
        )
        
        # Parse documents
        documents = []
        for doc_data in data.get("documents", []):
            # Parse occurrences
            occurrences = []
            for occ_data in doc_data.get("occurrences", []):
                occ_range = occ_data.get("range", [0, 0, 0, 0])
                if isinstance(occ_range, list):
                    range_obj = Range.from_scip_range(occ_range)
                else:
                    range_obj = Range(
                        start=Position(line=0, character=0),
                        end=Position(line=0, character=0)
                    )
                
                occurrences.append(Occurrence(
                    range=range_obj,
                    symbol=occ_data.get("symbol", ""),
                    symbol_roles=occ_data.get("symbol_roles", 0)
                ))
            
            # Parse symbols
            symbols = []
            for sym_data in doc_data.get("symbols", []):
                symbols.append(SymbolInformation(
                    symbol=sym_data.get("symbol", ""),
                    documentation=sym_data.get("documentation", []),
                    display_name=sym_data.get("display_name", "")
                ))
            
            # Determine language
            lang_str = doc_data.get("language", "python")
            try:
                lang = Language(lang_str) if isinstance(lang_str, str) else lang_str
            except ValueError:
                lang = Language.PYTHON
            
            documents.append(Document(
                relative_path=doc_data.get("relative_path", ""),
                language=lang,
                occurrences=occurrences,
                symbols=symbols
            ))
        
        return Index(
            metadata=metadata,
            documents=documents,
            external_symbols=[],
            commit_hash=commit_hash,
            indexed_at=datetime.utcnow()
        )
    
    async def index_file(
        self,
        file_path: str,
        content: Optional[str] = None,
        commit_hash: Optional[str] = None
    ) -> Document:
        """
        Index a single file.
        
        Args:
            file_path: Path relative to repo root
            content: File content (if None, read from disk/git)
            commit_hash: Git commit for historical content
            
        Returns:
            SCIP Document with symbols and occurrences
        """
        # Get full index (will use cache if available)
        try:
            index = await self.index_repository(commit_hash)
            
            # Find the document
            doc = index.get_document(file_path)
            if doc:
                return doc
        except SCIPExtractorError:
            pass
        
        # If not in index, create a minimal document
        if content is None:
            content = self._read_file_at_commit(file_path, commit_hash)
        
        return await self._index_single_file(file_path, content)
    
    def _parse_scip_output(
        self,
        output_file: str,
        commit_hash: str,
        parent_index: Optional[Index]
    ) -> Index:
        """Parse SCIP protobuf output into Index."""
        print(f"[SCIP] Parsing SCIP output from {output_file}", file=sys.stderr)
        print(f"[SCIP] File exists: {os.path.exists(output_file)}", file=sys.stderr)
        
        if os.path.exists(output_file):
            file_size = os.path.getsize(output_file)
            print(f"[SCIP] File size: {file_size} bytes", file=sys.stderr)
        
        try:
            print(f"[SCIP] Attempting protobuf parsing...", file=sys.stderr)
            
            # Try multiple import paths for scip_pb2
            scip_pb2 = None
            import_error = None
            
            # Try 1: Direct import (if src is in PYTHONPATH)
            try:
                import scip_pb2 as scip_pb2_module
                scip_pb2 = scip_pb2_module
                print(f"[SCIP] ✓ Imported scip_pb2 directly", file=sys.stderr)
            except ImportError as e:
                import_error = e
                print(f"[SCIP] Direct import failed: {e}", file=sys.stderr)
            
            # Try 2: Add src directory to path
            if scip_pb2 is None:
                try:
                    src_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
                    print(f"[SCIP] Adding {src_dir} to sys.path", file=sys.stderr)
                    if src_dir not in sys.path:
                        sys.path.insert(0, src_dir)
                    import scip_pb2 as scip_pb2_module
                    scip_pb2 = scip_pb2_module
                    print(f"[SCIP] ✓ Imported scip_pb2 after adding to path", file=sys.stderr)
                except ImportError as e:
                    import_error = e
                    print(f"[SCIP] Path-based import failed: {e}", file=sys.stderr)
            
            if scip_pb2 is None:
                raise ImportError(f"Could not import scip_pb2: {import_error}")
            
            print(f"[SCIP] ✓ scip_pb2 module loaded successfully", file=sys.stderr)
            
            with open(output_file, 'rb') as f:
                content = f.read()
                print(f"[SCIP] Read {len(content)} bytes from file", file=sys.stderr)
                
                scip_index = scip_pb2.Index()
                scip_index.ParseFromString(content)
            
            print(f"[SCIP] ✓ Protobuf parsing successful", file=sys.stderr)
            print(f"[SCIP]   Documents: {len(scip_index.documents)}", file=sys.stderr)
            
            return self._convert_protobuf_index(scip_index, commit_hash, parent_index)
            
        except ImportError as e:
            print(f"[SCIP] ✗ Protobuf import failed: {e}", file=sys.stderr)
            raise SCIPExtractorError(
                f"scip_pb2 not available: {e}. "
                f"Ensure scip_pb2.py is in the src directory."
            )
        
        except Exception as e:
            print(f"[SCIP] ✗ Protobuf parsing failed: {type(e).__name__}: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc()
            raise SCIPExtractorError(f"Failed to parse SCIP output: {e}")
    
    def _convert_protobuf_index(
        self,
        scip_index: Any,
        commit_hash: str,
        parent_index: Optional[Index]
    ) -> Index:
        """Convert protobuf SCIP index to our Index dataclass."""
        print(f"[SCIP] Converting protobuf index for commit {commit_hash[:8]}")
        
        metadata = Metadata(
            version=scip_index.metadata.version,
            tool_info={
                "name": scip_index.metadata.tool_info.name,
                "version": scip_index.metadata.tool_info.version,
            },
            project_root=scip_index.metadata.project_root,
            text_document_encoding=scip_index.metadata.text_document_encoding or "UTF-8"
        )
        
        print(f"[SCIP] Metadata: {metadata.tool_info['name']} v{metadata.tool_info['version']}", file=sys.stderr, flush=True)
        print(f"[SCIP] Processing {len(scip_index.documents)} documents", file=sys.stderr, flush=True)

        documents = []
        total_occurrences = 0
        total_definitions = 0
        total_references = 0
        
        for i, doc in enumerate(scip_index.documents):
            converted_doc = self._convert_document(doc)
            documents.append(converted_doc)
            
            # Count occurrences by type
            definitions = sum(1 for occ in converted_doc.occurrences if occ.symbol_roles & SymbolRole.DEFINITION)
            references = sum(1 for occ in converted_doc.occurrences if not (occ.symbol_roles & SymbolRole.DEFINITION))
            
            total_occurrences += len(converted_doc.occurrences)
            total_definitions += definitions
            total_references += references
        
        print(
            f"[SCIP] Total occurrences: {total_occurrences} ({total_definitions} definitions, {total_references} references)",
            file=sys.stderr,
            flush=True
        )        
        # Handle incremental indexing - merge with parent
        if parent_index:
            print(f"[SCIP] Merging with parent index from {parent_index.commit_hash[:8]}", file=sys.stderr, flush=True)
            old_count = len(documents)
            documents = self._merge_documents(parent_index.documents, documents, commit_hash)
            #print(f"[SCIP] Merged: {old_count} new docs + {len(parent_index.documents)} old docs = {len(documents)} total")
        
        external_symbols = []
        for sym in scip_index.external_symbols:
            external_symbols.append(self._convert_symbol_info(sym))
        
        print(f"[SCIP] Found {len(external_symbols)} external symbols", file=sys.stderr, flush=True)
        
        index = Index(
            metadata=metadata,
            documents=documents,
            external_symbols=external_symbols,
            commit_hash=commit_hash,
            indexed_at=datetime.utcnow(),
            parent_index_hash=parent_index.commit_hash if parent_index else ""
        )
        
        # Summary stats
        total_symbols = sum(len(doc.symbols) for doc in documents)
        files_with_refs = sum(1 for doc in documents if any(not (occ.symbol_roles & SymbolRole.DEFINITION) for occ in doc.occurrences))
        
        return index
    
    def _convert_document(self, doc: Any) -> Document:
        """Convert a protobuf document to Document dataclass."""
        occurrences = []
        for occ in doc.occurrences:
            occurrences.append(Occurrence(
                range=Range.from_scip_range(list(occ.range)),
                symbol=occ.symbol,
                symbol_roles=occ.symbol_roles,
                syntax_kind=SyntaxKind(occ.syntax_kind) if occ.syntax_kind else SyntaxKind.IDENTIFIER
            ))
        
        symbols = []
        for sym in doc.symbols:
            symbols.append(self._convert_symbol_info(sym))
        
        return Document(
            relative_path=doc.relative_path,
            language=self.get_language(),
            occurrences=occurrences,
            symbols=symbols
        )
    
    def _convert_symbol_info(self, sym: Any) -> SymbolInformation:
        """Convert protobuf symbol info to SymbolInformation dataclass."""
        return SymbolInformation(
            symbol=sym.symbol,
            documentation=list(sym.documentation),
            display_name=sym.display_name if hasattr(sym, 'display_name') else "",
            signature_documentation=sym.signature_documentation if hasattr(sym, 'signature_documentation') else ""
        )
    
    def _parse_json_output(
        self,
        output_file: str,
        commit_hash: str,
        parent_index: Optional[Index]
    ) -> Index:
        """Parse JSON SCIP output (fallback for some indexers)."""
        print(f"[SCIP] Parsing JSON output from {output_file}", file=sys.stderr, flush=True)
        
        with open(output_file, 'r') as f:
            data = json.load(f)
        
        print(f"[SCIP] JSON loaded successfully", file=sys.stderr, flush=True)
        print(f"[SCIP] Metadata: {metadata.tool_info}", file=sys.stderr, flush=True)

        metadata = Metadata(
            version=data.get("metadata", {}).get("version", 1),
            tool_info=data.get("metadata", {}).get("tool_info", {}),
            project_root=data.get("metadata", {}).get("project_root", "")
        )
        
        print(f"[SCIP] Metadata: {metadata.tool_info}" , file=sys.stderr, flush=True)
        
        documents = []
        total_occurrences = 0
        total_definitions = 0
        total_references = 0
        
        for i, doc_data in enumerate(data.get("documents", [])):
            file_path = doc_data.get("relative_path", "")
            
            occurrences = []
            for occ_data in doc_data.get("occurrences", []):
                occ = Occurrence(
                    range=Range.from_scip_range(occ_data.get("range", [0, 0, 0])),
                    symbol=occ_data.get("symbol", ""),
                    symbol_roles=occ_data.get("symbol_roles", 0)
                )
                occurrences.append(occ)
                
                # Count by type
                if occ.symbol_roles & SymbolRole.DEFINITION:
                    total_definitions += 1
                else:
                    total_references += 1
            
            total_occurrences += len(occurrences)
            
            symbols = []
            for sym_data in doc_data.get("symbols", []):
                symbols.append(SymbolInformation(
                    symbol=sym_data.get("symbol", ""),
                    documentation=sym_data.get("documentation", []),
                    display_name=sym_data.get("display_name", "")
                ))
            
            doc = Document(
                relative_path=file_path,
                language=self.get_language(),
                occurrences=occurrences,
                symbols=symbols
            )
            documents.append(doc)
            
            # Log progress for first few files
            # if i < 5 or len(occurrences) > 0:
            #     defs = sum(1 for occ in occurrences if occ.symbol_roles & SymbolRole.DEFINITION)
            #     refs = len(occurrences) - defs
                # print(f"[SCIP]   📄 {file_path}: "
                #       f"{len(occurrences)} occurrences ({defs} defs, {refs} refs), "
                #       f"{len(symbols)} symbols")
        
        print(f"[SCIP] Parsed {len(documents)} documents from JSON", file=sys.stderr, flush=True)
        print(
            f"[SCIP] Total occurrences: {total_occurrences} ({total_definitions} definitions, {total_references} references)",
            file=sys.stderr,
            flush=True
        )
        
        return Index(
            metadata=metadata,
            documents=documents,
            commit_hash=commit_hash,
            indexed_at=datetime.utcnow(),
            parent_index_hash=parent_index.commit_hash if parent_index else ""
        )
    
    def _merge_documents(
        self,
        old_docs: List[Document],
        new_docs: List[Document],
        commit_hash: str
    ) -> List[Document]:
        """Merge incremental index with existing documents."""
        import sys
        
        print(f"[SCIP] Merging documents:", file=sys.stderr, flush=True)
        print(f"[SCIP]   - Old docs: {len(old_docs)}", file=sys.stderr, flush=True)
        print(f"[SCIP]   - New docs: {len(new_docs)}", file=sys.stderr, flush=True)

        new_doc_map = {doc.relative_path: doc for doc in new_docs}
        changed_files = set(new_doc_map.keys())
        
        print(f"[SCIP]   - Changed files: {len(changed_files)}", file=sys.stderr, flush=True)
        if changed_files:
            print(f"[SCIP]   - Sample changed: {list(changed_files)[:5]}", file=sys.stderr, flush=True)
        
        # IMPORTANT: Check which old files still exist at this commit
        # Files may have been deleted between parent and current commit
        existing_files = self._get_existing_files_at_commit(commit_hash)
        print(f"[SCIP]   - Existing files at commit: {len(existing_files)}", file=sys.stderr, flush=True)
        
        merged = []
        replaced = 0
        kept = 0
        removed = 0
        
        for old_doc in old_docs:
            if old_doc.relative_path in changed_files:
                # File was modified - use new version
                merged.append(new_doc_map[old_doc.relative_path])
                replaced += 1
            elif old_doc.relative_path in existing_files:
                # File still exists but wasn't changed - keep old version
                merged.append(old_doc)
                kept += 1
            else:
                # File was deleted - don't include in merged index
                print(f"[SCIP]   - Removing stale doc: {old_doc.relative_path}", file=sys.stderr, flush=True)
                removed += 1
        
        # Add any completely new files
        old_paths = {doc.relative_path for doc in old_docs}
        added = 0
        for new_doc in new_docs:
            if new_doc.relative_path not in old_paths:
                merged.append(new_doc)
                added += 1
        
        print(f"[SCIP] Merge complete:", file=sys.stderr, flush=True)
        print(f"[SCIP]   - Replaced: {replaced} documents", file=sys.stderr, flush=True)
        print(f"[SCIP]   - Kept: {kept} documents", file=sys.stderr, flush=True)
        print(f"[SCIP]   - Removed: {removed} stale documents", file=sys.stderr, flush=True)
        print(f"[SCIP]   - Added: {added} documents", file=sys.stderr, flush=True)
        print(f"[SCIP]   - Total: {len(merged)} documents", file=sys.stderr, flush=True)

        
        return merged
    
    def _get_existing_files_at_commit(self, commit_hash: str) -> set:
        """Get the set of files that exist at a specific commit."""
        try:
            # Use git ls-tree to list all files at this commit
            result = subprocess.run(
                ['git', 'ls-tree', '-r', '--name-only', commit_hash],
                cwd=self.repo_path,
                capture_output=True,
                text=True,
                timeout=10
            )
            
            if result.returncode == 0:
                # Parse file list and filter by supported extensions
                all_files = result.stdout.strip().split('\n')
                existing = {
                    f for f in all_files 
                    if f and self._is_supported_file(f)
                }
                return existing
            else:
                print(f"[SCIP] Warning: git ls-tree failed: {result.stderr}", file=sys.stderr)
                return set()
                
        except Exception as e:
            print(f"[SCIP] Warning: Could not get file list at commit: {e}", file=sys.stderr)
            # Fallback: assume all old files still exist (conservative)
            return {doc.relative_path for doc in []}
        
    # ============== Helper Methods ==============
    
    def _get_changed_files(self, old_commit: str, new_commit: str) -> List[str]:
        """Get files changed between two commits that this extractor supports."""
        try:
            result = subprocess.run(
                ["git", "diff", "--name-only", old_commit, new_commit],
                capture_output=True,
                cwd=self.repo_path,
                timeout=30
            )
            
            if result.returncode != 0:
                print(f"[SCIP] git diff failed: {result.stderr.decode()[:200]}", file=sys.stderr)
                return []
            
            all_files = result.stdout.decode().strip().split("\n")
            
            # Filter to only files this extractor supports
            supported = [f for f in all_files if f and self._is_supported_file(f)]
            
            print(f"[SCIP] Changed files: {len(all_files)} total, {len(supported)} supported", file=sys.stderr)
            
            return supported
            
        except Exception as e:
            print(f"[SCIP] Error getting changed files: {e}", file=sys.stderr)
            return []
    
    def _is_supported_file(self, file_path: str) -> bool:
        """Check if a file is supported by this extractor."""
        ext = os.path.splitext(file_path)[1].lower()
        return ext in self.config.supported_extensions
    
    def _read_file_at_commit(self, file_path: str, commit_hash: Optional[str]) -> str:
        """Read file content at a specific commit."""
        if commit_hash is None:
            full_path = os.path.join(self.repo_path, file_path)
            with open(full_path, 'r') as f:
                return f.read()

        result = subprocess.run(
            ["git", "show", f"{commit_hash}:{file_path}"],
            capture_output=True,
            cwd=self.repo_path,
            timeout=30
        )

        if result.returncode != 0:
            stderr_text = result.stderr.decode()[:200]
            print(f"[SCIP] Failed to read {file_path} at {commit_hash[:8]}: {stderr_text}", file=sys.stderr)
            return ""

        return result.stdout.decode()
    
    async def _index_single_file(self, file_path: str, content: str) -> Document:
        """Create a minimal index for a single file."""
        # Return empty document as fallback
        return Document(
            relative_path=file_path,
            language=self.get_language(),
            text=content
        )
    
    # ============== BaseExtractor Compatibility ==============
    
    def to_base_extractor_format(self, document: Document) -> Dict[str, List[SymbolInfo]]:
        """
        Convert SCIP Document to the BaseExtractor format.
        """
        symbols = {
            "functions": [],
            "classes": [],
            "imports": [],
            "variables": [],
            "constants": []
        }
        
        for occ in document.get_definitions():
            symbol_info = document.get_symbol_info(occ.symbol)
            symbol_type = self._determine_symbol_type(occ, symbol_info)
            
            info = SymbolInfo(
                name=SCIPSymbol.get_display_name(occ.symbol),
                type=symbol_type,
                line_number=occ.range.start.line + 1,
                is_exported=self._is_exported(occ, symbol_info)
            )
            
            if symbol_type == SymbolType.FUNCTION:
                symbols["functions"].append(info)
            elif symbol_type == SymbolType.METHOD:
                symbols["functions"].append(info)
            elif symbol_type == SymbolType.CLASS:
                symbols["classes"].append(info)
            elif symbol_type == SymbolType.IMPORT:
                symbols["imports"].append(info)
            elif symbol_type == SymbolType.CONSTANT:
                symbols["constants"].append(info)
            else:
                symbols["variables"].append(info)
        
        return symbols
    
    def _determine_symbol_type(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> SymbolType:
        """Determine the SymbolType from SCIP data."""
        symbol = occurrence.symbol
        syntax = occurrence.syntax_kind
        
        if syntax == SyntaxKind.IDENTIFIER_FUNCTION_DEFINITION:
            return SymbolType.FUNCTION
        if syntax == SyntaxKind.IDENTIFIER_TYPE:
            return SymbolType.CLASS
        if syntax == SyntaxKind.IDENTIFIER_CONSTANT:
            return SymbolType.CONSTANT
        
        # Fallback to symbol string analysis
        if "()" in symbol:
            return SymbolType.FUNCTION
        if "#" in symbol:
            return SymbolType.CLASS
        
        return SymbolType.VARIABLE
    
    def _is_exported(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> bool:
        """Check if a symbol is exported. Override in subclasses."""
        return True
