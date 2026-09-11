import unittest
from pathlib import Path

from tools.period_financials import (
    _find_table_metric,
    build_period_dataset,
    discover_report_paths,
    extract_cumulative_snapshot,
)

DATA_DIR = Path(__file__).parents[1] / "data" / "02_interim_reports"


class PeriodFinancialExtractionTests(unittest.TestCase):
    def test_truncated_label_prefix_is_not_accepted_without_explicit_opt_in(self):
        table = [["归属于上市公司股东的", "999.00"]]

        self.assertIsNone(_find_table_metric(table, "归属于上市公司股东的净利润"))

    def test_project_report_discovery_includes_annual_and_interim_disclosures(self):
        paths = discover_report_paths(DATA_DIR.parents[0])

        self.assertTrue(any(path.parent.name == "01_annual_reports" for path in paths))
        self.assertTrue(any(path.parent.name == "02_interim_reports" for path in paths))
        self.assertTrue(any("半年度公告" in path.name for path in paths))

    def test_q3_report_extracts_ytd_income_and_cash_flow_with_page_sources(self):
        snapshot = extract_cumulative_snapshot(DATA_DIR / "云南锗业_2025年三季度报告.pdf")

        self.assertEqual((snapshot.year, snapshot.months), (2025, 9))
        self.assertAlmostEqual(snapshot.flow_values["revenue"], 798_830_090.93, places=2)
        self.assertAlmostEqual(snapshot.flow_values["net_income_parent"], 18_148_214.17, places=2)
        self.assertAlmostEqual(snapshot.flow_values["cfo"], -172_787_158.38, places=2)
        self.assertAlmostEqual(snapshot.flow_values["capex"], 36_567_945.89, places=2)
        self.assertAlmostEqual(snapshot.flow_values["cfi"], -36_369_182.61, places=2)
        self.assertAlmostEqual(snapshot.flow_values["cff"], 85_449_453.21, places=2)
        self.assertAlmostEqual(snapshot.flow_values["cash_change"], -123_521_546.37, places=2)
        self.assertAlmostEqual(snapshot.point_values["ending_cash"], 274_705_559.86, places=2)
        self.assertEqual(snapshot.source_pages["revenue"], 2)
        self.assertEqual(snapshot.source_pages["cfo"], 13)
        self.assertEqual(snapshot.point_source_pages["ending_cash"], 14)

    def test_condensed_2018_q3_uses_headline_cfo_when_full_cash_flow_is_absent(self):
        snapshot = extract_cumulative_snapshot(DATA_DIR / "云南锗业_2018年第三季度报告.pdf")

        self.assertAlmostEqual(snapshot.flow_values["revenue"], 319_567_640.05, places=2)
        self.assertAlmostEqual(snapshot.flow_values["cfo"], 7_553_890.54, places=2)
        self.assertEqual(snapshot.source_pages["cfo"], 3)

    def test_restatement_layout_uses_current_ytd_column_and_rejoins_wrapped_numbers(self):
        snapshot = extract_cumulative_snapshot(DATA_DIR / "云南锗业_2023年第三季度报告.pdf")

        self.assertAlmostEqual(snapshot.flow_values["revenue"], 470_991_590.18, places=2)
        self.assertAlmostEqual(snapshot.flow_values["net_income_parent"], -4_863_591.65, places=2)
        self.assertAlmostEqual(snapshot.flow_values["cfo"], -92_516_778.00, places=2)
        self.assertEqual(snapshot.source_pages["revenue"], 2)

    def test_older_annual_report_reads_cash_flow_value_from_the_row_after_its_label(self):
        snapshot = extract_cumulative_snapshot(
            DATA_DIR.parents[0] / "01_annual_reports" / "云南锗业_2020年度报告.pdf"
        )

        self.assertAlmostEqual(snapshot.flow_values["capex"], 186_582_287.00, places=2)
        self.assertEqual(snapshot.source_pages["capex"], 95)

    def test_page_break_and_wording_variants_do_not_hide_reported_capex(self):
        cases = (
            ("云南锗业_2016年第三季度报告.pdf", 83_737_461.11, 26),
            ("云南锗业_2023年第一季度报告.pdf", 11_934_527.09, 11),
        )
        for filename, expected_value, expected_page in cases:
            with self.subTest(filename=filename):
                snapshot = extract_cumulative_snapshot(DATA_DIR / filename)
                self.assertAlmostEqual(snapshot.flow_values["capex"], expected_value, places=2)
                self.assertEqual(snapshot.source_pages["capex"], expected_page)

    def test_dataset_exposes_comparable_views_without_absolute_machine_paths(self):
        paths = [
            DATA_DIR / "云南锗业_2025年第一季度报告.pdf",
            DATA_DIR / "云南锗业_2025年半年度报告.pdf",
            DATA_DIR / "云南锗业_2025年三季度报告.pdf",
        ]

        dataset = build_period_dataset(paths, corpus_root=DATA_DIR.parents[0])
        views = {item["key"]: item for item in dataset["views"]}

        self.assertEqual(dataset["schema_version"], 2)
        self.assertEqual(dataset["gaps"], [])
        self.assertTrue({"2025Q1", "2025Q2", "2025Q3", "2025H1"}.issubset(views))
        self.assertAlmostEqual(
            views["2025Q3"]["metrics"]["free_cash_flow"]["value"],
            -55_008_837.02,
            places=2,
        )
        source_path = views["2025Q3"]["metrics"]["cfo"]["sources"][0]["source_path"]
        self.assertEqual(source_path, "02_interim_reports/云南锗业_2025年三季度报告.pdf")

    def test_dataset_records_metric_level_gaps_instead_of_treating_them_as_zero(self):
        dataset = build_period_dataset(
            [DATA_DIR / "云南锗业_2018年第三季度报告.pdf"],
            corpus_root=DATA_DIR.parents[0],
        )

        gap = dataset["metric_gaps"][0]
        self.assertEqual(gap["period"], "2018YTD9")
        self.assertEqual(
            gap["source_path"],
            "02_interim_reports/云南锗业_2018年第三季度报告.pdf",
        )
        self.assertIn("capex", gap["missing_metrics"])
        self.assertEqual(gap["reason"], "指标未从可读披露中提取；应视为未知而非零。")


if __name__ == "__main__":
    unittest.main()
