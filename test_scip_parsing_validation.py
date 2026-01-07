#!/usr/bin/env python3
"""
Validation script for type-first SCIP symbol parsing approach.
Tests against real SCIP index data to verify the parsing strategy holds up at scale.

This script validates that the type-first approach:
1. Correctly identifies ALL symbol types from real SCIP data
2. Extracts names with 100% accuracy (no truncation)
3. Handles edge cases (underscores, private methods, nested modules)
4. Correctly filters architectural vs non-architectural symbols
"""

from typing import Optional, Tuple, List, Dict, Any
from dataclasses import dataclass
from enum import Enum
import json

# ============================================================================
# TYPE-FIRST PARSING IMPLEMENTATION
# ============================================================================

class SymbolType(Enum):
    MODULE = "module"
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    PROPERTY = "property"
    PARAMETER = "parameter"
    VARIABLE = "variable"
    LOCAL = "local"
    UNKNOWN = "unknown"


# Architectural types we care about for dependency tracking
ARCHITECTURAL_TYPES = frozenset({
    SymbolType.MODULE,
    SymbolType.CLASS,
    SymbolType.FUNCTION,
    SymbolType.METHOD,
})


def determine_symbol_type(scip_id: str) -> SymbolType:
    """
    Deterministic type detection using SCIP suffix patterns.

    Uses explicit has_hash/has_callable flags for self-documenting decision tree.
    This makes debugging straightforward - if extraction fails, you know exactly
    which rule matched and can trace the issue immediately.
    """
    s = scip_id.rstrip()

    # LOCAL: Not SCIP format, handle first
    if s.startswith("local "):
        return SymbolType.LOCAL

    # PARAMETER: ().(name) - most specific pattern, check first
    # Pattern: ...method().(param_name)
    if s.endswith(')') and '().(' in s:
        return SymbolType.PARAMETER

    # Extract structural markers for explicit decision tree
    has_hash = '#' in s          # Class membership indicator
    has_callable = '()' in s     # Callable indicator (function/method)

    # METHOD: has both # (class member) and () (callable)
    # Pattern: ...ClassName#method_name().
    if has_hash and has_callable and s.endswith('().'):
        return SymbolType.METHOD

    # FUNCTION: callable but no class membership
    # Pattern: .../function_name().
    if not has_hash and has_callable and s.endswith('().'):
        return SymbolType.FUNCTION

    # CLASS: ends with # (class definition, not member access)
    # Pattern: .../ClassName#
    if s.endswith('#'):
        return SymbolType.CLASS

    # PROPERTY: class member but not callable
    # Pattern: ...ClassName#property_name.
    if has_hash and not has_callable and s.endswith('.'):
        return SymbolType.PROPERTY

    # MODULE: package/module path
    # Pattern: `module.path`/
    if s.endswith('/'):
        return SymbolType.MODULE

    # VARIABLE: module-level, not a class member, not callable
    # Pattern: .../variable_name.
    if s.endswith('.') and not has_hash and not has_callable:
        return SymbolType.VARIABLE

    return SymbolType.UNKNOWN


def extract_descriptor(scip_id: str) -> str:
    """
    Extract the descriptor portion from a SCIP ID.
    Format: "scip-python python <manager> <version> <descriptor>"
    """
    if scip_id.startswith("local "):
        return scip_id

    parts = scip_id.split(' ', 4)
    if len(parts) >= 5:
        return parts[4]
    return scip_id


def extract_name_by_type(scip_id: str, symbol_type: SymbolType) -> str:
    """
    Type-specific name extraction - NO regex fallbacks needed.
    Each type has ONE deterministic extraction rule.
    """
    if symbol_type == SymbolType.LOCAL:
        # Local symbols: "local 99" -> "99" (or could return None)
        return scip_id.replace("local ", "")

    descriptor = extract_descriptor(scip_id)

    if symbol_type == SymbolType.METHOD:
        # Pattern: ...ClassName#method_name().
        # Extract between last # and ()
        hash_idx = descriptor.rfind('#')
        paren_idx = descriptor.rfind('()')
        if hash_idx != -1 and paren_idx != -1 and hash_idx < paren_idx:
            return descriptor[hash_idx + 1:paren_idx]

    elif symbol_type == SymbolType.FUNCTION:
        # Pattern: .../function_name().
        # Extract between last / and ()
        slash_idx = descriptor.rfind('/')
        paren_idx = descriptor.rfind('()')
        if slash_idx != -1 and paren_idx != -1 and slash_idx < paren_idx:
            name = descriptor[slash_idx + 1:paren_idx]
            return name.strip('`')

    elif symbol_type == SymbolType.CLASS:
        # Pattern: .../ClassName#
        # Extract between last / and #
        slash_idx = descriptor.rfind('/')
        hash_idx = descriptor.rfind('#')
        if slash_idx != -1 and hash_idx != -1 and slash_idx < hash_idx:
            name = descriptor[slash_idx + 1:hash_idx]
            return name.strip('`')

    elif symbol_type == SymbolType.MODULE:
        # Pattern: `module.path`/
        # Extract content within backticks, return last segment
        if '`' in descriptor:
            start = descriptor.find('`') + 1
            end = descriptor.find('`', start)
            if end != -1:
                module_path = descriptor[start:end]
                return module_path.split('.')[-1]
        # Fallback for non-backtick format
        slash_idx = descriptor.rfind('/')
        if slash_idx > 0:
            prev_slash = descriptor.rfind('/', 0, slash_idx)
            if prev_slash != -1:
                return descriptor[prev_slash + 1:slash_idx].strip('`')

    elif symbol_type == SymbolType.PARAMETER:
        # Pattern: ...method().(param_name)
        # Extract content between final ().( and )
        idx = descriptor.rfind('().(')
        if idx != -1:
            name_start = idx + 4
            name_end = descriptor.rfind(')')
            if name_end > name_start:
                return descriptor[name_start:name_end]

    elif symbol_type == SymbolType.PROPERTY:
        # Pattern: ...ClassName#property_name.
        # Extract between # and final .
        hash_idx = descriptor.rfind('#')
        if hash_idx != -1:
            name = descriptor[hash_idx + 1:].rstrip('.')
            return name.strip('`')

    elif symbol_type == SymbolType.VARIABLE:
        # Pattern: .../variable_name.
        # Extract between last / and .
        slash_idx = descriptor.rfind('/')
        if slash_idx != -1:
            name = descriptor[slash_idx + 1:].rstrip('.')
            return name.strip('`')

    return descriptor  # Fallback for unknown


def parse_scip_symbol(scip_id: str) -> Tuple[str, SymbolType, bool]:
    """
    Main entry point: Parse a SCIP symbol and return (name, type, is_architectural).
    """
    symbol_type = determine_symbol_type(scip_id)
    name = extract_name_by_type(scip_id, symbol_type)
    is_architectural = symbol_type in ARCHITECTURAL_TYPES
    return name, symbol_type, is_architectural


# ============================================================================
# TEST DATA FROM REAL SCIP INDEX
# ============================================================================

TEST_SYMBOLS = [
    # CLASSES
    ("scip-python python . 1.0.0 app/ChainedTransformRequest#", "ChainedTransformRequest", SymbolType.CLASS),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#", "ChainedTransformResponse", SymbolType.CLASS),
    ("scip-python python . 1.0.0 app/ChainedPipelineResponse#", "ChainedPipelineResponse", SymbolType.CLASS),
    ("scip-python python . 1.0.0 app/SemanticCompressionRequest#", "SemanticCompressionRequest", SymbolType.CLASS),
    ("scip-python python . 1.0.0 app/SemanticCompressionResponse#", "SemanticCompressionResponse", SymbolType.CLASS),
    ("scip-python python . 1.0.0 app/CompressionComparisonRequest#", "CompressionComparisonRequest", SymbolType.CLASS),
    ("scip-python python . 1.0.0 app/CompressionComparisonResponse#", "CompressionComparisonResponse", SymbolType.CLASS),
    ("scip-python python . 1.0.0 app/SynthLangStatsResponse#", "SynthLangStatsResponse", SymbolType.CLASS),

    # METHODS (with underscores - the problematic ones!)
    ("scip-python python . 1.0.0 app/ChainedTransformRequest#validate_code_not_empty().", "validate_code_not_empty", SymbolType.METHOD),
    ("scip-python python . 1.0.0 app/ChainedTransformRequest#validate_minify_depth().", "validate_minify_depth", SymbolType.METHOD),
    ("scip-python python . 1.0.0 app/SemanticCompressionRequest#validate_code_not_empty().", "validate_code_not_empty", SymbolType.METHOD),
    ("scip-python python . 1.0.0 app/CompressionComparisonRequest#validate_code_not_empty().", "validate_code_not_empty", SymbolType.METHOD),

    # FUNCTIONS (module-level)
    ("scip-python python . 1.0.0 app/health_check().", "health_check", SymbolType.FUNCTION),
    ("scip-python python . 1.0.0 app/dashboard().", "dashboard", SymbolType.FUNCTION),
    ("scip-python python . 1.0.0 app/minify_python_code().", "minify_python_code", SymbolType.FUNCTION),

    # PROPERTIES/FIELDS (with underscores)
    ("scip-python python . 1.0.0 app/SynthLangStatsResponse#translation_method.", "translation_method", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformRequest#code.", "code", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformRequest#minify_depth.", "minify_depth", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformRequest#compact.", "compact", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#original_code.", "original_code", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#minified_code.", "minified_code", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#final_translated.", "final_translated", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#translation_type.", "translation_type", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#original_size.", "original_size", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#original_tokens.", "original_tokens", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#minified_size.", "minified_size", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#minified_tokens.", "minified_tokens", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#minification_reduction_percent.", "minification_reduction_percent", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#final_size.", "final_size", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#final_tokens.", "final_tokens", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#overall_reduction_percent.", "overall_reduction_percent", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#processing_time_ms.", "processing_time_ms", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#minify_depth_used.", "minify_depth_used", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedTransformResponse#compact_mode.", "compact_mode", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedPipelineResponse#original_code.", "original_code", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedPipelineResponse#minification_stages.", "minification_stages", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedPipelineResponse#translation_stages.", "translation_stages", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedPipelineResponse#best_method.", "best_method", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedPipelineResponse#best_compression_tokens.", "best_compression_tokens", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedPipelineResponse#best_reduction_percent.", "best_reduction_percent", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedPipelineResponse#best_similarity_score.", "best_similarity_score", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedPipelineResponse#original_tokens.", "original_tokens", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedPipelineResponse#processing_time_ms.", "processing_time_ms", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/ChainedPipelineResponse#methods_analyzed.", "methods_analyzed", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionRequest#code.", "code", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionRequest#similarity_threshold.", "similarity_threshold", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionRequest#preserve_semantics.", "preserve_semantics", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionResponse#original_code.", "original_code", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionResponse#compressed_code.", "compressed_code", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionResponse#original_tokens.", "original_tokens", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionResponse#compressed_tokens.", "compressed_tokens", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionResponse#tokens_saved.", "tokens_saved", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionResponse#compression_ratio.", "compression_ratio", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionResponse#compression_percentage.", "compression_percentage", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionResponse#similarity_score.", "similarity_score", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionResponse#meets_threshold.", "meets_threshold", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionResponse#stage_breakdown.", "stage_breakdown", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/SemanticCompressionResponse#processing_time_ms.", "processing_time_ms", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/CompressionComparisonRequest#code.", "code", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/CompressionComparisonRequest#include_maximum.", "include_maximum", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/CompressionComparisonRequest#similarity_threshold.", "similarity_threshold", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/CompressionComparisonResponse#original.", "original", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/CompressionComparisonResponse#semantic_compression.", "semantic_compression", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/CompressionComparisonResponse#maximum_compression.", "maximum_compression", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/CompressionComparisonResponse#recommendation.", "recommendation", SymbolType.PROPERTY),
    ("scip-python python . 1.0.0 app/CompressionComparisonResponse#analysis.", "analysis", SymbolType.PROPERTY),

    # PARAMETERS
    ("scip-python python . 1.0.0 app/ChainedTransformRequest#validate_code_not_empty().(cls)", "cls", SymbolType.PARAMETER),
    ("scip-python python . 1.0.0 app/ChainedTransformRequest#validate_code_not_empty().(v)", "v", SymbolType.PARAMETER),
    ("scip-python python . 1.0.0 app/ChainedTransformRequest#validate_minify_depth().(cls)", "cls", SymbolType.PARAMETER),
    ("scip-python python . 1.0.0 app/ChainedTransformRequest#validate_minify_depth().(v)", "v", SymbolType.PARAMETER),
    ("scip-python python . 1.0.0 app/SemanticCompressionRequest#validate_code_not_empty().(cls)", "cls", SymbolType.PARAMETER),
    ("scip-python python . 1.0.0 app/SemanticCompressionRequest#validate_code_not_empty().(v)", "v", SymbolType.PARAMETER),
    ("scip-python python . 1.0.0 app/CompressionComparisonRequest#validate_code_not_empty().(cls)", "cls", SymbolType.PARAMETER),
    ("scip-python python . 1.0.0 app/CompressionComparisonRequest#validate_code_not_empty().(v)", "v", SymbolType.PARAMETER),
    ("scip-python python . 1.0.0 app/minify_python_code().(request)", "request", SymbolType.PARAMETER),
    ("scip-python python . 1.0.0 app/minify_python_code().(http_request)", "http_request", SymbolType.PARAMETER),

    # VARIABLES (module-level)
    ("scip-python python . 1.0.0 app/semantic_engine.", "semantic_engine", SymbolType.VARIABLE),

    # LOCAL (should be filtered out)
    ("local 99", "99", SymbolType.LOCAL),
    ("local 100", "100", SymbolType.LOCAL),
    ("local 101", "101", SymbolType.LOCAL),
    ("local 157", "157", SymbolType.LOCAL),
]

# Additional edge cases to test
EDGE_CASES = [
    # Multiple underscores
    ("scip-python python . 1.0.0 app/Foo#very_long_method_name_with_many_underscores().",
     "very_long_method_name_with_many_underscores", SymbolType.METHOD),

    # Single character names
    ("scip-python python . 1.0.0 app/X#", "X", SymbolType.CLASS),
    ("scip-python python . 1.0.0 app/X#y().", "y", SymbolType.METHOD),
    ("scip-python python . 1.0.0 app/X#z.", "z", SymbolType.PROPERTY),

    # Names starting with underscore (private)
    ("scip-python python . 1.0.0 app/Foo#_private_method().", "_private_method", SymbolType.METHOD),
    ("scip-python python . 1.0.0 app/Foo#__dunder_method__().", "__dunder_method__", SymbolType.METHOD),
    ("scip-python python . 1.0.0 app/Foo#_private_attr.", "_private_attr", SymbolType.PROPERTY),

    # Nested modules (hypothetical but possible)
    ("scip-python python . 1.0.0 `app.services.utils`/helper_func().", "helper_func", SymbolType.FUNCTION),
]

# ============================================================================
# RAW SCIP DATA FROM USER'S INDEX (for scale testing)
# ============================================================================

RAW_SCIP_DATA = '''
[{"symbol": "scip-python python . 1.0.0 app/SynthLangStatsResponse#translation_method.", "display_name": "", "documentation": ["```python\\n(variable) translation_method: Unknown | str\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "local 99", "display_name": "", "documentation": ["```python\\n(function) description: Unknown\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedTransformRequest#", "display_name": "", "documentation": ["```python\\nclass ChainedTransformRequest(BaseModel):\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedTransformRequest#code.", "display_name": "", "documentation": ["```python\\n(variable) code: Unknown | str\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "local 100", "display_name": "", "documentation": ["```python\\n(function) description: Unknown\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "local 101", "display_name": "", "documentation": ["```python\\n(function) min_length: Unknown\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "local 102", "display_name": "", "documentation": ["```python\\n(function) max_length: Unknown\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedTransformRequest#minify_depth.", "display_name": "", "documentation": ["```python\\n(variable) minify_depth: Unknown | int | None\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "local 103", "display_name": "", "documentation": ["```python\\n(function) description: Unknown\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedTransformRequest#compact.", "display_name": "", "documentation": ["```python\\n(variable) compact: Unknown | bool | None\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "local 104", "display_name": "", "documentation": ["```python\\n(function) description: Unknown\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedTransformRequest#validate_code_not_empty().", "display_name": "", "documentation": ["```python\\n@validator('code')\\ndef validate_code_not_empty(\\n  cls,\\n  v\\n):\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedTransformRequest#validate_code_not_empty().(cls)", "display_name": "", "documentation": [], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedTransformRequest#validate_code_not_empty().(v)", "display_name": "", "documentation": [], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedTransformRequest#validate_minify_depth().", "display_name": "", "documentation": ["```python\\n@validator('minify_depth')\\ndef validate_minify_depth(\\n  cls,\\n  v\\n):\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedTransformRequest#validate_minify_depth().(cls)", "display_name": "", "documentation": [], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedTransformRequest#validate_minify_depth().(v)", "display_name": "", "documentation": [], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedTransformResponse#", "display_name": "", "documentation": ["```python\\nclass ChainedTransformResponse(BaseModel):\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedTransformResponse#original_code.", "display_name": "", "documentation": ["```python\\n(variable) original_code: Unknown | str\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/ChainedPipelineResponse#", "display_name": "", "documentation": ["```python\\nclass ChainedPipelineResponse(BaseModel):\\n```", "Comprehensive pipeline analysis response with all transformation stages"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/health_check().", "display_name": "", "documentation": ["```python\\n@app.get(\\"/health\\", response_model=HealthResponse, tags=[\\"Health\\"])\\nasync def health_check(): # -> HealthResponse:\\n```", "Health check endpoint to verify service status."], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/dashboard().", "display_name": "", "documentation": ["```python\\n@app.get(\\"/dashboard\\", response_class=HTMLResponse, tags=[\\"Dashboard\\"])\\nasync def dashboard(): # -> str:\\n```", "Interactive web dashboard for demos"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/minify_python_code().", "display_name": "", "documentation": ["```python\\n@app.post(\\"/minify\\", response_model=MinifyResponse, tags=[\\"Minification\\"])\\nasync def minify_python_code(\\n  request: MinifyRequest,\\n  http_request: Request\\n): # -> MinifyResponse:\\n```"], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/minify_python_code().(request)", "display_name": "", "documentation": [], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/minify_python_code().(http_request)", "display_name": "", "documentation": [], "signature_documentation": "", "enclosing_symbol": ""}, {"symbol": "scip-python python . 1.0.0 app/semantic_engine.", "display_name": "", "documentation": ["```python\\nengine.semantic_compression_engine.SemanticAwareCompressionEngine\\n```"], "signature_documentation": "", "enclosing_symbol": ""}]
'''


def test_raw_scip_data():
    """Test parsing against the raw SCIP data provided by the user."""
    print()
    print("=" * 80)
    print("RAW SCIP DATA SCALE TEST")
    print("=" * 80)
    print()

    data = json.loads(RAW_SCIP_DATA)

    # Expected outputs for validation
    expected_results = {
        # Properties
        "scip-python python . 1.0.0 app/SynthLangStatsResponse#translation_method.":
            ("translation_method", SymbolType.PROPERTY),
        "scip-python python . 1.0.0 app/ChainedTransformRequest#code.":
            ("code", SymbolType.PROPERTY),
        "scip-python python . 1.0.0 app/ChainedTransformRequest#minify_depth.":
            ("minify_depth", SymbolType.PROPERTY),
        "scip-python python . 1.0.0 app/ChainedTransformRequest#compact.":
            ("compact", SymbolType.PROPERTY),
        "scip-python python . 1.0.0 app/ChainedTransformResponse#original_code.":
            ("original_code", SymbolType.PROPERTY),

        # Classes
        "scip-python python . 1.0.0 app/ChainedTransformRequest#":
            ("ChainedTransformRequest", SymbolType.CLASS),
        "scip-python python . 1.0.0 app/ChainedTransformResponse#":
            ("ChainedTransformResponse", SymbolType.CLASS),
        "scip-python python . 1.0.0 app/ChainedPipelineResponse#":
            ("ChainedPipelineResponse", SymbolType.CLASS),

        # Methods (THE CRITICAL ONES WITH UNDERSCORES!)
        "scip-python python . 1.0.0 app/ChainedTransformRequest#validate_code_not_empty().":
            ("validate_code_not_empty", SymbolType.METHOD),
        "scip-python python . 1.0.0 app/ChainedTransformRequest#validate_minify_depth().":
            ("validate_minify_depth", SymbolType.METHOD),

        # Parameters
        "scip-python python . 1.0.0 app/ChainedTransformRequest#validate_code_not_empty().(cls)":
            ("cls", SymbolType.PARAMETER),
        "scip-python python . 1.0.0 app/ChainedTransformRequest#validate_code_not_empty().(v)":
            ("v", SymbolType.PARAMETER),
        "scip-python python . 1.0.0 app/minify_python_code().(request)":
            ("request", SymbolType.PARAMETER),
        "scip-python python . 1.0.0 app/minify_python_code().(http_request)":
            ("http_request", SymbolType.PARAMETER),

        # Functions
        "scip-python python . 1.0.0 app/health_check().":
            ("health_check", SymbolType.FUNCTION),
        "scip-python python . 1.0.0 app/dashboard().":
            ("dashboard", SymbolType.FUNCTION),
        "scip-python python . 1.0.0 app/minify_python_code().":
            ("minify_python_code", SymbolType.FUNCTION),

        # Variables
        "scip-python python . 1.0.0 app/semantic_engine.":
            ("semantic_engine", SymbolType.VARIABLE),
    }

    passed = 0
    failed = 0
    failures = []

    # Track architectural vs non-architectural
    architectural_count = 0
    non_architectural_count = 0
    local_count = 0

    for item in data:
        scip_id = item["symbol"]

        # Parse the symbol
        actual_name, actual_type, is_architectural = parse_scip_symbol(scip_id)

        # Track counts
        if actual_type == SymbolType.LOCAL:
            local_count += 1
        elif is_architectural:
            architectural_count += 1
        else:
            non_architectural_count += 1

        # Check if we have expected value for this symbol
        if scip_id in expected_results:
            expected_name, expected_type = expected_results[scip_id]

            if actual_name == expected_name and actual_type == expected_type:
                passed += 1
            else:
                failed += 1
                failures.append({
                    "scip_id": scip_id,
                    "expected": (expected_name, expected_type.value),
                    "actual": (actual_name, actual_type.value),
                })

    # Print results
    print(f"Symbols parsed: {len(data)}")
    print(f"  - LOCAL (filtered): {local_count}")
    print(f"  - Architectural: {architectural_count}")
    print(f"  - Non-architectural: {non_architectural_count}")
    print()
    print(f"Validated against expected: {passed + failed}")
    print(f"  - Passed: {passed}")
    print(f"  - Failed: {failed}")
    print()

    if failures:
        print("FAILURES:")
        for f in failures:
            print(f"  {f['scip_id']}")
            print(f"    Expected: {f['expected']}")
            print(f"    Actual:   {f['actual']}")
            print()
    else:
        print("✓ All validated symbols parsed correctly!")

    return len(failures) == 0


def run_validation():
    """Run validation tests and report results."""
    print("=" * 80)
    print("SCIP SYMBOL PARSING VALIDATION")
    print("=" * 80)
    print()

    all_tests = TEST_SYMBOLS + EDGE_CASES
    passed = 0
    failed = 0
    failures = []

    # Group by type for reporting
    type_counts = {t: {"passed": 0, "failed": 0} for t in SymbolType}

    for scip_id, expected_name, expected_type in all_tests:
        actual_name, actual_type, is_architectural = parse_scip_symbol(scip_id)

        type_match = actual_type == expected_type
        name_match = actual_name == expected_name

        if type_match and name_match:
            passed += 1
            type_counts[expected_type]["passed"] += 1
        else:
            failed += 1
            type_counts[expected_type]["failed"] += 1
            failures.append({
                "scip_id": scip_id,
                "expected_type": expected_type,
                "actual_type": actual_type,
                "expected_name": expected_name,
                "actual_name": actual_name,
                "type_match": type_match,
                "name_match": name_match,
            })

    # Print results by type
    print("RESULTS BY SYMBOL TYPE:")
    print("-" * 60)
    for symbol_type in SymbolType:
        counts = type_counts[symbol_type]
        total = counts["passed"] + counts["failed"]
        if total > 0:
            arch_marker = " [ARCH]" if symbol_type in ARCHITECTURAL_TYPES else ""
            status = "✓" if counts["failed"] == 0 else "✗"
            print(f"  {status} {symbol_type.value:12}{arch_marker}: {counts['passed']}/{total} passed")
    print()

    # Print overall results
    print("OVERALL RESULTS:")
    print("-" * 60)
    total = passed + failed
    pct = (passed / total * 100) if total > 0 else 0
    print(f"  Total: {passed}/{total} ({pct:.1f}%)")
    print()

    # Print failures
    if failures:
        print("FAILURES:")
        print("-" * 60)
        for f in failures:
            print(f"  SCIP ID: {f['scip_id']}")
            if not f['type_match']:
                print(f"    Type: expected {f['expected_type'].value}, got {f['actual_type'].value}")
            if not f['name_match']:
                print(f"    Name: expected '{f['expected_name']}', got '{f['actual_name']}'")
            print()

    # Architectural filtering stats
    print("ARCHITECTURAL SYMBOL FILTERING:")
    print("-" * 60)
    arch_symbols = [s for s in all_tests if s[2] in ARCHITECTURAL_TYPES]
    non_arch_symbols = [s for s in all_tests if s[2] not in ARCHITECTURAL_TYPES]
    print(f"  Architectural symbols: {len(arch_symbols)}")
    print(f"  Non-architectural (filtered): {len(non_arch_symbols)}")
    print()

    # Summary
    if failed == 0:
        print("✓ ALL TESTS PASSED - Type-first parsing approach validated!")
    else:
        print(f"✗ {failed} tests failed - review and fix the parsing logic")

    return failed == 0


def demonstrate_parsing():
    """Demonstrate the parsing with a few examples."""
    print()
    print("=" * 80)
    print("PARSING DEMONSTRATION")
    print("=" * 80)
    print()

    demo_symbols = [
        "scip-python python . 1.0.0 app/ChainedTransformRequest#validate_code_not_empty().",
        "scip-python python . 1.0.0 app/SemanticCompressionResponse#processing_time_ms.",
        "scip-python python . 1.0.0 app/health_check().",
        "scip-python python . 1.0.0 app/CompressionComparisonRequest#",
        "scip-python python . 1.0.0 app/minify_python_code().(request)",
        "local 99",
    ]

    for scip_id in demo_symbols:
        name, symbol_type, is_arch = parse_scip_symbol(scip_id)
        arch_str = "[ARCHITECTURAL]" if is_arch else "[filtered]"
        print(f"Input:  {scip_id}")
        print(f"Output: name='{name}', type={symbol_type.value}, {arch_str}")
        print()


if __name__ == "__main__":
    success = run_validation()
    raw_success = test_raw_scip_data()
    demonstrate_parsing()

    # Final summary
    print()
    print("=" * 80)
    print("FINAL SUMMARY")
    print("=" * 80)
    if success and raw_success:
        print("✓ ALL TESTS PASSED")
        print()
        print("The type-first parsing approach is validated and ready for implementation.")
        print("Key benefits:")
        print("  1. Deterministic type detection using suffix analysis")
        print("  2. Type-specific extraction rules (no regex fallbacks)")
        print("  3. Built-in architectural filtering")
        print("  4. Zero truncation issues with underscored names")
    else:
        print("✗ SOME TESTS FAILED - Review the output above")

    exit(0 if (success and raw_success) else 1)
