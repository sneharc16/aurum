"""Unit tests for the eval harness.

Every test is deterministic and runs offline. Fixtures are built in-memory
so the tests don't require the simulator to have executed first.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from eval.metrics_m1 import calibration_slope, reliability
from eval.metrics_m2 import harrell_c_index
from eval.metrics_m3 import qini_coefficient, qini_curve, uplift_at_k
from eval.nudge_evaluation import two_prop_z, welch_ci


# ---------------------------------------------------------------------------
# Harrell C-index
# ---------------------------------------------------------------------------

def test_harrell_c_perfect_ordering():
    """Times strictly increasing; higher risk = shorter time ⇒ C = 1.0."""
    time = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    event = np.array([1, 1, 1, 1, 1])
    risk = np.array([5.0, 4.0, 3.0, 2.0, 1.0])
    c, _, _ = harrell_c_index(time, event, risk)
    assert c == pytest.approx(1.0)


def test_harrell_c_random_near_half():
    rng = np.random.default_rng(0)
    n = 400
    time = rng.exponential(1.0, size=n)
    event = np.ones(n, dtype=int)
    risk = rng.normal(size=n)  # random ⇒ ≈0.5
    c, _, _ = harrell_c_index(time, event, risk)
    assert 0.42 <= c <= 0.58, f"random ranking should score near 0.5, got {c}"


def test_harrell_c_all_censored_returns_nan():
    time = np.array([1.0, 2.0, 3.0])
    event = np.zeros(3, dtype=int)
    risk = np.array([0.1, 0.2, 0.3])
    c, _, den = harrell_c_index(time, event, risk)
    assert den == 0
    assert np.isnan(c)


# ---------------------------------------------------------------------------
# Qini
# ---------------------------------------------------------------------------

def test_qini_perfect_beats_random():
    """On the same treatment/outcome data, a model that ranks true persuadables
    first must produce a Qini coefficient meaningfully above a random ranking.
    Comparing conditions (rather than absolute bounds on random Qini) makes
    this test robust to the noise floor at moderate sample sizes.
    """
    rng = np.random.default_rng(42)
    n = 8000
    # 30% true persuadables (true tau = +0.5 on P(response))
    persuadable = rng.random(n) < 0.30
    T = (rng.random(n) < 0.5).astype(int)
    p_response = np.where(persuadable, 0.3 + 0.5 * T, 0.3)
    Y = (rng.random(n) < p_response).astype(int)

    # A near-perfect targeter — persuadables first, tiny jitter to break ties.
    tau_perfect = persuadable.astype(float) + rng.normal(0, 0.01, n)
    q_perfect = qini_coefficient(qini_curve(tau_perfect, T, Y), T, Y)

    # A random targeter on the SAME (T,Y) data
    tau_random = rng.normal(0, 1, n)
    q_random = qini_coefficient(qini_curve(tau_random, T, Y), T, Y)

    assert q_perfect > 0.10, f"perfect targeter must clear +0.10, got {q_perfect}"
    assert q_perfect > q_random + 0.20, (
        f"perfect must beat random by ≥0.20: perfect={q_perfect}, random={q_random}"
    )


def test_uplift_at_k_captures_treatment_effect():
    rng = np.random.default_rng(1)
    n = 5000
    persuadable = rng.random(n) < 0.20
    T = (rng.random(n) < 0.5).astype(int)
    Y = ((rng.random(n) < 0.3) | (persuadable & (T == 1))).astype(int)
    tau_hat = persuadable.astype(float) + rng.normal(0, 0.05, n)
    u20 = uplift_at_k(tau_hat, T, Y, 0.20)
    # In the top 20% (mostly persuadables), lift should be visibly positive.
    assert u20 > 0.15, f"top 20% uplift should be > 0.15, got {u20}"


# ---------------------------------------------------------------------------
# Reliability + calibration slope
# ---------------------------------------------------------------------------

def test_reliability_well_calibrated_slope_near_one():
    rng = np.random.default_rng(2)
    n = 10000
    p = rng.uniform(0, 1, n)
    y = (rng.random(n) < p).astype(int)  # perfectly calibrated
    agg = reliability(y, p, n_bins=10)
    slope, intercept = calibration_slope(agg)
    assert 0.85 <= slope <= 1.15, f"slope should be ≈1, got {slope}"
    assert abs(intercept) < 0.1


def test_reliability_overconfident_has_slope_below_one():
    rng = np.random.default_rng(3)
    n = 10000
    p_true = rng.uniform(0, 1, n)
    y = (rng.random(n) < p_true).astype(int)
    # squash predictions toward 0/1 (over-confidence)
    p_hat = np.where(p_true > 0.5, 0.9, 0.1)
    agg = reliability(y, p_hat, n_bins=10)
    slope, _ = calibration_slope(agg)
    assert slope < 1.0, f"overconfident model should have slope<1, got {slope}"


# ---------------------------------------------------------------------------
# Nudge stats
# ---------------------------------------------------------------------------

def test_two_prop_z_significant_diff():
    diff, se, z, p = two_prop_z(200, 1000, 100, 1000)
    assert diff == pytest.approx(0.10, abs=1e-9)
    assert p < 0.001


def test_two_prop_z_zero_diff_high_pvalue():
    diff, se, z, p = two_prop_z(100, 1000, 100, 1000)
    assert diff == 0.0
    assert p == pytest.approx(1.0, abs=1e-9)


def test_welch_ci_covers_true_mean_diff():
    rng = np.random.default_rng(11)
    x = rng.normal(loc=10.0, scale=2.0, size=500)
    y = rng.normal(loc=8.0, scale=2.0, size=500)
    diff, se, lo, hi = welch_ci(x, y)
    assert 1.5 < diff < 2.5, diff
    assert lo < 2.0 < hi
