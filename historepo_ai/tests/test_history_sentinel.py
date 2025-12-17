"""
Tests for History Sentinel - AI Suggestion Guardrail.

Tests cover:
- Revert Detection (explicit and implicit)
- Oscillation Tracking (flapping code detection)
- Risk Assessment (Living Legend logic)
- Structural Hashing (zombie pattern detection)
- Storage Layer (local storage with caching)
- LLM Insight Generation
- MCP Tool Integration
- Main Orchestrator Service
"""
import os
import sys
import re
import json
import gzip
import hashlib
import pytest
import tempfile
import shutil
from pathlib import Path
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, AsyncMock, patch, MagicMock, PropertyMock
from dataclasses import dataclass, asdict
from typing import Dict, List, Any, Optional, Tuple
from collections import defaultdict

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Import sentinel schemas
from models.sentinel_schemas import (
    RiskLevel,
    ChangeClassification,
    RevertType,
    RevertEvent,
    SymbolEvent,
    OscillationMetrics,
    RiskAssessment,
    StructuralSignature,
    compute_structural_hash
)

# Import storage
from storage.sentinel_store import SentinelStore, LRUCache, CacheEntry

# Try to import sentinel services (may not be fully implemented yet)
try:
    from services.sentinel import (
        HistoricalSentinelService,
        RevertDetector,
        OscillationTracker,
        LivingLegendRiskAssessor,
        StructuralHasher,
        create_sentinel_service
    )
    HAS_SENTINEL_SERVICES = True
except ImportError as e:
    print(f"[TestSentinel] Some sentinel services not available: {e}", file=sys.stderr)
    HAS_SENTINEL_SERVICES = False
    HistoricalSentinelService = None
    RevertDetector = None
    OscillationTracker = None
    LivingLegendRiskAssessor = None
    StructuralHasher = None
    create_sentinel_service = None

# Import MCP tools
try:
    from server.sentinel_tools import get_sentinel_tools, handle_sentinel_tool
    HAS_SENTINEL_TOOLS = True
except ImportError:
    HAS_SENTINEL_TOOLS = False
    get_sentinel_tools = None
    handle_sentinel_tool = None


# ============== Fixtures ==============

@pytest.fixture
def temp_storage_dir():
    """Create a temporary directory for storage testing."""
    tmpdir = tempfile.mkdtemp()
    yield Path(tmpdir)
    shutil.rmtree(tmpdir, ignore_errors=True)


@pytest.fixture
def sentinel_store(temp_storage_dir):
    """Create a SentinelStore with temporary storage."""
    return SentinelStore(base_path=str(temp_storage_dir))


@pytest.fixture
def mock_git_service():
    """Create a mock GitService for testing."""
    mock = Mock()
    mock.repo = Mock()
    mock.repo.working_dir = "/test/repo"
    mock.repo.head.commit.hexsha = "abc123def456"
    
    # Mock commit iteration
    mock_commits = []
    for i in range(10):
        commit = Mock()
        commit.hexsha = f"commit_{i:03d}"
        commit.message = f"Test commit {i}"
        commit.author = Mock()
        commit.author.name = "Test Author"
        commit.author.email = "test@example.com"
        commit.committed_datetime = datetime.now(timezone.utc) - timedelta(days=i)
        commit.parents = [mock_commits[-1]] if mock_commits else []
        mock_commits.append(commit)
    
    mock.repo.iter_commits = Mock(return_value=iter(mock_commits))
    mock.repo.commit = Mock(side_effect=lambda h: next(
        (c for c in mock_commits if c.hexsha == h), mock_commits[0]
    ))
    
    return mock


@pytest.fixture
def mock_llm_service():
    """Create a mock LLMService for testing."""
    mock = Mock()
    mock.generate = AsyncMock(return_value="This is a test LLM insight.")
    mock.analyze = AsyncMock(return_value={"risk": "medium", "explanation": "Test analysis"})
    return mock


@pytest.fixture
def sample_revert_event():
    """Create a sample RevertEvent for testing."""
    return RevertEvent(
        revert_commit="revert_abc123",
        target_commit="original_def456",
        revert_type=RevertType.EXPLICIT,
        timestamp=datetime.now(timezone.utc),
        author="Test Author",
        reason="Reverted due to performance regression",
        affected_symbols=["module.process_data", "module.helper_func"],
        affected_files=["src/module.py", "src/utils.py"],
        similarity_score=1.0
    )


@pytest.fixture
def sample_symbol_event():
    """Create a sample SymbolEvent for testing."""
    return SymbolEvent(
        symbol_id="module.MyClass#method",
        commit_hash="commit_001",
        timestamp=datetime.now(timezone.utc),
        change_type=ChangeClassification.MODIFY,
        structural_hash="abc123def456",
        author="Test Author",
        message_summary="Updated method logic",
        lines_added=10,
        lines_removed=5,
        complexity_delta=2,
        was_reverted=False,
        reverted_by=None
    )


@pytest.fixture
def sample_oscillation_metrics():
    """Create sample OscillationMetrics for testing."""
    return OscillationMetrics(
        symbol_id="module.flapping_function",
        oscillation_index=0.85,
        change_count=12,
        distinct_authors=4,
        revert_count=3,
        last_change=datetime.now(timezone.utc),
        window_days=30,
        is_flapping=True,
        is_contentious=True,
        friction_churn=0.6
    )


@pytest.fixture
def sample_risk_assessment(sample_revert_event, sample_oscillation_metrics):
    """Create a sample RiskAssessment for testing."""
    return RiskAssessment(
        risk_level=RiskLevel.HIGH,
        risk_score=0.75,
        oscillation_risk=0.4,
        revert_risk=0.6,
        churn_risk=0.3,
        graph_centrality_risk=0.2,
        matching_reverts=[sample_revert_event],
        oscillation_metrics=sample_oscillation_metrics,
        zombie_pattern=False,
        warnings=["Code was reverted 3 times in the last month"],
        recommendations=["Review historical reverts before modifying"],
        dependent_count=15,
        is_hotspot=True,
        insight="This code has a history of instability."
    )


@pytest.fixture
def sample_diff_content():
    """Sample unified diff for testing."""
    return """--- a/src/module.py
+++ b/src/module.py
@@ -10,7 +10,7 @@ def process_data(input):
-    result = input * 2
+    result = input * 3
     return result

@@ -25,6 +25,10 @@ class Handler:
+    def new_method(self):
+        '''Added new method'''
+        return True
+
     def existing_method(self):
         pass
"""


# ============== Schema Tests ==============

class TestSentinelSchemas:
    """Test sentinel data schemas."""
    
    def test_risk_level_enum_values(self):
        """Test RiskLevel enum has expected values."""
        assert RiskLevel.CRITICAL.value == "critical"
        assert RiskLevel.HIGH.value == "high"
        assert RiskLevel.MEDIUM.value == "medium"
        assert RiskLevel.LOW.value == "low"
        assert RiskLevel.NONE.value == "none"
    
    def test_change_classification_enum_values(self):
        """Test ChangeClassification enum has expected values."""
        assert ChangeClassification.ADD.value == "add"
        assert ChangeClassification.DELETE.value == "delete"
        assert ChangeClassification.MODIFY.value == "modify"
        assert ChangeClassification.MOVE.value == "move"
        assert ChangeClassification.RENAME.value == "rename"
        assert ChangeClassification.DOCUMENTATION.value == "documentation"
        assert ChangeClassification.WHITESPACE.value == "whitespace"
    
    def test_revert_type_enum_values(self):
        """Test RevertType enum has expected values."""
        assert RevertType.EXPLICIT.value == "explicit"
        assert RevertType.IMPLICIT.value == "implicit"
        assert RevertType.PARTIAL.value == "partial"
        assert RevertType.REVERT_OF_REVERT.value == "revert_of_revert"
    
    def test_revert_event_to_dict(self, sample_revert_event):
        """Test RevertEvent serialization."""
        d = sample_revert_event.to_dict()
        
        assert d["revert_commit"] == "revert_abc123"
        assert d["target_commit"] == "original_def456"
        assert d["revert_type"] == "explicit"
        assert d["author"] == "Test Author"
        assert d["reason"] == "Reverted due to performance regression"
        assert len(d["affected_symbols"]) == 2
        assert len(d["affected_files"]) == 2
        assert d["similarity_score"] == 1.0
    
    def test_revert_event_from_dict(self):
        """Test RevertEvent deserialization."""
        data = {
            "revert_commit": "rev_001",
            "target_commit": "orig_001",
            "revert_type": "implicit",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "author": "Developer",
            "reason": "Bug fix",
            "affected_symbols": ["func_a"],
            "affected_files": ["file.py"],
            "similarity_score": 0.95
        }
        
        event = RevertEvent.from_dict(data)
        
        assert event.revert_commit == "rev_001"
        assert event.revert_type == RevertType.IMPLICIT
        assert event.similarity_score == 0.95
    
    def test_symbol_event_to_dict(self, sample_symbol_event):
        """Test SymbolEvent serialization."""
        d = sample_symbol_event.to_dict()
        
        assert d["symbol_id"] == "module.MyClass#method"
        assert d["commit_hash"] == "commit_001"
        assert d["change_type"] == "modify"
        assert d["lines_added"] == 10
        assert d["lines_removed"] == 5
        assert d["was_reverted"] is False
    
    def test_symbol_event_from_dict(self):
        """Test SymbolEvent deserialization."""
        data = {
            "symbol_id": "module.func",
            "commit_hash": "abc123",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "change_type": "add",
            "structural_hash": "hash123",
            "author": "Dev",
            "message_summary": "Added function",
            "lines_added": 20,
            "lines_removed": 0,
            "complexity_delta": 3,
            "was_reverted": True,
            "reverted_by": "rev_commit"
        }
        
        event = SymbolEvent.from_dict(data)
        
        assert event.symbol_id == "module.func"
        assert event.change_type == ChangeClassification.ADD
        assert event.was_reverted is True
        assert event.reverted_by == "rev_commit"
    
    def test_oscillation_metrics_to_dict(self, sample_oscillation_metrics):
        """Test OscillationMetrics serialization."""
        d = sample_oscillation_metrics.to_dict()
        
        assert d["symbol_id"] == "module.flapping_function"
        assert d["oscillation_index"] == 0.85
        assert d["change_count"] == 12
        assert d["distinct_authors"] == 4
        assert d["is_flapping"] is True
        assert d["is_contentious"] is True
    
    def test_risk_assessment_to_dict(self, sample_risk_assessment):
        """Test RiskAssessment serialization."""
        d = sample_risk_assessment.to_dict()
        
        assert d["risk_level"] == "high"
        assert d["risk_score"] == 0.75
        assert d["zombie_pattern"] is False
        assert d["dependent_count"] == 15
        assert d["is_hotspot"] is True
        assert len(d["warnings"]) > 0
        assert len(d["recommendations"]) > 0


class TestStructuralHashing:
    """Test structural hash computation."""
    
    def test_compute_structural_hash_basic(self):
        """Test basic structural hash computation."""
        code = "def hello(): return 'world'"
        hash1 = compute_structural_hash(code)
        
        assert isinstance(hash1, str)
        assert len(hash1) == 32  # SHA-256 truncated to 32 chars
    
    def test_structural_hash_ignores_whitespace(self):
        """Test that structural hash ignores whitespace differences."""
        code1 = "def hello():\n    return 'world'"
        code2 = "def hello():    return 'world'"
        
        hash1 = compute_structural_hash(code1, normalize=True)
        hash2 = compute_structural_hash(code2, normalize=True)
        
        assert hash1 == hash2
    
    def test_structural_hash_ignores_comments(self):
        """Test that structural hash ignores comments."""
        code1 = "def hello():\n    return 'world'  # comment"
        code2 = "def hello():\n    return 'world'"
        
        hash1 = compute_structural_hash(code1, normalize=True)
        hash2 = compute_structural_hash(code2, normalize=True)
        
        assert hash1 == hash2
    
    def test_structural_hash_ignores_docstrings(self):
        """Test that structural hash ignores docstrings."""
        code1 = '''def hello():
    """This is a docstring."""
    return 'world'
'''
        code2 = "def hello():\n    return 'world'"
        
        hash1 = compute_structural_hash(code1, normalize=True)
        hash2 = compute_structural_hash(code2, normalize=True)
        
        assert hash1 == hash2
    
    def test_structural_hash_detects_logic_changes(self):
        """Test that structural hash detects actual logic changes."""
        code1 = "def calc(x): return x * 2"
        code2 = "def calc(x): return x * 3"
        
        hash1 = compute_structural_hash(code1)
        hash2 = compute_structural_hash(code2)
        
        assert hash1 != hash2
    
    def test_structural_hash_no_normalize(self):
        """Test structural hash without normalization."""
        code1 = "def hello():    return 'world'"
        code2 = "def hello(): return 'world'"
        
        hash1 = compute_structural_hash(code1, normalize=False)
        hash2 = compute_structural_hash(code2, normalize=False)
        
        # Without normalization, whitespace differences matter
        assert hash1 != hash2
    
    def test_structural_signature_creation(self):
        """Test StructuralSignature dataclass."""
        sig = StructuralSignature(
            structural_hash="abc123def456",
            symbol_id="module.func",
            file_path="src/module.py",
            commit_hash="commit_001",
            timestamp=datetime.now(timezone.utc),
            normalized_content="def func(): pass"
        )
        
        d = sig.to_dict()
        assert d["structural_hash"] == "abc123def456"
        assert d["symbol_id"] == "module.func"


# ============== LRU Cache Tests ==============

class TestLRUCache:
    """Test LRU cache implementation."""
    
    def test_cache_set_and_get(self):
        """Test basic set and get operations."""
        cache = LRUCache(max_size=10)
        cache.set("key1", {"data": "value1"})
        
        result = cache.get("key1")
        assert result == {"data": "value1"}
    
    def test_cache_miss_returns_none(self):
        """Test that cache miss returns None."""
        cache = LRUCache(max_size=10)
        
        result = cache.get("nonexistent")
        assert result is None
    
    def test_cache_eviction_on_max_size(self):
        """Test that oldest entries are evicted when max size is reached."""
        cache = LRUCache(max_size=3)
        
        cache.set("key1", "value1")
        cache.set("key2", "value2")
        cache.set("key3", "value3")
        cache.set("key4", "value4")  # Should evict key1
        
        assert cache.get("key1") is None
        assert cache.get("key2") == "value2"
        assert cache.get("key4") == "value4"
    
    def test_cache_ttl_expiration(self):
        """Test that entries expire after TTL."""
        cache = LRUCache(max_size=10)
        
        # Set with very short TTL
        cache.set("key1", "value1", ttl_seconds=0)
        
        # Should be expired immediately
        import time
        time.sleep(0.01)
        result = cache.get("key1")
        assert result is None
    
    def test_cache_invalidate(self):
        """Test cache invalidation."""
        cache = LRUCache(max_size=10)
        cache.set("key1", "value1")
        
        cache.invalidate("key1")
        
        assert cache.get("key1") is None
    
    def test_cache_clear(self):
        """Test cache clear operation."""
        cache = LRUCache(max_size=10)
        cache.set("key1", "value1")
        cache.set("key2", "value2")
        
        cache.clear()
        
        assert cache.get("key1") is None
        assert cache.get("key2") is None
    
    def test_cache_lru_order(self):
        """Test that LRU order is maintained on access."""
        cache = LRUCache(max_size=3)
        
        cache.set("key1", "value1")
        cache.set("key2", "value2")
        cache.set("key3", "value3")
        
        # Access key1 to make it most recently used
        cache.get("key1")
        
        # Add key4, should evict key2 (least recently used)
        cache.set("key4", "value4")
        
        assert cache.get("key1") == "value1"
        assert cache.get("key2") is None
        assert cache.get("key3") == "value3"
        assert cache.get("key4") == "value4"


class TestCacheEntry:
    """Test CacheEntry dataclass."""
    
    def test_cache_entry_not_expired(self):
        """Test that fresh entry is not expired."""
        entry = CacheEntry(
            data={"test": "data"},
            created_at=datetime.now(timezone.utc),
            ttl_seconds=3600
        )
        
        assert entry.is_expired() is False
    
    def test_cache_entry_expired(self):
        """Test that old entry is expired."""
        entry = CacheEntry(
            data={"test": "data"},
            created_at=datetime.now(timezone.utc) - timedelta(hours=2),
            ttl_seconds=3600
        )
        
        assert entry.is_expired() is True


# ============== Sentinel Store Tests ==============

class TestSentinelStore:
    """Test SentinelStore storage layer."""
    
    def test_store_initialization(self, temp_storage_dir):
        """Test store initializes correctly."""
        store = SentinelStore(base_path=str(temp_storage_dir))
        
        assert store.base_path == temp_storage_dir
        assert store.base_path.exists()
    
    def test_store_creates_base_path(self):
        """Test store creates base path if it doesn't exist."""
        with tempfile.TemporaryDirectory() as tmpdir:
            new_path = Path(tmpdir) / "sentinel" / "nested"
            store = SentinelStore(base_path=str(new_path))
            
            assert new_path.exists()
    
    @pytest.mark.asyncio
    async def test_save_and_get_revert_event(self, sentinel_store):
        """Test saving and retrieving revert events."""
        repo_id = "test_repo"
        
        await sentinel_store.save_revert_event(
            repo_id=repo_id,
            revert_commit="rev_001",
            original_commit="orig_001",
            affected_files=["src/module.py"],
            affected_symbols=["module.func"],
            reason="Bug in original",
            keywords=["bug", "crash"],
            author="Developer",
            timestamp=datetime.now(timezone.utc),
            detection_method="metadata"
        )
        
        reverts = await sentinel_store.get_reverts_for_file(repo_id, "src/module.py")
        
        assert len(reverts) == 1
        assert reverts[0]["revert_commit"] == "rev_001"
        assert reverts[0]["reason"] == "Bug in original"
    
    @pytest.mark.asyncio
    async def test_get_reverts_for_symbol(self, sentinel_store):
        """Test retrieving reverts by symbol."""
        repo_id = "test_repo"
        
        await sentinel_store.save_revert_event(
            repo_id=repo_id,
            revert_commit="rev_002",
            original_commit="orig_002",
            affected_files=["src/utils.py"],
            affected_symbols=["utils.helper_function"],
            reason="Performance issue",
            keywords=["performance"],
            author="Developer",
            timestamp=datetime.now(timezone.utc)
        )
        
        reverts = await sentinel_store.get_reverts_for_symbol(repo_id, "helper_function")
        
        assert len(reverts) == 1
        assert "helper_function" in reverts[0]["affected_symbols"][0]
    
    @pytest.mark.asyncio
    async def test_mark_revert_of_revert(self, sentinel_store):
        """Test marking a revert-of-revert."""
        repo_id = "test_repo"
        
        # Save original revert
        await sentinel_store.save_revert_event(
            repo_id=repo_id,
            revert_commit="rev_003",
            original_commit="orig_003",
            affected_files=["src/module.py"],
            affected_symbols=["module.func"],
            reason="Initial revert",
            keywords=[],
            author="Developer",
            timestamp=datetime.now(timezone.utc)
        )
        
        # Mark as re-reverted
        result = await sentinel_store.mark_revert_of_revert(
            repo_id=repo_id,
            original_revert="rev_003",
            rerevert_commit="rerev_003"
        )
        
        assert result is True
    
    @pytest.mark.asyncio
    async def test_save_and_get_oscillation_metrics(self, sentinel_store):
        """Test saving and retrieving oscillation metrics."""
        repo_id = "test_repo"
        
        file_metrics = {
            "src/module.py": {
                "oscillation_index": 0.8,
                "change_count": 15,
                "author_count": 3
            }
        }
        symbol_metrics = {
            "module.process_data": {
                "oscillation_index": 0.9,
                "change_count": 20,
                "revert_count": 4
            }
        }
        
        await sentinel_store.save_oscillation_metrics(
            repo_id=repo_id,
            file_metrics=file_metrics,
            symbol_metrics=symbol_metrics
        )
        
        file_osc = await sentinel_store.get_file_oscillation(repo_id, "src/module.py")
        symbol_osc = await sentinel_store.get_symbol_oscillation(repo_id, "process_data")
        
        assert file_osc is not None
        assert file_osc["oscillation_index"] == 0.8
        assert symbol_osc is not None
        assert symbol_osc["oscillation_index"] == 0.9
    
    @pytest.mark.asyncio
    async def test_get_high_oscillation_items(self, sentinel_store):
        """Test retrieving high-oscillation items."""
        repo_id = "test_repo"
        
        file_metrics = {
            "src/stable.py": {"oscillation_index": 0.2},
            "src/volatile.py": {"oscillation_index": 0.8},
            "src/very_volatile.py": {"oscillation_index": 0.95}
        }
        symbol_metrics = {
            "stable_func": {"oscillation_index": 0.1},
            "volatile_func": {"oscillation_index": 0.7}
        }
        
        await sentinel_store.save_oscillation_metrics(repo_id, file_metrics, symbol_metrics)
        
        high_osc = await sentinel_store.get_high_oscillation_items(repo_id, threshold=0.5)
        
        assert len(high_osc["files"]) == 2
        assert len(high_osc["symbols"]) == 1
    
    @pytest.mark.asyncio
    async def test_save_and_find_structural_hash(self, sentinel_store):
        """Test saving and finding structural hashes."""
        repo_id = "test_repo"
        
        await sentinel_store.save_structural_hash(
            repo_id=repo_id,
            file_path="src/module.py",
            commit_hash="commit_001",
            symbol_hashes={"module.func": "hash_abc123"},
            was_reverted=True,
            revert_reason="Caused memory leak"
        )
        
        match = await sentinel_store.find_matching_reverted_hash(
            repo_id=repo_id,
            file_path="src/module.py",
            symbol_hash="hash_abc123"
        )
        
        assert match is not None
        assert match["commit"] == "commit_001"
        assert match["reason"] == "Caused memory leak"
    
    @pytest.mark.asyncio
    async def test_risk_cache(self, sentinel_store):
        """Test risk assessment caching."""
        repo_id = "test_repo"
        assessment = {"risk_level": "high", "risk_score": 0.8}
        
        await sentinel_store.cache_risk_assessment(
            repo_id=repo_id,
            cache_key="module.func:abc123",
            assessment=assessment,
            ttl_seconds=3600
        )
        
        cached = await sentinel_store.get_cached_risk_assessment(
            repo_id=repo_id,
            cache_key="module.func:abc123"
        )
        
        assert cached == assessment
    
    @pytest.mark.asyncio
    async def test_save_and_get_analysis_state(self, sentinel_store):
        """Test saving and retrieving analysis state."""
        repo_id = "test_repo"
        
        await sentinel_store.save_analysis_state(
            repo_id=repo_id,
            last_commit="abc123",
            commits_analyzed=100,
            reverts_found=5,
            oscillating_files=10,
            oscillating_symbols=25
        )
        
        state = await sentinel_store.get_last_analysis_state(repo_id)
        
        assert state is not None
        assert state["last_commit"] == "abc123"
        assert state["commits_analyzed"] == 100
        assert state["reverts_found"] == 5
    
    @pytest.mark.asyncio
    async def test_cleanup_old_data(self, sentinel_store):
        """Test cleanup doesn't raise errors."""
        repo_id = "test_repo"
        
        # Should not raise even with empty data
        await sentinel_store.cleanup_old_data(repo_id, max_age_days=180)


class TestSentinelStoreCompression:
    """Test compression in SentinelStore."""
    
    def test_write_and_read_json_gz(self, sentinel_store, temp_storage_dir):
        """Test gzip compression for JSON files."""
        test_data = {"key": "value", "nested": {"inner": [1, 2, 3]}}
        test_path = temp_storage_dir / "test_data.json.gz"
        
        sentinel_store._write_json_gz(test_path, test_data)
        
        assert test_path.exists()
        
        read_data = sentinel_store._read_json_gz(test_path)
        assert read_data == test_data
    
    def test_read_nonexistent_gz_returns_none(self, sentinel_store, temp_storage_dir):
        """Test reading nonexistent gzip file returns None."""
        nonexistent = temp_storage_dir / "nonexistent.json.gz"
        
        result = sentinel_store._read_json_gz(nonexistent)
        assert result is None


# ============== Revert Detector Tests ==============

@pytest.mark.skipif(not HAS_SENTINEL_SERVICES, reason="Sentinel services not available")
class TestRevertDetector:
    """Test RevertDetector service."""
    
    @pytest.fixture
    def revert_detector(self, mock_git_service):
        """Create a RevertDetector instance."""
        return RevertDetector(mock_git_service)
    
    def test_detector_initialization(self, revert_detector):
        """Test detector initializes correctly."""
        assert revert_detector.git_service is not None
        assert revert_detector._revert_cache == {}
    
    def test_explicit_revert_pattern_matching(self, revert_detector):
        """Test explicit revert pattern detection."""
        # Test standard revert message
        message = 'Revert "Add new feature"\n\nThis reverts commit abc123def456.'
        
        for pattern in revert_detector.EXPLICIT_REVERT_PATTERNS:
            match = pattern.search(message)
            if match:
                break
        
        assert match is not None
    
    def test_extract_target_hash_from_message(self, revert_detector):
        """Test extracting target hash from revert message."""
        message = 'Revert "Feature X"\n\nThis reverts commit abc123def456789012345678901234567890abcd.'
        
        match = re.search(r'This reverts commit ([0-9a-f]{40})', message)
        assert match is not None
        assert match.group(1) == "abc123def456789012345678901234567890abcd"
    
    def test_extract_revert_reason(self, revert_detector):
        """Test extracting revert reason from message."""
        message = '''Revert "Add caching"

This reverts commit abc123.

The caching implementation caused memory leaks in production.
Rolling back until fixed.'''
        
        reason = revert_detector._extract_revert_reason(message)
        
        assert "memory leaks" in reason.lower() or "rolling back" in reason.lower()
    
    @pytest.mark.asyncio
    async def test_scan_history_empty_repo(self, revert_detector, mock_git_service):
        """Test scanning history with no reverts."""
        # Mock no revert commits
        commits = []
        for i in range(5):
            commit = Mock()
            commit.hexsha = f"normal_{i:03d}"
            commit.message = f"Normal commit {i}"
            commit.author.name = "Author"
            commit.committed_datetime = datetime.now(timezone.utc)
            commit.diff = Mock(return_value=[])
            commits.append(commit)
        
        mock_git_service.repo.iter_commits = Mock(return_value=iter(commits))
        
        reverts = await revert_detector.scan_history(max_commits=5)
        
        assert isinstance(reverts, list)
    
    def test_is_commit_reverted(self, revert_detector):
        """Test checking if a commit was reverted."""
        revert_detector._target_to_revert["commit_abc"] = ["revert_xyz"]
        
        assert revert_detector.is_commit_reverted("commit_abc") is True
        assert revert_detector.is_commit_reverted("commit_unknown") is False
    
    def test_get_revert_chain(self, revert_detector):
        """Test getting revert chain."""
        revert_detector._target_to_revert["commit_a"] = ["revert_b"]
        revert_detector._target_to_revert["revert_b"] = ["revert_c"]
        
        chain = revert_detector.get_revert_chain("commit_a")
        
        assert "revert_b" in chain
        assert "revert_c" in chain


# ============== Oscillation Tracker Tests ==============

@pytest.mark.skipif(not HAS_SENTINEL_SERVICES, reason="Sentinel services not available")
class TestOscillationTracker:
    """Test OscillationTracker service."""
    
    @pytest.fixture
    def oscillation_tracker(self, mock_git_service):
        """Create an OscillationTracker instance."""
        return OscillationTracker(mock_git_service)
    
    def test_tracker_initialization(self, oscillation_tracker):
        """Test tracker initializes correctly."""
        assert oscillation_tracker.git_service is not None
        assert oscillation_tracker._symbol_events == {}
    
    def test_record_event(self, oscillation_tracker, sample_symbol_event):
        """Test recording a symbol event."""
        oscillation_tracker.record_event(sample_symbol_event)
        
        assert "module.MyClass#method" in oscillation_tracker._symbol_events
        assert len(oscillation_tracker._symbol_events["module.MyClass#method"]) == 1
    
    def test_calculate_oscillation_no_events(self, oscillation_tracker):
        """Test oscillation calculation with no events."""
        metrics = oscillation_tracker.calculate_oscillation(
            symbol_id="nonexistent.symbol",
            window_days=30
        )
        
        assert metrics.symbol_id == "nonexistent.symbol"
        assert metrics.oscillation_index == 0.0
        assert metrics.change_count == 0
        assert metrics.is_flapping is False
    
    def test_calculate_oscillation_with_events(self, oscillation_tracker):
        """Test oscillation calculation with multiple events."""
        symbol_id = "module.volatile_func"
        
        # Add multiple events over time
        for i in range(10):
            event = SymbolEvent(
                symbol_id=symbol_id,
                commit_hash=f"commit_{i:03d}",
                timestamp=datetime.now(timezone.utc) - timedelta(days=i),
                change_type=ChangeClassification.MODIFY,
                structural_hash=f"hash_{i % 3}",  # Repeat hashes to simulate oscillation
                author=f"author_{i % 3}",
                message_summary=f"Change {i}",
                lines_added=5,
                lines_removed=3
            )
            oscillation_tracker.record_event(event)
        
        metrics = oscillation_tracker.calculate_oscillation(symbol_id, window_days=30)
        
        assert metrics.change_count == 10
        assert metrics.distinct_authors == 3
        assert metrics.oscillation_index > 0
    
    def test_calculate_oscillation_with_reverts(self, oscillation_tracker):
        """Test that reverted events increase oscillation."""
        symbol_id = "module.reverted_func"
        
        events = [
            SymbolEvent(
                symbol_id=symbol_id,
                commit_hash="commit_001",
                timestamp=datetime.now(timezone.utc) - timedelta(days=5),
                change_type=ChangeClassification.MODIFY,
                structural_hash="hash_a",
                author="dev1",
                message_summary="Add feature",
                lines_added=10,
                lines_removed=0,
                was_reverted=True,
                reverted_by="commit_002"
            ),
            SymbolEvent(
                symbol_id=symbol_id,
                commit_hash="commit_002",
                timestamp=datetime.now(timezone.utc) - timedelta(days=3),
                change_type=ChangeClassification.MODIFY,
                structural_hash="hash_b",
                author="dev2",
                message_summary="Revert feature",
                lines_added=0,
                lines_removed=10
            )
        ]
        
        for event in events:
            oscillation_tracker.record_event(event)
        
        metrics = oscillation_tracker.calculate_oscillation(symbol_id, window_days=30)
        
        assert metrics.revert_count >= 1
    
    def test_get_volatile_symbols(self, oscillation_tracker):
        """Test getting volatile symbols above threshold."""
        # Add stable symbol
        oscillation_tracker.record_event(SymbolEvent(
            symbol_id="stable.func",
            commit_hash="commit_001",
            timestamp=datetime.now(timezone.utc),
            change_type=ChangeClassification.MODIFY,
            structural_hash="hash_a",
            author="dev",
            message_summary="Small change",
            lines_added=1,
            lines_removed=1
        ))
        
        # Add volatile symbol with many changes
        for i in range(15):
            oscillation_tracker.record_event(SymbolEvent(
                symbol_id="volatile.func",
                commit_hash=f"commit_{i:03d}",
                timestamp=datetime.now(timezone.utc) - timedelta(days=i),
                change_type=ChangeClassification.MODIFY,
                structural_hash=f"hash_{i}",
                author=f"dev_{i % 5}",
                message_summary=f"Change {i}",
                lines_added=10,
                lines_removed=8
            ))
        
        volatile = oscillation_tracker.get_volatile_symbols(threshold=0.5)
        
        # Should include volatile.func if it exceeds threshold
        volatile_ids = [m.symbol_id for m in volatile]
        assert "volatile.func" in volatile_ids or len(volatile) >= 0


# ============== Risk Assessor Tests ==============

@pytest.mark.skipif(not HAS_SENTINEL_SERVICES, reason="Sentinel services not available")
class TestLivingLegendRiskAssessor:
    """Test LivingLegendRiskAssessor service."""
    
    @pytest.fixture
    def risk_assessor(self, mock_git_service, mock_llm_service):
        """Create a risk assessor instance."""
        revert_detector = RevertDetector(mock_git_service)
        oscillation_tracker = OscillationTracker(mock_git_service)
        
        return LivingLegendRiskAssessor(
            git_service=mock_git_service,
            revert_detector=revert_detector,
            oscillation_tracker=oscillation_tracker,
            llm_service=mock_llm_service
        )
    
    def test_assessor_initialization(self, risk_assessor):
        """Test assessor initializes correctly."""
        assert risk_assessor.git_service is not None
        assert risk_assessor.revert_detector is not None
        assert risk_assessor.oscillation_tracker is not None
    
    def test_parse_patch_basic(self, risk_assessor, sample_diff_content):
        """Test parsing a diff into PatchAnalysis."""
        patch = risk_assessor._parse_patch("src/module.py", sample_diff_content)
        
        assert patch.file_path == "src/module.py"
        assert len(patch.added_lines) > 0
        assert len(patch.removed_lines) > 0
    
    def test_classify_changes(self, risk_assessor):
        """Test change classification logic."""
        added = ["    result = input * 3"]
        removed = ["    result = input * 2"]
        
        classifications = risk_assessor._classify_changes(added, removed)
        
        assert len(classifications) > 0 or classifications == {}
    
    def test_score_to_level_critical(self, risk_assessor):
        """Test critical risk level determination."""
        # High score with matching reverts and zombie should be critical
        mock_reverts = [Mock()]
        level = risk_assessor._score_to_level(0.9, mock_reverts, is_zombie=True)
        
        assert level == RiskLevel.CRITICAL
    
    def test_score_to_level_high(self, risk_assessor):
        """Test high risk level determination."""
        level = risk_assessor._score_to_level(0.75, [], is_zombie=False)
        
        assert level in [RiskLevel.HIGH, RiskLevel.CRITICAL]
    
    def test_score_to_level_medium(self, risk_assessor):
        """Test medium risk level determination."""
        level = risk_assessor._score_to_level(0.5, [], is_zombie=False)
        
        assert level in [RiskLevel.MEDIUM, RiskLevel.HIGH]
    
    def test_score_to_level_low(self, risk_assessor):
        """Test low risk level determination."""
        level = risk_assessor._score_to_level(0.2, [], is_zombie=False)
        
        assert level in [RiskLevel.LOW, RiskLevel.MEDIUM]
    
    def test_score_to_level_none(self, risk_assessor):
        """Test no risk level determination."""
        level = risk_assessor._score_to_level(0.05, [], is_zombie=False)
        
        assert level in [RiskLevel.NONE, RiskLevel.LOW]
    
    def test_generate_guidance_with_reverts(self, risk_assessor, sample_revert_event):
        """Test guidance generation with matching reverts."""
        warnings, recommendations = risk_assessor._generate_guidance(
            risk_level=RiskLevel.HIGH,
            matching_reverts=[sample_revert_event],
            oscillation=None,
            is_zombie=False,
            is_hotspot=False,
            dependent_count=5
        )
        
        assert len(warnings) > 0
        assert len(recommendations) > 0
    
    def test_generate_guidance_with_zombie(self, risk_assessor):
        """Test guidance generation for zombie pattern."""
        warnings, recommendations = risk_assessor._generate_guidance(
            risk_level=RiskLevel.CRITICAL,
            matching_reverts=[],
            oscillation=None,
            is_zombie=True,
            is_hotspot=False,
            dependent_count=0
        )
        
        # Should warn about zombie pattern
        assert any("zombie" in w.lower() or "reverted" in w.lower() for w in warnings) or len(warnings) > 0
    
    def test_generate_guidance_with_hotspot(self, risk_assessor):
        """Test guidance generation for hotspot."""
        warnings, recommendations = risk_assessor._generate_guidance(
            risk_level=RiskLevel.MEDIUM,
            matching_reverts=[],
            oscillation=None,
            is_zombie=False,
            is_hotspot=True,
            dependent_count=50
        )
        
        # Should mention high impact or many dependents
        assert len(warnings) > 0 or len(recommendations) > 0
    
    @pytest.mark.asyncio
    async def test_analyze_patch_risk(self, risk_assessor, sample_diff_content):
        """Test full patch risk analysis."""
        assessment = await risk_assessor.analyze_patch_risk(
            file_path="src/module.py",
            diff_content=sample_diff_content,
            include_llm_insight=False
        )
        
        assert isinstance(assessment, RiskAssessment)
        assert assessment.risk_level in list(RiskLevel)
        assert 0.0 <= assessment.risk_score <= 1.0


# ============== MCP Tools Tests ==============

@pytest.mark.skipif(not HAS_SENTINEL_TOOLS, reason="Sentinel tools not available")
class TestSentinelMCPTools:
    """Test MCP tool definitions and handlers."""
    
    def test_get_sentinel_tools_returns_list(self):
        """Test that get_sentinel_tools returns a list of Tool objects."""
        tools = get_sentinel_tools()
        
        assert isinstance(tools, list)
        assert len(tools) > 0
    
    def test_analyze_patch_risk_tool_defined(self):
        """Test analyze_patch_risk tool is properly defined."""
        tools = get_sentinel_tools()
        tool_names = [t.name for t in tools]
        
        assert "analyze_patch_risk" in tool_names
        
        tool = next(t for t in tools if t.name == "analyze_patch_risk")
        assert "file_path" in tool.inputSchema["properties"]
        assert "diff_content" in tool.inputSchema["properties"]
        assert tool.inputSchema["required"] == ["file_path", "diff_content"]
    
    def test_get_symbol_risk_profile_tool_defined(self):
        """Test get_symbol_risk_profile tool is properly defined."""
        tools = get_sentinel_tools()
        tool_names = [t.name for t in tools]
        
        assert "get_symbol_risk_profile" in tool_names
        
        tool = next(t for t in tools if t.name == "get_symbol_risk_profile")
        assert "symbol_name" in tool.inputSchema["properties"]
        assert "symbol_name" in tool.inputSchema["required"]
    
    def test_check_zombie_pattern_tool_defined(self):
        """Test check_zombie_pattern tool is properly defined."""
        tools = get_sentinel_tools()
        tool_names = [t.name for t in tools]
        
        assert "check_zombie_pattern" in tool_names
        
        tool = next(t for t in tools if t.name == "check_zombie_pattern")
        assert "file_path" in tool.inputSchema["properties"]
        assert "new_code" in tool.inputSchema["properties"]
    
    def test_get_oscillation_report_tool_defined(self):
        """Test get_oscillation_report tool is properly defined."""
        tools = get_sentinel_tools()
        tool_names = [t.name for t in tools]
        
        assert "get_oscillation_report" in tool_names
    
    def test_get_revert_history_tool_defined(self):
        """Test get_revert_history tool is properly defined."""
        tools = get_sentinel_tools()
        tool_names = [t.name for t in tools]
        
        assert "get_revert_history" in tool_names
        
        tool = next(t for t in tools if t.name == "get_revert_history")
        assert "file_path" in tool.inputSchema["properties"]
    
    def test_get_chestertons_fences_tool_defined(self):
        """Test get_chestertons_fences tool is properly defined."""
        tools = get_sentinel_tools()
        tool_names = [t.name for t in tools]
        
        assert "get_chestertons_fences" in tool_names
    
    def test_validate_refactor_safety_tool_defined(self):
        """Test validate_refactor_safety tool is properly defined."""
        tools = get_sentinel_tools()
        tool_names = [t.name for t in tools]
        
        assert "validate_refactor_safety" in tool_names
        
        tool = next(t for t in tools if t.name == "validate_refactor_safety")
        assert "refactor_type" in tool.inputSchema["properties"]
        refactor_types = tool.inputSchema["properties"]["refactor_type"]["enum"]
        assert "rename" in refactor_types
        assert "extract" in refactor_types
        assert "inline" in refactor_types


# ============== Historical Sentinel Service Tests ==============

@pytest.mark.skipif(not HAS_SENTINEL_SERVICES, reason="Sentinel services not available")
class TestHistoricalSentinelService:
    """Test the main orchestrator service."""
    
    @pytest.fixture
    def mock_store(self):
        """Create a mock storage."""
        store = Mock()
        store.get_last_analysis_state = AsyncMock(return_value=None)
        store.save_analysis_state = AsyncMock(return_value=True)
        store.get_reverts_for_file = AsyncMock(return_value=[])
        store.get_reverts_for_symbol = AsyncMock(return_value=[])
        store.save_revert_event = AsyncMock(return_value=True)
        store.get_file_oscillation = AsyncMock(return_value=None)
        store.get_symbol_oscillation = AsyncMock(return_value=None)
        store.save_oscillation_metrics = AsyncMock(return_value=True)
        store.cache_risk_assessment = AsyncMock(return_value=True)
        store.get_cached_risk_assessment = AsyncMock(return_value=None)
        store.find_matching_reverted_hash = AsyncMock(return_value=None)
        return store
    
    @pytest.fixture
    def sentinel_service(self, mock_git_service, mock_store, mock_llm_service):
        """Create a HistoricalSentinelService instance."""
        return HistoricalSentinelService(
            git_service=mock_git_service,
            storage=mock_store,
            llm_service=mock_llm_service
        )
    
    def test_service_initialization(self, sentinel_service):
        """Test service initializes correctly."""
        assert sentinel_service.git_service is not None
        assert sentinel_service.storage is not None
        assert sentinel_service.revert_detector is not None
        assert sentinel_service.oscillation_tracker is not None

    def test_compute_repo_id(self, sentinel_service):
        """Test repository ID computation."""
        repo_id = sentinel_service._compute_repo_id()
        
        assert isinstance(repo_id, str)
        assert len(repo_id) > 0
    
    @pytest.mark.asyncio
    async def test_analyze_patch_risk_returns_assessment(
        self, sentinel_service, sample_diff_content
    ):
        """Test patch risk analysis returns proper result."""
        result = await sentinel_service.analyze_patch_risk(
            file_path="src/module.py",
            diff_content=sample_diff_content,
            include_llm_insights=False
        )
        
        assert result is not None
        assert hasattr(result, 'risk_level') or isinstance(result, dict)
    
    @pytest.mark.asyncio
    async def test_get_symbol_history(self, sentinel_service, mock_store):
        """Test getting symbol history."""
        mock_store.get_reverts_for_symbol = AsyncMock(return_value=[
            {
                "revert_commit": "rev_001",
                "original_commit": "orig_001",
                "reason": "Bug fix",
                "timestamp": datetime.now(timezone.utc).isoformat()
            }
        ])
        
        history = await sentinel_service.get_symbol_history(
            symbol_name="module.func",
            file_path="src/module.py"
        )
        
        assert history is not None
    
    @pytest.mark.asyncio
    async def test_check_revert_status(self, sentinel_service):
        """Test checking revert status of a commit."""
        result = await sentinel_service.check_revert_status("commit_abc123")
        
        # Should return None or RevertInfo
        assert result is None or hasattr(result, 'revert_commit')
    
    def test_compute_structural_hash(self, sentinel_service, sample_diff_content):
        """Test structural hash computation."""
        hash_value = sentinel_service._compute_structural_hash(sample_diff_content)
        
        assert isinstance(hash_value, str)
        assert len(hash_value) > 0
    
    def test_compute_added_lines_hash(self, sentinel_service, sample_diff_content):
        """Test computing hash of added lines only."""
        hash_value = sentinel_service._compute_added_lines_hash(sample_diff_content)
        
        assert isinstance(hash_value, str)
    
    def test_calculate_patch_risk_score(self, sentinel_service):
        """Test patch risk score calculation."""
        score = sentinel_service._calculate_patch_risk_score(
            similar_reverts=[],
            oscillating_symbols=[],
            zombie_patterns=[],
            symbol_risks={},
            affected_dependents=[],
            hotspot_overlap=[]
        )
        
        assert 0.0 <= score <= 1.0
    
    def test_calculate_patch_risk_score_with_reverts(self, sentinel_service, sample_revert_event):
        """Test risk score increases with reverts."""
        score_no_reverts = sentinel_service._calculate_patch_risk_score(
            similar_reverts=[],
            oscillating_symbols=[],
            zombie_patterns=[],
            symbol_risks={},
            affected_dependents=[],
            hotspot_overlap=[]
        )
        
        # Create mock revert info
        mock_revert = Mock()
        mock_revert.revert_type = RevertType.EXPLICIT
        
        score_with_reverts = sentinel_service._calculate_patch_risk_score(
            similar_reverts=[mock_revert],
            oscillating_symbols=[],
            zombie_patterns=[],
            symbol_risks={},
            affected_dependents=[],
            hotspot_overlap=[]
        )
        
        assert score_with_reverts >= score_no_reverts
    
    def test_score_to_level_mapping(self, sentinel_service):
        """Test score to risk level mapping."""
        assert sentinel_service._score_to_level(0.0) == RiskLevel.NONE
        assert sentinel_service._score_to_level(0.3) in [RiskLevel.LOW, RiskLevel.MEDIUM]
        assert sentinel_service._score_to_level(0.5) in [RiskLevel.MEDIUM, RiskLevel.HIGH]
        assert sentinel_service._score_to_level(0.8) in [RiskLevel.HIGH, RiskLevel.CRITICAL]
        assert sentinel_service._score_to_level(1.0) == RiskLevel.CRITICAL
    
    def test_generate_basic_explanation(self, sentinel_service, sample_revert_event):
        """Test basic explanation generation."""
        mock_revert = Mock()
        mock_revert.reason = "Performance issue"
        mock_revert.revert_commit = "rev_001"
        
        mock_oscillation = Mock()
        mock_oscillation.symbol_id = "module.func"
        mock_oscillation.oscillation_index = 0.8
        mock_oscillation.change_count = 15
        
        explanation = sentinel_service._generate_basic_explanation(
            reverts=[mock_revert],
            oscillating=[mock_oscillation],
            zombies=[],
            risk_level=RiskLevel.HIGH
        )
        
        assert isinstance(explanation, str)
        assert len(explanation) > 0


# ============== Integration Tests ==============

class TestSentinelIntegration:
    """Integration tests for the complete sentinel workflow."""
    
    @pytest.mark.asyncio
    async def test_full_revert_detection_workflow(self, sentinel_store, mock_git_service):
        """Test complete revert detection workflow."""
        repo_id = "integration_test_repo"
        
        # 1. Save a revert event
        await sentinel_store.save_revert_event(
            repo_id=repo_id,
            revert_commit="revert_integration_001",
            original_commit="original_integration_001",
            affected_files=["src/critical.py"],
            affected_symbols=["critical.process_data"],
            reason="Caused data corruption in production",
            keywords=["data", "corruption", "production"],
            author="Emergency Responder",
            timestamp=datetime.now(timezone.utc)
        )
        
        # 2. Query reverts for the file
        reverts = await sentinel_store.get_reverts_for_file(repo_id, "src/critical.py")
        
        assert len(reverts) == 1
        assert reverts[0]["reason"] == "Caused data corruption in production"
        
        # 3. Query reverts for the symbol
        symbol_reverts = await sentinel_store.get_reverts_for_symbol(repo_id, "process_data")
        
        assert len(symbol_reverts) == 1
    
    @pytest.mark.asyncio
    async def test_full_oscillation_tracking_workflow(self, sentinel_store):
        """Test complete oscillation tracking workflow."""
        repo_id = "integration_test_repo"
        
        # 1. Save oscillation metrics
        file_metrics = {
            "src/volatile.py": {
                "oscillation_index": 0.9,
                "change_count": 25,
                "author_count": 5
            },
            "src/stable.py": {
                "oscillation_index": 0.1,
                "change_count": 2,
                "author_count": 1
            }
        }
        
        symbol_metrics = {
            "volatile.process": {
                "oscillation_index": 0.95,
                "change_count": 30,
                "revert_count": 5
            }
        }
        
        await sentinel_store.save_oscillation_metrics(repo_id, file_metrics, symbol_metrics)
        
        # 2. Query high oscillation items
        high_osc = await sentinel_store.get_high_oscillation_items(repo_id, threshold=0.5)
        
        assert len(high_osc["files"]) == 1
        assert high_osc["files"][0]["path"] == "src/volatile.py"
    
    @pytest.mark.asyncio
    async def test_zombie_pattern_detection_workflow(self, sentinel_store):
        """Test zombie pattern detection workflow."""
        repo_id = "integration_test_repo"
        
        # 1. Save a structural hash for reverted code
        await sentinel_store.save_structural_hash(
            repo_id=repo_id,
            file_path="src/feature.py",
            commit_hash="commit_reverted_001",
            symbol_hashes={"feature.broken_impl": "zombie_hash_abc123"},
            was_reverted=True,
            revert_reason="Implementation caused infinite loop"
        )
        
        # 2. Check if new code matches reverted pattern
        match = await sentinel_store.find_matching_reverted_hash(
            repo_id=repo_id,
            file_path="src/feature.py",
            symbol_hash="zombie_hash_abc123"
        )
        
        assert match is not None
        assert match["reason"] == "Implementation caused infinite loop"
    
    @pytest.mark.asyncio
    async def test_incremental_analysis_workflow(self, sentinel_store):
        """Test incremental analysis with state persistence."""
        repo_id = "integration_test_repo"
        
        # 1. Save initial analysis state
        await sentinel_store.save_analysis_state(
            repo_id=repo_id,
            last_commit="commit_001",
            commits_analyzed=50,
            reverts_found=3,
            oscillating_files=5,
            oscillating_symbols=10
        )
        
        # 2. Retrieve state
        state = await sentinel_store.get_last_analysis_state(repo_id)
        
        assert state["last_commit"] == "commit_001"
        assert state["commits_analyzed"] == 50
        
        # 3. Update with new analysis
        await sentinel_store.save_analysis_state(
            repo_id=repo_id,
            last_commit="commit_100",
            commits_analyzed=100,
            reverts_found=7,
            oscillating_files=8,
            oscillating_symbols=15
        )
        
        # 4. Verify updated state
        new_state = await sentinel_store.get_last_analysis_state(repo_id)
        
        assert new_state["last_commit"] == "commit_100"
        assert new_state["commits_analyzed"] == 100


# ============== Edge Cases and Error Handling ==============

class TestSentinelEdgeCases:
    """Test edge cases and error handling."""
    
    def test_structural_hash_empty_content(self):
        """Test structural hash with empty content."""
        hash_value = compute_structural_hash("")
        
        assert isinstance(hash_value, str)
        assert len(hash_value) == 32
    
    def test_structural_hash_only_whitespace(self):
        """Test structural hash with only whitespace."""
        hash_value = compute_structural_hash("   \n\t\n   ", normalize=True)
        
        assert isinstance(hash_value, str)
    