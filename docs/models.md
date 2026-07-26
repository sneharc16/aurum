# AURUM model contracts

All model inputs and outputs in this repository are synthetic. Ground-truth
latent variables are isolated under `ground_truth/` and are never available to
feature builders or production scoring. They are joined only after scoring by
the evaluation harness.

## Actuarial value

For a LogNormal loss `L ~ LogNormal(mu, sigma)` limited to cap `c`, AURUM uses
the exact limited expected value:

```text
E[min(L,c)] =
  exp(mu + sigma²/2) Phi((ln(c) - mu - sigma²) / sigma)
  + c [1 - Phi((ln(c) - mu) / sigma)]
```

Member claim propensity is the Beta-Binomial posterior mean
`(claims + alpha) / (estimated_events + alpha + beta)`. Lounge visits use a
Poisson GLM over log airline transaction count, log airline spend, and tenure.

## M1 — calibrated redemption probability

The prediction unit is one member-benefit open period. Every rolling feature is
cut off at the period risk-window snapshot. Training, validation, and testing
are strictly temporal. Isotonic calibration is fit on validation predictions;
only calibrated probabilities are multiplied by remaining benefit dollars.

## M2 — churn survival

The primary production backend is XGBoost `survival:aft` with exact event bounds
and right-censoring. A classification twin supplies a bounded 12-month churn
probability and an independently testable sanity metric. Renewal cohorts are
split by outcome timestamp, never randomly. SHAP mean absolute importance is
written when SHAP is installed; a clearly labeled permutation-importance file
is emitted in lightweight offline mode.

## M3 — causal outreach uplift

The X-learner trains only on randomized historical nudge waves. Inputs are
known at the eligibility timestamp: prior redemption behavior, event-time RVR,
category affinity, app activity, prior open/response rates, total notification
fatigue, channel, and static product attributes.

Two Qini values are intentionally reported:

1. `qini_coefficient` uses only trial-observable outcomes and normalizes gain
   against the inverse-propensity transformed-outcome oracle.
2. `simulator_oracle_normalized_qini` is an evaluation-only recovery score
   normalized against known synthetic individual effects. It can never be
   computed in production.

Transparency is outside the model decision boundary: M1–M3 may prioritize
proactive outreach, but they never hide a benefit, ledger row, or protection
value from a member.
