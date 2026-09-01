import json
import unittest
from pathlib import Path

from computation.model_profile import build_model_profile


class ModelProfileTests(unittest.TestCase):
    def test_profile_contains_cash_flow_and_reference_metric_taxonomy(self):
        payload = json.loads(Path("logs/output/model_package/model_output.json").read_text(encoding="utf-8"))
        profile = build_model_profile(payload, "base")

        self.assertEqual(profile["periods"], ["2024A", "2025A", "2026E", "2027E", "2028E"])
        self.assertIn("现金流量表", profile["sections"])
        cash_labels = [row["指标"] for row in profile["sections"]["现金流量表"]]
        self.assertIn("经营活动现金流", cash_labels)
        self.assertIn("自由现金流", cash_labels)
        quality_labels = [row["指标"] for row in profile["sections"]["盈利质量"]]
        self.assertIn("现金实现比率", quality_labels)
        self.assertIn("利息保障倍数", quality_labels)


if __name__ == "__main__":
    unittest.main()
