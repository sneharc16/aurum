"""Async BigQuery document repository with mandatory partition pruning."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from warehouse.load_to_bigquery import _validate_identifier


class BigQueryServingRepository:
    """Read pre-materialized API documents; perform no request-time ledger math."""

    def __init__(
        self,
        *,
        project: str,
        dataset: str = "aurum",
        lookback_days: int = 7,
    ) -> None:
        try:
            from google.cloud import bigquery
        except ImportError as exc:
            raise RuntimeError(
                "Install BigQuery support with: pip install -e '.[warehouse]'"
            ) from exc
        if lookback_days < 1 or lookback_days > 31:
            raise ValueError("lookback_days must be in [1, 31]")
        self.project = _validate_identifier(project, "project")
        self.dataset = _validate_identifier(dataset, "dataset")
        self.lookback_days = lookback_days
        self._bigquery = bigquery
        self._client = bigquery.Client(project=self.project)
        self.name = f"bigquery:{self.project}.{self.dataset}"

    def _read_document_sync(self, key: str) -> object | None:
        table = f"`{self.project}.{self.dataset}.api_serving_documents`"
        query = f"""
        SELECT TO_JSON_STRING(payload) AS payload_json
        FROM {table}
        WHERE as_of_date BETWEEN DATE_SUB(CURRENT_DATE(), INTERVAL @lookback DAY)
          AND CURRENT_DATE()
          AND document_key = @document_key
        ORDER BY as_of_date DESC, computed_at DESC
        LIMIT 1
        """
        config = self._bigquery.QueryJobConfig(
            query_parameters=[
                self._bigquery.ScalarQueryParameter(
                    "lookback",
                    "INT64",
                    self.lookback_days,
                ),
                self._bigquery.ScalarQueryParameter(
                    "document_key",
                    "STRING",
                    key,
                ),
            ]
        )
        rows = list(self._client.query(query, job_config=config).result())
        return json.loads(rows[0]["payload_json"]) if rows else None

    async def _read_document(self, key: str) -> object | None:
        return await asyncio.to_thread(self._read_document_sync, key)

    async def get_member_value_summary(self, member_id: str) -> dict[str, object] | None:
        value = await self._read_document(f"member/{member_id}/value-summary")
        return value if isinstance(value, dict) else None

    async def get_member_unclaimed(self, member_id: str) -> dict[str, object] | None:
        value = await self._read_document(f"member/{member_id}/unclaimed")
        return value if isinstance(value, dict) else None

    async def get_next_best_nudge(self, member_id: str) -> dict[str, object] | None:
        value = await self._read_document(f"member/{member_id}/next-best-nudge")
        return value if isinstance(value, dict) else None

    async def get_portfolio_breakage(self) -> dict[str, object]:
        value = await self._read_document("portfolio/breakage")
        if not isinstance(value, dict):
            raise RuntimeError("Portfolio breakage serving document is missing")
        return value

    async def get_churn_risk(self) -> dict[str, object]:
        value = await self._read_document("portfolio/churn-risk")
        if not isinstance(value, dict):
            raise RuntimeError("Portfolio churn serving document is missing")
        return value

    async def get_campaign_report(self, campaign_id: str) -> dict[str, object] | None:
        value = await self._read_document(
            f"campaign/{campaign_id}/uplift-report"
        )
        return value if isinstance(value, dict) else None

    async def get_roi_candidates(self) -> list[dict[str, object]]:
        value = await self._read_document("simulation/roi-candidates")
        if not isinstance(value, list):
            raise RuntimeError("ROI candidate serving document is missing")
        return [row for row in value if isinstance(row, dict)]
