"""
Temporal SCIP data models for tracking code evolution.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set, Tuple, Any
from enum import Enum


class ChangeType(Enum):
    """Type of change to a symbol."""
    CREATED = "created"
    MODIFIED = "modified"
    RENAMED = "renamed"
    MOVED = "moved"
    SIGNATURE_CHANGED = "signature_changed"
    DEPRECATED = "deprecated"
    DELETED = "deleted"
    VISIBILITY_CHANGED = "visibility_changed"


class BreakingChangeRisk(Enum):
    """Risk level for breaking changes."""
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class DependencyType(Enum):
    """
    Type of dependency relationship between symbols.
    Phase 1 & 3 Enhancements included.
    """
    # Standard relationships
    IMPORT = "import"
    CALL = "call"
    INHERITANCE = "inheritance"
    IMPLEMENTATION = "implementation"
    TYPE_REFERENCE = "type_reference"
    PARAMETER = "parameter"
    RETURN_TYPE = "return_type"
    
    # Phase 1: Enhanced Granularity
    INSTANTIATION = "instantiation"       # obj = MyClass()
    METHOD_CALL = "method_call"           # obj.method()
    STATIC_CALL = "static_call"           # MyClass.static_method()
    CLASS_CALL = "class_call"             # MyClass.class_method()
    ATTRIBUTE_ACCESS = "attribute_access" # obj.property
    
    # Fallback
    REFERENCE = "reference"
    
    @classmethod
    def from_string(cls, s: str) -> "DependencyType":
        """Convert string to DependencyType with fallback."""
        if not s:
            return cls.REFERENCE
        try:
            return cls(s.lower())
        except ValueError:
            # Try matching by name
            for member in cls:
                if member.name.lower() == s.lower():
                    return member
            return cls.REFERENCE


@dataclass
class ImpactAnalysis:
    """
    Enhanced impact analysis with breakdown by dependency type.
    
    Phase 3: Provides detailed risk assessment based on:
    - Dependency type weights (instantiation > inheritance > method_call > call)
    - Subclass count and inheritance depth
    - Transitive dependent analysis
    """
    symbol_id: str
    risk_level: str  # "critical", "high", "medium", "low", "none"
    risk_score: float  # 0.0 to 1.0
    
    # Standard counts
    direct_dependents: int = 0
    transitive_dependents: int = 0
    
    # Context
    affected_files: List[str] = field(default_factory=list)
    explanation: str = ""
    suggestions: List[str] = field(default_factory=list)
    
    # Phase 3: Detailed Breakdown by dependency type
    instantiation_count: int = 0
    method_call_count: int = 0
    static_call_count: int = 0
    inheritance_count: int = 0
    import_count: int = 0
    call_count: int = 0
    attribute_access_count: int = 0
    reference_count: int = 0
    
    # Phase 3: Inheritance impact
    subclass_count: int = 0
    inheritance_depth: int = 0
    
    # For backward compatibility - computed property
    @property
    def dependency_breakdown(self) -> Dict[str, int]:
        """Return dependency counts as a dictionary."""
        return {
            "instantiation": self.instantiation_count,
            "method_call": self.method_call_count,
            "static_call": self.static_call_count,
            "inheritance": self.inheritance_count,
            "import": self.import_count,
            "call": self.call_count,
            "attribute_access": self.attribute_access_count,
            "reference": self.reference_count,
        }

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "symbol_id": self.symbol_id,
            "risk_level": self.risk_level,
            "risk_score": self.risk_score,
            "metrics": {
                "direct_dependents": self.direct_dependents,
                "transitive_dependents": self.transitive_dependents,
                "subclass_count": self.subclass_count,
                "inheritance_depth": self.inheritance_depth,
            },
            "dependency_breakdown": self.dependency_breakdown,
            "affected_files": self.affected_files[:10],  # Truncate for sanity
            "explanation": self.explanation,
            "suggestions": self.suggestions,
            "inheritance_impact": {
                "subclass_count": self.subclass_count,
                "inheritance_depth": self.inheritance_depth,
            }
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ImpactAnalysis":
        """Create from dictionary."""
        breakdown = data.get("dependency_breakdown", {})
        metrics = data.get("metrics", {})
        inheritance = data.get("inheritance_impact", {})
        
        return cls(
            symbol_id=data.get("symbol_id", ""),
            risk_level=data.get("risk_level", "none"),
            risk_score=data.get("risk_score", 0.0),
            direct_dependents=metrics.get("direct_dependents", data.get("direct_dependents", 0)),
            transitive_dependents=metrics.get("transitive_dependents", data.get("transitive_dependents", 0)),
            affected_files=data.get("affected_files", []),
            explanation=data.get("explanation", ""),
            suggestions=data.get("suggestions", []),
            instantiation_count=breakdown.get("instantiation", 0),
            method_call_count=breakdown.get("method_call", 0),
            static_call_count=breakdown.get("static_call", 0),
            inheritance_count=breakdown.get("inheritance", 0),
            import_count=breakdown.get("import", 0),
            call_count=breakdown.get("call", 0),
            attribute_access_count=breakdown.get("attribute_access", 0),
            reference_count=breakdown.get("reference", 0),
            subclass_count=inheritance.get("subclass_count", metrics.get("subclass_count", 0)),
            inheritance_depth=inheritance.get("inheritance_depth", metrics.get("inheritance_depth", 0)),
        )


@dataclass
class SymbolSnapshot:
    """Snapshot of a symbol at a specific commit."""
    symbol_id: str
    name: str
    qualified_name: str
    kind: str  # function, class, variable, etc.
    file_path: str
    line_number: int
    signature: str
    documentation: str
    visibility: str  # public, private, protected
    dependencies: List[str] = field(default_factory=list)
    dependents: List[str] = field(default_factory=list)
    commit_hash: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for serialization."""
        return {
            "symbol_id": self.symbol_id,
            "name": self.name,
            "qualified_name": self.qualified_name,
            "kind": self.kind,
            "file_path": self.file_path,
            "line_number": self.line_number,
            "signature": self.signature,
            "documentation": self.documentation,
            "visibility": self.visibility,
            "dependencies": self.dependencies,
            "dependents": self.dependents,
            "commit_hash": self.commit_hash,
            "timestamp": self.timestamp.isoformat()
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> "SymbolSnapshot":
        """Create from dictionary."""
        timestamp = data.get("timestamp")
        if isinstance(timestamp, str):
            # Handle ISO format strings
            timestamp = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        elif timestamp is None:
            timestamp = datetime.now(timezone.utc)
        
        return cls(
            symbol_id=data["symbol_id"],
            name=data["name"],
            qualified_name=data["qualified_name"],
            kind=data["kind"],
            file_path=data["file_path"],
            line_number=data["line_number"],
            signature=data["signature"],
            documentation=data["documentation"],
            visibility=data["visibility"],
            dependencies=data.get("dependencies", []),
            dependents=data.get("dependents", []),
            commit_hash=data.get("commit_hash", ""),
            timestamp=timestamp
        )


@dataclass
class SymbolChange:
    """Represents a change to a symbol between commits."""
    symbol_id: str
    name: str
    kind: str
    change_type: ChangeType
    file_path: str
    old_line: Optional[int] = None
    new_line: Optional[int] = None
    old_signature: Optional[str] = None
    new_signature: Optional[str] = None
    old_visibility: Optional[str] = None
    new_visibility: Optional[str] = None
    commit_hash: Optional[str] = None
    # Additional fields for breaking change detection
    risk_level: Optional[str] = None
    signature_diff: Optional[str] = None
    before: Optional["SymbolSnapshot"] = None
    after: Optional["SymbolSnapshot"] = None
    # Commit metadata
    commit_message: Optional[str] = None
    author: Optional[str] = None
    timestamp: Optional[datetime] = None
    # Impact metrics
    dependent_count: int = 0
    transitive_dependent_count: int = 0
    affected_files: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        result = {
            "symbol_id": self.symbol_id,
            "name": self.name,
            "kind": self.kind,
            "change_type": self.change_type.value if isinstance(self.change_type, ChangeType) else self.change_type,
            "file_path": self.file_path,
            "old_line": self.old_line,
            "new_line": self.new_line,
            "old_signature": self.old_signature,
            "new_signature": self.new_signature,
            "old_visibility": self.old_visibility,
            "new_visibility": self.new_visibility,
            "commit_hash": self.commit_hash,
            "risk_level": self.risk_level,
            "signature_diff": self.signature_diff,
            "commit_message": self.commit_message,
            "author": self.author,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "dependent_count": self.dependent_count,
            "transitive_dependent_count": self.transitive_dependent_count,
            "affected_files": self.affected_files,
        }
        # Add before/after if present
        if self.before:
            result["before"] = self.before.to_dict() if hasattr(self.before, 'to_dict') else str(self.before)
        if self.after:
            result["after"] = self.after.to_dict() if hasattr(self.after, 'to_dict') else str(self.after)
        return result
    
    @classmethod
    def from_dict(cls, data: Dict) -> "SymbolChange":
        """Create from dictionary."""
        timestamp = data.get("timestamp")
        if isinstance(timestamp, str):
            try:
                timestamp = datetime.fromisoformat(timestamp)
            except ValueError:
                timestamp = datetime.utcnow()
        elif timestamp is None:
            timestamp = datetime.now(timezone.utc)
        
        # Handle change_type enum
        change_type_raw = data.get("change_type", "modified")
        if isinstance(change_type_raw, ChangeType):
            change_type = change_type_raw
        else:
            try:
                change_type = ChangeType(change_type_raw)
            except ValueError:
                change_type = ChangeType.MODIFIED
    
        return cls(
            symbol_id=data.get("symbol_id", ""),
            name=data.get("name", ""),
            kind=data.get("kind", ""),
            change_type=change_type,
            file_path=data.get("file_path", ""),
            old_line=data.get("old_line"),
            new_line=data.get("new_line"),
            old_signature=data.get("old_signature"),
            new_signature=data.get("new_signature"),
            old_visibility=data.get("old_visibility"),
            new_visibility=data.get("new_visibility"),
            commit_hash=data.get("commit_hash"),
            # Map breaking_change_risk -> risk_level for backward compatibility
            risk_level=data.get("risk_level") or data.get("breaking_change_risk"),
            signature_diff=data.get("signature_diff"),
            before=SymbolSnapshot.from_dict(data["before"]) if data.get("before") else None,
            after=SymbolSnapshot.from_dict(data["after"]) if data.get("after") else None,
            commit_message=data.get("commit_message"),
            author=data.get("author"),
            timestamp=timestamp,
            dependent_count=data.get("dependent_count", 0),
            transitive_dependent_count=data.get("transitive_dependent_count", 0),
            # Map affected_dependents -> affected_files for backward compatibility
            affected_files=data.get("affected_files") or data.get("affected_dependents", []),
        )


@dataclass
class SymbolTimeline:
    """Complete history of a symbol across commits."""
    symbol_id: str
    current_name: str
    first_seen_commit: str
    last_modified_commit: str
    changes: List[SymbolChange] = field(default_factory=list)
    total_modifications: int = 0
    stability_score: float = 1.0  # 0.0 (volatile) to 1.0 (stable)
    
    # Accumulated insights
    purpose_summary: str = ""
    evolution_narrative: str = ""
    common_change_patterns: List[str] = field(default_factory=list)
    
    # Optional fields for enhanced tracking
    kind: Optional[str] = None  # Symbol kind (class, function, method, module, etc.)
    snapshots: List["SymbolSnapshot"] = field(default_factory=list)  # Historical snapshots
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for serialization."""
        return {
            "symbol_id": self.symbol_id,
            "current_name": self.current_name,
            "first_seen_commit": self.first_seen_commit,
            "last_modified_commit": self.last_modified_commit,
            "changes": [c.to_dict() for c in self.changes],
            "total_modifications": self.total_modifications,
            "stability_score": self.stability_score,
            "purpose_summary": self.purpose_summary,
            "evolution_narrative": self.evolution_narrative,
            "common_change_patterns": self.common_change_patterns,
            "kind": self.kind,
            "snapshots": [s.to_dict() for s in self.snapshots] if self.snapshots else [],
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> "SymbolTimeline":
        """Create from dictionary."""
        return cls(
            symbol_id=data.get("symbol_id", ""),
            current_name=data.get("current_name", ""),
            first_seen_commit=data.get("first_seen_commit", ""),
            last_modified_commit=data.get("last_modified_commit", ""),
            changes=[SymbolChange.from_dict(c) for c in data.get("changes", [])],
            total_modifications=data.get("total_modifications", 0),
            stability_score=data.get("stability_score", 1.0),
            purpose_summary=data.get("purpose_summary", ""),
            evolution_narrative=data.get("evolution_narrative", ""),
            common_change_patterns=data.get("common_change_patterns", []),
            kind=data.get("kind"),
            snapshots=[SymbolSnapshot.from_dict(s) for s in data.get("snapshots", [])] if data.get("snapshots") else [],
        )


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
    edges: List[DependencyEdge] = field(default_factory=list)
    nodes: Dict[str, SymbolSnapshot] = field(default_factory=dict)
    
    # Computed metrics
    hotspots: List[str] = field(default_factory=list)
    circular_deps: List[Tuple[str, str]] = field(default_factory=list)
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for serialization."""
        return {
            "commit_hash": self.commit_hash,
            "edges": [e.to_dict() for e in self.edges],
            "nodes": {k: v.to_dict() for k, v in self.nodes.items()},
            "hotspots": self.hotspots,
            "circular_deps": self.circular_deps
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> "DependencyGraph":
        """Create from dictionary."""
        return cls(
            commit_hash=data.get("commit_hash", ""),
            edges=[DependencyEdge.from_dict(e) for e in data.get("edges", [])],
            nodes={k: SymbolSnapshot.from_dict(v) for k, v in data.get("nodes", {}).items()},
            hotspots=data.get("hotspots", []),
            circular_deps=[tuple(c) for c in data.get("circular_deps", [])]
        )
    
    def to_networkx(self) -> "nx.DiGraph":
        """
        Convert to a NetworkX DiGraph for advanced analysis.
        
        Nodes contain symbol metadata, edges contain dependency info.
        Use this for algorithms like:
        - nx.ancestors(G, node) - find all dependents
        - nx.descendants(G, node) - find all dependencies
        - nx.simple_cycles(G) - find circular dependencies
        - nx.in_degree_centrality(G) - find hotspots
        
        Returns:
            NetworkX DiGraph with symbol and dependency attributes
        
        Raises:
            ImportError: If NetworkX is not installed
        """
        try:
            import networkx as nx
        except ImportError:
            raise ImportError(
                "NetworkX is required for graph analysis. "
                "Install with: pip install networkx"
            )
        
        G = nx.DiGraph(commit_hash=self.commit_hash)
        
        # Add nodes with symbol metadata
        for symbol_id, snapshot in self.nodes.items():
            G.add_node(
                symbol_id,
                name=snapshot.name,
                qualified_name=snapshot.qualified_name,
                kind=snapshot.kind,
                file_path=snapshot.file_path,
                line_number=snapshot.line_number,
                signature=snapshot.signature,
                documentation=snapshot.documentation,
                visibility=snapshot.visibility
            )
        
        # Add edges with dependency metadata
        for edge in self.edges:
            if edge.is_active:
                G.add_edge(
                    edge.source_symbol,
                    edge.target_symbol,
                    type=edge.dependency_type,
                    weight=edge.strength,
                    first_seen=edge.first_seen,
                    last_seen=edge.last_seen,
                    source_file=edge.source_file,
                    source_range=edge.source_range
                )
        
        return G
    
    @classmethod
    def from_networkx(cls, G: "nx.DiGraph") -> "DependencyGraph":
        """
        Create a DependencyGraph from a NetworkX DiGraph.
        
        Args:
            G: NetworkX DiGraph with node and edge attributes
            
        Returns:
            DependencyGraph instance
        """
        commit_hash = G.graph.get("commit_hash", "")
        
        # Convert nodes
        nodes = {}
        for node, data in G.nodes(data=True):
            nodes[node] = SymbolSnapshot(
                symbol_id=node,
                name=data.get("name", ""),
                qualified_name=data.get("qualified_name", node),
                kind=data.get("kind", "unknown"),
                file_path=data.get("file_path", ""),
                line_number=data.get("line_number", 0),
                signature=data.get("signature", ""),
                documentation=data.get("documentation", ""),
                visibility=data.get("visibility", "public"),
                commit_hash=commit_hash
            )
        
        # Convert edges
        edges = []
        for u, v, data in G.edges(data=True):
            edges.append(DependencyEdge(
                source_symbol=u,
                target_symbol=v,
                dependency_type=data.get("type", "unknown"),
                first_seen=data.get("first_seen", ""),
                last_seen=data.get("last_seen", ""),
                is_active=True,
                strength=data.get("weight", 1.0),
                source_file=data.get("source_file", ""),
                source_range=data.get("source_range", [])
            ))
        
        return cls(
            commit_hash=commit_hash,
            edges=edges,
            nodes=nodes
        )


@dataclass
class BreakingChangeAlert:
    """Alert for a potential breaking change."""
    alert_id: str
    symbol_id: str
    change_type: ChangeType
    risk_level: BreakingChangeRisk
    affected_files: List[str] = field(default_factory=list)
    affected_symbols: List[str] = field(default_factory=list)
    explanation: str = ""
    suggested_actions: List[str] = field(default_factory=list)
    historical_context: str = ""
    commit_hash: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for serialization."""
        return {
            "alert_id": self.alert_id,
            "symbol_id": self.symbol_id,
            "change_type": self.change_type.value,
            "risk_level": self.risk_level.value,
            "affected_files": self.affected_files,
            "affected_symbols": self.affected_symbols,
            "explanation": self.explanation,
            "suggested_actions": self.suggested_actions,
            "historical_context": self.historical_context,
            "commit_hash": self.commit_hash,
            "timestamp": self.timestamp.isoformat()
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> "BreakingChangeAlert":
        """Create from dictionary."""
        timestamp = data.get("timestamp")
        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp)
        elif timestamp is None:
            timestamp = datetime.utcnow()
        
        return cls(
            alert_id=data.get("alert_id", ""),
            symbol_id=data.get("symbol_id", ""),
            change_type=ChangeType(data.get("change_type", "modified")),
            risk_level=BreakingChangeRisk(data.get("risk_level", "none")),
            affected_files=data.get("affected_files", []),
            affected_symbols=data.get("affected_symbols", []),
            explanation=data.get("explanation", ""),
            suggested_actions=data.get("suggested_actions", []),
            historical_context=data.get("historical_context", ""),
            commit_hash=data.get("commit_hash", ""),
            timestamp=timestamp
        )


@dataclass
class TemporalInsight:
    """An accumulated insight about the codebase."""
    insight_id: str
    category: str  # architecture, patterns, risks, etc.
    title: str
    description: str
    evidence: List[str] = field(default_factory=list)
    confidence: float = 0.8
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    related_symbols: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for serialization."""
        return {
            "insight_id": self.insight_id,
            "category": self.category,
            "title": self.title,
            "description": self.description,
            "evidence": self.evidence,
            "confidence": self.confidence,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "related_symbols": self.related_symbols
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> "TemporalInsight":
        """Create from dictionary."""
        created_at = data.get("created_at")
        if isinstance(created_at, str):
            created_at = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
        elif created_at is None:
            created_at = datetime.now(timezone.utc)
        
        updated_at = data.get("updated_at")
        if isinstance(updated_at, str):
            updated_at = datetime.fromisoformat(updated_at.replace('Z', '+00:00'))
        elif updated_at is None:
            updated_at = datetime.now(timezone.utc)
        
        return cls(
            insight_id=data.get("insight_id", ""),
            category=data.get("category", ""),
            title=data.get("title", ""),
            description=data.get("description", ""),
            evidence=data.get("evidence", []),
            confidence=data.get("confidence", 0.8),
            created_at=created_at,
            updated_at=updated_at,
            related_symbols=data.get("related_symbols", [])
        )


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
    symbol_timelines: Dict[str, SymbolTimeline] = field(default_factory=dict)
    
    # Dependency insights
    current_dependency_graph: Optional[DependencyGraph] = None
    dependency_evolution: List[Dict] = field(default_factory=list)
    
    # Risk analysis
    recent_breaking_changes: List[BreakingChangeAlert] = field(default_factory=list)
    high_risk_symbols: List[str] = field(default_factory=list)
    
    # Accumulated understanding
    architectural_insights: List[TemporalInsight] = field(default_factory=list)
    pattern_insights: List[TemporalInsight] = field(default_factory=list)
    
    # Predictive
    predicted_impacts: Dict[str, List[str]] = field(default_factory=dict)
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for serialization."""
        return {
            "current_commit": self.current_commit,
            "repository_age_days": self.repository_age_days,
            "total_commits_analyzed": self.total_commits_analyzed,
            "symbol_timelines": {k: v.to_dict() for k, v in self.symbol_timelines.items()},
            "current_dependency_graph": self.current_dependency_graph.to_dict() if self.current_dependency_graph else None,
            "dependency_evolution": self.dependency_evolution,
            "recent_breaking_changes": [a.to_dict() for a in self.recent_breaking_changes],
            "high_risk_symbols": self.high_risk_symbols,
            "architectural_insights": [i.to_dict() for i in self.architectural_insights],
            "pattern_insights": [i.to_dict() for i in self.pattern_insights],
            "predicted_impacts": self.predicted_impacts
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> "TemporalContext":
        """Create from dictionary."""
        dep_graph_data = data.get("current_dependency_graph")
        
        return cls(
            current_commit=data.get("current_commit", ""),
            repository_age_days=data.get("repository_age_days", 0),
            total_commits_analyzed=data.get("total_commits_analyzed", 0),
            symbol_timelines={
                k: SymbolTimeline.from_dict(v) 
                for k, v in data.get("symbol_timelines", {}).items()
            },
            current_dependency_graph=DependencyGraph.from_dict(dep_graph_data) if dep_graph_data else None,
            dependency_evolution=data.get("dependency_evolution", []),
            recent_breaking_changes=[
                BreakingChangeAlert.from_dict(a) 
                for a in data.get("recent_breaking_changes", [])
            ],
            high_risk_symbols=data.get("high_risk_symbols", []),
            architectural_insights=[
                TemporalInsight.from_dict(i) 
                for i in data.get("architectural_insights", [])
            ],
            pattern_insights=[
                TemporalInsight.from_dict(i) 
                for i in data.get("pattern_insights", [])
            ],
            predicted_impacts=data.get("predicted_impacts", {})
        )


# Convenience exports
__all__ = [
    "ChangeType",
    "BreakingChangeRisk",
    "DependencyType",
    "SymbolSnapshot",
    "SymbolChange",
    "SymbolTimeline",
    "DependencyEdge",
    "DependencyGraph",
    "BreakingChangeAlert",
    "TemporalInsight",
    "TemporalContext",
]