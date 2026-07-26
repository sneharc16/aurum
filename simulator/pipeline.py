"""End-to-end orchestration for Phase 1 synthetic data generation."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from simulator.actuarial_events import (
    generate_lounge_activity,
    generate_protection_activity,
)
from simulator.benefits import generate_benefit_activity
from simulator.catalog import benefit_catalog, card_products, mcc_map
from simulator.churn import generate_churn_activity
from simulator.config import SimulationConfig
from simulator.engagement import generate_engagement_activity
from simulator.population import generate_population
from simulator.quality import (
    StreamingQualityAccumulator,
    calculate_quality_metrics,
    validate_quality_metrics,
)
from simulator.storage import DatasetWriter
from simulator.transactions import generate_base_transactions


@dataclass(slots=True)
class SimulationResult:
    """Materialized test result or persisted-run summary."""

    raw_tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    ground_truth_tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    row_counts: dict[str, int] = field(default_factory=dict)
    quality_metrics: dict[str, object] = field(default_factory=dict)
    output_dir: str | None = None


def _concat(frames: list[pd.DataFrame]) -> pd.DataFrame:
    nonempty = [frame for frame in frames if not frame.empty]
    return pd.concat(nonempty, ignore_index=True) if nonempty else pd.DataFrame()


def run_simulation(
    config: SimulationConfig,
    *,
    clean_output: bool = False,
) -> SimulationResult:
    """Generate every Phase 1 table with isolated, reproducible random streams."""

    writer = DatasetWriter(config.output_dir, config.write_parquet)
    writer.prepare(clean=clean_output)
    n_chunks = int(np.ceil(config.n_members / config.chunk_size))
    seeds = np.random.SeedSequence(config.seed).spawn(n_chunks + 1)
    population = generate_population(config, np.random.default_rng(seeds[0]))

    dimensions = {
        "dim_member": population.members,
        "dim_card_product": card_products(),
        "dim_benefit_catalog": benefit_catalog(),
        "dim_mcc_map": mcc_map(),
        "fact_card_holdings": population.card_holdings,
        "fact_benefit_enrollments": population.enrollments,
    }
    for name, frame in dimensions.items():
        writer.write("raw", name, frame)
    writer.write("ground_truth", "member_latent", population.latent)

    collected_raw: dict[str, list[pd.DataFrame]] = {
        name: [frame] for name, frame in dimensions.items()
    }
    collected_truth: dict[str, list[pd.DataFrame]] = {
        "member_latent": [population.latent]
    }
    calibrated_intercepts: list[float] = []
    streaming_quality = StreamingQualityAccumulator(
        population.members,
        population.latent,
        dimensions["dim_benefit_catalog"],
    )

    for chunk_number in range(n_chunks):
        start = chunk_number * config.chunk_size
        stop = min((chunk_number + 1) * config.chunk_size, config.n_members)
        member_chunk = population.members.iloc[start:stop].reset_index(drop=True)
        member_ids = set(member_chunk["member_id"])
        latent_chunk = population.latent.iloc[start:stop].reset_index(drop=True)
        enrollment_chunk = population.enrollments.loc[
            population.enrollments["member_id"].isin(member_ids)
        ].reset_index(drop=True)
        rng = np.random.default_rng(seeds[chunk_number + 1])

        base_transactions = generate_base_transactions(
            member_chunk, latent_chunk, config, rng
        )
        benefit = generate_benefit_activity(
            member_chunk,
            latent_chunk,
            enrollment_chunk,
            dimensions["dim_benefit_catalog"],
            config,
            rng,
        )
        engagement = generate_engagement_activity(
            member_chunk,
            latent_chunk,
            benefit.entitlements_truth,
            dimensions["dim_benefit_catalog"],
            config,
            rng,
        )
        transactions = _concat(
            [
                base_transactions,
                benefit.qualifying_transactions,
                engagement.response_transactions,
            ]
        )
        if not transactions.empty:
            transactions = transactions.sort_values(
                ["member_id", "event_ts", "txn_id"], kind="stable"
            ).reset_index(drop=True)
        redemptions = _concat(
            [benefit.redemptions, engagement.response_redemptions]
        )
        lounge = generate_lounge_activity(member_chunk, transactions, config, rng)
        protection = generate_protection_activity(
            member_chunk, latent_chunk, transactions, config, rng
        )
        churn = generate_churn_activity(
            member_chunk,
            latent_chunk,
            engagement.updated_entitlements_truth,
            lounge.visits,
            protection.claims,
            config,
            rng,
        )
        calibrated_intercepts.append(churn.calibrated_intercept)

        raw_chunk = {
            "fact_transactions": transactions,
            "fact_redemptions": redemptions,
            "fact_lounge_visits": lounge.visits,
            "fact_protection_claims": protection.claims,
            "fact_app_events": engagement.app_events,
            "fact_nudges": engagement.nudges,
            "fact_membership_events": churn.membership_events,
        }
        truth_chunk = {
            "entitlement_periods": engagement.updated_entitlements_truth,
            "lounge_expectations": lounge.expectations_truth,
            "protection_events": protection.events_truth,
            "nudge_effects": engagement.nudge_truth,
            "churn_outcomes": churn.churn_truth,
        }
        streaming_quality.update(raw_chunk, truth_chunk)
        for name, frame in raw_chunk.items():
            writer.write("raw", name, frame)
            if not config.write_parquet:
                collected_raw.setdefault(name, []).append(frame)
        for name, frame in truth_chunk.items():
            writer.write("ground_truth", name, frame)
            if not config.write_parquet:
                collected_truth.setdefault(name, []).append(frame)

    if config.write_parquet:
        quality_metrics = streaming_quality.finalize()
        validate_quality_metrics(quality_metrics, config.n_members)
        raw_tables: dict[str, pd.DataFrame] = {}
        truth_tables: dict[str, pd.DataFrame] = {}
    else:
        raw_tables = {name: _concat(frames) for name, frames in collected_raw.items()}
        truth_tables = {
            name: _concat(frames) for name, frames in collected_truth.items()
        }
        quality_metrics = calculate_quality_metrics(raw_tables, truth_tables)
        validate_quality_metrics(quality_metrics, config.n_members)

    writer.write_manifest(config, quality_metrics, calibrated_intercepts)
    return SimulationResult(
        raw_tables=raw_tables,
        ground_truth_tables=truth_tables,
        row_counts=dict(writer.row_counts),
        quality_metrics=quality_metrics,
        output_dir=str(config.output_dir.resolve()) if config.write_parquet else None,
    )