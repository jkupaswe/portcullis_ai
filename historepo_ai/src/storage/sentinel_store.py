"""
Sentinel Storage Layer - Local Storage and Caching for V1.

Uses file-based storage with JSON/gzip compression instead of SQLite.
Designed for fast reads with LRU caching for hot data.

Storage Structure:
~/.historepo/sentinel/
├── {repo_id}/
│   ├── reverts/
│   │   ├── index.json.gz          # Revert event index
│   │   └── {commit_hash}.json     # Individual revert details
│   ├── oscillation/
│   │   ├── files.json.gz          # File oscillation metrics
│   │   └── symbols.json.gz        # Symbol oscillation metrics
│   ├── structural_hashes/
│   │   └── {file_hash}.json.gz    # Historical structural hashes
│   ├── risk_cache/
│   │   └── {symbol_hash}.json     # Cached risk assessments
│   └── metadata.json              # Last analysis state
"""
import os
import sys
import json
import gzip
import hashlib
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, asdict, field
from functools import lru_cache
from collections import OrderedDict
import threading


@dataclass
class CacheEntry:
    """A cached item with TTL."""
    data: Any
    created_at: datetime
    ttl_seconds: int = 3600  # 1 hour default
    
    def is_expired(self) -> bool:
        elapsed = (datetime.now(timezone.utc) - self.created_at).total_seconds()
        return elapsed > self.ttl_seconds


class LRUCache:
    """Thread-safe LRU cache with TTL support."""
    
    def __init__(self, max_size: int = 1000):
        self._cache: OrderedDict[str, CacheEntry] = OrderedDict()
        self._max_size = max_size
        self._lock = threading.RLock()
    
    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            if key not in self._cache:
                return None
            
            entry = self._cache[key]
            
            # Check TTL
            if entry.is_expired():
                del self._cache[key]
                return None
            
            # Move to end (most recently used)
            self._cache.move_to_end(key)
            return entry.data
    
    def set(self, key: str, value: Any, ttl_seconds: int = 3600):
        with self._lock:
            # Evict if at capacity
            while len(self._cache) >= self._max_size:
                self._cache.popitem(last=False)
            
            self._cache[key] = CacheEntry(
                data=value,
                created_at=datetime.now(timezone.utc),
                ttl_seconds=ttl_seconds
            )
    
    def invalidate(self, key: str):
        with self._lock:
            if key in self._cache:
                del self._cache[key]
    
    def clear(self):
        with self._lock:
            self._cache.clear()


class SentinelStore:
    """
    Local file-based storage for History Sentinel data.
    
    Optimized for:
    - Fast reads via LRU caching
    - Incremental updates (append-friendly)
    - Minimal disk I/O
    """
    
    def __init__(self, base_path: Optional[str] = None):
        self.base_path = Path(base_path or Path.home() / ".historepo" / "sentinel")
        self.base_path.mkdir(parents=True, exist_ok=True)
        
        # In-memory caches
        self._revert_cache = LRUCache(max_size=500)
        self._oscillation_cache = LRUCache(max_size=200)
        self._structural_hash_cache = LRUCache(max_size=1000)
        self._risk_cache = LRUCache(max_size=500)
    
    # ============== Path Helpers ==============
    
    def _get_repo_path(self, repo_id: str) -> Path:
        """Get storage path for a repository."""
        path = self.base_path / repo_id
        path.mkdir(parents=True, exist_ok=True)
        return path
    
    def _hash_key(self, key: str) -> str:
        """Create a safe filename hash."""
        return hashlib.sha256(key.encode()).hexdigest()[:16]
    
    # ============== Compressed I/O ==============
    
    def _write_json_gz(self, path: Path, data: Any):
        """Write JSON data with gzip compression."""
        path.parent.mkdir(parents=True, exist_ok=True)
        json_bytes = json.dumps(data, default=str).encode('utf-8')
        with gzip.open(path, 'wb') as f:
            f.write(json_bytes)
    
    def _read_json_gz(self, path: Path) -> Optional[Any]:
        """Read gzip-compressed JSON data."""
        if not path.exists():
            return None
        try:
            with gzip.open(path, 'rb') as f:
                return json.loads(f.read().decode('utf-8'))
        except Exception as e:
            print(f"[SentinelStore] Error reading {path}: {e}", file=sys.stderr)
            return None
    
    def _write_json(self, path: Path, data: Any):
        """Write JSON data (uncompressed for small files)."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w') as f:
            json.dump(data, f, default=str, indent=2)
    
    def _read_json(self, path: Path) -> Optional[Any]:
        """Read JSON data."""
        if not path.exists():
            return None
        try:
            with open(path, 'r') as f:
                return json.load(f)
        except Exception as e:
            print(f"[SentinelStore] Error reading {path}: {e}", file=sys.stderr)
            return None
    
    # ============== Revert Storage ==============
    
    async def save_revert_event(
        self,
        repo_id: str,
        revert_commit: str,
        original_commit: str,
        affected_files: List[str],
        affected_symbols: List[str],
        reason: str,
        keywords: List[str],
        author: str,
        timestamp: datetime,
        detection_method: str = "metadata"
    ) -> bool:
        """Save a detected revert event."""
        repo_path = self._get_repo_path(repo_id)
        reverts_path = repo_path / "reverts"
        
        # Save individual revert detail
        revert_data = {
            "revert_commit": revert_commit,
            "original_commit": original_commit,
            "affected_files": affected_files,
            "affected_symbols": affected_symbols,
            "reason": reason,
            "keywords": keywords,
            "author": author,
            "timestamp": timestamp.isoformat(),
            "detection_method": detection_method,
            "was_rerevereted": False,
            "rerevert_commit": None
        }
        
        detail_path = reverts_path / f"{revert_commit[:12]}.json"
        self._write_json(detail_path, revert_data)
        
        # Update index
        index_path = reverts_path / "index.json.gz"
        index = self._read_json_gz(index_path) or {"reverts": [], "by_file": {}, "by_symbol": {}}
        
        # Add to main list
        index["reverts"].append({
            "revert_commit": revert_commit,
            "original_commit": original_commit,
            "timestamp": timestamp.isoformat(),
            "file_count": len(affected_files),
            "symbol_count": len(affected_symbols)
        })
        
        # Update file index
        for file_path in affected_files:
            if file_path not in index["by_file"]:
                index["by_file"][file_path] = []
            index["by_file"][file_path].append(revert_commit)
        
        # Update symbol index
        for symbol in affected_symbols:
            if symbol not in index["by_symbol"]:
                index["by_symbol"][symbol] = []
            index["by_symbol"][symbol].append(revert_commit)
        
        self._write_json_gz(index_path, index)
        
        # Invalidate caches
        self._revert_cache.invalidate(f"{repo_id}:index")
        for file_path in affected_files:
            self._revert_cache.invalidate(f"{repo_id}:file:{file_path}")
        
        return True
    
    async def get_reverts_for_file(
        self,
        repo_id: str,
        file_path: str,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """Get all reverts affecting a file."""
        cache_key = f"{repo_id}:file:{file_path}"
        
        cached = self._revert_cache.get(cache_key)
        if cached is not None:
            return cached[:limit]
        
        repo_path = self._get_repo_path(repo_id)
        index_path = repo_path / "reverts" / "index.json.gz"
        
        index = self._read_json_gz(index_path)
        if not index:
            return []
        
        revert_commits = index.get("by_file", {}).get(file_path, [])
        
        reverts = []
        for commit in revert_commits[:limit]:
            detail_path = repo_path / "reverts" / f"{commit[:12]}.json"
            detail = self._read_json(detail_path)
            if detail:
                reverts.append(detail)
        
        # Sort by timestamp descending
        reverts.sort(key=lambda r: r.get("timestamp", ""), reverse=True)
        
        self._revert_cache.set(cache_key, reverts, ttl_seconds=1800)
        return reverts[:limit]
    
    async def get_reverts_for_symbol(
        self,
        repo_id: str,
        symbol_name: str,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """Get all reverts affecting a symbol."""
        cache_key = f"{repo_id}:symbol:{symbol_name}"
        
        cached = self._revert_cache.get(cache_key)
        if cached is not None:
            return cached[:limit]
        
        repo_path = self._get_repo_path(repo_id)
        index_path = repo_path / "reverts" / "index.json.gz"
        
        index = self._read_json_gz(index_path)
        if not index:
            return []
        
        # Search for symbol (supports partial matching)
        matching_commits = set()
        for sym, commits in index.get("by_symbol", {}).items():
            if symbol_name.lower() in sym.lower():
                matching_commits.update(commits)
        
        reverts = []
        for commit in list(matching_commits)[:limit]:
            detail_path = repo_path / "reverts" / f"{commit[:12]}.json"
            detail = self._read_json(detail_path)
            if detail:
                reverts.append(detail)
        
        reverts.sort(key=lambda r: r.get("timestamp", ""), reverse=True)
        
        self._revert_cache.set(cache_key, reverts, ttl_seconds=1800)
        return reverts[:limit]
    
    async def mark_revert_of_revert(
        self,
        repo_id: str,
        original_revert: str,
        rerevert_commit: str
    ) -> bool:
        """Mark that a revert was itself reverted."""
        repo_path = self._get_repo_path(repo_id)
        detail_path = repo_path / "reverts" / f"{original_revert[:12]}.json"
        
        detail = self._read_json(detail_path)
        if not detail:
            return False
        
        detail["was_rerevereted"] = True
        detail["rerevert_commit"] = rerevert_commit
        
        self._write_json(detail_path, detail)
        self._revert_cache.clear()  # Clear cache since state changed
        
        return True
    
    # ============== Oscillation Storage ==============
    
    async def save_oscillation_metrics(
        self,
        repo_id: str,
        file_metrics: Dict[str, Dict[str, Any]],
        symbol_metrics: Dict[str, Dict[str, Any]]
    ) -> bool:
        """Save computed oscillation metrics."""
        repo_path = self._get_repo_path(repo_id)
        osc_path = repo_path / "oscillation"
        
        self._write_json_gz(osc_path / "files.json.gz", file_metrics)
        self._write_json_gz(osc_path / "symbols.json.gz", symbol_metrics)
        
        # Update metadata
        meta_path = repo_path / "metadata.json"
        meta = self._read_json(meta_path) or {}
        meta["oscillation_updated"] = datetime.now(timezone.utc).isoformat()
        self._write_json(meta_path, meta)
        
        # Invalidate caches
        self._oscillation_cache.clear()
        
        return True
    
    async def get_file_oscillation(
        self,
        repo_id: str,
        file_path: str
    ) -> Optional[Dict[str, Any]]:
        """Get oscillation metrics for a file."""
        cache_key = f"{repo_id}:file:{file_path}"
        
        cached = self._oscillation_cache.get(cache_key)
        if cached is not None:
            return cached
        
        repo_path = self._get_repo_path(repo_id)
        metrics = self._read_json_gz(repo_path / "oscillation" / "files.json.gz")
        
        if not metrics:
            return None
        
        result = metrics.get(file_path)
        if result:
            self._oscillation_cache.set(cache_key, result, ttl_seconds=3600)
        
        return result
    
    async def get_symbol_oscillation(
        self,
        repo_id: str,
        symbol_name: str
    ) -> Optional[Dict[str, Any]]:
        """Get oscillation metrics for a symbol."""
        cache_key = f"{repo_id}:symbol:{symbol_name}"
        
        cached = self._oscillation_cache.get(cache_key)
        if cached is not None:
            return cached
        
        repo_path = self._get_repo_path(repo_id)
        metrics = self._read_json_gz(repo_path / "oscillation" / "symbols.json.gz")
        
        if not metrics:
            return None
        
        # Fuzzy match
        for sym, data in metrics.items():
            if symbol_name.lower() in sym.lower():
                self._oscillation_cache.set(cache_key, data, ttl_seconds=3600)
                return data
        
        return None
    
    async def get_high_oscillation_items(
        self,
        repo_id: str,
        threshold: float = 0.5,
        item_type: str = "both"  # "files", "symbols", or "both"
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Get all items with oscillation above threshold."""
        repo_path = self._get_repo_path(repo_id)
        result = {"files": [], "symbols": []}
        
        if item_type in ("files", "both"):
            file_metrics = self._read_json_gz(repo_path / "oscillation" / "files.json.gz") or {}
            result["files"] = [
                {"path": path, **data}
                for path, data in file_metrics.items()
                if data.get("oscillation_index", 0) >= threshold
            ]
            result["files"].sort(key=lambda x: x.get("oscillation_index", 0), reverse=True)
        
        if item_type in ("symbols", "both"):
            symbol_metrics = self._read_json_gz(repo_path / "oscillation" / "symbols.json.gz") or {}
            result["symbols"] = [
                {"name": name, **data}
                for name, data in symbol_metrics.items()
                if data.get("oscillation_index", 0) >= threshold
            ]
            result["symbols"].sort(key=lambda x: x.get("oscillation_index", 0), reverse=True)
        
        return result
    
    # ============== Structural Hash Storage ==============
    
    async def save_structural_hash(
        self,
        repo_id: str,
        file_path: str,
        commit_hash: str,
        symbol_hashes: Dict[str, str],
        was_reverted: bool = False,
        revert_reason: Optional[str] = None
    ) -> bool:
        """Save structural hashes for a file at a commit."""
        repo_path = self._get_repo_path(repo_id)
        hash_path = repo_path / "structural_hashes" / f"{self._hash_key(file_path)}.json.gz"
        
        data = self._read_json_gz(hash_path) or {"file_path": file_path, "commits": {}}
        
        data["commits"][commit_hash] = {
            "symbol_hashes": symbol_hashes,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "was_reverted": was_reverted,
            "revert_reason": revert_reason
        }
        
        self._write_json_gz(hash_path, data)
        
        # Update cache
        cache_key = f"{repo_id}:struct:{file_path}"
        self._structural_hash_cache.invalidate(cache_key)
        
        return True
    
    async def find_matching_reverted_hash(
        self,
        repo_id: str,
        file_path: str,
        symbol_hash: str
    ) -> Optional[Dict[str, Any]]:
        """Find if a structural hash matches a previously reverted commit."""
        cache_key = f"{repo_id}:struct:{file_path}"
        
        cached = self._structural_hash_cache.get(cache_key)
        if cached is None:
            repo_path = self._get_repo_path(repo_id)
            hash_path = repo_path / "structural_hashes" / f"{self._hash_key(file_path)}.json.gz"
            cached = self._read_json_gz(hash_path) or {"commits": {}}
            self._structural_hash_cache.set(cache_key, cached, ttl_seconds=3600)
        
        # Search for matching reverted hash
        for commit_hash, commit_data in cached.get("commits", {}).items():
            if not commit_data.get("was_reverted"):
                continue
            
            for sym_name, sym_hash in commit_data.get("symbol_hashes", {}).items():
                if sym_hash == symbol_hash:
                    return {
                        "commit": commit_hash,
                        "symbol": sym_name,
                        "reason": commit_data.get("revert_reason"),
                        "timestamp": commit_data.get("timestamp")
                    }
        
        return None
    
    # ============== Risk Cache ==============
    
    async def cache_risk_assessment(
        self,
        repo_id: str,
        cache_key: str,
        assessment: Dict[str, Any],
        ttl_seconds: int = 1800
    ) -> bool:
        """Cache a risk assessment result."""
        self._risk_cache.set(f"{repo_id}:{cache_key}", assessment, ttl_seconds)
        return True
    
    async def get_cached_risk_assessment(
        self,
        repo_id: str,
        cache_key: str
    ) -> Optional[Dict[str, Any]]:
        """Get a cached risk assessment."""
        return self._risk_cache.get(f"{repo_id}:{cache_key}")
    
    # ============== Metadata ==============
    
    async def get_last_analysis_state(
        self,
        repo_id: str
    ) -> Optional[Dict[str, Any]]:
        """Get the last analysis state for incremental updates."""
        repo_path = self._get_repo_path(repo_id)
        return self._read_json(repo_path / "metadata.json")
    
    async def save_analysis_state(
        self,
        repo_id: str,
        last_commit: str,
        commits_analyzed: int,
        reverts_found: int,
        oscillating_files: int,
        oscillating_symbols: int
    ) -> bool:
        """Save the analysis state."""
        repo_path = self._get_repo_path(repo_id)
        
        state = {
            "last_commit": last_commit,
            "last_analysis": datetime.now(timezone.utc).isoformat(),
            "commits_analyzed": commits_analyzed,
            "reverts_found": reverts_found,
            "oscillating_files": oscillating_files,
            "oscillating_symbols": oscillating_symbols
        }
        
        self._write_json(repo_path / "metadata.json", state)
        return True
    
    # ============== Cleanup ==============
    
    async def cleanup_old_data(
        self,
        repo_id: str,
        max_age_days: int = 180
    ):
        """Clean up old cached data."""
        # For V1, just clear in-memory caches
        self._revert_cache.clear()
        self._oscillation_cache.clear()
        self._structural_hash_cache.clear()
        self._risk_cache.clear()