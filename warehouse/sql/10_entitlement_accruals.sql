-- BigQuery Standard SQL
-- Idempotently materialize contractual benefit periods as of a supplied date.
-- Pass @as_of_date as a DATE query parameter; NULL uses CURRENT_DATE().
DECLARE as_of_date DATE DEFAULT COALESCE(@as_of_date, CURRENT_DATE());

MERGE aurum.fact_entitlement_accruals AS target
USING (
  WITH eligible_rules AS (
    SELECT
      h.member_id,
      h.product_id,
      h.active_from,
      COALESCE(h.active_to, as_of_date) AS active_to,
      b.*
    FROM aurum.fact_card_holdings AS h
    JOIN aurum.dim_benefit_catalog AS b
      ON b.product_id = h.product_id
     AND b.effective_from <= COALESCE(h.active_to, as_of_date)
     AND COALESCE(b.effective_to, DATE '9999-12-31') >= h.active_from
    WHERE h.active_from BETWEEN DATE_SUB(as_of_date, INTERVAL 10 YEAR) AND as_of_date
      AND h.status IN ('ACTIVE', 'CLOSED')
      AND b.cadence != 'PER_EVENT'
  ),
  calendar_period_starts AS (
    SELECT rules.*, period_start
    FROM eligible_rules AS rules,
    UNNEST(
      GENERATE_DATE_ARRAY(
        DATE_TRUNC(GREATEST(rules.active_from, rules.effective_from), MONTH),
        LEAST(rules.active_to, as_of_date),
        INTERVAL 1 MONTH
      )
    ) AS period_start
    WHERE rules.cadence = 'MONTHLY'

    UNION ALL

    SELECT rules.*, period_start
    FROM eligible_rules AS rules,
    UNNEST(
      GENERATE_DATE_ARRAY(
        DATE_TRUNC(GREATEST(rules.active_from, rules.effective_from), QUARTER),
        LEAST(rules.active_to, as_of_date),
        INTERVAL 3 MONTH
      )
    ) AS period_start
    WHERE rules.cadence = 'QUARTERLY'

    UNION ALL

    SELECT rules.*, period_start
    FROM eligible_rules AS rules,
    UNNEST(
      GENERATE_DATE_ARRAY(
        CASE
          WHEN EXTRACT(MONTH FROM GREATEST(rules.active_from, rules.effective_from)) <= 6
            THEN DATE(EXTRACT(YEAR FROM GREATEST(rules.active_from, rules.effective_from)), 1, 1)
          ELSE DATE(EXTRACT(YEAR FROM GREATEST(rules.active_from, rules.effective_from)), 7, 1)
        END,
        LEAST(rules.active_to, as_of_date),
        INTERVAL 6 MONTH
      )
    ) AS period_start
    WHERE rules.cadence = 'SEMI_ANNUAL'

    UNION ALL

    SELECT rules.*, period_start
    FROM eligible_rules AS rules,
    UNNEST(
      GENERATE_DATE_ARRAY(
        DATE_TRUNC(GREATEST(rules.active_from, rules.effective_from), YEAR),
        LEAST(rules.active_to, as_of_date),
        INTERVAL 1 YEAR
      )
    ) AS period_start
    WHERE rules.cadence = 'ANNUAL_CALENDAR'
  ),
  membership_period_starts AS (
    SELECT
      rules.*,
      DATE_ADD(
        rules.active_from,
        INTERVAL membership_year YEAR
      ) AS period_start
    FROM eligible_rules AS rules,
    UNNEST(
      GENERATE_ARRAY(
        0,
        GREATEST(0, DATE_DIFF(LEAST(rules.active_to, as_of_date), rules.active_from, YEAR) + 1)
      )
    ) AS membership_year
    WHERE rules.cadence = 'ANNUAL_MEMBERSHIP'
  ),
  all_period_starts AS (
    SELECT * FROM calendar_period_starts
    UNION ALL
    SELECT * FROM membership_period_starts
  ),
  periods AS (
    SELECT
      *,
      CASE cadence
        WHEN 'MONTHLY' THEN LAST_DAY(period_start, MONTH)
        WHEN 'QUARTERLY' THEN LAST_DAY(DATE_ADD(period_start, INTERVAL 2 MONTH), MONTH)
        WHEN 'SEMI_ANNUAL' THEN LAST_DAY(DATE_ADD(period_start, INTERVAL 5 MONTH), MONTH)
        WHEN 'ANNUAL_CALENDAR' THEN LAST_DAY(period_start, YEAR)
        WHEN 'ANNUAL_MEMBERSHIP'
          THEN DATE_SUB(DATE_ADD(period_start, INTERVAL 1 YEAR), INTERVAL 1 DAY)
      END AS period_end
    FROM all_period_starts
    WHERE period_start <= as_of_date
  ),
  latest_enrollment AS (
    SELECT
      member_id,
      product_id,
      benefit_id,
      enrollment_status,
      enrolled_ts
    FROM aurum.fact_benefit_enrollments
    QUALIFY ROW_NUMBER() OVER (
      PARTITION BY member_id, product_id, benefit_id
      ORDER BY enrolled_ts DESC NULLS LAST
    ) = 1
  ),
  valued AS (
    SELECT
      periods.*,
      CASE
        WHEN NOT enrollment_required THEN TRUE
        ELSE COALESCE(enrollment_status = 'ENROLLED', FALSE)
      END AS enrollment_flag,
      CASE
        WHEN benefit_type = 'LOUNGE'
          THEN COALESCE(period_cap_usd, 0) * COALESCE(market_proxy_usd, 0)
        WHEN cadence = 'MONTHLY'
          AND EXTRACT(MONTH FROM period_start) = 12
          AND december_cap_usd IS NOT NULL
          THEN december_cap_usd
        ELSE COALESCE(period_cap_usd, 0)
      END AS unprorated_cap_usd
    FROM periods
    LEFT JOIN latest_enrollment
      USING (member_id, product_id, benefit_id)
    WHERE period_end >= active_from
      AND period_start <= active_to
  ),
  source_rows AS (
    SELECT
      TO_HEX(
        SHA256(
          CONCAT(member_id, '|', product_id, '|', benefit_id, '|', CAST(period_start AS STRING))
        )
      ) AS entitlement_id,
      member_id,
      product_id,
      benefit_id,
      period_start,
      period_end,
      ROUND(
        unprorated_cap_usd
        * SAFE_DIVIDE(
            DATE_DIFF(LEAST(period_end, active_to), GREATEST(period_start, active_from), DAY) + 1,
            DATE_DIFF(period_end, period_start, DAY) + 1
          ),
        2
      ) AS entitled_amount_usd,
      enrollment_flag,
      rules_version,
      CURRENT_TIMESTAMP() AS computed_at
    FROM valued
    WHERE GREATEST(period_start, active_from) <= LEAST(period_end, active_to)
  )
  SELECT * FROM source_rows
) AS source
ON target.member_id = source.member_id
AND target.benefit_id = source.benefit_id
AND target.period_start = source.period_start
AND target.period_start >= DATE_SUB(as_of_date, INTERVAL 10 YEAR)
WHEN MATCHED THEN UPDATE SET
  target.product_id = source.product_id,
  target.period_end = source.period_end,
  target.entitled_amount_usd = source.entitled_amount_usd,
  target.enrollment_flag = source.enrollment_flag,
  target.rules_version = source.rules_version,
  target.computed_at = source.computed_at
WHEN NOT MATCHED THEN INSERT (
  entitlement_id,
  member_id,
  product_id,
  benefit_id,
  period_start,
  period_end,
  entitled_amount_usd,
  enrollment_flag,
  rules_version,
  computed_at
) VALUES (
  source.entitlement_id,
  source.member_id,
  source.product_id,
  source.benefit_id,
  source.period_start,
  source.period_end,
  source.entitled_amount_usd,
  source.enrollment_flag,
  source.rules_version,
  source.computed_at
);
