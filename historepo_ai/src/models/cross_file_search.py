"""
Cross-File Search Instructions for Agent-Assisted Reference Discovery.

This module provides data structures for instructing AI agents to perform
regex searches across the codebase to discover cross-file references that
SCIP's static analysis may have missed.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from enum import Enum


class SearchConfidence(Enum):
    """Confidence level in SCIP analysis completeness."""
    HIGH = "high"      # SCIP likely captured all references
    MEDIUM = "medium"  # Some references may be missing
    LOW = "low"        # Many references likely missing


@dataclass
class CrossFileSearchInstruction:
    """Instructions for the agent to perform cross-file reference search."""
    
    symbol_name: str                    # Display name to search for
    search_patterns: List[str]          # Regex patterns to use
    file_extensions: List[str]          # File types to search (e.g., [".py"])
    exclude_patterns: List[str]         # Paths to exclude (e.g., ["**/test_*"])
    context_lines: int                  # Lines of context to capture
    
    # For agent understanding
    search_rationale: str               # Why this search is needed
    usage_patterns: List[str]           # Examples of how symbol might be used
    
    def to_agent_prompt(self) -> str:
        """Generate human-readable search instructions for the agent."""
        patterns_formatted = "\n".join(f"  - `{p}`" for p in self.search_patterns)
        usage_formatted = "\n".join(f"  - {u}" for u in self.usage_patterns)
        
        return f"""
## 🔍 Cross-File Reference Search Required

The SCIP index may not capture all cross-file references to `{self.symbol_name}`.
To get a complete picture of dependencies, please search the codebase:

**Search Patterns:**
{patterns_formatted}

**File Types:** {", ".join(self.file_extensions)}
**Exclude:** {", ".join(self.exclude_patterns)}

**Why This Matters:**
{self.search_rationale}

**Common Usage Patterns to Look For:**
{usage_formatted}

### After Finding Additional References

Reassess the risk level considering:
1. Number of additional files that import/use this symbol
2. Whether any are in critical paths (e.g., API handlers, core services)
3. Test coverage of the dependent files

### Risk Adjustment Guide

| Additional Refs Found | Risk Adjustment |
|----------------------|-----------------|
| 0 | Keep current risk level |
| 1-3 | Increase by one level |
| 4-10 | Mark as **HIGH** |
| 10+ | Mark as **CRITICAL** |
"""
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "symbol_name": self.symbol_name,
            "search_patterns": self.search_patterns,
            "file_extensions": self.file_extensions,
            "exclude_patterns": self.exclude_patterns,
            "context_lines": self.context_lines,
            "search_rationale": self.search_rationale,
            "usage_patterns": self.usage_patterns,
        }


@dataclass
class EnhancedImpactAnalysis:
    """
    Impact analysis result with cross-file search instructions.
    
    Combines SCIP-based analysis with agent instructions for
    comprehensive dependency discovery.
    """
    # Core impact data (from SCIP)
    symbol_id: str
    symbol_name: str
    symbol_kind: str
    file_path: str
    
    # SCIP-derived metrics
    direct_dependents: int
    transitive_dependents: int
    affected_files: List[str]
    
    # Risk assessment (preliminary, based on SCIP data)
    preliminary_risk_level: str  # "critical", "high", "medium", "low", "none"
    preliminary_risk_score: float
    
    # Breaking change indicators
    is_public_api: bool
    has_external_dependents: bool
    
    # SCIP confidence indicator
    scip_confidence: str  # "high", "medium", "low"
    scip_limitations: List[str] = field(default_factory=list)
    
    # Agent instructions for cross-file discovery
    cross_file_search: Optional[CrossFileSearchInstruction] = None
    
    # Guidance for risk reassessment
    reassessment_guidance: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "symbol_id": self.symbol_id,
            "symbol_name": self.symbol_name,
            "symbol_kind": self.symbol_kind,
            "file_path": self.file_path,
            "direct_dependents": self.direct_dependents,
            "transitive_dependents": self.transitive_dependents,
            "affected_files": self.affected_files,
            "preliminary_risk_level": self.preliminary_risk_level,
            "preliminary_risk_score": self.preliminary_risk_score,
            "is_public_api": self.is_public_api,
            "has_external_dependents": self.has_external_dependents,
            "scip_confidence": self.scip_confidence,
            "scip_limitations": self.scip_limitations,
            "cross_file_search_required": self.cross_file_search is not None,
            "reassessment_guidance": self.reassessment_guidance,
        }