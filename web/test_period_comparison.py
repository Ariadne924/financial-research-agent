import unittest
from pathlib import Path

from web.period_comparison import (
    comparable_key,
    compare_snapshots,
    load_period_dataset,
    metric_rows,
    parse_period,
    select_views,
)

DATASET = Path(__file__).parents[1] / "data" / "interim_financials.v2.json"


class PeriodComparisonTests(unittest.TestCase):
    def test_period_parser_keeps_like_for_like_buckets(self):
        self.assertEqual(parse_period("云南锗业_2026年一季度报告.pdf").key, "2026Q1")
        self.assertEqual(parse_period("云南锗业_2026年半年度公告.pdf").key, "2026H1")
        self.assertEqual(comparable_key("2026H1"), "2025H1")

    def test_comparison_rejects_mixed_period_types(self):
        with self.assertRaises(ValueError):
            compare_snapshots(
                {"period": "2026Q1", "fields": {}}, {"period": "2025H1", "fields": {}}
            )

    def test_v2_view_model_separates_quarter_and_half_year_and_exposes_cash_flow(self):
        dataset = load_period_dataset(DATASET)

        quarter_views = select_views(dataset, "quarter")
        half_views = select_views(dataset, "half_year")
        q3 = next(item for item in quarter_views if item["key"] == "2025Q3")
        rows = {item["metric"]: item for item in metric_rows(q3)}

        self.assertTrue(all(item["span"].startswith("Q") for item in quarter_views))
        self.assertTrue(all(item["span"].startswith("H") for item in half_views))
        self.assertAlmostEqual(rows["free_cash_flow"]["current_100m"], -0.5501, places=4)
        self.assertEqual(rows["free_cash_flow"]["label"], "自由现金流")
        self.assertIn("P13", rows["cfo"]["sources"])
        self.assertIn("P53", rows["cfo"]["sources"])

    def test_v2_view_model_exposes_annual_views_as_a_separate_basis(self):
        dataset = {
            "views": [
                {"key": "2025FY", "label": "2025 年度", "span": "FY", "metrics": {}},
                {"key": "2025Q4", "label": "2025 第四季度", "span": "Q4", "metrics": {}},
            ]
        }

        annual_views = select_views(dataset, "annual")

        self.assertEqual([item["key"] for item in annual_views], ["2025FY"])


if __name__ == "__main__":
    unittest.main()
