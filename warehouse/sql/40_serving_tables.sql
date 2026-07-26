-- BigQuery Standard SQL
-- Rebuild current serving snapshots from reconciled ledger data.
DECLARE as_of_date DATE DEFAULT COALESCE(@as_of_date, CURRENT_DATE());
DECLARE summary_month DATE DEFAULT DATE_TRUNC(as_of_date, MONTH);
DECLARE trailing_start DATE DEFAULT DATE_SUB(as_of_date, INTERVAL 1 YEAR);

MERGE aurum.member_period_summary AS target
USING (
  WITH member_value AS (
    SELECT
      member_id,
      product_id,
      ROUND(SUM(realized_amount_usd), 2) AS realized_value_12m_usd,
      ROUND(SUM(entitled_amount_usd), 2) AS entitled_value_12m_usd,
      ROUND(SUM(unrealized_amount_usd), 2) AS unrealized_value_12m_usd,
      ROUND(
        SUM(IF(state = 'FORFEITED_STRUCTURAL', unrealized_amount_usd, 0)),
        2
      ) AS structural_forfeiture_12m_usd,
      ROUND(
        SUM(IF(state IN ('FORFEITED_FULL', 'FORFEITED_PARTIAL'), unrealized_amount_usd, 0)),
        2
      ) AS behavioral_forfeiture_12m_usd
    FROM aurum.member_value_ledger
    WHERE period_start BETWEEN trailing_start AND as_of_date
    GROUP BY member_id, product_id
  ),
  source_rows AS (
    SELECT
      summary_month,
      member.member_id,
      member.product_id,
      product.annual_fee_usd,
      COALESCE(value.realized_value_12m_usd, 0) AS realized_value_12m_usd,
      COALESCE(value.entitled_value_12m_usd, 0) AS entitled_value_12m_usd,
      COALESCE(value.unrealized_value_12m_usd, 0) AS unrealized_value_12m_usd,
      SAFE_DIVIDE(
        COALESCE(value.realized_value_12m_usd, 0),
        product.annual_fee_usd
      ) AS rvr_12m,
      COALESCE(value.structural_forfeiture_12m_usd, 0)
        AS structural_forfeiture_12m_usd,
      COALESCE(value.behavioral_forfeiture_12m_usd, 0)
        AS behavioral_forfeiture_12m_usd,
      MOD(
        DATE_DIFF(
          DATE_ADD(
            DATE(EXTRACT(YEAR FROM as_of_date), member.anniversary_month, 1),
            INTERVAL IF(member.anniversary_month < EXTRACT(MONTH FROM as_of_date), 1, 0) YEAR
          ),
          as_of_date,
          DAY
        ) + 365,
        365
      ) AS days_to_anniversary,
      CURRENT_TIMESTAMP() AS computed_at
    FROM aurum.dim_member AS member
    JOIN aurum.dim_card_product AS product
      USING (product_id)
    LEFT JOIN member_value AS value
      USING (member_id, product_id)
  )
  SELECT * FROM source_rows
) AS source
ON target.summary_month = source.summary_month
AND target.member_id = source.member_id
AND target.summary_month = summary_month
WHEN MATCHED THEN UPDATE SET
  target.annual_fee_usd = source.annual_fee_usd,
  target.realized_value_12m_usd = source.realized_value_12m_usd,
  target.entitled_value_12m_usd = source.entitled_value_12m_usd,
  target.unrealized_value_12m_usd = source.unrealized_value_12m_usd,
  target.rvr_12m = source.rvr_12m,
  target.structural_forfeiture_12m_usd = source.structural_forfeiture_12m_usd,
  target.behavioral_forfeiture_12m_usd = source.behavioral_forfeiture_12m_usd,
  target.days_to_anniversary = source.days_to_anniversary,
  target.computed_at = source.computed_at
WHEN NOT MATCHED THEN INSERT ROW;

MERGE aurum.portfolio_breakage_daily AS target
USING (
  SELECT
    as_of_date,
    product_id,
    benefit_id,
    ROUND(SUM(entitled_amount_usd), 2) AS entitled_amount_usd,
    ROUND(SUM(realized_amount_usd), 2) AS realized_amount_usd,
    ROUND(SUM(IF(state = 'FORFEITED_STRUCTURAL', unrealized_amount_usd, 0)), 2)
      AS forfeited_structural_usd,
    ROUND(
      SUM(IF(state IN ('FORFEITED_FULL', 'FORFEITED_PARTIAL'), unrealized_amount_usd, 0)),
      2
    ) AS forfeited_behavioral_usd,
    ROUND(SUM(IF(state = 'AT_RISK', unrealized_amount_usd, 0)), 2)
      AS at_risk_amount_usd,
    SAFE_DIVIDE(
      SUM(unrealized_amount_usd),
      NULLIF(SUM(entitled_amount_usd), 0)
    ) AS breakage_rate,
    CURRENT_TIMESTAMP() AS computed_at
  FROM aurum.member_value_ledger
  WHERE period_start BETWEEN trailing_start AND as_of_date
  GROUP BY product_id, benefit_id
) AS source
ON target.as_of_date = source.as_of_date
AND target.product_id = source.product_id
AND target.benefit_id = source.benefit_id
AND target.as_of_date = as_of_date
WHEN MATCHED THEN UPDATE SET
  target.entitled_amount_usd = source.entitled_amount_usd,
  target.realized_amount_usd = source.realized_amount_usd,
  target.forfeited_structural_usd = source.forfeited_structural_usd,
  target.forfeited_behavioral_usd = source.forfeited_behavioral_usd,
  target.at_risk_amount_usd = source.at_risk_amount_usd,
  target.breakage_rate = source.breakage_rate,
  target.computed_at = source.computed_at
WHEN NOT MATCHED THEN INSERT ROW;
