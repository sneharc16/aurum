-- BigQuery Standard SQL
-- Dimensions -----------------------------------------------------------------
CREATE TABLE IF NOT EXISTS aurum.dim_member (
  member_id STRING NOT NULL,
  product_id STRING NOT NULL,
  member_since DATE NOT NULL,
  anniversary_month INT64 NOT NULL,
  age_band STRING,
  tenure_band STRING,
  spend_tier STRING,
  push_opt_in BOOL,
  privacy_sensitive BOOL,
  service_complaints_12m INT64,
  data_provenance STRING NOT NULL
)
CLUSTER BY member_id, product_id
OPTIONS (description = 'Synthetic card-member dimension');

CREATE TABLE IF NOT EXISTS aurum.dim_card_product (
  product_id STRING NOT NULL,
  card_name STRING NOT NULL,
  annual_fee_usd NUMERIC NOT NULL,
  currency STRING NOT NULL,
  effective_from DATE NOT NULL,
  effective_to DATE
)
CLUSTER BY product_id;

CREATE TABLE IF NOT EXISTS aurum.dim_benefit_catalog (
  benefit_id STRING NOT NULL,
  product_id STRING NOT NULL,
  benefit_name STRING NOT NULL,
  benefit_type STRING NOT NULL,
  cadence STRING NOT NULL,
  period_cap_usd NUMERIC,
  eligible_mcc ARRAY<STRING>,
  eligible_mcc_groups ARRAY<STRING>,
  eligible_merchants ARRAY<STRING>,
  enrollment_required BOOL NOT NULL,
  valuation_method STRING NOT NULL,
  market_proxy_usd NUMERIC,
  risk_window_days INT64 NOT NULL,
  december_cap_usd NUMERIC,
  effective_from DATE NOT NULL,
  effective_to DATE,
  rules_version STRING NOT NULL
)
CLUSTER BY product_id, benefit_id
OPTIONS (description = 'Versioned contractual benefit rules');

CREATE TABLE IF NOT EXISTS aurum.dim_mcc_map (
  mcc STRING NOT NULL,
  mcc_group STRING NOT NULL,
  merchant_name STRING,
  rules_version STRING NOT NULL
)
CLUSTER BY mcc, mcc_group;

-- Observable facts ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS aurum.fact_card_holdings (
  holding_id STRING NOT NULL,
  member_id STRING NOT NULL,
  product_id STRING NOT NULL,
  active_from DATE NOT NULL,
  active_to DATE,
  status STRING NOT NULL,
  data_provenance STRING NOT NULL
)
PARTITION BY active_from
CLUSTER BY member_id, product_id
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.fact_benefit_enrollments (
  member_id STRING NOT NULL,
  benefit_id STRING NOT NULL,
  product_id STRING NOT NULL,
  enrollment_status STRING NOT NULL,
  enrolled_ts TIMESTAMP,
  source STRING,
  data_provenance STRING NOT NULL
)
PARTITION BY DATE(enrolled_ts)
CLUSTER BY member_id, product_id, benefit_id;

CREATE TABLE IF NOT EXISTS aurum.fact_transactions (
  txn_id STRING NOT NULL,
  member_id STRING NOT NULL,
  event_ts TIMESTAMP NOT NULL,
  txn_date DATE NOT NULL,
  mcc STRING NOT NULL,
  mcc_group STRING NOT NULL,
  merchant_id STRING,
  merchant_name STRING,
  amount_usd NUMERIC NOT NULL,
  transaction_type STRING NOT NULL,
  original_txn_id STRING,
  data_provenance STRING NOT NULL
)
PARTITION BY txn_date
CLUSTER BY member_id, mcc, transaction_type
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.fact_redemptions (
  redemption_id STRING NOT NULL,
  member_id STRING NOT NULL,
  product_id STRING NOT NULL,
  benefit_id STRING NOT NULL,
  period_start DATE NOT NULL,
  period_end DATE NOT NULL,
  txn_id STRING NOT NULL,
  matched_amount_usd NUMERIC NOT NULL,
  matched_ts TIMESTAMP NOT NULL,
  data_provenance STRING NOT NULL
)
PARTITION BY DATE(matched_ts)
CLUSTER BY member_id, benefit_id
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.fact_lounge_visits (
  visit_id STRING NOT NULL,
  member_id STRING NOT NULL,
  product_id STRING NOT NULL,
  benefit_id STRING NOT NULL,
  visit_ts TIMESTAMP NOT NULL,
  visit_date DATE NOT NULL,
  airport_code STRING,
  guest_count INT64,
  market_proxy_usd NUMERIC NOT NULL,
  data_provenance STRING NOT NULL
)
PARTITION BY visit_date
CLUSTER BY member_id, benefit_id
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.fact_protection_claims (
  claim_id STRING NOT NULL,
  member_id STRING NOT NULL,
  product_id STRING NOT NULL,
  benefit_id STRING NOT NULL,
  txn_id STRING NOT NULL,
  event_ts TIMESTAMP NOT NULL,
  filed_ts TIMESTAMP NOT NULL,
  claimed_amount_usd NUMERIC NOT NULL,
  approved_amount_usd NUMERIC NOT NULL,
  status STRING NOT NULL,
  data_provenance STRING NOT NULL
)
PARTITION BY DATE(filed_ts)
CLUSTER BY member_id, benefit_id, status
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.fact_app_events (
  event_id STRING NOT NULL,
  member_id STRING NOT NULL,
  event_ts TIMESTAMP NOT NULL,
  event_date DATE NOT NULL,
  event_type STRING NOT NULL,
  data_provenance STRING NOT NULL
)
PARTITION BY event_date
CLUSTER BY member_id, event_type
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.fact_nudges (
  nudge_id STRING NOT NULL,
  campaign_id STRING NOT NULL,
  member_id STRING NOT NULL,
  benefit_id STRING NOT NULL,
  channel STRING NOT NULL,
  eligible_ts TIMESTAMP NOT NULL,
  sent_ts TIMESTAMP,
  treated BOOL NOT NULL,
  opened BOOL NOT NULL,
  redeemed_within_14d BOOL NOT NULL,
  outcome_redemption_id STRING,
  outcome_value_usd NUMERIC,
  category_spend_60d_usd NUMERIC,
  dollars_at_risk_usd NUMERIC,
  nudges_received_90d INT64,
  data_provenance STRING NOT NULL
)
PARTITION BY DATE(eligible_ts)
CLUSTER BY member_id, campaign_id, benefit_id
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.fact_membership_events (
  membership_event_id STRING NOT NULL,
  member_id STRING NOT NULL,
  product_id STRING NOT NULL,
  anniversary_date DATE NOT NULL,
  event_ts TIMESTAMP NOT NULL,
  event_type STRING NOT NULL,
  observed_days INT64 NOT NULL,
  data_provenance STRING NOT NULL
)
PARTITION BY DATE(event_ts)
CLUSTER BY member_id, product_id, event_type
OPTIONS (require_partition_filter = TRUE);

-- Semantic and serving tables -------------------------------------------------
CREATE TABLE IF NOT EXISTS aurum.fact_entitlement_accruals (
  entitlement_id STRING NOT NULL,
  member_id STRING NOT NULL,
  product_id STRING NOT NULL,
  benefit_id STRING NOT NULL,
  period_start DATE NOT NULL,
  period_end DATE NOT NULL,
  entitled_amount_usd NUMERIC NOT NULL,
  enrollment_flag BOOL NOT NULL,
  rules_version STRING NOT NULL,
  computed_at TIMESTAMP NOT NULL
)
PARTITION BY period_start
CLUSTER BY member_id, benefit_id
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.member_value_ledger (
  entitlement_id STRING NOT NULL,
  member_id STRING NOT NULL,
  product_id STRING NOT NULL,
  benefit_id STRING NOT NULL,
  benefit_name STRING NOT NULL,
  benefit_type STRING NOT NULL,
  cadence STRING NOT NULL,
  period_start DATE NOT NULL,
  period_end DATE NOT NULL,
  entitled_amount_usd NUMERIC NOT NULL,
  realized_amount_usd NUMERIC NOT NULL,
  unrealized_amount_usd NUMERIC NOT NULL,
  state STRING NOT NULL,
  enrollment_flag BOOL NOT NULL,
  days_to_period_close INT64 NOT NULL,
  rules_version STRING NOT NULL,
  computed_at TIMESTAMP NOT NULL
)
PARTITION BY period_start
CLUSTER BY member_id, benefit_id, state
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.member_period_summary (
  summary_month DATE NOT NULL,
  member_id STRING NOT NULL,
  product_id STRING NOT NULL,
  annual_fee_usd NUMERIC NOT NULL,
  realized_value_12m_usd NUMERIC NOT NULL,
  entitled_value_12m_usd NUMERIC NOT NULL,
  unrealized_value_12m_usd NUMERIC NOT NULL,
  rvr_12m FLOAT64 NOT NULL,
  structural_forfeiture_12m_usd NUMERIC NOT NULL,
  behavioral_forfeiture_12m_usd NUMERIC NOT NULL,
  days_to_anniversary INT64 NOT NULL,
  computed_at TIMESTAMP NOT NULL
)
PARTITION BY summary_month
CLUSTER BY member_id, product_id
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.portfolio_breakage_daily (
  as_of_date DATE NOT NULL,
  product_id STRING NOT NULL,
  benefit_id STRING NOT NULL,
  entitled_amount_usd NUMERIC NOT NULL,
  realized_amount_usd NUMERIC NOT NULL,
  forfeited_structural_usd NUMERIC NOT NULL,
  forfeited_behavioral_usd NUMERIC NOT NULL,
  at_risk_amount_usd NUMERIC NOT NULL,
  breakage_rate FLOAT64,
  computed_at TIMESTAMP NOT NULL
)
PARTITION BY as_of_date
CLUSTER BY product_id, benefit_id
OPTIONS (require_partition_filter = TRUE);
