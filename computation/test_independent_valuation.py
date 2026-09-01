# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

from config import settings
from computation.valuation import (
    build_independent_assumptions,
    derive_history,
    load_company_history,
    run_valuation,
)
from web.evidence import EvidenceRef, EvidenceStore


class IndependentValuationTests(unittest.TestCase):
    def test_company_history_uses_annual_reports_and_reconciles_per_share_metrics(self):
        history = load_company_history(settings.OUTPUT_DIR / "consolidated.json")
        derived = derive_history(history, current_shares_100m=6.5312)

        self.assertEqual([item["year"] for item in history], [2021, 2022, 2023, 2024, 2025])
        self.assertEqual(history[-1]["evidence"]["net_profit"]["page"], 7)
        self.assertEqual(history[-1]["evidence"]["gross_profit"]["page"], 21)
        self.assertAlmostEqual(derived[-1]["calculated_eps"], 0.0308, places=4)
        self.assertAlmostEqual(derived[-1]["book_value_per_share"], 2.234, places=3)
        self.assertAlmostEqual(derived[-1]["gross_margin_pct"], 21.12, places=2)
        self.assertEqual(derived[-1]["share_basis"], "current_total_shares_proxy")

    def test_assumptions_degrade_when_long_price_history_is_unavailable(self):
        history = load_company_history(settings.OUTPUT_DIR / "consolidated.json")
        derived = derive_history(history, current_shares_100m=6.5312)

        assumptions = build_independent_assumptions(derived, market_history_months=14)

        self.assertEqual(assumptions["method"], "fundamental_quality_degraded")
        self.assertFalse(assumptions["uses_historical_market_percentiles"])
        self.assertLess(assumptions["pe_range"][0], assumptions["pe_range"][1])
        self.assertIn("不足", assumptions["evidence_limit"])

    def test_core_valuation_runs_without_any_broker_file(self):
        result = run_valuation(
            forecast_file=Path("definitely-missing-broker-input.json"),
            write_output=False,
        )

        self.assertEqual(result["schema_version"], 2)
        self.assertEqual(result["valuation_basis"], "company_fundamentals")
        self.assertEqual(result["broker_comparison"]["status"], "unavailable")
        self.assertEqual(set(result["scenarios"]), {"conservative", "base", "optimistic"})
        self.assertGreater(result["market_implied"]["required_net_profit_100m"], 0)
        self.assertTrue(result["claims"])
        self.assertTrue(all(claim["evidence_ids"] for claim in result["claims"]))
        store = EvidenceStore(settings.DATA_DIR)
        for item in result["evidence"].values():
            resolved = store.resolve(EvidenceRef("valuation", item["path"], page=item["page"]))
            self.assertEqual(resolved.precision, "page")


if __name__ == "__main__":
    unittest.main()
