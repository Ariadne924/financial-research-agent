import unittest
from pathlib import Path

from tests.golden_set.evaluate_rag import run_rag_evaluation
from tests.golden_set.schema import RagGoldenSet
from tools.corpus_retrieval import CorpusIndex

ROOT = Path(__file__).resolve().parents[2]
GOLDEN_PATH = Path(__file__).with_name("rag_retrieval.v2.json")
INDEX_PATH = ROOT / "data" / "corpus_index.v2.json"


class RagRetrievalGoldenTests(unittest.TestCase):
    def test_real_corpus_retrieval_is_source_located_and_has_no_answer_control(self):
        golden = RagGoldenSet.load(GOLDEN_PATH)
        index = CorpusIndex.load(INDEX_PATH, ROOT / "data")

        evaluation = run_rag_evaluation(golden, index)

        self.assertGreaterEqual(evaluation.total_questions, 50)
        self.assertGreaterEqual(evaluation.recall_at_5, 0.90)
        self.assertGreaterEqual(evaluation.mrr, 0.50)
        self.assertEqual(evaluation.citation_locator_rate, 1.0)
        self.assertEqual(evaluation.no_answer_accuracy, 1.0)
        self.assertFalse(
            any(chunk.source_path.startswith("08_golden_set/") for chunk in index.chunks)
        )
        challenge_types = {challenge for case in golden.cases for challenge in case.challenge_types}
        self.assertTrue(
            {"cross_page", "table", "image", "note", "period_conflict", "hard_negative"}
            <= challenge_types
        )


if __name__ == "__main__":
    unittest.main()
