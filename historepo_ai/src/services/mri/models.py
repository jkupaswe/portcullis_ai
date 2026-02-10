"""
MRI Data Models.

These models compose existing analysis models into report-oriented views.
They do not replace existing models; they aggregate and curate results
for the MRI report presentation layer.
"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any
import math


# ─── Domain Topology Models ────────────────────────────────────────

@dataclass
class DomainLayer:
    """A domain's position in the topological layer hierarchy."""
    domain_name: str
    layer: int
    dependency_count: int
    chain_above: int           # max_depth - layer
    stability_class: str       # FROZEN / STABLE / FLEXIBLE / FREE


@dataclass
class LayerInversion:
    """A cross-domain edge that violates the topological layer ordering."""
    source_file: str
    source_domain: str
    source_layer: int
    target_file: str
    target_domain: str
    target_layer: int
    layer_gap: int
    edge_count: int


@dataclass
class DomainCycle:
    """A strongly connected component of mutually dependent domains."""
    domains: List[str]
    total_edges: int


@dataclass
class BottleneckDomain:
    """A domain that sits on a disproportionate share of source-to-sink paths."""
    domain_name: str
    paths_through: int
    total_paths: int
    percentage: float
    is_strong_cut_vertex: bool


@dataclass
class DomainTopologyAnalysis:
    """Complete domain topology analysis results."""
    # Foundation
    domain_layers: List[DomainLayer]
    max_depth: int

    # Layer inversions
    inversions: List[LayerInversion]

    # Circular dependencies
    cycles: List[DomainCycle]

    # Critical chain
    critical_chain: List[str]        # ordered domain names, bottom to top
    critical_chain_depth: int

    # Parallel capacity
    parallel_capacity: int           # max anti-chain width
    per_level_width: Dict[int, int]  # layer -> domain count at that layer

    # Bottlenecks
    bottlenecks: List[BottleneckDomain]

    # Degenerate case flag
    is_fully_cyclic: bool            # True if entire graph is one SCC


# ─── Enums ───────────────────────────────────────────────────────────

class FindingCategory(Enum):
    """Category of an MRI finding."""
    REVERT_RISK = "revert_risk"
    OSCILLATION = "oscillation"
    ZOMBIE = "zombie"
    HIGH_CENTRALITY = "high_centrality"
    BOUNDARY_VIOLATION = "boundary_violation"
    CHESTERTONS_FENCE = "chestertons_fence"
    DEEP_CHAIN = "deep_chain"
    CIRCULAR_DEPENDENCY = "circular_dependency"


class ArchitectureType(Enum):
    """Detected architecture type based on modularity score."""
    WELL_ARCHITECTED = "well_architected"       # modularity >= 0.4
    PARTIAL_STRUCTURE = "partial_structure"      # 0.1 <= modularity < 0.4
    LAYERED_BUCKET = "layered_bucket"            # modularity < 0.1


class FenceSignalType(Enum):
    """Type of Chesterton's Fence signal (ordered by narrative priority)."""
    DELETION_REVERTED = "deletion_reverted"      # highest narrative value
    ANCIENT_LOAD_BEARING = "ancient_load_bearing"
    KEYWORD_MATCH = "keyword_match"
    GENERIC = "generic"                          # fallback


# ─── Deduplication Models ──────────────────────────────────────────

@dataclass
class DeduplicatedSymbol:
    """Info about a secondary symbol collapsed into a primary finding."""
    symbol_name: str
    line_number: Optional[int]
    risk_category: str          # "high_centrality", "deep_chain", etc.
    risk_score: float
    transitive_dependents: int
    reverts: int

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


# ─── Evidence & Supporting Models ────────────────────────────────────

@dataclass
class Evidence:
    """A piece of evidence supporting a finding."""
    evidence_type: str  # "commit", "graph_edge", "risk_score", "temporal"
    description: str
    commit_hash: Optional[str] = None
    file_path: Optional[str] = None
    line_number: Optional[int] = None
    source_symbol: Optional[str] = None
    target_symbol: Optional[str] = None
    score: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class BlastRadiusDetail:
    """Detailed blast radius information for a finding."""
    direct_dependents: int
    transitive_dependents: int
    affected_files: List[str]
    affected_domains: List[str]
    max_chain_depth: int
    dependency_chain: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "direct_dependents": self.direct_dependents,
            "transitive_dependents": self.transitive_dependents,
            "affected_files": self.affected_files,
            "affected_domains": self.affected_domains,
            "max_chain_depth": self.max_chain_depth,
            "dependency_chain": self.dependency_chain,
        }


@dataclass
class TemporalContext:
    """Temporal health context for a finding."""
    stability_score: float
    revert_count: int
    oscillation_index: float
    is_zombie: bool
    last_modified: Optional[datetime] = None
    change_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "stability_score": self.stability_score,
            "revert_count": self.revert_count,
            "oscillation_index": self.oscillation_index,
            "is_zombie": self.is_zombie,
            "change_count": self.change_count,
        }
        if self.last_modified:
            d["last_modified"] = self.last_modified.isoformat()
        return d


# ─── Violation ───────────────────────────────────────────────────────

@dataclass
class Violation:
    """A boundary violation: cross-domain edge bypassing public interface."""
    source_symbol: str
    target_symbol: str
    source_domain: str
    target_domain: str
    source_file: str
    target_file: str
    dependency_type: str = "reference"
    # Two-tier classification (Issue 3)
    violation_tier: str = "tier2_missing_reexport"  # tier1_encapsulation | tier1_layer_inversion | tier2_missing_reexport
    target_symbol_name: str = ""  # display name of target symbol

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


# ─── Domain Models ───────────────────────────────────────────────────

@dataclass
class DomainSummary:
    """Summary statistics for a detected domain."""
    symbol_count: int
    file_count: int
    internal_edge_count: int
    external_edge_count: int
    cohesion: float  # internal_edges / total_edges for domain

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class DomainResult:
    """A detected architectural domain."""
    name: str
    root_path: str
    symbol_count: int
    file_count: int
    internal_edge_count: int
    external_edge_count: int
    cohesion: float
    top_symbols: List[str] = field(default_factory=list)
    boundary_violations: List[Violation] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "root_path": self.root_path,
            "symbol_count": self.symbol_count,
            "file_count": self.file_count,
            "internal_edge_count": self.internal_edge_count,
            "external_edge_count": self.external_edge_count,
            "cohesion": self.cohesion,
            "top_symbols": self.top_symbols,
            "boundary_violations": [v.to_dict() for v in self.boundary_violations],
        }


# ─── Chesterton's Fence ─────────────────────────────────────────────

@dataclass
class ChestertonFenceSummary:
    """A Chesterton's Fence: load-bearing legacy code."""
    file_path: str
    age_years: float
    last_modified: datetime
    dependent_count: int
    signal_type: FenceSignalType
    fence_score: float
    # Evidence fields
    introducing_commit: Optional[str] = None
    introducing_message: Optional[str] = None
    deletion_commit: Optional[str] = None
    deletion_reverted: bool = False
    keyword_match: Optional[str] = None
    # Blast radius
    affected_domains: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file_path": self.file_path,
            "age_years": self.age_years,
            "last_modified": self.last_modified.isoformat(),
            "dependent_count": self.dependent_count,
            "signal_type": self.signal_type.value,
            "fence_score": self.fence_score,
            "introducing_commit": self.introducing_commit,
            "introducing_message": self.introducing_message,
            "deletion_commit": self.deletion_commit,
            "deletion_reverted": self.deletion_reverted,
            "keyword_match": self.keyword_match,
            "affected_domains": self.affected_domains,
        }

    @staticmethod
    def compute_fence_score(
        age_years: float,
        dependent_count: int,
        signal_type: "FenceSignalType",
    ) -> float:
        """
        Composite fence score: age_in_years * log(dependents) * severity_multiplier.
        """
        severity_map = {
            FenceSignalType.DELETION_REVERTED: 3.0,
            FenceSignalType.ANCIENT_LOAD_BEARING: 2.0,
            FenceSignalType.KEYWORD_MATCH: 1.0,
            FenceSignalType.GENERIC: 0.5,
        }
        severity = severity_map.get(signal_type, 0.5)
        log_deps = math.log(max(dependent_count, 1) + 1)
        return age_years * log_deps * severity


# ─── Finding ─────────────────────────────────────────────────────────

@dataclass
class MRIFinding:
    """A curated finding in the MRI report."""
    finding_id: str
    title: str
    risk_level: str  # CRITICAL, HIGH, MEDIUM
    risk_score: float
    symbol_id: str
    file_path: str
    domain: str
    evidence: List[Evidence]
    blast_radius: BlastRadiusDetail
    temporal_context: TemporalContext
    recommendation: str
    category: FindingCategory
    # Deduplication (Issue 1)
    also_affects: List["DeduplicatedSymbol"] = field(default_factory=list)
    line_range: Optional[Tuple[int, int]] = None  # (min_line, max_line) across all symbols

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "finding_id": self.finding_id,
            "title": self.title,
            "risk_level": self.risk_level,
            "risk_score": self.risk_score,
            "symbol_id": self.symbol_id,
            "file_path": self.file_path,
            "domain": self.domain,
            "evidence": [e.to_dict() for e in self.evidence],
            "blast_radius": self.blast_radius.to_dict(),
            "temporal_context": self.temporal_context.to_dict(),
            "recommendation": self.recommendation,
            "category": self.category.value,
        }
        if self.also_affects:
            d["also_affects"] = [a.to_dict() for a in self.also_affects]
        if self.line_range:
            d["line_range"] = list(self.line_range)
        return d


# ─── Aggregates ──────────────────────────────────────────────────────

@dataclass
class MRISummary:
    """Executive summary statistics."""
    total_files: int
    total_symbols: int
    total_dependencies: int
    languages: List[str]
    repo_stability_score: float
    instability_percentage: float
    revert_density: float
    zombie_count: int
    oscillation_hotspot_count: int
    change_velocity: float  # changes per week
    overall_risk_level: str
    headline_finding: str

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class DependencyOverview:
    """Graph-level dependency statistics."""
    total_symbols: int
    total_dependencies: int
    average_in_degree: float
    max_in_degree: int
    hotspot_count: int
    hotspots: List[Dict[str, Any]]
    circular_dependency_count: int
    deepest_chain_depth: int
    deepest_chain: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_symbols": self.total_symbols,
            "total_dependencies": self.total_dependencies,
            "average_in_degree": self.average_in_degree,
            "max_in_degree": self.max_in_degree,
            "hotspot_count": self.hotspot_count,
            "hotspots": self.hotspots,
            "circular_dependency_count": self.circular_dependency_count,
            "deepest_chain_depth": self.deepest_chain_depth,
            "deepest_chain": self.deepest_chain,
        }


@dataclass
class TemporalOverview:
    """Repo-wide temporal health metrics."""
    repo_stability_score: float
    instability_percentage: float
    revert_density: float
    oscillation_hotspot_count: int
    zombie_count: int
    change_velocity: float
    author_count: int
    author_concentration: float  # Gini coefficient
    # Bus factor fields
    bus_factor: int = 0
    bus_factor_window: int = 0             # number of commits analyzed
    top_author_name: str = ""
    top_author_percentage: float = 0.0
    top_3_author_percentage: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class MRIMetadata:
    """Analysis configuration and timing."""
    analysis_duration_seconds: float
    commit_count_analyzed: int
    languages_indexed: List[str]
    top_n: int
    phase_timings: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


# ─── Top-Level Report ────────────────────────────────────────────────

@dataclass
class MRIReport:
    """Complete MRI report data model."""
    repo_name: str
    repo_path: str
    analysis_date: datetime
    commit_range: Tuple[str, str]  # (oldest, newest)
    languages: List[str]
    summary: MRISummary
    domains: List[DomainResult]
    cross_domain_matrix: Dict[str, Dict[str, int]]  # domain -> domain -> edge count
    modularity_score: float
    architecture_type: ArchitectureType
    findings: List[MRIFinding]
    dependency_overview: DependencyOverview
    temporal_overview: TemporalOverview
    fences: List[ChestertonFenceSummary]
    metadata: MRIMetadata
    domain_topology: Optional[DomainTopologyAnalysis] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "repo_name": self.repo_name,
            "repo_path": self.repo_path,
            "analysis_date": self.analysis_date.isoformat(),
            "commit_range": list(self.commit_range),
            "languages": self.languages,
            "summary": self.summary.to_dict(),
            "domains": [d.to_dict() for d in self.domains],
            "cross_domain_matrix": self.cross_domain_matrix,
            "modularity_score": self.modularity_score,
            "architecture_type": self.architecture_type.value,
            "findings": [f.to_dict() for f in self.findings],
            "dependency_overview": self.dependency_overview.to_dict(),
            "temporal_overview": self.temporal_overview.to_dict(),
            "fences": [f.to_dict() for f in self.fences],
            "metadata": self.metadata.to_dict(),
        }


# ─── Fence Title Templates ──────────────────────────────────────────

def format_fence_title(fence: ChestertonFenceSummary) -> str:
    """
    Generate a self-contained story title for a Chesterton's Fence.

    Priority order (highest narrative value first):
    1. deletion-reverted
    2. ancient load-bearing
    3. keyword-detected
    4. generic fallback
    """
    year = fence.last_modified.year
    n = fence.dependent_count

    if fence.signal_type == FenceSignalType.DELETION_REVERTED and fence.deletion_commit:
        short = fence.deletion_commit[:7]
        return (
            f"{fence.file_path} — untouched since {year}, "
            f"{n} dependents, deletion attempted in {short} and reverted"
        )

    if fence.signal_type == FenceSignalType.ANCIENT_LOAD_BEARING:
        years = int(fence.age_years)
        kw_part = ""
        if fence.keyword_match:
            kw_part = f', "{fence.keyword_match}" in original commit'
        return (
            f"{fence.file_path} — last modified {years} years ago, "
            f"{n} downstream dependents{kw_part}"
        )

    if fence.signal_type == FenceSignalType.KEYWORD_MATCH and fence.introducing_commit:
        short = fence.introducing_commit[:7]
        msg = (fence.introducing_message or "")[:60]
        return (
            f'{fence.file_path} — commit {short}: "{msg}", '
            f"{n} dependents still active"
        )

    # Generic fallback
    return f"{fence.file_path} — {n} dependents, untouched since {year}"
