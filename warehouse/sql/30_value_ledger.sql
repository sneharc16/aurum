-- BigQuery Standard SQL
-- Materialize one balanced ledger row per member-benefit-period.
DECLARE as_of_date DATE DEFAULT COALESCE(@as_of_date, CURRENT_DATE());
DECLARE lookback_start DATE DEFAULT DATE_SUB(as_of_date, INTERVAL 3 YEAR);

MERGE aurum.member_value_ledger AS target
USING (
  WITH matched AS (
    SELECT
      member_id,
      benefit_id,
      period_start,
      ROUND(SUM(matched_amount_usd), 2) AS realized_amount_usd
    FROM aurum.fact_redemptions
    WHERE DATE(matched_ts) BETWEEN lookback_start AND as_of_date
    GROUP BY member_id, benefit_id, period_start
  ),
  balanced AS (
    SELECT
      accrual.entitlement_id,
      accrual.member_id,
      accrual.product_id,
      accrual.benefit_id,
      catalog.benefit_name,
      catalog.benefit_type,
      catalog.cadence,
      accrual.period_start,
      accrual.period_end,
      accrual.entitled_amount_usd,
      ROUND(
        LEAST(
          accrual.entitled_amount_usd,
          GREATEST(0, COALESCE(matched.realized_amount_usd, 0))
        ),
        2
      ) AS realized_amount_usd,
      accrual.enrollment_flag,
      catalog.risk_window_days,
      accrual.rules_version
    FROM aurum.fact_entitlement_accruals AS accrual
    JOIN aurum.dim_benefit_catalog AS catalog
      USING (product_id, benefit_id)
    LEFT JOIN matched
      USING (member_id, benefit_id, period_start)
    WHERE accrual.period_start BETWEEN lookback_start AND as_of_date
  ),
  source_rows AS (
    SELECT
      * EXCEPT (risk_window_days),
      ROUND(GREATEST(0, entitled_amount_usd - realized_amount_usd), 2)
        AS unrealized_amount_usd,
      CASE
        WHEN NOT enrollment_flag THEN 'FORFEITED_STRUCTURAL'
        WHEN entitled_amount_usd - realized_amount_usd <= 0.005 THEN 'REDEEMED_FULL'
        WHEN period_end < as_of_date AND realized_amount_usd <= 0.005 THEN 'FORFEITED_FULL'
        WHEN period_end < as_of_date THEN 'FORFEITED_PARTIAL'
        WHEN DATE_DIFF(period_end, as_of_date, DAY) <= risk_window_days
          AND realized_amount_usd < entitled_amount_usd THEN 'AT_RISK'
        WHEN realized_amount_usd > 0 THEN 'REDEEMED_PARTIAL'
        ELSE 'ENTITLED'
      END AS state,
      GREATEST(0, DATE_DIFF(period_end, as_of_date, DAY)) AS days_to_period_close,
      CURRENT_TIMESTAMP() AS computed_at
    FROM balanced
  )
  SELECT * FROM source_rows
) AS source
ON target.entitlement_id = source.entitlement_id
AND target.period_start BETWEEN lookback_start AND as_of_date
WHEN MATCHED THEN UPDATE SET
  target.realized_amount_usd = source.realized_amount_usd,
  target.unrealized_amount_usd = source.unrealized_amount_usd,
  target.state = source.state,
  target.enrollment_flag = source.enrollment_flag,
  target.days_to_period_close = source.days_to_period_close,
  target.rules_version = source.rules_version,
  target.computed_at = source.computed_at
WHEN NOT MATCHED THEN INSERT (
  entitlement_id,
  member_id,
  product_id,
  benefit_id,
  benefit_name,
  benefit_type,
  cadence,
  period_start,
  period_end,
  entitled_amount_usd,
  realized_amount_usd,
  unrealized_amount_usd,
  state,
  enrollment_flag,
  days_to_period_close,
  rules_version,
  computed_at
) VALUES (
  source.entitlement_id,
  source.member_id,
  source.product_id,
  source.benefit_id,
  source.benefit_name,
  source.benefit_type,
  source.cadence,
  source.period_start,
  source.period_end,
  source.entitled_amount_usd,
  source.realized_amount_usd,
  source.unrealized_amount_usd,
  source.state,
  source.enrollment_flag,
  source.days_to_period_close,
  source.rules_version,
  source.computed_at
);

ASSERT (
  SELECT COUNTIF(
    ABS(entitled_amount_usd - realized_amount_usd - unrealized_amount_usd) > 0.01
  )
  FROM aurum.member_value_ledger
  WHERE period_start BETWEEN lookback_start AND as_of_date
) = 0 AS 'Ledger is not balanced to cent precision';
