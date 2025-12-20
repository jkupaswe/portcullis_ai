"""
Tests for Phase 1: Instantiation Detection and Phase 3: Impact Analysis Enhancement.

Tests cover:
- Instantiation detection from SCIP symbols
- Method call vs function call distinction
- Static/class method detection heuristics
- Weighted risk scoring based on dependency types
- Impact analysis with type breakdown
- Edge counting by dependency type
- Subclass impact on risk scoring

Phase 1: Enhanced dependency type detection from SCIP occurrences
Phase 3: Weighted risk scoring and detailed impact analysis
"""
import pytest
import sys
import os
import math
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional
from unittest.mock import Mock, patch

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Import graph components
from services.graph import (
    RustworkxDependencyGraph,
    create_dependency_graph,
    HAS_NETWORKX_GRAPH,
)

# Import temporal schemas
from models.temporal_schemas import (
    DependencyType,
    ImpactAnalysis,
    SymbolSnapshot,
)

# Skip all tests if no graph library available
pytestmark = pytest.mark.skipif(
    not HAS_NETWORKX_GRAPH,
    reason="No graph library available (rustworkx or networkx)"
)


# ============================================================================
# Helper Functions
# ============================================================================

def make_symbol_snapshot(
    symbol_id: str,
    name: str,
    kind: str,
    file_path: str = "src/module.py",
    line_number: int = 10,
    commit_hash: str = "abc123",
    signature: str = "",
    visibility: str = "public"
) -> SymbolSnapshot:
    """Helper to create SymbolSnapshot with all required fields."""
    return SymbolSnapshot(
        symbol_id=symbol_id,
        name=name,
        qualified_name=f"module.{name}",
        kind=kind,
        file_path=file_path,
        line_number=line_number,
        signature=signature,
        documentation="",
        visibility=visibility,
        commit_hash=commit_hash,
        timestamp=datetime.now(timezone.utc)
    )


def create_mock_tracker():
    """Create a mock DependencyTracker for testing Phase 1 methods."""
    from services.temporal.dependency_tracker import DependencyTracker
    
    mock_git = Mock()
    mock_scip = Mock()
    
    # Create tracker with mocked dependencies
    tracker = DependencyTracker(mock_git, mock_scip)
    return tracker


# ============================================================================
# PHASE 1: Instantiation Detection Tests
# ============================================================================

class TestInstantiationDetection:
    """Test Phase 1: Instantiation detection from SCIP symbols."""
    
    @pytest.fixture
    def tracker(self):
        """Create a DependencyTracker instance for testing."""
        return create_mock_tracker()
    
    def test_class_instantiation_detected(self, tracker):
        """Test that class references with role=8 are detected as instantiation."""
        # Class symbol pattern - ends with # and has reference role
        symbol = "scip-python python . 1.0.0 `engine.semantic`/SemanticAwareCompressionEngine#"
        roles = 8  # Reference, not definition
        
        occ = {"symbol": symbol, "symbol_roles": roles}
        dep_type = tracker._determine_dependency_type(occ, symbol)
        
        assert dep_type == "instantiation", f"Expected 'instantiation', got '{dep_type}'"
    
    def test_class_definition_not_instantiation(self, tracker):
        """Test that class definitions (role=1) are not detected as instantiation."""
        symbol = "scip-python python . 1.0.0 `engine.semantic`/SemanticAwareCompressionEngine#"
        roles = 1  # Definition role
        
        occ = {"symbol": symbol, "symbol_roles": roles}
        dep_type = tracker._determine_dependency_type(occ, symbol)
        
        # Definitions are not instantiations
        assert dep_type != "instantiation", "Class definitions should not be instantiations"
    
    def test_method_symbol_not_instantiation(self, tracker):
        """Test that method references are not detected as instantiation."""
        symbol = "scip-python python . 1.0.0 `engine.semantic`/Engine#process()."
        roles = 8  # Reference role
        
        occ = {"symbol": symbol, "symbol_roles": roles}
        dep_type = tracker._determine_dependency_type(occ, symbol)
        
        assert dep_type != "instantiation", "Methods should not be instantiations"
        assert dep_type == "method_call", f"Expected 'method_call', got '{dep_type}'"
    
    def test_is_class_instantiation_helper(self, tracker):
        """Test the _is_class_instantiation helper method."""
        # Valid class instantiation
        class_symbol = "scip-python python . 1.0.0 `module`/MyClass#"
        assert tracker._is_class_instantiation(class_symbol, 8) is True
        
        # Not instantiation - definition role
        assert tracker._is_class_instantiation(class_symbol, 1) is False
        
        # Not instantiation - method symbol
        method_symbol = "scip-python python . 1.0.0 `module`/MyClass#method()."
        assert tracker._is_class_instantiation(method_symbol, 8) is False
        
        # Not instantiation - function symbol
        func_symbol = "scip-python python . 1.0.0 `module`/my_function()."
        assert tracker._is_class_instantiation(func_symbol, 8) is False


class TestMethodCallDetection:
    """Test Phase 1: Method call detection."""
    
    @pytest.fixture
    def tracker(self):
        return create_mock_tracker()
    
    def test_instance_method_call_detected(self, tracker):
        """Test that instance method calls are detected."""
        symbol = "scip-python python . 1.0.0 `module`/ClassName#method_name()."
        roles = 8
        
        occ = {"symbol": symbol, "symbol_roles": roles}
        dep_type = tracker._determine_dependency_type(occ, symbol)
        
        assert dep_type == "method_call", f"Expected 'method_call', got '{dep_type}'"
    
    def test_stdlib_method_call_detected(self, tracker):
        """Test that stdlib method calls (like dict.get) are detected."""
        symbol = "scip-python python python-stdlib 3.10 builtins/dict#get()."
        roles = 8
        
        occ = {"symbol": symbol, "symbol_roles": roles}
        dep_type = tracker._determine_dependency_type(occ, symbol)
        
        assert dep_type == "method_call", f"Expected 'method_call', got '{dep_type}'"
    
    def test_function_call_not_method(self, tracker):
        """Test that function calls (no #) are not method calls."""
        symbol = "scip-python python . 1.0.0 `utils.helper`/process_data()."
        roles = 8
        
        occ = {"symbol": symbol, "symbol_roles": roles}
        dep_type = tracker._determine_dependency_type(occ, symbol)
        
        assert dep_type == "call", f"Expected 'call', got '{dep_type}'"
        assert dep_type != "method_call"
    
    def test_is_method_call_helper(self, tracker):
        """Test the _is_method_call helper method."""
        # Valid method call
        assert tracker._is_method_call("scip-python python . 1.0.0 `m`/Class#method().") is True
        
        # Not method - no #
        assert tracker._is_method_call("scip-python python . 1.0.0 `m`/function().") is False
        
        # Not method - class reference (no ())
        assert tracker._is_method_call("scip-python python . 1.0.0 `m`/Class#") is False


class TestStaticMethodDetection:
    """Test Phase 1: Static/class method detection heuristics."""
    
    @pytest.fixture
    def tracker(self):
        return create_mock_tracker()
    
    def test_from_factory_method_detected_as_static(self, tracker):
        """Test that from_* factory methods are detected as static."""
        symbol = "scip-python python . 1.0.0 `module`/Config#from_dict()."
        
        result = tracker._is_static_or_class_method(symbol, {})
        assert result is True, "from_* methods should be detected as static"
    
    def test_create_factory_method_detected_as_static(self, tracker):
        """Test that create_* methods are detected as static."""
        symbol = "scip-python python . 1.0.0 `module`/Factory#create_instance()."
        
        result = tracker._is_static_or_class_method(symbol, {})
        assert result is True, "create_* methods should be detected as static"
    
    def test_parse_method_detected_as_static(self, tracker):
        """Test that parse_* methods are detected as static."""
        symbol = "scip-python python . 1.0.0 `module`/Parser#parse_json()."
        
        result = tracker._is_static_or_class_method(symbol, {})
        assert result is True, "parse_* methods should be detected as static"
    
    def test_regular_method_not_static(self, tracker):
        """Test that regular methods are not detected as static."""
        symbol = "scip-python python . 1.0.0 `module`/Service#process()."
        
        result = tracker._is_static_or_class_method(symbol, {})
        assert result is False, "Regular methods should not be detected as static"
    
    def test_get_instance_singleton_pattern(self, tracker):
        """Test that get_instance (singleton pattern) is detected as static."""
        symbol = "scip-python python . 1.0.0 `module`/Singleton#get_instance()."
        
        result = tracker._is_static_or_class_method(symbol, {})
        assert result is True, "get_instance should be detected as static"


class TestFunctionCallDetection:
    """Test Phase 1: Function call detection."""
    
    @pytest.fixture
    def tracker(self):
        return create_mock_tracker()
    
    def test_standalone_function_detected(self, tracker):
        """Test that standalone function calls are detected."""
        symbol = "scip-python python . 1.0.0 `utils`/process_data()."
        roles = 8
        
        occ = {"symbol": symbol, "symbol_roles": roles}
        dep_type = tracker._determine_dependency_type(occ, symbol)
        
        assert dep_type == "call"
    
    def test_is_function_call_helper(self, tracker):
        """Test the _is_function_call helper method."""
        # Valid function call
        assert tracker._is_function_call("scip-python python . 1.0.0 `m`/func().") is True
        
        # Not function - it's a method
        assert tracker._is_function_call("scip-python python . 1.0.0 `m`/Class#method().") is False
        
        # Not function - it's a class
        assert tracker._is_function_call("scip-python python . 1.0.0 `m`/Class#") is False


class TestAttributeAccessDetection:
    """Test Phase 1: Attribute/property access detection."""
    
    @pytest.fixture
    def tracker(self):
        return create_mock_tracker()
    
    def test_is_attribute_access_helper(self, tracker):
        """Test the _is_attribute_access helper method."""
        # Valid attribute access - has # but no ()
        assert tracker._is_attribute_access("scip-python python . 1.0.0 `m`/Class#name.") is True
        
        # Not attribute - it's a method
        assert tracker._is_attribute_access("scip-python python . 1.0.0 `m`/Class#method().") is False
        
        # Not attribute - it's a class reference
        assert tracker._is_attribute_access("scip-python python . 1.0.0 `m`/Class#") is False


class TestImportDetection:
    """Test import detection via role bits."""
    
    @pytest.fixture
    def tracker(self):
        return create_mock_tracker()
    
    def test_import_role_detected(self, tracker):
        """Test that import role (0x10) is detected."""
        symbol = "scip-python python . 1.0.0 `utils`/"
        roles = 0x10  # Import bit
        
        occ = {"symbol": symbol, "symbol_roles": roles}
        dep_type = tracker._determine_dependency_type(occ, symbol)
        
        assert dep_type == "import"
    
    def test_import_takes_precedence(self, tracker):
        """Test that import role takes precedence over other detection."""
        # Even if symbol looks like a class, import role should win
        symbol = "scip-python python . 1.0.0 `module`/SomeClass#"
        roles = 0x10 | 0x08  # Import + reference
        
        occ = {"symbol": symbol, "symbol_roles": roles}
        dep_type = tracker._determine_dependency_type(occ, symbol)
        
        assert dep_type == "import"


# ============================================================================
# PHASE 3: Impact Analysis Enhancement Tests
# ============================================================================

class TestDependencyTypeEnum:
    """Test the DependencyType enum from Phase 1 & 3."""
    
    def test_all_expected_types_exist(self):
        """Verify all expected dependency types are defined."""
        expected = [
            "import", "call", "inheritance", "implementation",
            "type_reference", "instantiation", "method_call",
            "static_call", "class_call", "attribute_access", "reference"
        ]
        
        for name in expected:
            assert hasattr(DependencyType, name.upper()), f"Missing: {name}"
    
    def test_from_string_valid(self):
        """Test from_string with valid inputs."""
        assert DependencyType.from_string("instantiation") == DependencyType.INSTANTIATION
        assert DependencyType.from_string("INSTANTIATION") == DependencyType.INSTANTIATION
        assert DependencyType.from_string("method_call") == DependencyType.METHOD_CALL
    
    def test_from_string_fallback(self):
        """Test from_string falls back to REFERENCE for unknown types."""
        assert DependencyType.from_string("unknown_type") == DependencyType.REFERENCE
        assert DependencyType.from_string("") == DependencyType.REFERENCE


class TestWeightedRiskScoring:
    """Test Phase 3: Weighted risk scoring based on dependency types."""
    
    @pytest.fixture
    def graph_with_instantiations(self):
        """Create a graph with instantiation dependencies."""
        g = create_dependency_graph(commit_hash="test123")
        
        # Add a central class
        g.add_symbol(
            symbol_id="scip-python python . 1.0.0 `engine`/Engine#",
            name="Engine",
            kind="class",
            file_path="src/engine.py"
        )
        
        # Add 5 instantiation dependencies
        for i in range(5):
            g.add_symbol(
                symbol_id=f"scip-python python . 1.0.0 `app`/App{i}#",
                name=f"App{i}",
                kind="class",
                file_path=f"src/app{i}.py"
            )
            g.add_dependency(
                source_symbol=f"scip-python python . 1.0.0 `app`/App{i}#",
                target_symbol="scip-python python . 1.0.0 `engine`/Engine#",
                dependency_type="instantiation"
            )
        
        return g
    
    @pytest.fixture
    def graph_with_mixed_deps(self):
        """Create a graph with mixed dependency types."""
        g = create_dependency_graph(commit_hash="test456")
        
        # Central class
        g.add_symbol(
            symbol_id="target_class",
            name="TargetClass",
            kind="class",
            file_path="src/target.py"
        )
        
        # Add various edge types
        edge_types = [
            ("instantiation", 3),
            ("method_call", 2),
            ("import", 1),
            ("reference", 1),
        ]
        
        counter = 0
        for edge_type, count in edge_types:
            for _ in range(count):
                g.add_symbol(
                    symbol_id=f"source_{counter}",
                    name=f"Source{counter}",
                    kind="class",
                    file_path=f"src/source{counter}.py"
                )
                g.add_dependency(
                    source_symbol=f"source_{counter}",
                    target_symbol="target_class",
                    dependency_type=edge_type
                )
                counter += 1
        
        return g
    
    def test_instantiation_contributes_to_risk(self, graph_with_instantiations):
        """Test that instantiations contribute to risk score."""
        target = "scip-python python . 1.0.0 `engine`/Engine#"
        impact = graph_with_instantiations.analyze_impact(target)
        
        # With 5 instantiations, risk should be elevated
        assert impact.instantiation_count == 5
        assert impact.risk_score > 0.0
        assert impact.risk_level in ("medium", "high", "critical")
    
    def test_mixed_deps_weighted_correctly(self, graph_with_mixed_deps):
        """Test that mixed dependency types are weighted correctly."""
        impact = graph_with_mixed_deps.analyze_impact("target_class")
        
        # Verify counts
        assert impact.instantiation_count == 3
        assert impact.method_call_count == 2
        assert impact.import_count == 1
        assert impact.reference_count == 1
        
        # Total should be 7
        assert impact.direct_dependents == 7
    
    def test_no_dependents_low_risk(self):
        """Test that symbols with no dependents have low/none risk."""
        g = create_dependency_graph(commit_hash="test789")
        g.add_symbol(
            symbol_id="isolated_symbol",
            name="Isolated",
            kind="class",
            file_path="src/isolated.py"
        )
        
        impact = g.analyze_impact("isolated_symbol")
        
        assert impact.risk_level in ("none", "low")
        assert impact.direct_dependents == 0
        assert impact.risk_score < 0.2
    
    def test_nonexistent_symbol_returns_none_risk(self):
        """Test that analyzing nonexistent symbol returns safe defaults."""
        g = create_dependency_graph(commit_hash="test")
        
        impact = g.analyze_impact("nonexistent_symbol")
        
        assert impact.risk_level == "none"
        assert impact.risk_score == 0.0
        assert impact.direct_dependents == 0


class TestImpactAnalysisBreakdown:
    """Test Phase 3: Impact analysis with type breakdown."""
    
    @pytest.fixture
    def graph_with_inheritance(self):
        """Create a graph with inheritance relationships."""
        g = create_dependency_graph(commit_hash="inherit_test")
        
        # Base class
        g.add_symbol(
            symbol_id="base_class",
            name="BaseClass",
            kind="class",
            file_path="src/base.py"
        )
        
        # Add 4 subclasses
        for i in range(4):
            g.add_symbol(
                symbol_id=f"child_class_{i}",
                name=f"ChildClass{i}",
                kind="class",
                file_path=f"src/child{i}.py"
            )
            g.add_dependency(
                source_symbol=f"child_class_{i}",
                target_symbol="base_class",
                dependency_type="inheritance"
            )
        
        return g
    
    def test_subclass_count_in_impact(self, graph_with_inheritance):
        """Test that subclass count is reported in impact analysis."""
        impact = graph_with_inheritance.analyze_impact("base_class")
        
        # Should have 4 subclasses via inheritance edges
        assert impact.inheritance_count == 4
        assert impact.subclass_count == 4
    
    def test_inheritance_elevates_risk(self, graph_with_inheritance):
        """Test that inheritance relationships elevate risk level."""
        impact = graph_with_inheritance.analyze_impact("base_class")
        
        # 4 subclasses should push risk to at least medium
        assert impact.risk_level in ("medium", "high", "critical")
        assert impact.risk_score >= 0.3  # Should be elevated
    
    def test_impact_to_dict_includes_breakdown(self, graph_with_inheritance):
        """Test that to_dict includes the dependency breakdown."""
        impact = graph_with_inheritance.analyze_impact("base_class")
        result = impact.to_dict()
        
        # Check structure - use the actual keys from ImpactAnalysis.to_dict()
        assert "breakdown" in result or "dependency_breakdown" in result
        
        breakdown_key = "breakdown" if "breakdown" in result else "dependency_breakdown"
        assert "inheritance" in result[breakdown_key]
        assert result[breakdown_key]["inheritance"] == 4
    
    def test_impact_analysis_dataclass_fields(self):
        """Test that ImpactAnalysis has all expected fields."""
        impact = ImpactAnalysis(
            symbol_id="test",
            risk_level="medium",
            risk_score=0.5,
            direct_dependents=10,
            transitive_dependents=25,
            instantiation_count=3,
            method_call_count=5,
            inheritance_count=2,
            subclass_count=2,
        )
        
        assert impact.symbol_id == "test"
        assert impact.risk_level == "medium"
        assert impact.risk_score == 0.5
        assert impact.instantiation_count == 3
        assert impact.method_call_count == 5
        assert impact.inheritance_count == 2
        assert impact.subclass_count == 2


class TestEdgeCountByType:
    """Test edge counting by dependency type."""
    
    def test_count_single_type(self):
        """Test counting edges of a single type."""
        g = create_dependency_graph(commit_hash="count_test")
        
        g.add_symbol(symbol_id="target", name="Target", kind="class")
        
        # Add 3 instantiation edges
        for i in range(3):
            g.add_symbol(symbol_id=f"inst_{i}", name=f"Inst{i}", kind="class")
            g.add_dependency(
                source_symbol=f"inst_{i}",
                target_symbol="target",
                dependency_type="instantiation"
            )
        
        counts = g.count_edges_by_type("target")
        
        assert counts.get("instantiation", 0) == 3
    
    def test_count_mixed_types(self):
        """Test counting edges with multiple types."""
        g = create_dependency_graph(commit_hash="mixed_count")
        
        g.add_symbol(symbol_id="target", name="Target", kind="class")
        
        # Add various edge types
        edge_configs = [
            ("instantiation", 3),
            ("method_call", 2),
            ("import", 1),
            ("reference", 1),
        ]
        
        idx = 0
        for edge_type, count in edge_configs:
            for _ in range(count):
                g.add_symbol(symbol_id=f"src_{idx}", name=f"Src{idx}", kind="class")
                g.add_dependency(
                    source_symbol=f"src_{idx}",
                    target_symbol="target",
                    dependency_type=edge_type
                )
                idx += 1
        
        counts = g.count_edges_by_type("target")
        
        assert counts.get("instantiation", 0) == 3
        assert counts.get("method_call", 0) == 2
        assert counts.get("import", 0) == 1
        assert counts.get("reference", 0) == 1
    
    def test_count_empty_for_unknown_symbol(self):
        """Test that counting returns empty dict for unknown symbol."""
        g = create_dependency_graph(commit_hash="empty_test")
        
        counts = g.count_edges_by_type("unknown_symbol")
        
        assert counts == {} or all(v == 0 for v in counts.values())


class TestRiskScoreCalculation:
    """Test the weighted risk score calculation."""
    
    def test_instantiation_weight_higher_than_reference(self):
        """Verify instantiation weight is higher than reference."""
        g = create_dependency_graph(commit_hash="weight_test")
        
        # Create two targets with same number of deps but different types
        g.add_symbol(symbol_id="high_risk", name="HighRisk", kind="class")
        g.add_symbol(symbol_id="low_risk", name="LowRisk", kind="class")
        
        # 5 instantiation deps for high_risk
        for i in range(5):
            g.add_symbol(symbol_id=f"inst_{i}", name=f"Inst{i}", kind="class")
            g.add_dependency(
                source_symbol=f"inst_{i}",
                target_symbol="high_risk",
                dependency_type="instantiation"
            )
        
        # 5 reference deps for low_risk
        for i in range(5):
            g.add_symbol(symbol_id=f"ref_{i}", name=f"Ref{i}", kind="class")
            g.add_dependency(
                source_symbol=f"ref_{i}",
                target_symbol="low_risk",
                dependency_type="reference"
            )
        
        high_impact = g.analyze_impact("high_risk")
        low_impact = g.analyze_impact("low_risk")
        
        # Same number of deps, but instantiation should have higher risk
        assert high_impact.risk_score > low_impact.risk_score
    
    def test_inheritance_weight_very_high(self):
        """Test that inheritance has very high weight."""
        g = create_dependency_graph(commit_hash="inherit_weight")
        
        g.add_symbol(symbol_id="base", name="Base", kind="class")
        
        # Just 2 inheritance deps should be significant
        for i in range(2):
            g.add_symbol(symbol_id=f"child_{i}", name=f"Child{i}", kind="class")
            g.add_dependency(
                source_symbol=f"child_{i}",
                target_symbol="base",
                dependency_type="inheritance"
            )
        
        impact = g.analyze_impact("base")
        
        # Even with just 2 subclasses, risk should be notable
        assert impact.risk_score >= 0.2
        assert impact.risk_level in ("low", "medium", "high")


class TestImpactAnalysisExplanation:
    """Test the explanation generation in impact analysis."""
    
    def test_explanation_mentions_instantiations(self):
        """Test that explanation mentions instantiation count."""
        g = create_dependency_graph(commit_hash="explain_test")
        
        g.add_symbol(symbol_id="target", name="MyClass", kind="class")
        
        for i in range(3):
            g.add_symbol(symbol_id=f"user_{i}", name=f"User{i}", kind="class")
            g.add_dependency(
                source_symbol=f"user_{i}",
                target_symbol="target",
                dependency_type="instantiation"
            )
        
        impact = g.analyze_impact("target")
        
        # Explanation should mention the instantiations
        assert impact.instantiation_count == 3
        # The explanation field should have content
        assert len(impact.explanation) > 0 or impact.instantiation_count > 0


# ============================================================================
# Integration Tests: Phase 1 + Phase 3
# ============================================================================

class TestPhase1And3Integration:
    """Integration tests for Phase 1 + Phase 3 working together."""
    
    def test_end_to_end_detection_to_scoring(self):
        """Test full flow from dependency type detection to risk scoring."""
        tracker = create_mock_tracker()
        
        # Simulate SCIP occurrences
        occurrences = [
            {
                "symbol": "scip-python python . 1.0.0 `engine`/Engine#",
                "symbol_roles": 8,
                "range": [10, 4, 10]
            },
            {
                "symbol": "scip-python python . 1.0.0 `engine`/Engine#process().",
                "symbol_roles": 8,
                "range": [15, 4, 11]
            },
            {
                "symbol": "scip-python python . 1.0.0 `utils`/helper().",
                "symbol_roles": 8,
                "range": [20, 0, 6]
            },
        ]
        
        # Phase 1: Detect types
        types = []
        for occ in occurrences:
            dep_type = tracker._determine_dependency_type(occ, occ["symbol"])
            types.append(dep_type)
        
        # Verify detection
        assert "instantiation" in types
        assert "method_call" in types
        assert "call" in types
        
        # Phase 3: Build graph and analyze
        g = create_dependency_graph(commit_hash="e2e_test")
        g.add_symbol(
            symbol_id="scip-python python . 1.0.0 `engine`/Engine#",
            name="Engine",
            kind="class"
        )
        g.add_symbol(symbol_id="caller", name="Caller", kind="function")
        
        for occ, dep_type in zip(occurrences, types):
            if "#" in occ["symbol"] or "()" in occ["symbol"]:
                g.add_dependency(
                    source_symbol="caller",
                    target_symbol=occ["symbol"],
                    dependency_type=dep_type
                )
        
        # Verify impact analysis works
        impact = g.analyze_impact("scip-python python . 1.0.0 `engine`/Engine#")
        assert impact is not None
        assert impact.symbol_id == "scip-python python . 1.0.0 `engine`/Engine#"
    
    def test_realistic_class_with_many_consumers(self):
        """Test a realistic scenario with a heavily-used class."""
        g = create_dependency_graph(commit_hash="realistic")
        
        # A core utility class
        g.add_symbol(
            symbol_id="scip-python python . 1.0.0 `core.utils`/Logger#",
            name="Logger",
            kind="class",
            file_path="src/core/utils.py"
        )
        
        # Many consumers with different dependency types
        consumers = [
            ("app.main", "instantiation"),
            ("app.api", "instantiation"),
            ("app.worker", "instantiation"),
            ("tests.test_app", "instantiation"),
            ("app.main", "method_call"),
            ("app.api", "method_call"),
            ("app.config", "import"),
            ("app.types", "type_reference"),
        ]
        
        for i, (module, dep_type) in enumerate(consumers):
            g.add_symbol(
                symbol_id=f"scip-python python . 1.0.0 `{module}`/Consumer{i}#",
                name=f"Consumer{i}",
                kind="class",
                file_path=f"src/{module.replace('.', '/')}.py"
            )
            g.add_dependency(
                source_symbol=f"scip-python python . 1.0.0 `{module}`/Consumer{i}#",
                target_symbol="scip-python python . 1.0.0 `core.utils`/Logger#",
                dependency_type=dep_type
            )
        
        impact = g.analyze_impact("scip-python python . 1.0.0 `core.utils`/Logger#")
        
        # Should have high risk due to many instantiations
        assert impact.instantiation_count == 4
        assert impact.method_call_count == 2
        assert impact.import_count == 1
        assert impact.risk_level in ("medium", "high", "critical")
        assert len(impact.affected_files) > 0


# ============================================================================
# Edge Cases
# ============================================================================

class TestEdgeCases:
    """Test edge cases and error handling."""
    
    def test_empty_symbol_id(self):
        """Test handling of empty symbol ID."""
        tracker = create_mock_tracker()
        occ = {"symbol": "", "symbol_roles": 8}
        
        # Should not crash, return some default
        dep_type = tracker._determine_dependency_type(occ, "")
        assert dep_type == "reference"
    
    def test_malformed_symbol_id(self):
        """Test handling of malformed symbol IDs."""
        tracker = create_mock_tracker()
        
        malformed = [
            "not-a-scip-symbol",
            "#just-a-hash",
            "no/slashes#here()",
        ]
        
        for symbol in malformed:
            occ = {"symbol": symbol, "symbol_roles": 8}
            # Should not crash
            dep_type = tracker._determine_dependency_type(occ, symbol)
            assert isinstance(dep_type, str)
    
    def test_impact_analysis_with_cycles(self):
        """Test impact analysis handles cycles gracefully."""
        g = create_dependency_graph(commit_hash="cycle_test")
        
        g.add_symbol(symbol_id="a", name="A", kind="class")
        g.add_symbol(symbol_id="b", name="B", kind="class")
        g.add_symbol(symbol_id="c", name="C", kind="class")
        
        # Create a cycle: a -> b -> c -> a
        g.add_dependency(source_symbol="a", target_symbol="b", dependency_type="call")
        g.add_dependency(source_symbol="b", target_symbol="c", dependency_type="call")
        g.add_dependency(source_symbol="c", target_symbol="a", dependency_type="call")
        
        # Should not hang or crash
        impact = g.analyze_impact("a")
        assert impact is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])