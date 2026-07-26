"""Tests for probability transformations used by the data-generating process."""

from __future__ import annotations

import unittest

import numpy as np

from simulator.probability import calibrate_intercept, hazard_to_probability, sigmoid


class ProbabilityTests(unittest.TestCase):
    def test_hazard_transform_is_bounded_and_monotone(self) -> None:
        theta = np.linspace(0.0, 1.0, 1_001)
        probability = hazard_to_probability(theta, 0.55, 0.85, 0.8, 5.0)
        self.assertTrue(np.all(probability >= 0.0))
        self.assertTrue(np.all(probability <= 1.0))
        self.assertTrue(np.all(np.diff(probability) >= 0.0))
        self.assertAlmostEqual(float(probability[0]), 0.0)

    def test_hazard_transform_preserves_factor_direction(self) -> None:
        low = float(hazard_to_probability(0.5, 0.55, 0.85, 0.2, 5.0))
        high = float(hazard_to_probability(0.5, 0.55, 0.85, 0.9, 5.0))
        self.assertGreater(high, low)

    def test_intercept_calibration_hits_requested_mean(self) -> None:
        linear = np.linspace(-2.0, 2.0, 2_000)
        intercept = calibrate_intercept(linear, 0.11)
        achieved = float(sigmoid(linear + intercept).mean())
        self.assertAlmostEqual(achieved, 0.11, places=10)


if __name__ == "__main__":
    unittest.main()