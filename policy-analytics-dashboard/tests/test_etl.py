"""Unit and data-quality tests for the Policy Analytics Dashboard ETL pipeline."""

import json
import unittest
from pathlib import Path

import pandas as pd

from src.etl_pipeline import build_dimension_and_summary_tables, load_and_clean_policies

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TestPolicyETLPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw_csv = PROJECT_ROOT / "data" / "raw" / "insurance_policies_raw.csv"
        cls.df_clean, cls.audit = load_and_clean_policies(cls.raw_csv)
        cls.tables = build_dimension_and_summary_tables(cls.df_clean)

    def test_minimum_row_count(self) -> None:
        self.assertGreaterEqual(len(self.df_clean), 5000)

    def test_no_duplicate_policy_ids(self) -> None:
        self.assertEqual(self.df_clean["policy_id"].nunique(), len(self.df_clean))

    def test_business_constraints(self) -> None:
        self.assertTrue((self.df_clean["premium"] > 0).all())
        self.assertTrue((self.df_clean["sum_assured"] >= self.df_clean["premium"]).all())
        self.assertTrue((self.df_clean["end_date"] > self.df_clean["start_date"]).all())
        self.assertTrue((self.df_clean["claim_amount"] >= 0).all())

    def test_referential_integrity_in_star_schema(self) -> None:
        fact = self.tables["fact_policies"]
        customers = set(self.tables["dim_customers"]["customer_id"])
        agents = set(self.tables["dim_agents"]["agent_id"])
        self.assertTrue(set(fact["customer_id"]).issubset(customers))
        self.assertTrue(set(fact["agent_id"]).issubset(agents))

    def test_exports_exist_and_match_metrics(self) -> None:
        metrics_file = PROJECT_ROOT / "data" / "processed" / "etl_metrics_summary.json"
        self.assertTrue(metrics_file.exists())
        metrics = json.loads(metrics_file.read_text(encoding="utf-8"))
        self.assertEqual(metrics["clean_policies"], len(self.df_clean))

        expected_exports = [
            "fact_policies.csv",
            "dim_customers.csv",
            "dim_agents.csv",
            "dim_date.csv",
            "kpi_monthly_summary.csv",
            "kpi_region_policy_summary.csv",
        ]
        for filename in expected_exports:
            export_path = PROJECT_ROOT / "powerbi" / "exports" / filename
            self.assertTrue(export_path.exists(), f"Missing export: {filename}")
            exported_df = pd.read_csv(export_path)
            self.assertGreater(len(exported_df), 0)


if __name__ == "__main__":
    unittest.main()
