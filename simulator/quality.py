"""Internal-consistency and distribution-moment checks for synthetic runs."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Mapping

import numpy as np
import pandas as pd


@dataclass(slots=True)
class StreamingQualityAccumulator:
    """Aggregate quality evidence without retaining a full persisted run."""

    members: pd.DataFrame
    latent: pd.DataFrame
    benefit_catalog: pd.DataFrame
    organic_amount: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    organic_count: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    entitled_by_cadence: dict[str, float] = field(
        default_factory=lambda: defaultdict(float)
    )
    redeemed_by_cadence: dict[str, float] = field(
        default_factory=lambda: defaultdict(float)
    )
    treated_count: int = 0
    nudge_count: int = 0
    churn_count: int = 0
    membership_count: int = 0
    orphan_redemptions: int = 0
    orphan_nudge_outcomes: int = 0
    max_ledger_overage: float = 0.0

    def update(
        self,
        raw_chunk: Mapping[str, pd.DataFrame],
        truth_chunk: Mapping[str, pd.DataFrame],
    ) -> None:
        transactions = raw_chunk["fact_transactions"]
        redemptions = raw_chunk["fact_redemptions"]
        nudges = raw_chunk["fact_nudges"]
        membership = raw_chunk["fact_membership_events"]
        entitlements = truth_chunk["entitlement_periods"]

        if not transactions.empty:
            organic = transactions.loc[
                transactions["txn_id"].str.startswith("T")
                & (transactions["transaction_type"] == "PURCHASE")
            ]
            grouped = organic.groupby("mcc_group", observed=True)["amount_usd"].agg(
                ["sum", "count"]
            )
            for category, row in grouped.iterrows():
                self.organic_amount[str(category)] += float(row["sum"])
                self.organic_count[str(category)] += int(row["count"])
            if not redemptions.empty:
                self.orphan_redemptions += int(
                    (~redemptions["txn_id"].isin(set(transactions["txn_id"]))).sum()
                )

        if not nudges.empty:
            self.treated_count += int(nudges["treated"].sum())
            self.nudge_count += len(nudges)
            outcome_ids = nudges.loc[
                nudges["redeemed_within_14d"], "outcome_redemption_id"
            ].dropna()
            known_redemptions = (
                set(redemptions["redemption_id"]) if not redemptions.empty else set()
            )
            self.orphan_nudge_outcomes += int(
                (~outcome_ids.isin(known_redemptions)).sum()
            )
        self.churn_count += int((membership["event_type"] == "CHURN").sum())
        self.membership_count += len(membership)

        if not entitlements.empty:
            overage = np.maximum(
                0.0,
                entitlements["redeemed_amount_usd"].to_numpy()
                - entitlements["entitled_amount_usd"].to_numpy(),
            )
            self.max_ledger_overage = max(
                self.max_ledger_overage,
                float(overage.max(initial=0.0)),
            )
            closed = entitlements.loc[
                entitlements["enrolled"]
                & entitlements["state_as_of_end"].isin(
                    ["REDEEMED_FULL", "FORFEITED_FULL", "FORFEITED_PARTIAL"]
                )
            ].merge(
                self.benefit_catalog[["product_id", "benefit_id", "cadence"]],
                on=["product_id", "benefit_id"],
                how="left",
                validate="many_to_one",
            )
            totals = closed.groupby("cadence", observed=True)[
                ["entitled_amount_usd", "redeemed_amount_usd"]
            ].sum()
            for cadence, row in totals.iterrows():
                self.entitled_by_cadence[str(cadence)] += float(
                    row["entitled_amount_usd"]
                )
                self.redeemed_by_cadence[str(cadence)] += float(
                    row["redeemed_amount_usd"]
                )

    def finalize(self) -> dict[str, object]:
        ticket_means = {
            category: round(self.organic_amount[category] / count, 2)
            for category, count in sorted(self.organic_count.items())
            if count
        }
        breakage = {
            cadence: round(
                1.0 - self.redeemed_by_cadence[cadence] / entitled,
                4,
            )
            for cadence, entitled in sorted(self.entitled_by_cadence.items())
            if entitled > 0
        }
        return {
            "product_mix": self.members["product_id"]
            .value_counts(normalize=True)
            .sort_index()
            .to_dict(),
            "archetype_mix": self.latent["archetype"]
            .value_counts(normalize=True)
            .sort_index()
            .to_dict(),
            "organic_ticket_mean_usd": ticket_means,
            "behavioral_breakage_by_cadence": breakage,
            "randomized_treatment_share": (
                self.treated_count / self.nudge_count if self.nudge_count else None
            ),
            "simulated_churn_rate": (
                self.churn_count / self.membership_count
                if self.membership_count
                else None
            ),
            "orphan_redemptions": self.orphan_redemptions,
            "orphan_nudge_outcomes": self.orphan_nudge_outcomes,
            "max_ledger_overage_usd": round(self.max_ledger_overage, 6),
            "validation_mode": "streaming_full_run",
            "all_data_is_synthetic": True,
        }


def _safe_mean(series: pd.Series) -> float | None:
    return None if series.empty else float(series.mean())


def calculate_quality_metrics(
    raw: Mapping[str, pd.DataFrame],
    truth: Mapping[str, pd.DataFrame],
) -> dict[str, object]:
    """Calculate judge-reproducible simulation quality metrics."""

    members = raw["dim_member"]
    transactions = raw.get("fact_transactions", pd.DataFrame())
    redemptions = raw.get("fact_redemptions", pd.DataFrame())
    nudges = raw.get("fact_nudges", pd.DataFrame())
    membership_events = raw.get("fact_membership_events", pd.DataFrame())
    entitlements = truth.get("entitlement_periods", pd.DataFrame())
    latent = truth["member_latent"]

    product_mix = members["product_id"].value_counts(normalize=True).sort_index().to_dict()
    archetype_mix = latent["archetype"].value_counts(normalize=True).sort_index().to_dict()

    if transactions.empty:
        ticket_means: dict[str, float] = {}
        orphan_redemptions = 0
    else:
        organic = transactions.loc[
            transactions["txn_id"].str.startswith("T")
            & (transactions["transaction_type"] == "PURCHASE")
        ]
        ticket_means = (
            organic.groupby("mcc_group", observed=True)["amount_usd"]
            .mean()
            .round(2)
            .to_dict()
        )
        transaction_ids = set(transactions["txn_id"])
        orphan_redemptions = (
            0
            if redemptions.empty
            else int((~redemptions["txn_id"].isin(transaction_ids)).sum())
        )

    if entitlements.empty:
        max_ledger_overage = 0.0
        breakage_by_cadence: dict[str, float] = {}
    else:
        max_ledger_overage = float(
            np.maximum(
                0.0,
                entitlements["redeemed_amount_usd"].to_numpy()
                - entitlements["entitled_amount_usd"].to_numpy(),
            ).max(initial=0.0)
        )
        closed_behavioral = entitlements.loc[
            entitlements["enrolled"]
            & entitlements["state_as_of_end"].isin(
                ["REDEEMED_FULL", "FORFEITED_FULL", "FORFEITED_PARTIAL"]
            )
        ].copy()
        if closed_behavioral.empty:
            breakage_by_cadence = {}
        else:
            benefit_catalog = raw["dim_benefit_catalog"][
                ["product_id", "benefit_id", "cadence"]
            ]
            closed_behavioral = closed_behavioral.merge(
                benefit_catalog,
                on=["product_id", "benefit_id"],
                how="left",
                validate="many_to_one",
            )
            totals = closed_behavioral.groupby("cadence", observed=True)[
                ["entitled_amount_usd", "redeemed_amount_usd"]
            ].sum()
            breakage_by_cadence = (
                1.0 - totals["redeemed_amount_usd"] / totals["entitled_amount_usd"]
            ).round(4).to_dict()

    if nudges.empty:
        treatment_share = None
        nudge_outcome_orphans = 0
    else:
        treatment_share = _safe_mean(nudges["treated"].astype(float))
        outcome_ids = nudges.loc[
            nudges["redeemed_within_14d"], "outcome_redemption_id"
        ].dropna()
        known_redemptions = (
            set(redemptions["redemption_id"]) if not redemptions.empty else set()
        )
        nudge_outcome_orphans = int((~outcome_ids.isin(known_redemptions)).sum())

    churn_rate = (
        None
        if membership_events.empty
        else float((membership_events["event_type"] == "CHURN").mean())
    )
    return {
        "product_mix": product_mix,
        "archetype_mix": archetype_mix,
        "organic_ticket_mean_usd": ticket_means,
        "behavioral_breakage_by_cadence": breakage_by_cadence,
        "randomized_treatment_share": treatment_share,
        "simulated_churn_rate": churn_rate,
        "orphan_redemptions": orphan_redemptions,
        "orphan_nudge_outcomes": nudge_outcome_orphans,
        "max_ledger_overage_usd": round(max_ledger_overage, 6),
    }


def validate_quality_metrics(metrics: Mapping[str, object], n_members: int) -> None:
    """Raise with actionable messages when invariants fail."""

    errors: list[str] = []
    if int(metrics["orphan_redemptions"]) != 0:
        errors.append(f"{metrics['orphan_redemptions']} redemptions lack transactions")
    if int(metrics["orphan_nudge_outcomes"]) != 0:
        errors.append(f"{metrics['orphan_nudge_outcomes']} nudge outcomes lack redemptions")
    if float(metrics["max_ledger_overage_usd"]) > 0.01:
        errors.append("redeemed value exceeds entitlement by more than one cent")

    treatment = metrics["randomized_treatment_share"]
    if treatment is not None and n_members >= 100 and not 0.42 <= float(treatment) <= 0.58:
        errors.append(f"randomized treatment share is implausible: {treatment:.3f}")
    churn = metrics["simulated_churn_rate"]
    if churn is not None and n_members >= 500 and not 0.07 <= float(churn) <= 0.15:
        errors.append(f"portfolio churn is outside tolerance: {churn:.3f}")
    if errors:
        raise ValueError("Simulation quality validation failed: " + "; ".join(errors))