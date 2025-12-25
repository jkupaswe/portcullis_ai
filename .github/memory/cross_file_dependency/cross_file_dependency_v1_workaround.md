# Cross-File Dependency Detection: V1 Workaround

## Date: January 2025

---

## 1. The Problem: SCIP Cross-File Reference Limitations

### Root Cause
SCIP (Sourcegraph Code Intelligence Protocol) provides excellent **in-file** semantic understanding but has known limitations with cross-file references, particularly for dynamically-typed languages like Python:

1. **Dynamic typing** makes static analysis difficult
2. **Import aliasing** and re-exports obscure reference chains
3. **Indirect references** through factory functions aren't captured
4. **Runtime-determined dependencies** are invisible to static analysis

### Symptoms
- `predict_change_impact` reports "No dependents found" when dependents exist
- Breaking changes in other files go undetected
- Agentic refactoring breaks code in files not identified as dependents
- Risk assessments underestimate actual impact

---

## 2. The V1 Solution: Hybrid SCIP + Agent Regex

### Architecture
┌─────────────────────────────────────────────────────────────────────┐
│ predict_change_impact │
├─────────────────────────────────────────────────────────────────────┤
│ Phase 1: SCIP Analysis (In-File + Known Cross-File) │
│ ┌─────────────────────────────────────────────────────────────┐ │
│ │ • Symbol resolution via graph │ │
│ │ • In-file dependents from dependency graph │ │
│ │ • Known cross-file edges from indexed references │ │
│ │ • Preliminary risk calculation │ │
│ └─────────────────────────────────────────────────────────────┘ │
│ ↓ │
│ Phase 2: Agent Instruction for Cross-File Discovery │
│ ┌─────────────────────────────────────────────────────────────┐ │
│ │ • Generate regex patterns for symbol usage │ │
│ │ • Provide search instructions in response │ │
│ │ • Include context for risk re-assessment │ │
│ └─────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────┘


### Key Insight
**Don't over-engineer the solution.** The AI agent already has powerful search capabilities—we just need to tell it what to search for and why.

---

## 3. Implementation Components

### 3.1 New Data Structures

#### `CrossFileSearchInstruction`
```python
@dataclass
class CrossFileSearchInstruction:
    symbol_name: str                    # Display name to search for
    search_patterns: List[str]          # Regex patterns to use
    file_extensions: List[str]          # File types to search
    exclude_patterns: List[str]         # Paths to exclude
    context_lines: int                  # Lines of context to capture
    search_rationale: str               # Why this search is needed
    usage_patterns: List[str]           # Examples of how symbol might be used

### `EnhancedImpactAnalysis`
@dataclass
class EnhancedImpactAnalysis:
    # Core SCIP data
    symbol_id: str
    symbol_name: str
    direct_dependents: int
    transitive_dependents: int
    
    # Risk assessment
    preliminary_risk_level: str
    preliminary_risk_score: float
    
    # SCIP confidence
    scip_confidence: str  # "high", "medium", "low"
    scip_limitations: List[str]
    
    # Agent instructions
    cross_file_search: Optional[CrossFileSearchInstruction]
    reassessment_guidance: str

3.2 Pattern Generator
Location: src/services/temporal/cross_file_pattern_generator.py

Pattern Strategy by Symbol Type:

Category	Patterns Generated
CLASS	Import, instantiation, type hints, inheritance, isinstance checks
FUNCTION	Import, call, assignment
METHOD	Attribute access (.method()
MODULE	import/from statements
Example patterns for a class MyClass:
    [
    r"from\s+{module}\s+import\s+.*\bMyClass\b",  # Import
    r"\bMyClass\s*\(",                              # Instantiation
    r":\s*MyClass\b",                               # Type hint
    r"->\s*MyClass\b",                              # Return type
    r"class\s+\w+\s*\([^)]*MyClass[^)]*\)",        # Inheritance
]

3.3 SCIP Confidence Assessment
Location: src/services/temporal/scip_confidence.py

Confidence Factors:

Factor	Impact
Zero dependents for public symbol	LOW confidence
Few dependents (<3) for public symbol	MEDIUM confidence
Symbol in __init__.py	Reduced confidence (re-exports)
Symbol in API/handler file	Reduced confidence (external callers)
Method calls	Reduced confidence (dynamic dispatch)
Always include: Python dynamic typing limitation warning

4. Testing Lessons Learned
4.1 ResolvedSymbolInfo Requires qualified_name
Problem: Tests failed with TypeError: missing required positional argument: 'qualified_name'

Root Cause: The ResolvedSymbolInfo from symbol_name_resolver.py requires qualified_name, but test fixtures omitted it.

Fix: Always provide qualified_name when creating ResolvedSymbolInfo:
# ❌ Wrong
symbol_info = ResolvedSymbolInfo(
    scip_id="test-id",
    display_name="TestSymbol",
    category=SymbolCategory.CLASS,
    kind="class",
)

# ✅ Correct
symbol_info = ResolvedSymbolInfo(
    scip_id="test-id",
    display_name="TestSymbol",
    qualified_name="module.TestSymbol",  # Required!
    category=SymbolCategory.CLASS,
    kind="class",
)

4.2 Pattern Matching Assertions
Problem: Tests like assert any("class.*MyClass" in p for p in patterns) failed

Root Cause: The test was checking if a regex pattern (like "class.*MyClass") appeared as a substring in the generated patterns. But the actual generated pattern is r"class\s+\w+\s*\([^)]*MyClass[^)]*\)".

Fix: Check for the semantic components, not literal regex strings:
# ❌ Wrong - checking for literal regex as substring
assert any("class.*MyClass" in p for p in instruction.search_patterns)

# ✅ Correct - checking that both components exist
assert any("MyClass" in p and "class" in p for p in instruction.search_patterns)

5. Module Organization
New Files Created
src/
├── models/
│   └── cross_file_search.py          # CrossFileSearchInstruction, EnhancedImpactAnalysis
├── services/
│   └── temporal/
│       ├── cross_file_pattern_generator.py  # Pattern generation logic
│       └── scip_confidence.py               # Confidence assessment
tests/
└── test_cross_file_pattern_gen_and_scip_confidence.py

Updated __init__.py Exports
Both __init__.py and __init__.py need try/except imports with HAS_* flags for graceful degradation:
try:
    from .cross_file_pattern_generator import (
        CrossFilePatternGenerator,
        get_pattern_generator,
    )
    HAS_CROSS_FILE_PATTERNS = True
except ImportError:
    HAS_CROSS_FILE_PATTERNS = False
    CrossFilePatternGenerator = None
    get_pattern_generator = None


6. Agent Workflow Integration
Expected Flow
Agent calls predict_change_impact("SymbolToChange")

MCP returns enhanced response:
# Impact Analysis: `SymbolToChange`

## Phase 1: SCIP-Based Analysis
| Direct Dependents | 3 |
| SCIP Confidence | ⚠️ MEDIUM |

## 🔍 Cross-File Reference Search Required
**Search Patterns:**
- `from\s+module\s+import\s+.*\bSymbolToChange\b`
- `\bSymbolToChange\s*\(`

**After finding additional references, reassess risk...**
Agent performs regex search using VS Code's search capability

Agent reassesses risk based on combined findings

Agent proceeds with refactoring (or declines if risk too high)

For Agentic Refactoring
The response includes explicit guidance:

Complete cross-file search first
Combine SCIP + regex results
Update ALL dependent files
Run tests covering all dependents
Consider deprecation warnings
7. Risk Reassessment Guide
Provided in every response:

Additional Refs Found	Risk Adjustment
0	Keep current risk level
1-3	Increase by one level
4-10	Mark as HIGH
10+	Mark as CRITICAL
8. Key Design Principles
8.1 Don't Over-Engineer
This is a V1 workaround. The agent already has search capabilities—leverage them.

8.2 Explicit > Implicit
Tell the agent exactly what patterns to search for and why. Don't assume it will figure it out.

8.3 Graceful Degradation
All new modules use HAS_* flags and try/except imports so the system works even if cross-file search components fail to load.

8.4 Transparent Limitations
Every response includes SCIP confidence level and known limitations. Never hide uncertainty.

8.5 Actionable Output
Every response includes:

What was found (SCIP analysis)
What might be missing (limitations)
How to find more (search patterns)
How to interpret results (risk reassessment guide)
9. Future Enhancements (V2+)
Agent feedback loop: Agent reports found references back to MCP for caching
Pattern learning: Track which patterns find actual references
Language expansion: TypeScript, Go, Rust pattern generators
IDE integration: Direct integration with VS Code search API (if available via MCP)
10. Quick Reference: File Locations

Component	Path
Data models	src/models/cross_file_search.py
Pattern generator	src/services/temporal/cross_file_pattern_generator.py
Confidence assessor	src/services/temporal/scip_confidence.py
Tool handler	temporal_tools.py (_handle_predict_change_impact)
Tests	tests/test_cross_file_pattern_gen_and_scip_confidence.py
This memory doc	cross_file_dependency_v1_workaround.md