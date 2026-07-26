# AURUM architecture decision record

## Decision

AURUM uses a one-way analytical architecture:

```text
synthetic source events
  -> BigQuery raw facts
  -> deterministic entitlement and value ledger
  -> actuarial and ML scores
  -> pre-materialized serving tables
  -> FastAPI
  -> React member and issuer experiences
```

The API never computes accounting values at request time. It serves versioned,
pre-reconciled tables. This preserves auditability and keeps customer-facing
latency independent of ledger complexity.

## Trust boundary

The simulator writes two namespaces:

- `raw/` represents information a real issuer could observe.
- `ground_truth/` contains latent simulator variables and counterfactual causal
  effects.

Training or product code importing ground-truth files is a release-blocking
error. Only the evaluation harness may read them.

## Deterministic versus learned decisions

| Decision | Method | Reason |
|---|---|---|
| Entitlement eligibility | Versioned rules | Contractual and auditable |
| Redemption matching | Ordered ledger algorithm | Dollar reconciliation |
| Protection value | Actuarial expected value | No direct redemption event |
| Likelihood of redemption | Calibrated ML | Behavioral uncertainty |
| Churn timing | Survival ML | Censoring and time-to-event |
| Proactive nudge priority | Causal uplift + constraints | Incrementality |
| Member benefit visibility | Universal | Never model-gated |

## Mathematical correction to the initial specification

The original multiplicative redemption expression was labeled a probability:

```text
theta * salience * cadence_penalty * affinity
```

For a monthly credit its theoretical maximum was `1 × .55 × .85 × 1 =
.4675`. With a mean partial redemption of `6 / 7.2 = .8333`, even the
best-possible population could realize at most 38.96% of entitled dollars. That
made a 40–60% breakage calibration unattainable.

We preserve the intended factors as a redemption-event intensity and apply the
standard complementary survival transform:

```text
P(redeem) = 1 - exp(-cadence_scale * intensity)
```

The scale is explicit, versioned, testable, and can later be estimated from
issuer data. No model consumes this simulator-only probability.

## Phase boundaries

Each phase must be independently runnable, tested, and reversible:

1. simulator;
2. warehouse and ledger;
3. actuarial models;
4. predictive and causal ML;
5. constrained engagement;
6. API;
7. interfaces;
8. evaluation and deployment.

No phase may hide a failed dependency behind mocked success. Offline mode uses
the same schemas and deterministic rules as the cloud path.