"""
Tests for cross-file pattern generation and SCIP confidence assessment.
"""
import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from services.temporal.cross_file_pattern_generator import (
    CrossFilePatternGenerator,
    SymbolCategory,
    ResolvedSymbolInfo,
)
from services.temporal.scip_confidence import (
    assess_scip_confidence,
    calculate_preliminary_risk,
    build_reassessment_guidance,
)


class TestCrossFilePatternGenerator:
    """Tests for CrossFilePatternGenerator."""
    
    @pytest.fixture
    def generator(self):
        return CrossFilePatternGenerator()
    
    def test_class_patterns_include_instantiation(self, generator):
        """Verify class patterns include instantiation pattern."""
        symbol_info = ResolvedSymbolInfo(
            scip_id="scip-python python . 1.0.0 `engine`/MyClass#",
            display_name="MyClass",
            qualified_name="engine.MyClass",
            category=SymbolCategory.CLASS,
            kind="class",
            file_path="src/engine/core.py",
            module_path="engine",
        )
        
        instruction = generator.generate_instruction(symbol_info)
        
        # Should have instantiation pattern
        assert any("MyClass\\s*\\(" in p for p in instruction.search_patterns)
        # Should have type hint patterns
        assert any(":\\s*MyClass" in p for p in instruction.search_patterns)
        # Should have inheritance pattern - check for the actual pattern format
        # The pattern is: class\s+\w+\s*\([^)]*{name}[^)]*\)
        assert any("MyClass" in p and "class" in p for p in instruction.search_patterns)
    
    def test_function_patterns_include_calls(self, generator):
        """Verify function patterns include call pattern."""
        symbol_info = ResolvedSymbolInfo(
            scip_id="scip-python python . 1.0.0 `utils`/helper().",
            display_name="helper",
            qualified_name="utils.helper",
            category=SymbolCategory.FUNCTION,
            kind="function",
            file_path="src/utils/helpers.py",
            module_path="utils",
        )
        
        instruction = generator.generate_instruction(symbol_info)
        
        # Should have call pattern
        assert any("helper\\s*\\(" in p for p in instruction.search_patterns)
        # Should have import pattern - check for actual pattern structure
        assert any("import" in p and "helper" in p for p in instruction.search_patterns)
    
    def test_method_patterns_include_attribute_access(self, generator):
        """Verify method patterns include attribute access pattern."""
        symbol_info = ResolvedSymbolInfo(
            scip_id="scip-python python . 1.0.0 `service`/MyService#process().",
            display_name="process",
            qualified_name="service.MyService.process",
            category=SymbolCategory.METHOD,
            kind="method",
            file_path="src/service/core.py",
            module_path="service",
            parent_display_name="MyService",
        )
        
        instruction = generator.generate_instruction(symbol_info)
        
        # Should have method call pattern
        assert any("\\.process\\s*\\(" in p for p in instruction.search_patterns)
    
    def test_exclude_patterns_include_tests(self, generator):
        """Verify test files are in exclude patterns."""
        symbol_info = ResolvedSymbolInfo(
            scip_id="test-id",
            display_name="TestSymbol",
            qualified_name="test.TestSymbol",
            category=SymbolCategory.CLASS,
            kind="class",
        )
        
        instruction = generator.generate_instruction(symbol_info)
        
        assert "**/test_*" in instruction.exclude_patterns
        assert "**/tests/**" in instruction.exclude_patterns
    
    def test_file_extensions_python(self, generator):
        """Verify Python file extensions are included."""
        symbol_info = ResolvedSymbolInfo(
            scip_id="test-id",
            display_name="Symbol",
            qualified_name="module.Symbol",
            category=SymbolCategory.FUNCTION,
            kind="function",
        )
        
        instruction = generator.generate_instruction(symbol_info)
        
        assert ".py" in instruction.file_extensions
        assert ".pyi" in instruction.file_extensions
    
    def test_rationale_for_zero_dependents(self, generator):
        """Verify rationale emphasizes cross-file search when no dependents."""
        symbol_info = ResolvedSymbolInfo(
            scip_id="test-id",
            display_name="OrphanClass",
            qualified_name="module.OrphanClass",
            category=SymbolCategory.CLASS,
            kind="class",
        )
        
        instruction = generator.generate_instruction(
            symbol_info, 
            known_dependents=0
        )
        
        assert "no in-file dependents" in instruction.search_rationale.lower()
        assert "critical" in instruction.search_rationale.lower()
    
    def test_rationale_for_few_dependents(self, generator):
        """Verify rationale mentions completeness for few dependents."""
        symbol_info = ResolvedSymbolInfo(
            scip_id="test-id",
            display_name="SomeClass",
            qualified_name="module.SomeClass",
            category=SymbolCategory.CLASS,
            kind="class",
        )
        
        instruction = generator.generate_instruction(
            symbol_info,
            known_dependents=2,
            known_files=["file1.py", "file2.py"]
        )
        
        assert "2 dependents" in instruction.search_rationale
        assert "file1.py" in instruction.search_rationale
    
    def test_caching(self, generator):
        """Verify instructions are cached."""
        symbol_info = ResolvedSymbolInfo(
            scip_id="cached-id",
            display_name="CachedSymbol",
            qualified_name="module.CachedSymbol",
            category=SymbolCategory.FUNCTION,
            kind="function",
        )
        
        inst1 = generator.generate_instruction(symbol_info, known_dependents=5)
        inst2 = generator.generate_instruction(symbol_info, known_dependents=5)
        
        # Should be the same object (cached)
        assert inst1 is inst2


class TestSCIPConfidenceAssessment:
    """Tests for SCIP confidence assessment."""
    
    def test_low_confidence_for_zero_dependents(self):
        """Verify SCIP confidence is low when no dependents found."""
        confidence, limitations = assess_scip_confidence(
            symbol_data={"kind": "class", "visibility": "public"},
            direct_dependents=0,
        )
        
        assert confidence == "low"
        assert any("no detected dependents" in lim for lim in limitations)
    
    def test_medium_confidence_for_few_dependents(self):
        """Verify medium confidence for few dependents."""
        confidence, limitations = assess_scip_confidence(
            symbol_data={"kind": "function", "visibility": "public"},
            direct_dependents=2,
        )
        
        assert confidence == "medium"
    
    def test_high_confidence_for_many_dependents(self):
        """Verify high confidence for many dependents."""
        confidence, limitations = assess_scip_confidence(
            symbol_data={"kind": "function", "visibility": "public"},
            direct_dependents=10,
        )
        
        assert confidence == "high"
    
    def test_reduced_confidence_for_init_files(self):
        """Verify confidence is reduced for __init__.py symbols."""
        confidence, limitations = assess_scip_confidence(
            symbol_data={"kind": "class", "visibility": "public"},
            direct_dependents=5,
            file_path="src/package/__init__.py",
        )
        
        assert any("re-exported" in lim for lim in limitations)
    
    def test_reduced_confidence_for_api_files(self):
        """Verify confidence is reduced for API handler files."""
        confidence, limitations = assess_scip_confidence(
            symbol_data={"kind": "function", "visibility": "public"},
            direct_dependents=5,
            file_path="src/api/routes.py",
        )
        
        assert any("external callers" in lim for lim in limitations)
    
    def test_always_includes_python_limitation(self):
        """Verify Python dynamic typing limitation is always included."""
        confidence, limitations = assess_scip_confidence(
            symbol_data={"kind": "function", "visibility": "private"},
            direct_dependents=100,
        )
        
        assert any("dynamic typing" in lim for lim in limitations)


class TestPreliminaryRiskCalculation:
    """Tests for preliminary risk calculation."""
    
    def test_no_dependents_low_risk(self):
        """Zero dependents should give low risk."""
        level, score = calculate_preliminary_risk(
            direct_count=0,
            transitive_count=0,
            symbol_kind="function",
            visibility="private",
        )
        
        assert level in ("none", "low")
        assert score < 0.3
    
    def test_many_dependents_high_risk(self):
        """Many dependents should increase risk."""
        level, score = calculate_preliminary_risk(
            direct_count=15,
            transitive_count=50,
            symbol_kind="class",
            visibility="public",
        )
        
        assert level in ("high", "critical")
        assert score >= 0.6
    
    def test_public_visibility_increases_risk(self):
        """Public visibility should increase risk score."""
        private_level, private_score = calculate_preliminary_risk(
            direct_count=5,
            transitive_count=10,
            symbol_kind="function",
            visibility="private",
        )
        
        public_level, public_score = calculate_preliminary_risk(
            direct_count=5,
            transitive_count=10,
            symbol_kind="function",
            visibility="public",
        )
        
        assert public_score > private_score
    
    def test_class_kind_higher_risk_than_method(self):
        """Classes should have higher base risk than methods."""
        class_level, class_score = calculate_preliminary_risk(
            direct_count=3,
            transitive_count=5,
            symbol_kind="class",
            visibility="public",
        )
        
        method_level, method_score = calculate_preliminary_risk(
            direct_count=3,
            transitive_count=5,
            symbol_kind="method",
            visibility="public",
        )
        
        assert class_score > method_score


class TestReassessmentGuidance:
    """Tests for reassessment guidance generation."""
    
    def test_low_confidence_critical_warning(self):
        """Low confidence should produce critical warning."""
        guidance = build_reassessment_guidance("medium", "low")
        
        assert "critical" in guidance.lower()
        assert "do not proceed" in guidance.lower()
    
    def test_high_confidence_optional_search(self):
        """High confidence high risk should suggest optional search."""
        guidance = build_reassessment_guidance("high", "high")
        
        assert "optional" in guidance.lower()
    
    def test_medium_confidence_recommended_search(self):
        """Medium confidence should recommend search."""
        guidance = build_reassessment_guidance("medium", "medium")
        
        assert "recommended" in guidance.lower()


class TestCrossFileSearchInstructionFormat:
    """Tests for CrossFileSearchInstruction formatting."""
    
    def test_to_agent_prompt_includes_patterns(self):
        """Verify agent prompt includes search patterns."""
        from models.cross_file_search import CrossFileSearchInstruction
        
        instruction = CrossFileSearchInstruction(
            symbol_name="TestClass",
            search_patterns=[r"\bTestClass\s*\(", r"from .* import TestClass"],
            file_extensions=[".py"],
            exclude_patterns=["**/test_*"],
            context_lines=3,
            search_rationale="Testing",
            usage_patterns=["Usage example"],
        )
        
        prompt = instruction.to_agent_prompt()
        
        assert "TestClass" in prompt
        assert "Search Patterns" in prompt
        assert ".py" in prompt
        assert "Risk Adjustment" in prompt
    
    def test_to_dict_serialization(self):
        """Verify instruction can be serialized to dict."""
        from models.cross_file_search import CrossFileSearchInstruction
        
        instruction = CrossFileSearchInstruction(
            symbol_name="TestClass",
            search_patterns=["pattern1", "pattern2"],
            file_extensions=[".py"],
            exclude_patterns=["exclude"],
            context_lines=3,
            search_rationale="rationale",
            usage_patterns=["usage"],
        )
        
        data = instruction.to_dict()
        
        assert data["symbol_name"] == "TestClass"
        assert len(data["search_patterns"]) == 2
        assert data["context_lines"] == 3