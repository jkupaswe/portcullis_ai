"""
Abstract base class for storage implementations.
This allows easy swapping from JSON → SQLite → PostgreSQL in the future.
"""
from abc import ABC, abstractmethod
from typing import Optional, List, Dict, Any
from datetime import datetime


class BaseStore(ABC):
    """Abstract storage interface for easy future migration."""
    
    @abstractmethod
    async def save_legend(self, repo_id: str, file_path: str, legend_data: Dict[str, Any]) -> None:
        """Save a file's living legend."""
        pass
    
    @abstractmethod
    async def get_legend(self, repo_id: str, file_path: str) -> Optional[Dict[str, Any]]:
        """Retrieve a file's living legend."""
        pass
    
    @abstractmethod
    async def save_epoch_summary(
        self, 
        repo_id: str, 
        file_path: str, 
        epoch_id: str,
        summary: str,
        commit_range: tuple
    ) -> None:
        """Save an epoch summary for a file."""
        pass
    
    @abstractmethod
    async def get_epoch_summaries(self, repo_id: str, file_path: str) -> List[Dict[str, Any]]:
        """Get all epoch summaries for a file."""
        pass
    
    @abstractmethod
    async def save_coupling_graph(self, repo_id: str, graph_data: Dict[str, Any]) -> None:
        """Save the temporal coupling graph."""
        pass
    
    @abstractmethod
    async def get_coupling_graph(self, repo_id: str) -> Optional[Dict[str, Any]]:
        """Get the temporal coupling graph."""
        pass
    
    @abstractmethod
    async def get_last_processed_commit(self, repo_id: str) -> Optional[str]:
        """Get the last processed commit hash for incremental updates."""
        pass
    
    @abstractmethod
    async def set_last_processed_commit(self, repo_id: str, commit_hash: str) -> None:
        """Set the last processed commit hash."""
        pass