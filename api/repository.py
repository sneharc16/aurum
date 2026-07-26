"""Async read-only repositories over pre-materialized serving records."""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
from typing import Protocol

from api.seed import build_seed_store


class ServingRepository(Protocol):
    name: str

    async def get_member_value_summary(self, member_id: str) -> dict[str, object] | None: ...

    async def get_member_unclaimed(self, member_id: str) -> dict[str, object] | None: ...

    async def get_next_best_nudge(self, member_id: str) -> dict[str, object] | None: ...

    async def get_portfolio_breakage(self) -> dict[str, object]: ...

    async def get_churn_risk(self) -> dict[str, object]: ...

    async def get_campaign_report(self, campaign_id: str) -> dict[str, object] | None: ...

    async def get_roi_candidates(self) -> list[dict[str, object]]: ...


class JsonServingRepository:
    """Credential-free repository with the same contract as cloud serving."""

    def __init__(self, store: dict[str, object] | None = None) -> None:
        self._store = store or build_seed_store()
        self.name = str(self._store.get("repository_name", "json"))

    @classmethod
    def from_path(cls, path: Path) -> JsonServingRepository:
        return cls(json.loads(path.read_text(encoding="utf-8")))

    async def _copy(self, value: object) -> object:
        await asyncio.sleep(0)
        return copy.deepcopy(value)

    async def get_member_value_summary(self, member_id: str) -> dict[str, object] | None:
        members = self._store["members"]
        assert isinstance(members, dict)
        member = members.get(member_id)
        if not isinstance(member, dict):
            return None
        return await self._copy(member["value_summary"])  # type: ignore[return-value]

    async def get_member_unclaimed(self, member_id: str) -> dict[str, object] | None:
        members = self._store["members"]
        assert isinstance(members, dict)
        member = members.get(member_id)
        if not isinstance(member, dict):
            return None
        return await self._copy(member["unclaimed"])  # type: ignore[return-value]

    async def get_next_best_nudge(self, member_id: str) -> dict[str, object] | None:
        members = self._store["members"]
        assert isinstance(members, dict)
        member = members.get(member_id)
        if not isinstance(member, dict):
            return None
        return await self._copy(member["next_best_nudge"])  # type: ignore[return-value]

    async def get_portfolio_breakage(self) -> dict[str, object]:
        return await self._copy(self._store["portfolio_breakage"])  # type: ignore[return-value]

    async def get_churn_risk(self) -> dict[str, object]:
        return await self._copy(self._store["churn_risk"])  # type: ignore[return-value]

    async def get_campaign_report(self, campaign_id: str) -> dict[str, object] | None:
        campaigns = self._store["campaigns"]
        assert isinstance(campaigns, dict)
        value = campaigns.get(campaign_id)
        return await self._copy(value) if isinstance(value, dict) else None  # type: ignore[return-value]

    async def get_roi_candidates(self) -> list[dict[str, object]]:
        return await self._copy(self._store["roi_candidates"])  # type: ignore[return-value]
