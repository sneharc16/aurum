"""Lounge usage and covered protection-event data generation."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from simulator.config import SimulationConfig


@dataclass(slots=True)
class LoungeActivity:
    visits: pd.DataFrame
    expectations_truth: pd.DataFrame


@dataclass(slots=True)
class ProtectionActivity:
    claims: pd.DataFrame
    events_truth: pd.DataFrame


def generate_lounge_activity(
    members: pd.DataFrame,
    transactions: pd.DataFrame,
    config: SimulationConfig,
    rng: np.random.Generator,
) -> LoungeActivity:
    """Generate visits from the member's own observed flight pattern."""

    entitled = members.loc[members["product_id"].isin(["PLAT", "GREEN"])].copy()
    if entitled.empty:
        return LoungeActivity(pd.DataFrame(), pd.DataFrame())

    purchases = transactions.loc[
        (transactions["transaction_type"] == "PURCHASE")
        & (transactions["mcc_group"] == "airline")
    ].copy()
    if purchases.empty:
        return LoungeActivity(pd.DataFrame(), pd.DataFrame())
    purchases["month"] = purchases["event_ts"].dt.to_period("M").dt.start_time
    flight_counts = (
        purchases.groupby(["member_id", "month"], observed=True)
        .size()
        .rename("airline_txn_count")
        .reset_index()
    )
    grid = entitled[["member_id", "product_id"]].merge(
        pd.DataFrame({"month": config.months}), how="cross"
    )
    grid = grid.merge(flight_counts, on=["member_id", "month"], how="left")
    grid["airline_txn_count"] = grid["airline_txn_count"].fillna(0).astype(int)
    grid["expected_visits"] = 0.9 * grid["airline_txn_count"]
    raw_visits = rng.poisson(grid["expected_visits"].to_numpy())
    grid["simulated_visits_before_cap"] = np.minimum(
        raw_visits,
        grid["airline_txn_count"].to_numpy(),
    )

    visit_rows: list[dict[str, object]] = []
    expectation_rows: list[dict[str, object]] = []
    airport_codes = np.array(["JFK", "LHR", "DEL", "SIN", "SFO", "CDG"], dtype=object)
    for member_id, member_months in grid.groupby("member_id", sort=False):
        product_id = str(member_months["product_id"].iloc[0])
        annual_remaining: dict[int, int] = {}
        for row in member_months.itertuples(index=False):
            count = int(row.simulated_visits_before_cap)
            if product_id == "GREEN":
                annual_remaining.setdefault(row.month.year, 2)
                count = min(count, annual_remaining[row.month.year])
                annual_remaining[row.month.year] -= count
            expectation_rows.append(
                {
                    "member_id": member_id,
                    "month": row.month.date(),
                    "product_id": product_id,
                    "airline_txn_count": int(row.airline_txn_count),
                    "true_expected_visits": float(row.expected_visits),
                    "actual_visits": count,
                }
            )
            if count == 0:
                continue
            month_end = min(row.month + pd.offsets.MonthEnd(0), config.end_date)
            seconds = max(1, int((month_end - row.month).total_seconds()) + 86_400)
            for visit_ordinal in range(count):
                visit_ts = row.month + pd.to_timedelta(int(rng.integers(0, seconds)), unit="s")
                member_no = int(str(member_id)[1:])
                visit_rows.append(
                    {
                        "visit_id": (
                            f"L{member_no:08d}{row.month:%Y%m}{visit_ordinal + 1:02d}"
                        ),
                        "member_id": member_id,
                        "product_id": product_id,
                        "benefit_id": "LOUNGE" if product_id == "PLAT" else "LOUNGE_PASS",
                        "visit_ts": visit_ts,
                        "visit_date": visit_ts.date(),
                        "airport_code": str(rng.choice(airport_codes)),
                        "guest_count": int(rng.choice([0, 1], p=[0.82, 0.18])),
                        "market_proxy_usd": 50.0,
                        "data_provenance": "SYNTHETIC",
                    }
                )
    return LoungeActivity(
        visits=pd.DataFrame(visit_rows),
        expectations_truth=pd.DataFrame(expectation_rows),
    )


def _protection_candidates(
    members: pd.DataFrame,
    transactions: pd.DataFrame,
) -> list[tuple[str, pd.DataFrame, float]]:
    product_by_member = members.set_index("member_id")["product_id"]
    positive = transactions.loc[transactions["transaction_type"] == "PURCHASE"].copy()
    positive["product_id"] = positive["member_id"].map(product_by_member)
    purchase_products = {"PLAT", "GOLD"}
    trip_products = {"PLAT", "GREEN"}
    durable = positive.loc[
        positive["product_id"].isin(purchase_products)
        & positive["mcc_group"].isin(["electronics", "retail"])
    ]
    trips = positive.loc[
        positive["product_id"].isin(trip_products) & (positive["mcc_group"] == "airline")
    ]
    return [
        ("PURCH_PROT", durable, 0.014),
        ("RET_PROT", durable, 0.008),
        ("TRIP_DELAY", trips, 0.021),
    ]


def generate_protection_activity(
    members: pd.DataFrame,
    latent: pd.DataFrame,
    transactions: pd.DataFrame,
    config: SimulationConfig,
    rng: np.random.Generator,
) -> ProtectionActivity:
    """Generate covered events, including invisible unfiled events."""

    theta = latent.set_index("member_id")["theta"]
    event_rows: list[dict[str, object]] = []
    claim_rows: list[dict[str, object]] = []
    for benefit_id, candidates, event_probability in _protection_candidates(
        members, transactions
    ):
        if candidates.empty:
            continue
        occurred = rng.random(len(candidates)) < event_probability
        selected = candidates.loc[occurred]
        for txn in selected.itertuples(index=False):
            if benefit_id == "PURCH_PROT":
                payout = min(float(txn.amount_usd), 10_000.0)
                delay_days = int(rng.integers(1, 91))
            elif benefit_id == "RET_PROT":
                payout = min(float(txn.amount_usd), 300.0)
                delay_days = int(rng.integers(1, 91))
            else:
                payout = min(float(rng.lognormal(np.log(180.0), 0.6)), 500.0)
                delay_days = 0
            event_ts = pd.Timestamp(txn.event_ts) + pd.to_timedelta(delay_days, unit="D")
            if event_ts >= config.end_date + pd.Timedelta(days=1):
                continue
            member_theta = float(theta.loc[txn.member_id])
            filed = rng.random() < member_theta * 0.50
            approved = filed and (rng.random() < 0.94)
            event_id = f"P-{benefit_id}-{txn.txn_id}"
            event_rows.append(
                {
                    "protection_event_id": event_id,
                    "member_id": txn.member_id,
                    "product_id": txn.product_id,
                    "benefit_id": benefit_id,
                    "txn_id": txn.txn_id,
                    "event_ts": event_ts,
                    "eligible_loss_usd": round(payout, 2),
                    "true_event_probability": event_probability,
                    "filed": filed,
                    "approved": approved,
                }
            )
            if not filed:
                continue
            filed_ts = min(
                event_ts + pd.to_timedelta(int(rng.integers(1, 15)), unit="D"),
                config.end_date + pd.Timedelta(hours=23, minutes=59),
            )
            claim_rows.append(
                {
                    "claim_id": f"C-{benefit_id}-{txn.txn_id}",
                    "member_id": txn.member_id,
                    "product_id": txn.product_id,
                    "benefit_id": benefit_id,
                    "txn_id": txn.txn_id,
                    "event_ts": event_ts,
                    "filed_ts": filed_ts,
                    "claimed_amount_usd": round(payout, 2),
                    "approved_amount_usd": round(payout, 2) if approved else 0.0,
                    "status": "APPROVED" if approved else "DECLINED",
                    "data_provenance": "SYNTHETIC",
                }
            )
    return ProtectionActivity(
        claims=pd.DataFrame(claim_rows),
        events_truth=pd.DataFrame(event_rows),
    )