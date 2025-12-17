"""
Structural Hasher - Computes normalized structural hashes for code.

Used for zombie pattern detection by comparing the structural
signature of proposed changes against previously reverted code.
"""
import hashlib
import re
from typing import Optional, Dict, Any
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass
class StructuralSignature:
    """Structural signature of code for comparison."""
    structural_hash: str
    symbol_id: str
    file_path: str
    commit_hash: str
    timestamp: datetime
    normalized_content: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "structural_hash": self.structural_hash,
            "symbol_id": self.symbol_id,
            "file_path": self.file_path,
            "commit_hash": self.commit_hash,
            "timestamp": self.timestamp.isoformat(),
            "normalized_content": self.normalized_content
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StructuralSignature":
        timestamp = data.get("timestamp")
        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp)
        elif timestamp is None:
            timestamp = datetime.now(timezone.utc)
            
        return cls(
            structural_hash=data.get("structural_hash", ""),
            symbol_id=data.get("symbol_id", ""),
            file_path=data.get("file_path", ""),
            commit_hash=data.get("commit_hash", ""),
            timestamp=timestamp,
            normalized_content=data.get("normalized_content", "")
        )


class StructuralHasher:
    """
    Computes structural hashes for code content.
    
    The structural hash is designed to:
    - Ignore whitespace and formatting differences
    - Ignore comments and docstrings
    - Detect semantically equivalent code
    - Enable zombie pattern detection
    """
    
    def __init__(self):
        # Patterns for normalization
        self._comment_patterns = [
            re.compile(r'#.*$', re.MULTILINE),  # Python single-line comments
            re.compile(r'//.*$', re.MULTILINE),  # C-style single-line comments
            re.compile(r'/\*.*?\*/', re.DOTALL),  # C-style multi-line comments
        ]
        self._docstring_patterns = [
            re.compile(r'"""[\s\S]*?"""'),  # Triple double-quote docstrings
            re.compile(r"'''[\s\S]*?'''"),  # Triple single-quote docstrings
        ]
    
    def compute_hash(
        self, 
        content: str, 
        normalize: bool = True
    ) -> str:
        """
        Compute a structural hash of code content.
        
        Args:
            content: The code content to hash
            normalize: Whether to normalize whitespace/comments
            
        Returns:
            A 32-character hex hash string
        """
        if normalize:
            content = self.normalize(content)
        
        return hashlib.sha256(content.encode()).hexdigest()[:32]
    
    def normalize(self, content: str) -> str:
        """
        Normalize code content for structural comparison.
        
        Removes:
        - Comments (single and multi-line)
        - Docstrings
        - Extra whitespace
        
        Args:
            content: Raw code content
            
        Returns:
            Normalized content string
        """
        # Remove docstrings first (before comments, as they might contain #)
        for pattern in self._docstring_patterns:
            content = pattern.sub('', content)
        
        # Remove comments
        for pattern in self._comment_patterns:
            content = pattern.sub('', content)
        
        # Normalize whitespace
        content = re.sub(r'\s+', ' ', content.strip())
        
        return content
    
    def create_signature(
        self,
        content: str,
        symbol_id: str,
        file_path: str,
        commit_hash: str,
        normalize: bool = True
    ) -> StructuralSignature:
        """
        Create a complete structural signature for code.
        
        Args:
            content: The code content
            symbol_id: SCIP symbol ID
            file_path: File path
            commit_hash: Git commit hash
            normalize: Whether to normalize content
            
        Returns:
            StructuralSignature with hash and metadata
        """
        normalized = self.normalize(content) if normalize else content
        structural_hash = self.compute_hash(content, normalize=normalize)
        
        return StructuralSignature(
            structural_hash=structural_hash,
            symbol_id=symbol_id,
            file_path=file_path,
            commit_hash=commit_hash,
            timestamp=datetime.now(timezone.utc),
            normalized_content=normalized[:500]  # Store first 500 chars for debugging
        )
    
    def compare(
        self, 
        content1: str, 
        content2: str, 
        normalize: bool = True
    ) -> bool:
        """
        Compare two code snippets for structural equivalence.
        
        Args:
            content1: First code snippet
            content2: Second code snippet
            normalize: Whether to normalize before comparison
            
        Returns:
            True if structurally equivalent
        """
        hash1 = self.compute_hash(content1, normalize=normalize)
        hash2 = self.compute_hash(content2, normalize=normalize)
        return hash1 == hash2
    
    def compute_similarity(self, content1: str, content2: str) -> float:
        """
        Compute similarity between two pieces of code.
        
        Returns a value between 0.0 (completely different) and 1.0 (identical).
        """
        if not content1 or not content2:
            return 0.0
        
        # Normalize both
        norm1 = self.normalize(content1)
        norm2 = self.normalize(content2)
        
        if not norm1 or not norm2:
            return 0.0
        
        # Use token-based Jaccard similarity
        tokens1 = set(norm1.split())
        tokens2 = set(norm2.split())
        
        if not tokens1 or not tokens2:
            return 0.0
        
        intersection = tokens1 & tokens2
        union = tokens1 | tokens2
        
        jaccard = len(intersection) / len(union) if union else 0.0
        
        # Also compute containment (for when one is subset of other)
        containment1 = len(intersection) / len(tokens1) if tokens1 else 0.0
        containment2 = len(intersection) / len(tokens2) if tokens2 else 0.0
        
        # Use the maximum of Jaccard and containment
        # This catches cases where new code is a subset of old code
        return max(jaccard, containment1 * 0.8, containment2 * 0.8)
    
    
    def extract_added_lines_hash(self, diff_content: str) -> str:
        """
        Compute hash of just the added lines from a diff.
        
        Args:
            diff_content: Unified diff content
            
        Returns:
            Hash of added lines only
        """
        added_lines = []
        for line in diff_content.split('\n'):
            if line.startswith('+') and not line.startswith('+++'):
                added_lines.append(line[1:])  # Remove the + prefix
        
        added_content = '\n'.join(added_lines)
        return self.compute_hash(added_content, normalize=True)
    
    def extract_removed_lines_hash(self, diff_content: str) -> str:
        """
        Compute hash of just the removed lines from a diff.
        
        Args:
            diff_content: Unified diff content
            
        Returns:
            Hash of removed lines only
        """
        removed_lines = []
        for line in diff_content.split('\n'):
            if line.startswith('-') and not line.startswith('---'):
                removed_lines.append(line[1:])  # Remove the - prefix
        
        removed_content = '\n'.join(removed_lines)
        return self.compute_hash(removed_content, normalize=True)