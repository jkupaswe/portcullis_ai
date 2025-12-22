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
        patterns_formatted = "\n".join(f"  - `{p}`" for p in self.search_patterns[:5])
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
    
    def to_compact_search_command(self) -> str:
        """Generate a compact search command for the agent."""
        # Primary pattern - usually the most useful one
        primary_pattern = self.search_patterns[0] if self.search_patterns else self.symbol_name
        extensions = " ".join(f"--include='*{ext}'" for ext in self.file_extensions)
        excludes = " ".join(f"--exclude-dir='{p.replace('**/', '')}'" for p in self.exclude_patterns if '**/' in p)
        
        return f"""
**Quick Search Command:**
```bash
grep -rn "{self.symbol_name}" . {extensions} {excludes}
Or use VS Code search:

Search: {self.symbol_name}

Files to include: {', '.join('*' + ext for ext in self.file_extensions)}

Files to exclude: {', '.join(self.exclude_patterns)}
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
class CrossFileSearchResult:
    """Result of agent's cross-file search for risk reassessment."""
    symbol_name: str
    files_found: List[str]              # Files containing references
    reference_count: int                # Total references found
    critical_path_hits: List[str]       # Files in critical paths (api, handlers, etc.)
    test_file_hits: List[str]           # Test files with references

    # Risk adjustment
    original_risk_level: str
    adjusted_risk_level: str
    adjustment_reason: str

    def to_summary(self) -> str:
        """Generate human-readable summary."""
        critical_warning = ""
        if self.critical_path_hits:
            critical_warning = f"\n⚠️ **Critical path files affected:** {', '.join(f'' for f in self.critical_path_hits[:5])}"
        
        test_note = ""
        if self.test_file_hits:
            test_note = f"\n✅ **Test coverage exists:** {len(self.test_file_hits)} test file(s)"
        
        return f"""
Cross-File Search Results: {self.symbol_name}
Metric	Value
Files with references	{len(self.files_found)}
Total references	{self.reference_count}
Original risk	{self.original_risk_level.upper()}
Adjusted risk	{self.adjusted_risk_level.upper()}
{critical_warning}{test_note}	
Adjustment reason: {self.adjustment_reason}
"""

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
        
@dataclass
class AgenticSearchContext:
    """
    Context provided to the agent for performing and interpreting cross-file searches.

    This is the complete package the agent needs to:
    1. Perform the search
    2. Interpret results
    3. Adjust risk assessment
    4. Make safe refactoring decisions
    """

    # The symbol being analyzed
    symbol_name: str
    symbol_kind: str
    source_file: str

    # SCIP analysis results
    scip_dependents: int
    scip_affected_files: List[str]
    scip_confidence: str
    preliminary_risk: str

    # Search instructions
    search_instruction: CrossFileSearchInstruction

    # Critical path patterns to watch for
    critical_path_patterns: List[str] = field(default_factory=lambda: [
        "api/", "routes/", "handlers/", "views/", "endpoints/",
        "controllers/", "services/", "core/", "main.py", "app.py",
        "__init__.py"
    ])

    def to_full_agent_prompt(self) -> str:
        """Generate complete agent instructions for cross-file search workflow."""
        return f"""
    🔍 Cross-File Dependency Analysis Required
    Context
    You are analyzing {self.symbol_name} (a {self.symbol_kind}) in {self.source_file}.

    SCIP Static Analysis Results:

    Dependents found: {self.scip_dependents}
    Affected files: {len(self.scip_affected_files)}
    Analysis confidence: {self.scip_confidence.upper()}
    Preliminary risk: {self.preliminary_risk.upper()}
    {self._confidence_warning()}

    Step 1: Perform Cross-File Search
    {self.search_instruction.to_compact_search_command()}

    What to look for:
    {chr(10).join(f"- {p}" for p in self.search_instruction.usage_patterns)}

    Step 2: Categorize Findings
    After searching, categorize the files you find:

    Critical Path Files (HIGH IMPACT)
    Files matching these patterns require extra caution:
    {chr(10).join(f"- {p}" for p in self.critical_path_patterns)}

    Test Files (GOOD - indicates coverage)
    test_*.py, *_test.py, tests/
    Regular Source Files
    All other .py files
    Step 3: Adjust Risk Assessment
    Use this table to adjust the preliminary risk of {self.preliminary_risk.upper()}:

    Cross-File Refs	Critical Path Hits	New Risk Level
    0	0	Keep: {self.preliminary_risk.upper()}
    1-3	0	{self._bump_risk(1)}
    1-3	1+	{self._bump_risk(2)}
    4-10	Any	HIGH
    10+	Any	CRITICAL
    Step 4: Report Findings
    After completing the search, report:
    ### Cross-File Search Complete

    **Symbol:** `{self.symbol_name}`
    **Files found:** [list files]
    **Critical path hits:** [list any]
    **Adjusted risk:** [NEW_RISK_LEVEL]

    **Safe to proceed:** [YES/NO/WITH_CAUTION]
    **Recommended actions:** [list]
    Step 5: For Agentic Refactoring
    If proceeding with changes:

    ✅ Update ALL files identified (SCIP + cross-file search)
    ✅ Pay special attention to critical path files
    ✅ Ensure test files are updated if interface changes
    ✅ Consider adding deprecation warnings before removal
    ✅ Run tests after changes
    Files to update (from SCIP):
    {chr(10).join(f"- {f}" for f in self.scip_affected_files[:10])}
    {"" if len(self.scip_affected_files) <= 10 else f"- ...and {len(self.scip_affected_files) - 10} more"}

    Plus any additional files found via cross-file search.
    """

    def _confidence_warning(self) -> str:
        """Generate appropriate warning based on confidence level."""
        if self.scip_confidence == "low":
            return """
            ⚠️ LOW CONFIDENCE WARNING

            SCIP's static analysis likely missed cross-file references.
            Cross-file search is REQUIRED before making changes.
            The actual risk may be significantly higher than reported.
            """
        elif self.scip_confidence == "medium":
            return """
            ⚡ MEDIUM CONFIDENCE

            Some cross-file references may not be captured.
            Cross-file search is recommended for accurate risk assessment.
            """
        else:
            return """
            ✅ HIGH CONFIDENCE

            SCIP analysis appears complete, but cross-file search
            is still recommended for critical changes.
            """
            
    def _bump_risk(self, levels: int) -> str:
        """Calculate bumped risk level."""
        risk_order = ["none", "low", "medium", "high", "critical"]
        current_idx = risk_order.index(self.preliminary_risk) if self.preliminary_risk in risk_order else 0
        new_idx = min(current_idx + levels, len(risk_order) - 1)
        return risk_order[new_idx].upper()