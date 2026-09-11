import unittest

from agent.risk_agent import build_risk_register


class RiskAgentTests(unittest.TestCase):
    def setUp(self):
        self.report = {
            "year": 2025,
            "headline_fields": {
                "revenue": {
                    "value": 1_065_881_192.39,
                    "yoy": 38.89,
                    "source_page": 7,
                },
                "net_profit_attr": {
                    "value": 20_145_995.69,
                    "yoy": -62.06,
                    "source_page": 7,
                },
                "net_profit_deducted": {
                    "value": -6_806_650.08,
                    "yoy": -126.02,
                    "source_page": 7,
                },
                "op_cash_flow": {
                    "value": -187_347_968.19,
                    "yoy": -501.02,
                    "source_page": 7,
                },
            },
        }
        self.graph = {
            "as_of": "2026-08-30",
            "evidence": [
                {
                    "id": "primary-risk",
                    "path": "annual.pdf",
                    "page": 7,
                    "reliability": "primary",
                }
            ],
            "nodes": [
                {"id": "input", "label": "原料", "kind": "input"},
                {"id": "business", "label": "业务", "kind": "business"},
            ],
            "edges": [
                {
                    "id": "input_to_business",
                    "source": "input",
                    "target": "business",
                    "direction": "negative",
                    "label": "成本压力",
                    "thesis": "原料涨价可能压缩业务毛利率。",
                    "monitoring": "原料价、分部毛利率",
                    "evidence_ids": ["primary-risk"],
                }
            ],
        }
        self.pe_view = {
            "as_of": "2026-08-28",
            "current_pe_ttm": 45.0,
            "reference_pe_mean": 30.0,
            "reference_pe_method": "winsorized_mean_5_95",
            "available_period": {"percentile": 88.0},
        }

    def test_financial_rules_flag_profit_quality_without_fake_probability(self):
        result = build_risk_register(
            self.report,
            self.graph,
            self.pe_view,
            company="云南锗业",
        )

        risk_ids = {item.risk_id for item in result.risks}
        self.assertIn("financial-revenue-profit-divergence", risk_ids)
        self.assertIn("financial-cash-conversion", risk_ids)
        self.assertIn("financial-nonrecurring-dependence", risk_ids)
        self.assertFalse(hasattr(result.risks[0], "probability"))

    def test_corpus_association_preserves_evidence_and_is_not_a_realized_fact(self):
        result = build_risk_register(
            self.report,
            self.graph,
            self.pe_view,
            company="云南锗业",
        )

        item = next(risk for risk in result.risks if risk.risk_id == "corpus-input_to_business")
        self.assertEqual(item.status, "待验证语料关联")
        self.assertEqual(item.evidence_ids, ["primary-risk"])
        self.assertIn("原料价", item.monitoring)

    def test_high_pe_is_triaged_against_declared_mean_method(self):
        result = build_risk_register(
            self.report,
            self.graph,
            self.pe_view,
            company="云南锗业",
        )

        item = next(risk for risk in result.risks if risk.risk_id == "valuation-pe-compression")
        self.assertIn("30.00x", item.fact_pattern)
        self.assertIn("winsorized_mean_5_95", item.methodology)
        self.assertEqual(result.risks[0].priority, "high")

    def test_broker_general_disclosure_becomes_source_risk_not_conflict_allegation(self):
        self.graph["evidence"].append(
            {
                "id": "broker-report",
                "path": "broker.pdf",
                "page": 16,
                "publisher": "东吴证券",
                "evidence_label": "analyst_interpretation",
                "confidence": "medium",
                "interest_status": "general_disclosure",
                "interest_disclosure": (
                    "券商及关联机构可能持有相关证券或提供投资银行服务；"
                    "这是一般性披露，不证明存在具体利益关系。"
                ),
            }
        )
        self.graph["nodes"].extend(
            [
                {"id": "broker", "label": "券商评级", "kind": "source"},
                {"id": "valuation", "label": "估值", "kind": "valuation"},
            ]
        )
        self.graph["edges"].append(
            {
                "id": "broker_to_valuation",
                "source": "broker",
                "target": "valuation",
                "direction": "mixed",
                "label": "外部交叉验证",
                "thesis": "券商预测仅用于外部对照。",
                "monitoring": "预测假设与实际偏差",
                "evidence_ids": ["broker-report"],
            }
        )

        result = build_risk_register(
            self.report,
            self.graph,
            self.pe_view,
            company="云南锗业",
        )

        item = next(risk for risk in result.risks if risk.risk_id == "source-broker-report")
        self.assertEqual(item.status, "已披露来源风险")
        self.assertIn("不证明存在具体利益关系", item.fact_pattern)
        self.assertNotIn("存在利益冲突", item.fact_pattern)


if __name__ == "__main__":
    unittest.main()
