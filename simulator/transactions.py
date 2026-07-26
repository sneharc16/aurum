"""Transaction-level synthetic event generation."""

from __future__ import annotations

import numpy as np
import pandas as pd

from simulator.catalog import (
    CATEGORIES,
    MCC_BY_CATEGORY,
    MERCHANTS_BY_CATEGORY,
    TICKET_SPECS,
    category_seasonality,
)
from simulator.config import SimulationConfig

TRANSACTION_COLUMNS: tuple[str, ...] = (
    "txn_id",
    "member_id",
    "event_ts",
    "txn_date",
    "mcc",
    "mcc_group",
    "merchant_id",
    "merchant_name",
    "amount_usd",
    "transaction_type",
    "original_txn_id",
    "data_provenance",
)


def empty_transactions() -> pd.DataFrame:
    return pd.DataFrame(columns=TRANSACTION_COLUMNS)


def _sample_event_times(
    member_since: np.ndarray,
    month_starts: np.ndarray,
    month_ends_exclusive: np.ndarray,
    config: SimulationConfig,
    rng: np.random.Generator,
) -> pd.DatetimeIndex:
    start = np.maximum(
        member_since.astype("datetime64[s]"),
        month_starts.astype("datetime64[s]"),
    )
    global_end = np.datetime64(config.end_date + pd.Timedelta(days=1), "s")
    end = np.minimum(month_ends_exclusive.astype("datetime64[s]"), global_end)
    duration = (end - start).astype("timedelta64[s]").astype(np.int64)
    duration = np.maximum(duration, 1)
    offset = np.floor(rng.random(len(start)) * duration).astype(np.int64)
    return pd.to_datetime(start + offset.astype("timedelta64[s]"))


def _refund_rows(
    purchases: pd.DataFrame,
    config: SimulationConfig,
    rng: np.random.Generator,
    refund_rate: float = 0.012,
) -> pd.DataFrame:
    if purchases.empty:
        return empty_transactions()
    selected = rng.random(len(purchases)) < refund_rate
    source = purchases.loc[selected].copy()
    if source.empty:
        return empty_transactions()
    source["event_ts"] = source["event_ts"] + pd.to_timedelta(
        rng.integers(1, 22, size=len(source)), unit="D"
    )
    source = source.loc[source["event_ts"] < config.end_date + pd.Timedelta(days=1)].copy()
    if source.empty:
        return empty_transactions()
    source["original_txn_id"] = source["txn_id"]
    source["txn_id"] = "R" + source["txn_id"].str[1:]
    source["txn_date"] = source["event_ts"].dt.date
    source["amount_usd"] = -source["amount_usd"].abs()
    source["transaction_type"] = "REFUND"
    return source.loc[:, TRANSACTION_COLUMNS]


def generate_base_transactions(
    members: pd.DataFrame,
    latent: pd.DataFrame,
    config: SimulationConfig,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Generate a chunk of purchases and linked refund events.

    Counts are Negative Binomial at member-month level. Categories are sampled
    from member-specific Dirichlet weights after month-specific seasonal
    reweighting; ticket sizes are LogNormal with category-calibrated means.
    """

    if members.empty:
        return empty_transactions()
    member_index = members.set_index("member_id")
    hidden = latent.set_index("member_id").loc[member_index.index]
    n_members = len(members)
    n_months = config.n_months

    member_positions = np.repeat(np.arange(n_members, dtype=np.int64), n_months)
    month_positions = np.tile(np.arange(n_months, dtype=np.int64), n_members)
    month_starts = config.months.to_numpy(dtype="datetime64[ns]")[month_positions]
    member_since = pd.to_datetime(member_index["member_since"]).to_numpy(dtype="datetime64[ns]")
    active = month_starts.astype("datetime64[M]") >= member_since[member_positions].astype(
        "datetime64[M]"
    )

    means = hidden["monthly_txn_mean"].to_numpy(dtype=np.float64)[member_positions]
    r = hidden["negative_binomial_r"].to_numpy(dtype=np.float64)[member_positions]
    calendar_month = pd.DatetimeIndex(month_starts).month.to_numpy()
    total_seasonality = np.where(calendar_month == 12, 1.12, 1.0)
    adjusted_mean = means * total_seasonality
    probability = r / (r + adjusted_mean)
    counts = rng.negative_binomial(r, probability).astype(np.int64)
    counts[~active] = 0
    total = int(counts.sum())
    if total == 0:
        return empty_transactions()

    pair_positions = np.repeat(np.arange(len(counts), dtype=np.int64), counts)
    txn_member_pos = member_positions[pair_positions]
    txn_month_pos = month_positions[pair_positions]
    txn_month_starts = config.months.to_numpy(dtype="datetime64[ns]")[txn_month_pos]
    txn_month_periods = pd.DatetimeIndex(txn_month_starts).to_period("M")
    txn_month_ends = (txn_month_periods + 1).start_time.to_numpy(dtype="datetime64[ns]")

    base_weights = np.column_stack(
        [hidden[f"weight_{category}"].to_numpy(dtype=np.float64) for category in CATEGORIES]
    )
    weights = base_weights[txn_member_pos] * category_seasonality(
        pd.DatetimeIndex(txn_month_starts).month.to_numpy()
    )
    weights /= weights.sum(axis=1, keepdims=True)
    cumulative = np.cumsum(weights, axis=1)
    cumulative[:, -1] = 1.0
    category_index = (rng.random(total)[:, None] > cumulative).sum(axis=1)
    category = np.asarray(CATEGORIES, dtype=object)[category_index]

    amount = np.empty(total, dtype=np.float64)
    merchant_name = np.empty(total, dtype=object)
    merchant_id = np.empty(total, dtype=object)
    for index, category_name in enumerate(CATEGORIES):
        mask = category_index == index
        size = int(mask.sum())
        if size == 0:
            continue
        ticket = TICKET_SPECS[category_name]
        amount[mask] = rng.lognormal(ticket.lognormal_mu, ticket.sigma, size=size)
        merchants = np.asarray(MERCHANTS_BY_CATEGORY[category_name], dtype=object)
        merchant_choice = rng.integers(0, len(merchants), size=size)
        merchant_name[mask] = merchants[merchant_choice]
        merchant_id[mask] = np.array(
            [f"MERCH-{index + 1:02d}-{choice + 1:02d}" for choice in merchant_choice],
            dtype=object,
        )

    event_ts = _sample_event_times(
        member_since[txn_member_pos],
        txn_month_starts,
        txn_month_ends,
        config,
        rng,
    )
    pair_start = np.cumsum(counts) - counts
    within_pair = np.arange(total, dtype=np.int64) - np.repeat(pair_start, counts) + 1
    member_number = member_index.index.str[1:].astype(int).to_numpy()[txn_member_pos]
    txn_id = np.array(
        [
            f"T{member_no:08d}{month_no + 1:02d}{sequence:04d}"
            for member_no, month_no, sequence in zip(
                member_number,
                txn_month_pos,
                within_pair,
                strict=True,
            )
        ],
        dtype=object,
    )

    purchases = pd.DataFrame(
        {
            "txn_id": txn_id,
            "member_id": member_index.index.to_numpy(dtype=object)[txn_member_pos],
            "event_ts": event_ts,
            "txn_date": event_ts.date,
            "mcc": np.array([MCC_BY_CATEGORY[value] for value in category], dtype=object),
            "mcc_group": category,
            "merchant_id": merchant_id,
            "merchant_name": merchant_name,
            "amount_usd": np.maximum(0.50, np.round(amount, 2)),
            "transaction_type": "PURCHASE",
            "original_txn_id": pd.Series([None] * total, dtype=object),
            "data_provenance": "SYNTHETIC",
        }
    )
    refunds = _refund_rows(purchases, config, rng)
    result = pd.concat([purchases, refunds], ignore_index=True)
    return result.sort_values(["member_id", "event_ts", "txn_id"], kind="stable").reset_index(
        drop=True
    )