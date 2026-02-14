"""
Test that reference occurrences create caller->callee edges.

Comprehensive stress tests and edge cases for:
- SCIP symbol role detection (definitions vs references)
- Symbol type detection (methods, functions, classes)
- Symbol ID canonicalization (fixing truncated IDs)
- In-degree tracking (callers/dependents)
- Instantiation edge creation
- Graph building from SCIP indices
"""
import pytest
import sys
import os
from typing import Dict, List, Any
from collections import defaultdict
from unittest.mock import Mock, AsyncMock, patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from services.temporal.dependency_tracker import (
    is_definition,
    is_reference,
    is_method_or_function_symbol,
    is_class_symbol,
    canonicalize_scip_id,
    SCIPSymbolRole,
    is_architectural_symbol,
    ARCHITECTURAL_CATEGORIES,
    DependencyTracker,
)

from services.graph import (
    create_dependency_graph,
    RustworkxDependencyGraph,
    HAS_NETWORKX_GRAPH,
)


# ============== Symbol Role Detection Tests ==============

class TestSymbolRoleDetection:
    """Test SCIP symbol role helpers."""
    
    def test_definition_role(self):
        assert is_definition(1) is True
        assert is_definition(0) is False
        assert is_definition(8) is False
    
    def test_reference_role(self):
        assert is_reference(8) is True  # ReadAccess
        assert is_reference(1) is False  # Definition
        assert is_reference(0) is False  # None
    
    # ---- Stress tests for combined role bitmasks ----
    
    def test_definition_with_write_access(self):
        """Definition + WriteAccess (e.g., x = 5)"""
        roles = SCIPSymbolRole.DEFINITION | SCIPSymbolRole.WRITE_ACCESS  # 1 | 4 = 5
        assert is_definition(roles) is True
        assert is_reference(roles) is False
    
    def test_import_role(self):
        """Import role should be a reference, not definition"""
        roles = SCIPSymbolRole.IMPORT  # 2
        assert is_definition(roles) is False
        assert is_reference(roles) is True
    
    def test_read_and_write_access(self):
        """ReadAccess + WriteAccess (e.g., x += 1)"""
        roles = SCIPSymbolRole.READ_ACCESS | SCIPSymbolRole.WRITE_ACCESS  # 8 | 4 = 12
        assert is_definition(roles) is False
        assert is_reference(roles) is True
    
    def test_generated_symbol(self):
        """Generated symbols (e.g., compiler-generated)"""
        roles = SCIPSymbolRole.GENERATED  # 16
        assert is_definition(roles) is False
        assert is_reference(roles) is True
    
    def test_test_symbol(self):
        """Test symbols"""
        roles = SCIPSymbolRole.TEST  # 32
        assert is_definition(roles) is False
        assert is_reference(roles) is True
    
    def test_all_roles_combined(self):
        """All roles combined (unlikely but valid)"""
        roles = (SCIPSymbolRole.DEFINITION | SCIPSymbolRole.IMPORT | 
                 SCIPSymbolRole.WRITE_ACCESS | SCIPSymbolRole.READ_ACCESS |
                 SCIPSymbolRole.GENERATED | SCIPSymbolRole.TEST)  # 63
        assert is_definition(roles) is True  # Definition bit is set
        assert is_reference(roles) is False
    
    def test_zero_role(self):
        """Zero role (no role assigned)"""
        assert is_definition(0) is False
        assert is_reference(0) is False  # Not a valid reference either


# ============== Symbol Type Detection Tests ==============

class TestSymbolTypeDetection:
    """Test SCIP symbol type detection."""
    
    def test_method_symbol(self):
        assert is_method_or_function_symbol(
            "scip-python python . 1.0.0 `module`/Class#method()."
        ) is True
    
    def test_function_symbol(self):
        assert is_method_or_function_symbol(
            "scip-python python . 1.0.0 `module`/function()."
        ) is True
    
    def test_parameter_not_method(self):
        assert is_method_or_function_symbol(
            "scip-python python . 1.0.0 `module`/Class#method().(self)"
        ) is False
    
    def test_class_symbol(self):
        assert is_class_symbol(
            "scip-python python . 1.0.0 `module`/ClassName#"
        ) is True
    
    def test_method_not_class(self):
        assert is_class_symbol(
            "scip-python python . 1.0.0 `module`/Class#method()."
        ) is False
    
    # ---- Stress tests for edge cases ----
    
    def test_nested_class_method(self):
        """Method in a nested class"""
        symbol = "scip-python python . 1.0.0 `module`/OuterClass#InnerClass#method()."
        assert is_method_or_function_symbol(symbol) is True
        assert is_class_symbol(symbol) is False
    
    def test_static_method(self):
        """Static method (same pattern as regular method)"""
        symbol = "scip-python python . 1.0.0 `module`/Class#static_method()."
        assert is_method_or_function_symbol(symbol) is True
    
    def test_dunder_method(self):
        """Dunder methods like __init__"""
        symbol = "scip-python python . 1.0.0 `module`/Class#__init__()."
        assert is_method_or_function_symbol(symbol) is True
    
    def test_property_getter(self):
        """Property getter (looks like a method)"""
        symbol = "scip-python python . 1.0.0 `module`/Class#my_property()."
        assert is_method_or_function_symbol(symbol) is True
    
    def test_lambda_function(self):
        """Lambda function (if represented as a function)"""
        symbol = "scip-python python . 1.0.0 `module`/Class#method().<lambda>()."
        assert is_method_or_function_symbol(symbol) is True
    
    def test_local_variable_not_function(self):
        """Local variable should not match"""
        symbol = "scip-python python . 1.0.0 `module`/Class#method().local_var"
        assert is_method_or_function_symbol(symbol) is False
    
    def test_class_attribute(self):
        """Class attribute (not a method)"""
        symbol = "scip-python python . 1.0.0 `module`/Class#attribute."
        assert is_method_or_function_symbol(symbol) is False
        assert is_class_symbol(symbol) is False
    
    def test_module_level_constant(self):
        """Module-level constant"""
        symbol = "scip-python python . 1.0.0 `module`/CONSTANT"
        assert is_method_or_function_symbol(symbol) is False
        assert is_class_symbol(symbol) is False
    
    def test_empty_symbol(self):
        """Empty symbol string"""
        assert is_method_or_function_symbol("") is False
        assert is_class_symbol("") is False
    
    def test_none_symbol(self):
        """None as symbol"""
        assert is_method_or_function_symbol(None) is False
        assert is_class_symbol(None) is False
    
    def test_malformed_symbol_no_scheme(self):
        """Symbol without scip- prefix"""
        symbol = "python . 1.0.0 `module`/Class#method()."
        # Should still work based on pattern matching
        assert is_method_or_function_symbol(symbol) is True
    
    def test_stdlib_class(self):
        """Standard library class"""
        symbol = "scip-python python python-stdlib 3.10 builtins/Exception#"
        assert is_class_symbol(symbol) is True
    
    def test_stdlib_method(self):
        """Standard library method"""
        symbol = "scip-python python python-stdlib 3.10 logging/Logger#info()."
        assert is_method_or_function_symbol(symbol) is True
    
    def test_parameter_self(self):
        """Self parameter should not be a method"""
        symbol = "scip-python python . 1.0.0 `module`/Class#__init__().(self)"
        assert is_method_or_function_symbol(symbol) is False
    
    def test_parameter_with_type_hint(self):
        """Parameter with complex name"""
        symbol = "scip-python python . 1.0.0 `module`/function().(arg_name)"
        assert is_method_or_function_symbol(symbol) is False


# ============== Canonicalization Tests ==============

class TestCanonicalization:
    """Test SCIP ID canonicalization."""
    
    def test_truncated_method_call(self):
        result = canonicalize_scip_id(
            "scip-python python . 1.0.0 `module`/Class#method("
        )
        assert result.endswith("().")
    
    def test_missing_trailing_dot(self):
        result = canonicalize_scip_id(
            "scip-python python . 1.0.0 `module`/Class#method()"
        )
        assert result.endswith("().")
    
    def test_already_canonical(self):
        original = "scip-python python . 1.0.0 `module`/Class#method()."
        assert canonicalize_scip_id(original) == original
    
    # ---- Stress tests for edge cases ----
    
    def test_truncated_at_various_points(self):
        """Truncation at different points"""
        # Truncated right after (
        result1 = canonicalize_scip_id(
            "scip-python python . 1.0.0 `engine`/CAI3#resolve_content("
        )
        assert result1.endswith("().")
        
        # Has ) but missing .
        result2 = canonicalize_scip_id(
            "scip-python python . 1.0.0 `engine`/CAI3#resolve_content()"
        )
        assert result2.endswith("().")
    
    def test_class_symbol_unchanged(self):
        """Class symbols should not be modified"""
        original = "scip-python python . 1.0.0 `module`/ClassName#"
        result = canonicalize_scip_id(original)
        assert result == original
    
    def test_module_symbol_unchanged(self):
        """Module symbols should not be modified"""
        original = "scip-python python . 1.0.0 `module.submodule`/"
        result = canonicalize_scip_id(original)
        assert result == original
    
    def test_non_scip_symbol_unchanged(self):
        """Non-SCIP symbols should pass through unchanged"""
        original = "local 0"
        result = canonicalize_scip_id(original)
        assert result == original
    
    def test_empty_string(self):
        """Empty string should return empty"""
        assert canonicalize_scip_id("") == ""
    
    def test_none_input(self):
        """None should return None"""
        assert canonicalize_scip_id(None) is None
    
    def test_whitespace_handling(self):
        """Trailing whitespace should be stripped"""
        result = canonicalize_scip_id(
            "scip-python python . 1.0.0 `module`/Class#method()   "
        )
        assert result.endswith("().")
        assert not result.endswith(" ")
    
    def test_parameter_symbol_not_modified(self):
        """Parameter symbols should not be incorrectly modified"""
        original = "scip-python python . 1.0.0 `module`/Class#method().(self)"
        result = canonicalize_scip_id(original)
        # Should NOT add extra )
        assert result == original
    
    def test_deeply_nested_method(self):
        """Nested class method truncation fix"""
        truncated = "scip-python python . 1.0.0 `module`/Outer#Inner#method("
        result = canonicalize_scip_id(truncated)
        assert result.endswith("().")
    
    def test_function_truncation(self):
        """Top-level function truncation (no # before ()"""
        truncated = "scip-python python . 1.0.0 `module`/my_function("
        result = canonicalize_scip_id(truncated)
        # Current implementation only fixes when # is present
        # This tests the current behavior
        assert truncated == result or result.endswith("().")


# ============== Architectural Symbol Filtering Tests ==============

class TestArchitecturalFiltering:
    """Test architectural symbol filtering."""
    
    def test_class_is_architectural(self):
        assert is_architectural_symbol("class", "scip-python python . 1.0.0 `mod`/C#") is True
    
    def test_function_is_architectural(self):
        assert is_architectural_symbol("function", "scip-python python . 1.0.0 `mod`/f().") is True
    
    def test_method_is_architectural(self):
        assert is_architectural_symbol("method", "scip-python python . 1.0.0 `mod`/C#m().") is True
    
    def test_module_is_architectural(self):
        assert is_architectural_symbol("module", "scip-python python . 1.0.0 `mod`/") is True
    
    def test_parameter_not_architectural(self):
        assert is_architectural_symbol("parameter", "scip-python python . 1.0.0 `mod`/f().(x)") is False
    
    def test_variable_not_architectural(self):
        assert is_architectural_symbol("variable", "scip-python python . 1.0.0 `mod`/var") is False
    
    def test_local_not_architectural(self):
        assert is_architectural_symbol("local", "local 0") is False
    
    def test_constant_not_architectural(self):
        assert is_architectural_symbol("constant", "scip-python python . 1.0.0 `mod`/CONST") is False
    
    def test_stdlib_symbol_not_architectural(self):
        """Standard library symbols should be excluded"""
        assert is_architectural_symbol(
            "class", 
            "scip-python python python-stdlib 3.10 builtins/Exception#"
        ) is False
    
    def test_local_project_symbol_is_architectural(self):
        """Local project symbols with correct category should be included"""
        assert is_architectural_symbol(
            "class",
            "scip-python python . 1.0.0 `mymodule`/MyClass#"
        ) is True
    
    def test_architectural_categories_immutable(self):
        """ARCHITECTURAL_CATEGORIES should be immutable"""
        assert isinstance(ARCHITECTURAL_CATEGORIES, frozenset)
        with pytest.raises(AttributeError):
            ARCHITECTURAL_CATEGORIES.add("new_category")


# ============== Graph Building Integration Tests ==============

@pytest.mark.skipif(not HAS_NETWORKX_GRAPH, reason="No graph library available")
class TestGraphBuilding:
    """Integration tests for graph building from SCIP indices."""
    
    @pytest.fixture
    def mock_scip_index(self) -> Dict[str, Any]:
        """Create a mock SCIP index with realistic data."""
        return {
            "documents": [
                {
                    "relative_path": "src/service.py",
                    "symbols": [
                        {"symbol": "scip-python python . 1.0.0 `service`/ServiceClass#"},
                        {"symbol": "scip-python python . 1.0.0 `service`/ServiceClass#process()."},
                        {"symbol": "scip-python python . 1.0.0 `service`/ServiceClass#helper()."},
                    ],
                    "occurrences": [
                        # Class definition
                        {
                            "symbol": "scip-python python . 1.0.0 `service`/ServiceClass#",
                            "symbol_roles": 1,  # Definition
                            "range": [10, 0, 50]
                        },
                        # Method definition: process
                        {
                            "symbol": "scip-python python . 1.0.0 `service`/ServiceClass#process().",
                            "symbol_roles": 1,  # Definition
                            "range": [15, 4, 30]
                        },
                        # Method definition: helper
                        {
                            "symbol": "scip-python python . 1.0.0 `service`/ServiceClass#helper().",
                            "symbol_roles": 1,  # Definition
                            "range": [35, 4, 45]
                        },
                        # Reference: process calls helper (inside process method)
                        {
                            "symbol": "scip-python python . 1.0.0 `service`/ServiceClass#helper().",
                            "symbol_roles": 8,  # ReadAccess (reference)
                            "range": [20, 8, 20]
                        },
                    ]
                },
                {
                    "relative_path": "src/client.py",
                    "symbols": [
                        {"symbol": "scip-python python . 1.0.0 `client`/ClientClass#"},
                        {"symbol": "scip-python python . 1.0.0 `client`/ClientClass#run()."},
                    ],
                    "occurrences": [
                        # Import: client.py imports ServiceClass from service.py
                        {
                            "symbol": "scip-python python . 1.0.0 `service`/ServiceClass#",
                            "symbol_roles": 2,  # ROLE_IMPORT
                            "range": [1, 0, 30]
                        },
                        # Class definition
                        {
                            "symbol": "scip-python python . 1.0.0 `client`/ClientClass#",
                            "symbol_roles": 1,
                            "range": [5, 0, 40]
                        },
                        # Method definition: run
                        {
                            "symbol": "scip-python python . 1.0.0 `client`/ClientClass#run().",
                            "symbol_roles": 1,
                            "range": [10, 4, 35]
                        },
                        # Reference: run instantiates ServiceClass
                        {
                            "symbol": "scip-python python . 1.0.0 `service`/ServiceClass#",
                            "symbol_roles": 8,  # ReadAccess
                            "range": [15, 8, 15]
                        },
                        # Reference: run calls ServiceClass.process
                        {
                            "symbol": "scip-python python . 1.0.0 `service`/ServiceClass#process().",
                            "symbol_roles": 8,  # ReadAccess
                            "range": [16, 8, 16]
                        },
                    ]
                }
            ]
        }
    
    @pytest.fixture
    def dependency_tracker(self):
        """Create a dependency tracker with mocked services."""
        mock_git = Mock()
        mock_git.repo.working_dir = "/tmp/test_repo"
        mock_scip = Mock()
        mock_scip.repo_id = "test_repo"
        mock_scip.store = Mock()
        
        tracker = DependencyTracker(mock_git, mock_scip)
        return tracker
    
    def test_nodes_created_from_definitions(self, dependency_tracker, mock_scip_index):
        """Test that nodes are created only from definitions."""
        graph = dependency_tracker._build_graph_from_index(mock_scip_index, "abc123")
        
        # Should have nodes for classes and methods
        assert graph.has_symbol("scip-python python . 1.0.0 `service`/ServiceClass#")
        assert graph.has_symbol("scip-python python . 1.0.0 `service`/ServiceClass#process().")
        assert graph.has_symbol("scip-python python . 1.0.0 `service`/ServiceClass#helper().")
        assert graph.has_symbol("scip-python python . 1.0.0 `client`/ClientClass#")
        assert graph.has_symbol("scip-python python . 1.0.0 `client`/ClientClass#run().")
    
    def test_edges_created_from_references(self, dependency_tracker, mock_scip_index):
        """Test that edges are created from references."""
        graph = dependency_tracker._build_graph_from_index(mock_scip_index, "abc123")
        
        # process -> helper (call within same class)
        deps = graph.get_dependencies("scip-python python . 1.0.0 `service`/ServiceClass#process().")
        helper_id = "scip-python python . 1.0.0 `service`/ServiceClass#helper()."
        assert helper_id in deps, f"Expected edge process->helper, got deps: {deps}"
    
    def test_cross_file_edges(self, dependency_tracker, mock_scip_index):
        """Test edges created across files."""
        graph = dependency_tracker._build_graph_from_index(mock_scip_index, "abc123")
        
        # run -> ServiceClass (instantiation)
        # run -> process (call)
        run_deps = graph.get_dependencies("scip-python python . 1.0.0 `client`/ClientClass#run().")
        
        assert "scip-python python . 1.0.0 `service`/ServiceClass#" in run_deps
        assert "scip-python python . 1.0.0 `service`/ServiceClass#process()." in run_deps
    
    def test_in_degree_tracking(self, dependency_tracker, mock_scip_index):
        """Test that in-degree (callers/dependents) is tracked correctly."""
        graph = dependency_tracker._build_graph_from_index(mock_scip_index, "abc123")
        
        # ServiceClass.process is called by ClientClass.run
        # So process should have dependents
        process_id = "scip-python python . 1.0.0 `service`/ServiceClass#process()."
        dependents = graph.get_dependents(process_id)
        
        run_id = "scip-python python . 1.0.0 `client`/ClientClass#run()."
        assert run_id in dependents, f"Expected run() to be a dependent of process(), got: {dependents}"
    
    def test_instantiation_creates_edge(self, dependency_tracker, mock_scip_index):
        """Test that class instantiation creates an edge."""
        graph = dependency_tracker._build_graph_from_index(mock_scip_index, "abc123")
        
        # run() references ServiceClass (instantiation)
        run_deps = graph.get_dependencies("scip-python python . 1.0.0 `client`/ClientClass#run().")
        service_class_id = "scip-python python . 1.0.0 `service`/ServiceClass#"
        
        assert service_class_id in run_deps
    
    def test_no_self_edges(self, dependency_tracker):
        """Test that self-edges are not created."""
        index = {
            "documents": [{
                "relative_path": "src/recursive.py",
                "symbols": [
                    {"symbol": "scip-python python . 1.0.0 `recursive`/recurse()."}
                ],
                "occurrences": [
                    # Definition
                    {
                        "symbol": "scip-python python . 1.0.0 `recursive`/recurse().",
                        "symbol_roles": 1,
                        "range": [1, 0, 10]
                    },
                    # Self-reference (recursive call)
                    {
                        "symbol": "scip-python python . 1.0.0 `recursive`/recurse().",
                        "symbol_roles": 8,
                        "range": [5, 4, 5]
                    },
                ]
            }]
        }
        
        graph = dependency_tracker._build_graph_from_index(index, "def456")
        
        # Should not have self-edge
        recurse_id = "scip-python python . 1.0.0 `recursive`/recurse()."
        deps = graph.get_dependencies(recurse_id)
        assert recurse_id not in deps
    
    def test_truncated_symbol_ids_normalized(self, dependency_tracker):
        """Test that truncated symbol IDs are normalized to canonical form."""
        index = {
            "documents": [{
                "relative_path": "src/truncated.py",
                "symbols": [
                    {"symbol": "scip-python python . 1.0.0 `truncated`/Caller#call()."},
                    {"symbol": "scip-python python . 1.0.0 `truncated`/Target#method()."},
                ],
                "occurrences": [
                    # Caller definition
                    {
                        "symbol": "scip-python python . 1.0.0 `truncated`/Caller#call().",
                        "symbol_roles": 1,
                        "range": [1, 0, 10]
                    },
                    # Target definition
                    {
                        "symbol": "scip-python python . 1.0.0 `truncated`/Target#method().",
                        "symbol_roles": 1,
                        "range": [15, 0, 25]
                    },
                    # Reference with TRUNCATED symbol ID (missing ).)
                    {
                        "symbol": "scip-python python . 1.0.0 `truncated`/Target#method(",
                        "symbol_roles": 8,
                        "range": [5, 4, 5]
                    },
                ]
            }]
        }
        
        graph = dependency_tracker._build_graph_from_index(index, "ghi789")
        
        # The truncated reference should be normalized and create an edge
        caller_id = "scip-python python . 1.0.0 `truncated`/Caller#call()."
        caller_deps = graph.get_dependencies(caller_id)
        
        # Should connect to the canonical target
        canonical_target = "scip-python python . 1.0.0 `truncated`/Target#method()."
        assert canonical_target in caller_deps, \
            f"Truncated ID should be normalized. Got deps: {caller_deps}"


# ============== Enclosing Definition Finder Tests ==============

class TestEnclosingDefinitionFinder:
    """Test the _find_enclosing_definition helper."""
    
    @pytest.fixture
    def tracker(self):
        """Create a tracker for testing."""
        mock_git = Mock()
        mock_git.repo.working_dir = "/tmp/test"
        mock_scip = Mock()
        return DependencyTracker(mock_git, mock_scip)
    
    def test_find_enclosing_method(self, tracker):
        """Reference inside a method should find that method."""
        definitions = [
            {"symbol_id": "class#", "line": 1, "end_line": 50, "category": "class"},
            {"symbol_id": "class#method().", "line": 10, "end_line": 30, "category": "method"},
        ]
        
        # Line 20 is inside the method
        result = tracker._find_enclosing_definition("file.py", 20, definitions)
        assert result == "class#method()."
    
    def test_find_enclosing_class_not_method(self, tracker):
        """Reference outside methods but inside class should find class."""
        definitions = [
            {"symbol_id": "class#", "line": 1, "end_line": 50, "category": "class"},
            {"symbol_id": "class#method().", "line": 10, "end_line": 30, "category": "method"},
        ]
        
        # Line 5 is inside class but before method
        result = tracker._find_enclosing_definition("file.py", 5, definitions)
        assert result == "class#"
    
    def test_nested_methods_prefers_inner(self, tracker):
        """Nested scopes should prefer the innermost one."""
        definitions = [
            {"symbol_id": "outer().", "line": 1, "end_line": 100, "category": "function"},
            {"symbol_id": "inner().", "line": 20, "end_line": 40, "category": "function"},
        ]
        
        # Line 30 is inside inner
        result = tracker._find_enclosing_definition("file.py", 30, definitions)
        assert result == "inner()."
    
    def test_no_enclosing_definition(self, tracker):
        """Line outside all definitions returns None."""
        definitions = [
            {"symbol_id": "func().", "line": 10, "end_line": 20, "category": "function"},
        ]
        
        # Line 5 is before any definition
        result = tracker._find_enclosing_definition("file.py", 5, definitions)
        assert result is None
    
    def test_empty_definitions(self, tracker):
        """Empty definitions list returns None."""
        result = tracker._find_enclosing_definition("file.py", 10, [])
        assert result is None
    
    def test_exact_start_line_match(self, tracker):
        """Reference on the exact start line of a definition."""
        definitions = [
            {"symbol_id": "func().", "line": 10, "end_line": 20, "category": "function"},
        ]
        
        result = tracker._find_enclosing_definition("file.py", 10, definitions)
        assert result == "func()."
    
    def test_exact_end_line_match(self, tracker):
        """Reference on the exact end line of a definition."""
        definitions = [
            {"symbol_id": "func().", "line": 10, "end_line": 20, "category": "function"},
        ]
        
        result = tracker._find_enclosing_definition("file.py", 20, definitions)
        assert result == "func()."


# ============== Module Symbol ID Generation Tests ==============

class TestModuleSymbolIdGeneration:
    """Test module symbol ID generation from file paths."""
    
    @pytest.fixture
    def tracker(self):
        mock_git = Mock()
        mock_git.repo.working_dir = "/tmp/test"
        mock_scip = Mock()
        return DependencyTracker(mock_git, mock_scip)
    
    def test_simple_module(self, tracker):
        result = tracker._make_module_symbol_id("module.py")
        assert result == "scip-python python . 1.0.0 `module`/"
    
    def test_nested_module(self, tracker):
        result = tracker._make_module_symbol_id("src/services/my_service.py")
        assert result == "scip-python python . 1.0.0 `src.services.my_service`/"
    
    def test_deeply_nested_module(self, tracker):
        result = tracker._make_module_symbol_id("a/b/c/d/e/f.py")
        assert result == "scip-python python . 1.0.0 `a.b.c.d.e.f`/"
    
    def test_windows_path_separators(self, tracker):
        result = tracker._make_module_symbol_id("src\\services\\my_service.py")
        assert result == "scip-python python . 1.0.0 `src.services.my_service`/"


# ============== Stress Tests for Large Indices ==============

@pytest.mark.skipif(not HAS_NETWORKX_GRAPH, reason="No graph library available")
class TestLargeIndexPerformance:
    """Stress tests with large SCIP indices."""
    
    @pytest.fixture
    def large_index(self) -> Dict[str, Any]:
        """Generate a moderately large SCIP index for stress testing."""
        documents = []
        
        # Generate 10 files with 10 classes each (reduced from 50x20 for faster tests)
        for file_idx in range(10):
            occurrences = []
            symbols = []
            
            for class_idx in range(10):
                class_id = f"scip-python python . 1.0.0 `module{file_idx}`/Class{class_idx}#"
                symbols.append({"symbol": class_id})
                occurrences.append({
                    "symbol": class_id,
                    "symbol_roles": 1,  # Definition
                    "range": [class_idx * 50, 0, class_idx * 50 + 45]
                })
                
                # Add 5 methods per class
                for method_idx in range(5):
                    method_id = f"{class_id}method{method_idx}()."
                    symbols.append({"symbol": method_id})
                    
                    method_line = class_idx * 50 + method_idx * 8 + 5
                    occurrences.append({
                        "symbol": method_id,
                        "symbol_roles": 1,
                        "range": [method_line, 4, method_line + 6]
                    })
                    
                    # Each method calls methods from other classes (cross-class references)
                    if class_idx > 0:
                        target_class = f"scip-python python . 1.0.0 `module{file_idx}`/Class{class_idx - 1}#"
                        target_method = f"{target_class}method0()."
                        occurrences.append({
                            "symbol": target_method,
                            "symbol_roles": 8,  # Reference
                            "range": [method_line + 2, 8, method_line + 2]
                        })
            
            documents.append({
                "relative_path": f"src/module{file_idx}.py",
                "symbols": symbols,
                "occurrences": occurrences
            })
        
        return {"documents": documents}
    
    def test_large_index_builds_without_error(self, large_index):
        """Test that a large index can be processed without errors."""
        mock_git = Mock()
        mock_git.repo.working_dir = "/tmp/test"
        mock_scip = Mock()
        tracker = DependencyTracker(mock_git, mock_scip)
        
        # Should complete without error
        graph = tracker._build_graph_from_index(large_index, "stress_test")
        
        # Verify some nodes exist (updated for 10x10 index)
        assert graph.has_symbol("scip-python python . 1.0.0 `module0`/Class0#")
        assert graph.has_symbol("scip-python python . 1.0.0 `module9`/Class9#method4().")
    
    def test_many_cross_references(self, large_index):
        """Test that many cross-references are handled correctly."""
        mock_git = Mock()
        mock_git.repo.working_dir = "/tmp/test"
        mock_scip = Mock()
        tracker = DependencyTracker(mock_git, mock_scip)
        
        graph = tracker._build_graph_from_index(large_index, "stress_test")
        
        # Verify edges exist from Class1.method0 to Class0.method0
        caller = "scip-python python . 1.0.0 `module0`/Class1#method0()."
        callee = "scip-python python . 1.0.0 `module0`/Class0#method0()."
        
        deps = graph.get_dependencies(caller)
        assert callee in deps


if __name__ == "__main__":
    pytest.main([__file__, "-v"])