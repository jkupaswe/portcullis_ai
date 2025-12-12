"""
Tests for SCIP service and extractors.

Tests cover:
- SCIP extractor availability detection
- Symbol extraction from various languages
- Factory pattern and language detection
- Index storage and retrieval
- Fallback to Tree-sitter
"""
import sys
import os
import pytest
import tempfile
import shutil
from pathlib import Path
from unittest.mock import Mock, patch, AsyncMock
from datetime import datetime

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Note: Fixtures are automatically loaded from conftest.py by pytest
# No need to import sample_fixture - it's available automatically


# ============== Fixtures ==============

@pytest.fixture
def temp_repo():
    """Create a temporary git repository for testing."""
    tmpdir = tempfile.mkdtemp()
    repo_path = Path(tmpdir)
    
    # Initialize git repo
    os.system(f"cd {tmpdir} && git init -q")
    os.system(f"cd {tmpdir} && git config user.email 'test@test.com'")
    os.system(f"cd {tmpdir} && git config user.name 'Test'")
    
    yield repo_path
    
    # Cleanup
    shutil.rmtree(tmpdir, ignore_errors=True)


@pytest.fixture
def python_test_file():
    """Sample Python code for testing."""
    return '''
"""Sample Python module."""

import os
from typing import List, Optional

class User:
    """A user class."""
    
    def __init__(self, name: str, email: str):
        self.name = name
        self.email = email
    
    def validate(self) -> bool:
        """Validate user data."""
        return bool(self.name and self.email)
    
    @property
    def display_name(self) -> str:
        return f"{self.name} <{self.email}>"


def process_users(users: List[User]) -> List[str]:
    """Process a list of users."""
    return [u.display_name for u in users if u.validate()]


MAX_USERS = 100
_internal_counter = 0
'''


@pytest.fixture
def typescript_test_file():
    """Sample TypeScript code for testing."""
    return '''
import { Request, Response } from 'express';

interface User {
    id: number;
    name: string;
    email: string;
}

export class UserService {
    private users: User[] = [];
    
    async findById(id: number): Promise<User | null> {
        return this.users.find(u => u.id === id) || null;
    }
    
    async create(name: string, email: string): Promise<User> {
        const user: User = {
            id: Date.now(),
            name,
            email
        };
        this.users.push(user);
        return user;
    }
}

export const MAX_USERS = 1000;
'''


@pytest.fixture
def csharp_test_file():
    """Sample C# code for testing."""
    return '''
using System;
using System.Collections.Generic;
using System.Threading.Tasks;

namespace MyApp.Models
{
    public interface IUserRepository
    {
        Task<User> GetByIdAsync(int id);
        Task<IEnumerable<User>> GetAllAsync();
    }
    
    public class User
    {
        public int Id { get; set; }
        public string Name { get; set; }
        public string Email { get; set; }
        
        public bool Validate()
        {
            return !string.IsNullOrEmpty(Name) && !string.IsNullOrEmpty(Email);
        }
    }
    
    public class UserRepository : IUserRepository
    {
        private readonly List<User> _users = new();
        
        public async Task<User> GetByIdAsync(int id)
        {
            return await Task.FromResult(_users.Find(u => u.Id == id));
        }
        
        public async Task<IEnumerable<User>> GetAllAsync()
        {
            return await Task.FromResult(_users);
        }
    }
    
    public static class Constants
    {
        public const int MAX_USERS = 100;
        public static readonly string APP_NAME = "MyApp";
    }
}
'''


@pytest.fixture
def cpp_test_file():
    """Sample C++ code for testing."""
    return '''
#ifndef USER_H
#define USER_H

#include <string>
#include <vector>
#include <memory>

namespace myapp {

class User {
public:
    User(const std::string& name, const std::string& email);
    virtual ~User() = default;
    
    bool validate() const;
    std::string getDisplayName() const;
    
private:
    std::string name_;
    std::string email_;
};

template<typename T>
class Repository {
public:
    virtual ~Repository() = default;
    virtual std::shared_ptr<T> findById(int id) = 0;
    virtual std::vector<std::shared_ptr<T>> findAll() = 0;
};

constexpr int MAX_USERS = 100;

}  // namespace myapp

#endif  // USER_H
'''


@pytest.fixture
def c_test_file():
    """Sample C code for testing."""
    return '''
#ifndef UTILS_H
#define UTILS_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_BUFFER_SIZE 1024
#define MIN(a, b) ((a) < (b) ? (a) : (b))

typedef struct {
    int id;
    char name[100];
    char email[100];
} User;

typedef enum {
    STATUS_OK = 0,
    STATUS_ERROR = -1,
    STATUS_NOT_FOUND = -2
} Status;

User* user_create(const char* name, const char* email);
void user_destroy(User* user);
int user_validate(const User* user);

static inline int is_valid_email(const char* email) {
    return email && strchr(email, '@') != NULL;
}

#endif  // UTILS_H
'''


# ============== Schema Tests ==============

class TestSCIPSchemas:
    """Test SCIP schema dataclasses."""
    
    def test_position_comparison(self):
        """Test Position ordering."""
        from models.scip_schemas import Position
        
        p1 = Position(line=0, character=5)
        p2 = Position(line=0, character=10)
        p3 = Position(line=1, character=0)
        
        assert p1 < p2
        assert p2 < p3
        assert p1 < p3
    
    def test_range_contains(self):
        """Test Range.contains()."""
        from models.scip_schemas import Position, Range
        
        r = Range(
            start=Position(line=5, character=0),
            end=Position(line=5, character=20)
        )
        
        assert r.contains(Position(5, 10))
        assert not r.contains(Position(4, 10))
        assert not r.contains(Position(6, 0))
    
    def test_range_scip_format(self):
        """Test Range to/from SCIP format conversion."""
        from models.scip_schemas import Position, Range
        
        # Single-line range
        r1 = Range(
            start=Position(10, 5),
            end=Position(10, 15)
        )
        scip_r1 = r1.to_scip_range()
        assert scip_r1 == [10, 5, 15]
        
        r1_back = Range.from_scip_range(scip_r1)
        assert r1_back.start.line == 10
        assert r1_back.end.character == 15
        
        # Multi-line range
        r2 = Range(
            start=Position(10, 5),
            end=Position(12, 20)
        )
        scip_r2 = r2.to_scip_range()
        assert scip_r2 == [10, 5, 12, 20]
    
    def test_occurrence_roles(self):
        """Test Occurrence role checking."""
        from models.scip_schemas import (
            Occurrence, Range, Position, SymbolRole
        )
        
        # Definition occurrence
        occ_def = Occurrence(
            range=Range(Position(0, 0), Position(0, 10)),
            symbol="test",
            symbol_roles=SymbolRole.DEFINITION
        )
        assert occ_def.is_definition()
        assert not occ_def.is_reference()
        
        # Import occurrence
        occ_import = Occurrence(
            range=Range(Position(0, 0), Position(0, 10)),
            symbol="test",
            symbol_roles=SymbolRole.IMPORT
        )
        assert occ_import.is_import()
        
        # Combined roles
        occ_multi = Occurrence(
            range=Range(Position(0, 0), Position(0, 10)),
            symbol="test",
            symbol_roles=SymbolRole.DEFINITION | SymbolRole.WRITE_ACCESS
        )
        assert occ_multi.is_definition()
        assert occ_multi.is_write()
    
    def test_document_queries(self):
        """Test Document query methods."""
        from models.scip_schemas import (
            Document, Occurrence, SymbolInformation,
            Range, Position, Language, SymbolRole
        )
        
        doc = Document(
            relative_path="test.py",
            language=Language.PYTHON,
            occurrences=[
                Occurrence(
                    range=Range(Position(5, 0), Position(5, 10)),
                    symbol="MyClass",
                    symbol_roles=SymbolRole.DEFINITION
                ),
                Occurrence(
                    range=Range(Position(10, 0), Position(10, 10)),
                    symbol="MyClass",
                    symbol_roles=0  # Reference
                ),
                Occurrence(
                    range=Range(Position(15, 0), Position(15, 10)),
                    symbol="MyClass",
                    symbol_roles=0  # Reference
                ),
            ],
            symbols=[
                SymbolInformation(
                    symbol="MyClass",
                    display_name="MyClass"
                )
            ]
        )
        
        # Get definitions
        defs = doc.get_definitions()
        assert len(defs) == 1
        assert defs[0].symbol == "MyClass"
        
        # Get references
        refs = doc.get_references("MyClass")
        assert len(refs) == 2
        
        # Get symbol at position
        sym = doc.get_symbol_at(5, 5)
        assert sym == "MyClass"
        
        # Get symbol info
        info = doc.get_symbol_info("MyClass")
        assert info is not None
        assert info.display_name == "MyClass"
    
    def test_scip_symbol_utilities(self):
        """Test SCIPSymbol helper methods."""
        from models.scip_schemas import SCIPSymbol
        
        # Create symbol
        symbol = SCIPSymbol.create(
            "scip-python",
            "python mypackage 1.0.0",
            "`src/utils.py`/",
            "helper()."
        )
        assert "scip-python" in symbol
        assert "helper()." in symbol
        
        # Parse symbol
        parsed = SCIPSymbol.parse(symbol)
        assert parsed["scheme"] == "scip-python"
        
        # Get display name
        name = SCIPSymbol.get_display_name(symbol)
        assert name == "helper"
        
        # Descriptors
        assert SCIPSymbol.descriptor_for_type("MyClass") == "`MyClass`#"
        assert SCIPSymbol.descriptor_for_method("run") == "run()."
        assert SCIPSymbol.descriptor_for_package("utils") == "`utils`/"


# ============== Factory Tests ==============

class TestSCIPFactory:
    """Test SCIP extractor factory."""
    
    def test_get_registered_languages(self):
        """Test that languages are registered."""
        from services.scip import get_registered_languages
        
        languages = get_registered_languages()
        # At minimum, Python should be available (has pip-installable indexer)
        assert isinstance(languages, list)
    
    def test_get_extractor_for_extension(self, temp_repo):
        """Test extension-to-language mapping."""
        from services.scip import SCIPExtractorFactory
        
        # These should return extractors (or None if not installed)
        py_ext = SCIPExtractorFactory.get_extractor_for_file(
            "test.py", str(temp_repo)
        )
        ts_ext = SCIPExtractorFactory.get_extractor_for_file(
            "test.ts", str(temp_repo)
        )
        cs_ext = SCIPExtractorFactory.get_extractor_for_file(
            "test.cs", str(temp_repo)
        )
        cpp_ext = SCIPExtractorFactory.get_extractor_for_file(
            "test.cpp", str(temp_repo)
        )
        
        # Extractors should be returned (may or may not be available)
        # The factory should not raise errors
    
    def test_get_supported_extensions(self):
        """Test supported extensions list."""
        from services.scip import SCIPExtractorFactory
        
        extensions = SCIPExtractorFactory.get_supported_extensions()
        
        assert ".py" in extensions
        assert ".ts" in extensions
        assert ".cs" in extensions
        assert ".cpp" in extensions
        assert ".java" in extensions
        assert ".go" in extensions
        assert ".rs" in extensions
    
    def test_cache_clearing(self, temp_repo):
        """Test extractor cache can be cleared."""
        from services.scip import SCIPExtractorFactory
        
        # Get an extractor
        ext1 = SCIPExtractorFactory.get_extractor_for_language(
            "python", str(temp_repo)
        )
        
        # Clear cache
        SCIPExtractorFactory.clear_cache()
        
        # Get again - should create new instance
        ext2 = SCIPExtractorFactory.get_extractor_for_language(
            "python", str(temp_repo)
        )
        
        # These might be the same object if caching is disabled
        # but the clear_cache should not error


# ============== Extractor Tests ==============

class TestPythonExtractor:
    """Test Python SCIP extractor."""
    
    def test_python_extractor_creation(self, temp_repo):
        """Test creating Python SCIP extractor."""
        try:
            from services.scip import PythonSCIPExtractorWithFallback
            from models.scip_schemas import Language
            
            extractor = PythonSCIPExtractorWithFallback(str(temp_repo))
            
            assert extractor.get_language() == Language.PYTHON
            assert extractor.config.indexer_command == "scip-python"
            assert ".py" in extractor.config.supported_extensions
        except ImportError:
            pytest.skip("Python SCIP extractor not available")
    
    def test_python_availability_check(self, temp_repo):
        """Test Python SCIP availability detection."""
        try:
            from services.scip import PythonSCIPExtractorWithFallback
            
            extractor = PythonSCIPExtractorWithFallback(str(temp_repo))
            
            # is_available should return bool without error
            available = extractor.is_available()
            assert isinstance(available, bool)
            
            # If not available, fallback should exist
            if not available:
                fallback = extractor._get_tree_sitter_fallback()
                # Fallback may or may not be available depending on tree-sitter-python
                assert fallback is None or hasattr(fallback, 'extract_symbols')
        except ImportError:
            pytest.skip("Python SCIP extractor not available")
    
    @pytest.mark.asyncio
    async def test_python_fallback_indexing(self, temp_repo, python_test_file):
        """Test Python Tree-sitter fallback."""
        try:
            from services.scip import PythonSCIPExtractorWithFallback
            
            # Write test file
            test_file = temp_repo / "test_module.py"
            test_file.write_text(python_test_file)
            
            extractor = PythonSCIPExtractorWithFallback(str(temp_repo))
            
            # Index the file (will use fallback if SCIP not available)
            doc = await extractor.index_file(
                "test_module.py",
                content=python_test_file
            )
            
            assert doc.relative_path == "test_module.py"
            assert doc.language.value == "python"
            
            # Should have extracted some symbols
            if doc.occurrences:
                # Check for User class
                symbols = [o.symbol for o in doc.occurrences]
                # Clean up symbol names - strip spaces, backticks, and suffixes
                symbol_names = []
                for s in symbols:
                    # Get the last part after /
                    name = s.split("/")[-1] if "/" in s else s
                    # Strip common SCIP suffixes and formatting
                    name = name.strip().strip("`#.()").strip()
                    symbol_names.append(name)
                
                # At least one of these should be found
                found_symbols = set(symbol_names)
                expected = {"User", "validate", "process_users", "MAX_USERS", 
                           "__init__", "display_name"}
                
                # Check intersection
                matched = found_symbols & expected
                assert len(matched) > 0, f"Found symbols: {found_symbols}, Expected any of: {expected}"
        except ImportError:
            pytest.skip("Python SCIP extractor not available")


class TestCSharpExtractor:
    """Test C# SCIP extractor."""
    
    def test_csharp_extractor_creation(self, temp_repo):
        """Test C# extractor can be created."""
        try:
            from services.scip import CSharpSCIPExtractorWithFallback
            extractor = CSharpSCIPExtractorWithFallback(str(temp_repo))
            assert extractor.get_language().value == "csharp"
        except ImportError:
            pytest.skip("C# SCIP extractor not available")
    
    def test_csharp_solution_detection(self, temp_repo):
        """Test solution file detection."""
        try:
            from services.scip import CSharpSCIPExtractorWithFallback
            
            # Create a .sln file
            sln_file = temp_repo / "MyProject.sln"
            sln_file.write_text("Microsoft Visual Studio Solution File")
            
            extractor = CSharpSCIPExtractorWithFallback(str(temp_repo))
            
            # Should have found the solution
            assert extractor._solution_file is not None or extractor._find_solution_file() is not None
        
        except ImportError:
            pytest.skip("C# SCIP extractor not available")
    
    @pytest.mark.asyncio
    async def test_csharp_fallback_indexing(self, temp_repo, csharp_test_file):
        """Test C# Tree-sitter fallback."""
        try:
            from services.scip import CSharpSCIPExtractorWithFallback
            
            # Write test file
            test_file = temp_repo / "User.cs"
            test_file.write_text(csharp_test_file)
            
            extractor = CSharpSCIPExtractorWithFallback(str(temp_repo))
            
            # Index the file (will use fallback if SCIP not available)
            doc = await extractor.index_file(
                "User.cs",
                content=csharp_test_file
            )
            
            assert doc.relative_path == "User.cs"
            assert doc.language.value == "csharp"
        
        except ImportError:
            pytest.skip("C# SCIP extractor not available")


class TestCppExtractor:
    """Test C++ SCIP extractor."""
    
    def test_cpp_extractor_creation(self, temp_repo):
        """Test C++ extractor can be created."""
        try:
            from services.scip import CppSCIPExtractorWithFallback
            extractor = CppSCIPExtractorWithFallback(str(temp_repo))
            assert extractor.get_language().value == "cpp"
        except ImportError:
            pytest.skip("C++ SCIP extractor not available")
    
    def test_cpp_compile_commands_detection(self, temp_repo):
        """Test compile_commands.json detection."""
        try:
            from services.scip import CppSCIPExtractorWithFallback
            
            # Create compile_commands.json
            cc_file = temp_repo / "compile_commands.json"
            cc_file.write_text('[]')
            
            extractor = CppSCIPExtractorWithFallback(str(temp_repo))
            
            found = extractor._find_compile_commands()
            assert found is not None
            assert found.name == "compile_commands.json"
        
        except ImportError:
            pytest.skip("C++ SCIP extractor not available")
    
    @pytest.mark.asyncio
    async def test_cpp_fallback_indexing(self, temp_repo, cpp_test_file):
        """Test C++ Tree-sitter fallback."""
        try:
            from services.scip import CppSCIPExtractorWithFallback
            
            # Write test file
            test_file = temp_repo / "user.h"
            test_file.write_text(cpp_test_file)
            
            extractor = CppSCIPExtractorWithFallback(str(temp_repo))
            
            # Index the file (will use fallback if SCIP not available)
            doc = await extractor.index_file(
                "user.h",
                content=cpp_test_file
            )
            
            assert doc.relative_path == "user.h"
            assert doc.language.value == "cpp"
        
        except ImportError:
            pytest.skip("C++ SCIP extractor not available")


class TestCExtractor:
    """Test C SCIP extractor."""
    
    def test_c_extractor_creation(self, temp_repo):
        """Test C extractor can be created."""
        try:
            from services.scip import CSCIPExtractorWithFallback
            extractor = CSCIPExtractorWithFallback(str(temp_repo))
            assert extractor.get_language().value == "c"
        except ImportError:
            pytest.skip("C SCIP extractor not available")
    
    @pytest.mark.asyncio
    async def test_c_fallback_indexing(self, temp_repo, c_test_file):
        """Test C Tree-sitter fallback."""
        try:
            from services.scip import CSCIPExtractorWithFallback
            
            # Write test file
            test_file = temp_repo / "utils.h"
            test_file.write_text(c_test_file)
            
            extractor = CSCIPExtractorWithFallback(str(temp_repo))
            
            # Index the file
            doc = await extractor.index_file(
                "utils.h",
                content=c_test_file
            )
            
            assert doc.relative_path == "utils.h"
            assert doc.language.value == "c"
        
        except ImportError:
            pytest.skip("C SCIP extractor not available")


# ============== SCIP Store Tests ==============

class TestSCIPStore:
    """Test SCIP index storage."""
    
    @pytest.fixture
    def store(self, temp_repo):
        """Create a SCIP store for testing."""
        from storage.scip_store import SCIPStore
        return SCIPStore(base_path=str(temp_repo / ".scip"))
    
    @pytest.mark.asyncio
    async def test_save_and_load_index(self, store):
        """Test saving and loading an index."""
        from storage.scip_store import SCIPIndexMetadata
        from datetime import datetime
        
        repo_id = "test_repo_123"
        commit_hash = "abc123def456"
        
        index_data = {
            "metadata": {"version": 1},
            "documents": [
                {
                    "relative_path": "test.py",
                    "symbols": [{"name": "foo"}],
                    "references": []
                }
            ]
        }
        
        metadata = SCIPIndexMetadata(
            commit_hash=commit_hash,
            indexed_at=datetime.now(),
            language="python",
            file_count=1,
            symbol_count=1,
            reference_count=0,
            index_size_bytes=100,
            indexer_version="1.0.0"
        )
        
        # Save
        success = await store.save_index(repo_id, commit_hash, index_data, metadata)
        assert success
        
        # Load
        loaded = await store.get_index(repo_id, commit_hash)
        assert loaded is not None
        assert loaded["metadata"]["version"] == 1
        assert len(loaded["documents"]) == 1
    
    @pytest.mark.asyncio
    async def test_get_available_commits(self, store):
        """Test getting list of indexed commits."""
        from storage.scip_store import SCIPIndexMetadata
        from datetime import datetime
        
        repo_id = "test_repo"
        
        # Save a few indices
        for i, commit in enumerate(["abc123", "def456", "ghi789"]):
            await store.save_index(
                repo_id,
                commit,
                {"documents": []},
                SCIPIndexMetadata(
                    commit_hash=commit,
                    indexed_at=datetime.now(),
                    language="python",
                    file_count=i,
                    symbol_count=0,
                    reference_count=0,
                    index_size_bytes=0,
                    indexer_version="1.0.0"
                )
            )
        
        commits = await store.get_available_commits(repo_id)
        assert len(commits) == 3
    
    @pytest.mark.asyncio
    async def test_symbol_lookup(self, store):
        """Test finding symbol usages."""
        from storage.scip_store import SCIPIndexMetadata
        from datetime import datetime
        
        repo_id = "test_repo"
        commit = "abc123"
        
        index_data = {
            "documents": [
                {
                    "relative_path": "main.py",
                    "references": [
                        {"symbol": "User.validate", "line": 10, "is_definition": True},
                        {"symbol": "User.validate", "line": 25, "is_definition": False},
                        {"symbol": "User.validate", "line": 30, "is_definition": False},
                    ]
                },
                {
                    "relative_path": "test.py",
                    "references": [
                        {"symbol": "User.validate", "line": 5, "is_definition": False},
                    ]
                }
            ]
        }
        
        await store.save_index(
            repo_id,
            commit,
            index_data,
            SCIPIndexMetadata(
                commit_hash=commit,
                indexed_at=datetime.now(),
                language="python",
                file_count=2,
                symbol_count=1,
                reference_count=4,
                index_size_bytes=100,
                indexer_version="1.0.0"
            )
        )
        
        usages = await store.find_symbol_usages_at_commit(
            repo_id,
            "User.validate",
            commit
        )
        
        assert len(usages) == 4
        
        # Check we have both files
        files = set(u["file"] for u in usages)
        assert "main.py" in files
        assert "test.py" in files
        
        # Check definition is marked
        definitions = [u for u in usages if u.get("is_definition")]
        assert len(definitions) == 1


# ============== SCIP Service Tests ==============

class TestSCIPService:
    """Test the main SCIP service."""
    
    @pytest.fixture
    def git_service_mock(self, temp_repo):
        """Mock GitService for testing."""
        mock = Mock()
        mock.repo = Mock()
        mock.repo.working_dir = str(temp_repo)
        mock.repo.head.commit.hexsha = "abc123def456"
        mock.get_commit_history.return_value = []
        return mock
    
    def test_service_creation(self, git_service_mock):
        """Test SCIP service can be created."""
        try:
            from services.scip_service import SCIPService
            
            service = SCIPService(git_service_mock)
            assert service.repo_id  # Should have computed repo ID
        except ImportError:
            pytest.skip("SCIP service not available")
    
    def test_detect_project_languages(self, git_service_mock, temp_repo):
        """Test language detection."""
        try:
            from services.scip_service import SCIPService
            
            # Create some test files
            (temp_repo / "main.py").write_text("print('hello')")
            (temp_repo / "app.ts").write_text("console.log('hello')")
            (temp_repo / "Program.cs").write_text("class Program {}")
            
            service = SCIPService(git_service_mock)
            languages = service.detect_project_languages()
            
            assert "python" in languages
            assert languages["python"] >= 1
        except ImportError:
            pytest.skip("SCIP service not available")
    
    def test_available_languages(self, git_service_mock):
        """Test getting available languages."""
        try:
            from services.scip_service import SCIPService
            
            service = SCIPService(git_service_mock)
            available = service.get_available_languages()
            
            assert isinstance(available, list)
        except ImportError:
            pytest.skip("SCIP service not available")


# ============== Integration Tests ==============

class TestSCIPIntegration:
    """Integration tests for SCIP workflow."""
    
    @pytest.mark.asyncio
    async def test_full_indexing_workflow(self, temp_repo, python_test_file):
        """Test complete indexing workflow."""
        try:
            from services.scip import get_scip_extractor
            from storage.scip_store import SCIPStore
            
            # Setup
            test_file = temp_repo / "src" / "models.py"
            test_file.parent.mkdir(exist_ok=True)
            test_file.write_text(python_test_file)
            
            # Create extractor
            extractor = get_scip_extractor("python", str(temp_repo))
            if not extractor:
                pytest.skip("Python SCIP extractor not available")
            
            # Index file
            doc = await extractor.index_file(
                "src/models.py",
                content=python_test_file
            )
            
            # Verify document
            assert doc.relative_path == "src/models.py"
            
            # Store index
            store = SCIPStore(str(temp_repo / ".historepo" / "scip"))
            
            from storage.scip_store import SCIPIndexMetadata
            from datetime import datetime
            
            success = await store.save_index(
                repo_id="test",
                commit_hash="abc123",
                index_data={
                    "documents": [
                        {
                            "relative_path": doc.relative_path,
                            "symbols": [s.display_name for s in doc.symbols],
                            "references": []
                        }
                    ]
                },
                metadata=SCIPIndexMetadata(
                    commit_hash="abc123",
                    indexed_at=datetime.now(),
                    language="python",
                    file_count=1,
                    symbol_count=len(doc.symbols),
                    reference_count=len(doc.occurrences),
                    index_size_bytes=0,
                    indexer_version="1.0.0"
                )
            )
            
            assert success
            
            # Verify retrieval
            loaded = await store.get_index("test", "abc123")
            assert loaded is not None
        
        except ImportError as e:
            pytest.skip(f"Required module not available: {e}")
    
    @pytest.mark.asyncio  
    async def test_multi_language_project(self, temp_repo):
        """Test project with multiple languages."""
        try:
            from services.scip import SCIPExtractorFactory
            
            # Create mixed-language project
            (temp_repo / "backend" / "main.py").parent.mkdir(exist_ok=True)
            (temp_repo / "backend" / "main.py").write_text("def main(): pass")
            
            (temp_repo / "frontend" / "app.ts").parent.mkdir(exist_ok=True)
            (temp_repo / "frontend" / "app.ts").write_text("export function main() {}")
            
            (temp_repo / "services" / "Api.cs").parent.mkdir(exist_ok=True)
            (temp_repo / "services" / "Api.cs").write_text("class Api {}")
            
            # Get extractors for each file
            py_ext = SCIPExtractorFactory.get_extractor_for_file(
                "backend/main.py", str(temp_repo)
            )
            ts_ext = SCIPExtractorFactory.get_extractor_for_file(
                "frontend/app.ts", str(temp_repo)
            )
            cs_ext = SCIPExtractorFactory.get_extractor_for_file(
                "services/Api.cs", str(temp_repo)
            )
            
            # All should return extractors (may or may not be available)
            # No exceptions should be raised
        
        except ImportError as e:
            pytest.skip(f"Required module not available: {e}")