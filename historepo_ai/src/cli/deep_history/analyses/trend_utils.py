"""
Shared trend calculation utilities for temporal analyses.

These utilities replace fragile first-vs-last delta calculations with
regression-based trend detection that is robust to endpoint jitter when
the sampler picks different commits at different resolutions.
"""
from typing import List


def calculate_slope(series: List[float]) -> float:
    """
    Calculate the slope of a time series using ordinary least squares (OLS).

    Uses the closed-form OLS formula for simple linear regression:
        slope = Σ((xi - x̄)(yi - ȳ)) / Σ((xi - x̄)²)

    where xi = snapshot index (0, 1, 2, ..., n-1) and yi = observed value.

    Pure Python, O(N), no numpy dependency.

    Args:
        series: List of numeric values ordered by time (oldest first)

    Returns:
        Slope value. Positive = growing, negative = shrinking.
        Returns 0.0 if series has fewer than 2 points.
    """
    n = len(series)
    if n < 2:
        return 0.0

    x_mean = (n - 1) / 2.0
    y_mean = sum(series) / n

    numerator = sum((i - x_mean) * (y - y_mean) for i, y in enumerate(series))
    denominator = sum((i - x_mean) ** 2 for i in range(n))

    if denominator == 0:
        return 0.0

    return numerator / denominator


def predicted_delta(series: List[float]) -> float:
    """
    Calculate the total predicted change across a time series window.

    This converts the slope back to a "total delta" value that is
    comparable to the old first-vs-last calculation, but robust to
    endpoint jitter because it uses all data points.

    predicted_delta = slope * (n - 1)

    This means existing min_delta thresholds (e.g., min_delta=3)
    continue to work without recalibration.

    Args:
        series: List of numeric values ordered by time (oldest first)

    Returns:
        Predicted total change across the window.
    """
    n = len(series)
    if n < 2:
        return 0.0

    slope = calculate_slope(series)
    return slope * (n - 1)


def is_stable(series: List[float], threshold: float = 1.0) -> bool:
    """
    Determine if a time series is effectively stable (no meaningful trend).

    A series is stable if the absolute slope per snapshot is below threshold.
    This provides a shared definition of "stable" across analyses.

    Args:
        series: List of numeric values ordered by time (oldest first)
        threshold: Maximum absolute slope to be considered stable.
                   Default 1.0 means less than 1 unit change per snapshot.

    Returns:
        True if the series shows no meaningful trend.
    """
    return abs(calculate_slope(series)) < threshold
