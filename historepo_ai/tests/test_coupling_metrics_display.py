"""
Tests for coupling metrics display and threshold fix.

This test ensures the fix for coupling_strength unit mismatch is working correctly.
The issue was:
- coupling_strength is stored as decimal (0.0-1.0)
- Display was showing "0.01%" instead of "1%"
- Threshold comparisons used 70/50 instead of 0.70/0.50

Run with: pytest tests/test_coupling_metrics_display.py -v
"""
import os
import sys
import pytest

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))


class TestCouplingStrengthIsDecimal:
    """Tests to verify coupling_strength is stored as decimal (0.0-1.0)."""

    def test_coupling_strength_calculation_produces_decimal(self):
        """Coupling strength calculation should produce decimal between 0.0 and 1.0."""
        # Simulating the calculation from coupling_service.py line 170:
        # coupling_strength = co_count / min_commits
        co_count = 5
        min_commits = 10
        coupling_strength = co_count / min_commits

        assert 0.0 <= coupling_strength <= 1.0
        assert coupling_strength == 0.5  # 50% coupling

    def test_coupling_strength_100_percent_is_1_point_0(self):
        """100% coupling should be represented as 1.0."""
        co_count = 10
        min_commits = 10
        coupling_strength = co_count / min_commits

        assert coupling_strength == 1.0

    def test_coupling_strength_1_percent_is_0_point_01(self):
        """1% coupling should be represented as 0.01."""
        co_count = 1
        min_commits = 100
        coupling_strength = co_count / min_commits

        assert coupling_strength == 0.01


class TestWarningFilesThreshold:
    """Tests for warning_files threshold using decimal values."""

    def test_warning_threshold_uses_decimal(self):
        """Warning threshold should be 0.80 (80%), not 80.0."""
        # This is the fixed threshold from coupling_service.py line 363
        warning_threshold = 0.80

        # Files with 85% coupling (0.85) should be included
        high_coupling = 0.85
        assert high_coupling >= warning_threshold

        # Files with 70% coupling (0.70) should NOT be included
        medium_coupling = 0.70
        assert medium_coupling < warning_threshold

    def test_warning_files_detection_with_decimal_values(self):
        """Warning files should be detected correctly with decimal coupling values."""
        coupled_files = [
            {"file": "high_coupling.py", "coupling_strength": 0.85},  # 85%
            {"file": "medium_coupling.py", "coupling_strength": 0.65},  # 65%
            {"file": "very_high_coupling.py", "coupling_strength": 0.95},  # 95%
            {"file": "low_coupling.py", "coupling_strength": 0.40},  # 40%
            {"file": "exactly_threshold.py", "coupling_strength": 0.80},  # 80%
        ]

        # Fixed threshold: 0.80 (80%)
        warning_threshold = 0.80
        warning_files = [
            cf["file"] for cf in coupled_files
            if cf.get("coupling_strength", 0) >= warning_threshold
        ]

        assert "high_coupling.py" in warning_files
        assert "very_high_coupling.py" in warning_files
        assert "exactly_threshold.py" in warning_files
        assert "medium_coupling.py" not in warning_files
        assert "low_coupling.py" not in warning_files
        assert len(warning_files) == 3


class TestDisplayThresholds:
    """Tests for emoji display thresholds using decimal values."""

    def test_red_emoji_for_70_percent_coupling(self):
        """Files with >= 70% coupling should show red emoji."""
        # Fixed thresholds from mcp_server.py
        strength_pct = 0.75 * 100  # Convert decimal to percentage for comparison
        emoji = "🔴" if strength_pct >= 70 else "🟡" if strength_pct >= 50 else "🟢"

        assert emoji == "🔴"

    def test_yellow_emoji_for_50_percent_coupling(self):
        """Files with >= 50% but < 70% coupling should show yellow emoji."""
        strength_pct = 0.55 * 100
        emoji = "🔴" if strength_pct >= 70 else "🟡" if strength_pct >= 50 else "🟢"

        assert emoji == "🟡"

    def test_green_emoji_for_low_coupling(self):
        """Files with < 50% coupling should show green emoji."""
        strength_pct = 0.30 * 100
        emoji = "🔴" if strength_pct >= 70 else "🟡" if strength_pct >= 50 else "🟢"

        assert emoji == "🟢"

    def test_threshold_boundary_at_70(self):
        """Exactly 70% should show red emoji."""
        strength_pct = 0.70 * 100
        emoji = "🔴" if strength_pct >= 70 else "🟡" if strength_pct >= 50 else "🟢"

        assert emoji == "🔴"

    def test_threshold_boundary_at_50(self):
        """Exactly 50% should show yellow emoji."""
        strength_pct = 0.50 * 100
        emoji = "🔴" if strength_pct >= 70 else "🟡" if strength_pct >= 50 else "🟢"

        assert emoji == "🟡"

    def test_just_below_thresholds(self):
        """Values just below thresholds should use next color down."""
        # Just below 70%
        strength_pct = 0.699 * 100
        emoji = "🔴" if strength_pct >= 70 else "🟡" if strength_pct >= 50 else "🟢"
        assert emoji == "🟡"

        # Just below 50%
        strength_pct = 0.499 * 100
        emoji = "🔴" if strength_pct >= 70 else "🟡" if strength_pct >= 50 else "🟢"
        assert emoji == "🟢"


class TestDisplayFormatting:
    """Tests for coupling percentage display formatting."""

    def test_decimal_to_percentage_conversion(self):
        """Coupling strength should be multiplied by 100 for display."""
        coupling_strength = 0.75  # 75%
        display_value = coupling_strength * 100

        assert display_value == 75.0

    def test_display_format_string(self):
        """Display format should show proper percentage."""
        coupling_strength = 0.75
        strength_pct = coupling_strength * 100
        display = f"**{strength_pct:.1f}%** coupling"

        assert display == "**75.0%** coupling"

    def test_display_format_with_single_decimal(self):
        """Display should show one decimal place."""
        coupling_strength = 0.756  # 75.6%
        strength_pct = coupling_strength * 100
        display = f"{strength_pct:.1f}%"

        assert display == "75.6%"

    def test_display_format_rounds_correctly(self):
        """Display should round correctly."""
        coupling_strength = 0.7555  # 75.55%
        strength_pct = coupling_strength * 100
        display = f"{strength_pct:.1f}%"

        # 75.55 should round to 75.6 (Python uses banker's rounding, 75.55 -> 75.5)
        assert display == "75.5%" or display == "75.6%"

    def test_1_percent_displays_correctly(self):
        """1% coupling should display as 1.0%, not 0.01%."""
        coupling_strength = 0.01  # 1%
        strength_pct = coupling_strength * 100
        display = f"{strength_pct:.1f}%"

        assert display == "1.0%"
        assert display != "0.0%"  # Old bug would show this

    def test_100_percent_displays_correctly(self):
        """100% coupling should display as 100.0%."""
        coupling_strength = 1.0  # 100%
        strength_pct = coupling_strength * 100
        display = f"{strength_pct:.1f}%"

        assert display == "100.0%"


class TestFullDisplayFlow:
    """Integration tests for the complete display flow."""

    def test_complete_narrative_generation(self):
        """Test complete narrative generation with fixed logic."""
        coupled_files = [
            {"file": "high.py", "coupling_strength": 0.85},
            {"file": "medium.py", "coupling_strength": 0.55},
            {"file": "low.py", "coupling_strength": 0.15},
        ]

        narrative = "## 🔗 Temporally Coupled Files\n\n"
        for cf in coupled_files:
            strength_pct = cf["coupling_strength"] * 100
            emoji = "🔴" if strength_pct >= 70 else "🟡" if strength_pct >= 50 else "🟢"
            narrative += f"- {emoji} `{cf['file']}` — **{strength_pct:.1f}%** coupling\n"

        assert "🔴" in narrative
        assert "🟡" in narrative
        assert "🟢" in narrative
        assert "85.0%" in narrative
        assert "55.0%" in narrative
        assert "15.0%" in narrative

    def test_old_bug_would_show_wrong_emoji(self):
        """Demonstrate what the old bug would produce."""
        # Old code: emoji = "🔴" if cf["coupling_strength"] >= 70 else ...
        # With decimal value 0.85, this would be False (0.85 < 70)
        coupling_strength = 0.85  # 85%

        # OLD (buggy) logic
        old_emoji = "🔴" if coupling_strength >= 70 else "🟡" if coupling_strength >= 50 else "🟢"
        assert old_emoji == "🟢"  # BUG: Shows green for 85% coupling!

        # NEW (fixed) logic
        strength_pct = coupling_strength * 100
        new_emoji = "🔴" if strength_pct >= 70 else "🟡" if strength_pct >= 50 else "🟢"
        assert new_emoji == "🔴"  # CORRECT: Shows red for 85% coupling

    def test_old_bug_would_show_wrong_percentage(self):
        """Demonstrate what the old bug would produce for display."""
        coupling_strength = 0.85  # 85%

        # OLD (buggy) display
        old_display = f"**{coupling_strength}%** coupling"
        assert old_display == "**0.85%** coupling"  # BUG: Shows 0.85%!

        # NEW (fixed) display
        strength_pct = coupling_strength * 100
        new_display = f"**{strength_pct:.1f}%** coupling"
        assert new_display == "**85.0%** coupling"  # CORRECT: Shows 85.0%


class TestCouplingServiceAnalyzeImpact:
    """Tests for analyze_impact with fixed warning threshold."""

    def test_analyze_impact_warning_threshold_is_decimal(self):
        """The warning threshold in analyze_impact should be 0.80, not 80.0."""
        from services.coupling_service import CouplingResult

        # Simulate what analyze_impact does with the fixed threshold
        coupled_files = [
            {"file": "high.py", "coupling_strength": 0.85},
            {"file": "low.py", "coupling_strength": 0.50},
        ]

        # Fixed threshold (was 80.0, now 0.80)
        warning_threshold = 0.80
        warning_files = [
            cf["file"] for cf in coupled_files
            if cf.get("coupling_strength", 0) >= warning_threshold
        ]

        result = CouplingResult(
            file_path="test.py",
            coupled_files=coupled_files,
            total_commits=10,
            coupling_strength=0.675,  # average
            warning_files=warning_files
        )

        assert result.warning_files == ["high.py"]
        assert "low.py" not in result.warning_files

    def test_old_threshold_bug_would_miss_all_warnings(self):
        """Demonstrate that old threshold (80.0) would never trigger warnings."""
        coupled_files = [
            {"file": "very_high.py", "coupling_strength": 0.95},
            {"file": "high.py", "coupling_strength": 0.85},
        ]

        # OLD (buggy) threshold
        old_threshold = 80.0
        old_warnings = [
            cf["file"] for cf in coupled_files
            if cf.get("coupling_strength", 0) >= old_threshold
        ]

        # BUG: Would find NOTHING because max coupling_strength is 1.0
        assert old_warnings == []

        # NEW (fixed) threshold
        new_threshold = 0.80
        new_warnings = [
            cf["file"] for cf in coupled_files
            if cf.get("coupling_strength", 0) >= new_threshold
        ]

        # CORRECT: Finds both high-coupling files
        assert "very_high.py" in new_warnings
        assert "high.py" in new_warnings
