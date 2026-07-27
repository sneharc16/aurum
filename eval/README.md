# AURUM · Evaluation Harness (`eval/`)

Phase 8's first deliverable. Regenerates every number and figure the deck
cites — from ledger reconciliation through fairness parity — into
`reports/`. Runs in CI on every push.

## Quick start

```bash
python -m pip install -e ".[ml,dev]"   # xgboost + scikit-learn + pytest

# Full harness (skips modules whose inputs aren't present)
python -m eval.run_all --config eval/config.yaml

# Subset — e.g., only the ML metrics
python -m eval.run_all --only m1 m2 m3

# CI mode: exit non-zero on any failure
python -m eval.run_all --strict
```

Outputs land under `reports/`:

| Artifact | Source |
| --- | --- |
| `evaluation_report.md`, `evaluation_report.json` | `report.py` |
| `m1_metrics.csv`, `m1_reliability.csv` | `metrics_m1.py` |
| `m2_metrics.csv` | `metrics_m2.py` |
| `m3_qini_curve.csv` | `metrics_m3.py` |
| `nudge_holdout_roi.csv` | `nudge_evaluation.py` |
| `nudge_baseline_comparison.csv` | `nudge_evaluation.py` |
| `api_latency.csv` | `api_latency.py` |
| `fairness_audit.csv` | `fairness.py` |

## What each module proves

| Module | Spec § | Claim |
| --- | --- | --- |
| `ledger_reconciliation` | §11 rows 1–2 | Zero orphan redemptions, cent-accurate value ledger vs simulator truth. |
| `metrics_m1` | §11 row 3, §7 | Calibrated redemption propensity: AUC ≥ 0.85, calibration slope ≈ 1. |
| `metrics_m2` | §11 row 4, §8.1 | Harrell C ≥ 0.75; RVR is the top SHAP feature. |
| `metrics_m3` | §11 row 5, §8.2 | Qini coeff ≥ 0.10; τ̂ correlates with simulator ground truth. |
| `nudge_evaluation` | §11 rows 6–7, §9.4 | Sent nudges land on true persuadables ≥ 3× baseline; holdout Δ significant. Also renders a stakeholder-facing "no outreach vs. random targeting vs. causal targeting" comparison (`nudge_baseline_comparison.csv`) — only the causal-targeting-measured row is production-observable; the random/oracle rows are evaluation-only simulator-truth estimates, never available in production, matching the trial-observable-vs-oracle distinction already drawn for M3 in `docs/models.md`. |
| `api_latency` | §11 row 8, §10.1 | p95 latency ≤ 150 ms on serving-table endpoints. |
| `fairness` | §13 rule 8 | Send / suppression / NBA-routing parity ratios within [0.80, 1.25]. |

Missing input files degrade to a *skipped* status (with a clear detail
message) — never a hard crash. This keeps CI green when the simulator
outputs or model artifacts haven't been regenerated yet.

## Interfaces this harness expects

The eval layer is a *reader*, not a writer of core state. It assumes:

* `data/demo/member_value_ledger.parquet` — Phase 2 serving table
* `data/demo/member_period_summary.parquet` — Phase 2 serving table
* `data/demo/nudge_queue.parquet` — Phase 5 output with columns
  `member_id, benefit_id, was_sent, in_holdout, redeemed_within_14d,
   category_spend_60d_usd, suppression_reason (optional)`
* `data/demo/next_best_action.parquet` — Phase 5 §9.5 Value-Fit Advisor
* `data/demo/dim_member.parquet` — with segment cols `tenure_band,
   spend_tier, age_band`
* `data/demo/ground_truth/entitlements_truth.parquet`
* `data/demo/ground_truth/realized_value_truth.parquet`
* `data/demo/ground_truth/uplift_truth.parquet`
* `models/demo/m{1,2,3}/<UTC version>/predictions.parquet`
* `models/demo/m2/<version>/shap_importance.csv`

If your Phase 1–5 modules write to slightly different columns, update
`_io.read_parquet_dir` calls in the corresponding module — every file has
localized reads at the top of its `run()` function.

## Tests

```bash
python -m pytest tests/test_eval.py -v
```

Tests are self-contained (synthetic fixtures) and prove:

* Harrell C = 1.0 on perfect ordering, ≈0.5 on random
* Qini > 0.10 when the model ranks true persuadables first, ≈0 on random
* Reliability slope ≈1 on calibrated predictions, <1 on overconfident
* two-prop z + Welch CI correctness
* baseline comparison skips cleanly without uplift ground truth, and
  otherwise writes a 4-row regime table where targeting genuinely
  persuadable members beats a same-volume random send
