"""
Breaking Change Detection Schemas.

Defines the core data structures for high-fidelity breaking change assessment.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Any


class DependencyType(Enum):
    """Precise dependency types for risk assessment."""
    IMPORT = "import"                    # Module/symbol import
    CALL = "call"                        # Function/method invocation
    INHERITANCE = "inheritance"          # Class extends another class
    INSTANTIATION = "instantiation"      # Object creation (ClassName())
    TYPE_REFERENCE = "type_reference"    # Type annotation only
    PARAMETER_TYPE = "parameter_type"    # Parameter type annotation (contract surface)
    IMPLEMENTATION = "implementation"    # Implements interface (TS)
    RETURN_TYPE = "return_type"          # Return type annotation
    ARGUMENT = "argument"               # Passed as argument to a call
    ASSIGNMENT = "assignment"            # Left side of assignment
    ATTRIBUTE_ACCESS = "attribute_access"  # obj.attribute access
    REFERENCE = "reference"              # Generic reference (fallback)


class RiskLevel(str, Enum):
    """Risk level classification."""
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    NONE = "NONE"


@dataclass
class BreakingChangeAssessment:
    """
    JSON-serializable breaking change assessment.
    
    Designed for Agent consumption - structured data for reasoning.
    """
    symbol_id: str
    display_name: str
    change_type: str  # Serialized ChangeType
    
    # Core risk classification
    risk_level: str  # RiskLevel value
    risk_score: float
    
    # The "Why" - human readable
    breaking_reason: str
    
    # Impact metrics
    direct_dependents_count: int
    transitive_dependents_count: int
    subclass_count: int
    
    # Sentinel integration
    is_zombie: bool
    zombie_match: Optional[Dict[str, Any]] = None
    stability_score: float = 1.0
    
    # Top affected (for Agent to reason about)
    critical_paths: List[str] = field(default_factory=list)
    
    # Signal breakdown (for debugging/transparency)
    signals: Dict[str, Any] = field(default_factory=dict)
    
    def to_json(self) -> Dict[str, Any]:
        """Convert to JSON structure optimized for Agent consumption."""
        return {
            "risk_assessment": {
                "level": self.risk_level,
                "score": round(self.risk_score, 3) if self.risk_score != float('inf') else 999.0,
                "breaking_change_type": self.change_type,
                "reason": self.breaking_reason
            },
            "impact_analysis": {
                "direct_dependents_count": self.direct_dependents_count,
                "transitive_dependents_count": self.transitive_dependents_count,
                "subclass_count": self.subclass_count,
                "critical_paths": self.critical_paths[:5]  # Top 5
            },
            "sentinel_analysis": {
                "is_zombie": self.is_zombie,
                "zombie_details": self.zombie_match,
                "historical_stability_score": round(self.stability_score, 2)
            },
            "symbol": {
                "id": self.symbol_id,
                "display_name": self.display_name
            },
            "_debug": {
                "signals": self.signals
            }
        }