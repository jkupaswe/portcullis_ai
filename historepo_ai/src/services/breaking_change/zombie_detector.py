"""
Zombie Code Detection - Normalized Structural Hashing.

Detects when code that was previously reverted is being reintroduced.
Uses normalized content hashing to avoid false positives from formatting changes.
"""
import hashlib
import re
from typing import Dict, Optional, Any
from dataclasses import dataclass


@dataclass
class ZombieMatch:
    """A match between current code and previously reverted code."""
    structural_hash: str
    original_revert_commit: str
    revert_reason: str
    similarity: float  # 1.0 for exact hash match


class ZombieDetector:
    """
    Detects zombie code using normalized content hashing.
    
    Algorithm:
    1. Extract symbol body text
    2. Normalize: strip comments, docstrings, whitespace
    3. Compute SHA256(normalized_text)
    4. Check against reverted hashes index
    
    This catches exact logic reintroduction while ignoring formatting.
    """
    
    def __init__(self, sentinel_store=None):
        self.store = sentinel_store
        # In-memory cache of reverted hashes: hash -> {commit, reason}
        self._reverted_hashes: Dict[str, Dict[str, Any]] = {}
    
    def normalize_content(self, content: str) -> str:
        """
        Normalize code content for structural comparison.
        
        Removes:
        - Single-line comments (# ...)
        - Multi-line docstrings (''' or \""")
        - All whitespace variations
        
        Preserves:
        - Actual code structure
        - String literals (non-docstring)
        """
        if not content:
            return ""
        
        # Step 1: Remove docstrings (triple-quoted strings at start of blocks)
        # Match ''' or """ that appear to be docstrings
        content = re.sub(r'^\s*"""[\s\S]*?"""', '', content, flags=re.MULTILINE)
        content = re.sub(r"^\s*'''[\s\S]*?'''", '', content, flags=re.MULTILINE)
        
        # Also remove inline docstrings
        content = re.sub(r'"""[\s\S]*?"""', '""', content)
        content = re.sub(r"'''[\s\S]*?'''", "''", content)
        
        # Step 2: Remove inline comments (# to end of line)
        # Be careful not to remove # inside strings
        lines = []
        in_string = False
        string_char = None
        
        for line in content.split('\n'):
            result = []
            i = 0
            while i < len(line):
                char = line[i]
                
                if in_string:
                    result.append(char)
                    if char == string_char and (i == 0 or line[i-1] != '\\'):
                        in_string = False
                elif char in '"\'':
                    result.append(char)
                    in_string = True
                    string_char = char
                elif char == '#':
                    # Comment starts - skip rest of line
                    break
                else:
                    result.append(char)
                i += 1
            
            lines.append(''.join(result))
        
        content = '\n'.join(lines)
        
        # Step 3: Normalize whitespace
        # Replace all whitespace sequences with single space
        content = re.sub(r'\s+', ' ', content)
        
        # Step 4: Strip and lowercase for consistency
        content = content.strip().lower()
        
        return content
    
    def compute_structural_hash(self, content: str) -> str:
        """
        Compute normalized structural hash of code content.
        
        Returns:
            32-character hex hash (SHA256 truncated)
        """
        normalized = self.normalize_content(content)
        if not normalized:
            return ""
        
        return hashlib.sha256(normalized.encode('utf-8')).hexdigest()[:32]
    
    def register_reverted_hash(
        self,
        structural_hash: str,
        revert_commit: str,
        reason: str,
        symbol_id: str = "",
        file_path: str = ""
    ):
        """
        Register a hash from reverted code for future zombie detection.
        
        Called when processing revert commits.
        """
        if not structural_hash:
            return
        
        self._reverted_hashes[structural_hash] = {
            "revert_commit": revert_commit,
            "reason": reason,
            "symbol_id": symbol_id,
            "file_path": file_path
        }
    
    def check_zombie(self, content: str) -> Optional[ZombieMatch]:
        """
        Check if content matches previously reverted code.
        
        Args:
            content: The code content to check
            
        Returns:
            ZombieMatch if this is zombie code, None otherwise
        """
        if not content:
            return None
        
        current_hash = self.compute_structural_hash(content)
        if not current_hash:
            return None
        
        if current_hash in self._reverted_hashes:
            match_data = self._reverted_hashes[current_hash]
            return ZombieMatch(
                structural_hash=current_hash,
                original_revert_commit=match_data["revert_commit"],
                revert_reason=match_data["reason"],
                similarity=1.0  # Exact match
            )
        
        return None
    
    async def load_reverted_hashes(self, repo_id: str):
        """Load reverted hashes from storage."""
        if not self.store:
            return
        
        # Load from sentinel store if available
        try:
            stored = await self.store.get_all_reverted_hashes(repo_id)
            for entry in stored:
                self._reverted_hashes[entry["hash"]] = {
                    "revert_commit": entry["commit"],
                    "reason": entry.get("reason", ""),
                    "symbol_id": entry.get("symbol_id", ""),
                    "file_path": entry.get("file_path", "")
                }
        except (AttributeError, Exception):
            # Store doesn't have this method yet or other error
            pass
    
    async def persist_reverted_hash(
        self,
        repo_id: str,
        structural_hash: str,
        revert_commit: str,
        reason: str,
        symbol_id: str = "",
        file_path: str = ""
    ):
        """Persist a reverted hash to storage."""
        self.register_reverted_hash(
            structural_hash, revert_commit, reason, symbol_id, file_path
        )
        
        if self.store:
            try:
                await self.store.save_reverted_hash(
                    repo_id=repo_id,
                    structural_hash=structural_hash,
                    revert_commit=revert_commit,
                    reason=reason,
                    symbol_id=symbol_id,
                    file_path=file_path
                )
            except (AttributeError, Exception):
                # Store doesn't have this method yet
                pass
    
    def get_registered_hash_count(self) -> int:
        """Get count of registered reverted hashes."""
        return len(self._reverted_hashes)
    
    def clear(self):
        """Clear all cached reverted hashes."""
        self._reverted_hashes.clear()