"""Decision, experiment, and product-fit tests for the nudge plane."""

from __future__ import annotations

import unittest

import numpy as np
import pandas as pd

from nudge.bandit import ThompsonSlotBandit
from nudge.bq_writer import DECISION_SCHEMAS
from nudge.economics import EIVConfig, score_expected_incremental_value
from nudge.measurement import assign_measurement_holdout, measure_campaign
from nudge.optimizer import select_nudge_queue
from nudge.value_fit import (
    assign_next_best_action,
    best_lower_fee_product,
    counterfactual_product_fit,
)
from simulator.catalog import benefit_catalog, card_products


class ExpectedIncrementalValueTests(unittest.TestCase):
    def test_eiv_matches_specification(self) -> None:
        frame = pd.DataFrame(
            {
                "predicted_uplift": [0.25],
                "remaining_cap_usd": [100.0],
                "expected_spend_halo_usd": [200.0],
                "predicted_churn_probability": [0.30],
                "rvr_12m": [0.70],
                "nudges_sent_30d": [2],
            }
        )
        config = EIVConfig()
        result = score_expected_incremental_value(frame, config=config).iloc[0]
        expected_weight = 1.0 + 2.0 * 0.30
        expected_fatigue = 0.40 * np.exp(0.55 * 2)
        expected = 0.25 * (100.0 + 0.023 * 200.0) * expected_weight - expected_fatigue
        self.assertAlmostEqual(result["eiv_usd"], expected)

    def test_decision_tables_have_explicit_bigquery_schemas(self) -> None:
        self.assertEqual(
            set(DECISION_SCHEMAS),
            {
                "nudge_queue",
                "bandit_posteriors",
                "campaign_measurements",
                "value_fit_queue",
            },
        )


class QueueSelectionTests(unittest.TestCase):
    def test_guardrails_and_frequency_caps_are_hard(self) -> None:
        frame = pd.DataFrame(
            {
                "member_id": ["M1"] * 6 + ["M2", "M3"],
                "benefit_id": ["B1", "B2", "B3", "B4", "B5", "B6", "B1", "B1"],
                "channel": ["push", "email", "push", "email", "push", "email", "push", "push"],
                "action_type": [
                    "NUDGE",
                    "NUDGE",
                    "NUDGE",
                    "ENROLL_NOW",
                    "NUDGE",
                    "NUDGE",
                    "NUDGE",
                    "NUDGE",
                ],
                "ledger_state": [
                    "AT_RISK",
                    "AT_RISK",
                    "AT_RISK",
                    "FORFEITED_STRUCTURAL",
                    "FORFEITED_STRUCTURAL",
                    "AT_RISK",
                    "AT_RISK",
                    "AT_RISK",
                ],
                "channel_opt_in": [True, True, True, True, True, True, True, False],
                "predicted_uplift": [0.3, 0.2, -0.1, 0.2, 0.4, 0.1, 0.4, 0.4],
                "p_redeem": [0.2] * 8,
                "remaining_cap_usd": [100.0] * 8,
                "nudges_sent_7d": [0] * 6 + [2, 0],
                "nudges_sent_30d": [1] * 6 + [4, 0],
                "eiv_usd": [12.0, 11.0, 20.0, 10.0, 30.0, 9.0, 15.0, 15.0],
                "fatigue_cost_usd": [1.0] * 8,
                "retention_weight": [1.2] * 8,
            }
        )
        queue = select_nudge_queue(frame, queued_at="2026-07-26T10:00:00Z")
        m1 = queue.loc[queue["member_id"] == "M1"]
        self.assertLessEqual(len(m1), 2)
        self.assertTrue((queue["predicted_uplift"] >= 0.0).all())
        self.assertNotIn("M2", set(queue["member_id"]))
        self.assertNotIn("M3", set(queue["member_id"]))
        structural = queue.loc[
            queue["ledger_state"] == "FORFEITED_STRUCTURAL"
        ]
        self.assertTrue(structural["action_type"].eq("ENROLL_NOW").all())


class BanditTests(unittest.TestCase):
    def test_posterior_updates_and_round_trip(self) -> None:
        bandit = ThompsonSlotBandit(seed=7)
        bandit.ensure_arm("push", "morning")
        bandit.update("push", "morning", opened=True)
        bandit.update("push", "morning", opened=False)
        frame = bandit.to_frame()
        self.assertEqual(frame.iloc[0]["alpha"], 2.0)
        self.assertEqual(frame.iloc[0]["beta"], 2.0)
        restored = ThompsonSlotBandit.from_frame(frame, seed=7)
        choice = restored.choose([("push", "morning")])
        self.assertEqual(choice, ("push", "morning"))


class MeasurementTests(unittest.TestCase):
    def test_holdout_is_member_level_and_campaign_effect_is_significant(self) -> None:
        rng = np.random.default_rng(42)
        members = np.array([f"M{i:04d}" for i in range(2_000)])
        queue = pd.DataFrame(
            {
                "campaign_id": "CMP-1",
                "member_id": np.repeat(members, 2),
                "benefit_id": np.tile(["B1", "B2"], len(members)),
            }
        )
        assigned = assign_measurement_holdout(
            queue,
            seed=42,
            scheduled_ts="2026-07-27T09:00:00Z",
        )
        per_member_groups = assigned.groupby("member_id")[
            "measurement_group"
        ].nunique()
        self.assertEqual(per_member_groups.max(), 1)
        member_assignment = assigned.drop_duplicates("member_id").copy()
        treated = member_assignment["measurement_group"].eq("SENT")
        probability = np.where(treated, 0.36, 0.20)
        member_assignment["redeemed_within_14d"] = rng.binomial(1, probability)
        member_assignment["outcome_value_usd"] = (
            member_assignment["redeemed_within_14d"] * 25.0
        )
        member_assignment["category_spend_60d_usd"] = rng.normal(
            np.where(treated, 180.0, 150.0),
            35.0,
        )
        report = measure_campaign(member_assignment, campaign_id="CMP-1")
        self.assertGreater(report.incremental_redemption_rate, 0.10)
        self.assertLess(report.redemption_p_value, 0.05)
        self.assertGreater(report.incremental_category_spend_usd, 0.0)
        self.assertTrue(
            assigned.loc[
                assigned["measurement_group"] == "HOLDOUT", "sent_ts"
            ].isna().all()
        )


class ValueFitTests(unittest.TestCase):
    def test_policy_covers_all_four_actions(self) -> None:
        frame = pd.DataFrame(
            {
                "rvr_12m": [0.4, 1.6, 0.9, 0.9],
                "plausibly_redeemable_share": [0.1, 0.8, 0.5, 0.5],
                "predicted_churn_probability": [0.7, 0.1, 0.2, 0.2],
                "portfolio_churn_p75": [0.4] * 4,
                "cap_hit_categories": [0, 4, 1, 1],
                "structural_forfeiture_12m_usd": [0.0, 0.0, 75.0, 0.0],
            }
        )
        result = assign_next_best_action(frame)
        self.assertEqual(
            result["next_best_action"].tolist(),
            ["DOWNGRADE_SAVE", "UPGRADE_OFFER", "ENROLL_NOW", "NUDGE"],
        )

    def test_counterfactual_replay_recommends_best_lower_fee_fit(self) -> None:
        transactions = pd.DataFrame(
            {
                "txn_id": [f"T{i}" for i in range(10)],
                "member_id": ["M1"] * 10,
                "event_ts": pd.date_range("2026-01-01", periods=10, freq="20D"),
                "transaction_type": ["PURCHASE"] * 10,
                "mcc_group": ["dining"] * 10,
                "merchant_name": ["Table & Vine"] * 10,
                "amount_usd": [60.0] * 10,
            }
        )
        fit = counterfactual_product_fit(
            transactions,
            benefit_catalog(),
            card_products(),
            member_id="M1",
            as_of_date="2026-06-30",
        )
        recommendation = best_lower_fee_product(
            fit,
            current_product_id="PLAT",
        )
        self.assertEqual(recommendation, "GOLD")
        self.assertTrue((fit["counterfactual_rvr"] >= 0.0).all())


if __name__ == "__main__":
    unittest.main()
