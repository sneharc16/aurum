"""Randomized ghost holdouts and campaign incremental-value measurement."""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from scipy.stats import norm, t as student_t


@dataclass(frozen=True, slots=True)
class CampaignMeasurement:
    campaign_id: str
    n_sent: int
    n_holdout: int
    sent_redemption_rate: float
    holdout_redemption_rate: float
    incremental_redemption_rate: float
    redemption_rate_ci_low: float
    redemption_rate_ci_high: float
    redemption_z_statistic: float
    redemption_p_value: float
    incremental_redemption_value_usd: float
    incremental_redemption_value_ci_low_usd: float
    incremental_redemption_value_ci_high_usd: float
    incremental_category_spend_usd: float
    incremental_category_spend_ci_low_usd: float
    incremental_category_spend_ci_high_usd: float
    incremental_discount_revenue_usd: float
    outreach_cost_usd: float
    measured_value_roi: float

    def to_dict(self) -> dict[str, str | int | float]:
        return asdict(self)


def assign_measurement_holdout(
    queue: pd.DataFrame,
    *,
    holdout_rate: float = 0.10,
    seed: int = 42,
    scheduled_ts: str | pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Assign exact member-level holdouts inside each campaign wave."""

    if not 0.0 < holdout_rate < 1.0:
        raise ValueError("holdout_rate must be in (0, 1)")
    if "member_id" not in queue or "campaign_id" not in queue:
        raise ValueError("queue must contain member_id and campaign_id")
    result = queue.copy()
    result["measurement_group"] = "SENT"
    rng = np.random.default_rng(seed)
    for _, campaign in result.groupby("campaign_id", observed=True, sort=True):
        members = np.sort(campaign["member_id"].unique())
        count = int(round(len(members) * holdout_rate))
        if len(members) >= 2:
            count = min(max(count, 1), len(members) - 1)
        else:
            count = 0
        if count:
            held_out = rng.choice(members, size=count, replace=False)
            mask = result.index.isin(campaign.index) & result["member_id"].isin(
                held_out
            )
            result.loc[mask, "measurement_group"] = "HOLDOUT"
    result["should_send"] = result["measurement_group"].eq("SENT")
    send_time = (
        pd.Timestamp(scheduled_ts)
        if scheduled_ts is not None
        else pd.Timestamp.now(tz="UTC").floor("s")
    )
    send_time = (
        send_time.tz_localize("UTC")
        if send_time.tzinfo is None
        else send_time.tz_convert("UTC")
    )
    result["sent_ts"] = pd.Series(
        pd.NaT,
        index=result.index,
        dtype="datetime64[ns, UTC]",
    )
    result.loc[result["should_send"], "sent_ts"] = send_time
    result["queue_status"] = np.where(
        result["should_send"], "SCHEDULED", "GHOST_HOLDOUT"
    )
    return result


def _proportion_effect(
    sent: np.ndarray,
    holdout: np.ndarray,
) -> tuple[float, float, float, float]:
    p_sent = float(sent.mean())
    p_holdout = float(holdout.mean())
    effect = p_sent - p_holdout
    pooled = float((sent.sum() + holdout.sum()) / (len(sent) + len(holdout)))
    pooled_se = np.sqrt(
        pooled * (1.0 - pooled) * (1.0 / len(sent) + 1.0 / len(holdout))
    )
    z_stat = effect / pooled_se if pooled_se > 0.0 else 0.0
    p_value = float(2.0 * norm.sf(abs(z_stat)))
    unpooled_se = np.sqrt(
        p_sent * (1.0 - p_sent) / len(sent)
        + p_holdout * (1.0 - p_holdout) / len(holdout)
    )
    margin = float(norm.ppf(0.975) * unpooled_se)
    return effect, effect - margin, effect + margin, p_value


def _welch_effect(
    sent: np.ndarray,
    holdout: np.ndarray,
) -> tuple[float, float, float]:
    effect = float(sent.mean() - holdout.mean())
    sent_var = float(sent.var(ddof=1)) if len(sent) > 1 else 0.0
    holdout_var = float(holdout.var(ddof=1)) if len(holdout) > 1 else 0.0
    sent_term = sent_var / len(sent)
    holdout_term = holdout_var / len(holdout)
    se = np.sqrt(sent_term + holdout_term)
    denominator = 0.0
    if len(sent) > 1:
        denominator += sent_term**2 / (len(sent) - 1)
    if len(holdout) > 1:
        denominator += holdout_term**2 / (len(holdout) - 1)
    degrees = (sent_term + holdout_term) ** 2 / denominator if denominator else np.inf
    critical = float(student_t.ppf(0.975, degrees)) if se > 0.0 else 0.0
    margin = critical * se
    return effect, effect - margin, effect + margin


def measure_campaign(
    outcomes: pd.DataFrame,
    *,
    campaign_id: str,
    issuer_take_rate: float = 0.023,
    cost_per_sent_usd: float = 0.40,
) -> CampaignMeasurement:
    """Measure redemption and spend incrementals against the ghost holdout."""

    required = {
        "campaign_id",
        "measurement_group",
        "redeemed_within_14d",
        "outcome_value_usd",
        "category_spend_60d_usd",
    }
    missing = required - set(outcomes.columns)
    if missing:
        raise ValueError(f"Missing measurement columns: {sorted(missing)}")
    frame = outcomes.loc[outcomes["campaign_id"] == campaign_id]
    sent = frame.loc[frame["measurement_group"] == "SENT"]
    holdout = frame.loc[frame["measurement_group"] == "HOLDOUT"]
    if sent.empty or holdout.empty:
        raise ValueError("Campaign measurement requires sent and holdout rows")

    sent_binary = sent["redeemed_within_14d"].to_numpy(dtype=float)
    holdout_binary = holdout["redeemed_within_14d"].to_numpy(dtype=float)
    rate_effect, rate_low, rate_high, p_value = _proportion_effect(
        sent_binary,
        holdout_binary,
    )
    pooled = float(
        (sent_binary.sum() + holdout_binary.sum())
        / (len(sent_binary) + len(holdout_binary))
    )
    pooled_se = np.sqrt(
        pooled
        * (1.0 - pooled)
        * (1.0 / len(sent_binary) + 1.0 / len(holdout_binary))
    )
    z_stat = rate_effect / pooled_se if pooled_se > 0.0 else 0.0

    redemption_effect = _welch_effect(
        sent["outcome_value_usd"].to_numpy(dtype=float),
        holdout["outcome_value_usd"].to_numpy(dtype=float),
    )
    spend_effect = _welch_effect(
        sent["category_spend_60d_usd"].to_numpy(dtype=float),
        holdout["category_spend_60d_usd"].to_numpy(dtype=float),
    )
    n_sent = len(sent)
    redemption_incremental = redemption_effect[0] * n_sent
    spend_incremental = spend_effect[0] * n_sent
    discount_revenue = spend_incremental * issuer_take_rate
    outreach_cost = n_sent * cost_per_sent_usd
    measured_value = redemption_incremental + discount_revenue
    roi = (
        (measured_value - outreach_cost) / outreach_cost
        if outreach_cost > 0.0
        else float("nan")
    )
    return CampaignMeasurement(
        campaign_id=campaign_id,
        n_sent=n_sent,
        n_holdout=len(holdout),
        sent_redemption_rate=float(sent_binary.mean()),
        holdout_redemption_rate=float(holdout_binary.mean()),
        incremental_redemption_rate=rate_effect,
        redemption_rate_ci_low=rate_low,
        redemption_rate_ci_high=rate_high,
        redemption_z_statistic=float(z_stat),
        redemption_p_value=p_value,
        incremental_redemption_value_usd=redemption_incremental,
        incremental_redemption_value_ci_low_usd=redemption_effect[1] * n_sent,
        incremental_redemption_value_ci_high_usd=redemption_effect[2] * n_sent,
        incremental_category_spend_usd=spend_incremental,
        incremental_category_spend_ci_low_usd=spend_effect[1] * n_sent,
        incremental_category_spend_ci_high_usd=spend_effect[2] * n_sent,
        incremental_discount_revenue_usd=discount_revenue,
        outreach_cost_usd=outreach_cost,
        measured_value_roi=roi,
    )
