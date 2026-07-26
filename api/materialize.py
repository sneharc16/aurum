"""Flatten serving snapshots and optionally load API documents to BigQuery."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Sequence

import pandas as pd

from api.seed import build_seed_store
from warehouse.bq_schema import Field, required
from warehouse.load_to_bigquery import (
    _bigquery_schema,
    _validate_identifier,
)

DOCUMENT_SCHEMA = (
    required("as_of_date", "DATE"),
    required("document_key", "STRING"),
    Field("member_id", "STRING"),
    Field("campaign_id", "STRING"),
    required("payload", "JSON"),
    required("computed_at", "TIMESTAMP"),
    required("data_provenance", "STRING"),
)


def flatten_store(store: dict[str, object]) -> pd.DataFrame:
    """Convert the repository snapshot into endpoint-keyed JSON documents."""

    rows: list[dict[str, object]] = []
    computed_at = datetime.now(UTC)
    portfolio = store["portfolio_breakage"]
    assert isinstance(portfolio, dict)
    as_of_date = pd.Timestamp(portfolio["as_of_date"]).date()

    def add(
        key: str,
        payload: object,
        *,
        member_id: str | None = None,
        campaign_id: str | None = None,
    ) -> None:
        rows.append(
            {
                "as_of_date": as_of_date,
                "document_key": key,
                "member_id": member_id,
                "campaign_id": campaign_id,
                "payload": json.dumps(payload, separators=(",", ":"), default=str),
                "computed_at": computed_at,
                "data_provenance": "SYNTHETIC",
            }
        )

    members = store["members"]
    assert isinstance(members, dict)
    for member_id, payload in members.items():
        assert isinstance(payload, dict)
        add(
            f"member/{member_id}/value-summary",
            payload["value_summary"],
            member_id=str(member_id),
        )
        add(
            f"member/{member_id}/unclaimed",
            payload["unclaimed"],
            member_id=str(member_id),
        )
        add(
            f"member/{member_id}/next-best-nudge",
            payload["next_best_nudge"],
            member_id=str(member_id),
        )
    add("portfolio/breakage", store["portfolio_breakage"])
    add("portfolio/churn-risk", store["churn_risk"])
    campaigns = store["campaigns"]
    assert isinstance(campaigns, dict)
    for campaign_id, payload in campaigns.items():
        add(
            f"campaign/{campaign_id}/uplift-report",
            payload,
            campaign_id=str(campaign_id),
        )
    add("simulation/roi-candidates", store["roi_candidates"])
    return pd.DataFrame(rows)


def load_documents(
    frame: pd.DataFrame,
    *,
    project: str,
    dataset: str = "aurum",
) -> int:
    try:
        from google.cloud import bigquery
    except ImportError as exc:
        raise RuntimeError(
            "Install BigQuery support with: pip install -e '.[warehouse]'"
        ) from exc
    project = _validate_identifier(project, "project")
    dataset = _validate_identifier(dataset, "dataset")
    client = bigquery.Client(project=project)
    config = bigquery.LoadJobConfig(
        schema=_bigquery_schema(DOCUMENT_SCHEMA),
        write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
    )
    client.load_table_from_dataframe(
        frame,
        f"{project}.{dataset}.api_serving_documents",
        job_config=config,
    ).result()
    return len(frame)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Optional serving-store JSON.")
    parser.add_argument("--output", type=Path, help="Write document rows to JSON.")
    parser.add_argument("--project", help="Load directly to this GCP project.")
    parser.add_argument("--dataset", default="aurum")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.input:
        store = json.loads(args.input.read_text(encoding="utf-8"))
    else:
        store = build_seed_store()
    frame = flatten_store(store)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            frame.to_json(orient="records", date_format="iso", indent=2) + "\n",
            encoding="utf-8",
        )
    if args.project:
        print(f"loaded {load_documents(frame, project=args.project, dataset=args.dataset)}")
    if not args.output and not args.project:
        print(frame[["document_key", "data_provenance"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
