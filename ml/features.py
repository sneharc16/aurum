"""Leakage-safe feature construction for redemption and uplift models."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True, slots=True)
class FeatureContract:
    numeric: tuple[str, ...]
    categorical: tuple[str, ...]
    label: str
    timestamp: str

    @property
    def all_features(self) -> list[str]:
        return [*self.numeric, *self.categorical]


REDEMPTION_CONTRACT = FeatureContract(
    numeric=(
        "days_to_period_close",
        "cap_usd",
        "remaining_cap_usd",
        "enrollment_flag",
        "prior_benefit_redemption_rate_eb",
        "prior_rvr",
        "forfeiture_streak",
        "affinity_spend_share_90d",
        "days_since_category_txn",
        "app_sessions_30d",
        "push_opt_in",
        "nudges_received_90d",
        "month",
        "is_semiannual_cliff_month",
    ),
    categorical=("cadence", "product_id", "benefit_id"),
    label="redeemed_half_by_close",
    timestamp="period_end",
)

UPLIFT_CONTRACT = FeatureContract(
    numeric=(
        "dollars_at_risk_usd",
        "nudges_received_90d",
        "rvr_12m",
        "prior_benefit_redemptions_365d",
        "affinity_spend_share_90d",
        "days_since_category_txn",
        "app_sessions_30d",
        "app_sessions_90d",
        "nudge_open_rate_90d",
        "prior_nudge_response_rate_365d",
        "annual_fee_usd",
        "days_to_anniversary",
        "push_opt_in",
        "privacy_sensitive",
    ),
    categorical=("channel", "benefit_id", "product_id", "spend_tier", "tenure_band"),
    label="redeemed_within_14d",
    timestamp="eligible_ts",
)


def _prior_streak(values: pd.Series) -> pd.Series:
    result = np.zeros(len(values), dtype=np.int64)
    streak = 0
    for index, value in enumerate(values.astype(bool).to_numpy()):
        result[index] = streak
        streak = 0 if value else streak + 1
    return pd.Series(result, index=values.index)


def _event_index(
    frame: pd.DataFrame,
    group_columns: list[str],
    timestamp_column: str,
    value_column: str | None = None,
) -> dict[tuple[object, ...], tuple[np.ndarray, np.ndarray]]:
    if frame.empty:
        return {}
    work = frame.copy()
    work[timestamp_column] = pd.to_datetime(work[timestamp_column])
    work = work.sort_values([*group_columns, timestamp_column], kind="stable")
    result: dict[tuple[object, ...], tuple[np.ndarray, np.ndarray]] = {}
    group_key: str | list[str] = (
        group_columns[0] if len(group_columns) == 1 else group_columns
    )
    for key, group in work.groupby(group_key, observed=True, sort=False):
        normalized_key = key if isinstance(key, tuple) else (key,)
        times = group[timestamp_column].to_numpy(dtype="datetime64[ns]")
        if value_column is None:
            values = np.ones(len(group), dtype=float)
        else:
            values = group[value_column].to_numpy(dtype=float)
        cumulative = np.concatenate(([0.0], np.cumsum(values)))
        result[normalized_key] = (times, cumulative)
    return result


def _window_value(
    index: dict[tuple[object, ...], tuple[np.ndarray, np.ndarray]],
    key: tuple[object, ...],
    end: pd.Timestamp,
    days: int,
) -> float:
    item = index.get(key)
    if item is None:
        return 0.0
    times, cumulative = item
    end64 = np.datetime64(end, "ns")
    start64 = np.datetime64(end - pd.Timedelta(days=days), "ns")
    right = int(np.searchsorted(times, end64, side="left"))
    left = int(np.searchsorted(times, start64, side="left"))
    return float(cumulative[right] - cumulative[left])


def _days_since(
    index: dict[tuple[object, ...], tuple[np.ndarray, np.ndarray]],
    key: tuple[object, ...],
    end: pd.Timestamp,
    default: float = 365.0,
) -> float:
    item = index.get(key)
    if item is None:
        return default
    times, _ = item
    position = int(np.searchsorted(times, np.datetime64(end, "ns"), side="left")) - 1
    if position < 0:
        return default
    return float((np.datetime64(end, "ns") - times[position]) / np.timedelta64(1, "D"))


def build_redemption_features(
    ledger: pd.DataFrame,
    redemptions: pd.DataFrame,
    benefit_catalog: pd.DataFrame,
    members: pd.DataFrame,
    card_products: pd.DataFrame,
    transactions: pd.DataFrame,
    app_events: pd.DataFrame,
    nudges: pd.DataFrame,
) -> pd.DataFrame:
    """Build period-close training rows using information available at snapshot."""

    frame = ledger.copy()
    frame["period_start"] = pd.to_datetime(frame["period_start"])
    frame["period_end"] = pd.to_datetime(frame["period_end"])
    catalog = benefit_catalog[
        [
            "product_id",
            "benefit_id",
            "eligible_mcc_groups",
            "risk_window_days",
        ]
    ]
    frame = frame.merge(
        catalog,
        on=["product_id", "benefit_id"],
        how="left",
        validate="many_to_one",
    )
    frame["snapshot_ts"] = frame["period_end"] - pd.to_timedelta(
        frame["risk_window_days"].fillna(7).astype(int), unit="D"
    )
    frame["days_to_period_close"] = frame["risk_window_days"].fillna(7).astype(float)
    frame["cap_usd"] = frame["entitled_amount_usd"].astype(float)
    frame["enrollment_flag"] = frame["enrollment_flag"].astype(float)
    frame["redeemed_half_by_close"] = (
        frame["realized_amount_usd"] >= 0.5 * frame["entitled_amount_usd"]
    ).astype(int)

    if redemptions.empty:
        redeemed_before = pd.Series(0.0, index=frame.index)
    else:
        match = redemptions.copy()
        match["matched_ts"] = pd.to_datetime(match["matched_ts"])
        match["period_start"] = pd.to_datetime(match["period_start"])
        match_index = _event_index(
            match,
            ["member_id", "benefit_id", "period_start"],
            "matched_ts",
            "matched_amount_usd",
        )
        redeemed_before = pd.Series(
            [
                _window_value(
                    match_index,
                    (row.member_id, row.benefit_id, row.period_start),
                    row.snapshot_ts,
                    3_650,
                )
                for row in frame.itertuples(index=False)
            ],
            index=frame.index,
        )
    frame["remaining_cap_usd"] = (
        frame["cap_usd"] - redeemed_before
    ).clip(lower=0.0)

    frame = frame.sort_values(
        ["member_id", "benefit_id", "period_end"], kind="stable"
    ).reset_index(drop=True)
    groups = frame.groupby(["member_id", "benefit_id"], observed=True, sort=False)
    prior_count = groups.cumcount()
    prior_success = groups["redeemed_half_by_close"].cumsum() - frame[
        "redeemed_half_by_close"
    ]
    frame["prior_benefit_redemption_rate_eb"] = (prior_success + 2.0) / (
        prior_count + 4.0
    )
    frame["forfeiture_streak"] = (
        groups["redeemed_half_by_close"]
        .apply(_prior_streak, include_groups=False)
        .reset_index(level=[0, 1], drop=True)
        .sort_index()
        .astype(float)
    )
    fees = card_products.set_index("product_id")["annual_fee_usd"]
    frame["_prior_realized"] = (
        frame.groupby("member_id", observed=True)["realized_amount_usd"].cumsum()
        - frame["realized_amount_usd"]
    )
    frame["prior_rvr"] = frame["_prior_realized"] / frame["product_id"].map(fees)

    positive = transactions.loc[
        transactions["transaction_type"] == "PURCHASE"
    ].copy()
    eligible_index = _event_index(
        positive,
        ["member_id", "mcc_group"],
        "event_ts",
        "amount_usd",
    )
    total_index = _event_index(positive, ["member_id"], "event_ts", "amount_usd")
    app_index = _event_index(app_events, ["member_id"], "event_ts")
    nudge_index = _event_index(nudges, ["member_id"], "eligible_ts")

    affinity: list[float] = []
    days_since: list[float] = []
    app_sessions: list[float] = []
    nudge_counts: list[float] = []
    for row in frame.itertuples(index=False):
        categories = tuple(row.eligible_mcc_groups or ())
        category_spend = sum(
            _window_value(
                eligible_index,
                (row.member_id, category),
                row.snapshot_ts,
                90,
            )
            for category in categories
        )
        total_spend = _window_value(
            total_index,
            (row.member_id,),
            row.snapshot_ts,
            90,
        )
        affinity.append(category_spend / total_spend if total_spend > 0 else 0.0)
        days_since.append(
            min(
                (
                    _days_since(
                        eligible_index,
                        (row.member_id, category),
                        row.snapshot_ts,
                    )
                    for category in categories
                ),
                default=365.0,
            )
        )
        app_sessions.append(
            _window_value(app_index, (row.member_id,), row.snapshot_ts, 30)
        )
        nudge_counts.append(
            _window_value(nudge_index, (row.member_id,), row.snapshot_ts, 90)
        )
    frame["affinity_spend_share_90d"] = np.clip(affinity, 0.0, 1.0)
    frame["days_since_category_txn"] = days_since
    frame["app_sessions_30d"] = app_sessions
    frame["nudges_received_90d"] = nudge_counts
    member_fields = members[
        ["member_id", "push_opt_in"]
    ].drop_duplicates("member_id")
    frame = frame.merge(member_fields, on="member_id", how="left", validate="many_to_one")
    frame["push_opt_in"] = frame["push_opt_in"].fillna(False).astype(float)
    frame["month"] = frame["period_end"].dt.month.astype(float)
    frame["is_semiannual_cliff_month"] = (
        (frame["cadence"] == "SEMI_ANNUAL") & frame["period_end"].dt.month.isin([6, 12])
    ).astype(float)
    return frame


def build_uplift_features(
    nudges: pd.DataFrame,
    members: pd.DataFrame,
    member_summary: pd.DataFrame,
    *,
    transactions: pd.DataFrame | None = None,
    app_events: pd.DataFrame | None = None,
    redemptions: pd.DataFrame | None = None,
    benefit_catalog: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Build randomized-experiment rows from information known at eligibility.

    When raw event tables are supplied, every behavioral feature is cut off at
    ``eligible_ts``. The member summary is used only for static product and fee
    attributes; it is never used as a future behavioral snapshot.
    """

    static_summary = (
        member_summary.sort_values("summary_month", kind="stable")
        .drop_duplicates("member_id", keep="last")
        [
            [
                "member_id",
                "product_id",
                "annual_fee_usd",
            ]
        ]
    )
    member_fields = members[
        [
            "member_id",
            "member_since",
            "spend_tier",
            "tenure_band",
            "push_opt_in",
            "privacy_sensitive",
        ]
    ]
    frame = nudges.merge(
        static_summary,
        on="member_id",
        how="left",
        validate="many_to_one",
    ).merge(member_fields, on="member_id", how="left", validate="many_to_one")
    frame["eligible_ts"] = pd.to_datetime(frame["eligible_ts"])
    frame["redeemed_within_14d"] = frame["redeemed_within_14d"].astype(int)
    frame["treated"] = frame["treated"].astype(int)
    for column in ("push_opt_in", "privacy_sensitive"):
        frame[column] = frame[column].fillna(False).astype(float)

    member_since = pd.to_datetime(frame["member_since"])
    anniversary_this_year = pd.to_datetime(
        {
            "year": frame["eligible_ts"].dt.year,
            "month": member_since.dt.month,
            "day": member_since.dt.day.clip(upper=28),
        }
    )
    next_anniversary = anniversary_this_year.where(
        anniversary_this_year > frame["eligible_ts"],
        anniversary_this_year + pd.DateOffset(years=1),
    )
    frame["days_to_anniversary"] = (
        next_anniversary - frame["eligible_ts"].dt.normalize()
    ).dt.days.astype(float)

    # Safe defaults keep the contract usable for API fixtures and unit tests.
    frame["rvr_12m"] = 0.0
    frame["prior_benefit_redemptions_365d"] = 0.0
    frame["affinity_spend_share_90d"] = 0.0
    frame["days_since_category_txn"] = 365.0
    frame["app_sessions_30d"] = 0.0
    frame["app_sessions_90d"] = 0.0
    frame["nudge_open_rate_90d"] = 0.0
    frame["prior_nudge_response_rate_365d"] = 0.5

    event_inputs_present = all(
        item is not None
        for item in (transactions, app_events, redemptions, benefit_catalog)
    )
    if event_inputs_present:
        assert transactions is not None
        assert app_events is not None
        assert redemptions is not None
        assert benefit_catalog is not None

        purchases = transactions.loc[
            transactions["transaction_type"] == "PURCHASE"
        ].copy()
        spend_by_category = _event_index(
            purchases,
            ["member_id", "mcc_group"],
            "event_ts",
            "amount_usd",
        )
        total_spend = _event_index(
            purchases,
            ["member_id"],
            "event_ts",
            "amount_usd",
        )
        app_index = _event_index(app_events, ["member_id"], "event_ts")
        redemption_count = _event_index(
            redemptions,
            ["member_id", "benefit_id"],
            "matched_ts",
        )
        redemption_value = _event_index(
            redemptions,
            ["member_id"],
            "matched_ts",
            "matched_amount_usd",
        )
        prior_sent = _event_index(
            nudges.assign(_sent=nudges["treated"].astype(float)),
            ["member_id"],
            "eligible_ts",
            "_sent",
        )
        prior_opens = _event_index(
            nudges.assign(_opened=nudges["opened"].astype(float)),
            ["member_id"],
            "eligible_ts",
            "_opened",
        )
        prior_nudge_outcomes = _event_index(
            nudges.assign(
                _responded=nudges["redeemed_within_14d"].astype(float)
            ),
            ["member_id"],
            "eligible_ts",
            "_responded",
        )
        prior_nudge_opportunities = _event_index(
            nudges,
            ["member_id"],
            "eligible_ts",
        )
        category_map = (
            benefit_catalog.drop_duplicates(["product_id", "benefit_id"])
            .set_index(["product_id", "benefit_id"])["eligible_mcc_groups"]
            .to_dict()
        )

        rvr: list[float] = []
        prior_redemptions: list[float] = []
        affinity: list[float] = []
        days_since: list[float] = []
        sessions: list[float] = []
        sessions_90d: list[float] = []
        open_rates: list[float] = []
        response_rates: list[float] = []
        for row in frame.itertuples(index=False):
            snapshot = row.eligible_ts
            member_key = (row.member_id,)
            categories = tuple(
                category_map.get((row.product_id, row.benefit_id), ()) or ()
            )
            realized = _window_value(
                redemption_value,
                member_key,
                snapshot,
                365,
            )
            fee = max(float(row.annual_fee_usd), 1.0)
            rvr.append(realized / fee)
            prior_redemptions.append(
                _window_value(
                    redemption_count,
                    (row.member_id, row.benefit_id),
                    snapshot,
                    365,
                )
            )
            category_spend = sum(
                _window_value(
                    spend_by_category,
                    (row.member_id, category),
                    snapshot,
                    90,
                )
                for category in categories
            )
            member_spend = _window_value(total_spend, member_key, snapshot, 90)
            affinity.append(
                category_spend / member_spend if member_spend > 0.0 else 0.0
            )
            days_since.append(
                min(
                    (
                        _days_since(
                            spend_by_category,
                            (row.member_id, category),
                            snapshot,
                        )
                        for category in categories
                    ),
                    default=365.0,
                )
            )
            sessions.append(_window_value(app_index, member_key, snapshot, 30))
            sessions_90d.append(
                _window_value(app_index, member_key, snapshot, 90)
            )
            count = _window_value(prior_sent, member_key, snapshot, 90)
            opens = _window_value(prior_opens, member_key, snapshot, 90)
            open_rates.append((opens + 1.0) / (count + 2.0))
            opportunities = _window_value(
                prior_nudge_opportunities,
                member_key,
                snapshot,
                365,
            )
            responses = _window_value(
                prior_nudge_outcomes,
                member_key,
                snapshot,
                365,
            )
            response_rates.append((responses + 1.0) / (opportunities + 2.0))

        frame["rvr_12m"] = np.clip(rvr, 0.0, 5.0)
        frame["prior_benefit_redemptions_365d"] = prior_redemptions
        frame["affinity_spend_share_90d"] = np.clip(affinity, 0.0, 1.0)
        frame["days_since_category_txn"] = days_since
        frame["app_sessions_30d"] = sessions
        frame["app_sessions_90d"] = sessions_90d
        frame["nudge_open_rate_90d"] = np.clip(open_rates, 0.0, 1.0)
        frame["prior_nudge_response_rate_365d"] = np.clip(
            response_rates,
            0.0,
            1.0,
        )

    frame["feature_cutoff_ts"] = frame["eligible_ts"]
    return frame
