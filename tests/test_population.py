"""Distribution and leakage-boundary tests for member generation."""

from __future__ import annotations

import unittest

import numpy as np

from simulator.config import SimulationConfig
from simulator.population import generate_population


class PopulationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        config = SimulationConfig.for_profile("test").with_overrides(n_members=20_000)
        cls.population = generate_population(config, np.random.default_rng(42))

    def test_product_mix_matches_design(self) -> None:
        actual = self.population.members["product_id"].value_counts(normalize=True)
        expected = {"PLAT": 0.30, "GOLD": 0.45, "GREEN": 0.25}
        for product, target in expected.items():
            self.assertAlmostEqual(float(actual[product]), target, delta=0.02)

    def test_archetype_mix_matches_design(self) -> None:
        actual = self.population.latent["archetype"].value_counts(normalize=True)
        expected = {
            "ROAD_WARRIOR": 0.12,
            "URBAN_OPTIMIZER": 0.23,
            "ASPIRATIONAL": 0.25,
            "PASSIVE_AFFLUENT": 0.25,
            "DORMANT": 0.15,
        }
        for archetype, target in expected.items():
            self.assertAlmostEqual(float(actual[archetype]), target, delta=0.02)

    def test_engagement_ordering_is_recovered(self) -> None:
        theta = self.population.latent.groupby("archetype")["theta"].mean()
        self.assertGreater(theta["ROAD_WARRIOR"], theta["URBAN_OPTIMIZER"])
        self.assertGreater(theta["URBAN_OPTIMIZER"], theta["DORMANT"])

    def test_latent_features_do_not_leak_to_public_member_table(self) -> None:
        forbidden = {
            "archetype",
            "theta",
            "response_segment",
            *(f"weight_{name}" for name in (
                "airline",
                "lodging",
                "dining",
                "grocery",
                "rideshare",
                "streaming",
                "electronics",
                "retail",
                "other",
            )),
        }
        self.assertTrue(forbidden.isdisjoint(self.population.members.columns))

    def test_every_member_benefit_has_one_enrollment_state(self) -> None:
        keys = self.population.enrollments[
            ["member_id", "product_id", "benefit_id"]
        ]
        self.assertFalse(keys.duplicated().any())
        self.assertTrue(
            set(self.population.enrollments["enrollment_status"])
            <= {"ENROLLED", "NOT_ENROLLED"}
        )


if __name__ == "__main__":
    unittest.main()