"""
Pytest configuration and shared fixtures for SCIP service tests.
"""
import os
import sys
import pytest
import tempfile
import shutil
from pathlib import Path
from unittest.mock import Mock, patch, AsyncMock
from datetime import datetime

# Add src to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))


# ============== Pytest Configuration ==============

def pytest_configure(config):
    """Configure pytest with custom markers."""
    config.addinivalue_line(
        "markers", "asyncio: mark test as an async test"
    )
    config.addinivalue_line(
        "markers", "slow: mark test as slow running"
    )
    config.addinivalue_line(
        "markers", "integration: mark test as integration test"
    )


# ============== Sample Fixture ==============

@pytest.fixture
def sample_fixture():
    """A sample fixture for testing imports."""
    return {"test": "data"}


# ============== Temporary Repository Fixtures ==============

@pytest.fixture
def temp_dir():
    """Create a temporary directory that is cleaned up after test."""
    tmpdir = tempfile.mkdtemp()
    yield Path(tmpdir)
    shutil.rmtree(tmpdir, ignore_errors=True)


@pytest.fixture
def temp_repo(temp_dir):
    """Create a temporary git repository for testing."""
    repo_path = temp_dir
    
    # Initialize git repo
    os.system(f"cd {repo_path} && git init -q")
    os.system(f"cd {repo_path} && git config user.email 'test@test.com'")
    os.system(f"cd {repo_path} && git config user.name 'Test User'")
    
    # Create initial commit
    readme = repo_path / "README.md"
    readme.write_text("# Test Repository\n")
    os.system(f"cd {repo_path} && git add . && git commit -q -m 'Initial commit'")
    
    yield repo_path


# ============== Mock Service Fixtures ==============

@pytest.fixture
def mock_git_service(temp_repo):
    """Create a mock GitService for testing."""
    mock = Mock()
    mock.repo = Mock()
    mock.repo.working_dir = str(temp_repo)
    mock.repo.head.commit.hexsha = "abc123def456789"
    mock.get_commit_history = Mock(return_value=[])
    mock.get_current_branch = Mock(return_value="main")
    return mock


@pytest.fixture
def mock_scip_store(temp_repo):
    """Create a mock SCIPStore for testing."""
    mock = Mock()
    mock.save_index = AsyncMock(return_value=True)
    mock.get_index = AsyncMock(return_value=None)
    mock.get_available_commits = AsyncMock(return_value=[])
    mock.find_symbol_usages_at_commit = AsyncMock(return_value=[])
    return mock


# ============== Sample Code Fixtures ==============

@pytest.fixture
def python_sample_code():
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
def typescript_sample_code():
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
def csharp_sample_code():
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
}
'''


@pytest.fixture
def cpp_sample_code():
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
def c_sample_code():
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


# ============== SCIP Schema Fixtures ==============

@pytest.fixture
def sample_position():
    """Create a sample Position for testing."""
    try:
        from models.scip_schemas import Position
        return Position(line=10, character=5)
    except ImportError:
        pytest.skip("SCIP schemas not available")


@pytest.fixture
def sample_range():
    """Create a sample Range for testing."""
    try:
        from models.scip_schemas import Position, Range
        return Range(
            start=Position(line=10, character=0),
            end=Position(line=10, character=20)
        )
    except ImportError:
        pytest.skip("SCIP schemas not available")


@pytest.fixture
def sample_occurrence(sample_range):
    """Create a sample Occurrence for testing."""
    try:
        from models.scip_schemas import Occurrence, SymbolRole
        return Occurrence(
            range=sample_range,
            symbol="test#MyClass#method().",
            symbol_roles=SymbolRole.DEFINITION
        )
    except ImportError:
        pytest.skip("SCIP schemas not available")


@pytest.fixture
def sample_document():
    """Create a sample Document for testing."""
    try:
        from models.scip_schemas import (
            Document, Occurrence, SymbolInformation,
            Range, Position, Language, SymbolRole
        )
        return Document(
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
            ],
            symbols=[
                SymbolInformation(
                    symbol="MyClass",
                    display_name="MyClass",
                    documentation=["A test class"]
                )
            ],
            text="class MyClass:\n    pass\n"
        )
    except ImportError:
        pytest.skip("SCIP schemas not available")


# ============== Index Metadata Fixture ==============

@pytest.fixture
def sample_index_metadata():
    """Create sample SCIPIndexMetadata for testing."""
    try:
        from storage.scip_store import SCIPIndexMetadata
        return SCIPIndexMetadata(
            commit_hash="abc123def456",
            indexed_at=datetime.now(),
            language="python",
            file_count=10,
            symbol_count=50,
            reference_count=100,
            index_size_bytes=1024,
            indexer_version="1.0.0"
        )
    except ImportError:
        pytest.skip("SCIP store not available")


# ============== Async Test Support ==============

@pytest.fixture
def event_loop():
    """Create an instance of the default event loop for the test session."""
    import asyncio
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# ============== Helper Functions ==============

def create_test_file(repo_path: Path, filename: str, content: str) -> Path:
    """Helper to create a test file in a repository."""
    file_path = repo_path / filename
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content)
    return file_path


def commit_file(repo_path: Path, filename: str, message: str = "Test commit"):
    """Helper to commit a file in a git repository."""
    os.system(f"cd {repo_path} && git add {filename} && git commit -q -m '{message}'")


# Make helpers available as fixtures
@pytest.fixture
def create_file(temp_repo):
    """Fixture that returns a function to create test files."""
    def _create_file(filename: str, content: str) -> Path:
        return create_test_file(temp_repo, filename, content)
    return _create_file


@pytest.fixture
def commit(temp_repo):
    """Fixture that returns a function to commit files."""
    def _commit(filename: str, message: str = "Test commit"):
        commit_file(temp_repo, filename, message)
    return _commit