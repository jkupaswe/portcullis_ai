"""
JSON file-based storage for MVP.
Easy to inspect, debug, and migrate to a proper database later.

Storage structure:
.historepo/
├── {repo_hash}/
│   ├── metadata.json           # Repo info, last processed commit
│   ├── coupling_graph.json     # Temporal coupling data
│   └── legends/
│       ├── src_main.py.json    # Legend for src/main.py
│       └── ...
"""
import os
import sys
import json
import hashlib
import asyncio
from pathlib import Path
from typing import Optional, List, Dict, Any
from datetime import datetime
from .base_store import BaseStore


class JSONStore(BaseStore):
    """JSON file-based storage implementation."""
    
    def __init__(self, base_path: Optional[str] = None):
        """
        Initialize JSON store.
        
        Args:
            base_path: Base directory for storage. Defaults to ~/.historepo
        """
        if base_path:
            self.base_path = Path(base_path)
        else:
            self.base_path = Path.home() / ".historepo"
        
        self.base_path.mkdir(parents=True, exist_ok=True)
        self._locks: Dict[str, asyncio.Lock] = {}
    
    def _get_lock(self, key: str) -> asyncio.Lock:
        """Get or create a lock for a specific key."""
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
        return self._locks[key]
    
    def _get_repo_hash(self, repo_id: str) -> str:
        """Create a safe directory name from repo path."""
        return hashlib.sha256(repo_id.encode()).hexdigest()[:16]
    
    def _get_repo_dir(self, repo_id: str) -> Path:
        """Get the storage directory for a repository."""
        repo_hash = self._get_repo_hash(repo_id)
        repo_dir = self.base_path / repo_hash
        repo_dir.mkdir(parents=True, exist_ok=True)
        return repo_dir
    
    def _get_legends_dir(self, repo_id: str) -> Path:
        """Get the legends directory for a repository."""
        legends_dir = self._get_repo_dir(repo_id) / "legends"
        legends_dir.mkdir(parents=True, exist_ok=True)
        return legends_dir
    
    def _file_path_to_filename(self, file_path: str) -> str:
        """Convert a file path to a safe filename."""
        # Replace path separators with underscores
        safe_name = file_path.replace("/", "_").replace("\\", "_")
        return f"{safe_name}.json"
    
    async def _read_json(self, path: Path) -> Optional[Dict[str, Any]]:
        """Read JSON from a file."""
        if not path.exists():
            return None
        try:
            async with self._get_lock(str(path)):
                return json.loads(path.read_text())
        except json.JSONDecodeError as e:
            print(f"[JSONStore] Corrupted JSON at {path}, removing: {e}", file=sys.stderr)
            try:
                path.unlink()  # Delete corrupted file
            except Exception as unlink_err:
                print(f"[JSONStore] Failed to delete corrupted file {path}: {unlink_err}", file=sys.stderr)
            return None
        except IOError as e:
            print(f"[JSONStore] IO error reading {path}: {e}", file=sys.stderr)
            return None
    
    async def _write_json(self, path: Path, data: Dict[str, Any]) -> None:
        """Write JSON to a file."""
        async with self._get_lock(str(path)):
            path.write_text(json.dumps(data, indent=2, default=str))
    
    async def save_legend(self, repo_id: str, file_path: str, legend_data: Dict[str, Any]) -> None:
        """Save a file's living legend."""
        legends_dir = self._get_legends_dir(repo_id)
        filename = self._file_path_to_filename(file_path)
        legend_path = legends_dir / filename
        
        # Add metadata
        legend_data["_meta"] = {
            "file_path": file_path,
            "updated_at": datetime.utcnow().isoformat(),
            "repo_id": repo_id
        }
        
        await self._write_json(legend_path, legend_data)
    
    async def get_legend(self, repo_id: str, file_path: str) -> Optional[Dict[str, Any]]:
        """Retrieve a file's living legend."""
        legends_dir = self._get_legends_dir(repo_id)
        filename = self._file_path_to_filename(file_path)
        legend_path = legends_dir / filename
        
        return await self._read_json(legend_path)
    
    async def save_epoch_summary(
        self,
        repo_id: str,
        file_path: str,
        epoch_id: str,
        summary: str,
        commit_range: tuple
    ) -> None:
        """Save an epoch summary for a file."""
        legend = await self.get_legend(repo_id, file_path) or {"epochs": []}
        
        # Check if epoch already exists
        existing_epochs = legend.get("epochs", [])
        epoch_exists = any(e.get("epoch_id") == epoch_id for e in existing_epochs)
        
        if not epoch_exists:
            existing_epochs.append({
                "epoch_id": epoch_id,
                "summary": summary,
                "start_commit": commit_range[0],
                "end_commit": commit_range[1],
                "created_at": datetime.utcnow().isoformat()
            })
            legend["epochs"] = existing_epochs
            await self.save_legend(repo_id, file_path, legend)
    
    async def get_epoch_summaries(self, repo_id: str, file_path: str) -> List[Dict[str, Any]]:
        """Get all epoch summaries for a file."""
        legend = await self.get_legend(repo_id, file_path)
        if not legend:
            return []
        return legend.get("epochs", [])
    
    async def save_coupling_graph(self, repo_id: str, graph_data: Dict[str, Any]) -> None:
        """Save the temporal coupling graph."""
        repo_dir = self._get_repo_dir(repo_id)
        graph_path = repo_dir / "coupling_graph.json"
        
        graph_data["_meta"] = {
            "updated_at": datetime.utcnow().isoformat(),
            "repo_id": repo_id
        }
        
        await self._write_json(graph_path, graph_data)
    
    async def get_coupling_graph(self, repo_id: str) -> Optional[Dict[str, Any]]:
        """Get the temporal coupling graph."""
        repo_dir = self._get_repo_dir(repo_id)
        graph_path = repo_dir / "coupling_graph.json"
        
        return await self._read_json(graph_path)
    
    async def get_last_processed_commit(self, repo_id: str) -> Optional[str]:
        """Get the last processed commit hash."""
        repo_dir = self._get_repo_dir(repo_id)
        metadata_path = repo_dir / "metadata.json"
        
        metadata = await self._read_json(metadata_path)
        if metadata:
            return metadata.get("last_processed_commit")
        return None
    
    async def set_last_processed_commit(self, repo_id: str, commit_hash: str) -> None:
        """Set the last processed commit hash."""
        repo_dir = self._get_repo_dir(repo_id)
        metadata_path = repo_dir / "metadata.json"
        
        metadata = await self._read_json(metadata_path) or {}
        metadata["last_processed_commit"] = commit_hash
        metadata["updated_at"] = datetime.utcnow().isoformat()
        
        await self._write_json(metadata_path, metadata)
    
    async def list_all_legends(self, repo_id: str) -> List[str]:
        """List all files that have legends."""
        legends_dir = self._get_legends_dir(repo_id)
        if not legends_dir.exists():
            return []
        
        return [
            f.stem.replace("_", "/").rsplit(".json", 1)[0]
            for f in legends_dir.glob("*.json")
        ]
    
    def get_storage_stats(self, repo_id: str) -> Dict[str, Any]:
        """Get storage statistics for debugging."""
        repo_dir = self._get_repo_dir(repo_id)
        legends_dir = self._get_legends_dir(repo_id)
        
        legend_count = len(list(legends_dir.glob("*.json"))) if legends_dir.exists() else 0
        total_size = sum(f.stat().st_size for f in repo_dir.rglob("*.json"))
        
        return {
            "repo_hash": self._get_repo_hash(repo_id),
            "storage_path": str(repo_dir),
            "legend_count": legend_count,
            "total_size_bytes": total_size,
            "total_size_kb": round(total_size / 1024, 2)
        }