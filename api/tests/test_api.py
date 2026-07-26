"""HTTP contract tests executed when FastAPI test extras are installed."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")

from api.app import create_app
from api.repository import JsonServingRepository
from api.seed import DEMO_CAMPAIGN_ID, DEMO_MEMBER_ID, build_seed_store


@pytest.fixture
def app():
    return create_app(JsonServingRepository(build_seed_store()))


@pytest.mark.asyncio
async def test_member_and_issuer_endpoints(app) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        paths = [
            f"/v1/members/{DEMO_MEMBER_ID}/value-summary",
            f"/v1/members/{DEMO_MEMBER_ID}/unclaimed",
            f"/v1/members/{DEMO_MEMBER_ID}/nudges/next-best",
            "/v1/portfolio/breakage",
            "/v1/portfolio/churn-risk",
            f"/v1/campaigns/{DEMO_CAMPAIGN_ID}/uplift-report",
        ]
        for path in paths:
            response = await client.get(path)
            assert response.status_code == 200, response.text
            assert response.json()["provenance"]["all_data_is_synthetic"] is True
            assert float(response.headers["X-Response-Time-Ms"]) >= 0.0
        simulation = await client.post(
            f"/v1/members/{DEMO_MEMBER_ID}/simulate",
            json={"benefit_id": "DINING", "additional_realized_usd": 100},
        )
        assert simulation.status_code == 200
        assert simulation.json()["projected_rvr"] > simulation.json()["current_rvr"]
        roi = await client.post(
            "/v1/simulate/roi",
            json={"target_percent": 20, "churn_multiplier": 2},
        )
        assert roi.status_code == 200
        assert roi.json()["selected_candidates"] > 0


@pytest.mark.asyncio
async def test_structured_not_found_and_validation_errors(app) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        missing = await client.get("/v1/members/UNKNOWN/value-summary")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "MEMBER_NOT_FOUND"
        invalid = await client.post(
            "/v1/simulate/roi",
            json={"target_percent": 0},
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"
