"""
SCIP Analysis Confidence Assessment.

Determines how confident we should be in SCIP's cross-file reference
detection based on symbol characteristics and context.
"""
from typing import Dict, List, Optional, Tuple, Any


def assess_scip_confidence(
    symbol_data: Optional[Dict[str, Any]],
    direct_dependents: int,
    file_path: Optional[str] = None,
    graph: Optional[Any] = None,
) -> Tuple[str, List[str]]:
    """
    Assess confidence in SCIP analysis completeness.
    
    Args:
        symbol_data: Symbol metadata from graph
        direct_dependents: Number of dependents found by SCIP
        file_path: Path to the symbol's file
        graph: The dependency graph (for additional context)
        
    Returns:
        Tuple of (confidence_level, list_of_limitations)
    """
    limitations = []
    confidence = "high"
    
    # Extract info from symbol data
    kind = ""
    visibility = "public"
    actual_file_path = file_path or ""
    
    if symbol_data:
        kind = symbol_data.get("kind", "")
        visibility = symbol_data.get("visibility", "public")
        actual_file_path = symbol_data.get("file_path", file_path or "")
    
    # Check 1: Public classes/functions with few dependents are suspicious
    if kind in ("class", "function") and visibility == "public":
        if direct_dependents == 0:
            confidence = "low"
            limitations.append(
                "Public symbol with no detected dependents - likely has cross-file users"
            )
        elif direct_dependents < 3:
            confidence = "medium"
            limitations.append(
                "Few dependents found for public symbol - may have additional cross-file users"
            )
    
    # Check 2: __init__.py exports are often re-imported elsewhere
    if "__init__.py" in actual_file_path or actual_file_path.endswith("__init__.py"):
        if confidence == "high":
            confidence = "medium"
        limitations.append(
            "Symbol may be re-exported from package __init__.py"
        )
    
    # Check 3: API/handler/route files are typically called from many places
    api_indicators = ["api", "route", "handler", "view", "endpoint", "controller"]
    if any(ind in actual_file_path.lower() for ind in api_indicators):
        if confidence == "high":
            confidence = "medium"
        limitations.append(
            "Symbol in API/handler file may have external callers"
        )
    
    # Check 4: Service/manager classes are often dependency-injected
    service_indicators = ["service", "manager", "provider", "factory", "client"]
    if kind == "class":
        name_lower = symbol_data.get("name", "").lower() if symbol_data else ""
        if any(ind in name_lower for ind in service_indicators):
            if confidence == "high":
                confidence = "medium"
            limitations.append(
                "Service/manager class may be instantiated via dependency injection"
            )
    
    # Check 5: Methods are harder to track statically
    if kind == "method":
        if confidence == "high":
            confidence = "medium"
        limitations.append(
            "Method calls through dynamic dispatch may not be captured"
        )
    
    # General Python limitation - always add this
    limitations.append(
        "Python's dynamic typing limits static cross-file analysis"
    )
    
    return confidence, limitations


def calculate_preliminary_risk(
    direct_count: int,
    transitive_count: int,
    symbol_kind: str,
    visibility: str,
) -> Tuple[str, float]:
    """
    Calculate preliminary risk level based on SCIP data.
    
    Args:
        direct_count: Number of direct dependents
        transitive_count: Number of transitive dependents
        symbol_kind: Type of symbol (class, function, method, etc.)
        visibility: Symbol visibility (public, private, protected)
        
    Returns:
        Tuple of (risk_level, risk_score)
    """
    # Base score from dependent counts
    score = 0.0
    
    # Direct dependents have higher weight
    score += min(direct_count * 0.1, 0.4)
    
    # Transitive dependents add to score
    score += min(transitive_count * 0.02, 0.2)
    
    # Kind modifiers
    kind_weights = {
        "class": 0.15,      # Classes tend to be more impactful
        "function": 0.1,    # Functions are commonly used
        "method": 0.05,     # Methods are more localized
        "module": 0.2,      # Modules affect many things
    }
    score += kind_weights.get(symbol_kind, 0.05)
    
    # Visibility modifiers
    if visibility == "public":
        score += 0.15
    elif visibility == "protected":
        score += 0.05
    # Private symbols get no additional risk
    
    # Clamp to [0, 1]
    score = max(0.0, min(1.0, score))
    
    # Determine risk level
    if score >= 0.8:
        level = "critical"
    elif score >= 0.6:
        level = "high"
    elif score >= 0.4:
        level = "medium"
    elif score >= 0.2:
        level = "low"
    else:
        level = "none"
    
    return level, score


def build_reassessment_guidance(risk_level: str, scip_confidence: str) -> str:
    """Build guidance for risk reassessment after cross-file search."""
    if scip_confidence == "high" and risk_level in ("high", "critical"):
        return (
            "SCIP analysis is confident. Cross-file search is optional but recommended "
            "to confirm no additional dependents exist before making breaking changes."
        )
    elif scip_confidence == "low":
        return (
            "⚠️ **Cross-file search is critical.** SCIP analysis has low confidence. "
            "The actual risk may be significantly higher than reported. "
            "Do not proceed with changes until cross-file search is complete."
        )
    elif scip_confidence == "medium":
        return (
            "Cross-file search is **recommended** to validate risk assessment. "
            "SCIP may have missed some references. Adjust risk level based on findings."
        )
    else:
        return (
            "Cross-file search recommended to validate risk assessment. "
            "Adjust risk level based on number of additional dependents found."
        )