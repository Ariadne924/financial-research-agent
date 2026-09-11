import unittest

from financial_core.reporting_periods import CumulativeSnapshot, build_period_views


class ReportingPeriodTests(unittest.TestCase):
    def test_q3_view_is_derived_from_nine_month_and_half_year_disclosures(self):
        snapshots = [
            CumulativeSnapshot(
                year=2024,
                months=6,
                flow_values={"revenue": 348_134_313.61, "cfo": -83_100_139.58},
                source_path="云南锗业_2024年半年度报告.pdf",
                source_pages={"revenue": 7, "cfo": 62},
            ),
            CumulativeSnapshot(
                year=2024,
                months=9,
                flow_values={"revenue": 502_756_406.53, "cfo": -10_936_589.38},
                source_path="云南锗业_2024年第三季度报告.pdf",
                source_pages={"revenue": 2, "cfo": 13},
            ),
            CumulativeSnapshot(
                year=2025,
                months=6,
                flow_values={"revenue": 529_499_250.02, "cfo": -131_904_115.93},
                source_path="云南锗业_2025年半年度报告.pdf",
                source_pages={"revenue": 7, "cfo": 53},
            ),
            CumulativeSnapshot(
                year=2025,
                months=9,
                flow_values={"revenue": 798_830_090.93, "cfo": -172_787_158.38},
                source_path="云南锗业_2025年三季度报告.pdf",
                source_pages={"revenue": 2, "cfo": 13},
            ),
        ]

        views = {view.key: view for view in build_period_views(snapshots)}
        q3 = views["2025Q3"]

        self.assertAlmostEqual(q3.metrics["revenue"].value, 269_330_840.91, places=2)
        self.assertAlmostEqual(q3.metrics["cfo"].value, -40_883_042.45, places=2)
        self.assertAlmostEqual(q3.metrics["revenue"].previous, 154_622_092.92, places=2)
        self.assertAlmostEqual(q3.metrics["revenue"].yoy_pct, 74.19, places=2)
        self.assertEqual(q3.metrics["cfo"].formula, "2025YTD9 - 2025H1")
        self.assertEqual(
            [(ref.source_path, ref.page) for ref in q3.metrics["cfo"].sources],
            [
                ("云南锗业_2025年三季度报告.pdf", 13),
                ("云南锗业_2025年半年度报告.pdf", 53),
            ],
        )

    def test_cash_flow_quality_metrics_keep_formula_unit_and_sources(self):
        snapshots = [
            CumulativeSnapshot(
                year=2025,
                months=6,
                flow_values={
                    "net_income_parent": 22_149_756.78,
                    "cfo": -131_904_115.93,
                    "capex": 22_442_151.32,
                },
                source_path="云南锗业_2025年半年度报告.pdf",
                source_pages={"net_income_parent": 7, "cfo": 53, "capex": 53},
            )
        ]

        view = {item.key: item for item in build_period_views(snapshots)}["2025H1"]

        self.assertAlmostEqual(view.metrics["free_cash_flow"].value, -154_346_267.25, places=2)
        self.assertEqual(view.metrics["free_cash_flow"].unit, "CNY")
        self.assertEqual(view.metrics["free_cash_flow"].formula, "CFO - Capex")
        self.assertAlmostEqual(view.metrics["cash_realization_ratio"].value, -5.9551, places=4)
        self.assertEqual(view.metrics["cash_realization_ratio"].unit, "x")
        self.assertEqual(
            [(ref.source_path, ref.page) for ref in view.metrics["free_cash_flow"].sources],
            [
                ("云南锗业_2025年半年度报告.pdf", 53),
            ],
        )

    def test_point_in_time_cash_is_not_subtracted_when_deriving_a_quarter(self):
        snapshots = [
            CumulativeSnapshot(
                year=2025,
                months=6,
                flow_values={"cfo": -131_904_115.93},
                source_path="云南锗业_2025年半年度报告.pdf",
                source_pages={"cfo": 53},
                point_values={"ending_cash": 373_250_343.84},
                point_source_pages={"ending_cash": 54},
            ),
            CumulativeSnapshot(
                year=2025,
                months=9,
                flow_values={"cfo": -172_787_158.38},
                source_path="云南锗业_2025年三季度报告.pdf",
                source_pages={"cfo": 13},
                point_values={"ending_cash": 274_705_559.86},
                point_source_pages={"ending_cash": 14},
            ),
        ]

        q3 = {item.key: item for item in build_period_views(snapshots)}["2025Q3"]

        self.assertAlmostEqual(q3.metrics["ending_cash"].value, 274_705_559.86, places=2)
        self.assertIsNone(q3.metrics["ending_cash"].formula)
        self.assertEqual(q3.metrics["ending_cash"].sources[0].page, 14)

    def test_annual_snapshot_produces_fy_h2_and_q4_views(self):
        snapshots = [
            CumulativeSnapshot(
                year=2025,
                months=6,
                flow_values={"revenue": 529.0, "cfo": -132.0},
                source_path="2025H1.pdf",
                source_pages={"revenue": 7, "cfo": 53},
                point_values={"ending_cash": 373.0},
                point_source_pages={"ending_cash": 54},
            ),
            CumulativeSnapshot(
                year=2025,
                months=9,
                flow_values={"revenue": 799.0, "cfo": -173.0},
                source_path="2025Q3.pdf",
                source_pages={"revenue": 2, "cfo": 13},
                point_values={"ending_cash": 275.0},
                point_source_pages={"ending_cash": 14},
            ),
            CumulativeSnapshot(
                year=2025,
                months=12,
                flow_values={"revenue": 1066.0, "cfo": -187.0},
                source_path="2025FY.pdf",
                source_pages={"revenue": 7, "cfo": 98},
                point_values={"ending_cash": 222.0},
                point_source_pages={"ending_cash": 98},
            ),
        ]

        views = {item.key: item for item in build_period_views(snapshots)}

        self.assertEqual(views["2025FY"].metrics["revenue"].value, 1066.0)
        self.assertEqual(views["2025H2"].metrics["revenue"].value, 537.0)
        self.assertEqual(views["2025H2"].metrics["revenue"].formula, "2025FY - 2025H1")
        self.assertEqual(views["2025Q4"].metrics["revenue"].value, 267.0)
        self.assertEqual(views["2025Q4"].metrics["revenue"].formula, "2025FY - 2025YTD9")
        self.assertEqual(views["2025Q4"].metrics["ending_cash"].value, 222.0)
        self.assertIsNone(views["2025Q4"].metrics["ending_cash"].formula)


if __name__ == "__main__":
    unittest.main()
