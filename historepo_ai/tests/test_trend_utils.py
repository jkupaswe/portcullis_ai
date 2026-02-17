"""Tests for trend calculation utilities."""
import pytest

from cli.deep_history.analyses.trend_utils import (
    calculate_slope,
    predicted_delta,
    is_stable,
)


def test_steady_decline():
    """Clean downward trend -- regression should match first-vs-last."""
    series = [10, 8, 6, 4, 2]
    assert abs(predicted_delta(series) - (-8.0)) < 0.01


def test_endpoint_jitter_filtered():
    """Noisy series where endpoints are misleading.
    Old first-vs-last: 10 - 5 = +5 (WRONG -- overall trend is flat).
    Regression sees through the noise."""
    series = [5, 8, 6, 7, 4, 10]
    pd = predicted_delta(series)
    # Should be close to 0, definitely below min_delta=3
    assert abs(pd) < 3.0


def test_step_function_new_symbol():
    """Symbol appears partway through -- slope is positive but this is 'new'."""
    series = [0, 0, 0, 5, 8, 12]
    pd = predicted_delta(series)
    assert pd > 0  # Positive trend is real
    # But classification should use first_observed_index, not just slope


def test_single_point():
    """Single data point -- no trend possible."""
    assert calculate_slope([5]) == 0.0
    assert predicted_delta([5]) == 0.0


def test_empty_series():
    """Empty series -- no trend possible."""
    assert calculate_slope([]) == 0.0
    assert predicted_delta([]) == 0.0


def test_all_zeros():
    """Flat at zero."""
    series = [0, 0, 0, 0, 0]
    assert calculate_slope(series) == 0.0
    assert is_stable(series)


def test_all_same():
    """Flat at a nonzero value -- should be stable."""
    series = [50, 50, 50, 50, 50]
    assert calculate_slope(series) == 0.0
    assert is_stable(series)


def test_monotonic_increase():
    """Perfect linear increase."""
    series = [0, 2, 4, 6, 8]
    slope = calculate_slope(series)
    assert abs(slope - 2.0) < 0.01
    assert abs(predicted_delta(series) - 8.0) < 0.01
    assert not is_stable(series)


def test_is_stable_borderline():
    """Series with slope just under threshold."""
    series = [10, 10, 10, 11, 11]  # Very gentle upward drift
    assert is_stable(series, threshold=1.0)


def test_two_points():
    """Two points -- slope equals the difference."""
    series = [3.0, 7.0]
    assert abs(calculate_slope(series) - 4.0) < 0.01
    assert abs(predicted_delta(series) - 4.0) < 0.01


def test_noisy_upward_trend():
    """Noisy series with a clear upward trend."""
    series = [10, 15, 12, 18, 14, 20]
    pd = predicted_delta(series)
    # Should detect upward trend despite noise
    assert pd > 0


def test_v_shaped_recovery():
    """Series that dips and recovers -- first-vs-last sees 0, regression
    correctly captures net-zero trend."""
    series = [10, 5, 2, 5, 10]
    pd = predicted_delta(series)
    # Net change is 0; regression should see flat or near-flat
    assert abs(pd) < 2.0
