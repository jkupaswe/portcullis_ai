"""History Sentinel - AI Suggestion Guardrail Services."""

import sys

# Always try to load core components independently so one failure doesn't nuke everything.

# ---- Core: revert detector ----
try:
    from .revert_detector import RevertDetector, DetectionMethod
except Exception as e:
    print(f"[Sentinel] Import error (revert_detector): {e}", file=sys.stderr)
    RevertDetector = None
    DetectionMethod = None

# ---- Core: oscillation tracker ----
try:
    from .oscillation_tracker import OscillationTracker
except Exception as e:
    print(f"[Sentinel] Import error (oscillation_tracker): {e}", file=sys.stderr)
    OscillationTracker = None

# ---- Core: risk assessor ----
try:
    from .risk_assessor import LivingLegendAssessor
except Exception as e:
    print(f"[Sentinel] Import error (risk_assessor): {e}", file=sys.stderr)
    LivingLegendAssessor = None

# Back-compat alias expected by [`services.__init__`](historepo_ai/src/services/__init__.py)
LivingLegendRiskAssessor = LivingLegendAssessor

# ---- Structural hasher (optional) ----
try:
    from .structural_hasher import StructuralHasher
except Exception as e:
    print(f"[Sentinel] Import error (structural_hasher): {e}", file=sys.stderr)
    StructuralHasher = None

# ---- Schema types (should be available) ----
try:
    from models.sentinel_schemas import (
        RevertEvent,
        OscillationMetrics,
        RiskAssessment,
        RiskLevel,
    )
except Exception as e:
    print(f"[Sentinel] Import error (models.sentinel_schemas): {e}", file=sys.stderr)
    RevertEvent = None
    OscillationMetrics = None
    RiskAssessment = None
    RiskLevel = None

# ---- Sentinel orchestrator (optional; can fail without breaking core tests) ----
try:
    from .sentinel_service import (
        HistoricalSentinelService,
        create_sentinel_service,
        HistoricalContext,
        SentinelAlert,
        AlertSeverity,
        ZombieCodeDetection,
        SentinelAnalysisResult,
        PatchRiskAnalysis,
    )
    HAS_SENTINEL = True
except Exception as e:
    print(f"[Sentinel] Import error (sentinel_service): {e}", file=sys.stderr)
    HistoricalSentinelService = None
    create_sentinel_service = None
    HistoricalContext = None
    SentinelAlert = None
    AlertSeverity = None
    ZombieCodeDetection = None
    SentinelAnalysisResult = None
    PatchRiskAnalysis = None
    HAS_SENTINEL = False

__all__ = [
    "HistoricalSentinelService",
    "create_sentinel_service",
    "RevertDetector",
    "RevertEvent",
    "DetectionMethod",
    "OscillationTracker",
    "OscillationMetrics",
    "LivingLegendAssessor",
    "LivingLegendRiskAssessor",
    "RiskAssessment",
    "RiskLevel",
    "StructuralHasher",
    "HistoricalContext",
    "SentinelAlert",
    "AlertSeverity",
    "ZombieCodeDetection",
    "SentinelAnalysisResult",
    "PatchRiskAnalysis",
    "HAS_SENTINEL",
]