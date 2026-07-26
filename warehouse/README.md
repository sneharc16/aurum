# AURUM warehouse and value ledger

This phase implements the contractual side of AURUM. Eligibility, accrual,
redemption matching, forfeiture, and realized-value calculations are
deterministic BigQuery Standard SQL—not machine-learning decisions.

## Execution order

Run the scripts from the repository root against the selected GCP project:

```bash
bq query --use_legacy_sql=false < warehouse/sql/00_create_dataset.sql
bq query --use_legacy_sql=false < warehouse/sql/01_raw_tables.sql
bq query --use_legacy_sql=false < warehouse/sql/02_decision_tables.sql
bq query --use_legacy_sql=false < warehouse/sql/10_entitlement_accruals.sql
bq query --use_legacy_sql=false < warehouse/sql/20_redemption_matching.sql
bq query --use_legacy_sql=false < warehouse/sql/30_value_ledger.sql
bq query --use_legacy_sql=false < warehouse/sql/40_serving_tables.sql
```

All mutation scripts are idempotent. Accrual, redemption, and ledger scripts use
`MERGE` with stable business keys. Facts are partitioned and clustered; every
analytical query starts with a partition predicate.

Load a generated simulator dataset:

```bash
python -m warehouse.load_to_bigquery \
  --project YOUR_PROJECT \
  --dataset aurum \
  --input data/full
```

The loader imports the Google client lazily, so local/offline use does not
require cloud dependencies or credentials.

Decision outputs are appended with explicit schemas through
`nudge.bq_writer.write_decision_outputs`. The queue stores every calibrated
probability, uplift estimate, dollar input, fatigue cost, model version, and
rules version needed to reconstruct an outreach decision.

## Accounting invariants

1. `member_id + benefit_id + period_start` uniquely identifies an accrual.
2. A purchase can be assigned to only one benefit in the same matching pass.
3. Cumulative positive matches cannot exceed the period entitlement.
4. A refund can claw back no more than its original positive match.
5. `realized + unrealized = entitled` to cent precision.
6. Structural forfeiture is separate from behavioral forfeiture.

`warehouse.offline_ledger` implements the same state and summary contract for
the no-credentials demo path.
