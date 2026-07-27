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
from eval.nudge_evaluation import (
    baseline_comparison_check,
    expected_incremental_redemptions,
    two_prop_z,
    welch_ci,
)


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


# ---------------------------------------------------------------------------
# Baseline comparison — targeting vs. random vs. no outreach
# ---------------------------------------------------------------------------

def test_expected_incremental_redemptions_scales_linearly():
    assert expected_incremental_redemptions(0.1, 100) == pytest.approx(10.0)
    assert expected_incremental_redemptions(0.0, 500) == 0.0
    assert expected_incremental_redemptions(-0.05, 200) == pytest.approx(-10.0)


def _baseline_fixture():
    """20 sent, 20 holdout members; sent members skew toward higher tau_true
    so targeted-oracle should exceed random-oracle."""
    n = 40
    member_id = [f"M{i:03d}" for i in range(n)]
    benefit_id = ["DINING"] * n
    was_sent = [True] * 20 + [False] * 20
    in_holdout = [False] * 20 + [True] * 20
    redeemed = [1] * 12 + [0] * 8 + [1] * 6 + [0] * 14  # 12/20 sent, 6/20 holdout
    spend = [50.0] * 20 + [40.0] * 20
    queue = pd.DataFrame({
        "member_id": member_id,
        "benefit_id": benefit_id,
        "was_sent": was_sent,
        "in_holdout": in_holdout,
        "redeemed_within_14d": redeemed,
        "category_spend_60d_usd": spend,
    })
    tau_true = [0.30] * 20 + [0.05] * 20  # sent members are the true persuadables
    truth = pd.DataFrame({
        "member_id": member_id,
        "benefit_id": benefit_id,
        "tau_true": tau_true,
    })
    return queue, truth


def test_baseline_comparison_check_skips_without_truth(tmp_path):
    queue, _ = _baseline_fixture()
    result = baseline_comparison_check(queue, None, tmp_path)
    assert result.skipped is True
    assert not (tmp_path / "nudge_baseline_comparison.csv").exists()


def test_baseline_comparison_check_writes_csv(tmp_path):
    queue, truth = _baseline_fixture()
    result = baseline_comparison_check(queue, truth, tmp_path)
    assert result.passed is True
    assert result.skipped is False

    csv_path = tmp_path / "nudge_baseline_comparison.csv"
    assert csv_path.exists()
    frame = pd.read_csv(csv_path)
    assert list(frame["regime"]) == [
        "no_outreach",
        "random_targeting_oracle",
        "causal_targeting_oracle",
        "causal_targeting_measured",
    ]
    assert frame.loc[frame["regime"] == "no_outreach", "incremental_redemptions"].iloc[0] == 0.0

    targeted_oracle = frame.loc[
        frame["regime"] == "causal_targeting_oracle", "incremental_redemptions"
    ].iloc[0]
    random_oracle = frame.loc[
        frame["regime"] == "random_targeting_oracle", "incremental_redemptions"
    ].iloc[0]
    assert targeted_oracle > random_oracle, (
        "targeting the true persuadables should beat a random send of the same volume"
    )
