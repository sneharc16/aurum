"""Expected-value accounting for embedded card protection benefits."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import norm


@dataclass(frozen=True, slots=True)
class ProtectionAssumption:
    benefit_id: str
    eligible_categories: tuple[str, ...]
    event_probability: float
    item_cap_usd: float
    loss_model: str
    lognormal_mu: float | None = None
    lognormal_sigma: float | None = None


ASSUMPTIONS: tuple[ProtectionAssumption, ...] = (
    ProtectionAssumption(
        "PURCH_PROT",
        ("electronics", "retail"),
        0.014,
        10_000.0,
        "ITEM_PRICE",
    ),
    ProtectionAssumption(
        "RET_PROT",
        ("electronics", "retail"),
        0.008,
        300.0,
        "ITEM_PRICE",
    ),
    ProtectionAssumption(
        "TRIP_DELAY",
        ("airline",),
        0.021,
        500.0,
        "LOGNORMAL",
        lognormal_mu=float(np.log(180.0)),
        lognormal_sigma=0.6,
    ),
)

ELIGIBLE_PRODUCTS: dict[str, frozenset[str]] = {
    "PURCH_PROT": frozenset({"PLAT", "GOLD"}),
    "RET_PROT": frozenset({"PLAT", "GOLD"}),
    "TRIP_DELAY": frozenset({"PLAT", "GREEN"}),
}


def limited_expected_lognormal(
    mu: float | np.ndarray,
    sigma: float,
    cap: float | np.ndarray,
) -> np.ndarray:
    """Compute ``E[min(L, cap)]`` exactly for a LogNormal loss ``L``.

    Formula:

    ``exp(mu + sigma²/2) Φ((ln c - mu - sigma²)/sigma)
      + c [1 - Φ((ln c - mu)/sigma)]``
    """

    if sigma <= 0:
        raise ValueError("sigma must be positive")
    cap_array = np.asarray(cap, dtype=np.float64)
    if np.any(cap_array <= 0):
        raise ValueError("cap must be positive")
    mu_array = np.asarray(mu, dtype=np.float64)
    log_cap = np.log(cap_array)
    first_z = (log_cap - mu_array - sigma**2) / sigma
    second_z = (log_cap - mu_array) / sigma
    result = (
        np.exp(mu_array + sigma**2 / 2.0) * norm.cdf(first_z)
        + cap_array * (1.0 - norm.cdf(second_z))
    )
    return np.asarray(result, dtype=np.float64)


def beta_binomial_claim_rate(
    claims: np.ndarray | pd.Series | float,
    estimated_events: np.ndarray | pd.Series | float,
    *,
    alpha: float = 1.5,
    beta: float = 6.0,
) -> np.ndarray:
    """Empirical-Bayes claim propensity shrunk toward portfolio prior."""

    if alpha <= 0 or beta <= 0:
        raise ValueError("alpha and beta must be positive")
    claim_array = np.asarray(claims, dtype=np.float64)
    event_array = np.asarray(estimated_events, dtype=np.float64)
    if np.any(claim_array < 0) or np.any(event_array < 0):
        raise ValueError("claims and estimated events must be nonnegative")
    # Expected event counts can be below observed claims in a finite sample.
    # The max keeps the posterior physically valid without hiding the mismatch.
    effective_events = np.maximum(event_array, claim_array)
    return np.clip(
        (claim_array + alpha) / (effective_events + alpha + beta),
        0.0,
        1.0,
    )


def estimate_member_protection_value(
    transactions: pd.DataFrame,
    claims: pd.DataFrame,
    members: pd.DataFrame,
    *,
    as_of_date: str | pd.Timestamp,
    horizon_days: int = 365,
    prior_alpha: float = 1.5,
    prior_beta: float = 6.0,
) -> pd.DataFrame:
    """Estimate expected and still-unrealized protection dollars per member."""

    as_of = pd.Timestamp(as_of_date).normalize()
    start = as_of - pd.Timedelta(days=horizon_days - 1)
    purchases = transactions.loc[
        (transactions["transaction_type"] == "PURCHASE")
        & (pd.to_datetime(transactions["event_ts"]) >= start)
        & (pd.to_datetime(transactions["event_ts"]) < as_of + pd.Timedelta(days=1))
    ].copy()
    purchases = purchases.merge(
        members[["member_id", "product_id"]],
        on="member_id",
        how="left",
        validate="many_to_one",
    )

    rows: list[pd.DataFrame] = []
    for assumption in ASSUMPTIONS:
        eligible = purchases.loc[
            purchases["product_id"].isin(ELIGIBLE_PRODUCTS[assumption.benefit_id])
            & purchases["mcc_group"].isin(assumption.eligible_categories)
        ].copy()
        if eligible.empty:
            continue
        if assumption.loss_model == "ITEM_PRICE":
            expected_payout_given_event = np.minimum(
                eligible["amount_usd"].to_numpy(dtype=float),
                assumption.item_cap_usd,
            )
        else:
            expected_payout_given_event = np.full(
                len(eligible),
                limited_expected_lognormal(
                    float(assumption.lognormal_mu),
                    float(assumption.lognormal_sigma),
                    assumption.item_cap_usd,
                ).item(),
            )
        eligible["benefit_id"] = assumption.benefit_id
        eligible["expected_events"] = assumption.event_probability
        eligible["expected_value_usd"] = (
            assumption.event_probability * expected_payout_given_event
        )
        rows.append(
            eligible[
                [
                    "member_id",
                    "product_id",
                    "benefit_id",
                    "expected_events",
                    "expected_value_usd",
                ]
            ]
        )

    if rows:
        expected = (
            pd.concat(rows, ignore_index=True)
            .groupby(
                ["member_id", "product_id", "benefit_id"],
                observed=True,
                as_index=False,
            )[["expected_events", "expected_value_usd"]]
            .sum()
        )
    else:
        expected = pd.DataFrame(
            columns=[
                "member_id",
                "product_id",
                "benefit_id",
                "expected_events",
                "expected_value_usd",
            ]
        )

    if claims.empty:
        claim_summary = pd.DataFrame(
            columns=[
                "member_id",
                "product_id",
                "benefit_id",
                "claims_filed",
                "approved_claims_usd",
            ]
        )
    else:
        eligible_claims = claims.loc[
            (pd.to_datetime(claims["filed_ts"]) >= start)
            & (pd.to_datetime(claims["filed_ts"]) < as_of + pd.Timedelta(days=1))
        ].copy()
        claim_summary = (
            eligible_claims.groupby(
                ["member_id", "product_id", "benefit_id"],
                observed=True,
                as_index=False,
            )
            .agg(
                claims_filed=("claim_id", "count"),
                approved_claims_usd=("approved_amount_usd", "sum"),
            )
        )
    result = expected.merge(
        claim_summary,
        on=["member_id", "product_id", "benefit_id"],
        how="left",
        validate="one_to_one",
    )
    result[["claims_filed", "approved_claims_usd"]] = result[
        ["claims_filed", "approved_claims_usd"]
    ].fillna(0.0)
    result["claim_rate_eb"] = beta_binomial_claim_rate(
        result["claims_filed"],
        result["expected_events"],
        alpha=prior_alpha,
        beta=prior_beta,
    )
    result["unclaimed_value_model_usd"] = (
        result["expected_value_usd"] * (1.0 - result["claim_rate_eb"])
    ).clip(lower=0.0)
    result["unrealized_value_usd"] = (
        result["expected_value_usd"] - result["approved_claims_usd"]
    ).clip(lower=0.0)
    money = [
        "expected_value_usd",
        "approved_claims_usd",
        "unclaimed_value_model_usd",
        "unrealized_value_usd",
    ]
    result[money] = result[money].round(2)
    result["as_of_date"] = as_of
    result["assumption_version"] = "2026.1-synthetic-configurable"
    return result.sort_values(["member_id", "benefit_id"], kind="stable").reset_index(
        drop=True
    )
