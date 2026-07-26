"""Pandas parity implementation of AURUM's deterministic BigQuery ledger."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(slots=True)
class LedgerTables:
    member_value_ledger: pd.DataFrame
    member_period_summary: pd.DataFrame
    portfolio_breakage_daily: pd.DataFrame


def _next_anniversary_days(member_since: object, as_of_date: pd.Timestamp) -> int:
    since = pd.Timestamp(member_since)
    candidate = pd.Timestamp(
        year=as_of_date.year,
        month=since.month,
        day=min(since.day, 28),
    )
    if candidate < as_of_date:
        candidate += pd.DateOffset(years=1)
    return int((candidate - as_of_date).days)


def materialize_offline_ledger(
    entitlements: pd.DataFrame,
    redemptions: pd.DataFrame,
    benefit_catalog: pd.DataFrame,
    members: pd.DataFrame,
    card_products: pd.DataFrame,
    *,
    as_of_date: str | pd.Timestamp,
) -> LedgerTables:
    """Build balanced serving tables from deterministic accrual and match rows.

    The simulator's entitlement table is used only as an offline stand-in for
    the rows produced by ``10_entitlement_accruals.sql``. Simulator-only
    probability and latent columns are explicitly discarded.
    """

    as_of = pd.Timestamp(as_of_date).normalize()
    accrual_columns = [
        "entitlement_id",
        "member_id",
        "product_id",
        "benefit_id",
        "period_start",
        "period_end",
        "entitled_amount_usd",
        "enrolled",
        "rules_version",
    ]
    accrual = entitlements.loc[:, accrual_columns].copy()
    accrual["period_start"] = pd.to_datetime(accrual["period_start"])
    accrual["period_end"] = pd.to_datetime(accrual["period_end"])

    if redemptions.empty:
        matched = pd.DataFrame(
            columns=[
                "member_id",
                "product_id",
                "benefit_id",
                "period_start",
                "realized_amount_usd",
            ]
        )
    else:
        matches = redemptions.copy()
        matches["period_start"] = pd.to_datetime(matches["period_start"])
        matched = (
            matches.groupby(
                ["member_id", "product_id", "benefit_id", "period_start"],
                observed=True,
                as_index=False,
            )["matched_amount_usd"]
            .sum()
            .rename(columns={"matched_amount_usd": "realized_amount_usd"})
        )
    ledger = accrual.merge(
        matched,
        on=["member_id", "product_id", "benefit_id", "period_start"],
        how="left",
        validate="one_to_one",
    )
    ledger["realized_amount_usd"] = (
        ledger["realized_amount_usd"]
        .fillna(0.0)
        .clip(lower=0.0, upper=ledger["entitled_amount_usd"])
        .round(2)
    )
    ledger["unrealized_amount_usd"] = (
        ledger["entitled_amount_usd"] - ledger["realized_amount_usd"]
    ).clip(lower=0.0).round(2)
    catalog = benefit_catalog[
        [
            "product_id",
            "benefit_id",
            "benefit_name",
            "benefit_type",
            "cadence",
            "risk_window_days",
        ]
    ]
    ledger = ledger.merge(
        catalog,
        on=["product_id", "benefit_id"],
        how="left",
        validate="many_to_one",
    )
    days_to_close = (ledger["period_end"] - as_of).dt.days
    ledger["days_to_period_close"] = days_to_close.clip(lower=0).astype(int)
    full = ledger["unrealized_amount_usd"] <= 0.005
    closed = ledger["period_end"] < as_of
    partial = ledger["realized_amount_usd"] > 0.005
    at_risk = (
        ~closed
        & ~full
        & (days_to_close <= ledger["risk_window_days"].fillna(7))
    )
    ledger["state"] = np.select(
        [
            ~ledger["enrolled"],
            full,
            closed & ~partial,
            closed & partial,
            at_risk,
            partial,
        ],
        [
            "FORFEITED_STRUCTURAL",
            "REDEEMED_FULL",
            "FORFEITED_FULL",
            "FORFEITED_PARTIAL",
            "AT_RISK",
            "REDEEMED_PARTIAL",
        ],
        default="ENTITLED",
    )
    ledger["computed_at"] = as_of
    ledger = ledger.rename(columns={"enrolled": "enrollment_flag"})
    ledger_columns = [
        "entitlement_id",
        "member_id",
        "product_id",
        "benefit_id",
        "benefit_name",
        "benefit_type",
        "cadence",
        "period_start",
        "period_end",
        "entitled_amount_usd",
        "realized_amount_usd",
        "unrealized_amount_usd",
        "state",
        "enrollment_flag",
        "days_to_period_close",
        "rules_version",
        "computed_at",
    ]
    ledger = ledger.loc[:, ledger_columns].sort_values(
        ["member_id", "period_start", "benefit_id"], kind="stable"
    ).reset_index(drop=True)

    trailing_start = as_of - pd.DateOffset(years=1)
    trailing = ledger.loc[
        (ledger["period_start"] >= trailing_start)
        & (ledger["period_start"] <= as_of)
    ].copy()
    trailing["structural"] = np.where(
        trailing["state"] == "FORFEITED_STRUCTURAL",
        trailing["unrealized_amount_usd"],
        0.0,
    )
    trailing["behavioral"] = np.where(
        trailing["state"].isin(["FORFEITED_FULL", "FORFEITED_PARTIAL"]),
        trailing["unrealized_amount_usd"],
        0.0,
    )
    summary = (
        trailing.groupby(["member_id", "product_id"], observed=True, as_index=False)
        .agg(
            realized_value_12m_usd=("realized_amount_usd", "sum"),
            entitled_value_12m_usd=("entitled_amount_usd", "sum"),
            unrealized_value_12m_usd=("unrealized_amount_usd", "sum"),
            structural_forfeiture_12m_usd=("structural", "sum"),
            behavioral_forfeiture_12m_usd=("behavioral", "sum"),
        )
    )
    member_fields = members[["member_id", "product_id", "member_since"]]
    fees = card_products[["product_id", "annual_fee_usd"]]
    summary = member_fields.merge(
        summary,
        on=["member_id", "product_id"],
        how="left",
        validate="one_to_one",
    ).merge(fees, on="product_id", how="left", validate="many_to_one")
    value_columns = [
        "realized_value_12m_usd",
        "entitled_value_12m_usd",
        "unrealized_value_12m_usd",
        "structural_forfeiture_12m_usd",
        "behavioral_forfeiture_12m_usd",
    ]
    summary[value_columns] = summary[value_columns].fillna(0.0).round(2)
    summary["rvr_12m"] = (
        summary["realized_value_12m_usd"] / summary["annual_fee_usd"]
    ).fillna(0.0)
    summary["days_to_anniversary"] = [
        _next_anniversary_days(value, as_of) for value in summary["member_since"]
    ]
    summary["summary_month"] = as_of.to_period("M").start_time
    summary["computed_at"] = as_of
    summary = summary[
        [
            "summary_month",
            "member_id",
            "product_id",
            "annual_fee_usd",
            *value_columns,
            "rvr_12m",
            "days_to_anniversary",
            "computed_at",
        ]
    ]

    portfolio_source = ledger.copy()
    portfolio_source["forfeited_structural_usd"] = np.where(
        portfolio_source["state"] == "FORFEITED_STRUCTURAL",
        portfolio_source["unrealized_amount_usd"],
        0.0,
    )
    portfolio_source["forfeited_behavioral_usd"] = np.where(
        portfolio_source["state"].isin(["FORFEITED_FULL", "FORFEITED_PARTIAL"]),
        portfolio_source["unrealized_amount_usd"],
        0.0,
    )
    portfolio_source["at_risk_amount_usd"] = np.where(
        portfolio_source["state"] == "AT_RISK",
        portfolio_source["unrealized_amount_usd"],
        0.0,
    )
    portfolio = (
        portfolio_source.groupby(
            ["product_id", "benefit_id"], observed=True, as_index=False
        )
        .agg(
            entitled_amount_usd=("entitled_amount_usd", "sum"),
            realized_amount_usd=("realized_amount_usd", "sum"),
            forfeited_structural_usd=("forfeited_structural_usd", "sum"),
            forfeited_behavioral_usd=("forfeited_behavioral_usd", "sum"),
            at_risk_amount_usd=("at_risk_amount_usd", "sum"),
        )
    )
    portfolio["breakage_rate"] = np.divide(
        portfolio["entitled_amount_usd"] - portfolio["realized_amount_usd"],
        portfolio["entitled_amount_usd"],
        out=np.zeros(len(portfolio), dtype=float),
        where=portfolio["entitled_amount_usd"].to_numpy() > 0,
    )
    portfolio["as_of_date"] = as_of
    portfolio["computed_at"] = as_of
    portfolio = portfolio[
        [
            "as_of_date",
            "product_id",
            "benefit_id",
            "entitled_amount_usd",
            "realized_amount_usd",
            "forfeited_structural_usd",
            "forfeited_behavioral_usd",
            "at_risk_amount_usd",
            "breakage_rate",
            "computed_at",
        ]
    ]

    imbalance = (
        ledger["entitled_amount_usd"]
        - ledger["realized_amount_usd"]
        - ledger["unrealized_amount_usd"]
    ).abs()
    if (float(imbalance.max()) if not imbalance.empty else 0.0) > 0.01:
        raise ValueError("Offline ledger failed cent-precision balance invariant")
    return LedgerTables(ledger, summary, portfolio)
