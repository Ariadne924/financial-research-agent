import tempfile
import unittest
from pathlib import Path

from computation.model_evaluation import evaluate_model
from config import settings


class ModelEvaluationTests(unittest.TestCase):
    def test_golden_set_scores_values_and_citations(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = evaluate_model(
                settings.DATA_DIR / "model" / "yg_002428_reported.v1.json",
                settings.DATA_DIR / "08_golden_set" / "model_financials.v1.json",
                Path(tmp) / "evaluation.json",
            )
        self.assertEqual(result["metrics"]["sample_count"], 6)
        self.assertEqual(result["metrics"]["extraction_accuracy"], 1.0)
        self.assertEqual(result["metrics"]["citation_location_accuracy"], 1.0)
        self.assertEqual(result["metrics"]["failed_sample_ids"], [])


if __name__ == "__main__":
    unittest.main()
