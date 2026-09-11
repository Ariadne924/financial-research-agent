import json
import unittest
from pathlib import Path

from computation.model_profile import build_model_profile


class ModelProfileTests(unittest.TestCase):
    def test_profile_contains_cash_flow_and_reference_metric_taxonomy(self):
        payload = json.loads(
            Path("logs/output/model_package/model_output.json").read_text(encoding="utf-8")
        )
        profile = build_model_profile(payload, "base")

        self.assertEqual(profile["periods"], ["2024A", "2025A", "2026E", "2027E", "2028E"])
        self.assertIn("现金流量表", profile["sections"])
        cash_labels = [row["指标"] for row in profile["sections"]["现金流量表"]]
        self.assertIn("经营活动现金流", cash_labels)
        self.assertIn("自由现金流", cash_labels)
        self.assertIn("其他经营调整（净额）", cash_labels)
        self.assertIn("递延税款", cash_labels)
        self.assertIn("收购／处置投资", cash_labels)
        self.assertIn("投资活动现金流", cash_labels)
        self.assertIn("发行／回购股份", cash_labels)
        self.assertIn("融资活动现金流", cash_labels)
        self.assertIn("净债务变化", cash_labels)
        quality_labels = [
            row["指标"]
            for section in ("经营表现", "盈利质量")
            for row in profile["sections"][section]
        ]
        self.assertIn("现金实现比率", quality_labels)
        self.assertIn("利息保障倍数", quality_labels)
        self.assertIn("资本回报率（ROCE）", quality_labels)
        self.assertIn("净资产收益率（ROE）", quality_labels)
        self.assertIn("营业利润率", quality_labels)
        self.assertIn("EBITDA 利润率", quality_labels)
        self.assertIn("资产更新率", quality_labels)
        self.assertIn("实际税率", quality_labels)
        self.assertIn("净债务权益比", quality_labels)
        cash_labels = [row["指标"] for row in profile["sections"]["现金流量表"]]
        self.assertIn("折旧摊销", cash_labels)
        self.assertIn("营运资本变化", cash_labels)
        balance_labels = [row["指标"] for row in profile["sections"]["资产负债表"]]
        self.assertIn("净债务", balance_labels)

        rows = {row["指标"]: row for section in profile["sections"].values() for row in section}
        self.assertAlmostEqual(rows["折旧摊销"]["2025A"], 1.451114, places=6)
        self.assertAlmostEqual(rows["净债务"]["2025A"], 11.042535, places=6)
        self.assertAlmostEqual(rows["资产更新率"]["2025A"], 0.66, places=2)
        self.assertAlmostEqual(rows["净利润"]["2024A"], 0.480678, places=6)
        self.assertAlmostEqual(rows["经营活动现金流"]["2024A"], -0.311715, places=6)
        self.assertEqual(profile["definitions"]["折旧摊销"]["classification"], "inferred")


if __name__ == "__main__":
    unittest.main()
