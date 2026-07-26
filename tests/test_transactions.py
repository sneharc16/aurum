"""Tests for transaction distributions, timestamps, refunds, and repeatability."""

from __future__ import annotations

import unittest

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from simulator.config import SimulationConfig
from simulator.population import generate_population
from simulator.transactions import generate_base_transactions


class TransactionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.config = SimulationConfig.for_profile("test").with_overrides(
            n_members=500,
            start_date="2026-01-01",
            end_date="2026-06-30",
        )
        population = generate_population(cls.config, np.random.default_rng(7))
        cls.members = population.members
        cls.latent = population.latent
        cls.transactions = generate_base_transactions(
            cls.members,
            cls.latent,
            cls.config,
            np.random.default_rng(8),
        )

    def test_ticket_size_means_are_calibrated(self) -> None:
        purchases = self.transactions.loc[
            self.transactions["transaction_type"] == "PURCHASE"
        ]
        actual = purchases.groupby("mcc_group")["amount_usd"].mean()
        expected = {
            "airline": 420.0,
            "lodging": 310.0,
            "dining": 68.0,
            "grocery": 95.0,
            "rideshare": 24.0,
            "streaming": 17.0,
            "electronics": 310.0,
            "retail": 125.0,
            "other": 75.0,
        }
        for category, target in expected.items():
            relative_error = abs(float(actual[category]) - target) / target
            self.assertLess(relative_error, 0.12, category)

    def test_refunds_reference_purchases(self) -> None:
        purchases = set(
            self.transactions.loc[
                self.transactions["transaction_type"] == "PURCHASE", "txn_id"
            ]
        )
        refunds = self.transactions.loc[
            self.transactions["transaction_type"] == "REFUND"
        ]
        self.assertTrue(set(refunds["original_txn_id"]) <= purchases)
        self.assertTrue((refunds["amount_usd"] < 0).all())

    def test_timestamps_stay_inside_observation_window(self) -> None:
        self.assertGreaterEqual(
            self.transactions["event_ts"].min(),
            pd.Timestamp(self.config.start_date),
        )
        self.assertLess(
            self.transactions["event_ts"].max(),
            pd.Timestamp(self.config.end_date) + pd.Timedelta(days=1),
        )

    def test_same_seed_reproduces_identical_transactions(self) -> None:
        first = generate_base_transactions(
            self.members.iloc[:20],
            self.latent.iloc[:20],
            self.config,
            np.random.default_rng(99),
        )
        second = generate_base_transactions(
            self.members.iloc[:20],
            self.latent.iloc[:20],
            self.config,
            np.random.default_rng(99),
        )
        assert_frame_equal(first, second)


if __name__ == "__main__":
    unittest.main()