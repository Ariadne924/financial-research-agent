"""Golden Set regression tests for the fixed rating-credibility chain."""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.golden_set.evaluate_rating_credibility import (
    run_rating_credibility_evaluation,
)
from tests.golden_set.schema import RatingCredibilityGoldenSet

ROOT = Path(__file__).resolve().parents[2]


class RatingCredibilityEndToEndTests(unittest.TestCase):
    def test_all_paraphrases_route_and_finish_with_explicit_gaps(self):
        golden = RatingCredibilityGoldenSet.load(
            Path(__file__).with_name("rating_credibility.v1.json")
        )

        evaluation = run_rating_credibility_evaluation(golden, ROOT)

        self.assertEqual(evaluation.total_questions, 12)
        self.assertEqual(evaluation.format_success_rate, 1.0)
        self.assertEqual(evaluation.route_accuracy, 1.0)
        self.assertEqual(evaluation.tool_selection_accuracy, 1.0)
        self.assertEqual(evaluation.workflow_completion_rate, 1.0)
        self.assertEqual(evaluation.validator_pass_rate, 1.0)
        self.assertEqual(evaluation.expected_outcome_accuracy, 1.0)
        self.assertEqual(evaluation.citation_locator_rate, 1.0)
        self.assertEqual(evaluation.explicit_gap_rate, 1.0)
        self.assertEqual(evaluation.paraphrase_consistency, 1.0)


if __name__ == "__main__":
    unittest.main()
