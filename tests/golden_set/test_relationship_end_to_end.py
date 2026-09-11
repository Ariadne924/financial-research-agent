"""Relationship questions traverse routing, tools, graph selection, and citations."""

from __future__ import annotations

import unittest
from pathlib import Path

from agent.default_tools import build_default_registry
from tests.golden_set.evaluate_relationships import run_relationship_evaluation
from tests.golden_set.schema import RelationshipGoldenSet

ROOT = Path(__file__).resolve().parents[2]


class RelationshipGoldenEndToEndTests(unittest.TestCase):
    def test_all_paraphrases_return_expected_evidence_subgraphs(self) -> None:
        golden = RelationshipGoldenSet.load(
            Path(__file__).with_name("relationship_network.v1.json")
        )
        registry = build_default_registry(
            ROOT / "logs" / "output",
            data_dir=ROOT / "data",
        )

        evaluation = run_relationship_evaluation(golden, registry)

        self.assertEqual(evaluation.total_questions, 12)
        self.assertEqual(evaluation.format_success_rate, 1.0)
        self.assertGreaterEqual(evaluation.route_accuracy, 0.95)
        self.assertEqual(evaluation.paraphrase_consistency, 1.0)
        self.assertEqual(evaluation.tool_chain_accuracy, 1.0)
        self.assertEqual(evaluation.edge_recall, 1.0)
        self.assertEqual(evaluation.evidence_recall, 1.0)
        self.assertEqual(evaluation.citation_locator_rate, 1.0)
        self.assertEqual(evaluation.source_disclosure_accuracy, 1.0)
        self.assertEqual(evaluation.explicit_gap_rate, 1.0)


if __name__ == "__main__":
    unittest.main()
