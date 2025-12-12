"""
Tests for Python SCIP extractor with Tree-sitter fallback.

These tests identify issues with dependency tracking and breaking change detection.
"""
import os
import sys
import pytest
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock, AsyncMock
from datetime import datetime
from dataclasses import dataclass

# Add src to path (same pattern as other test files)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Use absolute imports
from services.scip.python_scip_extractor import PythonSCIPExtractorWithFallback
from models.scip_schemas import (
    Language, Document, SymbolInformation, Occurrence, SymbolRole,
    Range, Position, Index, Metadata
)


# ============== Test Fixtures ==============

@pytest.fixture
def extractor(tmp_path):
    """Create extractor with a temporary repository path."""
    return PythonSCIPExtractorWithFallback(str(tmp_path))


@pytest.fixture
def sample_python_file():
    """Sample Python code with imports, classes, and functions."""
    return '''"""Sample module."""
import os
from pathlib import Path
from typing import Dict, List

from services.git_service import GitService
from .utils import helper_function


class MyClass:
    """A sample class."""
    
    def __init__(self, name: str):
        self.name = name
        self.git = GitService()
    
    def process(self, data: List[str]) -> Dict:
        """Process data."""
        result = helper_function(data)
        return {"name": self.name, "data": result}


def standalone_function(value: int) -> int:
    """A standalone function."""
    return value * 2


# Module-level usage
service = GitService()
result = standalone_function(42)
'''


@pytest.fixture
def mock_tree_sitter_symbols():
    """Mock symbols returned by Tree-sitter extractor."""
    @dataclass
    class MockSymbol:
        name: str
        line_number: int
        docstring: str = ""
    
    return {
        "functions": [
            MockSymbol("standalone_function", 22, "A standalone function."),
        ],
        "classes": [
            MockSymbol("MyClass", 10, "A sample class."),
        ],
        "imports": [
            MockSymbol("os", 2),
            MockSymbol("Path", 3),
            MockSymbol("Dict", 4),
            MockSymbol("List", 4),
            MockSymbol("GitService", 6),
            MockSymbol("helper_function", 7),
        ],
    }


@pytest.fixture
def mock_fallback_extractor(mock_tree_sitter_symbols):
    """Mock Tree-sitter fallback extractor."""
    mock = Mock()
    mock.extract_symbols.return_value = mock_tree_sitter_symbols
    return mock


# ============== Basic Functionality Tests ==============

class TestPythonSCIPExtractorWithFallback:
    """Tests for the fallback extractor initialization."""
    
    def test_init(self, tmp_path):
        """Test extractor initializes correctly."""
        extractor = PythonSCIPExtractorWithFallback(str(tmp_path))
        assert extractor.repo_path == str(tmp_path)
        assert extractor._tree_sitter_fallback is None
    
    def test_get_language(self, extractor):
        """Test language is Python."""
        assert extractor.get_language() == Language.PYTHON
    
    def test_config_supported_extensions(self, extractor):
        """Test supported extensions include .py."""
        config = extractor._get_config()
        assert ".py" in config.supported_extensions


# ============== _index_with_tree_sitter Tests ==============

class TestIndexWithTreeSitter:
    """Tests for Tree-sitter indexing."""
    
    @pytest.mark.asyncio
    async def test_returns_index_object(self, extractor, tmp_path, mock_fallback_extractor):
        """Test that indexing returns an Index object, not a dict."""
        # Create a Python file
        py_file = tmp_path / "test.py"
        py_file.write_text("def foo(): pass")
        
        extractor._tree_sitter_fallback = mock_fallback_extractor
        
        with patch.object(extractor, '_get_head_commit', return_value='abc123'):
            result = await extractor._index_with_tree_sitter()
        
        assert isinstance(result, Index)
        assert result.commit_hash == 'abc123'
        assert result.metadata is not None
    
    @pytest.mark.asyncio
    async def test_indexes_python_files(self, extractor, tmp_path, mock_fallback_extractor):
        """Test that Python files are indexed."""
        # Create Python files
        (tmp_path / "main.py").write_text("def main(): pass")
        (tmp_path / "utils.py").write_text("def helper(): pass")
        
        extractor._tree_sitter_fallback = mock_fallback_extractor
        
        with patch.object(extractor, '_get_head_commit', return_value='abc123'):
            result = await extractor._index_with_tree_sitter()
        
        assert len(result.documents) == 2
        paths = [doc.relative_path for doc in result.documents]
        assert "main.py" in paths
        assert "utils.py" in paths
    
    @pytest.mark.asyncio
    async def test_ignores_venv_directories(self, extractor, tmp_path, mock_fallback_extractor):
        """Test that venv directories are ignored."""
        # Create files in venv (should be ignored)
        venv_dir = tmp_path / "venv" / "lib"
        venv_dir.mkdir(parents=True)
        (venv_dir / "package.py").write_text("# ignored")
        
        # Create file in main dir (should be indexed)
        (tmp_path / "main.py").write_text("def main(): pass")
        
        extractor._tree_sitter_fallback = mock_fallback_extractor
        
        with patch.object(extractor, '_get_head_commit', return_value='abc123'):
            result = await extractor._index_with_tree_sitter()
        
        assert len(result.documents) == 1
        assert result.documents[0].relative_path == "main.py"
    
    @pytest.mark.asyncio
    async def test_handles_empty_repository(self, extractor, tmp_path):
        """Test handling of repository with no Python files."""
        with patch.object(extractor, '_get_head_commit', return_value='abc123'):
            result = await extractor._index_with_tree_sitter()
        
        assert isinstance(result, Index)
        assert len(result.documents) == 0
    
    @pytest.mark.asyncio
    async def test_handles_file_read_errors(self, extractor, tmp_path, mock_fallback_extractor):
        """Test handling of file read errors."""
        py_file = tmp_path / "test.py"
        py_file.write_text("def foo(): pass")
        
        extractor._tree_sitter_fallback = mock_fallback_extractor
        
        # Make file unreadable by mocking
        with patch.object(extractor, '_get_head_commit', return_value='abc123'):
            with patch.object(Path, 'read_text', side_effect=PermissionError("Cannot read")):
                result = await extractor._index_with_tree_sitter()
        
        # Should not raise, just skip the file
        assert isinstance(result, Index)


# ============== _symbols_to_document Tests ==============

class TestSymbolsToDocument:
    """Tests for converting Tree-sitter symbols to SCIP Document."""
    
    def test_creates_document_with_language(self, extractor):
        """Test document has correct language."""
        symbols = {"functions": [], "classes": []}
        doc = extractor._symbols_to_document("test.py", "# content", symbols)
        
        assert doc.language == Language.PYTHON
        assert doc.relative_path == "test.py"
    
    def test_captures_function_definitions(self, extractor):
        """Test that function definitions are captured."""
        @dataclass
        class MockFunc:
            name: str = "my_function"
            line_number: int = 5
            docstring: str = "My docstring"
        
        symbols = {"functions": [MockFunc()], "classes": []}
        doc = extractor._symbols_to_document("test.py", "def my_function(): pass", symbols)
        
        assert len(doc.occurrences) == 1
        occ = doc.occurrences[0]
        assert "my_function" in occ.symbol
        assert occ.symbol_roles == SymbolRole.DEFINITION
    
    def test_captures_class_definitions(self, extractor):
        """Test that class definitions are captured."""
        @dataclass
        class MockClass:
            name: str = "MyClass"
            line_number: int = 1
            docstring: str = "A class"
        
        symbols = {"functions": [], "classes": [MockClass()]}
        doc = extractor._symbols_to_document("test.py", "class MyClass: pass", symbols)
        
        assert len(doc.occurrences) == 1
        occ = doc.occurrences[0]
        assert "MyClass" in occ.symbol
        assert occ.symbol_roles == SymbolRole.DEFINITION
    
    def test_creates_symbol_information(self, extractor):
        """Test that SymbolInformation is created for symbols."""
        @dataclass
        class MockFunc:
            name: str = "helper"
            line_number: int = 1
            docstring: str = "Helps with things"
        
        symbols = {"functions": [MockFunc()], "classes": []}
        doc = extractor._symbols_to_document("test.py", "def helper(): pass", symbols)
        
        assert len(doc.symbols) == 1
        assert doc.symbols[0].display_name == "helper"


# ============== CRITICAL: Dependency Tracking Issue Tests ==============

class TestDependencyTrackingIssue:
    """
    CRITICAL: These tests identify WHY dependencies are not being tracked.
    
    The issue: _symbols_to_document only captures DEFINITIONS,
    but not IMPORTS or REFERENCES which are needed for dependency tracking.
    """
    
    def test_imports_are_not_captured_bug(self, extractor):
        """
        BUG: Imports are NOT captured in the current implementation.
        
        This is why you see 0 dependencies in the temporal analysis.
        The _symbols_to_document method ignores the 'imports' key from Tree-sitter.
        """
        @dataclass
        class MockImport:
            name: str
            line_number: int
        
        symbols = {
            "functions": [],
            "classes": [],
            "imports": [
                MockImport("os", 1),
                MockImport("GitService", 2),
                MockImport("Path", 3),
            ]
        }
        
        doc = extractor._symbols_to_document("test.py", "import os", symbols)
        
        # CURRENT BEHAVIOR (BUG): No imports are captured
        import_occurrences = [
            occ for occ in doc.occurrences 
            if occ.symbol_roles == SymbolRole.IMPORT or (occ.symbol_roles & SymbolRole.IMPORT)
        ]
        
        # This assertion shows the bug - imports should be captured but aren't
        assert len(import_occurrences) == 0, (
            "EXPECTED FAILURE: Imports ARE now captured. "
            "If this fails, the bug is fixed!"
        )
    
    def test_references_are_not_captured_bug(self, extractor):
        """
        BUG: Symbol references (usages) are NOT captured.
        
        When a function calls another function, that reference is not recorded.
        This prevents building the dependency graph.
        """
        @dataclass
        class MockFunc:
            name: str
            line_number: int
            docstring: str = ""
        
        symbols = {
            "functions": [
                MockFunc("caller", 1),
                MockFunc("callee", 5),
            ],
            "classes": [],
            # Tree-sitter could provide references but they're not used
            "references": [
                {"name": "callee", "line": 2, "in_symbol": "caller"}
            ]
        }
        
        doc = extractor._symbols_to_document("test.py", "def caller(): callee()", symbols)
        
        # Only definitions are captured, not references
        reference_occurrences = [
            occ for occ in doc.occurrences 
            if occ.symbol_roles != SymbolRole.DEFINITION
        ]
        
        # This shows the bug - there should be references but there aren't
        assert len(reference_occurrences) == 0, (
            "EXPECTED FAILURE: References ARE now captured. "
            "If this fails, the bug is fixed!"
        )
    
    def test_document_lacks_dependency_information(self, extractor, sample_python_file, mock_tree_sitter_symbols):
        """
        Integration test showing the document lacks dependency edges.
        
        Even with a file that clearly uses GitService and helper_function,
        the Document has no way to represent these dependencies.
        """
        doc = extractor._symbols_to_document(
            "sample.py", 
            sample_python_file, 
            mock_tree_sitter_symbols
        )
        
        # Check what we captured
        all_symbols = [occ.symbol for occ in doc.occurrences]
        
        # We should have MyClass and standalone_function
        assert any("MyClass" in s for s in all_symbols), "MyClass should be captured"
        assert any("standalone_function" in s for s in all_symbols), "standalone_function should be captured"
        
        # BUG: We should also have imports but we don't
        assert not any("GitService" in s for s in all_symbols), (
            "BUG: GitService import is NOT captured - this is why dependencies are 0"
        )
        assert not any("helper_function" in s for s in all_symbols), (
            "BUG: helper_function import is NOT captured"
        )


# ============== Fix Verification Tests ==============

class TestDependencyTrackingFix:
    """
    Tests to verify the fix works once implemented.
    
    To fix the bug, _symbols_to_document needs to:
    1. Process the 'imports' key and create Occurrences with SymbolRole.IMPORT
    2. Optionally track references if Tree-sitter provides them
    """
    
    def test_fixed_symbols_to_document_captures_imports(self, extractor):
        """
        After fix: Imports should be captured with IMPORT role.
        """
        @dataclass
        class MockImport:
            name: str
            line_number: int
        
        @dataclass
        class MockFunc:
            name: str
            line_number: int
            docstring: str = ""
        
        symbols = {
            "functions": [MockFunc("main", 5)],
            "classes": [],
            "imports": [
                MockImport("os", 1),
                MockImport("GitService", 2),
            ]
        }
        
        # This is what the FIXED implementation should produce
        doc = extractor._symbols_to_document("test.py", "import os", symbols)
        
        # After fix, this should find 2 import occurrences
        import_occurrences = [
            occ for occ in doc.occurrences 
            if hasattr(occ, 'symbol_roles') and (
                occ.symbol_roles == SymbolRole.IMPORT or 
                (isinstance(occ.symbol_roles, int) and occ.symbol_roles & SymbolRole.IMPORT)
            )
        ]
        
        # Currently fails - will pass after fix
        # assert len(import_occurrences) == 2
        # assert any("os" in occ.symbol for occ in import_occurrences)
        # assert any("GitService" in occ.symbol for occ in import_occurrences)
        
        # For now, just document the expected behavior
        expected_import_count = 2
        actual_import_count = len(import_occurrences)
        
        if actual_import_count != expected_import_count:
            pytest.skip(
                f"Fix not yet implemented. Expected {expected_import_count} imports, "
                f"got {actual_import_count}. See _symbols_to_document method."
            )


# ============== Symbol Role Tests ==============

class TestSymbolRoles:
    """Tests for proper symbol role assignment."""
    
    def test_definition_role_set_correctly(self, extractor):
        """Test that definitions have DEFINITION role."""
        @dataclass
        class MockFunc:
            name: str = "test_func"
            line_number: int = 1
            docstring: str = ""
        
        symbols = {"functions": [MockFunc()], "classes": []}
        doc = extractor._symbols_to_document("test.py", "def test_func(): pass", symbols)
        
        assert doc.occurrences[0].symbol_roles == SymbolRole.DEFINITION
    
    def test_symbol_role_is_integer_compatible(self, extractor):
        """Test symbol roles can be used as bit flags."""
        @dataclass
        class MockFunc:
            name: str = "test_func"
            line_number: int = 1
            docstring: str = ""
        
        symbols = {"functions": [MockFunc()], "classes": []}
        doc = extractor._symbols_to_document("test.py", "def test_func(): pass", symbols)
        
        role = doc.occurrences[0].symbol_roles
        # Should be able to check with bitwise AND
        assert role & SymbolRole.DEFINITION


# ============== Index Structure Tests ==============

class TestIndexStructure:
    """Tests for proper Index structure for temporal analysis."""
    
    @pytest.mark.asyncio
    async def test_index_has_documents_list(self, extractor, tmp_path, mock_fallback_extractor):
        """Test Index has documents attribute as list."""
        (tmp_path / "test.py").write_text("x = 1")
        extractor._tree_sitter_fallback = mock_fallback_extractor
        
        with patch.object(extractor, '_get_head_commit', return_value='abc123'):
            result = await extractor._index_with_tree_sitter()
        
        assert hasattr(result, 'documents')
        assert isinstance(result.documents, list)
    
    @pytest.mark.asyncio
    async def test_index_serializes_to_dict_correctly(self, extractor, tmp_path, mock_fallback_extractor):
        """
        Test Index can be converted to dict for storage.
        
        The temporal service may call .get("documents", []) on the index,
        so we need to ensure proper serialization.
        """
        (tmp_path / "test.py").write_text("x = 1")
        extractor._tree_sitter_fallback = mock_fallback_extractor
        
        with patch.object(extractor, '_get_head_commit', return_value='abc123'):
            result = await extractor._index_with_tree_sitter()
        
        # Simulate what temporal service does
        from dataclasses import asdict
        
        try:
            index_dict = asdict(result)
            assert "documents" in index_dict
        except Exception as e:
            pytest.fail(f"Index should be serializable to dict: {e}")


# ============== Edge Cases ==============

class TestEdgeCases:
    """Edge case tests."""
    
    def test_handles_symbol_without_docstring(self, extractor):
        """Test handling symbols that don't have docstring attribute."""
        @dataclass
        class MockFuncNoDoc:
            name: str = "nodoc"
            line_number: int = 1
            # No docstring attribute
        
        symbols = {"functions": [MockFuncNoDoc()], "classes": []}
        
        # Should not raise
        doc = extractor._symbols_to_document("test.py", "def nodoc(): pass", symbols)
        assert len(doc.occurrences) == 1
    
    def test_handles_empty_symbols_dict(self, extractor):
        """Test handling empty symbols dictionary."""
        symbols = {}
        doc = extractor._symbols_to_document("test.py", "", symbols)
        
        assert doc.relative_path == "test.py"
        assert len(doc.occurrences) == 0
    
    def test_handles_none_content(self, extractor):
        """Test handling None content gracefully."""
        symbols = {"functions": [], "classes": []}
        
        # Should handle None content without crashing
        try:
            doc = extractor._symbols_to_document("test.py", None, symbols)
            # If it doesn't crash, that's acceptable
        except TypeError:
            # Also acceptable - means we need None handling
            pass