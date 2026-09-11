import json
import tempfile
import unittest
from pathlib import Path

from config import settings
from web.evidence import EvidenceStore
from web.research_graph import GraphContractError, load_research_graph


class ResearchGraphTests(unittest.TestCase):
    def _write(self, payload):
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "graph.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return tmp, path

    def test_loads_evidence_backed_graph_and_filters_around_focus(self):
        payload = {
            "schema_version": 1,
            "evidence": [{"id": "e1", "path": "note.md", "locator": "结论"}],
            "nodes": [
                {"id": "a", "label": "上游", "kind": "driver", "x": 0, "y": 0},
                {"id": "b", "label": "公司", "kind": "company", "x": 1, "y": 0},
                {"id": "c", "label": "无关", "kind": "driver", "x": 2, "y": 0},
            ],
            "edges": [
                {
                    "id": "ab",
                    "source": "a",
                    "target": "b",
                    "label": "传导",
                    "direction": "positive",
                    "thesis": "需求提升",
                    "monitoring": "销量",
                    "evidence_ids": ["e1"],
                }
            ],
        }
        tmp, path = self._write(payload)
        self.addCleanup(tmp.cleanup)

        graph = load_research_graph(path)
        view = graph.focus("b")

        self.assertEqual({node.id for node in view.nodes}, {"a", "b"})
        self.assertEqual(view.edges[0].evidence_ids, ("e1",))
        self.assertEqual(graph.claims()[0].kind, "inference")
        self.assertEqual(graph.claims()[0].evidence_ids, ("e1",))

    def test_rejects_edge_without_valid_evidence(self):
        payload = {
            "schema_version": 1,
            "evidence": [],
            "nodes": [
                {"id": "a", "label": "A", "kind": "driver", "x": 0, "y": 0},
                {"id": "b", "label": "B", "kind": "company", "x": 1, "y": 0},
            ],
            "edges": [
                {
                    "id": "ab",
                    "source": "a",
                    "target": "b",
                    "label": "传导",
                    "direction": "positive",
                    "thesis": "结论",
                    "monitoring": "指标",
                    "evidence_ids": ["missing"],
                }
            ],
        }
        tmp, path = self._write(payload)
        self.addCleanup(tmp.cleanup)

        with self.assertRaisesRegex(GraphContractError, "missing"):
            load_research_graph(path)

    def test_project_graph_resolves_every_source_without_path_or_page_errors(self):
        graph = load_research_graph(settings.DATA_DIR / "research_graph.v1.json")
        store = EvidenceStore(settings.DATA_DIR)

        resolved = [store.resolve(ref) for ref in graph.evidence.values()]

        self.assertTrue(all(item.precision in {"page", "section"} for item in resolved))

    def test_v2_query_returns_a_bounded_evidence_lineage_to_valuation(self):
        payload = {
            "schema_version": 2,
            "evidence": [
                {
                    "id": "policy",
                    "path": "policy.pdf",
                    "page": 1,
                    "publisher": "商务部",
                    "published_at": "2023-07-03",
                    "evidence_label": "fact_source_reported",
                    "confidence": "high",
                    "interest_status": "not_applicable",
                }
            ],
            "nodes": [
                {
                    "id": "control",
                    "label": "出口许可",
                    "kind": "policy",
                    "x": 0,
                    "y": 0,
                    "keywords": ["出口管制", "出口许可"],
                },
                {
                    "id": "business",
                    "label": "锗产品",
                    "kind": "business",
                    "x": 1,
                    "y": 0,
                    "keywords": ["锗产品"],
                },
                {
                    "id": "valuation",
                    "label": "估值",
                    "kind": "valuation",
                    "x": 2,
                    "y": 0,
                    "keywords": ["估值"],
                },
            ],
            "edges": [
                {
                    "id": "control-business",
                    "source": "control",
                    "target": "business",
                    "label": "许可约束",
                    "direction": "mixed",
                    "thesis": "许可影响出口节奏。",
                    "mechanism": "审批与最终用户核验影响交付时间。",
                    "monitoring": "许可证、出口量",
                    "affected_metrics": ["收入", "经营现金流"],
                    "confidence": "high",
                    "falsifier": "出口量和回款未受影响。",
                    "evidence_ids": ["policy"],
                },
                {
                    "id": "business-valuation",
                    "source": "business",
                    "target": "valuation",
                    "label": "盈利兑现",
                    "direction": "mixed",
                    "thesis": "盈利兑现影响估值。",
                    "mechanism": "收入和利润改变EPS与估值倍数。",
                    "monitoring": "EPS、PE",
                    "affected_metrics": ["EPS", "PE"],
                    "confidence": "medium",
                    "falsifier": "盈利与估值没有同步变化。",
                    "evidence_ids": ["policy"],
                },
            ],
        }
        tmp, path = self._write(payload)
        self.addCleanup(tmp.cleanup)

        graph = load_research_graph(path)
        view = graph.query("出口管制会怎样影响云南锗业估值？", max_nodes=20)

        self.assertEqual(
            [edge.id for edge in view.edges],
            ["control-business", "business-valuation"],
        )
        self.assertEqual(view.matched_node_ids, ("control", "valuation"))
        self.assertEqual(view.edges[0].affected_metrics, ("收入", "经营现金流"))
        self.assertEqual(view.edges[0].confidence, "high")

    def test_v2_broker_evidence_keeps_interest_disclosure_without_alleging_conflict(self):
        payload = {
            "schema_version": 2,
            "evidence": [
                {
                    "id": "broker",
                    "path": "broker.pdf",
                    "page": 16,
                    "publisher": "某券商",
                    "published_at": "2026-06-09",
                    "evidence_label": "analyst_interpretation",
                    "confidence": "medium",
                    "interest_status": "general_disclosure",
                    "interest_disclosure": "券商及关联机构可能持有证券或提供服务；不证明存在具体利益关系。",
                }
            ],
            "nodes": [
                {"id": "broker", "label": "券商评级", "kind": "source", "x": 0, "y": 0},
                {"id": "valuation", "label": "估值判断", "kind": "valuation", "x": 1, "y": 0},
            ],
            "edges": [
                {
                    "id": "broker-valuation",
                    "source": "broker",
                    "target": "valuation",
                    "label": "外部交叉验证",
                    "direction": "mixed",
                    "thesis": "评级仅用于交叉验证。",
                    "mechanism": "预测口径与潜在利益相关会影响评级可比性。",
                    "monitoring": "假设差异",
                    "affected_metrics": ["目标价"],
                    "confidence": "medium",
                    "falsifier": "独立模型与后续实际结果持续一致。",
                    "evidence_ids": ["broker"],
                }
            ],
        }
        tmp, path = self._write(payload)
        self.addCleanup(tmp.cleanup)

        graph = load_research_graph(path)

        evidence = graph.evidence["broker"]
        self.assertEqual(evidence.interest_status, "general_disclosure")
        self.assertIn("不证明", evidence.interest_disclosure)


if __name__ == "__main__":
    unittest.main()
