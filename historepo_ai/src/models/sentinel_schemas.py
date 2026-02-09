"""
Living Legend Protocol - Temporal Risk Detection Models.

These models capture the sequential knowledge needed to detect
risky changes based on historical patterns, reverts, and oscillations.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional, Any, Tuple
import re
import hashlib


class RiskLevel(Enum):
    """Risk level for a proposed change."""
    CRITICAL = "critical"  # Matches a reverted pattern
    HIGH = "high"          # High oscillation or recent revert
    MEDIUM = "medium"      # Moderate churn or instability
    LOW = "low"            # Some history but stable
    NONE = "none"          # New or stable code


class ChangeClassification(Enum):
    """Classification of change type (from Commit Cruncher logic)."""
    ADD = "add"
    DELETE = "delete"
    MODIFY = "modify"
    MOVE = "move"
    RENAME = "rename"
    FIND_REPLACE = "find_replace"
    DOCUMENTATION = "documentation"
    WHITESPACE = "whitespace"


class RevertType(Enum):
    """Type of revert detected."""
    EXPLICIT = "explicit"      # git revert command used
    IMPLICIT = "implicit"      # Manual reversion of changes
    PARTIAL = "partial"        # Some changes reverted
    REVERT_OF_REVERT = "revert_of_revert"  # Re-applying reverted change


@dataclass
class RevertEvent:
    """Records a revert event in the repository history."""
    revert_commit: str           # The commit that performs the revert
    target_commit: str           # The commit being reverted
    revert_type: RevertType
    timestamp: datetime
    author: str
    reason: str                  # Extracted/summarized reason
    affected_symbols: List[str]  # SCIP IDs of affected symbols
    affected_files: List[str]
    
    # For implicit reverts
    similarity_score: float = 1.0  # How similar the inversion is

    # Per-file change types: file_path -> change_type (A/M/D/R)
    # Enriched for Chesterton's Fence Signal 3 (deletion-attempted-and-reverted)
    affected_file_changes: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "revert_commit": self.revert_commit,
            "target_commit": self.target_commit,
            "revert_type": self.revert_type.value,
            "timestamp": self.timestamp.isoformat(),
            "author": self.author,
            "reason": self.reason,
            "affected_symbols": self.affected_symbols,
            "affected_files": self.affected_files,
            "similarity_score": self.similarity_score,
            "affected_file_changes": self.affected_file_changes,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RevertEvent":
        return cls(
            revert_commit=data["revert_commit"],
            target_commit=data["target_commit"],
            revert_type=RevertType(data["revert_type"]),
            timestamp=datetime.fromisoformat(data["timestamp"]),
            author=data["author"],
            reason=data["reason"],
            affected_symbols=data.get("affected_symbols", []),
            affected_files=data.get("affected_files", []),
            similarity_score=data.get("similarity_score", 1.0),
            affected_file_changes=data.get("affected_file_changes", {}),
        )


@dataclass
class SymbolEvent:
    """Records a change event for a specific symbol."""
    symbol_id: str              # SCIP symbol ID
    commit_hash: str
    timestamp: datetime
    change_type: ChangeClassification
    structural_hash: str        # Hash of normalized AST structure
    author: str
    message_summary: str        # Compressed commit message
    
    # Metrics
    lines_added: int = 0
    lines_removed: int = 0
    complexity_delta: int = 0   # Change in cyclomatic complexity
    
    # Linkage
    was_reverted: bool = False
    reverted_by: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol_id": self.symbol_id,
            "commit_hash": self.commit_hash,
            "timestamp": self.timestamp.isoformat(),
            "change_type": self.change_type.value,
            "structural_hash": self.structural_hash,
            "author": self.author,
            "message_summary": self.message_summary,
            "lines_added": self.lines_added,
            "lines_removed": self.lines_removed,
            "complexity_delta": self.complexity_delta,
            "was_reverted": self.was_reverted,
            "reverted_by": self.reverted_by
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SymbolEvent":
        return cls(
            symbol_id=data["symbol_id"],
            commit_hash=data["commit_hash"],
            timestamp=datetime.fromisoformat(data["timestamp"]),
            change_type=ChangeClassification(data["change_type"]),
            structural_hash=data["structural_hash"],
            author=data["author"],
            message_summary=data["message_summary"],
            lines_added=data.get("lines_added", 0),
            lines_removed=data.get("lines_removed", 0),
            complexity_delta=data.get("complexity_delta", 0),
            was_reverted=data.get("was_reverted", False),
            reverted_by=data.get("reverted_by")
        )


@dataclass
class OscillationMetrics:
    """Oscillation (flapping) metrics for a symbol."""
    symbol_id: str
    oscillation_index: float    # 0.0 to 1.0+
    change_count: int           # Number of changes in window
    distinct_authors: int       # Number of different authors
    revert_count: int           # Number of reverts
    last_change: datetime
    window_days: int            # Analysis window
    
    # Trend indicators
    is_flapping: bool = False
    is_contentious: bool = False  # Multiple authors fighting
    friction_churn: float = 0.0   # Rework on recent code
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol_id": self.symbol_id,
            "oscillation_index": self.oscillation_index,
            "change_count": self.change_count,
            "distinct_authors": self.distinct_authors,
            "revert_count": self.revert_count,
            "last_change": self.last_change.isoformat(),
            "window_days": self.window_days,
            "is_flapping": self.is_flapping,
            "is_contentious": self.is_contentious,
            "friction_churn": self.friction_churn
        }


@dataclass
class RiskAssessment:
    """Complete risk assessment for a proposed change."""
    risk_level: RiskLevel
    risk_score: float           # 0.0 to 1.0
    
    # Contributing factors
    oscillation_risk: float = 0.0
    revert_risk: float = 0.0
    churn_risk: float = 0.0
    graph_centrality_risk: float = 0.0
    
    # Evidence
    matching_reverts: List[RevertEvent] = field(default_factory=list)
    oscillation_metrics: Optional[OscillationMetrics] = None
    zombie_pattern: bool = False  # Re-introducing reverted logic
    
    # Warnings and recommendations
    warnings: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)
    
    # Context from graph
    dependent_count: int = 0
    is_hotspot: bool = False
    
    # LLM-generated insight
    insight: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "risk_level": self.risk_level.value,
            "risk_score": self.risk_score,
            "oscillation_risk": self.oscillation_risk,
            "revert_risk": self.revert_risk,
            "churn_risk": self.churn_risk,
            "graph_centrality_risk": self.graph_centrality_risk,
            "matching_reverts": [r.to_dict() for r in self.matching_reverts],
            "oscillation_metrics": self.oscillation_metrics.to_dict() if self.oscillation_metrics else None,
            "zombie_pattern": self.zombie_pattern,
            "warnings": self.warnings,
            "recommendations": self.recommendations,
            "dependent_count": self.dependent_count,
            "is_hotspot": self.is_hotspot,
            "insight": self.insight
        }


@dataclass
class StructuralSignature:
    """Structural signature of code for zombie detection."""
    structural_hash: str        # Normalized AST hash
    symbol_id: str
    file_path: str
    commit_hash: str
    timestamp: datetime
    
    # For matching
    normalized_content: str = ""  # Whitespace-normalized code
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "structural_hash": self.structural_hash,
            "symbol_id": self.symbol_id,
            "file_path": self.file_path,
            "commit_hash": self.commit_hash,
            "timestamp": self.timestamp.isoformat(),
            "normalized_content": self.normalized_content
        }


def compute_structural_hash(content: str, normalize: bool = True) -> str:
    """
    Compute a structural hash of code content.
    
    This normalizes whitespace and optionally removes comments
    to detect semantically equivalent code.
    """
    if normalize:
        # Remove single-line comments (Python style) - must do BEFORE whitespace normalization
        content = re.sub(r'#.*$', '', content, flags=re.MULTILINE)
        
        # Remove docstrings (triple-quoted strings) - must do BEFORE whitespace normalization
        content = re.sub(r'"""[\s\S]*?"""', '', content)
        content = re.sub(r"'''[\s\S]*?'''", '', content)
        
        # Remove extra whitespace and normalize
        content = re.sub(r'\s+', ' ', content.strip())
    
    return hashlib.sha256(content.encode()).hexdigest()[:32]