"""Services module for Historepo.AI"""
from .git_service import GitService
from .llm_service import LLMService

# Optional services - may fail if dependencies not installed
try:
    from .coupling_service import CouplingService
except ImportError:
    CouplingService = None

try:
    from .legend_service import LegendService
except ImportError:
    LegendService = None

try:
    from .scip_service import SCIPService
except ImportError:
    SCIPService = None

# SCIP Symbol Resolution
try:
    from .scip import SymbolResolver, SymbolMatch, HAS_SYMBOL_RESOLVER
except ImportError:
    SymbolResolver = None
    SymbolMatch = None
    HAS_SYMBOL_RESOLVER = False

# Semantic Query Service
try:
    from .semantic_query_service import SemanticQueryService
    HAS_SEMANTIC_QUERY = True
except ImportError:
    SemanticQueryService = None
    HAS_SEMANTIC_QUERY = False

# Temporal services
try:
    from .temporal import (
        TemporalSCIPService,
        TemporalAnalysisResult,
        SymbolTimelineService,
        DependencyTracker,
        BreakingChangeDetector,
        InsightAccumulator,
        DiffAnalyzer,
        create_temporal_service,
    )
    HAS_TEMPORAL = True
except ImportError:
    TemporalSCIPService = None
    TemporalAnalysisResult = None
    SymbolTimelineService = None
    DependencyTracker = None
    BreakingChangeDetector = None
    InsightAccumulator = None
    DiffAnalyzer = None
    create_temporal_service = None
    HAS_TEMPORAL = False

# Sentinel services (NEW - AI Suggestion Guardrail)
try:
    from .sentinel import (
        HistoricalSentinelService,
        create_sentinel_service,
        RevertDetector,
        RevertEvent,
        DetectionMethod,
        OscillationTracker,
        OscillationMetrics,
        LivingLegendRiskAssessor,
        RiskAssessment,
        RiskLevel,
        StructuralHasher,
    )
    HAS_SENTINEL = True
except ImportError:
    HistoricalSentinelService = None
    create_sentinel_service = None
    RevertDetector = None
    RevertEvent = None
    DetectionMethod = None
    OscillationTracker = None
    OscillationMetrics = None
    LivingLegendRiskAssessor = None
    RiskAssessment = None
    RiskLevel = None
    StructuralHasher = None
    HAS_SENTINEL = False

# Breaking Change Detection (NEW)
try:
    from .breaking_change import (
        BreakingChangeRiskEngine,
        ZombieDetector,
        ZombieMatch,
        DependencyType,
        RiskLevel,
        BreakingChangeAssessment,
    )
    HAS_BREAKING_CHANGE = True
except ImportError:
    BreakingChangeRiskEngine = None
    ZombieDetector = None
    ZombieMatch = None
    DependencyType = None
    RiskLevel = None
    BreakingChangeAssessment = None
    HAS_BREAKING_CHANGE = False

__all__ = [
    # Core services
    "GitService",
    "LLMService",
    "CouplingService",
    "LegendService",
    "SCIPService",
    
    # SCIP Symbol Resolution
    "SymbolResolver",
    "SymbolMatch",
    "HAS_SYMBOL_RESOLVER",
    
    # Semantic Query
    "SemanticQueryService",
    "HAS_SEMANTIC_QUERY",
    
    # Temporal
    "TemporalSCIPService",
    "TemporalAnalysisResult",
    "SymbolTimelineService",
    "DependencyTracker",
    "BreakingChangeDetector",
    "InsightAccumulator",
    "DiffAnalyzer",
    "create_temporal_service",
    "HAS_TEMPORAL",
    
    # Sentinel (NEW)
    "HistoricalSentinelService",
    "create_sentinel_service",
    "RevertDetector",
    "RevertEvent",
    "DetectionMethod",
    "OscillationTracker",
    "OscillationMetrics",
    "LivingLegendRiskAssessor",
    "RiskAssessment",
    "RiskLevel",
    "StructuralHasher",
    "HAS_SENTINEL",
    
    # Breaking Change (NEW)
    "BreakingChangeRiskEngine",
    "ZombieDetector",
    "ZombieMatch",
    "DependencyType",
    "RiskLevel",
    "BreakingChangeAssessment",
    "HAS_BREAKING_CHANGE",
]