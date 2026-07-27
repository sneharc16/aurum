"""M2 — Churn survival model evaluation.

Metrics (spec §8.1):
  * Harrell's concordance index (C-index): fraction of correctly-ordered
    comparable pairs, implemented in NumPy — no lifelines dep needed.
  * "RVR is the top SHAP feature" check: we don't recompute SHAP here (that's
    a training-time artifact); we read <version>/shap_importance.csv and
    verify the top feature name contains 'rvr' (case-insensitive substring
    match on the feature id — matches 'rvr_12mo', 'rvr_slope_6mo', etc).

Reads:
    <models_root>/m2/<version>/predictions.parquet
        (columns: member_id, risk_score, time, event, split)
        `risk_score` is the model's monotone-in-hazard output — higher =
        more likely to churn. For an AFT model with predict() returning
        expected log-time, pass -log_time or 1/time as risk_score at train
        time and note it in the metrics file.
    <models_root>/m2/<version>/shap_importance.csv
        (columns: feature, mean_abs_shap)
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ._io import CheckResult, ensure_dir


def harrell_c_index(
    time: np.ndarray,
    event: np.ndarray,
    risk: np.ndarray,
) -> tuple[float, int, int]:
    """Compute Harrell's C in O(n²) with correct tie handling.

    A pair (i,j) is *comparable* if the one with the shorter observed time
    experienced the event (i.e. its label is not censored past j's time).
    Concordant: shorter-time subject has higher risk. Ties in risk contribute
    0.5. Returns (c_index, n_concordant_plus_half_ties, n_comparable).

    For portfolio sizes up to ~50k this is fine (~10⁹ ops, ~10s in vectorized
    NumPy). Larger populations should use the sorted-pair O(n log n) trick.
    """
    time = np.asarray(time, dtype=float)
    event = np.asarray(event, dtype=int)
    risk = np.asarray(risk, dtype=float)

    n = len(time)
    if n < 2:
        return float("nan"), 0, 0

    # Broadcasted pair matrix.
    ti = time[:, None]; tj = time[None, :]
    ei = event[:, None]
    ri = risk[:, None]; rj = risk[None, :]

    # i dies strictly before j; i's death is observed.
    comparable = (ti < tj) & (ei == 1)
    concordant = comparable & (ri > rj)
    tied_risk = comparable & (ri == rj)

    n_comp = int(comparable.sum())
    if n_comp == 0:
        return float("nan"), 0, 0
    score = float(concordant.sum()) + 0.5 * float(tied_risk.sum())
    return score / n_comp, int(score), n_comp


def _latest_version(model_root: Path) -> Path | None:
    if not model_root.exists():
        return None
    versions = sorted([p for p in model_root.iterdir() if p.is_dir()])
    return versions[-1] if versions else None


def evaluate(preds: pd.DataFrame, shap: pd.DataFrame | None, cfg_m2: dict, out_dir: Path) -> list[CheckResult]:
    test = preds[preds["split"] == "test"] if "split" in preds else preds
    if test.empty:
        return [CheckResult("m2_test_split_present", False, 0, ">0", "no test rows")]

    c, num, den = harrell_c_index(
        test["time"].to_numpy(),
        test["event"].to_numpy(),
        test["risk_score"].to_numpy(),
    )
    ensure_dir(out_dir)
    pd.DataFrame({"metric": ["c_index", "n_concordant", "n_comparable"],
                  "value": [c, num, den]}).to_csv(out_dir / "m2_metrics.csv", index=False)

    checks = [CheckResult(
        name="m2_c_index",
        passed=c >= cfg_m2["min_c_index"],
        value=c, target=cfg_m2["min_c_index"],
        detail=f"n_comparable={den}",
        artifacts=["reports/m2_metrics.csv"],
    )]

    if cfg_m2.get("rvr_must_be_top_shap_feature", False):
        if shap is None or shap.empty:
            checks.append(CheckResult(
                "m2_rvr_top_shap", False, None, "top feature = RVR",
                detail="shap_importance.csv missing",
            ))
        else:
            top = shap.sort_values("mean_abs_shap", ascending=False).iloc[0]
            top_name = str(top["feature"]).lower()
            is_rvr = "rvr" in top_name
            checks.append(CheckResult(
                name="m2_rvr_top_shap",
                passed=is_rvr,
                value=str(top["feature"]),
                target="feature name containing 'rvr'",
                detail=f"top |SHAP|={top['mean_abs_shap']:.4f}",
            ))
    return checks


def run(cfg) -> list[CheckResult]:
    models_root = Path(cfg["paths"]["models_root"])
    reports = ensure_dir(Path(cfg["paths"]["reports_root"]))
    version = _latest_version(models_root / "m2")
    if version is None:
        return [CheckResult("m2_artifacts_present", False, None,
                            str(models_root / "m2" / "<version>"),
                            "no versioned M2 artifacts found")]
    preds_p = version / "predictions.parquet"
    shap_p = version / "shap_importance.csv"
    if not preds_p.exists():
        return [CheckResult("m2_predictions_present", False, None, str(preds_p),
                            "predictions.parquet missing")]
    preds = pd.read_parquet(preds_p)
    shap = pd.read_csv(shap_p) if shap_p.exists() else None
    return evaluate(preds, shap, cfg["m2"], reports)
