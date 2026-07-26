-- BigQuery Standard SQL
-- Greedy transaction matching with one-benefit-per-purchase precedence and
-- refund claw-backs capped by the original positive match.
DECLARE as_of_date DATE DEFAULT COALESCE(@as_of_date, CURRENT_DATE());
DECLARE lookback_start DATE DEFAULT DATE_SUB(as_of_date, INTERVAL 3 YEAR);

MERGE aurum.fact_redemptions AS target
USING (
  WITH open_accruals AS (
    SELECT
      accrual.*,
      catalog.eligible_mcc,
      catalog.eligible_merchants
    FROM aurum.fact_entitlement_accruals AS accrual
    JOIN aurum.dim_benefit_catalog AS catalog
      USING (product_id, benefit_id)
    WHERE accrual.period_start BETWEEN lookback_start AND as_of_date
      AND accrual.enrollment_flag
      AND catalog.benefit_type IN ('STATEMENT_CREDIT', 'FEE_CREDIT')
  ),
  eligible_purchases AS (
    SELECT
      txn.txn_id,
      txn.member_id,
      txn.event_ts,
      txn.txn_date,
      txn.mcc,
      txn.merchant_name,
      txn.amount_usd,
      accrual.product_id,
      accrual.benefit_id,
      accrual.period_start,
      accrual.period_end,
      accrual.entitled_amount_usd,
      ROW_NUMBER() OVER (
        PARTITION BY txn.txn_id
        ORDER BY
          accrual.period_end ASC,
          accrual.entitled_amount_usd ASC,
          accrual.benefit_id ASC
      ) AS benefit_precedence
    FROM aurum.fact_transactions AS txn
    JOIN open_accruals AS accrual
      ON accrual.member_id = txn.member_id
     AND txn.txn_date BETWEEN accrual.period_start AND accrual.period_end
     AND (
       txn.mcc IN UNNEST(accrual.eligible_mcc)
       OR txn.merchant_name IN UNNEST(accrual.eligible_merchants)
     )
    WHERE txn.txn_date BETWEEN lookback_start AND as_of_date
      AND txn.transaction_type = 'PURCHASE'
      AND txn.amount_usd > 0
  ),
  one_benefit_per_purchase AS (
    SELECT * EXCEPT (benefit_precedence)
    FROM eligible_purchases
    WHERE benefit_precedence = 1
  ),
  ordered_purchases AS (
    SELECT
      *,
      SUM(amount_usd) OVER (
        PARTITION BY member_id, benefit_id, period_start
        ORDER BY event_ts, txn_id
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
      ) AS cumulative_purchase_usd
    FROM one_benefit_per_purchase
  ),
  positive_matches AS (
    SELECT
      TO_HEX(
        SHA256(
          CONCAT(
            member_id, '|', benefit_id, '|', CAST(period_start AS STRING), '|', txn_id
          )
        )
      ) AS redemption_id,
      member_id,
      product_id,
      benefit_id,
      period_start,
      period_end,
      txn_id,
      ROUND(
        GREATEST(
          0,
          LEAST(
            amount_usd,
            entitled_amount_usd - (cumulative_purchase_usd - amount_usd)
          )
        ),
        2
      ) AS matched_amount_usd,
      event_ts AS matched_ts,
      'DETERMINISTIC_MATCH' AS data_provenance
    FROM ordered_purchases
    WHERE cumulative_purchase_usd - amount_usd < entitled_amount_usd
  ),
  refund_matches AS (
    SELECT
      TO_HEX(
        SHA256(
          CONCAT(
            purchase.member_id,
            '|',
            purchase.benefit_id,
            '|',
            CAST(purchase.period_start AS STRING),
            '|',
            refund.txn_id
          )
        )
      ) AS redemption_id,
      purchase.member_id,
      purchase.product_id,
      purchase.benefit_id,
      purchase.period_start,
      purchase.period_end,
      refund.txn_id,
      -ROUND(LEAST(ABS(refund.amount_usd), purchase.matched_amount_usd), 2)
        AS matched_amount_usd,
      refund.event_ts AS matched_ts,
      'DETERMINISTIC_REFUND_CLAWBACK' AS data_provenance
    FROM aurum.fact_transactions AS refund
    JOIN positive_matches AS purchase
      ON purchase.txn_id = refund.original_txn_id
     AND purchase.member_id = refund.member_id
    WHERE refund.txn_date BETWEEN lookback_start AND as_of_date
      AND refund.transaction_type = 'REFUND'
      AND refund.amount_usd < 0
  )
  SELECT * FROM positive_matches WHERE matched_amount_usd > 0
  UNION ALL
  SELECT * FROM refund_matches WHERE matched_amount_usd < 0
) AS source
ON target.redemption_id = source.redemption_id
AND DATE(target.matched_ts) BETWEEN lookback_start AND as_of_date
WHEN MATCHED THEN UPDATE SET
  target.matched_amount_usd = source.matched_amount_usd,
  target.matched_ts = source.matched_ts,
  target.data_provenance = source.data_provenance
WHEN NOT MATCHED THEN INSERT (
  redemption_id,
  member_id,
  product_id,
  benefit_id,
  period_start,
  period_end,
  txn_id,
  matched_amount_usd,
  matched_ts,
  data_provenance
) VALUES (
  source.redemption_id,
  source.member_id,
  source.product_id,
  source.benefit_id,
  source.period_start,
  source.period_end,
  source.txn_id,
  source.matched_amount_usd,
  source.matched_ts,
  source.data_provenance
);
