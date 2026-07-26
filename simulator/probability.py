"""Numerically stable probability helpers shared by simulator modules."""

from __future__ import annotations

import numpy as np


def sigmoid(value: np.ndarray | float) -> np.ndarray:
    """Stable logistic transform."""

    x = np.asarray(value, dtype=np.float64)
    positive = x >= 0
    result = np.empty_like(x)
    result[positive] = 1.0 / (1.0 + np.exp(-x[positive]))
    exp_x = np.exp(x[~positive])
    result[~positive] = exp_x / (1.0 + exp_x)
    return result


def hazard_to_probability(
    theta: np.ndarray | float,
    salience: np.ndarray | float,
    cadence_penalty: np.ndarray | float,
    affinity: np.ndarray | float,
    cadence_scale: np.ndarray | float,
) -> np.ndarray:
    """Convert multiplicative redemption intensity to a bounded probability.

    The specification's four-factor product is an intensity, not a calibrated
    probability. The complementary-survival transform preserves monotonicity
    and has a coherent repeated-opportunity interpretation.
    """

    intensity = (
        np.asarray(theta, dtype=np.float64)
        * np.asarray(salience, dtype=np.float64)
        * np.asarray(cadence_penalty, dtype=np.float64)
        * np.asarray(affinity, dtype=np.float64)
    )
    scale = np.asarray(cadence_scale, dtype=np.float64)
    return np.clip(-np.expm1(-scale * np.clip(intensity, 0.0, None)), 0.0, 1.0)


def calibrate_intercept(
    linear_without_intercept: np.ndarray,
    target_mean: float,
    *,
    lower: float = -12.0,
    upper: float = 12.0,
    iterations: int = 80,
) -> float:
    """Find the logistic intercept yielding a requested population mean."""

    values = np.asarray(linear_without_intercept, dtype=np.float64)
    if not 0.0 < target_mean < 1.0:
        raise ValueError("target_mean must be strictly between zero and one")
    lo, hi = lower, upper
    for _ in range(iterations):
        midpoint = (lo + hi) / 2.0
        mean = float(sigmoid(values + midpoint).mean())
        if mean < target_mean:
            lo = midpoint
        else:
            hi = midpoint
    return (lo + hi) / 2.0