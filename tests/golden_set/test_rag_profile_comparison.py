import unittest

from tests.golden_set.evaluate_rag import RagRetrievalEvaluation, decide_profile_promotion


class RagProfileComparisonTests(unittest.TestCase):
    def test_candidate_is_promoted_only_when_recall_is_preserved_and_ranking_improves(self):
        baseline = RagRetrievalEvaluation(
            retrieval_profile="baseline",
            total_questions=60,
            answerable_questions=54,
            recall_at_5=0.94,
            mrr=0.61,
            citation_locator_rate=1.0,
            no_answer_accuracy=1.0,
            paraphrase_consistency=0.9,
        )
        candidate = baseline.model_copy(
            update={"retrieval_profile": "local_semantic_candidate", "mrr": 0.67}
        )

        decision = decide_profile_promotion(baseline, candidate)

        self.assertTrue(decision["allowed"])
        self.assertEqual(decision["recommended_profile"], "local_semantic_candidate")


if __name__ == "__main__":
    unittest.main()
