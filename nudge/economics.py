"""Incremental-value economics for candidate benefit outreach."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True, slots=True)
class EIVConfig:
    """Configurable issuer economics; defaults match the AURUM specification."""

    issuer_take_rate: float = 0.023
    churn_multiplier: float = 2.0
    fatigue_base_cost_usd: float = 0.40
    fatigue_growth_rate: float = 0.55

    def __post_init__(self) -> None:
        if not 0.0 <= self.issuer_take_rate <= 1.0:
            raise ValueError("issuer_take_rate must be in [0, 1]")
        if self.churn_multiplier < 0.0:
            raise ValueError("churn_multiplier must be nonnegative")
        if self.fatigue_base_cost_usd < 0.0 or self.fatigue_growth_rate < 0.0:
            raise ValueError("fatigue parameters must be nonnegative")


def score_expected_incremental_value(
    candidates: pd.DataFrame,
    *,
    config: EIVConfig = EIVConfig(),
) -> pd.DataFrame:
    """Apply the AURUM EIV equation with full dollar lineage.

    Required columns are `predicted_uplift`, `remaining_cap_usd`,
    `expected_spend_halo_usd`, `predicted_churn_probability`, `rvr_12m`, and
    `nudges_sent_30d`.
    """

    required = {
        "predicted_uplift",
        "remaining_cap_usd",
        "expected_spend_halo_usd",
        "predicted_churn_probability",
        "rvr_12m",
        "nudges_sent_30d",
    }
    missing = required - set(candidates.columns)
    if missing:
        raise ValueError(f"Missing EIV columns: {sorted(missing)}")
    result = candidates.copy()
    uplift = result["predicted_uplift"].to_numpy(dtype=float)
    churn = result["predicted_churn_probability"].to_numpy(dtype=float)
    remaining = result["remaining_cap_usd"].to_numpy(dtype=float)
    halo = result["expected_spend_halo_usd"].to_numpy(dtype=float)
    fatigue_count = result["nudges_sent_30d"].to_numpy(dtype=float)
    if np.any((uplift < -1.0) | (uplift > 1.0)):
        raise ValueError("predicted_uplift must be in [-1, 1]")
    if np.any((churn < 0.0) | (churn > 1.0)):
        raise ValueError("predicted_churn_probability must be in [0, 1]")
    if np.any(remaining < 0.0) or np.any(halo < 0.0) or np.any(fatigue_count < 0.0):
        raise ValueError("Dollar and fatigue inputs must be nonnegative")

    retention_weight = 1.0 + (
        config.churn_multiplier
        * churn
        * (result["rvr_12m"].to_numpy(dtype=float) < 1.0)
    )
    spend_discount_revenue = config.issuer_take_rate * halo
    value_base = remaining + spend_discount_revenue
    gross_incremental = uplift * value_base * retention_weight
    fatigue_cost = config.fatigue_base_cost_usd * np.exp(
        config.fatigue_growth_rate * fatigue_count
    )
    result["issuer_take_rate"] = config.issuer_take_rate
    result["spend_discount_revenue_usd"] = spend_discount_revenue
    result["retention_weight"] = retention_weight
    result["gross_incremental_value_usd"] = gross_incremental
    result["fatigue_cost_usd"] = fatigue_cost
    result["eiv_usd"] = gross_incremental - fatigue_cost
    return result


def estimate_spend_halo(
    randomized_waves: pd.DataFrame,
    *,
    segment_columns: tuple[str, ...] = ("spend_tier", "benefit_id"),
    prior_strength: float = 50.0,
) -> pd.DataFrame:
    """Estimate and shrink treated-minus-control 60-day category spend.

    `segment_columns` must contain only observable pre-treatment attributes.
    The default deliberately avoids simulator-only latent archetypes.
    """

    required = {
        *segment_columns,
        "treated",
        "category_spend_60d_usd",
    }
    missing = required - set(randomized_waves.columns)
    if missing:
        raise ValueError(f"Missing spend-halo columns: {sorted(missing)}")
    if prior_strength < 0.0:
        raise ValueError("prior_strength must be nonnegative")

    frame = randomized_waves.copy()
    treatment = frame["treated"].astype(int)
    if set(treatment.unique()) != {0, 1}:
        raise ValueError("Randomized waves must contain treated and control rows")
    global_effect = float(
        frame.loc[treatment == 1, "category_spend_60d_usd"].mean()
        - frame.loc[treatment == 0, "category_spend_60d_usd"].mean()
    )
    grouped = (
        frame.groupby([*segment_columns, "treated"], observed=True)
        ["category_spend_60d_usd"]
        .agg(["mean", "size"])
        .reset_index()
    )
    means = grouped.pivot(index=list(segment_columns), columns="treated", values="mean")
    counts = grouped.pivot(index=list(segment_columns), columns="treated", values="size")
    for assignment in (0, 1):
        if assignment not in means.columns:
            means[assignment] = np.nan
            counts[assignment] = 0
    raw = means[1] - means[0]
    effective_n = np.minimum(counts[1].fillna(0), counts[0].fillna(0)).astype(float)
    weight = effective_n / (effective_n + prior_strength)
    estimate = (
        weight * raw.fillna(global_effect) + (1.0 - weight) * global_effect
    ).clip(lower=0.0)
    result = estimate.rename("expected_spend_halo_usd").reset_index()
    result["raw_treated_minus_control_usd"] = raw.to_numpy(dtype=float)
    result["effective_arm_n"] = effective_n.to_numpy(dtype=float)
    result["global_prior_usd"] = global_effect
    return result
