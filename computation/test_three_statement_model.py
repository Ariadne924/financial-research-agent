# -*- coding: utf-8 -*-
import json
import tempfile
import unittest
from pathlib import Path

from config import settings
from computation.three_statement_model import build_banker_plan, build_model_package, load_model_input


class ThreeStatementModelTests(unittest.TestCase):
    def test_reported_actuals_tie_to_source_and_balance(self):
        model_input = load_model_input(settings.DATA_DIR / "model" / "yg_002428_reported.v1.json")

        fy25 = model_input.historicals["FY2025"]
        self.assertAlmostEqual(fy25["balance_sheet"]["total_assets"], 34.0883, places=4)
        self.assertAlmostEqual(
            fy25["balance_sheet"]["total_assets"],
            fy25["balance_sheet"]["total_liabilities"] + fy25["balance_sheet"]["total_equity"],
            places=4,
        )
        self.assertEqual(model_input.sources["SRC-2025-A-IS"].page, 94)

    def test_package_forecasts_three_linked_statements_and_hard_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = build_model_package(
                settings.DATA_DIR / "model" / "yg_002428_reported.v1.json", Path(tmp)
            )

            self.assertEqual(result.manifest["artifact_level"], "deterministic_export")
            self.assertEqual(result.manifest["status"], "screen-grade")
            self.assertEqual(result.manifest["hard_failures"], [])
            self.assertEqual(set(result.scenarios), {"downside", "base", "upside"})
            self.assertTrue(all(check["result"] == "pass" for check in result.checks))
            self.assertTrue((Path(tmp) / "Normalized_Financials_Long.csv").is_file())
            self.assertTrue((Path(tmp) / "Source_Index.csv").is_file())
            self.assertTrue((Path(tmp) / "model_output.json").is_file())

    def test_engine_is_issuer_agnostic(self):
        source = settings.DATA_DIR / "model" / "yg_002428_reported.v1.json"
        payload = json.loads(source.read_text(encoding="utf-8"))
        payload["issuer"]["ticker"] = "TEST.XX"
        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "other_issuer.json"
            input_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            result = build_model_package(input_path, Path(tmp) / "out")

            self.assertEqual(result.manifest["ticker"], "TEST.XX")
            self.assertNotIn("云南锗业", json.dumps(result.scenarios, ensure_ascii=False))

    def test_banker_plan_uses_visible_assumptions_and_source_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "plan.json"
            plan = build_banker_plan(
                settings.DATA_DIR / "model" / "yg_002428_reported.v1.json", output
            )

            self.assertTrue(output.exists())
            self.assertEqual(plan["timeline"]["horizon_periods"], 5)
            self.assertEqual(
                plan["revenue"]["segments"]["compound_semiconductor"]["source_id"],
                "SRC-MODEL-ASSUMPTIONS",
            )
            self.assertEqual(plan["historicals"]["balance_sheet"]["FY2025"]["cash"], 2.220284)
            self.assertIn("SRC-2025-A-BS", {item["id"] for item in plan["source_basis"]})
            self.assertEqual(plan["scenarios"]["downside"]["evidence_label"], "placeholder")


if __name__ == "__main__":
    unittest.main()
