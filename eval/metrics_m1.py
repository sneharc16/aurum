"""M1 — Redemption propensity model evaluation.

Metrics (spec §7):
  * ROC-AUC, PR-AUC, Brier score on the strictly-temporal test split.
  * 10-bin isotonic reliability diagram; report calibration slope (weighted
    OLS of empirical rate on predicted rate) — should be ≈1.0 after isotonic
    calibration in §7.

Reads:
    <models_root>/m1/<version>/predictions.parquet  (columns: member_id, benefit_id,
       period_start, p_redeem, y_true, split ∈ {train,val,test})
    <models_root>/m1/<version>/metrics.json         (optional — for sanity cross-check)

If predictions.parquet is missing but a serialized model + a feature parquet
are present, the harness silently skips (model retraining is Phase 4's job,
not the eval layer's).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    roc_auc_score,
)

from ._io import CheckResult, ensure_dir


def _latest_version(model_root: Path) -> Path | None:
    if not model_root.exists():
        return None
    versions = sorted([p for p in model_root.iterdir() if p.is_dir()])
    return versions[-1] if versions else None


def reliability(y_true: np.ndarray, p: np.ndarray, n_bins: int = 10) -> pd.DataFrame:
    """Empirical calibration curve with equal-frequency bins.

    Returns a DataFrame with columns bin, n, p_mean, y_rate — the raw
    reliability diagram. Also returns the calibration slope (best-fit line
    weighted by bin size, forced through the origin only in theory —
    we report the free-fit slope and intercept for honesty).
    """
    df = pd.DataFrame({"y": y_true.astype(float), "p": p.astype(float)})
    df = df.dropna()
    df["bin"] = pd.qcut(df["p"].rank(method="first"), q=n_bins, labels=False)
    agg = (
        df.groupby("bin")
        .agg(n=("y", "size"), p_mean=("p", "mean"), y_rate=("y", "mean"))
        .reset_index()
    )
    return agg


def calibration_slope(agg: pd.DataFrame) -> tuple[float, float]:
    """Weighted least-squares fit y_rate = a + b * p_mean."""
    x = agg["p_mean"].to_numpy()
    y = agg["y_rate"].to_numpy()
    w = agg["n"].to_numpy().astype(float)
    if len(x) < 2 or w.sum() == 0:
        return (float("nan"), float("nan"))
    wm_x = np.average(x, weights=w)
    wm_y = np.average(y, weights=w)
    cov = np.average((x - wm_x) * (y - wm_y), weights=w)
    var = np.average((x - wm_x) ** 2, weights=w)
    slope = cov / var if var > 0 else float("nan")
    intercept = wm_y - slope * wm_x
    return float(slope), float(intercept)


def evaluate(preds: pd.DataFrame, cfg_m1: dict, out_dir: Path) -> list[CheckResult]:
    test = preds[preds["split"] == "test"].copy()
    if test.empty:
        return [CheckResult(
            name="m1_test_split_present",
            passed=False,
            value=0,
            target=">0",
            detail="no rows with split=='test' in predictions.parquet",
        )]

    y = test["y_true"].to_numpy().astype(int)
    p = test["p_redeem"].to_numpy().astype(float)

    roc = float(roc_auc_score(y, p))
    prauc = float(average_precision_score(y, p))
    brier = float(brier_score_loss(y, p))

    agg = reliability(y, p, n_bins=int(cfg_m1["reliability_bins"]))
    slope, intercept = calibration_slope(agg)

    ensure_dir(out_dir)
    agg.to_csv(out_dir / "m1_reliability.csv", index=False)
    pd.DataFrame({"metric": ["roc_auc", "pr_auc", "brier", "cal_slope", "cal_intercept"],
                  "value": [roc, prauc, brier, slope, intercept]}).to_csv(
        out_dir / "m1_metrics.csv", index=False
    )

    lo, hi = cfg_m1["calibration_slope_range"]
    checks = [
        CheckResult(
            name="m1_roc_auc",
            passed=roc >= cfg_m1["min_roc_auc"],
            value=roc, target=cfg_m1["min_roc_auc"],
            detail=f"n_test={len(y)}",
            artifacts=["reports/m1_metrics.csv"],
        ),
        CheckResult(
            name="m1_pr_auc",
            passed=prauc >= cfg_m1["min_pr_auc"],
            value=prauc, target=cfg_m1["min_pr_auc"],
        ),
        CheckResult(
            name="m1_brier",
            passed=brier <= cfg_m1["max_brier"],
            value=brier, target=cfg_m1["max_brier"],
        ),
        CheckResult(
            name="m1_calibration_slope",
            passed=(slope is not None and lo <= slope <= hi),
            value=slope, target=[lo, hi],
            detail=f"intercept={intercept:.4f}",
            artifacts=["reports/m1_reliability.csv"],
        ),
    ]
    return checks


def run(cfg) -> list[CheckResult]:
    models_root = Path(cfg["paths"]["models_root"])
    reports = ensure_dir(Path(cfg["paths"]["reports_root"]))
    version = _latest_version(models_root / "m1")
    if version is None:
        return [CheckResult(
            name="m1_artifacts_present",
            passed=False,
            value=None,
            target=str(models_root / "m1" / "<version>"),
            detail="no versioned M1 artifacts found — run `aurum-train` first",
        )]
    preds_path = version / "predictions.parquet"
    if not preds_path.exists():
        return [CheckResult(
            name="m1_predictions_present",
            passed=False,
            value=None,
            target=str(preds_path),
            detail="predictions.parquet missing — evaluate() writes this at train time",
        )]
    preds = pd.read_parquet(preds_path)
    return evaluate(preds, cfg["m1"], reports)
