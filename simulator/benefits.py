"""Benefit-period truth and synthetic qualifying purchase generation."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from simulator.catalog import CATEGORIES, MCC_BY_CATEGORY, MERCHANTS_BY_CATEGORY
from simulator.config import SimulationConfig
from simulator.probability import hazard_to_probability
from simulator.transactions import TRANSACTION_COLUMNS, empty_transactions


@dataclass(slots=True)
class BenefitActivity:
    entitlements_truth: pd.DataFrame
    redemptions: pd.DataFrame
    qualifying_transactions: pd.DataFrame


SALIENCE_BY_CADENCE: dict[str, float] = {
    "MONTHLY": 0.55,
    "QUARTERLY": 0.75,
    "SEMI_ANNUAL": 0.84,
    "ANNUAL_CALENDAR": 0.95,
    "ANNUAL_MEMBERSHIP": 0.95,
}
CADENCE_PENALTY: dict[str, float] = {
    "MONTHLY": 0.85,
    "QUARTERLY": 0.93,
    "SEMI_ANNUAL": 0.98,
    "ANNUAL_CALENDAR": 1.00,
    "ANNUAL_MEMBERSHIP": 1.00,
}
CADENCE_HAZARD_SCALE: dict[str, float] = {
    "MONTHLY": 5.0,
    "QUARTERLY": 5.5,
    "SEMI_ANNUAL": 5.7,
    "ANNUAL_CALENDAR": 7.5,
    "ANNUAL_MEMBERSHIP": 7.5,
}


def _calendar_periods(
    cadence: str,
    config: SimulationConfig,
    member_since: pd.Timestamp,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    if cadence == "ANNUAL_MEMBERSHIP":
        cursor = member_since.normalize()
        while cursor > config.start_date:
            previous = cursor - pd.DateOffset(years=1)
            if previous < config.start_date:
                break
            cursor = previous
        while cursor + pd.DateOffset(years=1) - pd.Timedelta(days=1) < config.start_date:
            cursor += pd.DateOffset(years=1)
        periods: list[tuple[pd.Timestamp, pd.Timestamp]] = []
        while cursor <= config.end_date:
            period_end = cursor + pd.DateOffset(years=1) - pd.Timedelta(days=1)
            periods.append((cursor, period_end))
            cursor += pd.DateOffset(years=1)
        return periods

    frequencies = {
        "MONTHLY": "M",
        "QUARTERLY": "Q",
        "SEMI_ANNUAL": "2Q",
        "ANNUAL_CALENDAR": "Y",
    }
    if cadence not in frequencies:
        return []

    if cadence == "SEMI_ANNUAL":
        first_year = config.start_date.year
        periods = []
        for year in range(first_year, config.end_date.year + 1):
            periods.extend(
                [
                    (pd.Timestamp(year, 1, 1), pd.Timestamp(year, 6, 30)),
                    (pd.Timestamp(year, 7, 1), pd.Timestamp(year, 12, 31)),
                ]
            )
        return [
            (start, end)
            for start, end in periods
            if end >= config.start_date and start <= config.end_date
        ]

    period_alias = frequencies[cadence]
    first = config.start_date.to_period(period_alias)
    last = config.end_date.to_period(period_alias)
    return [
        (period.start_time.normalize(), period.end_time.normalize())
        for period in pd.period_range(first, last, freq=period_alias)
    ]


def _cap_for_period(benefit: pd.Series, period_start: pd.Timestamp) -> float:
    base = float(benefit["period_cap_usd"])
    december = benefit.get("december_cap_usd")
    if (
        benefit["cadence"] == "MONTHLY"
        and period_start.month == 12
        and december is not None
        and not pd.isna(december)
    ):
        return float(december)
    return base


def _state_as_of(
    period_end: pd.Timestamp,
    simulation_end: pd.Timestamp,
    enrolled: bool,
    entitled: float,
    redeemed: float,
    risk_window_days: int,
) -> str:
    remaining = max(0.0, entitled - redeemed)
    if not enrolled:
        return "FORFEITED_STRUCTURAL"
    if remaining < 0.005:
        return "REDEEMED_FULL"
    if period_end <= simulation_end:
        return "FORFEITED_FULL" if redeemed < 0.005 else "FORFEITED_PARTIAL"
    if redeemed > 0.005:
        return "REDEEMED_PARTIAL"
    if (period_end - simulation_end).days <= risk_window_days:
        return "AT_RISK"
    return "ENTITLED"


def _benefit_merchant(benefit_id: str, category: str) -> str:
    if benefit_id == "FOOD_DELIVERY":
        return "QuickBite Delivery"
    if benefit_id == "CLEAR_CREDIT":
        return "ClearPass"
    if benefit_id == "RETAIL_LUX":
        return "Luxe Avenue"
    if benefit_id == "HOTEL_CREDIT":
        return "Fine Travel Hotels"
    return MERCHANTS_BY_CATEGORY[category][0]


def generate_benefit_activity(
    members: pd.DataFrame,
    latent: pd.DataFrame,
    enrollments: pd.DataFrame,
    catalog: pd.DataFrame,
    config: SimulationConfig,
    rng: np.random.Generator,
) -> BenefitActivity:
    """Generate entitlement truth and purchases that deterministically redeem it."""

    credit_catalog = catalog.loc[
        catalog["benefit_type"].isin(["STATEMENT_CREDIT", "FEE_CREDIT"])
    ].reset_index(drop=True)
    latent_by_member = latent.set_index("member_id")
    enrollment_lookup = enrollments.set_index(["member_id", "product_id", "benefit_id"])[
        "enrollment_status"
    ]

    entitlement_rows: list[dict[str, object]] = []
    redemption_rows: list[dict[str, object]] = []
    transaction_rows: list[dict[str, object]] = []

    for member in members.itertuples(index=False):
        member_since = pd.Timestamp(member.member_since)
        hidden = latent_by_member.loc[member.member_id]
        member_benefits = credit_catalog.loc[credit_catalog["product_id"] == member.product_id]
        member_number = int(str(member.member_id)[1:])

        for benefit_index, (_, benefit) in enumerate(member_benefits.iterrows(), start=1):
            cadence = str(benefit["cadence"])
            periods = _calendar_periods(cadence, config, member_since)
            enrolled = (
                enrollment_lookup.loc[
                    (member.member_id, member.product_id, benefit["benefit_id"])
                ]
                == "ENROLLED"
            )
            eligible_categories = tuple(benefit["eligible_mcc_groups"])
            hidden_weights = np.array(
                [float(hidden[f"weight_{category}"]) for category in eligible_categories]
            )
            required_share = min(0.22, 0.12 * len(eligible_categories))
            affinity = float(np.clip(hidden_weights.sum() / required_share, 0.0, 1.0))

            for period_ordinal, (period_start, period_end) in enumerate(periods, start=1):
                if period_end < member_since or period_start > config.end_date:
                    continue
                natural_days = (period_end - period_start).days + 1
                entitlement_start = max(period_start, member_since)
                entitled_days = (period_end - entitlement_start).days + 1
                proration = np.clip(entitled_days / natural_days, 0.0, 1.0)
                cap = _cap_for_period(benefit, period_start)
                entitled = round(cap * float(proration), 2)

                observed_start = max(period_start, member_since, config.start_date)
                observed_end = min(period_end, config.end_date)
                observed_days = max(0, (observed_end - observed_start).days + 1)
                eligible_days = max(1, (period_end - entitlement_start).days + 1)
                observation_fraction = np.clip(observed_days / eligible_days, 0.0, 1.0)

                salience = SALIENCE_BY_CADENCE[cadence]
                redemption_probability = float(
                    hazard_to_probability(
                        hidden["theta"],
                        salience,
                        CADENCE_PENALTY[cadence],
                        affinity,
                        CADENCE_HAZARD_SCALE[cadence] * observation_fraction,
                    )
                )
                did_redeem = (
                    bool(enrolled)
                    and entitled > 0
                    and observed_days > 0
                    and rng.random() < redemption_probability
                )
                redeemed = (
                    round(entitled * float(rng.beta(6.0, 1.2)), 2) if did_redeem else 0.0
                )
                redeemed = min(entitled, max(0.0, redeemed))
                benefit_id = str(benefit["benefit_id"])
                entitlement_id = (
                    f"E{member_number:08d}{benefit_index:02d}{period_start:%Y%m%d}"
                )
                event_ts: pd.Timestamp | None = None
                txn_id: str | None = None

                if did_redeem:
                    seconds = max(1, int((observed_end - observed_start).total_seconds()) + 86_400)
                    event_ts = observed_start + pd.to_timedelta(
                        int(rng.integers(0, seconds)), unit="s"
                    )
                    category_weights = hidden_weights / hidden_weights.sum()
                    category = str(rng.choice(eligible_categories, p=category_weights))
                    txn_id = f"B{member_number:08d}{benefit_index:02d}{period_start:%Y%m%d}"
                    merchant = _benefit_merchant(benefit_id, category)
                    transaction_rows.append(
                        {
                            "txn_id": txn_id,
                            "member_id": member.member_id,
                            "event_ts": event_ts,
                            "txn_date": event_ts.date(),
                            "mcc": MCC_BY_CATEGORY[category],
                            "mcc_group": category,
                            "merchant_id": f"BEN-{member.product_id}-{benefit_id}",
                            "merchant_name": merchant,
                            "amount_usd": redeemed,
                            "transaction_type": "PURCHASE",
                            "original_txn_id": None,
                            "data_provenance": "SYNTHETIC",
                        }
                    )
                    redemption_rows.append(
                        {
                            "redemption_id": "D" + txn_id[1:],
                            "member_id": member.member_id,
                            "product_id": member.product_id,
                            "benefit_id": benefit_id,
                            "period_start": period_start.date(),
                            "period_end": period_end.date(),
                            "txn_id": txn_id,
                            "matched_amount_usd": redeemed,
                            "matched_ts": event_ts,
                            "data_provenance": "SYNTHETIC",
                        }
                    )

                entitlement_rows.append(
                    {
                        "entitlement_id": entitlement_id,
                        "member_id": member.member_id,
                        "product_id": member.product_id,
                        "benefit_id": benefit_id,
                        "period_start": period_start.date(),
                        "period_end": period_end.date(),
                        "entitled_amount_usd": entitled,
                        "redeemed_amount_usd": redeemed,
                        "remaining_amount_usd": round(max(0.0, entitled - redeemed), 2),
                        "enrolled": bool(enrolled),
                        "state_as_of_end": _state_as_of(
                            period_end,
                            config.end_date,
                            bool(enrolled),
                            entitled,
                            redeemed,
                            int(benefit["risk_window_days"]),
                        ),
                        "true_theta": float(hidden["theta"]),
                        "true_affinity": affinity,
                        "true_p_redeem": redemption_probability,
                        "rules_version": benefit["rules_version"],
                    }
                )

    entitlements = pd.DataFrame(entitlement_rows)
    redemptions = pd.DataFrame(redemption_rows)
    transactions = (
        pd.DataFrame(transaction_rows).loc[:, TRANSACTION_COLUMNS]
        if transaction_rows
        else empty_transactions()
    )
    return BenefitActivity(
        entitlements_truth=entitlements,
        redemptions=redemptions,
        qualifying_transactions=transactions,
    )