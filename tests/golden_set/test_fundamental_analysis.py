"""Contract tests for the fundamental-analysis benchmark corpus."""

from __future__ import annotations

import unittest
from pathlib import Path

from agent.fundamental_benchmark import FundamentalBenchmark
from tests.golden_set.schema import FundamentalGoldenSet

ROOT = Path(__file__).resolve().parents[2]
GOLDEN_PATH = Path(__file__).with_name("fundamental_analysis.v1.json")


class FundamentalGoldenSetTests(unittest.TestCase):
    def test_corpus_covers_every_mandatory_benchmark_direction(self) -> None:
        golden = FundamentalGoldenSet.load(GOLDEN_PATH)
        benchmark_ids = {
            item.id for item in FundamentalBenchmark().profile_for("基本面分析").dimensions
        }

        self.assertEqual(golden.covered_dimension_ids(), benchmark_ids)
        self.assertGreaterEqual(len(golden.cases), 3)

    def test_cases_are_paraphrased_source_located_and_retrieval_aware(self) -> None:
        golden = FundamentalGoldenSet.load(GOLDEN_PATH)

        for case in golden.cases:
            self.assertGreaterEqual(len(case.question_variants), 3)
            self.assertTrue(case.evidence_groups)
            self.assertTrue(case.forbidden_claims)
            for source in case.sources:
                self.assertTrue((ROOT / "data" / source.file).is_file())
                self.assertGreater(source.page, 0)

        self.assertTrue(any(case.hard_negative_evidence_ids for case in golden.cases))
        self.assertTrue(any(case.expected_no_answer for case in golden.cases))

    def test_answerable_cases_require_evidence_for_positive_or_concern_results(self) -> None:
        golden = FundamentalGoldenSet.load(GOLDEN_PATH)

        for case in golden.cases:
            for expectation in case.expected_dimensions:
                if not case.expected_no_answer and expectation.allowed_statuses != ["unknown"]:
                    self.assertTrue(expectation.evidence_group_ids)


if __name__ == "__main__":
    unittest.main()
