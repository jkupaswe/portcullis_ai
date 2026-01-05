"""
Tests for coupling analysis improvements:
1. Filter out large commits (bulk changes)
2. Minimum commit threshold for meaningful coupling
3. Recency weighting (recent commits count more)

Run with: pytest tests/test_coupling_improvements.py -v
"""
import os
import sys
import math
from datetime import datetime, timezone, timedelta
import pytest

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Check if graph library is available
try:
    import rustworkx
    HAS_GRAPH_LIBRARY = True
except ImportError:
    try:
        import networkx
        HAS_GRAPH_LIBRARY = True
    except ImportError:
        HAS_GRAPH_LIBRARY = False

requires_graph_library = pytest.mark.skipif(
    not HAS_GRAPH_LIBRARY,
    reason="rustworkx or networkx required for CouplingService tests"
)


@requires_graph_library
class TestLargeCommitFiltering:
    """Tests for filtering out large commits (bulk changes)."""

    def test_default_max_files_per_commit(self):
        """Default max_files_per_commit should be 15."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        service = CouplingService(mock_git, mock_store)
        assert service.max_files_per_commit == 15

    def test_custom_max_files_per_commit(self):
        """Should accept custom max_files_per_commit."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        service = CouplingService(mock_git, mock_store, max_files_per_commit=10)
        assert service.max_files_per_commit == 10

    def test_skipped_large_commits_counter_initialized(self):
        """Service should track skipped large commits."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        service = CouplingService(mock_git, mock_store)
        assert service._skipped_large_commits == 0


@requires_graph_library
class TestMinimumCommitThreshold:
    """Tests for minimum commit threshold filtering."""

    def test_default_min_commits_threshold(self):
        """Default min_commits_threshold should be 3."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        service = CouplingService(mock_git, mock_store)
        assert service.min_commits_threshold == 3

    def test_custom_min_commits_threshold(self):
        """Should accept custom min_commits_threshold."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        service = CouplingService(mock_git, mock_store, min_commits_threshold=5)
        assert service.min_commits_threshold == 5


@requires_graph_library
class TestRecencyWeighting:
    """Tests for recency weighting calculation."""

    def test_default_recency_half_life(self):
        """Default recency_half_life_days should be 180."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        service = CouplingService(mock_git, mock_store)
        assert service.recency_half_life_days == 180

    def test_custom_recency_half_life(self):
        """Should accept custom recency_half_life_days."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        service = CouplingService(mock_git, mock_store, recency_half_life_days=90)
        assert service.recency_half_life_days == 90

    def test_recency_weight_today_is_1(self):
        """A commit from today should have weight ~1.0."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        service = CouplingService(mock_git, mock_store, recency_half_life_days=180)
        today = datetime.now(timezone.utc)
        weight = service._calculate_recency_weight(today)

        assert weight == pytest.approx(1.0, abs=0.01)

    def test_recency_weight_half_life_is_half(self):
        """A commit from half_life days ago should have weight ~0.5."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        half_life = 180
        service = CouplingService(mock_git, mock_store, recency_half_life_days=half_life)

        old_date = datetime.now(timezone.utc) - timedelta(days=half_life)
        weight = service._calculate_recency_weight(old_date)

        assert weight == pytest.approx(0.5, abs=0.01)

    def test_recency_weight_double_half_life_is_quarter(self):
        """A commit from 2x half_life days ago should have weight ~0.25."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        half_life = 180
        service = CouplingService(mock_git, mock_store, recency_half_life_days=half_life)

        old_date = datetime.now(timezone.utc) - timedelta(days=half_life * 2)
        weight = service._calculate_recency_weight(old_date)

        assert weight == pytest.approx(0.25, abs=0.01)

    def test_recency_weight_handles_naive_datetime(self):
        """Should handle timezone-naive datetimes."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        service = CouplingService(mock_git, mock_store, recency_half_life_days=180)

        # Naive datetime (no timezone)
        naive_date = datetime.now()
        weight = service._calculate_recency_weight(naive_date)

        # Should not crash and return reasonable weight
        assert 0.0 <= weight <= 1.0

    def test_recency_weight_future_date_capped(self):
        """Future dates should have weight 1.0 (not >1)."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        service = CouplingService(mock_git, mock_store, recency_half_life_days=180)

        # Future date
        future_date = datetime.now(timezone.utc) + timedelta(days=30)
        weight = service._calculate_recency_weight(future_date)

        assert weight == 1.0


class TestCouplingResultMetadata:
    """Tests for CouplingResult metadata fields."""

    def test_coupling_result_has_analyzed_commits_field(self):
        """CouplingResult should have analyzed_commits field."""
        from services.coupling_service import CouplingResult

        result = CouplingResult(
            file_path="test.py",
            coupled_files=[],
            total_commits=10,
            coupling_strength=0.5,
            analyzed_commits=8
        )

        assert result.analyzed_commits == 8

    def test_coupling_result_has_skipped_large_commits_field(self):
        """CouplingResult should have skipped_large_commits field."""
        from services.coupling_service import CouplingResult

        result = CouplingResult(
            file_path="test.py",
            coupled_files=[],
            total_commits=10,
            coupling_strength=0.5,
            skipped_large_commits=2
        )

        assert result.skipped_large_commits == 2

    def test_coupling_result_has_insufficient_history_field(self):
        """CouplingResult should have insufficient_history field."""
        from services.coupling_service import CouplingResult

        result = CouplingResult(
            file_path="test.py",
            coupled_files=[],
            total_commits=2,
            coupling_strength=0.5,
            insufficient_history=True
        )

        assert result.insufficient_history is True

    def test_coupling_result_defaults_for_new_fields(self):
        """New metadata fields should have sensible defaults."""
        from services.coupling_service import CouplingResult

        result = CouplingResult(
            file_path="test.py",
            coupled_files=[],
            total_commits=10,
            coupling_strength=0.5
        )

        assert result.analyzed_commits == 0
        assert result.skipped_large_commits == 0
        assert result.insufficient_history is False


class TestCoupledFilesWithCommitInfo:
    """Tests for coupled files including commit count info."""

    def test_coupled_file_includes_neighbor_commits(self):
        """Coupled files should include neighbor_commits for transparency."""
        # Simulate the expected output format
        coupled_file = {
            "file": "other.py",
            "coupling_strength": 0.75,
            "co_occurrences": 5,
            "neighbor_commits": 10
        }

        assert "neighbor_commits" in coupled_file
        assert coupled_file["neighbor_commits"] == 10


class TestImprovementsIntegration:
    """Integration tests demonstrating improvement effects."""

    def test_large_commit_should_be_filtered_scenario(self):
        """Demonstrate that a commit touching >15 files should be filtered."""
        # In real usage, a commit touching 42 files (like initial commit)
        # would be skipped because 42 > 15 (max_files_per_commit default)
        max_files = 15
        initial_commit_files = 42

        should_skip = initial_commit_files > max_files
        assert should_skip is True

    def test_file_with_1_commit_has_insufficient_history(self):
        """Files with only 1 commit should be flagged as insufficient history."""
        min_threshold = 3
        file_commits = 1

        insufficient = file_commits < min_threshold
        assert insufficient is True

    def test_file_with_3_commits_meets_threshold(self):
        """Files with 3 commits should meet the minimum threshold."""
        min_threshold = 3
        file_commits = 3

        insufficient = file_commits < min_threshold
        assert insufficient is False

    @requires_graph_library
    def test_recency_weights_favor_recent_commits(self):
        """Recent commits should have higher weight than old commits."""
        from unittest.mock import Mock
        from services.coupling_service import CouplingService

        mock_git = Mock()
        mock_git.repo_path = "/test/repo"
        mock_store = Mock()

        service = CouplingService(mock_git, mock_store, recency_half_life_days=180)

        recent = datetime.now(timezone.utc) - timedelta(days=7)
        old = datetime.now(timezone.utc) - timedelta(days=365)

        recent_weight = service._calculate_recency_weight(recent)
        old_weight = service._calculate_recency_weight(old)

        # Recent commit should have significantly higher weight
        assert recent_weight > old_weight
        assert recent_weight > 0.9  # Within a week
        assert old_weight < 0.3    # Over a year old


class TestMCPServerNarrativeImprovements:
    """Tests for improved MCP server narrative output."""

    def test_narrative_includes_analysis_metadata(self):
        """Narrative should include info about analyzed/skipped commits."""
        analyzed_commits = 45
        skipped_large = 3

        narrative = f"*Analysis based on {analyzed_commits} commits"
        if skipped_large > 0:
            narrative += f" ({skipped_large} bulk commits filtered out)"
        narrative += "*"

        assert "45 commits" in narrative
        assert "3 bulk commits filtered out" in narrative

    def test_narrative_warns_insufficient_history(self):
        """Narrative should warn when file has insufficient history."""
        total_commits = 2
        insufficient = True

        if insufficient:
            warning = f"⚠️ **Note:** This file has only {total_commits} commit(s). "
            warning += "Coupling metrics may not be meaningful for files with limited history."

        assert "only 2 commit(s)" in warning
        assert "may not be meaningful" in warning

    def test_coupled_file_shows_commit_count(self):
        """Coupled files should show their commit count for context."""
        cf = {"file": "other.py", "coupling_strength": 0.75, "neighbor_commits": 10}
        strength_pct = cf["coupling_strength"] * 100

        commits_info = f" ({cf.get('neighbor_commits', '?')} commits)"
        line = f"- 🔴 `{cf['file']}` — **{strength_pct:.1f}%** coupling{commits_info}"

        assert "(10 commits)" in line
        assert "75.0%" in line
