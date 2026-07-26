-- BigQuery Standard SQL
-- Auditable ML scoring, outreach, experiment, and Value Fit serving tables.

CREATE TABLE IF NOT EXISTS aurum.ml_feature_store (
  feature_row_id STRING NOT NULL,
  member_id STRING NOT NULL,
  product_id STRING NOT NULL,
  benefit_id STRING,
  model_name STRING NOT NULL,
  model_version STRING NOT NULL,
  snapshot_ts TIMESTAMP NOT NULL,
  feature_payload JSON NOT NULL,
  score FLOAT64,
  data_provenance STRING NOT NULL
)
PARTITION BY DATE(snapshot_ts)
CLUSTER BY member_id, model_name, benefit_id
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.nudge_queue (
  queue_id STRING NOT NULL,
  campaign_id STRING NOT NULL,
  member_id STRING NOT NULL,
  product_id STRING NOT NULL,
  benefit_id STRING NOT NULL,
  action_type STRING NOT NULL,
  channel STRING NOT NULL,
  queued_at TIMESTAMP NOT NULL,
  scheduled_ts TIMESTAMP,
  queue_status STRING NOT NULL,
  measurement_group STRING,
  predicted_uplift FLOAT64 NOT NULL,
  p_redeem FLOAT64 NOT NULL,
  remaining_cap_usd NUMERIC NOT NULL,
  expected_spend_halo_usd NUMERIC NOT NULL,
  predicted_churn_probability FLOAT64 NOT NULL,
  retention_weight FLOAT64 NOT NULL,
  fatigue_cost_usd NUMERIC NOT NULL,
  eiv_usd NUMERIC NOT NULL,
  model_version STRING NOT NULL,
  rules_version STRING NOT NULL,
  data_provenance STRING NOT NULL
)
PARTITION BY DATE(queued_at)
CLUSTER BY member_id, campaign_id, queue_status
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.bandit_posteriors (
  channel STRING NOT NULL,
  daypart STRING NOT NULL,
  alpha FLOAT64 NOT NULL,
  beta FLOAT64 NOT NULL,
  posterior_mean_open_rate FLOAT64 NOT NULL,
  updated_at TIMESTAMP NOT NULL
)
CLUSTER BY channel, daypart;

CREATE TABLE IF NOT EXISTS aurum.campaign_measurements (
  campaign_id STRING NOT NULL,
  measured_at TIMESTAMP NOT NULL,
  n_sent INT64 NOT NULL,
  n_holdout INT64 NOT NULL,
  incremental_redemption_rate FLOAT64 NOT NULL,
  redemption_rate_ci_low FLOAT64 NOT NULL,
  redemption_rate_ci_high FLOAT64 NOT NULL,
  redemption_p_value FLOAT64 NOT NULL,
  incremental_redemption_value_usd NUMERIC NOT NULL,
  incremental_category_spend_usd NUMERIC NOT NULL,
  incremental_discount_revenue_usd NUMERIC NOT NULL,
  outreach_cost_usd NUMERIC NOT NULL,
  measured_value_roi FLOAT64 NOT NULL,
  data_provenance STRING NOT NULL
)
PARTITION BY DATE(measured_at)
CLUSTER BY campaign_id
OPTIONS (require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS aurum.value_fit_queue (
  member_id STRING NOT NULL,
  product_id STRING NOT NULL,
  next_best_action STRING NOT NULL,
  recommended_product_id STRING,
  rvr_12m FLOAT64 NOT NULL,
  predicted_churn_probability FLOAT64 NOT NULL,
  structural_forfeiture_12m_usd NUMERIC NOT NULL,
  nba_reason STRING NOT NULL,
  computed_at TIMESTAMP NOT NULL,
  rules_version STRING NOT NULL,
  data_provenance STRING NOT NULL
)
PARTITION BY DATE(computed_at)
CLUSTER BY member_id, next_best_action, product_id
OPTIONS (require_partition_filter = TRUE);

-- Final API projection. Each document is produced offline from reconciled
-- serving tables, so the request path performs no ledger or model math.
CREATE TABLE IF NOT EXISTS aurum.api_serving_documents (
  as_of_date DATE NOT NULL,
  document_key STRING NOT NULL,
  member_id STRING,
  campaign_id STRING,
  payload JSON NOT NULL,
  computed_at TIMESTAMP NOT NULL,
  data_provenance STRING NOT NULL
)
PARTITION BY as_of_date
CLUSTER BY document_key, member_id, campaign_id
OPTIONS (require_partition_filter = TRUE);
