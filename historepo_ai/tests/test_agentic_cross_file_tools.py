"""
Tests for agentic cross-file search tools and safety check workflows.

Comprehensive tests for:
- CrossFileSearchInstruction generation and formatting
- CrossFileSearchResult risk adjustment
- EnhancedImpactAnalysis data structure
- AgenticSearchContext workflow generation
- Agentic tool handlers (_handle_quick_safety_check, _handle_cross_file_findings)
- Risk calculation and adjustment logic
"""
import pytest
import sys
import os
from unittest.mock import Mock, AsyncMock, patch, MagicMock
from typing import Dict, List, Any

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Import the models
from models.cross_file_search import (
    CrossFileSearchInstruction,
    CrossFileSearchResult,
    EnhancedImpactAnalysis,
    AgenticSearchContext,
    SearchConfidence,
)

# Import the pattern generator
from services.temporal.cross_file_pattern_generator import (
    CrossFilePatternGenerator,
    get_pattern_generator,
    SymbolCategory,
    ResolvedSymbolInfo,
)

# Import SCIP confidence assessment
from services.temporal.scip_confidence import (
    assess_scip_confidence,
    calculate_preliminary_risk,
    build_reassessment_guidance,
)


# ============== CrossFileSearchInstruction Tests ==============

class TestCrossFileSearchInstruction:
    """Tests for CrossFileSearchInstruction data structure."""
    
    def test_basic_initialization(self):
        """Test basic initialization of CrossFileSearchInstruction."""
        instruction = CrossFileSearchInstruction(
            symbol_name="TestClass",
            search_patterns=[r"\bTestClass\s*\(", r"import.*TestClass"],
            file_extensions=[".py", ".pyi"],
            exclude_patterns=["**/test_*", "**/__pycache__/**"],
            context_lines=3,
            search_rationale="Testing basic initialization",
            usage_patterns=["from module import TestClass", "TestClass()"],
        )
        
        assert instruction.symbol_name == "TestClass"
        assert len(instruction.search_patterns) == 2
        assert ".py" in instruction.file_extensions
        assert "**/test_*" in instruction.exclude_patterns
        assert instruction.context_lines == 3
    
    def test_to_agent_prompt_contains_essential_info(self):
        """Verify agent prompt contains all essential information."""
        instruction = CrossFileSearchInstruction(
            symbol_name="MyService",
            search_patterns=[r"MyService\s*\(", r"from.*import.*MyService"],
            file_extensions=[".py"],
            exclude_patterns=["**/test_*"],
            context_lines=3,
            search_rationale="MyService is a core class with potential cross-file users",
            usage_patterns=[
                "`from services import MyService`",
                "`instance = MyService()`",
            ],
        )
        
        prompt = instruction.to_agent_prompt()
        
        # Check essential sections exist
        assert "MyService" in prompt
        assert "Search Patterns" in prompt
        assert "File Types" in prompt
        assert ".py" in prompt
        assert "Risk Adjustment" in prompt
        assert "cross-file users" in prompt
    
    def test_to_compact_search_command_generates_grep(self):
        """Verify compact search command generates valid grep command."""
        instruction = CrossFileSearchInstruction(
            symbol_name="helper_func",
            search_patterns=[r"helper_func\s*\("],
            file_extensions=[".py"],
            exclude_patterns=["**/test_*", "**/__pycache__/**"],
            context_lines=3,
            search_rationale="Test",
            usage_patterns=["test"],
        )
        
        command = instruction.to_compact_search_command()
        
        assert "grep" in command or "Search" in command
        assert "helper_func" in command
    
    def test_to_dict_serialization(self):
        """Verify instruction can be serialized to dict."""
        instruction = CrossFileSearchInstruction(
            symbol_name="TestClass",
            search_patterns=["pattern1", "pattern2"],
            file_extensions=[".py"],
            exclude_patterns=["exclude"],
            context_lines=5,
            search_rationale="test rationale",
            usage_patterns=["usage1", "usage2"],
        )
        
        data = instruction.to_dict()
        
        assert isinstance(data, dict)
        assert data["symbol_name"] == "TestClass"
        assert len(data["search_patterns"]) == 2
        assert data["context_lines"] == 5
        assert "test rationale" in data["search_rationale"]


# ============== CrossFileSearchResult Tests ==============

class TestCrossFileSearchResult:
    """Tests for CrossFileSearchResult data structure."""
    
    def test_basic_initialization(self):
        """Test basic initialization of CrossFileSearchResult."""
        result = CrossFileSearchResult(
            symbol_name="TestFunc",
            files_found=["file1.py", "file2.py", "file3.py"],
            reference_count=10,
            critical_path_hits=["api/routes.py"],
            test_file_hits=["tests/test_module.py"],
            original_risk_level="low",
            adjusted_risk_level="medium",
            adjustment_reason="3 files reference this symbol",
        )
        
        assert result.symbol_name == "TestFunc"
        assert len(result.files_found) == 3
        assert result.reference_count == 10
        assert len(result.critical_path_hits) == 1
        assert result.original_risk_level == "low"
        assert result.adjusted_risk_level == "medium"
    
    def test_to_summary_includes_risk_levels(self):
        """Verify summary includes risk level information."""
        result = CrossFileSearchResult(
            symbol_name="ImportantClass",
            files_found=["a.py", "b.py"],
            reference_count=5,
            critical_path_hits=["api/handler.py"],
            test_file_hits=[],
            original_risk_level="low",
            adjusted_risk_level="high",
            adjustment_reason="Critical path affected",
        )
        
        summary = result.to_summary()
        
        assert "ImportantClass" in summary
        assert "low" in summary.lower() or "LOW" in summary
        assert "high" in summary.lower() or "HIGH" in summary
        assert "Critical path" in summary or "critical" in summary.lower()


# ============== EnhancedImpactAnalysis Tests ==============

class TestEnhancedImpactAnalysis:
    """Tests for EnhancedImpactAnalysis data structure."""
    
    def test_basic_initialization(self):
        """Test basic initialization with all fields."""
        analysis = EnhancedImpactAnalysis(
            symbol_id="scip-python python test/Module#TestClass#",
            symbol_name="TestClass",
            symbol_kind="class",
            file_path="src/test/module.py",
            direct_dependents=5,
            transitive_dependents=15,
            affected_files=["file1.py", "file2.py"],
            preliminary_risk_level="medium",
            preliminary_risk_score=0.45,
            is_public_api=True,
            has_external_dependents=True,
            scip_confidence="medium",
            scip_limitations=["Python dynamic typing"],
        )
        
        assert analysis.symbol_name == "TestClass"
        assert analysis.direct_dependents == 5
        assert analysis.preliminary_risk_level == "medium"
        assert analysis.is_public_api is True
    
    def test_to_dict_serialization(self):
        """Verify analysis can be serialized to dict."""
        search_instruction = CrossFileSearchInstruction(
            symbol_name="Test",
            search_patterns=["test"],
            file_extensions=[".py"],
            exclude_patterns=[],
            context_lines=3,
            search_rationale="test",
            usage_patterns=[],
        )
        
        analysis = EnhancedImpactAnalysis(
            symbol_id="test-id",
            symbol_name="TestFunc",
            symbol_kind="function",
            file_path="test.py",
            direct_dependents=2,
            transitive_dependents=5,
            affected_files=["a.py"],
            preliminary_risk_level="low",
            preliminary_risk_score=0.25,
            is_public_api=True,
            has_external_dependents=False,
            scip_confidence="high",
            scip_limitations=["test limitation"],
            cross_file_search=search_instruction,
            reassessment_guidance="Test guidance",
        )
        
        data = analysis.to_dict()
        
        assert isinstance(data, dict)
        assert data["symbol_name"] == "TestFunc"
        assert data["direct_dependents"] == 2
        assert data["cross_file_search_required"] is True
        assert data["preliminary_risk_level"] == "low"


# ============== AgenticSearchContext Tests ==============

class TestAgenticSearchContext:
    """Tests for AgenticSearchContext workflow generation."""
    
    @pytest.fixture
    def sample_search_instruction(self):
        """Create a sample search instruction."""
        return CrossFileSearchInstruction(
            symbol_name="CoreService",
            search_patterns=[r"CoreService\s*\(", r"import.*CoreService"],
            file_extensions=[".py"],
            exclude_patterns=["**/test_*"],
            context_lines=3,
            search_rationale="Core service may have cross-file users",
            usage_patterns=["from services import CoreService"],
        )
    
    def test_basic_initialization(self, sample_search_instruction):
        """Test basic initialization of AgenticSearchContext."""
        context = AgenticSearchContext(
            symbol_name="CoreService",
            symbol_kind="class",
            source_file="src/services/core.py",
            scip_dependents=3,
            scip_affected_files=["file1.py", "file2.py"],
            scip_confidence="medium",
            preliminary_risk="low",
            search_instruction=sample_search_instruction,
        )
        
        assert context.symbol_name == "CoreService"
        assert context.symbol_kind == "class"
        assert context.scip_confidence == "medium"
        assert len(context.critical_path_patterns) > 0
    
    def test_to_full_agent_prompt_contains_workflow(self, sample_search_instruction):
        """Verify full agent prompt contains complete workflow."""
        context = AgenticSearchContext(
            symbol_name="ImportantClass",
            symbol_kind="class",
            source_file="src/core/important.py",
            scip_dependents=2,
            scip_affected_files=["user1.py", "user2.py"],
            scip_confidence="low",
            preliminary_risk="medium",
            search_instruction=sample_search_instruction,
        )
        
        prompt = context.to_full_agent_prompt()
        
        # Check for workflow sections
        assert "Step 1" in prompt or "Perform" in prompt
        assert "Step 2" in prompt or "Categorize" in prompt
        assert "Step 3" in prompt or "Adjust" in prompt
        assert "ImportantClass" in prompt
        assert "MEDIUM" in prompt or "medium" in prompt
    
    def test_confidence_warning_low_confidence(self, sample_search_instruction):
        """Verify low confidence generates critical warning."""
        context = AgenticSearchContext(
            symbol_name="Test",
            symbol_kind="class",
            source_file="test.py",
            scip_dependents=0,
            scip_affected_files=[],
            scip_confidence="low",
            preliminary_risk="medium",
            search_instruction=sample_search_instruction,
        )
        
        warning = context._confidence_warning()
        
        assert "LOW CONFIDENCE" in warning or "low confidence" in warning.lower()
        assert "REQUIRED" in warning or "required" in warning.lower()
    
    def test_confidence_warning_high_confidence(self, sample_search_instruction):
        """Verify high confidence generates mild warning."""
        context = AgenticSearchContext(
            symbol_name="Test",
            symbol_kind="class",
            source_file="test.py",
            scip_dependents=10,
            scip_affected_files=["a.py", "b.py"],
            scip_confidence="high",
            preliminary_risk="medium",
            search_instruction=sample_search_instruction,
        )
        
        warning = context._confidence_warning()
        
        assert "HIGH CONFIDENCE" in warning or "high confidence" in warning.lower()
    
    def test_bump_risk_increases_correctly(self, sample_search_instruction):
        """Verify risk bumping works correctly."""
        context = AgenticSearchContext(
            symbol_name="Test",
            symbol_kind="class",
            source_file="test.py",
            scip_dependents=0,
            scip_affected_files=[],
            scip_confidence="medium",
            preliminary_risk="low",
            search_instruction=sample_search_instruction,
        )
        
        # Bump by 1 should go from low to medium
        assert context._bump_risk(1) == "MEDIUM"
        # Bump by 2 should go from low to high
        assert context._bump_risk(2) == "HIGH"
        # Bump by 3 should go from low to critical
        assert context._bump_risk(3) == "CRITICAL"
    
    def test_bump_risk_caps_at_critical(self, sample_search_instruction):
        """Verify risk bumping doesn't exceed critical."""
        context = AgenticSearchContext(
            symbol_name="Test",
            symbol_kind="class",
            source_file="test.py",
            scip_dependents=0,
            scip_affected_files=[],
            scip_confidence="medium",
            preliminary_risk="high",
            search_instruction=sample_search_instruction,
        )
        
        # Bump by 10 should cap at critical
        assert context._bump_risk(10) == "CRITICAL"
    
    def test_critical_path_patterns_default(self, sample_search_instruction):
        """Verify default critical path patterns are set."""
        context = AgenticSearchContext(
            symbol_name="Test",
            symbol_kind="class",
            source_file="test.py",
            scip_dependents=0,
            scip_affected_files=[],
            scip_confidence="medium",
            preliminary_risk="low",
            search_instruction=sample_search_instruction,
        )
        
        # Check some expected patterns
        assert "api/" in context.critical_path_patterns
        assert "handlers/" in context.critical_path_patterns
        assert "__init__.py" in context.critical_path_patterns


# ============== Risk Calculation Tests ==============

class TestRiskCalculation:
    """Tests for risk calculation and adjustment functions."""
    
    def test_calculate_adjusted_risk_no_findings(self):
        """Zero findings should keep or lower risk."""
        # Import from agentic_tools
        from server.agentic_tools import _calculate_adjusted_risk
        
        level, reason = _calculate_adjusted_risk(
            preliminary_risk="medium",
            files_found=0,
            reference_count=0,
            critical_path_count=0,
            has_tests=False,
        )
        
        # Should lower risk or keep it
        assert level in ("low", "medium", "none")
    
    def test_calculate_adjusted_risk_few_findings(self):
        """Few findings should slightly increase risk."""
        from server.agentic_tools import _calculate_adjusted_risk
        
        level, reason = _calculate_adjusted_risk(
            preliminary_risk="low",
            files_found=2,
            reference_count=5,
            critical_path_count=0,
            has_tests=False,
        )
        
        # Should increase from low
        assert level in ("low", "medium")
        assert "files" in reason.lower() or "reference" in reason.lower()
    
    def test_calculate_adjusted_risk_many_findings(self):
        """Many findings should significantly increase risk."""
        from server.agentic_tools import _calculate_adjusted_risk
        
        level, reason = _calculate_adjusted_risk(
            preliminary_risk="low",
            files_found=15,
            reference_count=50,
            critical_path_count=0,
            has_tests=False,
        )
        
        # Should significantly increase
        assert level in ("high", "critical")
    
    def test_calculate_adjusted_risk_critical_path_increases(self):
        """Critical path hits should increase risk."""
        from server.agentic_tools import _calculate_adjusted_risk
        
        level_without, _ = _calculate_adjusted_risk(
            preliminary_risk="low",
            files_found=3,
            reference_count=5,
            critical_path_count=0,
            has_tests=False,
        )
        
        level_with, reason = _calculate_adjusted_risk(
            preliminary_risk="low",
            files_found=3,
            reference_count=5,
            critical_path_count=2,
            has_tests=False,
        )
        
        # Critical path should increase risk
        risk_order = ["none", "low", "medium", "high", "critical"]
        assert risk_order.index(level_with) >= risk_order.index(level_without)
        assert "critical" in reason.lower()
    
    def test_calculate_adjusted_risk_tests_mitigate(self):
        """Test coverage should slightly mitigate risk."""
        from server.agentic_tools import _calculate_adjusted_risk
        
        level_without_tests, _ = _calculate_adjusted_risk(
            preliminary_risk="low",
            files_found=5,
            reference_count=10,
            critical_path_count=0,
            has_tests=False,
        )
        
        level_with_tests, reason = _calculate_adjusted_risk(
            preliminary_risk="low",
            files_found=5,
            reference_count=10,
            critical_path_count=0,
            has_tests=True,
        )
        
        # Tests should help (or at least not hurt)
        risk_order = ["none", "low", "medium", "high", "critical"]
        assert risk_order.index(level_with_tests) <= risk_order.index(level_without_tests)


# ============== Pattern Generator Integration Tests ==============

class TestPatternGeneratorIntegration:
    """Integration tests for CrossFilePatternGenerator with AgenticSearchContext."""
    
    @pytest.fixture
    def generator(self):
        return get_pattern_generator()
    
    def test_generates_valid_instruction_for_class(self, generator):
        """Pattern generator should create valid instruction for class."""
        symbol_info = ResolvedSymbolInfo(
            scip_id="scip-python python test/Module#TestClass#",
            display_name="TestClass",
            qualified_name="test.Module.TestClass",
            category=SymbolCategory.CLASS,
            kind="class",
            file_path="src/test/module.py",
            module_path="test.module",
        )
        
        instruction = generator.generate_instruction(
            symbol_info=symbol_info,
            known_dependents=3,
            known_files=["user1.py", "user2.py"],
        )
        
        assert instruction.symbol_name == "TestClass"
        assert len(instruction.search_patterns) > 0
        assert ".py" in instruction.file_extensions
    
    def test_generated_instruction_works_with_context(self, generator):
        """Generated instruction should work in AgenticSearchContext."""
        symbol_info = ResolvedSymbolInfo(
            scip_id="scip-python python service/CoreService#",
            display_name="CoreService",
            qualified_name="service.CoreService",
            category=SymbolCategory.CLASS,
            kind="class",
            file_path="src/service/core.py",
            module_path="service",
        )
        
        instruction = generator.generate_instruction(
            symbol_info=symbol_info,
            known_dependents=0,
            known_files=[],
        )
        
        # Create context with the instruction
        context = AgenticSearchContext(
            symbol_name="CoreService",
            symbol_kind="class",
            source_file="src/service/core.py",
            scip_dependents=0,
            scip_affected_files=[],
            scip_confidence="low",
            preliminary_risk="medium",
            search_instruction=instruction,
        )
        
        # Should generate valid prompt
        prompt = context.to_full_agent_prompt()
        assert "CoreService" in prompt
        assert len(prompt) > 100  # Should be substantial


# ============== Agentic Tool Handler Mock Tests ==============

class TestAgenticToolHandlers:
    """Tests for agentic tool handler functions."""
    
    @pytest.fixture
    def mock_services(self):
        """Create mock services for testing."""
        mock_sentinel = AsyncMock()
        mock_sentinel.get_symbol_risk_profile = AsyncMock(return_value={
            "risk_level": "medium",
            "oscillation_index": 0.3,
            "is_flapping": False,
            "revert_count": 0,
        })
        mock_sentinel.find_chestertons_fences = AsyncMock(return_value=[])
        mock_sentinel.validate_refactor_safety = AsyncMock(return_value={
            "is_safe": True,
            "risk_level": "low",
            "warnings": [],
            "recommendations": [],
        })
        
        mock_temporal = AsyncMock()
        mock_temporal.get_temporal_context = AsyncMock(return_value={})
        
        return {
            "sentinel": mock_sentinel,
            "temporal": mock_temporal,
        }
    
    @pytest.mark.asyncio
    async def test_handle_cross_file_findings_basic(self, mock_services):
        """Test _handle_cross_file_findings with basic input."""
        from server.agentic_tools import _handle_cross_file_findings
        
        arguments = {
            "symbol_name": "TestClass",
            "preliminary_risk": "low",
            "files_found": ["file1.py", "file2.py"],
            "reference_count": 5,
            "critical_path_files": [],
            "test_files": ["test_module.py"],
        }
        
        result = await _handle_cross_file_findings(arguments, mock_services)
        
        assert "TestClass" in result
        assert "Summary" in result
        assert "Files with references" in result
    
    @pytest.mark.asyncio
    async def test_handle_cross_file_findings_critical_path(self, mock_services):
        """Test _handle_cross_file_findings with critical path hits."""
        from server.agentic_tools import _handle_cross_file_findings
        
        arguments = {
            "symbol_name": "ImportantService",
            "preliminary_risk": "low",
            "files_found": ["api/routes.py", "handlers/main.py", "utils.py"],
            "reference_count": 10,
            "critical_path_files": ["api/routes.py", "handlers/main.py"],
            "test_files": [],
        }
        
        result = await _handle_cross_file_findings(arguments, mock_services)
        
        assert "Critical Path" in result or "critical" in result.lower()
        assert "api/routes.py" in result or "routes" in result
    
    @pytest.mark.asyncio
    async def test_handle_cross_file_findings_no_findings(self, mock_services):
        """Test _handle_cross_file_findings with no additional findings."""
        from server.agentic_tools import _handle_cross_file_findings
        
        arguments = {
            "symbol_name": "LocalHelper",
            "preliminary_risk": "low",
            "files_found": [],
            "reference_count": 0,
            "critical_path_files": [],
            "test_files": [],
        }
        
        result = await _handle_cross_file_findings(arguments, mock_services)
        
        assert "LocalHelper" in result
        # Should indicate safe or low risk
        assert "SAFE" in result or "LOW" in result or "safe" in result.lower()


# ============== End-to-End Workflow Tests ==============

class TestEndToEndWorkflow:
    """End-to-end tests for the complete cross-file search workflow."""
    
    def test_full_workflow_data_flow(self):
        """Test complete data flow from instruction to result."""
        # Step 1: Generate search instruction
        generator = get_pattern_generator()
        symbol_info = ResolvedSymbolInfo(
            scip_id="scip-python python core/Engine#",
            display_name="Engine",
            qualified_name="core.Engine",
            category=SymbolCategory.CLASS,
            kind="class",
            file_path="src/core/engine.py",
            module_path="core",
        )
        
        instruction = generator.generate_instruction(
            symbol_info=symbol_info,
            known_dependents=2,
            known_files=["processor.py"],
        )
        
        # Step 2: Create context for agent
        context = AgenticSearchContext(
            symbol_name="Engine",
            symbol_kind="class",
            source_file="src/core/engine.py",
            scip_dependents=2,
            scip_affected_files=["processor.py"],
            scip_confidence="medium",
            preliminary_risk="medium",
            search_instruction=instruction,
        )
        
        # Step 3: Generate agent prompt
        prompt = context.to_full_agent_prompt()
        assert "Engine" in prompt
        assert len(prompt) > 200
        
        # Step 4: Simulate agent findings
        result = CrossFileSearchResult(
            symbol_name="Engine",
            files_found=["processor.py", "api/handler.py", "cli/main.py"],
            reference_count=8,
            critical_path_hits=["api/handler.py"],
            test_file_hits=["tests/test_engine.py"],
            original_risk_level="medium",
            adjusted_risk_level="high",
            adjustment_reason="Critical path file affected",
        )
        
        # Step 5: Verify result summary
        summary = result.to_summary()
        assert "Engine" in summary
        assert "high" in summary.lower() or "HIGH" in summary
    
    def test_enhanced_impact_analysis_with_search(self):
        """Test EnhancedImpactAnalysis integration with search instructions."""
        # Create search instruction
        instruction = CrossFileSearchInstruction(
            symbol_name="DataProcessor",
            search_patterns=[r"DataProcessor\s*\(", r"import.*DataProcessor"],
            file_extensions=[".py"],
            exclude_patterns=["**/test_*"],
            context_lines=3,
            search_rationale="DataProcessor is a core class",
            usage_patterns=["from processors import DataProcessor"],
        )
        
        # Create enhanced analysis
        analysis = EnhancedImpactAnalysis(
            symbol_id="scip-python python processors/DataProcessor#",
            symbol_name="DataProcessor",
            symbol_kind="class",
            file_path="src/processors/data.py",
            direct_dependents=3,
            transitive_dependents=8,
            affected_files=["user1.py", "user2.py", "user3.py"],
            preliminary_risk_level="medium",
            preliminary_risk_score=0.45,
            is_public_api=True,
            has_external_dependents=True,
            scip_confidence="medium",
            scip_limitations=["Python dynamic typing limits static analysis"],
            cross_file_search=instruction,
            reassessment_guidance="Cross-file search recommended for accurate risk",
        )
        
        # Verify serialization works
        data = analysis.to_dict()
        assert data["cross_file_search_required"] is True
        assert data["scip_confidence"] == "medium"
        assert len(data["scip_limitations"]) > 0


# ============== Edge Case Tests ==============

class TestEdgeCases:
    """Tests for edge cases and error handling."""
    
    def test_empty_symbol_name(self):
        """Test handling of empty symbol name."""
        instruction = CrossFileSearchInstruction(
            symbol_name="",
            search_patterns=[],
            file_extensions=[".py"],
            exclude_patterns=[],
            context_lines=3,
            search_rationale="Empty test",
            usage_patterns=[],
        )
        
        # Should not crash
        prompt = instruction.to_agent_prompt()
        assert isinstance(prompt, str)
    
    def test_special_characters_in_symbol(self):
        """Test handling of special characters in symbol name."""
        generator = get_pattern_generator()
        
        # Symbol with special regex characters
        symbol_info = ResolvedSymbolInfo(
            scip_id="test-id",
            display_name="process_data[T]",
            qualified_name="module.process_data[T]",
            category=SymbolCategory.FUNCTION,
            kind="function",
        )
        
        # Should not crash
        instruction = generator.generate_instruction(symbol_info)
        assert instruction.symbol_name == "process_data[T]"
    
    def test_very_long_file_list(self):
        """Test handling of very long file lists."""
        result = CrossFileSearchResult(
            symbol_name="PopularClass",
            files_found=[f"file{i}.py" for i in range(100)],
            reference_count=500,
            critical_path_hits=[f"api/route{i}.py" for i in range(20)],
            test_file_hits=[f"test_{i}.py" for i in range(30)],
            original_risk_level="low",
            adjusted_risk_level="critical",
            adjustment_reason="Extensive usage detected",
        )
        
        # Should not crash and should be reasonable length
        summary = result.to_summary()
        assert len(summary) < 10000  # Reasonable length
        assert "PopularClass" in summary
    
    def test_none_risk_level(self):
        """Test handling of 'none' risk level."""
        from server.agentic_tools import _calculate_adjusted_risk
        
        level, reason = _calculate_adjusted_risk(
            preliminary_risk="none",
            files_found=0,
            reference_count=0,
            critical_path_count=0,
            has_tests=False,
        )
        
        assert level in ("none", "low")
    
    def test_unknown_risk_level(self):
        """Test handling of unknown risk level."""
        from server.agentic_tools import _calculate_adjusted_risk
        
        # Should handle gracefully
        level, reason = _calculate_adjusted_risk(
            preliminary_risk="unknown_level",
            files_found=5,
            reference_count=10,
            critical_path_count=0,
            has_tests=False,
        )
        
        # Should return a valid risk level
        assert level in ("none", "low", "medium", "high", "critical")


# ============== SearchConfidence Enum Tests ==============

class TestSearchConfidence:
    """Tests for SearchConfidence enum."""
    
    def test_enum_values(self):
        """Verify enum values are correct."""
        assert SearchConfidence.HIGH.value == "high"
        assert SearchConfidence.MEDIUM.value == "medium"
        assert SearchConfidence.LOW.value == "low"
    
    def test_enum_comparison(self):
        """Verify enum can be compared."""
        assert SearchConfidence.HIGH != SearchConfidence.LOW
        assert SearchConfidence.MEDIUM == SearchConfidence.MEDIUM


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
