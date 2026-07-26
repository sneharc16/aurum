"""Append auditable decision outputs to pre-created BigQuery tables."""

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

from warehouse.bq_schema import Field, required
from warehouse.load_to_bigquery import _bigquery_schema, _validate_identifier


DECISION_SCHEMAS: dict[str, tuple[Field, ...]] = {
    "nudge_queue": (
        required("queue_id", "STRING"),
        required("campaign_id", "STRING"),
        required("member_id", "STRING"),
        required("product_id", "STRING"),
        required("benefit_id", "STRING"),
        required("action_type", "STRING"),
        required("channel", "STRING"),
        required("queued_at", "TIMESTAMP"),
        Field("scheduled_ts", "TIMESTAMP"),
        required("queue_status", "STRING"),
        Field("measurement_group", "STRING"),
        required("predicted_uplift", "FLOAT64"),
        required("p_redeem", "FLOAT64"),
        required("remaining_cap_usd", "NUMERIC"),
        required("expected_spend_halo_usd", "NUMERIC"),
        required("predicted_churn_probability", "FLOAT64"),
        required("retention_weight", "FLOAT64"),
        required("fatigue_cost_usd", "NUMERIC"),
        required("eiv_usd", "NUMERIC"),
        required("model_version", "STRING"),
        required("rules_version", "STRING"),
        required("data_provenance", "STRING"),
    ),
    "bandit_posteriors": (
        required("channel", "STRING"),
        required("daypart", "STRING"),
        required("alpha", "FLOAT64"),
        required("beta", "FLOAT64"),
        required("posterior_mean_open_rate", "FLOAT64"),
        required("updated_at", "TIMESTAMP"),
    ),
    "campaign_measurements": (
        required("campaign_id", "STRING"),
        required("measured_at", "TIMESTAMP"),
        required("n_sent", "INT64"),
        required("n_holdout", "INT64"),
        required("incremental_redemption_rate", "FLOAT64"),
        required("redemption_rate_ci_low", "FLOAT64"),
        required("redemption_rate_ci_high", "FLOAT64"),
        required("redemption_p_value", "FLOAT64"),
        required("incremental_redemption_value_usd", "NUMERIC"),
        required("incremental_category_spend_usd", "NUMERIC"),
        required("incremental_discount_revenue_usd", "NUMERIC"),
        required("outreach_cost_usd", "NUMERIC"),
        required("measured_value_roi", "FLOAT64"),
        required("data_provenance", "STRING"),
    ),
    "value_fit_queue": (
        required("member_id", "STRING"),
        required("product_id", "STRING"),
        required("next_best_action", "STRING"),
        Field("recommended_product_id", "STRING"),
        required("rvr_12m", "FLOAT64"),
        required("predicted_churn_probability", "FLOAT64"),
        required("structural_forfeiture_12m_usd", "NUMERIC"),
        required("nba_reason", "STRING"),
        required("computed_at", "TIMESTAMP"),
        required("rules_version", "STRING"),
        required("data_provenance", "STRING"),
    ),
}


def write_decision_outputs(
    *,
    project: str,
    dataset: str,
    tables: Mapping[str, pd.DataFrame],
) -> dict[str, int]:
    """Append decision tables using explicit schemas and completed load jobs."""

    try:
        from google.cloud import bigquery
    except ImportError as exc:
        raise RuntimeError(
            "BigQuery support is optional. Install with: "
            "pip install -e '.[warehouse]'"
        ) from exc
    project = _validate_identifier(project, "project")
    dataset = _validate_identifier(dataset, "dataset")
    unknown = set(tables) - set(DECISION_SCHEMAS)
    if unknown:
        raise ValueError(f"Unknown decision tables: {sorted(unknown)}")

    client = bigquery.Client(project=project)
    counts: dict[str, int] = {}
    for table_name, frame in tables.items():
        fields = DECISION_SCHEMAS[table_name]
        columns = [field.name for field in fields]
        missing = set(columns) - set(frame.columns)
        if missing:
            raise ValueError(f"{table_name} is missing columns: {sorted(missing)}")
        job_config = bigquery.LoadJobConfig(
            schema=_bigquery_schema(fields),
            write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
        )
        client.load_table_from_dataframe(
            frame.loc[:, columns],
            f"{project}.{dataset}.{table_name}",
            job_config=job_config,
        ).result()
        counts[table_name] = len(frame)
    return counts
