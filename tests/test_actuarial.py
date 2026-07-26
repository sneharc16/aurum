"""Mathematical tests for protection and lounge expected-value engines."""

from __future__ import annotations

import unittest

import numpy as np
import pandas as pd

from actuarial.lounge import LoungeValuationModel
from actuarial.protection import (
    beta_binomial_claim_rate,
    limited_expected_lognormal,
)


class ProtectionValuationTests(unittest.TestCase):
    def test_limited_expected_value_matches_monte_carlo(self) -> None:
        rng = np.random.default_rng(42)
        mu = float(np.log(180.0))
        sigma = 0.6
        cap = 500.0
        exact = float(limited_expected_lognormal(mu, sigma, cap))
        losses = rng.lognormal(mu, sigma, size=400_000)
        monte_carlo = float(np.minimum(losses, cap).mean())
        self.assertAlmostEqual(exact, monte_carlo, delta=0.8)

    def test_limited_expected_value_respects_cap(self) -> None:
        values = limited_expected_lognormal(
            np.log(np.array([10.0, 100.0, 1_000.0])),
            0.5,
            300.0,
        )
        self.assertTrue((values > 0).all())
        self.assertTrue((values <= 300.0).all())

    def test_empirical_bayes_rate_is_shrunk_and_bounded(self) -> None:
        rates = beta_binomial_claim_rate(
            np.array([0.0, 1.0, 8.0]),
            np.array([0.0, 3.0, 10.0]),
            alpha=1.5,
            beta=6.0,
        )
        self.assertTrue(((rates >= 0.0) & (rates <= 1.0)).all())
        self.assertGreater(rates[1], rates[0])
        self.assertGreater(rates[2], rates[1])


class LoungeModelTests(unittest.TestCase):
    def test_poisson_model_recovers_travel_relationship(self) -> None:
        rng = np.random.default_rng(17)
        n = 4_000
        airline_txns = rng.poisson(2.5, size=n)
        airline_spend = airline_txns * rng.lognormal(np.log(350.0), 0.4, size=n)
        tenure = rng.uniform(0.0, 8.0, size=n)
        log_txns = np.log1p(airline_txns)
        log_spend = np.log1p(airline_spend)
        rate = np.exp(-2.2 + 0.75 * log_txns + 0.08 * log_spend + 0.025 * tenure)
        actual = rng.poisson(rate)
        frame = pd.DataFrame(
            {
                "member_id": [f"M{i:08d}" for i in range(n)],
                "month": pd.Timestamp("2026-06-01"),
                "actual_visits": actual,
                "log_airline_txns": log_txns,
                "log_airline_spend": log_spend,
                "tenure_years": tenure,
            }
        )
        model = LoungeValuationModel(alpha=0.001)
        report = model.fit(frame)
        predicted = model.predict_value(frame)
        correlation = np.corrcoef(rate, predicted["expected_visits"])[0, 1]
        self.assertGreater(correlation, 0.90)
        self.assertLess(report.mean_poisson_deviance, 1.5)
        self.assertTrue((predicted["unrealized_lounge_value_usd"] >= 0).all())


if __name__ == "__main__":
    unittest.main()
