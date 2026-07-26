"""Deterministic next-best-action and counterfactual card-fit replay."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from actuarial.protection import ASSUMPTIONS, limited_expected_lognormal


@dataclass(frozen=True, slots=True)
class ValueFitPolicy:
    low_rvr_threshold: float = 0.55
    plausible_share_threshold: float = 0.20
    high_rvr_threshold: float = 1.40
    cap_hit_threshold: int = 3
    structural_forfeiture_threshold_usd: float = 50.0


def assign_next_best_action(
    members: pd.DataFrame,
    *,
    policy: ValueFitPolicy = ValueFitPolicy(),
) -> pd.DataFrame:
    """Apply the retention-desk policy without an opaque decision model."""

    required = {
        "rvr_12m",
        "plausibly_redeemable_share",
        "predicted_churn_probability",
        "portfolio_churn_p75",
        "cap_hit_categories",
        "structural_forfeiture_12m_usd",
    }
    missing = required - set(members.columns)
    if missing:
        raise ValueError(f"Missing Value Fit columns: {sorted(missing)}")
    result = members.copy()
    low_fit = (
        result["rvr_12m"].lt(policy.low_rvr_threshold)
        & result["plausibly_redeemable_share"].lt(
            policy.plausible_share_threshold
        )
        & result["predicted_churn_probability"].gt(
            result["portfolio_churn_p75"]
        )
    )
    high_fit = (
        result["rvr_12m"].gt(policy.high_rvr_threshold)
        & result["cap_hit_categories"].ge(policy.cap_hit_threshold)
    )
    structural = result["structural_forfeiture_12m_usd"].gt(
        policy.structural_forfeiture_threshold_usd
    )
    result["next_best_action"] = np.select(
        [low_fit, high_fit, structural],
        ["DOWNGRADE_SAVE", "UPGRADE_OFFER", "ENROLL_NOW"],
        default="NUDGE",
    )
    reason = {
        "DOWNGRADE_SAVE": (
            "Observed benefit use does not currently justify this fee; offer a "
            "lower-fee card that better fits the member's own spending."
        ),
        "UPGRADE_OFFER": (
            "The member realizes value across several capped categories and "
            "may benefit from a broader product."
        ),
        "ENROLL_NOW": (
            "Enrollment friction is creating structural breakage; resolve that "
            "before sending a usage reminder."
        ),
        "NUDGE": (
            "The card fit is sound and positive incremental outreach is the "
            "appropriate next action."
        ),
    }
    result["nba_reason"] = result["next_best_action"].map(reason)
    return result


def _annual_cap(row: pd.Series) -> float:
    cap = row.get("period_cap_usd")
    if pd.isna(cap):
        return 0.0
    cadence = str(row["cadence"])
    multiplier = {
        "MONTHLY": 12.0,
        "QUARTERLY": 4.0,
        "SEMI_ANNUAL": 2.0,
        "ANNUAL_CALENDAR": 1.0,
        "ANNUAL_MEMBERSHIP": 1.0,
    }.get(cadence, 0.0)
    if cadence == "MONTHLY" and pd.notna(row.get("december_cap_usd")):
        return 11.0 * float(cap) + float(row["december_cap_usd"])
    return float(cap) * multiplier


def _protection_value(
    benefit_id: str,
    purchases: pd.DataFrame,
) -> float:
    assumption = next(
        item for item in ASSUMPTIONS if item.benefit_id == benefit_id
    )
    eligible = purchases.loc[
        purchases["mcc_group"].isin(assumption.eligible_categories)
    ]
    if eligible.empty:
        return 0.0
    if assumption.loss_model == "ITEM_PRICE":
        payout = np.minimum(
            eligible["amount_usd"].to_numpy(dtype=float),
            assumption.item_cap_usd,
        )
    else:
        payout = np.full(
            len(eligible),
            limited_expected_lognormal(
                float(assumption.lognormal_mu),
                float(assumption.lognormal_sigma),
                assumption.item_cap_usd,
            ).item(),
        )
    return float(assumption.event_probability * payout.sum())


def counterfactual_product_fit(
    transactions: pd.DataFrame,
    benefit_catalog: pd.DataFrame,
    card_products: pd.DataFrame,
    *,
    member_id: str,
    as_of_date: str | pd.Timestamp,
) -> pd.DataFrame:
    """Replay trailing spend against every synthetic product benefit grid."""

    as_of = pd.Timestamp(as_of_date)
    start = as_of - pd.Timedelta(days=364)
    purchases = transactions.loc[
        (transactions["member_id"] == member_id)
        & (transactions["transaction_type"] == "PURCHASE")
        & (pd.to_datetime(transactions["event_ts"]) >= start)
        & (pd.to_datetime(transactions["event_ts"]) < as_of + pd.Timedelta(days=1))
    ].copy()
    rows: list[dict[str, float | str]] = []
    for product in card_products.itertuples(index=False):
        catalog = benefit_catalog.loc[
            benefit_catalog["product_id"] == product.product_id
        ]
        statement_value = 0.0
        lounge_value = 0.0
        protection_value = 0.0
        for _, benefit in catalog.iterrows():
            categories = tuple(benefit["eligible_mcc_groups"] or ())
            eligible = purchases.loc[purchases["mcc_group"].isin(categories)]
            merchants = tuple(benefit["eligible_merchants"] or ())
            if merchants and "merchant_name" in eligible:
                eligible = eligible.loc[eligible["merchant_name"].isin(merchants)]
            benefit_type = str(benefit["benefit_type"])
            if benefit_type in {"STATEMENT_CREDIT", "FEE_CREDIT"}:
                statement_value += min(
                    _annual_cap(benefit),
                    float(eligible["amount_usd"].sum()),
                )
            elif benefit_type == "LOUNGE":
                visit_proxy = float(len(eligible))
                if pd.notna(benefit["period_cap_usd"]):
                    visit_proxy = min(visit_proxy, float(benefit["period_cap_usd"]))
                lounge_value += visit_proxy * float(benefit["market_proxy_usd"])
            elif benefit_type == "PROTECTION":
                protection_value += _protection_value(
                    str(benefit["benefit_id"]),
                    purchases,
                )
        total = statement_value + lounge_value + protection_value
        fee = float(product.annual_fee_usd)
        rows.append(
            {
                "product_id": str(product.product_id),
                "annual_fee_usd": fee,
                "counterfactual_statement_credit_usd": statement_value,
                "counterfactual_lounge_value_usd": lounge_value,
                "counterfactual_protection_value_usd": protection_value,
                "counterfactual_realized_value_usd": total,
                "counterfactual_rvr": total / fee if fee > 0.0 else np.nan,
            }
        )
    return pd.DataFrame(rows).sort_values(
        ["counterfactual_rvr", "annual_fee_usd"],
        ascending=[False, True],
        kind="stable",
    ).reset_index(drop=True)


def best_lower_fee_product(
    fit: pd.DataFrame,
    *,
    current_product_id: str,
) -> str | None:
    current = fit.loc[fit["product_id"] == current_product_id]
    if current.empty:
        raise ValueError(f"Unknown current product: {current_product_id}")
    current_fee = float(current.iloc[0]["annual_fee_usd"])
    alternatives = fit.loc[
        (fit["annual_fee_usd"] < current_fee)
        & (fit["product_id"] != current_product_id)
    ]
    if alternatives.empty:
        return None
    return str(
        alternatives.sort_values(
            ["counterfactual_rvr", "annual_fee_usd"],
            ascending=[False, True],
            kind="stable",
        ).iloc[0]["product_id"]
    )
