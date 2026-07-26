"""BigQuery contract and offline-ledger parity tests."""

from __future__ import annotations

import unittest
from pathlib import Path

import numpy as np

from simulator.catalog import benefit_catalog, card_products
from simulator.config import SimulationConfig
from simulator.pipeline import run_simulation
from warehouse.bq_schema import TABLE_SCHEMAS
from warehouse.load_to_bigquery import _validate_identifier
from warehouse.offline_ledger import materialize_offline_ledger

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "warehouse" / "sql"


class WarehouseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        config = SimulationConfig.for_profile("test").with_overrides(
            n_members=180,
            chunk_size=180,
            start_date="2025-07-01",
            end_date="2026-06-30",
            write_parquet=False,
        )
        cls.simulation = run_simulation(config)
        cls.tables = materialize_offline_ledger(
            cls.simulation.ground_truth_tables["entitlement_periods"],
            cls.simulation.raw_tables["fact_redemptions"],
            benefit_catalog(),
            cls.simulation.raw_tables["dim_member"],
            card_products(),
            as_of_date=config.end_date,
        )

    def test_ledger_balances_to_cent_precision(self) -> None:
        ledger = self.tables.member_value_ledger
        imbalance = (
            ledger["entitled_amount_usd"]
            - ledger["realized_amount_usd"]
            - ledger["unrealized_amount_usd"]
        ).abs()
        self.assertLessEqual(float(imbalance.max()), 0.01)
        self.assertTrue(
            {
                "REDEEMED_FULL",
                "FORFEITED_FULL",
                "FORFEITED_PARTIAL",
                "FORFEITED_STRUCTURAL",
            }.intersection(set(ledger["state"]))
        )

    def test_offline_ledger_reconciles_redemption_totals(self) -> None:
        ledger = self.tables.member_value_ledger
        redemptions = self.simulation.raw_tables["fact_redemptions"]
        expected = float(redemptions["matched_amount_usd"].sum())
        actual = float(ledger["realized_amount_usd"].sum())
        self.assertAlmostEqual(actual, expected, places=2)

    def test_rvr_is_finite_and_nonnegative(self) -> None:
        rvr = self.tables.member_period_summary["rvr_12m"].to_numpy()
        self.assertTrue(np.isfinite(rvr).all())
        self.assertTrue((rvr >= 0).all())

    def test_ground_truth_probabilities_do_not_reach_serving_tables(self) -> None:
        all_columns = {
            *self.tables.member_value_ledger.columns,
            *self.tables.member_period_summary.columns,
            *self.tables.portfolio_breakage_daily.columns,
        }
        self.assertNotIn("true_p_redeem", all_columns)
        self.assertNotIn("true_theta", all_columns)
        self.assertNotIn("true_individual_uplift", all_columns)

    def test_sql_mutations_are_idempotent_and_partition_filtered(self) -> None:
        for filename in (
            "10_entitlement_accruals.sql",
            "20_redemption_matching.sql",
            "30_value_ledger.sql",
            "40_serving_tables.sql",
        ):
            sql = (SQL_DIR / filename).read_text(encoding="utf-8").upper()
            self.assertIn("MERGE AURUM.", sql, filename)
            self.assertNotIn("LEGACY_SQL", sql, filename)
            self.assertIn("AS_OF_DATE", sql, filename)
        ddl = (SQL_DIR / "01_raw_tables.sql").read_text(encoding="utf-8").upper()
        self.assertGreaterEqual(ddl.count("PARTITION BY"), 13)
        self.assertGreaterEqual(ddl.count("CLUSTER BY"), 17)
        self.assertIn("REQUIRE_PARTITION_FILTER = TRUE", ddl)
        decision_ddl = (
            SQL_DIR / "02_decision_tables.sql"
        ).read_text(encoding="utf-8").upper()
        self.assertGreaterEqual(decision_ddl.count("PARTITION BY"), 4)
        self.assertGreaterEqual(decision_ddl.count("CLUSTER BY"), 5)
        self.assertNotIn("TRUE_INDIVIDUAL_UPLIFT", decision_ddl)

    def test_all_simulator_raw_tables_have_explicit_load_schemas(self) -> None:
        expected = {
            "dim_member",
            "dim_card_product",
            "dim_benefit_catalog",
            "dim_mcc_map",
            "fact_card_holdings",
            "fact_benefit_enrollments",
            "fact_transactions",
            "fact_redemptions",
            "fact_lounge_visits",
            "fact_protection_claims",
            "fact_app_events",
            "fact_nudges",
            "fact_membership_events",
        }
        self.assertEqual(set(TABLE_SCHEMAS), expected)

    def test_bigquery_identifiers_are_restricted(self) -> None:
        self.assertEqual(_validate_identifier("aurum-prod", "project"), "aurum-prod")
        with self.assertRaises(ValueError):
            _validate_identifier("aurum; DROP TABLE x", "project")


if __name__ == "__main__":
    unittest.main()
