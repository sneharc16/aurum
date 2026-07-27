# Phase 8 · Module 1 — Evaluation Harness

**Branch to open**: `phase8/eval-harness`
**Files added** (13):

```
eval/
  __init__.py
  _io.py
  config.yaml
  ledger_reconciliation.py
  metrics_m1.py
  metrics_m2.py
  metrics_m3.py
  nudge_evaluation.py
  api_latency.py
  fairness.py
  report.py
  run_all.py
  README.md
tests/
  test_eval.py                    ← 10 tests, all green
.github/workflows/
  eval.yml                        ← CI: pytest + smoke on every push
```

## To push (from your local checkout)

```bash
cd path/to/aurum
git checkout -b phase8/eval-harness

# unzip the delivered archive over your checkout
unzip -o aurum-phase8-eval.zip

git add eval tests .github/workflows/eval.yml PHASE8_MODULE1_DROP.md
git commit -m "Phase 8 · eval harness: ledger, M1/M2/M3, nudge, API, fairness

- Implements spec §11 rows 1-8 + §13 rule 8 fairness audit.
- Qini/AUUC/uplift@k in NumPy (no causalml dep).
- Harrell C-index in NumPy (no lifelines dep).
- Two-proportion z + Welch CI for nudge holdout ROI.
- Modules degrade to 'skipped' when inputs are absent (CI-safe).
- 10 unit tests, all green.
- GitHub Actions workflow runs pytest + smoke on every push."
git push -u origin phase8/eval-harness

# then open PR at:
#   https://github.com/sneharc16/aurum/compare/main...phase8/eval-harness
```

## Suggested PR description

> Phase 8, module 1 of 4: evaluation harness (`eval/`).
>
> Single-command regenerates every number and figure the deck cites into
> `reports/` — ledger reconciliation, M1/M2/M3 metrics, nudge holdout ROI,
> API SLA, and demographic-parity fairness audit.
>
> All math primitives (Qini coefficient, Harrell's C-index, two-proportion
> z-test, Welch's CI) implemented in NumPy from first principles — no
> causalml/lifelines dependency. 10 unit tests, all green; GitHub Actions
> workflow gates every push.
>
> Modules degrade gracefully to *skipped* when Phase 1–5 outputs are
> missing, so CI never blocks on data availability.
>
> Refs: spec §11 rows 1–8, §13 rule 8.

## Local verification before you push

```bash
python -m pip install pandas numpy scikit-learn pyyaml pytest
python -m pytest tests/test_eval.py -v         # → 10 passed
python -m eval.run_all --reports /tmp/reports  # → clean skip messages, no crashes
cat /tmp/reports/evaluation_report.md          # → readable markdown report
```

## What this unblocks

* Module 2 (`demo/`) can reference `reports/evaluation_report.md` in the
  60-second walkthrough as the "we can prove this" tab.
* Module 3 (`CI`) — this module ships its own workflow; module 3 will add
  workflows for the training pipeline and web build.
* Module 4 (Cloud Run deploy) — the eval harness will run as a post-deploy
  smoke gate against the deployed API's `/v1/portfolio/breakage` p95.
