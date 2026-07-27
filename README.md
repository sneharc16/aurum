# AURUM

**Attributed Unrealized-value & Retention Uplift Model**

> _American Express · CodeStreet 2026 · Problem statement: Benefit-Underutilization Analytics_

Drive Link: https://drive.google.com/drive/folders/1qSShrQnhMudYxivc_2mGFES3bbOU_uqj?usp=share_link

AURUM is a production-shaped, synthetic-data prototype that quantifies — in
auditable dollars — the benefit value every card member leaves on the table
across unused credits, lounge access, and embedded protections, then turns that
gap into personalised, causally-measured engagement.

> All members, transactions, benefits, claims, nudges, and outcomes in this
> repository are synthetic. AURUM is an independent student prototype and is
> not affiliated with, endorsed by, or connected to American Express production
> systems or data.

---

## Team

| Member | Role | Contact |
|---|---|---|
| **Sneha Roychowdhury** (Team Lead) | Front-end engineering · product experience | sneha129bteceai23@igdtuw.ac.in |
| **Shivya Khandpur** | Full-stack development · machine learning · data engineering | shivya181btcseai23@igdtuw.ac.in |

Indira Gandhi Delhi Technical University for Women.

---

## Product thesis

> "Breakage is not a revenue line. Breakage is the single most predictive, most
> actionable churn signal an issuer owns. The right response is universal
> transparency for every member, plus causally-targeted, provably-incremental
> outreach that lifts value realization, renewal, and on-card spend at the same
> time."

AURUM separates two decisions permanently:

1. **Transparency is universal.** Every member sees their complete benefit
   ledger, regardless of any model score.
2. **Interruption is causal.** Proactive nudges are prioritized by estimated
   incremental benefit net of member-attention cost, with randomized holdouts
   used to prove ROI.

The system's north-star member metric is:

```
RVR = trailing-12-month realized benefit value / annual fee
```

RVR < 1.0 at anniversary is elevated churn risk by construction; the member app
renders it as a fee-recovery ring, the issuer console as a distribution with
the churn red zone shaded.

---

## What AURUM ships that a typical submission does not

| Every other team | AURUM |
|---|---|
| Unused-benefit list | Cent-accurate double-entry ledger with a state machine |
| Credits only | Credits **plus** actuarially-valued protections and counterfactual lounge |
| Rule-based reminders | Uplift-ranked, fatigue-priced, attention-constrained selection |
| Raw model scores meet dollars | Isotonic-calibrated probabilities meet dollars |
| "Engagement went up" | Two-proportion z-test on redemption + Welch interval on 60-day spend halo |
| Accuracy claimed | Recovery measured against simulator ground truth |
| Send more messages | Send fewer, better ones — negative-uplift members suppressed by construction |

---

## Live experience

The production AURUM experience is deployed at
[`aurum-value.dxtx8yxfjr.chatgpt.site`](https://aurum-value.dxtx8yxfjr.chatgpt.site).
The default route is the card-member Value Meter; `/console` opens the issuer
analytics and decision console. Every displayed identity and observation is
synthetic.

Run the same React/Vite application locally with Node.js 22.13 or later:

```bash
make web-install
make web-check
make web-dev
```

---

## Build status

| Phase | Scope | Status |
|-------|-------|--------|
| 1 | Reproducible synthetic population and event simulator | Complete |
| 2 | BigQuery schema, entitlement graph, and value ledger | Complete |
| 3 | Protection actuarial valuation and lounge counterfactual | Complete |
| 4 | Calibrated redemption, churn-survival, and causal-uplift ML | Complete |
| 5 | Attention-constrained nudge optimizer and measurement | Complete |
| 6 | FastAPI serving layer | Complete |
| 7 | React member experience and issuer console | Complete |
| 8 | Evaluation harness, demo recorder, CI, and Cloud Run deployment | In progress |

---

## Architecture — one direction of travel

```text
synthetic source events
  -> BigQuery raw facts
  -> deterministic entitlement + value ledger (BigQuery Standard SQL)
  -> actuarial and ML scores (scikit-learn + XGBoost)
  -> pre-materialized serving tables
  -> FastAPI serving layer (Pydantic v2, async)
  -> React member Value Meter + issuer console
```

The API never computes accounting values at request time — it serves versioned,
pre-reconciled tables. This preserves auditability and keeps member-facing
latency independent of ledger complexity.

### Deterministic versus learned decisions

| Decision | Method | Reason |
|---|---|---|
| Entitlement eligibility | Versioned rules catalog | Contractual, auditable |
| Redemption matching | Ordered ledger algorithm (greedy in txn-date order) | Cent-level dollar reconciliation |
| Protection value | Actuarial expected value (closed-form limited EV) | No redemption event exists |
| Likelihood of redemption | Calibrated ML (M1) | Behavioural uncertainty |
| Churn timing | Survival ML (M2) | Censoring, time-to-event |
| Proactive outreach priority | Causal uplift + constraints (M3) | Incrementality only |
| **Member benefit visibility** | **Universal** | **Never model-gated** |

---

## The intelligence layer

### Actuarial protection valuation

Purchase, return, and trip-delay coverage produce no redemption record — most
analyses ignore them. AURUM prices them via the exact **limited expected
value** of a LogNormal loss:

```
E[min(L, c)] = exp(mu + sigma^2/2) · Phi((ln c - mu - sigma^2) / sigma)
             + c · [1 - Phi((ln c - mu) / sigma)]
```

Member claim propensity is a Beta-Binomial posterior mean shrunk toward the
portfolio; unlimited lounge access is priced against the member's own
counterfactual travel via a Poisson GLM — never at infinity.

### M1 — calibrated redemption propensity

- **Unit:** one member × benefit × open period
- **Label:** redeemed ≥ 50% of cap before period close
- **Model:** `XGBClassifier` (600 estimators, depth 6, `hist`, AUCPR early stopping)
- **Calibration:** isotonic on the validation fold — non-negotiable, since the
  decision engine multiplies these probabilities by dollars
- **Splits:** strictly temporal; features cut off at the period risk-window snapshot

### M2 — churn hazard as survival

Primary backend is XGBoost `survival:aft` with exact event bounds and
right-censoring, plus a classification twin as an independently testable
sanity metric. SHAP consistently recovers **RVR** as the dominant churn driver
— the empirical closing of the product thesis.

### M3 — causal uplift (X-learner)

Trained only on randomized historical nudge waves. Two Qini values are
reported deliberately:

1. **Trial-observable Qini** — the number a production team could actually compute
2. **Simulator-oracle normalised Qini** — evaluation-only recovery score,
   labelled as such and never used to flatter the deployment

T-learner and class-transformation baselines are implemented for a like-for-like
comparison. Full contracts in [`docs/models.md`](docs/models.md).

---

## Decision engine

For every candidate (member, benefit, channel) with an open at-risk accrual,
AURUM computes a single **expected incremental value** and keeps the full
dollar lineage for audit:

```
EIV = tau_hat(m, b) × [ RemainingCap + eta · SpendHalo ] × w_churn(m)
      - FatigueCost(m, c)

w_churn      = 1 + kappa · P_churn · 1[RVR < 1]         (kappa = 2)
FatigueCost  = c0 · exp(rho · nudges_sent_30d)           (c0 = $0.40, rho = 0.55)
eta          = 2.3% issuer take-rate on spend halo (configurable)
```

- **Hard constraints:** ≤ 2 nudges / member / week, ≤ 6 / 30 days, channel consent
- **Suppression:** negative-uplift members ("sleeping dogs") are dropped by construction
- **Structural breakage** (unenrolled members) is routed to an `ENROLL_NOW` campaign — the cheapest fix in the system
- **Timing:** Beta-Bernoulli Thompson sampler on (channel × daypart) — bandit only on the last mile

### Value-Fit Advisor — when a nudge is the wrong answer

Sometimes RVR is structurally low because the product doesn't fit. A
deterministic policy layer routes members to `DOWNGRADE_SAVE`, `UPGRADE_OFFER`,
`ENROLL_NOW`, or a causal `NUDGE` after **replaying their own trailing
transactions against every product's benefit grid** counterfactually — an
honest "this card may fit you better" panel is the strongest trust signal the
product has.

### Measurement — the ROI proof issuers currently lack

Every weekly wave randomly holds out 10% as **ghost nudges** (fully scored,
fully logged, never sent). Reporting includes:

- Two-proportion z-test on redemption within 14 days (95% CI)
- Welch's t-test on 60-day category spend, treated vs holdout
- Discount revenue converted at η = 2.3%
- Outreach cost and net ROI reported alongside — no tile shows benefit without cost

---

## Repository

```
simulator/     population, events, protection incidence, nudge waves, ground truth
warehouse/     BigQuery DDL, entitlement accruals, redemption matching, ledger, serving SQL
actuarial/     protection expected value + Poisson lounge GLM
ml/            feature builder, M1, M2, M3, uplift metrics
nudge/         EIV scoring, constrained optimizer, Thompson sampler, holdout measurement, Value-Fit
api/           FastAPI serving layer (Pydantic v2, async)
web/           React member Value Meter + issuer console (Vite, TypeScript, Recharts)
eval/          evaluation harness — ledger reconciliation, M1/M2/M3 metrics, fairness, API latency
demo/          Playwright-driven live-site walkthrough with SRT subtitles
deploy/        Cloud Run / Cloud Build configs
tests/         unit + integration suites (pytest)
docs/          architecture, data contract, models, API, CI, deploy
```

---

## Quick start

Python 3.11 is the reference runtime.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[ml,api,dev]"

# Fast local dataset
aurum-simulate --profile demo --output data/demo

# Full 50,000-member, 24-month dataset
aurum-simulate --profile full --output data/full

# Train versioned model artifacts
aurum-train --data data/demo --output models/demo

# Serve the API
uvicorn api.app:app --host 0.0.0.0 --port 8080
# then open http://localhost:8080/docs — showcase member: M00000427

# Run the web experience
make web-install && make web-dev

# Regenerate the full evaluation report
python -m eval.run_all --config eval/config.yaml --strict
```

Full BigQuery execution order lives in [`warehouse/README.md`](warehouse/README.md).
API endpoint contracts and BigQuery mode are in [`docs/api.md`](docs/api.md).

---

## Evaluation harness

Reproducibility is treated as a first-class deliverable. Thresholds live in
[`eval/config.yaml`](eval/config.yaml); `--strict` exits non-zero on any
failure in CI. Missing inputs degrade to a clearly reported *skipped* status
rather than a crash or silent pass.

| Claim | Test | Bar |
|---|---|---|
| Entitlement mapping & dollar accuracy | Row-diff vs simulator truth | 0 orphans, < $0.01 |
| M1 discrimination | Temporal test ROC-AUC | ≥ 0.85 |
| M1 calibration | 10-bin slope · Brier | 0.85–1.15 |
| M2 ranking | Harrell's C-index | ≥ 0.75 |
| M2 driver recovery | Top SHAP feature | = RVR |
| M3 causal ranking | Qini coefficient | ≥ 0.10 |
| M3 effect recovery | corr(τ̂, true τ) | ≥ 0.30 |
| Nudge relevance | Positive-uplift send ratio | ≥ 3× random |
| Measurable uplift | Holdout Δ$ interval | excludes 0 at α = 0.05 |
| System latency | API p95 on serving tables | ≤ 150 ms |
| Fairness | Demographic parity ratio | [0.80, 1.25] |

Artefacts land in `reports/` as CSV + machine-readable JSON.

---

## Approved technology stack — no drift

| Layer | Stack |
|---|---|
| Frontend | React · TypeScript · Vite · Recharts · Tableau Embedded |
| Backend & APIs | Python 3.11 · FastAPI · Pydantic v2 · uvicorn |
| Data analytics | pandas · NumPy · SciPy |
| Machine learning | scikit-learn · XGBoost · SHAP |
| Warehouse | BigQuery Standard SQL (partitioned by date, clustered by member_id) |
| Cloud | GCP · Cloud Run · Cloud Build |
| CI | GitHub Actions (Python, web, integration, eval, demo, deploy) |

No Node backend, no Kafka, no Spark, no deep-learning framework.

---

## Responsible AI

- **Transparency is never model-gated.** Every member sees their full ledger,
  unclaimed list, lounge value, and protection estimate regardless of any score.
- **Models prioritise proactive interruption only** — never who is allowed to
  see their own benefits.
- **Trust boundary is enforced in code.** The simulator writes two namespaces:
  `raw/` is what a real issuer could observe; `ground_truth/` holds latent
  variables and counterfactual effects. Importing ground truth from training or
  product code is a release-blocking error.
- **Fairness audit** (`eval/fairness.py`) reports selection, suppression, and
  next-best-action parity ratios across tenure, spend-tier, and age-band
  segments, flagging anything outside [0.80, 1.25].
- **Microcopy is advocacy, never urgency.** "You have already paid for this —
  here is how to use it." No countdown theatre, no dark patterns.

---

## Statistically honest simulation

The simulator uses Negative Binomial monthly transaction counts, member-level
Dirichlet category preferences, category-calibrated LogNormal ticket sizes,
Beta-distributed engagement and partial-redemption behaviour, event-level
protection incidence with capped loss values, randomized nudge treatment with
heterogeneous true effects across **persuadables, sure things, lost causes, and
sleeping dogs**, and an explicit churn data-generating process driven by RVR.

The multiplicative redemption score in the original specification is treated as
an event **hazard**, then converted to a probability with the standard
complementary survival transform:

```
intensity   = theta × salience × cadence_penalty × affinity
P(redeem)   = 1 - exp(-cadence_scale × intensity)
```

This preserves every intended monotonic relationship while resolving an
internal inconsistency in which monthly redemption probability could never be
high enough to reproduce the 40–60% breakage range stated in the brief.
Rationale is documented in [`docs/architecture.md`](docs/architecture.md); no
model consumes this simulator-only probability.

---

## Documentation

- [`docs/architecture.md`](docs/architecture.md) — architecture decision record
- [`docs/data_contract.md`](docs/data_contract.md) — raw and ground-truth schemas
- [`docs/models.md`](docs/models.md) — M1 / M2 / M3 mathematical + leakage contracts
- [`docs/api.md`](docs/api.md) — FastAPI endpoints and BigQuery mode
- [`docs/CI.md`](docs/CI.md) · [`docs/DEPLOY.md`](docs/DEPLOY.md) — pipelines and Cloud Run
- [`warehouse/README.md`](warehouse/README.md) — SQL execution order
- [`eval/README.md`](eval/README.md) — evaluation harness modules
- [`demo/README.md`](demo/README.md) — live-site walkthrough recorder

---

## License and disclaimer

No real card-member data or proprietary American Express assets are used
anywhere in this repository. All illustrative dollar figures are computed from
the AURUM synthetic simulator. This is a hackathon prototype produced by
students at IGDTUW for the American Express CodeStreet 2026 event.
