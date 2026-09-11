"""Golden Set is a validated, source-located evaluation corpus."""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.golden_set.schema import GoldenSet, RelationshipGoldenSet

ROOT = Path(__file__).resolve().parents[2]
GOLDEN_PATH = Path(__file__).with_name("yunnan_germanium.v1.json")
RELATIONSHIP_PATH = Path(__file__).with_name("relationship_network.v1.json")


class GoldenSetSchemaTests(unittest.TestCase):
    def test_corpus_has_two_source_located_intents_and_question_variants(self) -> None:
        golden = GoldenSet.load(GOLDEN_PATH)

        self.assertEqual(golden.schema_version, 1)
        self.assertEqual(
            {case.category for case in golden.cases},
            {"financial_extraction", "dcf_sensitivity"},
        )
        for case in golden.cases:
            self.assertGreaterEqual(len(case.question_variants), 3)
            self.assertEqual(len(case.question_variants), len(set(case.question_variants)))
            self.assertTrue(case.expected_tools)
            self.assertTrue(case.expected.values)
            self.assertGreater(case.expected.tolerance, 0)
            for source in case.expected.sources:
                self.assertTrue((ROOT / "data" / source.file).is_file())
                self.assertGreater(source.page, 0)

    def test_financial_case_pins_public_report_values(self) -> None:
        golden = GoldenSet.load(GOLDEN_PATH)
        case = golden.case("yg-2025-financials")

        self.assertEqual(case.expected_domain, "财务分析")
        self.assertAlmostEqual(case.expected.values["revenue"], 1_065_881_192.39)
        self.assertAlmostEqual(case.expected.values["revenue_yoy_pct"], 38.8947767261)
        self.assertAlmostEqual(case.expected.values["net_profit_parent"], 20_145_995.69)
        self.assertAlmostEqual(case.expected.values["net_profit_deducted"], -6_806_650.08)
        self.assertAlmostEqual(case.expected.values["operating_cash_flow"], -187_347_968.19)
        self.assertAlmostEqual(case.expected.values["gross_margin_pct"], 21.1188087856)

    def test_dcf_case_contains_report_ready_five_by_five_matrix(self) -> None:
        golden = GoldenSet.load(GOLDEN_PATH)
        case = golden.case("yg-2025-dcf")

        self.assertEqual(case.expected_domain, "估值建模")
        self.assertEqual(len(case.expected.matrix), 5)
        self.assertTrue(all(len(row) == 5 for row in case.expected.matrix))
        self.assertAlmostEqual(
            case.expected.values["base_value_per_share"],
            -1.9447721909,
        )

    def test_relationship_corpus_pins_edges_evidence_and_source_disclosures(self) -> None:
        golden = RelationshipGoldenSet.load(RELATIONSHIP_PATH)

        self.assertEqual(golden.schema_version, 1)
        self.assertGreaterEqual(len(golden.cases), 4)
        self.assertTrue(any(case.expected_source_disclosure for case in golden.cases))
        for case in golden.cases:
            self.assertGreaterEqual(len(case.question_variants), 3)
            self.assertTrue(case.expected_edges)
            self.assertTrue(case.required_evidence_ids)
            for source in case.sources:
                self.assertTrue((ROOT / "data" / source.file).is_file())
                self.assertGreater(source.page, 0)


if __name__ == "__main__":
    unittest.main()
