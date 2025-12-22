"""
Data models for Historepo.AI
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Set, Tuple, Any
from enum import Enum
from typing import List, Dict, Any, Optional


class ChangeType(Enum):
    """Type of change to a symbol."""
    CREATED = "created"
    DELETED = "deleted"
    MODIFIED = "modified"
    RENAMED = "renamed"
    MOVED = "moved"
    SIGNATURE_CHANGED = "signature_changed"


class BreakingChangeRisk(Enum):
    """Risk level for breaking changes."""
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class SymbolSnapshot:
    """Snapshot of a symbol at a specific commit."""
    symbol_id: str                    # Unique identifier (SCIP ID)
    name: str                         # Display name
    qualified_name: str               # Full qualified name
    kind: str                         # function, class, variable, etc.
    file_path: str
    line_number: int
    signature: str                    # Type signature
    documentation: str
    visibility: str                   # public, private, protected
    dependencies: List[str]           # Symbols this depends on
    dependents: List[str]             # Symbols that depend on this
    commit_hash: str
    timestamp: datetime


@dataclass
class SymbolChange:
    """Represents a change to a symbol between commits."""
    symbol_id: str
    change_type: ChangeType
    before: Optional[SymbolSnapshot]
    after: Optional[SymbolSnapshot]
    commit_hash: str
    commit_message: str
    author: str
    timestamp: datetime
    
    # Detailed change info
    signature_diff: Optional[str] = None
    breaking_change_risk: BreakingChangeRisk = BreakingChangeRisk.NONE
    affected_dependents: List[str] = field(default_factory=list)
    migration_notes: str = ""


@dataclass
class SymbolTimeline:
    """Complete history of a symbol across commits."""
    symbol_id: str
    current_name: str
    first_seen_commit: str
    last_modified_commit: str
    changes: List[SymbolChange]
    total_modifications: int
    stability_score: float            # 0.0 (volatile) to 1.0 (stable)
    
    # Accumulated insights
    purpose_summary: str = ""         # LLM-generated purpose
    evolution_narrative: str = ""     # Story of how it evolved
    common_change_patterns: List[str] = field(default_factory=list)


@dataclass
class DependencyEdge:
    """A dependency relationship between symbols with resolved names."""
    source_symbol: str                # The symbol that depends (SCIP ID or display name)
    target_symbol: str                # The symbol being depended on (SCIP ID)
    dependency_type: str              # import, call, inheritance, etc.
    first_seen: str                   # Commit where relationship started
    last_seen: str                    # Most recent commit with relationship
    is_active: bool = True
    strength: float = 1.0             # How "strong" the coupling is
    
    # Location context
    source_file: str = ""
    source_range: Tuple[int, int] = (0, 0)  # (start_line, start_col)
    
    # Human-friendly resolved names
    target_display_name: str = ""     # e.g., "SemanticAwareCompressionEngine"
    target_qualified_name: str = ""   # e.g., "engine.semantic_compression_engine.SemanticAwareCompressionEngine"
    target_category: str = ""         # e.g., "class", "function", "method"
    source_display_name: str = ""     # Resolved source name
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "source_symbol": self.source_symbol,
            "target_symbol": self.target_symbol,
            "dependency_type": self.dependency_type,
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
            "is_active": self.is_active,
            "strength": self.strength,
            "source_file": self.source_file,
            "source_range": list(self.source_range),
            "target_display_name": self.target_display_name,
            "target_qualified_name": self.target_qualified_name,
            "target_category": self.target_category,
            "source_display_name": self.source_display_name
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DependencyEdge":
        """Create from dictionary."""
        source_range = data.get("source_range", [0, 0])
        if isinstance(source_range, list):
            source_range = tuple(source_range)
        
        return cls(
            source_symbol=data.get("source_symbol", ""),
            target_symbol=data.get("target_symbol", ""),
            dependency_type=data.get("dependency_type", ""),
            first_seen=data.get("first_seen", ""),
            last_seen=data.get("last_seen", ""),
            is_active=data.get("is_active", True),
            strength=data.get("strength", 1.0),
            source_file=data.get("source_file", ""),
            source_range=source_range,
            target_display_name=data.get("target_display_name", ""),
            target_qualified_name=data.get("target_qualified_name", ""),
            target_category=data.get("target_category", ""),
            source_display_name=data.get("source_display_name", "")
        )

    def to_llm_description(self) -> str:
        """Generate LLM-friendly description of this dependency."""
        source = self.source_display_name or self.source_symbol
        target = self.target_display_name or self.target_symbol
        
        if self.target_category:
            return f"{source} → {self.target_category} `{target}` ({self.dependency_type})"
        return f"{source} → `{target}` ({self.dependency_type})"
    
    def to_llm_detailed_description(self) -> str:
        """Generate detailed LLM-friendly description with context."""
        source = self.source_display_name or self.source_symbol
        target = self.target_display_name or self.target_symbol
        
        parts = []
        
        # Main relationship
        if self.target_category:
            parts.append(f"**{source}** uses {self.target_category} **{target}**")
        else:
            parts.append(f"**{source}** depends on **{target}**")
        
        # Dependency type
        parts.append(f"  - Type: {self.dependency_type}")
        
        # Location context
        if self.source_file:
            location = f"{self.source_file}"
            if self.source_range and self.source_range[0] > 0:
                location += f":{self.source_range[0]}"
            parts.append(f"  - Location: `{location}`")
        
        # Qualified name if available
        if self.target_qualified_name and self.target_qualified_name != target:
            parts.append(f"  - Full path: `{self.target_qualified_name}`")
        
        # Temporal context
        if self.first_seen:
            if self.first_seen == self.last_seen:
                parts.append(f"  - Seen in: commit `{self.first_seen[:8]}`")
            else:
                parts.append(f"  - First seen: `{self.first_seen[:8]}`, Last seen: `{self.last_seen[:8]}`")
        
        # Status
        if not self.is_active:
            parts.append(f"  - ⚠️ **Inactive** (dependency was removed)")
        
        # Strength indicator
        if self.strength != 1.0:
            strength_label = "weak" if self.strength < 0.5 else "moderate" if self.strength < 0.8 else "strong"
            parts.append(f"  - Coupling strength: {strength_label} ({self.strength:.2f})")
        
        return "\n".join(parts)


@dataclass
class DependencyGraph:
    """Dependency graph at a specific commit."""
    commit_hash: str
    edges: List[DependencyEdge]
    nodes: Dict[str, SymbolSnapshot]
    
    # Computed metrics
    hotspots: List[str] = field(default_factory=list)  # High-coupling nodes (display names)
    circular_deps: List[Tuple[str, str]] = field(default_factory=list)


@dataclass
class BreakingChangeAlert:
    """Alert for a potential breaking change."""
    symbol_id: str
    change_type: ChangeType
    risk_level: BreakingChangeRisk
    affected_files: List[str]
    affected_symbols: List[str]
    explanation: str
    suggested_actions: List[str]
    historical_context: str           # Why this is risky based on history


@dataclass
class TemporalInsight:
    """An accumulated insight about the codebase."""
    insight_id: str
    category: str                     # architecture, patterns, risks, etc.
    title: str
    description: str
    evidence: List[str]               # Commits/symbols supporting this
    confidence: float                 # 0.0 to 1.0
    created_at: datetime
    updated_at: datetime
    related_symbols: List[str]


@dataclass
class TemporalContext:
    """
    Complete temporal context for the LLM.
    This is what gets passed to understand "why" things are the way they are.
    """
    # Current state
    current_commit: str
    repository_age_days: int
    total_commits_analyzed: int
    
    # Symbol-level insights
    symbol_timelines: Dict[str, SymbolTimeline]
    
    # Dependency insights
    current_dependency_graph: DependencyGraph
    dependency_evolution: List[Dict]  # How deps changed over time
    
    # Risk analysis
    recent_breaking_changes: List[BreakingChangeAlert]
    high_risk_symbols: List[str]      # Frequently changed, many dependents
    
    # Accumulated understanding
    architectural_insights: List[TemporalInsight]
    pattern_insights: List[TemporalInsight]
    
    # Predictive
    predicted_impacts: Dict[str, List[str]]  # file -> likely affected files

# Sentinel schemas (NEW - AI Suggestion Guardrail)
try:
    from .sentinel_schemas import (
        RiskLevel,
        DetectionMethod,
        RevertEvent,
        OscillationMetrics,
        ZombiePattern,
        ChestertonsFence,
        RiskAssessment,
        RefactorValidation,
        SymbolRiskProfile,
    )
    HAS_SENTINEL_SCHEMAS = True
except ImportError:
    HAS_SENTINEL_SCHEMAS = False
    RiskLevel = None
    DetectionMethod = None
    RevertEvent = None
    OscillationMetrics = None
    ZombiePattern = None
    ChestertonsFence = None
    RiskAssessment = None
    RefactorValidation = None
    SymbolRiskProfile = None


# Semantic Anchor models
try:
    from .semantic_anchor import (
        SemanticAnchor,
        ResolutionContext,
        ResolvedSymbol,
        SymbolKind,
        ResolutionStrategy,
        DependencyNode,
        DependencyEdge,
        InteractionType,
        SemanticDependencyGraph,
    )
    HAS_SEMANTIC_ANCHOR = True
except ImportError:
    HAS_SEMANTIC_ANCHOR = False
    SemanticAnchor = None
    ResolutionContext = None
    ResolvedSymbol = None
    SymbolKind = None
    ResolutionStrategy = None
    DependencyNode = None
    DependencyEdge = None
    InteractionType = None
    SemanticDependencyGraph = None


# Cross-file search models
try:
    from .cross_file_search import (
        CrossFileSearchInstruction,
        EnhancedImpactAnalysis,
        SearchConfidence,
    )
    HAS_CROSS_FILE_SEARCH = True
except ImportError:
    HAS_CROSS_FILE_SEARCH = False
    CrossFileSearchInstruction = None
    EnhancedImpactAnalysis = None
    SearchConfidence = None


__all__ = [
    # Enums
    "ChangeType",
    "BreakingChangeRisk",
    
    # ...existing exports...
    
    # Semantic Anchor
    "SemanticAnchor",
    "ResolutionContext", 
    "ResolvedSymbol",
    "SymbolKind",
    "ResolutionStrategy",
    "DependencyNode",
    "DependencyEdge",
    "InteractionType",
    "SemanticDependencyGraph",
    "HAS_SEMANTIC_ANCHOR",
    
    # Sentinel (NEW)
    "RiskLevel",
    "DetectionMethod",
    "RevertEvent",
    "OscillationMetrics",
    "ZombiePattern",
    "ChestertonsFence",
    "RiskAssessment",
    "RefactorValidation",
    "SymbolRiskProfile",
    "HAS_SENTINEL_SCHEMAS",
    
    # Cross-file search
    "CrossFileSearchInstruction",
    "EnhancedImpactAnalysis",
    "SearchConfidence",
    "HAS_CROSS_FILE_SEARCH",
]