"""Application services over already-scored serving candidates."""

from __future__ import annotations

import math
from datetime import date

from api.schemas import (
    MemberSimulationRequest,
    MemberSimulationResponse,
    Provenance,
    ROISimulationRequest,
    ROISimulationResponse,
    UnclaimedResponse,
    ValueSummary,
)


def provenance_for(summary: ValueSummary) -> Provenance:
    return Provenance(
        all_data_is_synthetic=True,
        data_as_of=summary.provenance.data_as_of,
    )


def simulate_member_value(
    summary: ValueSummary,
    unclaimed: UnclaimedResponse,
    request: MemberSimulationRequest,
) -> MemberSimulationResponse:
    benefit = next(
        (
            row
            for row in unclaimed.benefits
            if row.benefit_id == request.benefit_id
        ),
        None,
    )
    if benefit is None:
        raise ValueError("Benefit is not currently unclaimed for this member")
    realized_increment = min(
        request.additional_realized_usd,
        benefit.remaining_value_usd,
    )
    projected = summary.realized_value_usd + realized_increment
    projected_rvr = projected / summary.annual_fee_usd
    current_gap = max(0.0, summary.annual_fee_usd - summary.realized_value_usd)
    projected_gap = max(0.0, current_gap - realized_increment)
    return MemberSimulationResponse(
        member_id=summary.member_id,
        benefit_id=request.benefit_id,
        current_realized_value_usd=summary.realized_value_usd,
        projected_realized_value_usd=round(projected, 2),
        current_rvr=summary.rvr,
        projected_rvr=round(projected_rvr, 4),
        rvr_change=round(projected_rvr - summary.rvr, 4),
        remaining_break_even_gap_usd=round(projected_gap, 2),
        crosses_break_even=projected >= summary.annual_fee_usd,
        provenance=provenance_for(summary),
    )


def project_portfolio_roi(
    candidates: list[dict[str, object]],
    request: ROISimulationRequest,
    *,
    as_of_date: date = date(2026, 6, 30),
) -> ROISimulationResponse:
    eligible = [
        row
        for row in candidates
        if float(row["predicted_uplift"]) > 0.0
        and int(row["nudges_sent_7d"]) < request.max_nudges_per_week
        and int(row["nudges_sent_30d"]) < request.max_nudges_per_30d
    ]
    ranked = sorted(
        eligible,
        key=lambda row: (
            float(row["predicted_uplift"])
            * float(row["remaining_cap_usd"])
        ),
        reverse=True,
    )
    selected_count = min(
        len(ranked),
        max(1, math.ceil(len(ranked) * request.target_percent / 100.0)),
    ) if ranked else 0
    selected = ranked[:selected_count]

    member_value = 0.0
    discount_revenue = 0.0
    incremental_redemptions = 0.0
    variance = 0.0
    for row in selected:
        uplift = float(row["predicted_uplift"])
        remaining = float(row["remaining_cap_usd"])
        halo = float(row["expected_spend_halo_usd"])
        churn = float(row["predicted_churn_probability"])
        rvr = float(row["rvr_12m"])
        weight = 1.0 + request.churn_multiplier * churn * float(rvr < 1.0)
        candidate_value = uplift * (
            remaining + request.issuer_take_rate * halo
        ) * weight
        member_value += uplift * remaining * weight
        discount_revenue += uplift * request.issuer_take_rate * halo * weight
        incremental_redemptions += uplift
        standard_error = float(row.get("uplift_std_error", 0.03))
        variance += (
            standard_error
            * (remaining + request.issuer_take_rate * halo)
            * weight
        ) ** 2
    total_value = member_value + discount_revenue
    margin = 1.96 * math.sqrt(variance)
    cost = selected_count * request.cost_per_nudge_usd
    roi = (total_value - cost) / cost if cost > 0.0 else 0.0
    return ROISimulationResponse(
        eligible_candidates=len(eligible),
        selected_candidates=selected_count,
        target_percent=request.target_percent,
        projected_incremental_redemptions=round(incremental_redemptions, 2),
        projected_incremental_member_value_usd=round(member_value, 2),
        projected_incremental_discount_revenue_usd=round(discount_revenue, 2),
        projected_total_incremental_value_usd=round(total_value, 2),
        projected_value_ci_low_usd=round(total_value - margin, 2),
        projected_value_ci_high_usd=round(total_value + margin, 2),
        projected_nudge_cost_usd=round(cost, 2),
        projected_roi=round(roi, 3),
        assumptions={
            "churn_multiplier": request.churn_multiplier,
            "max_nudges_per_week": request.max_nudges_per_week,
            "max_nudges_per_30d": request.max_nudges_per_30d,
            "issuer_take_rate": request.issuer_take_rate,
            "cost_per_nudge_usd": request.cost_per_nudge_usd,
        },
        provenance=Provenance(data_as_of=as_of_date),
    )
