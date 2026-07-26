"""Executable tests for calibrated predictive and causal model contracts."""

from __future__ import annotations

import unittest

import numpy as np
import pandas as pd
from scipy.special import expit

from ml.churn import (
    CHURN_CATEGORICAL,
    CHURN_NUMERIC,
    ChurnHazardModel,
    temporal_churn_split,
)
from ml.features import (
    REDEMPTION_CONTRACT,
    UPLIFT_CONTRACT,
    build_uplift_features,
)
from ml.redemption import RedemptionPropensityModel, temporal_split
from ml.uplift import (
    XLearner,
    qini_against_known_oracle,
    qini_coefficient,
    uplift_at_k,
)


class RedemptionModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rng = np.random.default_rng(42)
        n = 4_200
        period_end = pd.date_range("2024-01-01", "2026-06-30", periods=n)
        frame = pd.DataFrame(
            {
                "member_id": [f"M{i % 900:08d}" for i in range(n)],
                "product_id": rng.choice(["PLAT", "GOLD", "GREEN"], n),
                "benefit_id": rng.choice(
                    ["DINING", "AIR_CREDIT", "DIGITAL_ENT"], n
                ),
                "period_start": period_end - pd.Timedelta(days=30),
                "period_end": period_end,
                "days_to_period_close": rng.integers(5, 46, n),
                "cap_usd": rng.choice([10.0, 25.0, 100.0, 200.0], n),
                "remaining_cap_usd": rng.uniform(1.0, 200.0, n),
                "enrollment_flag": rng.binomial(1, 0.82, n),
                "prior_benefit_redemption_rate_eb": rng.beta(3.0, 2.5, n),
                "prior_rvr": rng.gamma(2.0, 0.45, n),
                "forfeiture_streak": rng.integers(0, 5, n),
                "affinity_spend_share_90d": rng.beta(2.0, 5.0, n),
                "days_since_category_txn": rng.exponential(35.0, n),
                "app_sessions_30d": rng.poisson(4.0, n),
                "push_opt_in": rng.binomial(1, 0.78, n),
                "nudges_received_90d": rng.poisson(2.5, n),
                "month": period_end.month,
                "is_semiannual_cliff_month": period_end.month.isin([6, 12]).astype(int),
                "cadence": rng.choice(
                    ["MONTHLY", "QUARTERLY", "ANNUAL_CALENDAR"], n
                ),
            }
        )
        logit = (
            -2.5
            + 3.8 * frame["prior_benefit_redemption_rate_eb"]
            + 2.8 * frame["affinity_spend_share_90d"]
            + 0.10 * frame["app_sessions_30d"]
            - 0.44 * frame["forfeiture_streak"]
            - 0.016 * frame["days_since_category_txn"]
            + 0.72 * frame["enrollment_flag"]
        )
        frame["redeemed_half_by_close"] = rng.binomial(1, expit(logit))
        cls.frames = temporal_split(
            frame,
            train_end="2025-06-30",
            validation_end="2025-12-31",
        )

    def test_temporal_split_has_no_overlap(self) -> None:
        self.assertLessEqual(
            self.frames.train["period_end"].max(),
            self.frames.validation["period_end"].min(),
        )
        self.assertLessEqual(
            self.frames.validation["period_end"].max(),
            self.frames.test["period_end"].min(),
        )

    def test_calibrated_model_produces_economic_probabilities(self) -> None:
        model = RedemptionPropensityModel(backend="sklearn")
        validation_metrics = model.fit(self.frames.train, self.frames.validation)
        test_metrics = model.score(self.frames.test)
        probability = model.predict_proba(self.frames.test)
        self.assertGreater(validation_metrics["roc_auc"], 0.72)
        self.assertGreater(test_metrics["roc_auc"], 0.70)
        self.assertLess(test_metrics["brier_score"], 0.24)
        self.assertTrue(((probability >= 0.0) & (probability <= 1.0)).all())
        expected = model.expected_forfeiture(self.frames.test)
        self.assertTrue((expected["expected_forfeiture_usd"] >= 0.0).all())


class ChurnModelTests(unittest.TestCase):
    def test_survival_fallback_ranks_churn_risk(self) -> None:
        rng = np.random.default_rng(9)
        n = 2_500
        frame = pd.DataFrame(
            {
                "rvr_12m": rng.gamma(2.0, 0.45, n),
                "unrealized_value_12m_usd": rng.gamma(2.0, 120.0, n),
                "structural_forfeiture_12m_usd": rng.gamma(1.2, 30.0, n),
                "behavioral_forfeiture_12m_usd": rng.gamma(1.5, 55.0, n),
                "days_to_anniversary": rng.integers(1, 366, n),
                "service_complaints_12m": rng.poisson(0.35, n),
                "tenure_days": rng.integers(30, 3_600, n),
                "product_id": rng.choice(["PLAT", "GOLD", "GREEN"], n),
                "spend_tier": rng.choice(["LOW", "MEDIUM", "HIGH"], n),
                "tenure_band": rng.choice(["NEW", "ESTABLISHED", "LOYAL"], n),
                "outcome_ts": pd.date_range("2026-07-01", periods=n, freq="h"),
            }
        )
        p = expit(
            -1.8
            - 2.1 * frame["rvr_12m"]
            + 0.004 * frame["structural_forfeiture_12m_usd"]
            + 0.45 * frame["service_complaints_12m"]
        )
        frame["event_observed"] = rng.binomial(1, p)
        risk_latent = np.clip(p, 0.01, 0.99)
        frame["time_days"] = np.maximum(
            1.0,
            rng.exponential(260.0 / (0.3 + 4.5 * risk_latent), n),
        )
        model = ChurnHazardModel(backend="sklearn")
        metrics = model.fit(frame)
        self.assertGreater(metrics["sanity_roc_auc"], 0.70)
        self.assertGreater(metrics["harrell_c_index"], 0.60)
        prediction = model.predict_churn_probability(frame.iloc[:100])
        self.assertTrue(((prediction >= 0.0) & (prediction <= 1.0)).all())
        self.assertEqual(
            set(CHURN_NUMERIC + CHURN_CATEGORICAL)
            - set(frame.columns),
            set(),
        )
        train, test = temporal_churn_split(frame)
        self.assertLessEqual(train["outcome_ts"].max(), test["outcome_ts"].min())


class UpliftModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rng = np.random.default_rng(77)
        n = 5_000
        rvr = rng.uniform(0.1, 1.8, n)
        dollars = rng.uniform(5.0, 220.0, n)
        privacy = rng.binomial(1, 0.14, n)
        treatment = rng.binomial(1, 0.5, n)
        true_uplift = np.where(
            (rvr > 0.42) & (rvr < 0.95) & (dollars > 55.0),
            0.24,
            0.0,
        )
        true_uplift = np.where(privacy == 1, -0.06, true_uplift)
        baseline = np.clip(0.07 + 0.38 * np.minimum(rvr, 1.0), 0.03, 0.62)
        probability = np.clip(baseline + treatment * true_uplift, 0.01, 0.95)
        frame = pd.DataFrame(
            {
                "dollars_at_risk_usd": dollars,
                "nudges_received_90d": rng.poisson(2.5, n),
                "rvr_12m": rvr,
                "prior_benefit_redemptions_365d": rng.poisson(2.0, n),
                "affinity_spend_share_90d": rng.beta(2.0, 4.0, n),
                "days_since_category_txn": rng.exponential(25.0, n),
                "app_sessions_30d": rng.poisson(5.0, n),
                "app_sessions_90d": rng.poisson(14.0, n),
                "nudge_open_rate_90d": rng.beta(3.0, 3.0, n),
                "prior_nudge_response_rate_365d": rng.beta(3.0, 3.0, n),
                "annual_fee_usd": rng.choice([150.0, 325.0, 895.0], n),
                "days_to_anniversary": rng.integers(1, 366, n),
                "push_opt_in": rng.binomial(1, 0.8, n),
                "privacy_sensitive": privacy,
                "channel": rng.choice(["push", "email", "in_app"], n),
                "benefit_id": rng.choice(
                    ["DINING", "AIR_CREDIT", "DIGITAL_ENT"], n
                ),
                "product_id": rng.choice(["PLAT", "GOLD", "GREEN"], n),
                "spend_tier": rng.choice(["LOW", "MEDIUM", "HIGH"], n),
                "tenure_band": rng.choice(["NEW", "ESTABLISHED", "LOYAL"], n),
                "treated": treatment,
                "redeemed_within_14d": rng.binomial(1, probability),
                "eligible_ts": pd.date_range("2025-01-01", periods=n, freq="h"),
                "true_uplift": true_uplift,
            }
        )
        cls.train = frame.iloc[:3_500].copy()
        cls.test = frame.iloc[3_500:].copy()

    def test_xlearner_recovers_heterogeneous_effect(self) -> None:
        self.assertEqual(
            set(UPLIFT_CONTRACT.all_features) - set(self.train.columns),
            set(),
        )
        model = XLearner(backend="sklearn").fit(self.train)
        score = model.predict(self.test)
        correlation = np.corrcoef(score, self.test["true_uplift"])[0, 1]
        self.assertGreater(correlation, 0.30)
        top = uplift_at_k(
            self.test["redeemed_within_14d"].to_numpy(),
            self.test["treated"].to_numpy(),
            score,
            0.30,
        )
        overall = (
            self.test.loc[self.test["treated"] == 1, "redeemed_within_14d"].mean()
            - self.test.loc[self.test["treated"] == 0, "redeemed_within_14d"].mean()
        )
        self.assertGreater(top, overall)
        self.assertGreater(
            qini_coefficient(
                self.test["redeemed_within_14d"].to_numpy(),
                self.test["treated"].to_numpy(),
                score,
            ),
            0.0,
        )
        oracle_qini = qini_against_known_oracle(
            self.test["redeemed_within_14d"].to_numpy(),
            self.test["treated"].to_numpy(),
            score,
            self.test["true_uplift"].to_numpy(),
        )
        self.assertGreater(oracle_qini, 0.0)

    def test_feature_cutoff_excludes_future_events(self) -> None:
        nudges = pd.DataFrame(
            {
                "nudge_id": ["N1", "N2"],
                "member_id": ["M1", "M1"],
                "benefit_id": ["DINING", "DINING"],
                "channel": ["push", "push"],
                "eligible_ts": pd.to_datetime(["2026-01-15", "2026-02-15"]),
                "treated": [0, 1],
                "opened": [False, True],
                "redeemed_within_14d": [False, True],
                "dollars_at_risk_usd": [25.0, 25.0],
                "nudges_received_90d": [2, 3],
            }
        )
        members = pd.DataFrame(
            {
                "member_id": ["M1"],
                "member_since": pd.to_datetime(["2024-10-10"]),
                "spend_tier": ["MEDIUM"],
                "tenure_band": ["ESTABLISHED"],
                "push_opt_in": [True],
                "privacy_sensitive": [False],
            }
        )
        summary = pd.DataFrame(
            {
                "member_id": ["M1"],
                "summary_month": pd.to_datetime(["2026-06-01"]),
                "product_id": ["GOLD"],
                "annual_fee_usd": [325.0],
            }
        )
        transactions = pd.DataFrame(
            {
                "member_id": ["M1", "M1"],
                "transaction_type": ["PURCHASE", "PURCHASE"],
                "mcc_group": ["dining", "dining"],
                "event_ts": pd.to_datetime(["2026-01-10", "2026-01-20"]),
                "amount_usd": [40.0, 60.0],
            }
        )
        app_events = pd.DataFrame(
            {
                "member_id": ["M1", "M1"],
                "event_ts": pd.to_datetime(["2026-01-11", "2026-01-21"]),
            }
        )
        redemptions = pd.DataFrame(
            {
                "member_id": ["M1", "M1"],
                "benefit_id": ["DINING", "DINING"],
                "matched_ts": pd.to_datetime(["2026-01-09", "2026-01-22"]),
                "matched_amount_usd": [10.0, 10.0],
            }
        )
        catalog = pd.DataFrame(
            {
                "product_id": ["GOLD"],
                "benefit_id": ["DINING"],
                "eligible_mcc_groups": [("dining",)],
            }
        )
        features = build_uplift_features(
            nudges,
            members,
            summary,
            transactions=transactions,
            app_events=app_events,
            redemptions=redemptions,
            benefit_catalog=catalog,
        )
        first = features.sort_values("eligible_ts").iloc[0]
        self.assertEqual(first["app_sessions_30d"], 1.0)
        self.assertEqual(first["prior_benefit_redemptions_365d"], 1.0)
        self.assertAlmostEqual(first["rvr_12m"], 10.0 / 325.0)
        self.assertEqual(first["feature_cutoff_ts"], first["eligible_ts"])


if __name__ == "__main__":
    unittest.main()
