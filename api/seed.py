"""Deterministic pre-materialized serving data for credential-free demos."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone


DEMO_MEMBER_ID = "M00000427"
DEMO_CAMPAIGN_ID = "CMP-202606-DINING"
AS_OF_DATE = date(2026, 6, 30)


def _provenance() -> dict[str, object]:
    return {
        "all_data_is_synthetic": True,
        "data_as_of": AS_OF_DATE.isoformat(),
        "disclaimer": "Synthetic demonstration data; no real card-member information.",
    }


def build_seed_store() -> dict[str, object]:
    """Return a complete serving snapshot; no request-time ledger math."""

    provenance = _provenance()
    member_summary = {
        "member_id": DEMO_MEMBER_ID,
        "display_name": "Priya · synthetic member",
        "product_id": "PLAT",
        "product_name": "Platinum-tier",
        "annual_fee_usd": 895.0,
        "realized_value_usd": 546.0,
        "unrealized_value_usd": 283.0,
        "entitled_value_usd": 829.0,
        "rvr": 0.61,
        "fee_recovery_percent": 61.0,
        "break_even_gap_usd": 349.0,
        "days_to_anniversary": 74,
        "realized_breakdown": [
            {
                "benefit_id": "LOUNGE",
                "benefit_name": "Airport lounge access",
                "benefit_type": "LOUNGE",
                "realized_value_usd": 250.0,
                "unrealized_value_usd": 50.0,
            },
            {
                "benefit_id": "AIR_CREDIT",
                "benefit_name": "Airline incidental credit",
                "benefit_type": "STATEMENT_CREDIT",
                "realized_value_usd": 146.0,
                "unrealized_value_usd": 54.0,
            },
            {
                "benefit_id": "DIGITAL_ENT",
                "benefit_name": "Digital entertainment credit",
                "benefit_type": "STATEMENT_CREDIT",
                "realized_value_usd": 100.0,
                "unrealized_value_usd": 25.0,
            },
            {
                "benefit_id": "PURCH_PROT",
                "benefit_name": "Embedded protections",
                "benefit_type": "PROTECTION",
                "realized_value_usd": 50.0,
                "unrealized_value_usd": 154.0,
            },
        ],
        "protections": [
            {
                "benefit_id": "PURCH_PROT",
                "coverage_name": "Purchase protection",
                "expected_value_usd": 118.0,
                "covered_until": "2026-09-18",
                "description": "Eligible electronics and retail purchases, subject to terms.",
            },
            {
                "benefit_id": "RET_PROT",
                "coverage_name": "Return protection",
                "expected_value_usd": 62.0,
                "covered_until": "2026-09-18",
                "description": "Eligible merchant-declined returns, subject to terms.",
            },
            {
                "benefit_id": "TRIP_DELAY",
                "coverage_name": "Trip-delay protection",
                "expected_value_usd": 24.0,
                "covered_until": "2026-12-31",
                "description": "Eligible itineraries purchased on card, subject to terms.",
            },
        ],
        "next_best_action": "NUDGE",
        "provenance": provenance,
    }
    unclaimed = {
        "member_id": DEMO_MEMBER_ID,
        "total_unclaimed_usd": 283.0,
        "benefits": [
            {
                "benefit_id": "DINING",
                "benefit_name": "Quarterly dining credit",
                "benefit_type": "STATEMENT_CREDIT",
                "remaining_value_usd": 100.0,
                "expected_forfeiture_usd": 76.0,
                "expiry_date": "2026-07-06",
                "days_to_expiry": 6,
                "p_redeem": 0.24,
                "ledger_state": "AT_RISK",
                "enrollment_required": True,
                "enrolled": True,
                "how_to_use": "Pay at an eligible dining partner with this card.",
                "cta_label": "See eligible dining",
                "deep_link": "/benefits/dining",
            },
            {
                "benefit_id": "HOTEL_CREDIT",
                "benefit_name": "Prepaid hotel credit",
                "benefit_type": "STATEMENT_CREDIT",
                "remaining_value_usd": 150.0,
                "expected_forfeiture_usd": 96.0,
                "expiry_date": "2026-07-16",
                "days_to_expiry": 16,
                "p_redeem": 0.36,
                "ledger_state": "AT_RISK",
                "enrollment_required": False,
                "enrolled": True,
                "how_to_use": "Book an eligible prepaid hotel through the travel portal.",
                "cta_label": "Explore hotels",
                "deep_link": "/travel/hotels",
            },
            {
                "benefit_id": "DIGITAL_ENT",
                "benefit_name": "Digital entertainment credit",
                "benefit_type": "STATEMENT_CREDIT",
                "remaining_value_usd": 25.0,
                "expected_forfeiture_usd": 19.0,
                "expiry_date": "2026-07-06",
                "days_to_expiry": 6,
                "p_redeem": 0.24,
                "ledger_state": "AT_RISK",
                "enrollment_required": True,
                "enrolled": True,
                "how_to_use": "Use this card for an eligible digital subscription.",
                "cta_label": "View subscriptions",
                "deep_link": "/benefits/digital-entertainment",
            },
            {
                "benefit_id": "RETAIL_LUX",
                "benefit_name": "Retail statement credit",
                "benefit_type": "STATEMENT_CREDIT",
                "remaining_value_usd": 8.0,
                "expected_forfeiture_usd": 4.0,
                "expiry_date": "2026-12-31",
                "days_to_expiry": 184,
                "p_redeem": 0.50,
                "ledger_state": "ACCRUED_OPEN",
                "enrollment_required": True,
                "enrolled": True,
                "how_to_use": "Pay at an eligible retail partner with this card.",
                "cta_label": "View retail partners",
                "deep_link": "/benefits/retail",
            },
        ],
        "provenance": provenance,
    }
    nudge = {
        "queue_id": "Q-PRIYA-DINING-20260701",
        "member_id": DEMO_MEMBER_ID,
        "benefit_id": "DINING",
        "action_type": "NUDGE",
        "channel": "push",
        "title": "$100 of dining value is available",
        "message": "You have already paid for this benefit. Here is how to use it.",
        "rationale": (
            "The credit closes in 6 days, estimated incremental redemption is "
            "+24%, and total notification load remains within the attention cap."
        ),
        "predicted_uplift": 0.24,
        "expected_incremental_value_usd": 37.48,
        "scheduled_for": "2026-07-01T18:30:00+00:00",
        "model_version": "m3-uplift-20260726",
        "rules_version": "nudge-2026.1",
        "provenance": provenance,
    }

    benefit_rows = [
        ("DINING", "Dining credits", 2_240_000, 1_370_000, 280_000, 410_000, 180_000, 0.308, "REDESIGN", 1.92),
        ("DIGITAL_ENT", "Digital entertainment", 1_420_000, 710_000, 230_000, 330_000, 150_000, 0.394, "REDESIGN", 1.61),
        ("AIR_CREDIT", "Airline credit", 2_860_000, 2_030_000, 190_000, 480_000, 160_000, 0.234, "EARNING ITS PLACE", 2.34),
        ("HOTEL_CREDIT", "Prepaid hotel credit", 2_310_000, 1_560_000, 90_000, 470_000, 190_000, 0.242, "EARNING ITS PLACE", 2.08),
        ("CLEAR_CREDIT", "Expedited security", 1_690_000, 870_000, 390_000, 270_000, 160_000, 0.391, "REDESIGN", 1.48),
        ("RETAIL_LUX", "Retail credit", 1_120_000, 610_000, 0, 330_000, 180_000, 0.295, "REVIEW", 1.12),
        ("LOUNGE", "Lounge access", 1_200_000, 760_000, 0, 350_000, 90_000, 0.292, "EARNING ITS PLACE", 2.71),
    ]
    benefits = [
        {
            "benefit_id": row[0],
            "benefit_name": row[1],
            "entitled_usd": row[2],
            "redeemed_usd": row[3],
            "forfeited_structural_usd": row[4],
            "forfeited_behavioral_usd": row[5],
            "at_risk_usd": row[6],
            "breakage_rate": row[7],
            "portfolio_verdict": row[8],
            "benefit_roi": row[9],
        }
        for row in benefit_rows
    ]
    trend = []
    start = AS_OF_DATE - timedelta(days=11)
    for offset in range(12):
        trend.append(
            {
                "as_of_date": (start + timedelta(days=offset)).isoformat(),
                "breakage_rate": round(0.312 - offset * 0.0013, 4),
                "at_risk_usd": round(1_180_000 - offset * 6_400, 2),
            }
        )
    portfolio_breakage = {
        "as_of_date": AS_OF_DATE.isoformat(),
        "waterfall": {
            "entitled_usd": 12_840_000.0,
            "redeemed_usd": 7_910_000.0,
            "forfeited_structural_usd": 1_180_000.0,
            "forfeited_behavioral_usd": 2_640_000.0,
            "at_risk_usd": 1_110_000.0,
        },
        "benefits": benefits,
        "trend": trend,
        "money_burning_this_week_usd": 486_220.0,
        "provenance": provenance,
    }
    churn_cells = []
    for rvr_band, base, unrealized in (
        ("<0.55", 0.31, 488.0),
        ("0.55–0.99", 0.17, 282.0),
        ("1.00–1.39", 0.08, 164.0),
        ("≥1.40", 0.04, 76.0),
    ):
        for index, anniversary_band in enumerate(("0–30d", "31–90d", ">90d")):
            churn_cells.append(
                {
                    "rvr_band": rvr_band,
                    "days_to_anniversary_band": anniversary_band,
                    "members": 780 - index * 95,
                    "mean_churn_probability": round(base * (1.15 - index * 0.12), 3),
                    "mean_unrealized_value_usd": unrealized,
                }
            )
    churn_risk = {
        "as_of_date": AS_OF_DATE.isoformat(),
        "portfolio_churn_probability": 0.114,
        "cells": churn_cells,
        "top_driver": "rvr_12m",
        "model_version": "m2-churn-20260726",
        "provenance": provenance,
    }
    qini_points = []
    for index in range(11):
        fraction = index / 10
        model_gain = 58.0 * (1.0 - (fraction - 0.62) ** 2) * fraction
        random_gain = 31.0 * fraction
        qini_points.append(
            {
                "population_fraction": fraction,
                "model_incremental_responders": round(model_gain, 2),
                "random_incremental_responders": round(random_gain, 2),
            }
        )
    campaign = {
        "campaign_id": DEMO_CAMPAIGN_ID,
        "campaign_name": "Dining value realization · June 2026",
        "measured_at": datetime(2026, 6, 30, 18, tzinfo=timezone.utc).isoformat(),
        "n_sent": 1_286,
        "n_holdout": 143,
        "qini_coefficient": 0.062,
        "auuc": 0.029,
        "uplift_at_10pct": 0.234,
        "uplift_at_20pct": 0.201,
        "uplift_at_30pct": 0.140,
        "qini_points": qini_points,
        "incremental_redemption_value_usd": 18_420.0,
        "incremental_redemption_ci_low_usd": 13_870.0,
        "incremental_redemption_ci_high_usd": 22_970.0,
        "incremental_category_spend_usd": 96_800.0,
        "incremental_spend_ci_low_usd": 61_200.0,
        "incremental_spend_ci_high_usd": 132_400.0,
        "incremental_discount_revenue_usd": 2_226.4,
        "redemption_p_value": 0.004,
        "measured_value_roi": 39.13,
        "model_version": "m3-uplift-20260726",
        "provenance": provenance,
    }
    roi_candidates = []
    for index in range(240):
        uplift = max(-0.05, 0.31 - (index % 37) * 0.009)
        roi_candidates.append(
            {
                "candidate_id": f"ROI-{index:04d}",
                "member_id": f"M{index + 1:08d}",
                "predicted_uplift": round(uplift, 4),
                "uplift_std_error": 0.022 + (index % 5) * 0.002,
                "remaining_cap_usd": float(25 + (index % 6) * 25),
                "expected_spend_halo_usd": float(30 + (index % 8) * 18),
                "predicted_churn_probability": 0.05 + (index % 10) * 0.025,
                "rvr_12m": 0.35 + (index % 15) * 0.09,
                "nudges_sent_7d": index % 3,
                "nudges_sent_30d": index % 7,
            }
        )
    return {
        "repository_name": "json-synthetic-demo",
        "members": {
            DEMO_MEMBER_ID: {
                "value_summary": member_summary,
                "unclaimed": unclaimed,
                "next_best_nudge": nudge,
            }
        },
        "portfolio_breakage": portfolio_breakage,
        "churn_risk": churn_risk,
        "campaigns": {DEMO_CAMPAIGN_ID: campaign},
        "roi_candidates": roi_candidates,
    }
