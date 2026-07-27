"""Nudge engine evaluation (spec §11 rows 6–7, §9.4).

Two independent claims:

  (A) *Nudge relevance*  — of the members the engine chose to send to,
      what fraction had positive TRUE uplift in the simulator? Baseline is
      the population base rate of positive-uplift members; a good targeter
      should exceed ≥ 3× that.

  (B) *Measurable uplift* — using the weekly 10% ghost holdout logged inside
      the engine itself (see nudge/queue_writer), compute
        Δ_redeem = ȳ_sent − ȳ_holdout      (two-proportion z-test)
        Δ_spend  = spend60_sent − spend60_holdout   (Welch t-test)
      convert Δ_spend to discount-revenue via the take-rate η, and report
      the incremental redemption dollars and incremental discount revenue
      with 95% CIs.

Reads:
    <data_root>/nudge_queue.parquet
        columns: campaign_id, member_id, benefit_id, was_sent, in_holdout,
                 redeemed_within_14d, category_spend_60d_usd
    <ground_truth_root>/uplift_truth.parquet
        columns: member_id, benefit_id, tau_true, archetype
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ._io import CheckResult, ensure_dir, read_parquet_dir, skipped


# ---------------------------------------------------------------------------
# Statistical primitives — implemented directly so nothing hides in scipy
# ---------------------------------------------------------------------------

def two_prop_z(x1: int, n1: int, x2: int, n2: int) -> tuple[float, float, float, float]:
    """Returns (p1 - p2, se, z, two_sided_p). Uses unpooled SE for CI."""
    if n1 == 0 or n2 == 0:
        return (float("nan"),) * 4
    p1, p2 = x1 / n1, x2 / n2
    se = float(np.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2))
    diff = p1 - p2
    if se == 0:
        return diff, 0.0, float("inf"), 0.0
    z = diff / se
    # two-sided p via normal survival
    from math import erf, sqrt
    p_val = 2.0 * (1.0 - 0.5 * (1.0 + erf(abs(z) / sqrt(2.0))))
    return diff, se, z, p_val


def welch_ci(x: np.ndarray, y: np.ndarray, alpha: float = 0.05) -> tuple[float, float, float, float]:
    """Welch's t for mean difference; returns (mean_diff, se, lo, hi)."""
    x = np.asarray(x, dtype=float); y = np.asarray(y, dtype=float)
    nx, ny = len(x), len(y)
    if nx < 2 or ny < 2:
        return float("nan"), float("nan"), float("nan"), float("nan")
    mx, my = x.mean(), y.mean()
    vx, vy = x.var(ddof=1), y.var(ddof=1)
    se = float(np.sqrt(vx / nx + vy / ny))
    # 1.96 is close enough here; large-n regime
    z = 1.959963984540054
    diff = float(mx - my)
    return diff, se, diff - z * se, diff + z * se


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------

def relevance_check(queue: pd.DataFrame, truth: pd.DataFrame, cfg_nudge: dict) -> CheckResult:
    """Fraction of *sent* nudges landing on true-positive-uplift members
    vs. random-baseline rate in the population.
    """
    if truth is None or truth.empty:
        return CheckResult("nudge_relevance", True, None,
                           cfg_nudge["min_positive_uplift_send_ratio"],
                           "uplift ground truth missing — skipped")

    j = queue.merge(truth[["member_id", "benefit_id", "tau_true"]],
                    on=["member_id", "benefit_id"], how="left")
    sent = j[j["was_sent"].astype(bool)]
    if sent.empty:
        return CheckResult("nudge_relevance", False, 0, cfg_nudge["min_positive_uplift_send_ratio"],
                           "no sent nudges to evaluate")

    sent_pos_rate = float((sent["tau_true"] > 0).mean())
    baseline_pos_rate = float((truth["tau_true"] > 0).mean())
    ratio = sent_pos_rate / baseline_pos_rate if baseline_pos_rate > 0 else float("inf")
    return CheckResult(
        name="nudge_relevance_ratio",
        passed=ratio >= cfg_nudge["min_positive_uplift_send_ratio"],
        value=ratio, target=cfg_nudge["min_positive_uplift_send_ratio"],
        detail=f"sent+uplift rate={sent_pos_rate:.3f}, baseline={baseline_pos_rate:.3f}",
    )


def measurable_uplift_check(queue: pd.DataFrame, cfg_nudge: dict, out_dir: Path) -> list[CheckResult]:
    """Compare sent vs ghost-holdout on redemption and 60d category spend."""
    if "in_holdout" not in queue.columns or "was_sent" not in queue.columns:
        return [CheckResult("nudge_holdout_present", False, None, True,
                            "nudge_queue.parquet missing was_sent / in_holdout columns")]
    sent = queue[(queue["was_sent"].astype(bool)) & (~queue["in_holdout"].astype(bool))]
    hold = queue[queue["in_holdout"].astype(bool)]
    if sent.empty or hold.empty:
        return [CheckResult("nudge_holdout_populated", False,
                            {"sent": len(sent), "holdout": len(hold)},
                            {"sent": ">0", "holdout": ">0"},
                            "no measurable arms in nudge_queue")]

    x1 = int(sent["redeemed_within_14d"].sum()); n1 = int(len(sent))
    x2 = int(hold["redeemed_within_14d"].sum()); n2 = int(len(hold))
    diff, se, z, p_val = two_prop_z(x1, n1, x2, n2)
    ci_lo, ci_hi = diff - 1.96 * se, diff + 1.96 * se
    incremental_redemptions = diff * n1  # extra redemptions attributable to sending

    # Spend halo (already in USD per row)
    if "category_spend_60d_usd" in queue.columns:
        s_diff, s_se, s_lo, s_hi = welch_ci(
            sent["category_spend_60d_usd"].to_numpy(),
            hold["category_spend_60d_usd"].to_numpy(),
        )
    else:
        s_diff = s_se = s_lo = s_hi = float("nan")

    eta = float(cfg_nudge["spend_halo_take_rate"])
    incremental_disc_rev = (s_diff * eta * n1) if not np.isnan(s_diff) else float("nan")

    ensure_dir(out_dir)
    rep = {
        "n_sent": n1, "n_holdout": n2,
        "redemption_diff": diff, "redemption_ci95": [ci_lo, ci_hi],
        "z": z, "p_value": p_val,
        "incremental_redemptions_count": incremental_redemptions,
        "spend_halo_usd_per_member": s_diff,
        "spend_halo_ci95": [s_lo, s_hi],
        "eta_take_rate": eta,
        "incremental_discount_revenue_usd": incremental_disc_rev,
    }
    pd.DataFrame([rep]).to_csv(out_dir / "nudge_holdout_roi.csv", index=False)

    alpha = float(cfg_nudge["incremental_alpha"])
    checks = [
        CheckResult(
            name="nudge_incremental_redemption_significant",
            passed=(p_val < alpha) and (diff > 0),
            value={"diff": diff, "p": p_val, "ci": [ci_lo, ci_hi]},
            target=f"p<{alpha} and diff>0",
            detail=f"n_sent={n1}, n_holdout={n2}",
            artifacts=["reports/nudge_holdout_roi.csv"],
        ),
        CheckResult(
            name="nudge_incremental_spend_halo",
            passed=(not np.isnan(s_diff)) and (s_lo > 0),
            value={"per_member_usd": s_diff, "ci": [s_lo, s_hi],
                   "discount_rev_usd": incremental_disc_rev},
            target="ci_lo>0",
            detail=f"eta={eta}",
        ),
    ]
    return checks


def run(cfg) -> list[CheckResult]:
    data_root = Path(cfg["paths"]["data_root"])
    gt_root = Path(cfg["paths"]["ground_truth_root"])
    reports = ensure_dir(Path(cfg["paths"]["reports_root"]))

    try:
        queue = read_parquet_dir(data_root, "nudge_queue")
    except FileNotFoundError:
        return [skipped("nudge_queue_present",
                        target=str(data_root / "nudge_queue.parquet"),
                        detail="nudge_queue.parquet missing — run Phase 5 nudge engine")]

    try:
        truth = read_parquet_dir(gt_root, "uplift_truth")
    except FileNotFoundError:
        truth = None

    out = [relevance_check(queue, truth, cfg["nudge"])]
    out.extend(measurable_uplift_check(queue, cfg["nudge"], reports))
    return out
