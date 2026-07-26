"""Auditable weekly selection under member-attention constraints."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True, slots=True)
class QueuePolicy:
    max_per_member_7d: int = 2
    max_per_member_30d: int = 6
    require_positive_eiv: bool = True

    def __post_init__(self) -> None:
        if self.max_per_member_7d < 1:
            raise ValueError("max_per_member_7d must be positive")
        if self.max_per_member_30d < self.max_per_member_7d:
            raise ValueError("30-day cap must be at least the 7-day cap")


def _queue_id(row: pd.Series, queued_at: pd.Timestamp) -> str:
    payload = "|".join(
        (
            str(row["member_id"]),
            str(row["benefit_id"]),
            str(row["channel"]),
            str(row["action_type"]),
            queued_at.isoformat(),
        )
    )
    return "Q-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20].upper()


def select_nudge_queue(
    scored_candidates: pd.DataFrame,
    *,
    queued_at: str | pd.Timestamp,
    policy: QueuePolicy = QueuePolicy(),
    global_budget: int | None = None,
) -> pd.DataFrame:
    """Select positive-uplift candidates while enforcing all hard guardrails."""

    required = {
        "member_id",
        "benefit_id",
        "channel",
        "action_type",
        "ledger_state",
        "channel_opt_in",
        "predicted_uplift",
        "p_redeem",
        "remaining_cap_usd",
        "nudges_sent_7d",
        "nudges_sent_30d",
        "eiv_usd",
        "fatigue_cost_usd",
        "retention_weight",
    }
    missing = required - set(scored_candidates.columns)
    if missing:
        raise ValueError(f"Missing queue columns: {sorted(missing)}")
    if global_budget is not None and global_budget < 0:
        raise ValueError("global_budget must be nonnegative")

    queued_ts = pd.Timestamp(queued_at)
    frame = scored_candidates.copy()
    structural = frame["ledger_state"].eq("FORFEITED_STRUCTURAL")
    valid_action = np.where(
        structural,
        frame["action_type"].eq("ENROLL_NOW"),
        ~frame["action_type"].eq("ENROLL_NOW"),
    )
    eligible = (
        frame["channel_opt_in"].astype(bool)
        & frame["predicted_uplift"].ge(0.0)
        & frame["remaining_cap_usd"].gt(0.0)
        & pd.Series(valid_action, index=frame.index)
        & frame["ledger_state"].isin(
            ["AT_RISK", "ACCRUED_OPEN", "FORFEITED_STRUCTURAL"]
        )
    )
    if policy.require_positive_eiv:
        eligible &= frame["eiv_usd"].gt(0.0)
    frame = frame.loc[eligible].copy()
    if frame.empty:
        return frame.assign(
            queue_id=pd.Series(dtype=str),
            queued_at=pd.Series(dtype="datetime64[ns]"),
            member_priority_rank=pd.Series(dtype="int64"),
            queue_status=pd.Series(dtype=str),
        )

    frame["_remaining_7d"] = (
        policy.max_per_member_7d - frame["nudges_sent_7d"].astype(int)
    ).clip(lower=0)
    frame["_remaining_30d"] = (
        policy.max_per_member_30d - frame["nudges_sent_30d"].astype(int)
    ).clip(lower=0)
    frame["_member_capacity"] = frame[
        ["_remaining_7d", "_remaining_30d"]
    ].min(axis=1)
    frame = frame.loc[frame["_member_capacity"] > 0]
    frame = frame.sort_values(
        ["member_id", "eiv_usd", "predicted_uplift", "remaining_cap_usd"],
        ascending=[True, False, False, False],
        kind="stable",
    )
    # A member should never receive the same action for the same benefit via
    # multiple channels in one wave.
    frame = frame.drop_duplicates(
        ["member_id", "benefit_id", "action_type"],
        keep="first",
    )
    frame["member_priority_rank"] = (
        frame.groupby("member_id", observed=True).cumcount() + 1
    )
    frame = frame.loc[
        frame["member_priority_rank"] <= frame["_member_capacity"]
    ].copy()
    frame = frame.sort_values(
        ["eiv_usd", "predicted_uplift"],
        ascending=False,
        kind="stable",
    )
    if global_budget is not None:
        frame = frame.head(global_budget).copy()
    frame["queued_at"] = queued_ts
    frame["queue_id"] = [
        _queue_id(row, queued_ts) for _, row in frame.iterrows()
    ]
    frame["queue_status"] = "SELECTED"
    return frame.drop(
        columns=["_remaining_7d", "_remaining_30d", "_member_capacity"]
    ).reset_index(drop=True)
