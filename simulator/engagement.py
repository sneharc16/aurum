"""Application engagement and randomized causal nudge-wave simulation."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from simulator.catalog import MCC_BY_CATEGORY, MERCHANTS_BY_CATEGORY, TICKET_SPECS
from simulator.config import SimulationConfig
from simulator.transactions import TRANSACTION_COLUMNS, empty_transactions


@dataclass(slots=True)
class EngagementActivity:
    app_events: pd.DataFrame
    nudges: pd.DataFrame
    nudge_truth: pd.DataFrame
    response_transactions: pd.DataFrame
    response_redemptions: pd.DataFrame
    updated_entitlements_truth: pd.DataFrame


def generate_app_events(
    members: pd.DataFrame,
    latent: pd.DataFrame,
    config: SimulationConfig,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Generate member app sessions without exposing latent engagement."""

    hidden = latent.set_index("member_id")
    rows: list[dict[str, object]] = []
    event_types = np.array(
        ["APP_OPEN", "BENEFIT_VIEW", "TRANSACTION_VIEW", "SUPPORT_VIEW"],
        dtype=object,
    )
    for member in members.itertuples(index=False):
        theta = float(hidden.loc[member.member_id, "theta"])
        member_since = pd.Timestamp(member.member_since)
        member_number = int(str(member.member_id)[1:])
        event_ordinal = 0
        for month in config.months:
            if month.to_period("M") < member_since.to_period("M"):
                continue
            sessions = int(rng.poisson(0.35 + 5.5 * theta))
            if sessions == 0:
                continue
            month_end = min(month + pd.offsets.MonthEnd(0), config.end_date)
            seconds = max(1, int((month_end - month).total_seconds()) + 86_400)
            for _ in range(sessions):
                event_ordinal += 1
                event_ts = month + pd.to_timedelta(int(rng.integers(0, seconds)), unit="s")
                event_type = str(
                    rng.choice(
                        event_types,
                        p=np.array([0.47, 0.29, 0.19, 0.05]),
                    )
                )
                rows.append(
                    {
                        "event_id": f"A{member_number:08d}{event_ordinal:06d}",
                        "member_id": member.member_id,
                        "event_ts": event_ts,
                        "event_date": event_ts.date(),
                        "event_type": event_type,
                        "data_provenance": "SYNTHETIC",
                    }
                )
    return pd.DataFrame(rows)


def _true_uplift(segment: str, rng: np.random.Generator) -> float:
    if segment == "PERSUADABLE":
        return float(rng.uniform(0.15, 0.35))
    if segment == "SURE_THING":
        return float(np.clip(rng.normal(0.0, 0.008), -0.02, 0.02))
    if segment == "SLEEPING_DOG":
        return -0.05
    return float(np.clip(rng.normal(0.0, 0.005), -0.01, 0.01))


def _baseline_response_probability(segment: str, theta: float) -> float:
    if segment == "SURE_THING":
        return float(np.clip(0.64 + 0.30 * theta, 0.68, 0.94))
    if segment == "PERSUADABLE":
        return float(np.clip(0.12 + 0.22 * theta, 0.14, 0.36))
    if segment == "SLEEPING_DOG":
        return float(np.clip(0.12 + 0.12 * theta, 0.12, 0.28))
    return float(np.clip(0.015 + 0.07 * theta, 0.02, 0.10))


def _pick_channel(
    push_opt_in: bool,
    rng: np.random.Generator,
) -> str:
    if push_opt_in:
        return str(rng.choice(["push", "email", "in_app"], p=[0.58, 0.25, 0.17]))
    return str(rng.choice(["email", "in_app"], p=[0.62, 0.38]))


def _open_probability(channel: str, theta: float, segment: str) -> float:
    channel_base = {"push": 0.42, "email": 0.27, "in_app": 0.55}[channel]
    penalty = 0.18 if segment == "SLEEPING_DOG" else 0.0
    return float(np.clip(channel_base + 0.30 * theta - penalty, 0.03, 0.92))


def _merchant_for(benefit_id: str, category: str) -> str:
    special = {
        "FOOD_DELIVERY": "QuickBite Delivery",
        "CLEAR_CREDIT": "ClearPass",
        "RETAIL_LUX": "Luxe Avenue",
        "HOTEL_CREDIT": "Fine Travel Hotels",
    }
    return special.get(benefit_id, MERCHANTS_BY_CATEGORY[category][0])


def generate_engagement_activity(
    members: pd.DataFrame,
    latent: pd.DataFrame,
    entitlements_truth: pd.DataFrame,
    catalog: pd.DataFrame,
    config: SimulationConfig,
    rng: np.random.Generator,
) -> EngagementActivity:
    """Run randomized waves and materialize every observed redemption outcome.

    Control assignments are ghost nudges: they remain in the experiment log but
    have no ``sent_ts``. Both treated and control outcomes are represented by
    linked redemption and transaction facts, preserving ledger reconciliation.
    """

    app_events = generate_app_events(members, latent, config, rng)
    if entitlements_truth.empty:
        return EngagementActivity(
            app_events,
            pd.DataFrame(),
            pd.DataFrame(),
            empty_transactions(),
            pd.DataFrame(),
            entitlements_truth,
        )

    updated = entitlements_truth.copy()
    updated["period_start_ts"] = pd.to_datetime(updated["period_start"])
    updated["period_end_ts"] = pd.to_datetime(updated["period_end"])
    available = updated["remaining_amount_usd"].to_numpy(dtype=np.float64).copy()
    row_by_id = {value: index for index, value in enumerate(updated["entitlement_id"])}
    hidden = latent.set_index("member_id")
    member_lookup = members.set_index("member_id")
    benefit_lookup = catalog.set_index(["product_id", "benefit_id"])

    nudge_rows: list[dict[str, object]] = []
    truth_rows: list[dict[str, object]] = []
    transaction_rows: list[dict[str, object]] = []
    redemption_rows: list[dict[str, object]] = []
    prior_treated: dict[str, list[pd.Timestamp]] = {}
    waves = config.months[-min(12, config.n_months) :]

    for _wave_number, month in enumerate(waves, start=1):
        wave_ts = month + pd.Timedelta(days=9, hours=15)
        candidates = updated.loc[
            (updated["period_start_ts"] <= wave_ts)
            & (updated["period_end_ts"] >= wave_ts)
            & updated["enrolled"]
        ].copy()
        if candidates.empty:
            continue
        candidates["_available"] = [
            available[row_by_id[entitlement_id]]
            for entitlement_id in candidates["entitlement_id"]
        ]
        candidates = candidates.loc[candidates["_available"] >= 0.50]
        if candidates.empty:
            continue

        # At most one candidate per member in a wave. Dollar weighting makes
        # high-value-at-risk periods more likely while retaining exploration.
        candidates["_priority"] = candidates["_available"] * rng.uniform(
            0.85, 1.15, size=len(candidates)
        )
        selected = (
            candidates.sort_values("_priority", ascending=False, kind="stable")
            .drop_duplicates("member_id")
            .loc[lambda frame: rng.random(len(frame)) < 0.58]
        )

        for candidate in selected.itertuples(index=False):
            member_id = str(candidate.member_id)
            member = member_lookup.loc[member_id]
            member_hidden = hidden.loc[member_id]
            previous = [
                timestamp
                for timestamp in prior_treated.get(member_id, [])
                if timestamp >= wave_ts - pd.Timedelta(days=90)
            ]
            ambient_notifications = int(rng.poisson(1.4 + 2.8 * (1.0 - member_hidden.theta)))
            fatigue_90d = len(previous) + ambient_notifications
            segment = str(member_hidden.response_segment)
            if (bool(member.privacy_sensitive) or fatigue_90d > 6) and rng.random() < 0.72:
                segment = "SLEEPING_DOG"

            treated = bool(rng.random() < 0.50)
            channel = _pick_channel(bool(member.push_opt_in), rng)
            uplift = _true_uplift(segment, rng)
            base_probability = _baseline_response_probability(
                segment, float(member_hidden.theta)
            )
            response_probability = float(
                np.clip(base_probability + (uplift if treated else 0.0), 0.0, 0.98)
            )
            responded = bool(rng.random() < response_probability)
            sent_ts = wave_ts if treated else pd.NaT
            opened = (
                bool(
                    rng.random()
                    < _open_probability(channel, float(member_hidden.theta), segment)
                )
                if treated
                else False
            )
            if treated:
                previous.append(wave_ts)
                prior_treated[member_id] = previous

            entitlement_position = row_by_id[str(candidate.entitlement_id)]
            dollars_at_risk = float(available[entitlement_position])
            benefit = benefit_lookup.loc[(candidate.product_id, candidate.benefit_id)]
            categories = tuple(benefit["eligible_mcc_groups"])
            category_weights = np.array(
                [float(member_hidden[f"weight_{category}"]) for category in categories]
            )
            category_weights /= category_weights.sum()
            category = str(rng.choice(categories, p=category_weights))
            avg_ticket = TICKET_SPECS[category].mean_usd
            organic_spend = float(
                rng.lognormal(
                    np.log(max(5.0, avg_ticket * (0.7 + float(member_hidden.theta)))),
                    0.45,
                )
            )
            spend_halo = (
                float(rng.uniform(0.08, 0.24) * organic_spend)
                if treated and segment == "PERSUADABLE"
                else 0.0
            )
            spend_60d = round(organic_spend + spend_halo, 2)

            member_number = int(member_id[1:])
            nudge_id = f"N{member_number:08d}{wave_ts:%Y%m}"
            outcome_redemption_id: str | None = None
            outcome_amount = 0.0
            if responded:
                latest_ts = min(
                    wave_ts + pd.Timedelta(days=13, hours=23),
                    pd.Timestamp(candidate.period_end_ts) + pd.Timedelta(hours=23),
                    config.end_date + pd.Timedelta(hours=23),
                )
                if latest_ts >= wave_ts:
                    seconds = max(1, int((latest_ts - wave_ts).total_seconds()))
                    response_ts = wave_ts + pd.to_timedelta(
                        int(rng.integers(0, seconds)), unit="s"
                    )
                    outcome_amount = round(
                        min(
                            dollars_at_risk,
                            max(0.50, dollars_at_risk * float(rng.beta(6.0, 1.2))),
                        ),
                        2,
                    )
                    available[entitlement_position] = max(
                        0.0, available[entitlement_position] - outcome_amount
                    )
                    txn_id = f"N{member_number:08d}{wave_ts:%Y%m%d}"
                    outcome_redemption_id = "D" + txn_id[1:]
                    merchant = _merchant_for(str(candidate.benefit_id), category)
                    transaction_rows.append(
                        {
                            "txn_id": txn_id,
                            "member_id": member_id,
                            "event_ts": response_ts,
                            "txn_date": response_ts.date(),
                            "mcc": MCC_BY_CATEGORY[category],
                            "mcc_group": category,
                            "merchant_id": (
                                f"NUDGE-{candidate.product_id}-{candidate.benefit_id}"
                            ),
                            "merchant_name": merchant,
                            "amount_usd": outcome_amount,
                            "transaction_type": "PURCHASE",
                            "original_txn_id": None,
                            "data_provenance": "SYNTHETIC",
                        }
                    )
                    redemption_rows.append(
                        {
                            "redemption_id": outcome_redemption_id,
                            "member_id": member_id,
                            "product_id": candidate.product_id,
                            "benefit_id": candidate.benefit_id,
                            "period_start": candidate.period_start,
                            "period_end": candidate.period_end,
                            "txn_id": txn_id,
                            "matched_amount_usd": outcome_amount,
                            "matched_ts": response_ts,
                            "data_provenance": "SYNTHETIC",
                        }
                    )

            nudge_rows.append(
                {
                    "nudge_id": nudge_id,
                    "campaign_id": f"CMP-{wave_ts:%Y%m}",
                    "member_id": member_id,
                    "benefit_id": candidate.benefit_id,
                    "channel": channel,
                    "eligible_ts": wave_ts,
                    "sent_ts": sent_ts,
                    "treated": treated,
                    "opened": opened,
                    "redeemed_within_14d": outcome_redemption_id is not None,
                    "outcome_redemption_id": outcome_redemption_id,
                    "outcome_value_usd": outcome_amount,
                    "category_spend_60d_usd": spend_60d,
                    "dollars_at_risk_usd": round(dollars_at_risk, 2),
                    "nudges_received_90d": fatigue_90d,
                    "data_provenance": "SYNTHETIC",
                }
            )
            truth_rows.append(
                {
                    "nudge_id": nudge_id,
                    "member_id": member_id,
                    "benefit_id": candidate.benefit_id,
                    "response_segment": segment,
                    "true_baseline_response_probability": base_probability,
                    "true_individual_uplift": uplift,
                    "true_response_probability": response_probability,
                    "true_spend_halo_usd": round(spend_halo, 2),
                }
            )

    updated["redeemed_amount_usd"] = np.round(
        updated["entitled_amount_usd"].to_numpy(dtype=float) - available,
        2,
    )
    updated["remaining_amount_usd"] = np.round(available, 2)
    closed = updated["period_end_ts"] <= config.end_date
    full = updated["remaining_amount_usd"] < 0.005
    partial = updated["redeemed_amount_usd"] > 0.005
    updated.loc[full & updated["enrolled"], "state_as_of_end"] = "REDEEMED_FULL"
    updated.loc[closed & ~full & partial, "state_as_of_end"] = "FORFEITED_PARTIAL"
    updated.loc[~closed & ~full & partial, "state_as_of_end"] = "REDEEMED_PARTIAL"
    updated = updated.drop(columns=["period_start_ts", "period_end_ts"])

    response_transactions = (
        pd.DataFrame(transaction_rows).loc[:, TRANSACTION_COLUMNS]
        if transaction_rows
        else empty_transactions()
    )
    return EngagementActivity(
        app_events=app_events,
        nudges=pd.DataFrame(nudge_rows),
        nudge_truth=pd.DataFrame(truth_rows),
        response_transactions=response_transactions,
        response_redemptions=pd.DataFrame(redemption_rows),
        updated_entitlements_truth=updated,
    )