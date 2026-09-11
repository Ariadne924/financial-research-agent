"""Golden Set questions traverse planning, tools, correction, and validation."""

from __future__ import annotations

import unittest
from pathlib import Path

from agent.default_tools import build_default_registry
from tests.golden_set.evaluate import run_golden_evaluation
from tests.golden_set.schema import GoldenSet


ROOT = Path(__file__).resolve().parents[2]


class GoldenSetEndToEndTests(unittest.TestCase):
    def test_all_paraphrases_run_through_the_complete_chain(self) -> None:
        golden = GoldenSet.load(Path(__file__).with_name("yunnan_germanium.v1.json"))
        registry = build_default_registry(
            ROOT / "logs" / "output",
            data_dir=ROOT / "data",
        )

        evaluation = run_golden_evaluation(golden, registry)

        self.assertEqual(evaluation.total_questions, 6)
        self.assertEqual(evaluation.format_success_rate, 1.0)
        self.assertEqual(evaluation.route_accuracy, 1.0)
        self.assertEqual(evaluation.initial_pass_rate, 0.0)
        self.assertEqual(evaluation.final_pass_rate, 1.0)
        self.assertEqual(evaluation.average_revision_rounds, 1.0)
        self.assertEqual(evaluation.explicit_gap_rate, 1.0)
        self.assertEqual(evaluation.matrix_accuracy, 1.0)
        self.assertTrue(all(item.final_status == "passed" for item in evaluation.runs))


if __name__ == "__main__":
    unittest.main()
