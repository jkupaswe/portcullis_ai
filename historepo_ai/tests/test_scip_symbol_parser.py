"""
Unit tests for the type-first SCIP symbol parser.

Tests the centralized scip_symbol_parser module against real SCIP index data
to verify correct symbol type detection and name extraction.

Based on validation script: test_scip_parsing_validation.py
"""
import pytest
from services.scip.scip_symbol_parser import (
    SymbolType,
    ARCHITECTURAL_TYPES,
    determine_symbol_type,
    extract_descriptor,
    extract_name_by_type,
    parse_scip_symbol,
    extract_display_name,
    is_architectural_symbol,
    get_symbol_type_value,
    get_enclosing_scope,
)


class TestDetermineSymbolType:
    """Test type detection from SCIP symbol IDs."""
    
    def test_method_with_underscores(self):
        """Critical test: method names with underscores must not be truncated."""
        scip_id = "scip-python python . 1.0.0 app/MinifyRequest#validate_code_not_empty()."
        assert determine_symbol_type(scip_id) == SymbolType.METHOD
    
    def test_method_simple(self):
        scip_id = "scip-python python . 1.0.0 app/Response#process()."
        assert determine_symbol_type(scip_id) == SymbolType.METHOD
    
    def test_method_dunder(self):
        """Test __init__ and other dunder methods."""
        scip_id = "scip-python python . 1.0.0 app/Foo#__init__()."
        assert determine_symbol_type(scip_id) == SymbolType.METHOD
    
    def test_function(self):
        scip_id = "scip-python python . 1.0.0 app/health_check()."
        assert determine_symbol_type(scip_id) == SymbolType.FUNCTION
    
    def test_class(self):
        scip_id = "scip-python python . 1.0.0 app/MinifyRequest#"
        assert determine_symbol_type(scip_id) == SymbolType.CLASS
    
    def test_module(self):
        scip_id = "scip-python python . 1.0.0 `app.services`/"
        assert determine_symbol_type(scip_id) == SymbolType.MODULE
    
    def test_property(self):
        scip_id = "scip-python python . 1.0.0 app/Response#processing_time_ms."
        assert determine_symbol_type(scip_id) == SymbolType.PROPERTY
    
    def test_parameter(self):
        scip_id = "scip-python python . 1.0.0 app/func().(request)"
        assert determine_symbol_type(scip_id) == SymbolType.PARAMETER
    
    def test_method_parameter(self):
        """Parameters of methods should be detected as PARAMETER, not METHOD."""
        scip_id = "scip-python python . 1.0.0 app/Foo#validate_code_not_empty().(cls)"
        assert determine_symbol_type(scip_id) == SymbolType.PARAMETER
    
    def test_variable(self):
        scip_id = "scip-python python . 1.0.0 app/semantic_engine."
        assert determine_symbol_type(scip_id) == SymbolType.VARIABLE
    
    def test_local(self):
        scip_id = "local 99"
        assert determine_symbol_type(scip_id) == SymbolType.LOCAL
    
    def test_unknown(self):
        """Unrecognized patterns should return UNKNOWN."""
        scip_id = "something weird"
        assert determine_symbol_type(scip_id) == SymbolType.UNKNOWN


class TestExtractDisplayName:
    """Test display name extraction from SCIP symbol IDs."""
    
    def test_method_name_not_truncated(self):
        """Critical test: method names with underscores must not be truncated."""
        scip_id = "scip-python python . 1.0.0 app/MinifyRequest#validate_code_not_empty()."
        assert extract_display_name(scip_id) == "validate_code_not_empty"
    
    def test_method_multiple_underscores(self):
        scip_id = "scip-python python . 1.0.0 app/Foo#very_long_method_name_with_many_underscores()."
        assert extract_display_name(scip_id) == "very_long_method_name_with_many_underscores"
    
    def test_private_method(self):
        scip_id = "scip-python python . 1.0.0 app/Foo#_private_method()."
        assert extract_display_name(scip_id) == "_private_method"
    
    def test_dunder_method(self):
        scip_id = "scip-python python . 1.0.0 app/Foo#__init__()."
        assert extract_display_name(scip_id) == "__init__"
    
    def test_function(self):
        scip_id = "scip-python python . 1.0.0 app/health_check()."
        assert extract_display_name(scip_id) == "health_check"
    
    def test_function_with_underscores(self):
        scip_id = "scip-python python . 1.0.0 app/minify_python_code()."
        assert extract_display_name(scip_id) == "minify_python_code"
    
    def test_class(self):
        scip_id = "scip-python python . 1.0.0 app/ChainedTransformRequest#"
        assert extract_display_name(scip_id) == "ChainedTransformRequest"
    
    def test_class_with_backticks(self):
        scip_id = "scip-python python . 1.0.0 app/`MyClass`#"
        assert extract_display_name(scip_id) == "MyClass"
    
    def test_module(self):
        scip_id = "scip-python python . 1.0.0 `app.services.utils`/"
        assert extract_display_name(scip_id) == "utils"
    
    def test_property(self):
        scip_id = "scip-python python . 1.0.0 app/Response#processing_time_ms."
        assert extract_display_name(scip_id) == "processing_time_ms"
    
    def test_parameter(self):
        scip_id = "scip-python python . 1.0.0 app/func().(http_request)"
        assert extract_display_name(scip_id) == "http_request"
    
    def test_variable(self):
        scip_id = "scip-python python . 1.0.0 app/semantic_engine."
        assert extract_display_name(scip_id) == "semantic_engine"
    
    def test_local(self):
        scip_id = "local 99"
        assert extract_display_name(scip_id) == "99"
    
    def test_empty_string(self):
        assert extract_display_name("") == ""
    
    def test_single_char_names(self):
        """Test single character symbol names."""
        assert extract_display_name("scip-python python . 1.0.0 app/X#") == "X"
        assert extract_display_name("scip-python python . 1.0.0 app/X#y().") == "y"
        assert extract_display_name("scip-python python . 1.0.0 app/X#z.") == "z"


class TestParseScipSymbol:
    """Test the main entry point parse_scip_symbol()."""
    
    def test_returns_tuple(self):
        scip_id = "scip-python python . 1.0.0 app/Foo#bar()."
        result = parse_scip_symbol(scip_id)
        assert isinstance(result, tuple)
        assert len(result) == 3
    
    def test_method_is_architectural(self):
        scip_id = "scip-python python . 1.0.0 app/Foo#validate_code_not_empty()."
        name, symbol_type, is_arch = parse_scip_symbol(scip_id)
        assert name == "validate_code_not_empty"
        assert symbol_type == SymbolType.METHOD
        assert is_arch is True
    
    def test_function_is_architectural(self):
        scip_id = "scip-python python . 1.0.0 app/health_check()."
        name, symbol_type, is_arch = parse_scip_symbol(scip_id)
        assert name == "health_check"
        assert symbol_type == SymbolType.FUNCTION
        assert is_arch is True
    
    def test_class_is_architectural(self):
        scip_id = "scip-python python . 1.0.0 app/ChainedTransformRequest#"
        name, symbol_type, is_arch = parse_scip_symbol(scip_id)
        assert name == "ChainedTransformRequest"
        assert symbol_type == SymbolType.CLASS
        assert is_arch is True
    
    def test_module_is_architectural(self):
        scip_id = "scip-python python . 1.0.0 `app.services`/"
        name, symbol_type, is_arch = parse_scip_symbol(scip_id)
        assert name == "services"
        assert symbol_type == SymbolType.MODULE
        assert is_arch is True
    
    def test_parameter_not_architectural(self):
        scip_id = "scip-python python . 1.0.0 app/func().(request)"
        name, symbol_type, is_arch = parse_scip_symbol(scip_id)
        assert name == "request"
        assert symbol_type == SymbolType.PARAMETER
        assert is_arch is False
    
    def test_property_not_architectural(self):
        scip_id = "scip-python python . 1.0.0 app/Response#code."
        name, symbol_type, is_arch = parse_scip_symbol(scip_id)
        assert name == "code"
        assert symbol_type == SymbolType.PROPERTY
        assert is_arch is False
    
    def test_variable_not_architectural(self):
        scip_id = "scip-python python . 1.0.0 app/semantic_engine."
        name, symbol_type, is_arch = parse_scip_symbol(scip_id)
        assert name == "semantic_engine"
        assert symbol_type == SymbolType.VARIABLE
        assert is_arch is False
    
    def test_local_not_architectural(self):
        scip_id = "local 99"
        name, symbol_type, is_arch = parse_scip_symbol(scip_id)
        assert name == "99"
        assert symbol_type == SymbolType.LOCAL
        assert is_arch is False


class TestIsArchitecturalSymbol:
    """Test the is_architectural_symbol() helper function."""
    
    def test_method_is_architectural(self):
        assert is_architectural_symbol("scip-python python . 1.0.0 app/Foo#bar().") is True
    
    def test_function_is_architectural(self):
        assert is_architectural_symbol("scip-python python . 1.0.0 app/func().") is True
    
    def test_class_is_architectural(self):
        assert is_architectural_symbol("scip-python python . 1.0.0 app/Foo#") is True
    
    def test_module_is_architectural(self):
        assert is_architectural_symbol("scip-python python . 1.0.0 `app`/") is True
    
    def test_parameter_not_architectural(self):
        assert is_architectural_symbol("scip-python python . 1.0.0 app/f().(x)") is False
    
    def test_property_not_architectural(self):
        assert is_architectural_symbol("scip-python python . 1.0.0 app/C#x.") is False
    
    def test_local_not_architectural(self):
        assert is_architectural_symbol("local 99") is False


class TestExtractDescriptor:
    """Test descriptor extraction from SCIP IDs."""
    
    def test_standard_format(self):
        scip_id = "scip-python python . 1.0.0 app/Foo#bar()."
        assert extract_descriptor(scip_id) == "app/Foo#bar()."
    
    def test_local_format(self):
        scip_id = "local 99"
        assert extract_descriptor(scip_id) == "local 99"
    
    def test_short_format(self):
        scip_id = "scip-python"
        assert extract_descriptor(scip_id) == "scip-python"


class TestGetSymbolTypeValue:
    """Test the get_symbol_type_value() helper function."""
    
    def test_method(self):
        assert get_symbol_type_value("scip-python python . 1.0.0 app/Foo#bar().") == "method"
    
    def test_function(self):
        assert get_symbol_type_value("scip-python python . 1.0.0 app/func().") == "function"
    
    def test_class(self):
        assert get_symbol_type_value("scip-python python . 1.0.0 app/Foo#") == "class"
    
    def test_module(self):
        assert get_symbol_type_value("scip-python python . 1.0.0 `app`/") == "module"


class TestRealWorldScipData:
    """Test against real SCIP index data from actual projects."""
    
    # Test data from real SCIP index
    REAL_SYMBOLS = [
        # CLASSES
        ("scip-python python . 1.0.0 app/ChainedTransformRequest#", "ChainedTransformRequest", SymbolType.CLASS),
        ("scip-python python . 1.0.0 app/ChainedTransformResponse#", "ChainedTransformResponse", SymbolType.CLASS),
        ("scip-python python . 1.0.0 app/SemanticCompressionRequest#", "SemanticCompressionRequest", SymbolType.CLASS),
        
        # METHODS (with underscores - the problematic ones!)
        ("scip-python python . 1.0.0 app/ChainedTransformRequest#validate_code_not_empty().", "validate_code_not_empty", SymbolType.METHOD),
        ("scip-python python . 1.0.0 app/ChainedTransformRequest#validate_minify_depth().", "validate_minify_depth", SymbolType.METHOD),
        ("scip-python python . 1.0.0 app/SemanticCompressionRequest#validate_code_not_empty().", "validate_code_not_empty", SymbolType.METHOD),
        
        # FUNCTIONS
        ("scip-python python . 1.0.0 app/health_check().", "health_check", SymbolType.FUNCTION),
        ("scip-python python . 1.0.0 app/dashboard().", "dashboard", SymbolType.FUNCTION),
        ("scip-python python . 1.0.0 app/minify_python_code().", "minify_python_code", SymbolType.FUNCTION),
        
        # PROPERTIES
        ("scip-python python . 1.0.0 app/SynthLangStatsResponse#translation_method.", "translation_method", SymbolType.PROPERTY),
        ("scip-python python . 1.0.0 app/ChainedTransformResponse#processing_time_ms.", "processing_time_ms", SymbolType.PROPERTY),
        
        # PARAMETERS
        ("scip-python python . 1.0.0 app/ChainedTransformRequest#validate_code_not_empty().(cls)", "cls", SymbolType.PARAMETER),
        ("scip-python python . 1.0.0 app/minify_python_code().(http_request)", "http_request", SymbolType.PARAMETER),
        
        # VARIABLES
        ("scip-python python . 1.0.0 app/semantic_engine.", "semantic_engine", SymbolType.VARIABLE),
        
        # LOCAL
        ("local 99", "99", SymbolType.LOCAL),
    ]
    
    @pytest.mark.parametrize("scip_id,expected_name,expected_type", REAL_SYMBOLS)
    def test_real_symbol(self, scip_id, expected_name, expected_type):
        """Test parsing of real SCIP symbols."""
        actual_name, actual_type, _ = parse_scip_symbol(scip_id)
        assert actual_name == expected_name, f"Name mismatch for {scip_id}"
        assert actual_type == expected_type, f"Type mismatch for {scip_id}"


class TestEdgeCases:
    """Test edge cases and potential problem areas."""
    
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
        
        # Nested modules
        ("scip-python python . 1.0.0 `app.services.utils`/helper_func().", "helper_func", SymbolType.FUNCTION),
    ]
    
    @pytest.mark.parametrize("scip_id,expected_name,expected_type", EDGE_CASES)
    def test_edge_case(self, scip_id, expected_name, expected_type):
        """Test parsing of edge case symbols."""
        actual_name, actual_type, _ = parse_scip_symbol(scip_id)
        assert actual_name == expected_name, f"Name mismatch for {scip_id}"
        assert actual_type == expected_type, f"Type mismatch for {scip_id}"


class TestArchitecturalTypes:
    """Verify the ARCHITECTURAL_TYPES constant is correct."""
    
    def test_module_is_architectural(self):
        assert SymbolType.MODULE in ARCHITECTURAL_TYPES
    
    def test_class_is_architectural(self):
        assert SymbolType.CLASS in ARCHITECTURAL_TYPES
    
    def test_function_is_architectural(self):
        assert SymbolType.FUNCTION in ARCHITECTURAL_TYPES
    
    def test_method_is_architectural(self):
        assert SymbolType.METHOD in ARCHITECTURAL_TYPES
    
    def test_property_not_architectural(self):
        assert SymbolType.PROPERTY not in ARCHITECTURAL_TYPES
    
    def test_parameter_not_architectural(self):
        assert SymbolType.PARAMETER not in ARCHITECTURAL_TYPES
    
    def test_variable_not_architectural(self):
        assert SymbolType.VARIABLE not in ARCHITECTURAL_TYPES
    
    def test_local_not_architectural(self):
        assert SymbolType.LOCAL not in ARCHITECTURAL_TYPES
    
    def test_unknown_not_architectural(self):
        assert SymbolType.UNKNOWN not in ARCHITECTURAL_TYPES
    
    def test_exactly_four_architectural_types(self):
        """Ensure we have exactly 4 architectural types."""
        assert len(ARCHITECTURAL_TYPES) == 4


class TestGetEnclosingScope:
    """Tests for get_enclosing_scope() — enclosing scope resolution from SCIP IDs."""

    def test_python_method_enclosing_is_class(self):
        sid = "scip-python python . 1.0.0 `services.graph.dependency_graph`/RustworkxDependencyGraph#add_symbol()."
        assert get_enclosing_scope(sid) == "scip-python python . 1.0.0 `services.graph.dependency_graph`/RustworkxDependencyGraph#"

    def test_python_class_enclosing_is_module(self):
        sid = "scip-python python . 1.0.0 `services.graph.dependency_graph`/RustworkxDependencyGraph#"
        assert get_enclosing_scope(sid) == "scip-python python . 1.0.0 `services.graph.dependency_graph`/"

    def test_python_function_enclosing_is_module(self):
        sid = "scip-python python . 1.0.0 `utils`/format_commit_message()."
        assert get_enclosing_scope(sid) == "scip-python python . 1.0.0 `utils`/"

    def test_python_module_has_no_enclosing(self):
        sid = "scip-python python . 1.0.0 `services.graph.dependency_graph`/"
        assert get_enclosing_scope(sid) is None

    def test_python_parameter_returns_none(self):
        sid = "scip-python python . 1.0.0 `utils.logger`/MinifierLogger#log_error().(self)"
        assert get_enclosing_scope(sid) is None

    def test_typescript_method_enclosing_is_class(self):
        sid = "scip-typescript npm @portcullis/core 1.0.0 `src/services/auth.ts`/AuthService#validate()."
        assert get_enclosing_scope(sid) == "scip-typescript npm @portcullis/core 1.0.0 `src/services/auth.ts`/AuthService#"

    def test_typescript_class_enclosing_is_module(self):
        sid = "scip-typescript npm @portcullis/core 1.0.0 `src/services/auth.ts`/AuthService#"
        assert get_enclosing_scope(sid) == "scip-typescript npm @portcullis/core 1.0.0 `src/services/auth.ts`/"

    def test_nested_class_enclosing_is_outer_class(self):
        sid = "scip-python python . 1.0.0 `models`/Outer#Inner#"
        assert get_enclosing_scope(sid) == "scip-python python . 1.0.0 `models`/Outer#"

    def test_nested_class_method_enclosing_is_inner_class(self):
        sid = "scip-python python . 1.0.0 `models`/Outer#Inner#process()."
        assert get_enclosing_scope(sid) == "scip-python python . 1.0.0 `models`/Outer#Inner#"

    def test_typescript_backtick_quoted_names(self):
        """scip-typescript wraps file paths and dashed names in backticks."""
        sid = "scip-typescript npm @portcullis/core 1.0.0 `src/utils/date-helpers.ts`/formatDate()."
        assert get_enclosing_scope(sid) == "scip-typescript npm @portcullis/core 1.0.0 `src/utils/date-helpers.ts`/"

    def test_typescript_backtick_class_with_dashes(self):
        """Class names derived from filenames with dashes get backtick-wrapped in TS."""
        sid = "scip-typescript npm @portcullis/core 1.0.0 `src/components/my-component.tsx`/`MyComponent`#render()."
        assert get_enclosing_scope(sid) == "scip-typescript npm @portcullis/core 1.0.0 `src/components/my-component.tsx`/`MyComponent`#"

    def test_typescript_default_export_function(self):
        """Default exports in TS may have empty display names but valid SCIP IDs."""
        sid = "scip-typescript npm @portcullis/core 1.0.0 `src/index.ts`/default()."
        assert get_enclosing_scope(sid) == "scip-typescript npm @portcullis/core 1.0.0 `src/index.ts`/"

    def test_local_symbol_returns_none(self):
        assert get_enclosing_scope("local 42") is None

    def test_empty_string_returns_none(self):
        assert get_enclosing_scope("") is None
