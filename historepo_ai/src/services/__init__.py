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

# SCIP Symbol Resolution (NEW)
try:
    from .scip import SymbolResolver, SymbolMatch, HAS_SYMBOL_RESOLVER
except ImportError:
    SymbolResolver = None
    SymbolMatch = None
    HAS_SYMBOL_RESOLVER = False

# Semantic Query Service (NEW)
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
except ImportError:
    TemporalSCIPService = None
    TemporalAnalysisResult = None
    SymbolTimelineService = None
    DependencyTracker = None
    BreakingChangeDetector = None
    InsightAccumulator = None
    DiffAnalyzer = None
    create_temporal_service = None

__all__ = [
    # Core
    "GitService",
    "LLMService",
    "CouplingService",
    "LegendService",
    "SCIPService",
    
    # Symbol Resolution (NEW)
    "SymbolResolver",
    "SymbolMatch",
    "HAS_SYMBOL_RESOLVER",
    
    # Semantic Query (NEW)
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
]