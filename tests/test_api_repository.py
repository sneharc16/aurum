"""Framework-independent tests for API serving contracts and projections."""

from __future__ import annotations

import asyncio
import unittest

from pydantic import ValidationError

from api.materialize import flatten_store
from api.repository import JsonServingRepository
from api.schemas import (
    CampaignUpliftReport,
    ChurnRiskResponse,
    MemberSimulationRequest,
    NudgeRecommendation,
    PortfolioBreakageResponse,
    ROISimulationRequest,
    UnclaimedResponse,
    ValueSummary,
)
from api.seed import DEMO_CAMPAIGN_ID, DEMO_MEMBER_ID, build_seed_store
from api.service import project_portfolio_roi, simulate_member_value


class APIRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = build_seed_store()
        self.repository = JsonServingRepository(self.store)

    def test_seed_store_satisfies_every_response_contract(self) -> None:
        member = self.store["members"][DEMO_MEMBER_ID]
        ValueSummary.model_validate(member["value_summary"])
        UnclaimedResponse.model_validate(member["unclaimed"])
        NudgeRecommendation.model_validate(member["next_best_nudge"])
        PortfolioBreakageResponse.model_validate(self.store["portfolio_breakage"])
        ChurnRiskResponse.model_validate(self.store["churn_risk"])
        CampaignUpliftReport.model_validate(
            self.store["campaigns"][DEMO_CAMPAIGN_ID]
        )

    def test_repository_returns_isolated_snapshots(self) -> None:
        async def exercise() -> None:
            first = await self.repository.get_member_value_summary(DEMO_MEMBER_ID)
            second = await self.repository.get_member_value_summary(DEMO_MEMBER_ID)
            assert first is not None and second is not None
            first["realized_value_usd"] = 0.0
            self.assertEqual(second["realized_value_usd"], 546.0)
            self.assertIsNone(
                await self.repository.get_member_value_summary("UNKNOWN")
            )

        asyncio.run(exercise())

    def test_member_what_if_is_bounded_by_remaining_benefit(self) -> None:
        member = self.store["members"][DEMO_MEMBER_ID]
        summary = ValueSummary.model_validate(member["value_summary"])
        unclaimed = UnclaimedResponse.model_validate(member["unclaimed"])
        response = simulate_member_value(
            summary,
            unclaimed,
            MemberSimulationRequest(
                benefit_id="DINING",
                additional_realized_usd=500.0,
            ),
        )
        self.assertEqual(response.projected_realized_value_usd, 646.0)
        self.assertGreater(response.projected_rvr, response.current_rvr)

    def test_roi_projection_respects_frequency_caps(self) -> None:
        request = ROISimulationRequest(
            target_percent=25.0,
            max_nudges_per_week=2,
            max_nudges_per_30d=6,
        )
        response = project_portfolio_roi(
            self.store["roi_candidates"],
            request,
        )
        self.assertGreater(response.eligible_candidates, 0)
        self.assertGreater(response.selected_candidates, 0)
        self.assertLessEqual(
            response.selected_candidates,
            response.eligible_candidates,
        )
        self.assertGreater(
            response.projected_total_incremental_value_usd,
            response.projected_nudge_cost_usd,
        )

    def test_invalid_roi_contract_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            ROISimulationRequest(
                target_percent=0.0,
                max_nudges_per_week=2,
                max_nudges_per_30d=1,
            )

    def test_materialized_documents_are_unique_and_synthetic(self) -> None:
        documents = flatten_store(self.store)
        self.assertEqual(documents["document_key"].nunique(), len(documents))
        self.assertEqual(len(documents), 7)
        self.assertTrue(documents["data_provenance"].eq("SYNTHETIC").all())
        self.assertNotIn("true_individual_uplift", "".join(documents["payload"]))


if __name__ == "__main__":
    unittest.main()
