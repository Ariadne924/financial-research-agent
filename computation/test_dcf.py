# -*- coding: utf-8 -*-
import json
import tempfile
import unittest
from pathlib import Path

from computation.dcf import DcfContractError, run_dcf


class DcfTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.model_input = self.root / "model_input.json"
        self.model_output = self.root / "model_output.json"
        self.valuation = self.root / "valuation.json"
        self.assumptions = self.root / "dcf_assumptions.json"
        sources = [
            {
                "id": "SRC-IS",
                "path": "issuer_report.pdf",
                "page": 10,
                "period": "FY2025",
                "statement": "income_statement",
                "evidence_label": "fact_source_reported",
                "confidence": "high",
            },
            {
                "id": "SRC-BS",
                "path": "issuer_report.pdf",
                "page": 11,
                "period": "FY2025",
                "statement": "balance_sheet",
                "evidence_label": "fact_source_reported",
                "confidence": "high",
            },
            {
                "id": "SRC-CF",
                "path": "issuer_report.pdf",
                "page": 12,
                "period": "FY2025",
                "statement": "cash_flow",
                "evidence_label": "fact_source_reported",
                "confidence": "high",
            },
        ]
        historicals = {}
        for year, revenue, cogs, capex, debt, cash in (
            (2023, 80.0, 56.0, 7.0, 20.0, 5.0),
            (2024, 90.0, 61.2, 8.0, 21.0, 6.0),
            (2025, 100.0, 67.0, 9.0, 22.0, 7.0),
        ):
            historicals[f"FY{year}"] = {
                "income_statement": {
                    "revenue": revenue,
                    "cogs": cogs,
                    "interest": 1.0,
                    "net_income": 8.0,
                    "shares": 10.0,
                    "source_id": "SRC-IS",
                },
                "balance_sheet": {
                    "cash": cash,
                    "ar": revenue * 0.12,
                    "inventory": cogs * 0.18,
                    "other_current_assets": revenue * 0.03,
                    "ap": cogs * 0.10,
                    "debt": debt,
                    "total_equity": 60.0,
                    "source_id": "SRC-BS",
                },
                "cash_flow": {"capex": capex, "source_id": "SRC-CF"},
            }
        self.model_input.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "issuer": {
                        "name": "测试公司",
                        "ticker": "000000.SZ",
                        "currency": "CNY",
                        "unit": "CNY_100m",
                    },
                    "sources": sources,
                    "historicals": historicals,
                    "forecast": {
                        "periods": ["FY2026", "FY2027", "FY2028"],
                        "assumptions": {
                            "capex_pct_revenue": {
                                "value": 0.09,
                                "evidence_label": "assumption_inferred",
                                "confidence": "medium",
                                "note": "接近三年历史区间",
                            }
                        },
                        "scenarios": {},
                    },
                }
            ),
            encoding="utf-8",
        )

        def period(revenue, ebit, depreciation, capex, change_nwc, cash, debt, equity):
            return {
                "income_statement": {
                    "revenue": revenue,
                    "gross_profit": ebit + revenue * 0.20 + depreciation,
                    "opex": revenue * 0.20,
                    "depreciation": depreciation,
                },
                "balance_sheet": {
                    "cash": cash,
                    "debt": debt,
                    "total_equity": equity,
                },
                "cash_flow": {
                    "depreciation": depreciation,
                    "capex": capex,
                    "change_nwc": change_nwc,
                },
            }

        scenarios = {
            "downside": {
                "FY2026": period(100, 15, 4, 9, 1.0, 8, 22, 65),
                "FY2027": period(103, 15.45, 4, 9.27, 0.5, 9, 22, 70),
                "FY2028": period(106, 15.9, 4, 9.54, 0.5, 10, 22, 75),
            },
            "base": {
                "FY2026": period(105, 15.75, 4, 9.45, 1.0, 8, 22, 65),
                "FY2027": period(111, 16.65, 4, 9.99, 0.8, 9, 22, 70),
                "FY2028": period(117, 17.55, 4, 10.53, 0.8, 10, 22, 75),
            },
            "upside": {
                "FY2026": period(110, 16.5, 4, 9.9, 1.0, 8, 22, 65),
                "FY2027": period(121, 18.15, 4, 10.89, 1.0, 9, 22, 70),
                "FY2028": period(133, 19.95, 4, 11.97, 1.0, 10, 22, 75),
            },
        }
        self.model_output.write_text(
            json.dumps(
                {
                    "issuer": {"name": "测试公司", "ticker": "000000.SZ"},
                    "scenarios": scenarios,
                    "manifest": {"status": "screen-grade"},
                }
            ),
            encoding="utf-8",
        )
        self.valuation.write_text(
            json.dumps(
                {
                    "schema_version": 2,
                    "market": {
                        "price": 12.0,
                        "market_cap_100m": 120.0,
                        "shares_100m": 10.0,
                        "as_of": "2026-08-31",
                    },
                }
            ),
            encoding="utf-8",
        )
        self.assumptions.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "valuation_date": "2026-08-31",
                    "discount_convention": "year_end",
                    "wacc": {
                        "risk_free_rate": self._item(0.02, "SRC-RF", "10年期国债"),
                        "equity_risk_premium": self._item(0.05, "SRC-ERP", "中国ERP"),
                        "beta": self._item(1.2, "SRC-BETA", "行业Beta"),
                        "pretax_cost_of_debt": self._item(0.04, "SRC-KD", "历史债务成本"),
                        "tax_rate": self._item(0.25, "SRC-TAX", "边际税率"),
                    },
                    "terminal_growth": {
                        "downside": self._item(0.01, "SRC-G", "长期增长边界"),
                        "base": self._item(0.02, "SRC-G", "长期增长边界"),
                        "upside": self._item(0.03, "SRC-G", "长期增长边界"),
                    },
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def _item(value, source_id, source_label, confidence="high"):
        return {
            "value": value,
            "source_id": source_id,
            "source_label": source_label,
            "classification": "assumption",
            "confidence": confidence,
            "as_of": "2026-08-31",
        }

    def _run_dcf(self):
        return run_dcf(
            model_input_path=self.model_input,
            model_output_path=self.model_output,
            valuation_path=self.valuation,
            assumptions_path=self.assumptions,
            write_output=False,
        )

    def test_fcff_wacc_and_equity_bridge_are_reproducible(self):
        result = self._run_dcf()

        expected_cost_of_equity = 0.02 + 1.2 * 0.05
        expected_wacc = (120 / 142) * expected_cost_of_equity + (22 / 142) * 0.04 * 0.75
        self.assertAlmostEqual(result["wacc"]["cost_of_equity"], expected_cost_of_equity)
        self.assertAlmostEqual(result["wacc"]["value"], expected_wacc)
        first = result["scenarios"]["base"]["schedule"][0]
        expected_fcff = 15.75 * 0.75 + 4 - 9.45 - 1.0
        self.assertAlmostEqual(first["fcff"], expected_fcff)
        bridge = result["scenarios"]["base"]["bridge"]
        self.assertAlmostEqual(
            bridge["equity_value_100m"],
            bridge["enterprise_value_100m"] + bridge["cash_100m"] - bridge["debt_100m"],
        )

    def test_sensitivity_is_five_by_five_and_directional(self):
        result = self._run_dcf()
        sensitivity = result["sensitivity"]

        self.assertEqual(len(sensitivity["wacc_values"]), 5)
        self.assertEqual(len(sensitivity["terminal_growth_values"]), 5)
        self.assertTrue(all(len(row) == 5 for row in sensitivity["value_per_share_matrix"]))
        self.assertTrue(result["qa"]["direction_checks"]["higher_wacc_lowers_value"])

    def test_missing_assumption_source_is_rejected(self):
        payload = json.loads(self.assumptions.read_text(encoding="utf-8"))
        del payload["wacc"]["beta"]["source_id"]
        self.assumptions.write_text(json.dumps(payload), encoding="utf-8")

        with self.assertRaisesRegex(DcfContractError, "beta.*source_id"):
            self._run_dcf()

    def test_low_confidence_wacc_input_caps_readiness(self):
        payload = json.loads(self.assumptions.read_text(encoding="utf-8"))
        payload["wacc"]["beta"]["confidence"] = "low"
        self.assumptions.write_text(json.dumps(payload), encoding="utf-8")

        result = self._run_dcf()

        self.assertEqual(result["status"], "screen-grade")
        self.assertTrue(any("高不确定性" in item for item in result["qa"]["warnings"]))


if __name__ == "__main__":
    unittest.main()
