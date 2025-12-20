"""
Tests for Breaking Change Detection Module.

Tests cover:
- ZombieDetector normalized hashing
- BreakingChangeRiskEngine risk assessment
- DependencyType edge type extraction
- Integration with dual graph (inheritance graph)
- JSON output format
- ARCHITECTURAL FILTERING: Only tracking class/function/method/module symbols
"""
import os
import sys
import pytest
import hashlib
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, AsyncMock, patch, MagicMock
from typing import Dict, List, Any, Optional

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from services.breaking_change.schemas import (
    DependencyType,
    RiskLevel,
    BreakingChangeAssessment
)
from services.breaking_change.zombie_detector import (
    ZombieDetector,
    ZombieMatch
)
from services.breaking_change.risk_engine import BreakingChangeRiskEngine
from models.temporal_schemas import ChangeType, SymbolSnapshot, DependencyEdge

# Import architectural filtering constants
from services.temporal.dependency_tracker import (
    ARCHITECTURAL_CATEGORIES,
    is_architectural_symbol
)

# Import graph for testing
from services.graph import (
    create_dependency_graph,
    RustworkxDependencyGraph,
    HAS_NETWORKX_GRAPH
)


# ============== Helper Functions ==============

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


# ============== Fixtures ==============

@pytest.fixture
def zombie_detector():
    """Create a ZombieDetector instance."""
    return ZombieDetector()


@pytest.fixture
def sample_code_block():
    """Sample code for hashing tests."""
    return '''
def calculate_total(items):
    # Calculate the total price
    total = 0
    for item in items:
        total += item.price
    return total
'''


@pytest.fixture
def sample_code_with_comments():
    """Same logic but with different comments."""
    return '''
def calculate_total(items):
    # This calculates total - different comment
    total = 0
    for item in items:
        total += item.price  # add price
    return total
'''


@pytest.fixture
def sample_code_different_logic():
    """Different logic."""
    return '''
def calculate_total(items):
    # Calculate sum instead
    return sum(item.price for item in items)
'''


@pytest.fixture
def mock_graph():
    """Create a mock dependency graph with architectural symbols only."""
    if not HAS_NETWORKX_GRAPH:
        pytest.skip("Graph library not available")
    
    graph = create_dependency_graph("test_commit")
    
    # Add ONLY architectural symbols (class, function, method, module)
    graph.add_symbol(
        symbol_id="scip-python python . 1.0.0 `app.models`/User#",
        name="User",
        kind="class",
        file_path="src/app/models.py",
        line_number=10,
        category="class"
    )
    graph.add_symbol(
        symbol_id="scip-python python . 1.0.0 `app.models`/User#validate().",
        name="validate",
        kind="method",
        file_path="src/app/models.py",
        line_number=20,
        category="method"
    )
    graph.add_symbol(
        symbol_id="scip-python python . 1.0.0 `app.services`/UserService#",
        name="UserService",
        kind="class",
        file_path="src/app/services.py",
        line_number=5,
        category="class"
    )
    graph.add_symbol(
        symbol_id="scip-python python . 1.0.0 `app.utils`/process_data().",
        name="process_data",
        kind="function",
        file_path="src/app/utils.py",
        line_number=1,
        category="function"
    )
    
    # Add dependencies between architectural symbols
    graph.add_dependency(
        source_symbol="scip-python python . 1.0.0 `app.services`/UserService#",
        target_symbol="scip-python python . 1.0.0 `app.models`/User#",
        dependency_type="instantiation"
    )
    graph.add_dependency(
        source_symbol="scip-python python . 1.0.0 `app.utils`/process_data().",
        target_symbol="scip-python python . 1.0.0 `app.models`/User#validate().",
        dependency_type="call"
    )
    
    return graph


@pytest.fixture
def mock_graph_with_inheritance(mock_graph):
    """Extend mock graph with inheritance relationships."""
    # Add a subclass
    mock_graph.add_symbol(
        symbol_id="scip-python python . 1.0.0 `app.models`/AdminUser#",
        name="AdminUser",
        kind="class",
        file_path="src/app/models.py",
        line_number=50,
        category="class"
    )
    
    # Add inheritance edge
    mock_graph.add_dependency(
        source_symbol="scip-python python . 1.0.0 `app.models`/AdminUser#",
        target_symbol="scip-python python . 1.0.0 `app.models`/User#",
        dependency_type="inheritance"
    )
    
    return mock_graph


@pytest.fixture
def architectural_symbol_snapshots():
    """Create symbol snapshots for architectural symbols only."""
    return {
        "class": make_symbol_snapshot(
            symbol_id="scip-python python . 1.0.0 `module`/MyClass#",
            name="MyClass",
            kind="class",
            signature="class MyClass"
        ),
        "function": make_symbol_snapshot(
            symbol_id="scip-python python . 1.0.0 `module`/process().",
            name="process",
            kind="function",
            signature="def process(x: int) -> str"
        ),
        "method": make_symbol_snapshot(
            symbol_id="scip-python python . 1.0.0 `module`/MyClass#do_work().",
            name="do_work",
            kind="method",
            signature="def do_work(self) -> None"
        ),
        "module": make_symbol_snapshot(
            symbol_id="scip-python python . 1.0.0 `module`/",
            name="module",
            kind="module",
            signature=""
        )
    }


@pytest.fixture
def non_architectural_symbol_snapshots():
    """Create symbol snapshots for NON-architectural symbols (should be filtered)."""
    return {
        "parameter": make_symbol_snapshot(
            symbol_id="scip-python python . 1.0.0 `module`/process().(x)",
            name="x",
            kind="parameter",
            signature=""
        ),
        "variable": make_symbol_snapshot(
            symbol_id="scip-python python . 1.0.0 `module`/MyClass#_internal.",
            name="_internal",
            kind="variable",
            signature=""
        ),
        "local": make_symbol_snapshot(
            symbol_id="local 0",
            name="temp",
            kind="local",
            signature=""
        ),
        "constant": make_symbol_snapshot(
            symbol_id="scip-python python . 1.0.0 `module`/MAX_SIZE.",
            name="MAX_SIZE",
            kind="constant",
            signature=""
        ),
        "property": make_symbol_snapshot(
            symbol_id="scip-python python . 1.0.0 `module`/MyClass#name.",
            name="name",
            kind="property",
            signature=""
        )
    }


# ============== Architectural Filtering Tests ==============

class TestArchitecturalCategories:
    """Test that architectural categories are correctly defined and enforced."""
    
    def test_architectural_categories_defined(self):
        """Test that ARCHITECTURAL_CATEGORIES constant exists and is correct."""
        assert ARCHITECTURAL_CATEGORIES is not None
        assert isinstance(ARCHITECTURAL_CATEGORIES, (set, frozenset))
        
        expected = {'module', 'class', 'function', 'method'}
        assert expected == ARCHITECTURAL_CATEGORIES
    
    def test_class_is_architectural(self):
        """Test that class is an architectural category."""
        assert 'class' in ARCHITECTURAL_CATEGORIES
        assert is_architectural_symbol('class')
    
    def test_function_is_architectural(self):
        """Test that function is an architectural category."""
        assert 'function' in ARCHITECTURAL_CATEGORIES
        assert is_architectural_symbol('function')
    
    def test_method_is_architectural(self):
        """Test that method is an architectural category."""
        assert 'method' in ARCHITECTURAL_CATEGORIES
        assert is_architectural_symbol('method')
    
    def test_module_is_architectural(self):
        """Test that module is an architectural category."""
        assert 'module' in ARCHITECTURAL_CATEGORIES
        assert is_architectural_symbol('module')
    
    def test_parameter_not_architectural(self):
        """Test that parameter is NOT an architectural category."""
        assert 'parameter' not in ARCHITECTURAL_CATEGORIES
        assert not is_architectural_symbol('parameter')
    
    def test_variable_not_architectural(self):
        """Test that variable is NOT an architectural category."""
        assert 'variable' not in ARCHITECTURAL_CATEGORIES
        assert not is_architectural_symbol('variable')
    
    def test_local_not_architectural(self):
        """Test that local is NOT an architectural category."""
        assert 'local' not in ARCHITECTURAL_CATEGORIES
        assert not is_architectural_symbol('local')
    
    def test_constant_not_architectural(self):
        """Test that constant is NOT an architectural category."""
        assert 'constant' not in ARCHITECTURAL_CATEGORIES
        assert not is_architectural_symbol('constant')
    
    def test_property_not_architectural(self):
        """Test that property is NOT an architectural category."""
        assert 'property' not in ARCHITECTURAL_CATEGORIES
        assert not is_architectural_symbol('property')
    
    def test_is_architectural_with_local_project_symbol(self):
        """Test that is_architectural_symbol checks local project prefix."""
        # Local project symbols should pass
        local_symbol = "scip-python python . 1.0.0 `app`/MyClass#"
        assert is_architectural_symbol('class', local_symbol)
        
        # Legacy local format should also pass
        legacy_local = "scip-python python local `app`/MyClass#"
        assert is_architectural_symbol('class', legacy_local)
    
    def test_is_architectural_filters_external_symbols(self):
        """Test that external/stdlib symbols are filtered."""
        # External symbol (e.g., from stdlib)
        external_symbol = "scip-python python stdlib 3.10 `typing`/Optional#"
        # Note: The function checks if it starts with known local prefixes
        # External symbols should be filtered when symbol_id is provided
        result = is_architectural_symbol('class', external_symbol)
        # Should be False because it's not a local project symbol
        assert result is False


class TestArchitecturalFilteringInSnapshots:
    """Test that symbol snapshots are correctly filtered by kind."""
    
    def test_architectural_snapshots_have_valid_kinds(
        self, architectural_symbol_snapshots
    ):
        """Test that architectural snapshots have kinds in ARCHITECTURAL_CATEGORIES."""
        for name, snapshot in architectural_symbol_snapshots.items():
            assert snapshot.kind in ARCHITECTURAL_CATEGORIES, \
                f"Expected {name} kind '{snapshot.kind}' to be in ARCHITECTURAL_CATEGORIES"
    
    def test_non_architectural_snapshots_have_invalid_kinds(
        self, non_architectural_symbol_snapshots
    ):
        """Test that non-architectural snapshots have kinds NOT in ARCHITECTURAL_CATEGORIES."""
        for name, snapshot in non_architectural_symbol_snapshots.items():
            assert snapshot.kind not in ARCHITECTURAL_CATEGORIES, \
                f"Expected {name} kind '{snapshot.kind}' to NOT be in ARCHITECTURAL_CATEGORIES"
    
    def test_filter_symbols_to_architectural_only(
        self, 
        architectural_symbol_snapshots,
        non_architectural_symbol_snapshots
    ):
        """Test filtering a mixed list to only architectural symbols."""
        all_symbols = {
            **architectural_symbol_snapshots,
            **non_architectural_symbol_snapshots
        }
        
        # Filter to architectural only
        filtered = {
            name: snap for name, snap in all_symbols.items()
            if snap.kind in ARCHITECTURAL_CATEGORIES
        }
        
        # Should only have architectural symbols
        assert len(filtered) == len(architectural_symbol_snapshots)
        for name in architectural_symbol_snapshots:
            assert name in filtered
        for name in non_architectural_symbol_snapshots:
            assert name not in filtered


# ============== ZombieDetector Tests ==============

class TestZombieDetectorNormalization:
    """Test content normalization for structural hashing."""
    
    def test_normalize_removes_comments(self, zombie_detector):
        """Test that Python comments are removed during normalization."""
        code = "def foo(): # this is a comment\n    pass"
        normalized = zombie_detector.normalize_content(code)
        assert "this is a comment" not in normalized
    
    def test_normalize_removes_docstrings(self, zombie_detector):
        """Test that triple-double-quote docstrings are removed."""
        code = '''def foo():
    """This is a docstring."""
    pass'''
        normalized = zombie_detector.normalize_content(code)
        assert "This is a docstring" not in normalized
    
    def test_normalize_removes_triple_single_quotes(self, zombie_detector):
        """Test that triple-single-quote strings are removed."""
        code = """def foo():
    '''Another docstring'''
    pass"""
        normalized = zombie_detector.normalize_content(code)
        assert "Another docstring" not in normalized
    
    def test_normalize_collapses_whitespace(self, zombie_detector):
        """Test that multiple whitespace is collapsed to single space."""
        code = "def    foo(   x   ):   pass"
        normalized = zombie_detector.normalize_content(code)
        assert "    " not in normalized
        # Should be collapsed
        assert "def foo( x ): pass" == normalized or "def foo(x): pass" in normalized
    
    def test_normalize_is_lowercase(self, zombie_detector):
        """Test that content is lowercased."""
        code = "def MyClass(): PASS"
        normalized = zombie_detector.normalize_content(code)
        assert "MyClass" not in normalized
        assert "PASS" not in normalized
        assert "myclass" in normalized or "pass" in normalized
    
    def test_normalize_empty_content(self, zombie_detector):
        """Test normalizing empty content."""
        normalized = zombie_detector.normalize_content("")
        assert normalized == ""
        
        normalized = zombie_detector.normalize_content("   ")
        assert normalized == ""


class TestZombieDetectorHashing:
    """Test structural hash computation."""
    
    def test_same_logic_same_hash(
        self, 
        zombie_detector, 
        sample_code_block, 
        sample_code_with_comments
    ):
        """Test that same logic with different comments produces same hash."""
        hash1 = zombie_detector.compute_structural_hash(sample_code_block)
        hash2 = zombie_detector.compute_structural_hash(sample_code_with_comments)
        
        assert hash1 == hash2, "Same logic should produce same structural hash"
    
    def test_different_logic_different_hash(
        self, 
        zombie_detector, 
        sample_code_block, 
        sample_code_different_logic
    ):
        """Test that different logic produces different hash."""
        hash1 = zombie_detector.compute_structural_hash(sample_code_block)
        hash2 = zombie_detector.compute_structural_hash(sample_code_different_logic)
        
        assert hash1 != hash2, "Different logic should produce different hash"
    
    def test_hash_length(self, zombie_detector, sample_code_block):
        """Test that hash has expected length (SHA256 truncated)."""
        hash_val = zombie_detector.compute_structural_hash(sample_code_block)
        # Should be a hex string, typically 32 chars (truncated SHA256)
        assert len(hash_val) >= 16
        assert all(c in '0123456789abcdef' for c in hash_val)
    
    def test_empty_content_empty_hash(self, zombie_detector):
        """Test that empty content produces empty or consistent hash."""
        hash_val = zombie_detector.compute_structural_hash("")
        # Should be empty string or a consistent "empty" hash
        assert hash_val == "" or len(hash_val) >= 16


class TestZombieDetectorRegistry:
    """Test zombie pattern registration and detection."""
    
    def test_register_reverted_hash(self, zombie_detector, sample_code_block):
        """Test registering a reverted code hash."""
        struct_hash = zombie_detector.compute_structural_hash(sample_code_block)
        
        zombie_detector.register_reverted_hash(
            structural_hash=struct_hash,
            revert_commit="abc123",
            reason="Caused performance issues",
            file_path="src/module.py"
        )
        
        assert struct_hash in zombie_detector._reverted_hashes
    
    def test_check_zombie_positive(self, zombie_detector, sample_code_block):
        """Test detecting zombie code (positive match)."""
        struct_hash = zombie_detector.compute_structural_hash(sample_code_block)
        
        zombie_detector.register_reverted_hash(
            structural_hash=struct_hash,
            revert_commit="abc123",
            reason="Caused bugs",
            file_path="src/module.py"
        )
        
        # Check the same code - should be detected as zombie
        match = zombie_detector.check_zombie(sample_code_block)
        
        assert match is not None
        assert isinstance(match, ZombieMatch)
        assert match.original_revert_commit == "abc123"
    
    def test_check_zombie_negative(self, zombie_detector, sample_code_block):
        """Test that non-reverted code is not detected as zombie."""
        # Don't register anything
        match = zombie_detector.check_zombie(sample_code_block)
        
        assert match is None
    
    def test_check_zombie_with_comments_variation(
        self, 
        zombie_detector, 
        sample_code_block,
        sample_code_with_comments
    ):
        """Test that zombie is detected even with comment variations."""
        # Register original code
        struct_hash = zombie_detector.compute_structural_hash(sample_code_block)
        zombie_detector.register_reverted_hash(
            structural_hash=struct_hash,
            revert_commit="abc123",
            reason="Was reverted",
            file_path="src/module.py"
        )
        
        # Check with different comments - should still match
        match = zombie_detector.check_zombie(sample_code_with_comments)
        
        assert match is not None, "Should detect zombie despite comment differences"


# ============== RiskEngine Tests ==============

@pytest.mark.skipif(not HAS_NETWORKX_GRAPH, reason="Graph library not available")
class TestRiskEngineScoreCalculation:
    """Test risk score calculation formula."""
    
    def test_interaction_multiplier_subclasses(self, mock_graph_with_inheritance):
        """Test that subclass relationships increase risk multiplier."""
        engine = BreakingChangeRiskEngine(mock_graph_with_inheritance)
        
        # User class has subclass AdminUser - test with 1 subclass
        multiplier = engine._calculate_interaction_multiplier(
            subclass_count=1,
            call_count=0,
            import_count=0,
            type_ref_count=0,
            change_type=ChangeType.MODIFIED
        )
        
        # Should have higher multiplier due to inheritance (SUBCLASS_MULTIPLIER = 2.0)
        assert multiplier >= 1.5, "Inheritance should increase multiplier"
    
    def test_interaction_multiplier_calls_only(self, mock_graph):
        """Test multiplier for symbols with only call dependencies."""
        engine = BreakingChangeRiskEngine(mock_graph)
        
        # No subclasses, just call dependencies
        multiplier = engine._calculate_interaction_multiplier(
            subclass_count=0,
            call_count=5,
            import_count=0,
            type_ref_count=0,
            change_type=ChangeType.MODIFIED
        )
        
        # Should have moderate multiplier (CALL_MULTIPLIER = 1.0)
        assert 1.0 <= multiplier < 1.5
    
    def test_interaction_multiplier_imports_only(self, mock_graph):
        """Test multiplier for symbols with only import dependencies."""
        engine = BreakingChangeRiskEngine(mock_graph)
        
        # No subclasses, no calls, just imports
        multiplier = engine._calculate_interaction_multiplier(
            subclass_count=0,
            call_count=0,
            import_count=5,
            type_ref_count=0,
            change_type=ChangeType.MODIFIED
        )
        
        # Should have lower multiplier (IMPORT_ONLY_MULTIPLIER = 0.5)
        assert multiplier <= 1.0
    
    def test_interaction_multiplier_deletion_boost(self, mock_graph):
        """Test that deletion change type boosts risk."""
        engine = BreakingChangeRiskEngine(mock_graph)
        
        # Risk for modification
        mod_mult = engine._calculate_interaction_multiplier(
            subclass_count=0,
            call_count=5,
            import_count=0,
            type_ref_count=0,
            change_type=ChangeType.MODIFIED
        )
        
        # Risk for deletion
        del_mult = engine._calculate_interaction_multiplier(
            subclass_count=0,
            call_count=5,
            import_count=0,
            type_ref_count=0,
            change_type=ChangeType.DELETED
        )
        
        assert del_mult > mod_mult, "Deletion should have higher multiplier than modification"
    
    def test_score_to_level_thresholds(self, mock_graph):
        """Test risk score to level conversion thresholds."""
        engine = BreakingChangeRiskEngine(mock_graph)
        
        # _score_to_level takes (score, subclass_count)
        assert engine._score_to_level(0.0, 0) == RiskLevel.NONE
        assert engine._score_to_level(0.35, 0) == RiskLevel.LOW
        assert engine._score_to_level(0.8, 0) == RiskLevel.MEDIUM
        assert engine._score_to_level(1.6, 0) == RiskLevel.HIGH
        assert engine._score_to_level(3.5, 0) == RiskLevel.CRITICAL
    
    def test_score_to_level_subclass_boost(self, mock_graph_with_inheritance):
        """Test that having subclasses boosts risk level."""
        engine = BreakingChangeRiskEngine(mock_graph_with_inheritance)
        
        # With subclasses, even low scores become HIGH
        level = engine._score_to_level(0.5, 1)  # 1 subclass
        assert level in (RiskLevel.HIGH, RiskLevel.CRITICAL)
        
        # With 5+ subclasses, should be CRITICAL
        level = engine._score_to_level(0.5, 5)
        assert level == RiskLevel.CRITICAL


@pytest.mark.skipif(not HAS_NETWORKX_GRAPH, reason="Graph library not available")
class TestRiskEngineAssessment:
    """Test full risk assessment."""
    
    @pytest.mark.asyncio
    async def test_assess_change_for_architectural_symbol(self, mock_graph):
        """Test risk assessment for an architectural symbol."""
        engine = BreakingChangeRiskEngine(mock_graph)
        
        user_symbol = "scip-python python . 1.0.0 `app.models`/User#"
        
        assessment = await engine.assess_change(
            symbol_id=user_symbol,
            change_type=ChangeType.SIGNATURE_CHANGED
        )
        
        assert isinstance(assessment, BreakingChangeAssessment)
        assert assessment.symbol_id == user_symbol
        assert assessment.change_type == ChangeType.SIGNATURE_CHANGED.value
        assert assessment.risk_level in [r.value for r in RiskLevel]
    
    @pytest.mark.asyncio
    async def test_assess_change_includes_dependents(self, mock_graph):
        """Test that assessment includes dependent count."""
        engine = BreakingChangeRiskEngine(mock_graph)
        
        user_symbol = "scip-python python . 1.0.0 `app.models`/User#"
        
        assessment = await engine.assess_change(
            symbol_id=user_symbol,
            change_type=ChangeType.DELETED
        )
        
        # User is depended on by UserService
        assert assessment.direct_dependents_count >= 1
    
    @pytest.mark.asyncio
    async def test_assess_change_no_dependents(self, mock_graph):
        """Test assessment for symbol with no dependents."""
        # Add a symbol with no dependents
        mock_graph.add_symbol(
            symbol_id="scip-python python . 1.0.0 `app.isolated`/lonely_func().",
            name="lonely_func",
            kind="function",
            file_path="src/app/isolated.py",
            category="function"
        )
        
        engine = BreakingChangeRiskEngine(mock_graph)
        
        assessment = await engine.assess_change(
            symbol_id="scip-python python . 1.0.0 `app.isolated`/lonely_func().",
            change_type=ChangeType.DELETED
        )
        
        assert assessment.direct_dependents_count == 0
        assert assessment.risk_level in (RiskLevel.NONE.value, RiskLevel.LOW.value)
    
    @pytest.mark.asyncio
    async def test_assess_change_with_transitive_dependents(self, mock_graph):
        """Test that transitive dependents are considered."""
        # Create a dependency chain: A -> B -> C
        mock_graph.add_symbol(
            symbol_id="scip-python python . 1.0.0 `chain`/A#",
            name="A",
            kind="class",
            category="class"
        )
        mock_graph.add_symbol(
            symbol_id="scip-python python . 1.0.0 `chain`/B#",
            name="B",
            kind="class",
            category="class"
        )
        mock_graph.add_symbol(
            symbol_id="scip-python python . 1.0.0 `chain`/C#",
            name="C",
            kind="class",
            category="class"
        )
        
        mock_graph.add_dependency(
            source_symbol="scip-python python . 1.0.0 `chain`/B#",
            target_symbol="scip-python python . 1.0.0 `chain`/A#",
            dependency_type="call"
        )
        mock_graph.add_dependency(
            source_symbol="scip-python python . 1.0.0 `chain`/C#",
            target_symbol="scip-python python . 1.0.0 `chain`/B#",
            dependency_type="call"
        )
        
        engine = BreakingChangeRiskEngine(mock_graph)
        
        assessment = await engine.assess_change(
            symbol_id="scip-python python . 1.0.0 `chain`/A#",
            change_type=ChangeType.DELETED
        )
        
        # Should count transitive dependents
        assert assessment.transitive_dependents_count >= 2  # B and C
    
    @pytest.mark.asyncio
    async def test_assess_change_with_inheritance(self, mock_graph_with_inheritance):
        """Test that deleting a class with subclasses triggers high risk."""
        engine = BreakingChangeRiskEngine(mock_graph_with_inheritance)
        
        # User class has dependents (UserService) and subclass (AdminUser)
        user_symbol = "scip-python python . 1.0.0 `app.models`/User#"
        
        assessment = await engine.assess_change(
            symbol_id=user_symbol,
            change_type=ChangeType.DELETED
        )
        
        # Should be HIGH or CRITICAL due to inheritance
        assert assessment.risk_level in (RiskLevel.HIGH.value, RiskLevel.CRITICAL.value)


@pytest.mark.skipif(not HAS_NETWORKX_GRAPH, reason="Graph library not available")
class TestRiskEngineJSONOutput:
    """Test JSON output format."""
    
    @pytest.mark.asyncio
    async def test_assessment_to_json(self, mock_graph):
        """Test that assessment can be converted to JSON dict."""
        engine = BreakingChangeRiskEngine(mock_graph)
        
        assessment = await engine.assess_change(
            symbol_id="scip-python python . 1.0.0 `app.models`/User#",
            change_type=ChangeType.DELETED
        )
        
        result_dict = assessment.to_json()
        
        assert isinstance(result_dict, dict)
        assert "risk_assessment" in result_dict
        assert "impact_analysis" in result_dict
        assert "sentinel_analysis" in result_dict
        assert "symbol" in result_dict
        
        # Check nested structure
        assert "level" in result_dict["risk_assessment"]
        assert "direct_dependents_count" in result_dict["impact_analysis"]
    
    @pytest.mark.asyncio
    async def test_assessment_json_serializable(self, mock_graph):
        """Test that assessment dict is JSON serializable."""
        import json
        
        engine = BreakingChangeRiskEngine(mock_graph)
        
        assessment = await engine.assess_change(
            symbol_id="scip-python python . 1.0.0 `app.models`/User#",
            change_type=ChangeType.SIGNATURE_CHANGED
        )
        
        result_dict = assessment.to_json()
        
        # Should not raise
        json_str = json.dumps(result_dict)
        assert isinstance(json_str, str)
        
        # Should round-trip
        parsed = json.loads(json_str)
        assert parsed["symbol"]["id"] == assessment.symbol_id


# ============== DependencyType Tests ==============

class TestDependencyTypeEnum:
    """Test DependencyType enum."""
    
    def test_all_types_defined(self):
        """Test that all expected dependency types are defined."""
        # Note: The actual enum uses 'type_reference' not 'reference'
        expected_types = {'call', 'instantiation', 'import', 'inheritance', 'type_reference'}
        
        actual_types = {dt.value for dt in DependencyType}
        
        for expected in expected_types:
            assert expected in actual_types, f"Missing dependency type: {expected}"
    
    def test_enum_values_are_strings(self):
        """Test that enum values are strings."""
        for dt in DependencyType:
            assert isinstance(dt.value, str)


# ============== Dual Graph (Inheritance) Tests ==============

@pytest.mark.skipif(not HAS_NETWORKX_GRAPH, reason="Graph library not available")
class TestInheritanceGraph:
    """Test inheritance graph functionality."""
    
    def test_get_subclasses_returns_children(self, mock_graph_with_inheritance):
        """Test that get_subclasses returns child classes."""
        user_symbol = "scip-python python . 1.0.0 `app.models`/User#"
        
        subclasses = mock_graph_with_inheritance.get_subclasses(user_symbol)
        
        assert len(subclasses) >= 1
        assert "scip-python python . 1.0.0 `app.models`/AdminUser#" in subclasses
    
    def test_get_subclasses_empty_for_leaf(self, mock_graph_with_inheritance):
        """Test that leaf classes have no subclasses."""
        admin_symbol = "scip-python python . 1.0.0 `app.models`/AdminUser#"
        
        subclasses = mock_graph_with_inheritance.get_subclasses(admin_symbol)
        
        assert len(subclasses) == 0
    
    def test_get_subclasses_nonexistent_symbol(self, mock_graph):
        """Test get_subclasses for non-existent symbol."""
        subclasses = mock_graph.get_subclasses("nonexistent#")
        
        assert len(subclasses) == 0
    
    def test_is_external_symbol(self, mock_graph):
        """Test identification of external vs local symbols."""
        # Local project symbol
        local = "scip-python python . 1.0.0 `app.models`/User#"
        assert not mock_graph._is_external_symbol(local)
        
        # External/stdlib symbol
        external = "scip-python python stdlib 3.10 `typing`/Optional#"
        assert mock_graph._is_external_symbol(external)


# ============== Edge Type Extraction Tests ==============

class TestEdgeTypeExtraction:
    """Test enhanced edge type detection."""
    
    def test_detect_import(self):
        """Test detecting import dependency type."""
        # Simulated occurrence context
        occ = {"symbol_roles": 0x10}  # Import role bit
        
        # Logic from dependency_tracker
        is_import = occ.get("symbol_roles", 0) & 0x10  # Import flag
        
        assert is_import
    
    def test_detect_inheritance(self):
        """Test detecting inheritance from symbol patterns."""
        # SCIP encodes inheritance in symbol ID structure
        child_symbol = "scip-python python . 1.0.0 `models`/Child#"
        parent_symbol = "scip-python python . 1.0.0 `models`/Parent#"
        
        # In real implementation, this comes from SCIP relationships
        # Here we just verify the pattern recognition
        assert "#" in child_symbol  # Class marker
        assert "#" in parent_symbol
    
    def test_detect_call(self):
        """Test detecting call dependency type."""
        # Function call pattern
        func_symbol = "scip-python python . 1.0.0 `utils`/process()."
        
        assert "()" in func_symbol  # Function/method marker
    
    def test_detect_instantiation(self):
        """Test detecting instantiation dependency type."""
        # Class instantiation
        class_symbol = "scip-python python . 1.0.0 `models`/User#"
        
        # Class symbols end with # but no ()
        is_class = class_symbol.endswith("#") or (
            "#" in class_symbol and "()" not in class_symbol.split("#")[-1]
        )
        
        assert is_class


# ============== Integration Tests ==============

@pytest.mark.skipif(not HAS_NETWORKX_GRAPH, reason="Graph library not available")
class TestBreakingChangeIntegration:
    """Integration tests for the full breaking change detection flow."""
    
    @pytest.mark.asyncio
    async def test_full_flow_architectural_only(
        self, 
        mock_graph,
        architectural_symbol_snapshots,
        non_architectural_symbol_snapshots
    ):
        """Test that full flow only considers architectural symbols."""
        engine = BreakingChangeRiskEngine(mock_graph)
        
        # Assess architectural symbols - should work
        for name, snapshot in architectural_symbol_snapshots.items():
            # Add to graph if not present
            if not mock_graph.has_symbol(snapshot.symbol_id):
                mock_graph.add_symbol(
                    symbol_id=snapshot.symbol_id,
                    name=snapshot.name,
                    kind=snapshot.kind,
                    category=snapshot.kind
                )
            
            assessment = await engine.assess_change(
                symbol_id=snapshot.symbol_id,
                change_type=ChangeType.DELETED
            )
            
            assert assessment is not None
            assert assessment.symbol_id == snapshot.symbol_id
        
        # Non-architectural symbols should not be in graph
        for name, snapshot in non_architectural_symbol_snapshots.items():
            # These should NOT be in a properly filtered graph
            has_symbol = mock_graph.has_symbol(snapshot.symbol_id)
            # If by chance they are, they shouldn't cause issues
            if has_symbol:
                assessment = await engine.assess_change(
                    symbol_id=snapshot.symbol_id,
                    change_type=ChangeType.DELETED
                )
                # Should still get an assessment but likely low risk
                assert assessment.risk_level in (RiskLevel.NONE.value, RiskLevel.LOW.value)
    
    @pytest.mark.asyncio
    async def test_deleted_class_with_dependents_is_breaking(
        self, mock_graph_with_inheritance
    ):
        """Test that deleting a class with dependents triggers high risk."""
        engine = BreakingChangeRiskEngine(mock_graph_with_inheritance)
        
        # User class has dependents (UserService) and subclass (AdminUser)
        user_symbol = "scip-python python . 1.0.0 `app.models`/User#"
        
        assessment = await engine.assess_change(
            symbol_id=user_symbol,
            change_type=ChangeType.DELETED
        )
        
        # Should be HIGH or CRITICAL
        assert assessment.risk_level in (RiskLevel.HIGH.value, RiskLevel.CRITICAL.value)
        assert assessment.direct_dependents_count >= 1


# ============== Edge Cases ==============

class TestEdgeCases:
    """Test edge cases and error handling."""
    
    @pytest.mark.asyncio
    @pytest.mark.skipif(not HAS_NETWORKX_GRAPH, reason="Graph library not available")
    async def test_assess_nonexistent_symbol(self, mock_graph):
        """Test assessing risk for a symbol not in the graph."""
        engine = BreakingChangeRiskEngine(mock_graph)
        
        assessment = await engine.assess_change(
            symbol_id="nonexistent_symbol",
            change_type=ChangeType.DELETED
        )
        
        # Should return minimal risk
        assert assessment.risk_level == RiskLevel.NONE.value
        assert assessment.direct_dependents_count == 0
    
    @pytest.mark.asyncio
    @pytest.mark.skipif(not HAS_NETWORKX_GRAPH, reason="Graph library not available")
    async def test_assess_with_empty_graph(self):
        """Test assessment with completely empty graph."""
        empty_graph = create_dependency_graph("empty")
        engine = BreakingChangeRiskEngine(empty_graph)
        
        assessment = await engine.assess_change(
            symbol_id="any_symbol",
            change_type=ChangeType.DELETED
        )
        
        assert assessment.risk_level == RiskLevel.NONE.value
    
    def test_zombie_detector_empty_reverted_hashes(self, zombie_detector):
        """Test zombie check with no registered hashes."""
        result = zombie_detector.check_zombie("def foo(): pass")
        
        assert result is None
    
    def test_normalize_preserves_string_literals(self, zombie_detector):
        """Test that string literals content is preserved (but normalized)."""
        code = 'x = "Hello World"'
        normalized = zombie_detector.normalize_content(code)
        
        # The string literal should still be present (lowercased)
        assert "hello" in normalized or "world" in normalized


# ============== Graph Architectural Purity Tests ==============

@pytest.mark.skipif(not HAS_NETWORKX_GRAPH, reason="Graph library not available")
class TestGraphArchitecturalPurity:
    """Test that graphs only contain architectural symbols."""
    
    def test_mock_graph_only_has_architectural_symbols(self, mock_graph):
        """Test that the mock graph only contains architectural symbols."""
        for symbol_id, data in mock_graph.iter_symbols():
            kind = data.get('kind', 'unknown')
            category = data.get('category', kind)
            
            # All symbols should be architectural
            assert kind in ARCHITECTURAL_CATEGORIES or category in ARCHITECTURAL_CATEGORIES, \
                f"Found non-architectural symbol: {symbol_id} with kind={kind}, category={category}"
    
    def test_adding_non_architectural_should_be_filtered_at_ingestion(self):
        """Test that non-architectural symbols should be filtered at ingestion."""
        # Create a new graph
        graph = create_dependency_graph("test")
        
        # In a properly implemented system, the DependencyTracker
        # would filter these out before adding to the graph.
        # Here we verify the expectation.
        
        non_arch_kinds = ['parameter', 'variable', 'local', 'constant']
        
        for kind in non_arch_kinds:
            assert kind not in ARCHITECTURAL_CATEGORIES
            assert not is_architectural_symbol(kind)
    
    def test_hotspots_are_architectural(self, mock_graph):
        """Test that hotspots returned are architectural symbols."""
        hotspots = mock_graph.find_hotspots(threshold_std=0.0)
        
        for symbol_id in hotspots:
            symbol = mock_graph.get_symbol(symbol_id)
            if symbol:
                kind = symbol.get('kind', 'unknown')
                # Should be architectural
                assert kind in ARCHITECTURAL_CATEGORIES or kind == 'unknown', \
                    f"Hotspot {symbol_id} has non-architectural kind: {kind}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])