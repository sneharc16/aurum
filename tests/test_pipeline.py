"""End-to-end simulator reconciliation and statistical-moment tests."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from simulator.config import SimulationConfig
from simulator.pipeline import run_simulation


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        config = SimulationConfig.for_profile("test").with_overrides(
            n_members=600,
            chunk_size=600,
            start_date="2025-07-01",
            end_date="2026-06-30",
            write_parquet=False,
        )
        cls.result = run_simulation(config)

    def test_ledger_and_causal_outcomes_reconcile(self) -> None:
        metrics = self.result.quality_metrics
        self.assertEqual(metrics["orphan_redemptions"], 0)
        self.assertEqual(metrics["orphan_nudge_outcomes"], 0)
        self.assertLessEqual(metrics["max_ledger_overage_usd"], 0.01)

    def test_portfolio_moments_are_in_target_ranges(self) -> None:
        metrics = self.result.quality_metrics
        self.assertGreaterEqual(metrics["randomized_treatment_share"], 0.45)
        self.assertLessEqual(metrics["randomized_treatment_share"], 0.55)
        self.assertGreaterEqual(metrics["simulated_churn_rate"], 0.09)
        self.assertLessEqual(metrics["simulated_churn_rate"], 0.13)
        monthly_breakage = metrics["behavioral_breakage_by_cadence"]["MONTHLY"]
        self.assertGreaterEqual(monthly_breakage, 0.40)
        self.assertLessEqual(monthly_breakage, 0.60)

    def test_uplift_truth_contains_persuadables_and_sleeping_dogs(self) -> None:
        truth = self.result.ground_truth_tables["nudge_effects"]
        means = truth.groupby("response_segment")["true_individual_uplift"].mean()
        self.assertGreater(means["PERSUADABLE"], 0.15)
        self.assertLess(means["SLEEPING_DOG"], -0.04)

    def test_rvr_is_negatively_related_to_churn_probability(self) -> None:
        truth = self.result.ground_truth_tables["churn_outcomes"]
        correlation = np.corrcoef(
            truth["rvr_12m"],
            truth["true_churn_probability"],
        )[0, 1]
        self.assertLess(correlation, -0.35)

    def test_ground_truth_columns_are_absent_from_raw_tables(self) -> None:
        raw_columns = {
            column
            for frame in self.result.raw_tables.values()
            for column in frame.columns
        }
        forbidden = {
            "true_theta",
            "true_affinity",
            "true_p_redeem",
            "true_individual_uplift",
            "true_churn_probability",
            "response_segment",
            "archetype",
        }
        self.assertTrue(forbidden.isdisjoint(raw_columns))

    def test_small_run_is_reproducible(self) -> None:
        config = SimulationConfig.for_profile("test").with_overrides(
            n_members=24,
            chunk_size=24,
            start_date="2026-04-01",
            end_date="2026-06-30",
            write_parquet=False,
        )
        first = run_simulation(config)
        second = run_simulation(config)
        for table in (
            "dim_member",
            "fact_transactions",
            "fact_nudges",
            "fact_membership_events",
        ):
            assert_frame_equal(first.raw_tables[table], second.raw_tables[table])

    def test_chunked_parquet_and_manifest_round_trip(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aurum-test-") as directory:
            config = SimulationConfig.for_profile("test", output_dir=directory).with_overrides(
                n_members=24,
                chunk_size=12,
                start_date="2026-04-01",
                end_date="2026-06-30",
                write_parquet=True,
            )
            result = run_simulation(config)
            root = Path(directory)
            manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
            parts = sorted((root / "raw" / "fact_transactions").glob("*.parquet"))
            transactions = pd.concat(
                [pd.read_parquet(path) for path in parts],
                ignore_index=True,
            )
            self.assertEqual(len(transactions), result.row_counts["raw/fact_transactions"])
            self.assertEqual(
                manifest["quality_metrics"]["validation_mode"],
                "streaming_full_run",
            )
            self.assertEqual(manifest["quality_metrics"]["orphan_redemptions"], 0)


if __name__ == "__main__":
    unittest.main()