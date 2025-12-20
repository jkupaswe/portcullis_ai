"""
Breaking Change Detection Module.

High-fidelity breaking change risk assessment using:
- Multi-signal risk fusion
- Normalized zombie detection
- Dual-graph inheritance analysis
"""

from .schemas import (
    DependencyType,
    RiskLevel,
    BreakingChangeAssessment,
)

from .zombie_detector import (
    ZombieDetector,
    ZombieMatch,
)

from .risk_engine import (
    BreakingChangeRiskEngine,
)

__all__ = [
    # Schemas
    "DependencyType",
    "RiskLevel",
    "BreakingChangeAssessment",
    
    # Zombie Detection
    "ZombieDetector",
    "ZombieMatch",
    
    # Risk Engine
    "BreakingChangeRiskEngine",
]