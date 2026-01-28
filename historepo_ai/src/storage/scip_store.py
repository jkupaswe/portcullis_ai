"""Storage layer for SCIP indices with commit-based versioning and temporal data."""
import sys
import os
import json
import gzip
import hashlib
import time as _time
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, asdict

from .base_store import BaseStore
from telemetry import telemetry


@dataclass
class SCIPIndexMetadata:
    """Metadata for a stored SCIP index."""
    commit_hash: str
    indexed_at: datetime
    language: str
    file_count: int
    symbol_count: int
    reference_count: int
    index_size_bytes: int
    indexer_version: str


@dataclass
class IncrementalIndexDelta:
    """Represents changes between two SCIP indices."""
    base_commit: str
    target_commit: str
    added_files: List[str]
    modified_files: List[str]
    deleted_files: List[str]
    added_symbols: List[Dict[str, Any]]
    removed_symbols: List[str]


class SCIPStore(BaseStore):
    """
    Persistent storage for SCIP indices with:
    - Commit-based versioning
    - Incremental delta storage
    - Compression for efficiency
    - Temporal data storage (timelines, insights, graphs)
    - Resolved symbol name caching
    """
    
    def __init__(self, base_path: str = None):
        self.base_path = Path(base_path or Path.home() / ".historepo" / "scip_indices")
        self.base_path.mkdir(parents=True, exist_ok=True)
    
    # ============== Path Helpers ==============
    
    def _hash_path(self, file_path: str) -> str:
        """Create a safe filename hash from a file path."""
        return hashlib.sha256(file_path.encode()).hexdigest()[:16]
    
    def _get_repo_path(self, repo_id: str) -> Path:
        """Get storage path for a repository."""
        return self.base_path / repo_id
    
    def _get_index_path(self, repo_id: str, commit_hash: str, language: str = None) -> Path:
        """Get path for a specific commit's index.

        Args:
            repo_id: Repository identifier
            commit_hash: Git commit hash
            language: Optional language identifier. When provided, returns
                      language-specific path (e.g. 682b2e1d.python.scip.gz).
                      When None, returns legacy path (682b2e1d.scip.gz).
        """
        repo_path = self._get_repo_path(repo_id)
        if language:
            return repo_path / "commits" / f"{commit_hash[:8]}.{language}.scip.gz"
        return repo_path / "commits" / f"{commit_hash[:8]}.scip.gz"
    
    def _get_temporal_path(self, repo_id: str) -> Path:
        """Get path for temporal data."""
        path = self._get_repo_path(repo_id) / "temporal"
        path.mkdir(parents=True, exist_ok=True)
        return path
    
    # ============== BaseStore Implementations ==============
    
    async def get_legend(self, repo_id: str, file_path: str) -> Optional[Dict[str, Any]]:
        """Get a stored legend for a file."""
        legend_path = self._get_repo_path(repo_id) / "legends" / f"{self._hash_path(file_path)}.json"
        if legend_path.exists():
            with open(legend_path, 'r') as f:
                return json.load(f)
        return None
    
    async def save_legend(self, repo_id: str, file_path: str, legend: Dict[str, Any]) -> bool:
        """Save a legend for a file."""
        try:
            legends_path = self._get_repo_path(repo_id) / "legends"
            legends_path.mkdir(parents=True, exist_ok=True)
            legend_path = legends_path / f"{self._hash_path(file_path)}.json"
            with open(legend_path, 'w') as f:
                json.dump(legend, f, indent=2, default=str)
            return True
        except Exception:
            return False
    
    async def get_epoch_summaries(self, repo_id: str, file_path: str) -> List[Dict[str, Any]]:
        """Get epoch summaries for a file."""
        epochs_path = self._get_repo_path(repo_id) / "epochs" / f"{self._hash_path(file_path)}.json"
        if epochs_path.exists():
            with open(epochs_path, 'r') as f:
                return json.load(f)
        return []
    
    async def save_epoch_summary(self, repo_id: str, file_path: str, epoch: Dict[str, Any]) -> bool:
        """Save an epoch summary for a file."""
        try:
            epochs_path = self._get_repo_path(repo_id) / "epochs"
            epochs_path.mkdir(parents=True, exist_ok=True)
            file_epochs_path = epochs_path / f"{self._hash_path(file_path)}.json"
            
            existing = []
            if file_epochs_path.exists():
                with open(file_epochs_path, 'r') as f:
                    existing = json.load(f)
            
            existing.append(epoch)
            
            with open(file_epochs_path, 'w') as f:
                json.dump(existing, f, indent=2, default=str)
            return True
        except Exception:
            return False
    
    async def get_coupling_graph(self, repo_id: str) -> Optional[Dict[str, Any]]:
        """Get the coupling graph for a repository."""
        graph_path = self._get_repo_path(repo_id) / "coupling_graph.json"
        if graph_path.exists():
            with open(graph_path, 'r') as f:
                return json.load(f)
        return None
    
    async def save_coupling_graph(self, repo_id: str, graph: Dict[str, Any]) -> bool:
        """Save the coupling graph for a repository."""
        try:
            self._get_repo_path(repo_id).mkdir(parents=True, exist_ok=True)
            graph_path = self._get_repo_path(repo_id) / "coupling_graph.json"
            with open(graph_path, 'w') as f:
                json.dump(graph, f, indent=2, default=str)
            return True
        except Exception:
            return False
    
    async def get_last_processed_commit(self, repo_id: str) -> Optional[str]:
        """Get the last processed commit hash."""
        meta_path = self._get_repo_path(repo_id) / "metadata.json"
        if meta_path.exists():
            with open(meta_path, 'r') as f:
                data = json.load(f)
                return data.get("last_processed_commit")
        return None
    
    async def set_last_processed_commit(self, repo_id: str, commit_hash: str) -> bool:
        """Set the last processed commit hash."""
        try:
            self._get_repo_path(repo_id).mkdir(parents=True, exist_ok=True)
            meta_path = self._get_repo_path(repo_id) / "metadata.json"
            
            data = {}
            if meta_path.exists():
                with open(meta_path, 'r') as f:
                    data = json.load(f)
            
            data["last_processed_commit"] = commit_hash
            data["updated_at"] = datetime.now(timezone.utc).isoformat()
            
            with open(meta_path, 'w') as f:
                json.dump(data, f, indent=2)
            return True
        except Exception:
            return False
    
    # ============== SCIP Index Storage ==============
    
    async def save_index(
        self,
        repo_id: str,
        commit_hash: str,
        index_data: Dict[str, Any],
        metadata: SCIPIndexMetadata,
        language: str = None
    ) -> bool:
        """Save a SCIP index for a specific commit with atomic write.

        Args:
            language: When provided, saves to a language-specific file
                      (e.g. 682b2e1d.python.scip.gz) so multiple languages
                      can coexist for the same commit.
        """
        t0 = _time.time()
        store_telem = {
            "operation": "save_index",
            "repo_id": repo_id,
            "commit_hash_prefix": commit_hash[:8] if commit_hash else "",
            "language": language or metadata.language,
            "base_path": str(self.base_path),
            "index_path": "",
            "documents_count": len(index_data.get("documents", [])),
            "symbols_count": sum(len(d.get("symbols", [])) for d in index_data.get("documents", [])),
            "has_resolved_names": "_resolved_names" in index_data,
            "file_size_bytes": 0,
            "duration_ms": 0.0,
            "success": False,
            "error": None,
            "error_type": None,
        }
        try:
            index_path = self._get_index_path(repo_id, commit_hash, language=language or metadata.language)
            store_telem["index_path"] = str(index_path)
            index_path.parent.mkdir(parents=True, exist_ok=True)

            # Write to temporary file first for atomic operation
            temp_path = index_path.with_suffix('.tmp')
            with gzip.open(temp_path, 'wt', encoding='utf-8') as f:
                json.dump(index_data, f, default=str)

            # Atomic replace: overwrite existing file atomically on all supported platforms
            os.replace(temp_path, index_path)
            store_telem["file_size_bytes"] = index_path.stat().st_size
            await self._update_metadata(repo_id, commit_hash, metadata)
            store_telem["success"] = True
            store_telem["duration_ms"] = (_time.time() - t0) * 1000
            telemetry.capture("scip_store_operation", store_telem)
            return True
        except Exception as e:
            store_telem["error"] = str(e)[:200]
            store_telem["error_type"] = type(e).__name__
            store_telem["duration_ms"] = (_time.time() - t0) * 1000
            telemetry.capture("scip_store_operation", store_telem)
            print(f"[SCIPStore] Failed to save index: {e}", file=sys.stderr)
            # Clean up temp file if it exists
            temp_path = self._get_index_path(repo_id, commit_hash, language=language or metadata.language).with_suffix('.tmp')
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except Exception as cleanup_err:
                    print(f"[SCIPStore] Failed to remove temporary index file {temp_path}: {cleanup_err}", file=sys.stderr)
            return False
    
    async def get_index(self, repo_id: str, commit_hash: str, language: str = None) -> Optional[Dict[str, Any]]:
        """Retrieve a SCIP index for a specific commit.

        Args:
            language: When provided, loads only the language-specific index.
                      When None, falls back to the legacy (non-language) file.
        """
        t0 = _time.time()
        store_telem = {
            "operation": "get_index",
            "repo_id": repo_id,
            "commit_hash_prefix": commit_hash[:8] if commit_hash else "",
            "language": language,
            "base_path": str(self.base_path),
            "index_path": "",
            "index_path_exists": False,
            "file_size_bytes": 0,
            "used_glob_fallback": False,
            "commits_dir_exists": False,
            "commits_dir_file_count": 0,
            "commits_dir_files": [],
            "repo_dir_exists": False,
            "documents_count": 0,
            "symbols_count": 0,
            "has_resolved_names": False,
            "duration_ms": 0.0,
            "success": False,
            "error": None,
            "error_type": None,
        }

        index_path = self._get_index_path(repo_id, commit_hash, language=language)
        store_telem["index_path"] = str(index_path)
        store_telem["repo_dir_exists"] = self._get_repo_path(repo_id).exists()

        if not index_path.exists():
            # Try short hash glob fallback
            store_telem["used_glob_fallback"] = True
            commits_dir = self._get_repo_path(repo_id) / "commits"
            store_telem["commits_dir_exists"] = commits_dir.exists()
            if commits_dir.exists():
                all_files = list(commits_dir.glob("*.scip.gz"))
                store_telem["commits_dir_file_count"] = len(all_files)
                store_telem["commits_dir_files"] = [f.name for f in all_files[:20]]
                if language:
                    glob_pattern = f"{commit_hash[:8]}.{language}.scip.gz"
                else:
                    glob_pattern = f"{commit_hash[:8]}.scip.gz"
                for f in commits_dir.glob(glob_pattern):
                    index_path = f
                    store_telem["index_path"] = str(index_path)
                    break

        store_telem["index_path_exists"] = index_path.exists()

        if not index_path.exists():
            # If no language specified and no legacy file, try merged index
            # so existing callers seamlessly work with new per-language files
            if language is None:
                merged = await self.get_merged_index(repo_id, commit_hash)
                if merged and merged.get("documents"):
                    store_telem["success"] = True
                    store_telem["used_glob_fallback"] = True
                    store_telem["documents_count"] = len(merged.get("documents", []))
                    store_telem["duration_ms"] = (_time.time() - t0) * 1000
                    telemetry.capture("scip_store_operation", store_telem)
                    return merged
            store_telem["duration_ms"] = (_time.time() - t0) * 1000
            telemetry.capture("scip_store_operation", store_telem)
            return None

        try:
            store_telem["file_size_bytes"] = index_path.stat().st_size
            with gzip.open(index_path, 'rt', encoding='utf-8') as f:
                data = json.load(f)
            store_telem["success"] = True
            docs = data.get("documents", [])
            store_telem["documents_count"] = len(docs)
            store_telem["symbols_count"] = sum(len(d.get("symbols", [])) for d in docs)
            store_telem["has_resolved_names"] = "_resolved_names" in data
            store_telem["duration_ms"] = (_time.time() - t0) * 1000
            telemetry.capture("scip_store_operation", store_telem)
            return data
        except Exception as e:
            store_telem["error"] = str(e)[:200]
            store_telem["error_type"] = type(e).__name__
            store_telem["duration_ms"] = (_time.time() - t0) * 1000
            telemetry.capture("scip_store_operation", store_telem)
            print(f"[SCIPStore] Failed to load index: {e}")
            return None

    async def _load_index_file(self, repo_id: str, commit_hash: str) -> Optional[Dict[str, Any]]:
        """Load the legacy (non-language-specific) index file directly.

        This is an internal helper used by get_merged_index to avoid recursion
        with get_index, which itself falls through to get_merged_index.
        """
        index_path = self._get_index_path(repo_id, commit_hash, language=None)
        if not index_path.exists():
            # Try glob fallback for short hash
            commits_dir = self._get_repo_path(repo_id) / "commits"
            if commits_dir.exists():
                for f in commits_dir.glob(f"{commit_hash[:8]}.scip.gz"):
                    index_path = f
                    break
        if not index_path.exists():
            return None
        try:
            with gzip.open(index_path, 'rt', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"[SCIPStore] Failed to load legacy index: {e}", file=sys.stderr)
            return None

    async def get_merged_index(self, repo_id: str, commit_hash: str) -> Optional[Dict[str, Any]]:
        """Load all language-specific indexes for a commit and merge them.

        This finds all files matching ``{hash[:8]}.*.scip.gz`` (per-language
        indexes) and merges their documents, symbols, and resolved names into
        a single unified index so that semantic tools can resolve symbols
        across all languages in the repository.

        Falls back to the legacy single-file index if no per-language files
        are found (backward compatibility).
        """
        t0 = _time.time()
        commits_dir = self._get_repo_path(repo_id) / "commits"
        if not commits_dir.exists():
            return None

        prefix = commit_hash[:8]

        # Discover per-language index files: {hash}.{lang}.scip.gz
        lang_files = sorted(commits_dir.glob(f"{prefix}.*.scip.gz"))
        # Filter out legacy files (exactly {hash}.scip.gz has no lang segment)
        lang_files = [
            f for f in lang_files
            if f.name != f"{prefix}.scip.gz"
        ]

        if not lang_files:
            # Fallback: try legacy single-file index directly (avoid recursion)
            return await self._load_index_file(repo_id, commit_hash)

        merged_docs: List[Dict[str, Any]] = []
        merged_resolved: Dict[str, Any] = {}
        merged_external: Dict[str, Dict[str, Any]] = {}  # keyed by symbol for dedup
        merged_metadata: Dict[str, Any] = {}
        languages_found: List[str] = []

        for lang_path in lang_files:
            try:
                with gzip.open(lang_path, 'rt', encoding='utf-8') as f:
                    data = json.load(f)
                docs = data.get("documents", [])
                if not docs:
                    continue

                # Extract language from filename: {hash}.{lang}.scip.gz
                lang = lang_path.name.replace(f"{prefix}.", "").replace(".scip.gz", "")
                languages_found.append(lang)

                merged_docs.extend(docs)

                # Merge resolved names
                if "_resolved_names" in data:
                    merged_resolved.update(data["_resolved_names"])

                # Merge external_symbols, deduplicating by symbol id
                for ext_sym in data.get("external_symbols", []):
                    sym_id = ext_sym.get("symbol", "")
                    if sym_id and sym_id not in merged_external:
                        merged_external[sym_id] = ext_sym

                # Keep metadata from the first language, merge tool_info
                if not merged_metadata:
                    merged_metadata = data.get("metadata", {})
            except Exception as e:
                print(f"[SCIPStore] Failed to load language index {lang_path.name}: {e}", file=sys.stderr)
                continue

        if not merged_docs:
            # No documents in any per-language file, try legacy (avoid recursion)
            return await self._load_index_file(repo_id, commit_hash)

        merged_index: Dict[str, Any] = {
            "metadata": merged_metadata,
            "documents": merged_docs,
            "external_symbols": list(merged_external.values()),
            "_languages": languages_found,
        }
        if merged_resolved:
            merged_index["_resolved_names"] = merged_resolved

        duration_ms = (_time.time() - t0) * 1000
        telemetry.capture("scip_store_operation", {
            "operation": "get_merged_index",
            "repo_id": repo_id,
            "commit_hash_prefix": prefix,
            "languages_found": languages_found,
            "total_documents": len(merged_docs),
            "total_resolved_names": len(merged_resolved),
            "duration_ms": duration_ms,
            "success": True,
        })

        if len(languages_found) > 1:
            print(f"[SCIPStore] Merged {len(languages_found)} language indexes: {languages_found} "
                  f"({len(merged_docs)} docs, {len(merged_resolved)} resolved names)",
                  file=sys.stderr)
        return merged_index

    async def get_languages_for_commit(self, repo_id: str, commit_hash: str) -> List[str]:
        """Get list of languages that have been indexed for a commit.

        A language is considered indexed only if its per-language index file
        exists **and** contains at least one document.  This keeps behaviour
        consistent with ``get_merged_index()``, which skips empty per-language
        indexes.
        """
        commits_dir = self._get_repo_path(repo_id) / "commits"
        if not commits_dir.exists():
            return []

        prefix = commit_hash[:8]
        languages: List[str] = []
        for f in sorted(commits_dir.glob(f"{prefix}.*.scip.gz")):
            if f.name == f"{prefix}.scip.gz":
                continue  # Skip legacy non-language file
            lang = f.name.replace(f"{prefix}.", "").replace(".scip.gz", "")
            # Validate the file actually contains documents so callers
            # (e.g. index_head.py) don't skip re-indexing an empty file.
            try:
                with gzip.open(f, 'rt', encoding='utf-8') as fh:
                    index_data = json.load(fh)
                if not isinstance(index_data, dict):
                    continue
                docs = index_data.get("documents")
                if not docs:
                    continue
            except Exception:
                # Unreadable / malformed — don't claim this language is indexed
                continue
            languages.append(lang)
        return languages
    
    async def _update_metadata(
        self, 
        repo_id: str, 
        commit_hash: str, 
        metadata: SCIPIndexMetadata
    ):
        """Update repository metadata after indexing."""
        meta_path = self._get_repo_path(repo_id) / "metadata.json"
        
        data = {}
        if meta_path.exists():
            with open(meta_path, 'r') as f:
                data = json.load(f)
        
        data["last_commit"] = commit_hash
        data["updated_at"] = datetime.now(timezone.utc).isoformat()  # Fixed
        
        if "indexed_commits" not in data:
            data["indexed_commits"] = []
        
        data["indexed_commits"].append({
            "commit_hash": commit_hash,
            "indexed_at": metadata.indexed_at.isoformat(),
            "language": metadata.language,
            "file_count": metadata.file_count,
            "symbol_count": metadata.symbol_count
        })
        
        data["last_indexed_commit"] = commit_hash
        data["updated_at"] = datetime.now(timezone.utc).isoformat()  # Fixed
        
        with open(meta_path, 'w') as f:
            json.dump(data, f, indent=2)
    
    async def get_available_commits(self, repo_id: str) -> List[str]:
        """Get list of commits with stored indices (deduplicated across languages)."""
        commits_dir = self._get_repo_path(repo_id) / "commits"
        if not commits_dir.exists():
            return []

        seen = set()
        for f in commits_dir.glob("*.scip.gz"):
            # Extract the commit hash prefix (first 8 chars of the filename)
            commit_prefix = f.name.split(".")[0]
            seen.add(commit_prefix)
        return sorted(seen)
    
    # ============== Temporal Data Storage (NEW) ==============
    
    async def save_symbol_timeline(
        self, 
        repo_id: str, 
        symbol_id: str, 
        timeline: Dict[str, Any]
    ) -> bool:
        """Save a symbol timeline."""
        try:
            timelines_path = self._get_temporal_path(repo_id) / "timelines"
            timelines_path.mkdir(parents=True, exist_ok=True)
            
            timeline_path = timelines_path / f"{self._hash_path(symbol_id)}.json"
            with open(timeline_path, 'w') as f:
                json.dump(timeline, f, indent=2, default=str)
            return True
        except Exception as e:
            print(f"[SCIPStore] Failed to save timeline: {e}")
            return False
    
    async def get_symbol_timeline(
        self, 
        repo_id: str, 
        symbol_id: str
    ) -> Optional[Dict[str, Any]]:
        """Get a symbol timeline."""
        timeline_path = self._get_temporal_path(repo_id) / "timelines" / f"{self._hash_path(symbol_id)}.json"
        if timeline_path.exists():
            with open(timeline_path, 'r') as f:
                return json.load(f)
        return None
    
    async def get_all_timelines(self, repo_id: str) -> List[Dict[str, Any]]:
        """Get all symbol timelines."""
        timelines_path = self._get_temporal_path(repo_id) / "timelines"
        if not timelines_path.exists():
            return []
        
        timelines = []
        for f in timelines_path.glob("*.json"):
            try:
                with open(f, 'r') as file:
                    timelines.append(json.load(file))
            except Exception:
                continue
        return timelines
    
    async def save_dependency_graph(
        self, 
        repo_id: str, 
        commit_hash: str, 
        graph: Dict[str, Any]
    ) -> bool:
        """Save a dependency graph for a commit."""
        try:
            graphs_path = self._get_temporal_path(repo_id) / "dependency_graphs"
            graphs_path.mkdir(parents=True, exist_ok=True)
            
            graph_path = graphs_path / f"{commit_hash[:8]}.json.gz"
            with gzip.open(graph_path, 'wt', encoding='utf-8') as f:
                json.dump(graph, f, default=str)
            return True
        except Exception as e:
            print(f"[SCIPStore] Failed to save dependency graph: {e}")
            return False
    
    async def get_dependency_graph(
        self, 
        repo_id: str, 
        commit_hash: str
    ) -> Optional[Dict[str, Any]]:
        """Get a dependency graph for a commit."""
        graph_path = self._get_temporal_path(repo_id) / "dependency_graphs" / f"{commit_hash[:8]}.json.gz"
        if graph_path.exists():
            try:
                with gzip.open(graph_path, 'rt', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                pass
        return None
    
    async def save_insight(
        self, 
        repo_id: str, 
        insight: Dict[str, Any]
    ) -> bool:
        """Save a temporal insight."""
        try:
            insights_path = self._get_temporal_path(repo_id) / "insights"
            insights_path.mkdir(parents=True, exist_ok=True)
            
            insight_id = insight.get("insight_id", hashlib.sha256(str(insight).encode()).hexdigest()[:16])
            insight_path = insights_path / f"{insight_id}.json"
            
            with open(insight_path, 'w') as f:
                json.dump(insight, f, indent=2, default=str)
            return True
        except Exception as e:
            print(f"[SCIPStore] Failed to save insight: {e}")
            return False
    
    async def get_all_insights(self, repo_id: str) -> List[Dict[str, Any]]:
        """Get all temporal insights."""
        insights_path = self._get_temporal_path(repo_id) / "insights"
        if not insights_path.exists():
            return []
        
        insights = []
        
        # Try loading compressed combined file first
        combined_path = insights_path / "all_insights.json.gz"
        if combined_path.exists():
            try:
                import gzip
                with gzip.open(combined_path, 'rt', encoding='utf-8') as f:
                    data = json.load(f)
                    return data.get("insights", [])
            except Exception as e:
                print(f"[SCIPStore] Failed to load combined insights: {e}", file=sys.stderr)
        
        # Fall back to individual files
        for f in insights_path.glob("*.json"):
            if f.name == "all_insights.json":
                continue  # Skip uncompressed combined file
            try:
                with open(f, 'r') as file:
                    insights.append(json.load(file))
            except Exception:
                continue
        return insights
    
    async def save_breaking_change_alert(
        self, 
        repo_id: str, 
        alert: Dict[str, Any]
    ) -> bool:
        """Save a breaking change alert."""
        try:
            alerts_path = self._get_temporal_path(repo_id) / "breaking_changes"
            alerts_path.mkdir(parents=True, exist_ok=True)
            
            alert_id = alert.get("alert_id", hashlib.sha256(str(alert).encode()).hexdigest()[:16])
            alert_path = alerts_path / f"{alert_id}.json"
            
            with open(alert_path, 'w') as f:
                json.dump(alert, f, indent=2, default=str)
            return True
        except Exception as e:
            print(f"[SCIPStore] Failed to save alert: {e}")
            return False
    
    async def get_recent_breaking_changes(
        self, 
        repo_id: str, 
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """Get recent breaking change alerts."""
        alerts_path = self._get_temporal_path(repo_id) / "breaking_changes"
        if not alerts_path.exists():
            return []
        
        alerts = []
        for f in sorted(alerts_path.glob("*.json"), reverse=True)[:limit]:
            try:
                with open(f, 'r') as file:
                    alerts.append(json.load(file))
            except Exception:
                continue
        return alerts
    
    async def save_temporal_context(
        self, 
        repo_id: str, 
        context: Dict[str, Any]
    ) -> bool:
        """Save the current temporal context."""
        try:
            context_path = self._get_temporal_path(repo_id) / "context.json.gz"
            with gzip.open(context_path, 'wt', encoding='utf-8') as f:
                json.dump(context, f, default=str)
            return True
        except Exception as e:
            print(f"[SCIPStore] Failed to save context: {e}")
            return False
    
    async def get_temporal_context(self, repo_id: str) -> Optional[Dict[str, Any]]:
        """Get the saved temporal context."""
        context_path = self._get_temporal_path(repo_id) / "context.json.gz"
        if context_path.exists():
            try:
                with gzip.open(context_path, 'rt', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                pass
        return None
    
    async def cleanup_old_indices(
        self, 
        repo_id: str, 
        keep_count: int = 50
    ):
        """Remove old indices to save space."""
        commits_dir = self._get_repo_path(repo_id) / "commits"
        if not commits_dir.exists():
            return
        
        files = sorted(commits_dir.glob("*.scip.gz"), key=lambda f: f.stat().st_mtime)
        
        if len(files) > keep_count:
            for f in files[:-keep_count]:
                try:
                    f.unlink()
                except Exception:
                    pass
    
    # ============== Resolved Names Storage ==============
    
    async def save_resolved_names(
        self,
        repo_id: str,
        commit_hash: str,
        resolved_names: Dict[str, Dict[str, Any]]
    ) -> bool:
        """
        Save resolved symbol names for a commit.
        
        This enables fast lookup of human-friendly names without
        re-running the name resolver on subsequent runs.
        """
        try:
            names_dir = self._get_repo_path(repo_id) / "resolved_names"
            names_dir.mkdir(parents=True, exist_ok=True)
            
            names_path = names_dir / f"{commit_hash[:8]}.json.gz"
            
            with gzip.open(names_path, 'wt', encoding='utf-8') as f:
                json.dump(resolved_names, f)
            
            return True
        except Exception as e:
            print(f"[SCIPStore] Failed to save resolved names: {e}")
            return False
    
    async def get_resolved_names(
        self,
        repo_id: str,
        commit_hash: str
    ) -> Optional[Dict[str, Dict[str, Any]]]:
        """
        Get cached resolved symbol names for a commit.

        Returns None if not cached.
        """
        t0 = _time.time()
        names_path = self._get_repo_path(repo_id) / "resolved_names" / f"{commit_hash[:8]}.json.gz"

        store_telem = {
            "operation": "get_resolved_names",
            "repo_id": repo_id,
            "commit_hash_prefix": commit_hash[:8] if commit_hash else "",
            "names_path": str(names_path),
            "names_path_exists": names_path.exists(),
            "names_dir_exists": names_path.parent.exists(),
            "file_size_bytes": 0,
            "names_count": 0,
            "duration_ms": 0.0,
            "success": False,
            "error": None,
            "error_type": None,
        }

        if not names_path.exists():
            store_telem["duration_ms"] = (_time.time() - t0) * 1000
            telemetry.capture("scip_store_operation", store_telem)
            return None

        try:
            store_telem["file_size_bytes"] = names_path.stat().st_size
            with gzip.open(names_path, 'rt', encoding='utf-8') as f:
                data = json.load(f)
            store_telem["success"] = True
            store_telem["names_count"] = len(data) if isinstance(data, dict) else 0
            store_telem["duration_ms"] = (_time.time() - t0) * 1000
            telemetry.capture("scip_store_operation", store_telem)
            return data
        except Exception as e:
            store_telem["error"] = str(e)[:200]
            store_telem["error_type"] = type(e).__name__
            store_telem["duration_ms"] = (_time.time() - t0) * 1000
            telemetry.capture("scip_store_operation", store_telem)
            print(f"[SCIPStore] Failed to load resolved names: {e}")
            return None
    
    async def merge_resolved_names(
        self,
        repo_id: str,
        commit_hash: str,
        new_names: Dict[str, Dict[str, Any]]
    ) -> bool:
        """
        Merge new resolved names with existing cache.
        
        This is useful for incremental updates where only some
        symbols need to be resolved.
        """
        try:
            existing = await self.get_resolved_names(repo_id, commit_hash) or {}
            existing.update(new_names)
            return await self.save_resolved_names(repo_id, commit_hash, existing)
        except Exception as e:
            print(f"[SCIPStore] Failed to merge resolved names: {e}")
            return False
    
    async def get_all_resolved_names(self, repo_id: str) -> Dict[str, Dict[str, Any]]:
        """
        Get all resolved names across all commits.
        
        Useful for building a comprehensive symbol name cache.
        """
        all_names: Dict[str, Dict[str, Any]] = {}
        names_dir = self._get_repo_path(repo_id) / "resolved_names"
        
        if not names_dir.exists():
            return all_names
        
        for names_file in names_dir.glob("*.json.gz"):
            try:
                with gzip.open(names_file, 'rt', encoding='utf-8') as f:
                    commit_names = json.load(f)
                    all_names.update(commit_names)
            except Exception as e:
                print(f"[SCIPStore] Failed to load {names_file}: {e}")
        
        return all_names
    
    async def save_enriched_index(
        self,
        repo_id: str,
        commit_hash: str,
        index_data: Dict[str, Any],
        resolved_names: Dict[str, Dict[str, Any]],
        metadata: SCIPIndexMetadata,
        language: str = None
    ) -> bool:
        """
        Save an enriched index with resolved names embedded.

        This creates a single file that contains both the SCIP index
        and the resolved human-friendly names, making it self-contained
        for future lookups.
        """
        try:
            # Embed resolved names in the index
            enriched = index_data.copy()
            enriched["_resolved_names"] = resolved_names
            enriched["_enriched_at"] = datetime.now(timezone.utc).isoformat()

            # Save the enriched index
            return await self.save_index(repo_id, commit_hash, enriched, metadata, language=language)
        except Exception as e:
            print(f"[SCIPStore] Failed to save enriched index: {e}")
            return False
    
    async def get_enriched_index(
        self,
        repo_id: str,
        commit_hash: str
    ) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Dict[str, Any]]]]:
        """
        Get an enriched index with resolved names.
        
        Returns:
            Tuple of (index_data, resolved_names)
            Both may be None if not found
        """
        index = await self.get_index(repo_id, commit_hash)
        if not index:
            return None, None
        
        # Extract embedded resolved names
        resolved_names = index.pop("_resolved_names", None)
        
        # If not embedded, try loading from separate file
        if resolved_names is None:
            resolved_names = await self.get_resolved_names(repo_id, commit_hash)
        
        return index, resolved_names
    
    async def get_document(
        self,
        repo_id: str,
        commit_hash: str,
        file_path: str
    ) -> Optional[Dict[str, Any]]:
        """
        Get a single document from a stored index.
        
        Useful for incremental indexing to check if a file's document
        is already cached.
        
        Args:
            repo_id: Repository identifier
            commit_hash: Git commit hash
            file_path: Relative file path
            
        Returns:
            Document dict or None if not found
        """
        index = await self.get_index(repo_id, commit_hash)
        if not index:
            return None
        
        for doc in index.get("documents", []):
            if doc.get("relative_path") == file_path:
                return doc
        
        return None
    
    async def get_documents_for_files(
        self,
        repo_id: str,
        commit_hash: str,
        file_paths: List[str]
    ) -> Dict[str, Dict[str, Any]]:
        """
        Get documents for specific files from a stored index.
        
        Args:
            repo_id: Repository identifier
            commit_hash: Git commit hash
            file_paths: List of relative file paths
            
        Returns:
            Dict mapping file_path -> document (for found docs only)
        """
        index = await self.get_index(repo_id, commit_hash)
        if not index:
            return {}
        
        file_set = set(file_paths)
        result = {}
        
        for doc in index.get("documents", []):
            path = doc.get("relative_path", "")
            if path in file_set:
                result[path] = doc
        
        return result
    
    async def save_incremental_index(
        self,
        repo_id: str,
        commit_hash: str,
        base_commit: str,
        delta_documents: List[Dict[str, Any]],
        affected_paths: List[str],
        metadata: SCIPIndexMetadata
    ) -> bool:
        """
        Save an incremental index that references a base commit.
        
        This stores only the changed documents plus metadata about
        what base to merge with for reconstruction.
        
        Args:
            repo_id: Repository identifier
            commit_hash: New commit hash
            base_commit: Base commit to merge with
            delta_documents: Documents that changed
            affected_paths: All paths that were affected (for removal)
            metadata: Index metadata
            
        Returns:
            True if saved successfully
        """
        incremental_data = {
            "type": "incremental",
            "base_commit": base_commit,
            "affected_paths": affected_paths,
            "documents": delta_documents,
            "metadata": asdict(metadata)
        }
        
        # Store in a separate incremental index file
        return await self._save_incremental(repo_id, commit_hash, incremental_data)
    
    async def _save_incremental(
        self,
        repo_id: str,
        commit_hash: str,
        data: Dict[str, Any]
    ) -> bool:
        """Save incremental index data."""
        try:
            path = self._get_incremental_path(repo_id, commit_hash)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            
            # Write to temp file first, then atomic rename
            temp_path = path + ".tmp"
            with gzip.open(temp_path, 'wt', encoding='utf-8') as f:
                json.dump(data, f)
            
            os.rename(temp_path, path)
            return True
            
        except Exception as e:
            print(f"[SCIPStore] Error saving incremental index: {e}")
            return False
    
    def _get_incremental_path(self, repo_id: str, commit_hash: str) -> str:
        """Get path for incremental index file."""
        return os.path.join(
            self.base_path,
            repo_id,
            "incremental",
            f"{commit_hash}.scip.incr.gz"
        )
        
    # ============== Commit Graph ==============
    
    def _get_commit_graph_path(self, repo_id: str, commit_hash: str) -> Path:
        """Get path for a specific commit's dependency graph."""
        graphs_path = self._get_temporal_path(repo_id) / "commit_graphs"
        graphs_path.mkdir(parents=True, exist_ok=True)
        return graphs_path / f"{commit_hash[:12]}.graph.json.gz"
    
    async def save_commit_graph(
        self, 
        repo_id: str, 
        commit_hash: str, 
        graph: Dict[str, Any]
    ) -> bool:
        """
        Save a per-commit dependency graph snapshot.
        
        This stores a clean point-in-time graph for the commit,
        enabling accurate historical analysis.
        """
        try:
            graph_path = self._get_commit_graph_path(repo_id, commit_hash)
            
            with gzip.open(graph_path, 'wt', encoding='utf-8') as f:
                json.dump(graph, f, default=str)
            
            print(f"[SCIPStore] Saved commit graph for {commit_hash[:8]}: "
                  f"{graph.get('nodes', []).__len__()} nodes, "
                  f"{graph.get('edges', []).__len__()} edges", file=sys.stderr)
            return True
        except Exception as e:
            print(f"[SCIPStore] Failed to save commit graph: {e}", file=sys.stderr)
            return False
    
    async def load_commit_graph(
        self, 
        repo_id: str, 
        commit_hash: str
    ) -> Optional[Dict[str, Any]]:
        """
        Load a per-commit dependency graph snapshot.
        
        Returns the exact graph state at that commit.
        """
        graph_path = self._get_commit_graph_path(repo_id, commit_hash)
        
        if not graph_path.exists():
            return None
        
        try:
            with gzip.open(graph_path, 'rt', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"[SCIPStore] Failed to load commit graph: {e}", file=sys.stderr)
            return None
    
    async def get_cached_commit_hashes_with_graphs(self, repo_id: str) -> List[str]:
        """Get list of commits that have cached graphs."""
        graphs_path = self._get_temporal_path(repo_id) / "commit_graphs"
        if not graphs_path.exists():
            return []
        
        hashes = []
        for path in graphs_path.glob("*.graph.json.gz"):
            # Extract hash from filename (first 12 chars)
            hash_prefix = path.stem.split('.')[0]
            hashes.append(hash_prefix)
        
        return hashes
    
    async def delete_commit_graph(self, repo_id: str, commit_hash: str) -> bool:
        """Delete a commit's graph (for cleanup/reprocessing)."""
        graph_path = self._get_commit_graph_path(repo_id, commit_hash)
        if graph_path.exists():
            graph_path.unlink()
            return True
        return False