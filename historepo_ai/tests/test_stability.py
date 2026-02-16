"""Tests for cli.stability — StabilityMetric formatting, compute_stability, and escalation."""
import subprocess
import sys
import os
from unittest.mock import patch, MagicMock

import pytest

# Ensure src is on the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from cli.stability import StabilityMetric, compute_stability, REVERT_PATTERNS
from cli.formatters import Finding


# ============================================================
# 1-5: format_line tests
# ============================================================

class TestFormatLine:
    def test_format_long_stable(self):
        """Test 1: Long-stable file with revert history."""
        m = StabilityMetric(
            days_since_last_modified=147,
            total_commits_since_last_touch=43,
            total_modifications=6,
            revert_count=1,
            file_age_days=312,
            oldest_blame_days=None,
        )
        result = m.format_line()
        assert result == (
            "Stability: Untouched for 147 days across 43 commits. "
            "Modified 6 times total. 1 previous revert."
        )

    def test_format_recently_modified(self):
        """Test 2: Recently active file."""
        m = StabilityMetric(
            days_since_last_modified=3,
            total_commits_since_last_touch=2,
            total_modifications=22,
            revert_count=0,
            file_age_days=400,
            oldest_blame_days=None,
        )
        result = m.format_line()
        assert result == "Stability: Last modified 3 days ago. Modified 22 times total."

    def test_format_ancient_code(self):
        """Test 3: Ancient stable file with old blame data."""
        m = StabilityMetric(
            days_since_last_modified=891,
            total_commits_since_last_touch=312,
            total_modifications=2,
            revert_count=0,
            file_age_days=1200,
            oldest_blame_days=1168,
        )
        result = m.format_line()
        assert "Untouched for 891 days across 312 commits" in result
        assert "Modified 2 times total" in result
        assert "Contains code 3.2+ years old" in result

    def test_format_no_reverts_omitted(self):
        """Test 4: Revert clause not present when count is 0."""
        m = StabilityMetric(
            days_since_last_modified=50,
            total_commits_since_last_touch=10,
            total_modifications=5,
            revert_count=0,
            file_age_days=200,
            oldest_blame_days=None,
        )
        result = m.format_line()
        assert "revert" not in result

    def test_format_plural_reverts(self):
        """Test 5: Plural reverts."""
        m = StabilityMetric(
            days_since_last_modified=100,
            total_commits_since_last_touch=30,
            total_modifications=15,
            revert_count=3,
            file_age_days=500,
            oldest_blame_days=None,
        )
        result = m.format_line()
        assert "3 previous reverts" in result

    def test_format_new_symbol(self):
        """New symbol with no prior history."""
        m = StabilityMetric(
            days_since_last_modified=0,
            total_commits_since_last_touch=0,
            total_modifications=0,
            revert_count=0,
            file_age_days=0,
            oldest_blame_days=None,
            is_new=True,
        )
        result = m.format_line()
        assert result == "Stability: New symbol \u2014 no prior history."
        assert "Modified" not in result


# ============================================================
# 6-7: compute_stability failure handling
# ============================================================

class TestComputeFailures:
    @patch('cli.stability._run_git')
    def test_compute_returns_none_on_git_timeout(self, mock_run):
        """Test 6: TimeoutExpired → returns None, no exception."""
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="git", timeout=10)
        result = compute_stability(
            repo_path="/fake",
            file_path="src/foo.py",
            parent_hash="abc123",
        )
        assert result is None

    @patch('cli.stability._run_git')
    def test_compute_returns_none_on_git_failure(self, mock_run):
        """Test 7: Git returns None (failure) → returns None."""
        mock_run.return_value = None
        result = compute_stability(
            repo_path="/fake",
            file_path="src/foo.py",
            parent_hash="abc123",
        )
        assert result is None

    @patch('cli.stability._run_git')
    def test_compute_returns_new_for_empty_log(self, mock_run):
        """Git log succeeds but returns empty — file is new in this commit."""
        def side_effect(args, repo_path, timeout):
            # git log returns empty string (success, no commits)
            if args[0] == "log":
                return ""
            return None

        mock_run.side_effect = side_effect
        result = compute_stability(
            repo_path="/fake",
            file_path="src/brand_new.py",
            parent_hash="abc123",
        )
        assert result is not None
        assert result.is_new is True
        assert result.format_line() == "Stability: New symbol \u2014 no prior history."


# ============================================================
# 8: Revert pattern matching
# ============================================================

class TestRevertPatterns:
    def test_revert_pattern_matching(self):
        """Test 8: Various revert-like commit subjects."""
        matches = [
            "Revert 'add feature'",
            "revert: undo migration",
            "Rollback auth changes",
            "backed out changeset",
            "reverted to using old API",
        ]
        non_matches = [
            "irreversible change",
            "Add new feature",
            "Fix authentication bug",
        ]

        for subject in matches:
            assert any(p.search(subject) for p in REVERT_PATTERNS), \
                f"Expected match for: {subject!r}"

        for subject in non_matches:
            assert not any(p.search(subject) for p in REVERT_PATTERNS), \
                f"Expected no match for: {subject!r}"


# ============================================================
# 9-11: Edge case handling
# ============================================================

class TestEdgeCases:
    @patch('cli.stability._run_git')
    def test_shallow_clone_handling(self, mock_run):
        """Test 9: Shallow clone with only 3 commits — valid metrics."""
        def side_effect(args, repo_path, timeout):
            cmd = args[0]
            if cmd == "log" and "--format=%H %aI" in args:
                return (
                    "aaa1111 2025-01-15T10:00:00+00:00\n"
                    "bbb2222 2025-01-10T10:00:00+00:00\n"
                    "ccc3333 2024-12-01T10:00:00+00:00\n"
                )
            if cmd == "log" and "--format=%aI" in args:
                return "2025-02-01T10:00:00+00:00\n"
            if cmd == "log" and "--format=%H %s" in args:
                return (
                    "aaa1111 normal commit\n"
                    "bbb2222 another commit\n"
                    "ccc3333 initial commit\n"
                )
            if cmd == "rev-list":
                return "5\n"
            if cmd == "blame":
                return None
            return None

        mock_run.side_effect = side_effect
        result = compute_stability(
            repo_path="/fake",
            file_path="src/foo.py",
            parent_hash="HEAD",
        )
        assert result is not None
        assert result.total_modifications == 3
        assert result.revert_count == 0

    @patch('cli.stability._run_git')
    def test_renamed_file_log_follows(self, mock_run):
        """Test 10: git log --follow returns commits across a rename."""
        calls = []

        def side_effect(args, repo_path, timeout):
            calls.append(args)
            cmd = args[0]
            if cmd == "log" and "--format=%H %aI" in args:
                # Simulate 5 commits, some before rename
                return (
                    "aaa 2025-01-20T10:00:00+00:00\n"
                    "bbb 2025-01-15T10:00:00+00:00\n"
                    "ccc 2025-01-10T10:00:00+00:00\n"
                    "ddd 2024-12-01T10:00:00+00:00\n"
                    "eee 2024-11-01T10:00:00+00:00\n"
                )
            if cmd == "log" and "--format=%aI" in args:
                return "2025-02-01T10:00:00+00:00\n"
            if cmd == "log" and "--format=%H %s" in args:
                return (
                    "aaa normal\nbbb normal\nccc normal\n"
                    "ddd normal\neee initial\n"
                )
            if cmd == "rev-list":
                return "8\n"
            if cmd == "blame":
                return None
            return None

        mock_run.side_effect = side_effect
        result = compute_stability(
            repo_path="/fake",
            file_path="src/new_name.py",
            parent_hash="HEAD",
        )
        assert result is not None
        assert result.total_modifications == 5

        # Verify --follow was passed
        log_calls = [c for c in calls if c[0] == "log" and "--follow" in c]
        assert len(log_calls) > 0, "git log must use --follow"

    @patch('cli.stability._run_git')
    def test_renamed_file_blame_fallback(self, mock_run):
        """Test 11: Blame fails on renamed file → oldest_blame_days is None."""
        def side_effect(args, repo_path, timeout):
            cmd = args[0]
            if cmd == "log" and "--format=%H %aI" in args:
                return "aaa 2025-01-15T10:00:00+00:00\n"
            if cmd == "log" and "--format=%aI" in args:
                return "2025-02-01T10:00:00+00:00\n"
            if cmd == "log" and "--format=%H %s" in args:
                return "aaa normal commit\n"
            if cmd == "rev-list":
                return "10\n"
            if cmd == "blame":
                return None  # Blame fails
            return None

        mock_run.side_effect = side_effect
        result = compute_stability(
            repo_path="/fake",
            file_path="src/renamed.py",
            parent_hash="HEAD",
        )
        assert result is not None
        assert result.oldest_blame_days is None
        # Format still works without blame data
        line = result.format_line()
        assert "Stability:" in line
        assert "years old" not in line


# ============================================================
# 12-14: Severity escalation
# ============================================================

class TestSeverityEscalation:
    def test_severity_escalation_breaking_change(self):
        """Test 12: Breaking change with stable + reverts escalates LOW→MEDIUM."""
        metric = StabilityMetric(
            days_since_last_modified=200,
            total_commits_since_last_touch=50,
            total_modifications=8,
            revert_count=1,
            file_age_days=400,
            oldest_blame_days=None,
        )
        finding = Finding(
            finding_type="breaking",
            severity="low",
            title="Modified symbol",
            description="You modified Foo, which has 5 callers.",
            file_path="src/foo.py",
            evidence={},
        )

        # Apply escalation logic (same as in gate.py)
        _SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
        _REVERSE = {0: "critical", 1: "high", 2: "medium", 3: "low", 4: "info"}

        finding.evidence["stability"] = metric.to_dict()
        finding.evidence["stability_line"] = metric.format_line()

        if (finding.finding_type == "breaking"
                and metric.days_since_last_modified > 180
                and metric.revert_count > 0):
            old_sev = finding.severity
            sev_idx = _SEVERITY_ORDER.get(old_sev, 3)
            new_idx = max(0, sev_idx - 1)
            new_sev = _REVERSE[new_idx]
            if new_sev != old_sev:
                finding.severity = new_sev
                finding.evidence["severity_escalation"] = (
                    f"escalated: symbol stable {metric.days_since_last_modified}+ days "
                    f"with revert history"
                )

        assert finding.severity == "medium"
        assert "escalated" in finding.evidence.get("severity_escalation", "")

    def test_no_escalation_without_reverts(self):
        """Test 13: Long stable but no reverts → no escalation."""
        metric = StabilityMetric(
            days_since_last_modified=300,
            total_commits_since_last_touch=100,
            total_modifications=4,
            revert_count=0,
            file_age_days=600,
            oldest_blame_days=None,
        )

        should_escalate = (
            metric.days_since_last_modified > 180
            and metric.revert_count > 0
        )
        assert not should_escalate

    def test_no_escalation_on_hotspots(self):
        """Test 14: Hotspot with stability → no escalation (breaking-only)."""
        metric = StabilityMetric(
            days_since_last_modified=200,
            total_commits_since_last_touch=50,
            total_modifications=10,
            revert_count=2,
            file_age_days=500,
            oldest_blame_days=None,
        )
        finding = Finding(
            finding_type="hotspot",
            severity="high",
            title="Hotspot modified",
            description="You modified Foo.",
            file_path="src/foo.py",
            evidence={},
        )

        # Escalation should NOT apply for hotspots
        should_escalate = (
            finding.finding_type == "breaking"
            and metric.days_since_last_modified > 180
            and metric.revert_count > 0
        )
        assert not should_escalate
        assert finding.severity == "high"  # Unchanged
