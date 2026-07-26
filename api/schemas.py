"""Pydantic v2 request and response contracts for every public endpoint."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Money = Annotated[float, Field(ge=0.0)]
Probability = Annotated[float, Field(ge=0.0, le=1.0)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Provenance(StrictModel):
    all_data_is_synthetic: Literal[True] = True
    data_as_of: date
    disclaimer: str = (
        "Synthetic demonstration data; no real card-member information."
    )


class BenefitValue(StrictModel):
    benefit_id: str
    benefit_name: str
    benefit_type: str
    realized_value_usd: Money
    unrealized_value_usd: Money


class ProtectionCoverage(StrictModel):
    benefit_id: str
    coverage_name: str
    expected_value_usd: Money
    covered_until: date
    description: str


class ValueSummary(StrictModel):
    member_id: str
    display_name: str
    product_id: str
    product_name: str
    annual_fee_usd: Money
    realized_value_usd: Money
    unrealized_value_usd: Money
    entitled_value_usd: Money
    rvr: Annotated[float, Field(ge=0.0)]
    fee_recovery_percent: Annotated[float, Field(ge=0.0)]
    break_even_gap_usd: Money
    days_to_anniversary: Annotated[int, Field(ge=0)]
    realized_breakdown: list[BenefitValue]
    protections: list[ProtectionCoverage]
    next_best_action: Literal[
        "DOWNGRADE_SAVE",
        "UPGRADE_OFFER",
        "ENROLL_NOW",
        "NUDGE",
    ]
    provenance: Provenance


class UnclaimedBenefit(StrictModel):
    benefit_id: str
    benefit_name: str
    benefit_type: str
    remaining_value_usd: Money
    expected_forfeiture_usd: Money
    expiry_date: date
    days_to_expiry: Annotated[int, Field(ge=0)]
    p_redeem: Probability
    ledger_state: str
    enrollment_required: bool
    enrolled: bool
    how_to_use: str
    cta_label: str
    deep_link: str


class UnclaimedResponse(StrictModel):
    member_id: str
    total_unclaimed_usd: Money
    benefits: list[UnclaimedBenefit]
    provenance: Provenance


class NudgeRecommendation(StrictModel):
    queue_id: str
    member_id: str
    benefit_id: str
    action_type: str
    channel: str
    title: str
    message: str
    rationale: str
    predicted_uplift: Annotated[float, Field(ge=0.0, le=1.0)]
    expected_incremental_value_usd: Money
    scheduled_for: datetime
    model_version: str
    rules_version: str
    provenance: Provenance


class MemberSimulationRequest(StrictModel):
    benefit_id: str
    additional_realized_usd: Money


class MemberSimulationResponse(StrictModel):
    member_id: str
    benefit_id: str
    current_realized_value_usd: Money
    projected_realized_value_usd: Money
    current_rvr: Annotated[float, Field(ge=0.0)]
    projected_rvr: Annotated[float, Field(ge=0.0)]
    rvr_change: float
    remaining_break_even_gap_usd: Money
    crosses_break_even: bool
    provenance: Provenance


class BreakageWaterfall(StrictModel):
    entitled_usd: Money
    redeemed_usd: Money
    forfeited_structural_usd: Money
    forfeited_behavioral_usd: Money
    at_risk_usd: Money


class BreakageBenefitRow(StrictModel):
    benefit_id: str
    benefit_name: str
    entitled_usd: Money
    redeemed_usd: Money
    forfeited_structural_usd: Money
    forfeited_behavioral_usd: Money
    at_risk_usd: Money
    breakage_rate: Probability
    portfolio_verdict: Literal["EARNING ITS PLACE", "REDESIGN", "REVIEW"]
    benefit_roi: Annotated[float, Field(ge=0.0)]


class TrendPoint(StrictModel):
    as_of_date: date
    breakage_rate: Probability
    at_risk_usd: Money


class PortfolioBreakageResponse(StrictModel):
    as_of_date: date
    waterfall: BreakageWaterfall
    benefits: list[BreakageBenefitRow]
    trend: list[TrendPoint]
    money_burning_this_week_usd: Money
    provenance: Provenance


class ChurnRiskCell(StrictModel):
    rvr_band: str
    days_to_anniversary_band: str
    members: Annotated[int, Field(ge=0)]
    mean_churn_probability: Probability
    mean_unrealized_value_usd: Money


class ChurnRiskResponse(StrictModel):
    as_of_date: date
    portfolio_churn_probability: Probability
    cells: list[ChurnRiskCell]
    top_driver: str
    model_version: str
    provenance: Provenance


class QiniPoint(StrictModel):
    population_fraction: Annotated[float, Field(ge=0.0, le=1.0)]
    model_incremental_responders: float
    random_incremental_responders: float


class CampaignUpliftReport(StrictModel):
    campaign_id: str
    campaign_name: str
    measured_at: datetime
    n_sent: Annotated[int, Field(ge=0)]
    n_holdout: Annotated[int, Field(ge=0)]
    qini_coefficient: float
    auuc: float
    uplift_at_10pct: float
    uplift_at_20pct: float
    uplift_at_30pct: float
    qini_points: list[QiniPoint]
    incremental_redemption_value_usd: float
    incremental_redemption_ci_low_usd: float
    incremental_redemption_ci_high_usd: float
    incremental_category_spend_usd: float
    incremental_spend_ci_low_usd: float
    incremental_spend_ci_high_usd: float
    incremental_discount_revenue_usd: float
    redemption_p_value: Probability
    measured_value_roi: float
    model_version: str
    provenance: Provenance


class ROISimulationRequest(StrictModel):
    target_percent: Annotated[float, Field(gt=0.0, le=100.0)] = 20.0
    churn_multiplier: Annotated[float, Field(ge=0.0, le=10.0)] = 2.0
    max_nudges_per_week: Annotated[int, Field(ge=1, le=2)] = 2
    max_nudges_per_30d: Annotated[int, Field(ge=1, le=6)] = 6
    issuer_take_rate: Annotated[float, Field(ge=0.0, le=0.10)] = 0.023
    cost_per_nudge_usd: Annotated[float, Field(ge=0.0, le=10.0)] = 0.40

    @field_validator("max_nudges_per_30d")
    @classmethod
    def validate_monthly_cap(cls, value: int, info: object) -> int:
        data = getattr(info, "data", {})
        weekly = data.get("max_nudges_per_week", 2)
        if value < weekly:
            raise ValueError("30-day cap cannot be below weekly cap")
        return value


class ROISimulationResponse(StrictModel):
    eligible_candidates: Annotated[int, Field(ge=0)]
    selected_candidates: Annotated[int, Field(ge=0)]
    target_percent: Annotated[float, Field(gt=0.0, le=100.0)]
    projected_incremental_redemptions: Annotated[float, Field(ge=0.0)]
    projected_incremental_member_value_usd: float
    projected_incremental_discount_revenue_usd: float
    projected_total_incremental_value_usd: float
    projected_value_ci_low_usd: float
    projected_value_ci_high_usd: float
    projected_nudge_cost_usd: Money
    projected_roi: float
    assumptions: dict[str, float | int]
    provenance: Provenance


class HealthResponse(StrictModel):
    status: Literal["ok"]
    service: Literal["aurum-api"]
    repository: str
    all_data_is_synthetic: Literal[True] = True


class ErrorDetail(StrictModel):
    code: str
    message: str
    request_id: str
    details: list[dict[str, object]] | None = None


class ErrorEnvelope(StrictModel):
    error: ErrorDetail
