"""RVR-driven synthetic membership outcome generation."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from simulator.catalog import card_products
from simulator.config import SimulationConfig
from simulator.probability import calibrate_intercept, sigmoid


@dataclass(slots=True)
class ChurnActivity:
    membership_events: pd.DataFrame
    churn_truth: pd.DataFrame
    calibrated_intercept: float


def _next_anniversary(member_since: pd.Timestamp, after: pd.Timestamp) -> pd.Timestamp:
    candidate = pd.Timestamp(
        year=after.year,
        month=member_since.month,
        day=min(member_since.day, 28),
    )
    if candidate <= after:
        candidate += pd.DateOffset(years=1)
    return candidate


def _forfeiture_streak(entitlements: pd.DataFrame, end_date: pd.Timestamp) -> pd.Series:
    closed = entitlements.loc[
        pd.to_datetime(entitlements["period_end"]) <= end_date
    ].copy()
    if closed.empty:
        return pd.Series(dtype=float)
    closed = closed.sort_values(
        ["member_id", "benefit_id", "period_end"], kind="stable"
    )

    def trailing_forfeitures(frame: pd.DataFrame) -> int:
        states = frame["state_as_of_end"].astype(str).to_numpy()
        count = 0
        for state in states[::-1]:
            if state.startswith("FORFEITED"):
                count += 1
            else:
                break
        return min(count, 3)

    by_benefit = closed.groupby(
        ["member_id", "benefit_id"], observed=True, sort=False
    ).apply(trailing_forfeitures, include_groups=False)
    return by_benefit.groupby(level="member_id").max()


def generate_churn_activity(
    members: pd.DataFrame,
    latent: pd.DataFrame,
    entitlements_truth: pd.DataFrame,
    lounge_visits: pd.DataFrame,
    protection_claims: pd.DataFrame,
    config: SimulationConfig,
    rng: np.random.Generator,
) -> ChurnActivity:
    """Generate one future anniversary outcome per observed member.

    The provided slope coefficients are retained exactly. If finite-sample
    composition places portfolio churn outside 9–13%, only the intercept is
    calibrated to 11%; that calibration is persisted for full auditability.
    """

    summary = members.set_index("member_id")[
        ["product_id", "member_since", "service_complaints_12m"]
    ].copy()
    fees = card_products().set_index("product_id")["annual_fee_usd"]
    summary["annual_fee_usd"] = summary["product_id"].map(fees).astype(float)

    horizon_start = config.end_date - pd.DateOffset(years=1) + pd.Timedelta(days=1)
    periods = entitlements_truth.copy()
    period_end = pd.to_datetime(periods["period_end"])
    periods = periods.loc[
        (period_end >= horizon_start)
        & (pd.to_datetime(periods["period_start"]) <= config.end_date)
    ]
    realized_credit = periods.groupby("member_id", observed=True)[
        "redeemed_amount_usd"
    ].sum()
    structural = (
        periods.loc[periods["state_as_of_end"] == "FORFEITED_STRUCTURAL"]
        .groupby("member_id", observed=True)["remaining_amount_usd"]
        .sum()
    )
    summary["realized_credit_usd"] = realized_credit.reindex(summary.index, fill_value=0.0)
    summary["structural_forfeiture_usd"] = structural.reindex(
        summary.index, fill_value=0.0
    )

    if lounge_visits.empty:
        lounge_value = pd.Series(dtype=float)
    else:
        lounge = lounge_visits.loc[
            pd.to_datetime(lounge_visits["visit_ts"]) >= horizon_start
        ]
        lounge_value = lounge.groupby("member_id", observed=True)[
            "market_proxy_usd"
        ].sum()
    if protection_claims.empty:
        claim_value = pd.Series(dtype=float)
    else:
        claims = protection_claims.loc[
            pd.to_datetime(protection_claims["filed_ts"]) >= horizon_start
        ]
        claim_value = claims.groupby("member_id", observed=True)[
            "approved_amount_usd"
        ].sum()
    summary["lounge_value_usd"] = lounge_value.reindex(summary.index, fill_value=0.0)
    summary["claim_value_usd"] = claim_value.reindex(summary.index, fill_value=0.0)
    summary["realized_value_12m_usd"] = (
        summary["realized_credit_usd"]
        + summary["lounge_value_usd"]
        + summary["claim_value_usd"]
    )
    summary["rvr_12m"] = (
        summary["realized_value_12m_usd"] / summary["annual_fee_usd"]
    ).clip(lower=0.0, upper=5.0)

    streak = _forfeiture_streak(entitlements_truth, config.end_date)
    summary["forfeiture_streak"] = streak.reindex(summary.index, fill_value=0).astype(int)
    member_since = pd.to_datetime(summary["member_since"])
    summary["new_member"] = (
        member_since > config.end_date - pd.DateOffset(years=1)
    ).astype(int)
    theta = latent.set_index("member_id")["theta"].reindex(summary.index)
    summary["theta"] = theta

    linear_without_intercept = (
        2.8 * (1.0 - summary["rvr_12m"].to_numpy())
        + 0.35 * summary["forfeiture_streak"].to_numpy()
        + 0.60 * summary["new_member"].to_numpy()
        + 0.40 * summary["service_complaints_12m"].to_numpy()
        - 1.10 * summary["theta"].to_numpy()
    )
    base_intercept = -3.2
    base_probability = sigmoid(linear_without_intercept + base_intercept)
    if 0.09 <= float(base_probability.mean()) <= 0.13:
        intercept = base_intercept
    else:
        intercept = calibrate_intercept(linear_without_intercept, 0.11)
    churn_probability = sigmoid(linear_without_intercept + intercept)
    churned = rng.random(len(summary)) < churn_probability

    membership_rows: list[dict[str, object]] = []
    truth_rows: list[dict[str, object]] = []
    for position, (member_id, row) in enumerate(summary.iterrows()):
        next_anniversary = _next_anniversary(
            pd.Timestamp(row["member_since"]), config.end_date
        )
        days_to_next_anniversary = (next_anniversary - config.end_date).days
        # Churn is observed at the next renewal; active members are followed
        # through an additional renewal cycle and right-censored there.
        observed_days = (
            days_to_next_anniversary
            if churned[position]
            else days_to_next_anniversary + 365
        )
        event_type = "CHURN" if churned[position] else "CENSORED_ACTIVE"
        membership_rows.append(
            {
                "membership_event_id": f"V{int(str(member_id)[1:]):08d}",
                "member_id": member_id,
                "product_id": row["product_id"],
                "anniversary_date": next_anniversary.date(),
                "event_ts": next_anniversary,
                "event_type": event_type,
                "observed_days": observed_days,
                "data_provenance": "SYNTHETIC",
            }
        )
        truth_rows.append(
            {
                "member_id": member_id,
                "true_churn_probability": float(churn_probability[position]),
                "true_churn_outcome": bool(churned[position]),
                "linear_predictor": float(linear_without_intercept[position] + intercept),
                "calibrated_intercept": float(intercept),
                "rvr_12m": float(row["rvr_12m"]),
                "forfeiture_streak": int(row["forfeiture_streak"]),
                "new_member": int(row["new_member"]),
                "service_complaints_12m": int(row["service_complaints_12m"]),
                "theta": float(row["theta"]),
            }
        )
    return ChurnActivity(
        membership_events=pd.DataFrame(membership_rows),
        churn_truth=pd.DataFrame(truth_rows),
        calibrated_intercept=float(intercept),
    )
