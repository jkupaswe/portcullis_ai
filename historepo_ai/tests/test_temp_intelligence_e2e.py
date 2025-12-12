"""
Tests for temporal intelligence integration.

Verifies that:
- Index objects from Python SCIP extractor are correctly converted to dicts
- Documents are preserved during conversion
- Temporal SCIP service can extract symbols from converted indices
"""
import os
import sys
import pytest
from datetime import datetime, timezone
from unittest.mock import Mock, AsyncMock, patch, MagicMock

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from models.scip_schemas import (
    Index, Document, Occurrence, SymbolInformation,
    Range, Position, Language, SymbolRole, Metadata
)


# ============== Fixtures ==============

@pytest.fixture
def sample_index():
    """Create a sample Index object similar to what PythonSCIPExtractor produces."""
    doc1 = Document(
        relative_path="src/utils.py",
        language=Language.PYTHON,
        occurrences=[
            Occurrence(
                range=Range(
                    start=Position(line=5, character=0),
                    end=Position(line=5, character=10)
                ),
                symbol="scip-python python local `src/utils.py`/helper().",
                symbol_roles=SymbolRole.DEFINITION
            ),
            Occurrence(
                range=Range(
                    start=Position(line=10, character=4),
                    end=Position(line=10, character=14)
                ),
                symbol="scip-python python local `src/utils.py`/helper().",
                symbol_roles=0  # Reference
            ),
        ],
        symbols=[
            SymbolInformation(
                symbol="scip-python python local `src/utils.py`/helper().",
                display_name="helper",
                documentation=["Helper function for utilities."],
                signature_documentation="def helper(x: int) -> str"
            )
        ],
        text="def helper(x: int) -> str:\n    return str(x)\n"
    )
    
    doc2 = Document(
        relative_path="src/models/user.py",
        language=Language.PYTHON,
        occurrences=[
            Occurrence(
                range=Range(
                    start=Position(line=1, character=0),
                    end=Position(line=1, character=4)
                ),
                symbol="scip-python python local `src/models/user.py`/`User`#",
                symbol_roles=SymbolRole.DEFINITION
            ),
            Occurrence(
                range=Range(
                    start=Position(line=5, character=4),
                    end=Position(line=5, character=12)
                ),
                symbol="scip-python python local `src/models/user.py`/`User`#validate().",
                symbol_roles=SymbolRole.DEFINITION
            ),
        ],
        symbols=[
            SymbolInformation(
                symbol="scip-python python local `src/models/user.py`/`User`#",
                display_name="User",
                documentation=["User model class."],
                signature_documentation="class User"
            ),
            SymbolInformation(
                symbol="scip-python python local `src/models/user.py`/`User`#validate().",
                display_name="validate",
                documentation=["Validate user data."],
                signature_documentation="def validate(self) -> bool"
            ),
        ],
        text="class User:\n    def validate(self) -> bool:\n        return True\n"
    )
    
    return Index(
        metadata=Metadata(
            version=1,
            tool_info={"name": "tree-sitter", "version": "fallback"},
            project_root="/test/repo"
        ),
        documents=[doc1, doc2],
        external_symbols=[],
        commit_hash="abc123def456",
        indexed_at=datetime.now(timezone.utc),
        parent_index_hash=""
    )


@pytest.fixture
def mock_git_service():
    """Create a mock GitService."""
    git_service = Mock()
    git_service.repo = Mock()
    git_service.repo.working_dir = "/test/repo"
    git_service.repo.head.commit.hexsha = "abc123def456"
    
    # Mock commit iteration
    mock_commit = Mock()
    mock_commit.hexsha = "abc123def456"
    mock_commit.committed_datetime = datetime.now(timezone.utc)
    mock_commit.message = "Test commit"
    mock_commit.author = Mock()
    mock_commit.author.name = "Test Author"
    
    git_service.repo.iter_commits = Mock(return_value=[mock_commit])
    git_service.repo.commit = Mock(return_value=mock_commit)
    
    return git_service


@pytest.fixture
def mock_scip_service():
    """Create a mock SCIPService."""
    scip_service = Mock()
    scip_service.repo_id = "test_repo_id"
    return scip_service


@pytest.fixture
def mock_store():
    """Create a mock SCIPStore."""
    store = Mock()
    store.get_index = AsyncMock(return_value=None)
    store.save_index = AsyncMock(return_value=True)
    return store


# ============== Index Conversion Tests ==============

class TestIndexToDict:
    """Test the _index_to_dict conversion method."""
    
    def test_converts_index_to_dict(self, sample_index, mock_git_service, mock_scip_service, mock_store):
        """Test that Index object is correctly converted to dictionary."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        # Convert index to dict
        result = temporal_service._index_to_dict(sample_index)
        
        # Verify result is a dict
        assert isinstance(result, dict)
        
        # Verify metadata is preserved
        assert "metadata" in result
        assert result["metadata"]["version"] == 1
        assert result["metadata"]["project_root"] == "/test/repo"
        
        # Verify documents are preserved
        assert "documents" in result
        assert len(result["documents"]) == 2
        
        # Verify commit info
        assert result["commit_hash"] == "abc123def456"
        assert "indexed_at" in result
    
    def test_documents_have_correct_structure(self, sample_index, mock_git_service, mock_scip_service, mock_store):
        """Test that converted documents have the correct structure."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        result = temporal_service._index_to_dict(sample_index)
        
        # Check first document
        doc1 = result["documents"][0]
        assert doc1["relative_path"] == "src/utils.py"
        assert doc1["language"] == "python"
        assert "occurrences" in doc1
        assert "symbols" in doc1
        assert "text" in doc1
        
        # Check occurrences are converted
        assert len(doc1["occurrences"]) == 2
        occ = doc1["occurrences"][0]
        assert "symbol" in occ
        assert "symbol_roles" in occ
        assert "range" in occ
        assert occ["symbol"] == "scip-python python local `src/utils.py`/helper()."
        assert occ["symbol_roles"] == SymbolRole.DEFINITION
        
        # Check symbols are converted
        assert len(doc1["symbols"]) == 1
        sym = doc1["symbols"][0]
        assert sym["symbol"] == "scip-python python local `src/utils.py`/helper()."
        assert sym["display_name"] == "helper"
        assert sym["documentation"] == ["Helper function for utilities."]
    
    def test_occurrence_ranges_are_converted(self, sample_index, mock_git_service, mock_scip_service, mock_store):
        """Test that occurrence ranges are properly converted to SCIP format."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        result = temporal_service._index_to_dict(sample_index)
        
        # Check range conversion (single-line should be [line, startChar, endChar])
        occ = result["documents"][0]["occurrences"][0]
        assert isinstance(occ["range"], list)
        assert len(occ["range"]) >= 3
        assert occ["range"][0] == 5  # line
        assert occ["range"][1] == 0  # start character
    
    def test_dict_input_returns_unchanged(self, mock_git_service, mock_scip_service, mock_store):
        """Test that dict input is returned unchanged."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        input_dict = {
            "metadata": {"version": 1},
            "documents": [{"relative_path": "test.py"}],
            "commit_hash": "xyz789"
        }
        
        result = temporal_service._index_to_dict(input_dict)
        
        assert result is input_dict  # Same object returned
    
    def test_empty_index_conversion(self, mock_git_service, mock_scip_service, mock_store):
        """Test conversion of an empty index."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        empty_index = Index(
            metadata=Metadata(version=1, tool_info={}, project_root=""),
            documents=[],
            external_symbols=[],
            commit_hash="empty123",
            indexed_at=datetime.now(timezone.utc),
            parent_index_hash=""
        )
        
        result = temporal_service._index_to_dict(empty_index)
        
        assert isinstance(result, dict)
        assert len(result["documents"]) == 0
        assert result["commit_hash"] == "empty123"


# ============== Symbol Extraction Tests ==============

class TestSymbolExtraction:
    """Test that symbols can be extracted from converted indices."""
    
    def test_extract_symbols_from_converted_index(self, sample_index, mock_git_service, mock_scip_service, mock_store):
        """Test that _extract_symbols_from_index works with converted index."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        # Convert index to dict
        index_dict = temporal_service._index_to_dict(sample_index)
        
        # Extract symbols
        symbols = temporal_service._extract_symbols_from_index(index_dict, "abc123def456")
        
        # Should find symbols from both documents
        assert len(symbols) > 0
        
        # Check that symbol snapshots have required fields
        for symbol_id, snapshot in symbols.items():
            assert snapshot.symbol_id is not None
            assert snapshot.name is not None
            assert snapshot.file_path is not None
            assert snapshot.commit_hash == "abc123def456"
    
    def test_extract_dependencies_from_converted_index(self, sample_index, mock_git_service, mock_scip_service, mock_store):
        """Test that _extract_dependencies_from_index works with converted index."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        # Convert index to dict
        index_dict = temporal_service._index_to_dict(sample_index)
        
        # Extract dependencies (should not raise)
        dependencies = temporal_service._extract_dependencies_from_index(index_dict, "abc123def456")
        
        # Should return a list (may be empty if no references)
        assert isinstance(dependencies, list)


# ============== Caching Tests ==============

class TestCacheIndex:
    """Test the _cache_index method with Index objects."""
    
    @pytest.mark.asyncio
    async def test_cache_index_with_index_object(self, sample_index, mock_git_service, mock_scip_service, mock_store):
        """Test that _cache_index properly handles Index objects."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        # Cache the index
        await temporal_service._cache_index("abc123def456", sample_index)
        
        # Verify save_index was called
        mock_store.save_index.assert_called_once()
        
        # Get the call arguments
        call_args = mock_store.save_index.call_args
        repo_id, commit_hash, index_dict, metadata = call_args[0]
        
        # Verify the index was converted to dict
        assert isinstance(index_dict, dict)
        assert "documents" in index_dict
        assert len(index_dict["documents"]) == 2
        
        # Verify metadata
        assert metadata.commit_hash == "abc123def456"
        assert metadata.file_count == 2
        assert metadata.symbol_count > 0
    
    @pytest.mark.asyncio
    async def test_cache_index_preserves_document_count(self, sample_index, mock_git_service, mock_scip_service, mock_store):
        """Test that document count is preserved after caching."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        original_doc_count = len(sample_index.documents)
        
        await temporal_service._cache_index("abc123def456", sample_index)
        
        # Get the saved index dict
        call_args = mock_store.save_index.call_args
        _, _, index_dict, _ = call_args[0]
        
        # Verify document count matches
        assert len(index_dict["documents"]) == original_doc_count
    
    @pytest.mark.asyncio
    async def test_cache_index_with_empty_index_skipped(self, mock_git_service, mock_scip_service, mock_store):
        """Test that empty/None index is not cached."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        # Try to cache None
        await temporal_service._cache_index("abc123", None)
        
        # Verify save_index was NOT called
        mock_store.save_index.assert_not_called()


# ============== End-to-End Integration Tests ==============

class TestPythonSCIPToTemporalIntegration:
    """Test the full flow from Python SCIP extractor to temporal service."""
    
    def test_index_object_compatibility(self, sample_index, mock_git_service, mock_scip_service, mock_store):
        """Test that Index from Python SCIP extractor is compatible with temporal service."""
        from services.temporal.temporal_scip_service import TemporalSCIPService, IndexedCommit
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        # Create an IndexedCommit with the Index object
        indexed_commit = IndexedCommit(
            commit_hash="abc123def456",
            timestamp=datetime.now(timezone.utc),
            message="Test commit",
            author="Test Author",
            index=sample_index,  # Pass Index object directly
            symbols={},
            dependencies=[]
        )
        
        # The temporal service should be able to work with this
        indexed_commits = {"abc123def456": indexed_commit}
        
        # This simulates what _extract_all_symbol_snapshots does
        for commit_hash, indexed in indexed_commits.items():
            index_data = indexed.index
            
            # Handle both Index objects and dicts
            if hasattr(index_data, 'documents'):
                # It's an Index object - convert to dict
                index_data = temporal_service._index_to_dict(index_data)
            
            docs = index_data.get("documents", [])
            
            # Verify we got documents
            assert len(docs) == 2
            
            # Verify we can extract symbols
            symbols = temporal_service._extract_symbols_from_index(index_data, commit_hash)
            assert len(symbols) > 0
    
    def test_occurrence_and_symbol_preservation(self, sample_index, mock_git_service, mock_scip_service, mock_store):
        """Test that occurrences and symbols are preserved through conversion."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        # Count original occurrences and symbols
        original_occurrences = sum(len(doc.occurrences) for doc in sample_index.documents)
        original_symbols = sum(len(doc.symbols) for doc in sample_index.documents)
        
        # Convert
        index_dict = temporal_service._index_to_dict(sample_index)
        
        # Count converted occurrences and symbols
        converted_occurrences = sum(len(doc["occurrences"]) for doc in index_dict["documents"])
        converted_symbols = sum(len(doc["symbols"]) for doc in index_dict["documents"])
        
        # Verify counts match
        assert converted_occurrences == original_occurrences
        assert converted_symbols == original_symbols


# ============== Edge Case Tests ==============

class TestEdgeCases:
    """Test edge cases in index conversion."""
    
    def test_document_with_no_occurrences(self, mock_git_service, mock_scip_service, mock_store):
        """Test conversion of document with no occurrences."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        index = Index(
            metadata=Metadata(version=1, tool_info={}, project_root=""),
            documents=[
                Document(
                    relative_path="empty.py",
                    language=Language.PYTHON,
                    occurrences=[],
                    symbols=[],
                    text=""
                )
            ],
            external_symbols=[],
            commit_hash="test123",
            indexed_at=datetime.now(timezone.utc),
            parent_index_hash=""
        )
        
        result = temporal_service._index_to_dict(index)
        
        assert len(result["documents"]) == 1
        assert result["documents"][0]["occurrences"] == []
        assert result["documents"][0]["symbols"] == []
    
    def test_document_with_multiline_range(self, mock_git_service, mock_scip_service, mock_store):
        """Test conversion of document with multi-line ranges."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        index = Index(
            metadata=Metadata(version=1, tool_info={}, project_root=""),
            documents=[
                Document(
                    relative_path="multiline.py",
                    language=Language.PYTHON,
                    occurrences=[
                        Occurrence(
                            range=Range(
                                start=Position(line=1, character=0),
                                end=Position(line=5, character=10)  # Multi-line
                            ),
                            symbol="test_symbol",
                            symbol_roles=SymbolRole.DEFINITION
                        )
                    ],
                    symbols=[],
                    text=""
                )
            ],
            external_symbols=[],
            commit_hash="test123",
            indexed_at=datetime.now(timezone.utc),
            parent_index_hash=""
        )
        
        result = temporal_service._index_to_dict(index)
        
        occ = result["documents"][0]["occurrences"][0]
        # Multi-line range should have 4 elements
        assert len(occ["range"]) == 4
        assert occ["range"][0] == 1  # start line
        assert occ["range"][2] == 5  # end line
    
    def test_symbol_with_empty_documentation(self, mock_git_service, mock_scip_service, mock_store):
        """Test conversion of symbol with empty documentation."""
        from services.temporal.temporal_scip_service import TemporalSCIPService
        
        temporal_service = TemporalSCIPService(
            git_service=mock_git_service,
            scip_service=mock_scip_service,
            llm_service=None,
            store=mock_store
        )
        
        index = Index(
            metadata=Metadata(version=1, tool_info={}, project_root=""),
            documents=[
                Document(
                    relative_path="nodoc.py",
                    language=Language.PYTHON,
                    occurrences=[],
                    symbols=[
                        SymbolInformation(
                            symbol="no_doc_symbol",
                            display_name="no_doc",
                            documentation=[],  # Empty
                            signature_documentation=""
                        )
                    ],
                    text=""
                )
            ],
            external_symbols=[],
            commit_hash="test123",
            indexed_at=datetime.now(timezone.utc),
            parent_index_hash=""
        )
        
        result = temporal_service._index_to_dict(index)
        
        sym = result["documents"][0]["symbols"][0]
        assert sym["documentation"] == []
        assert sym["signature_documentation"] == ""