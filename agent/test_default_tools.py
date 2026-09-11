import json
import tempfile
import unittest
from pathlib import Path

from agent.default_tools import build_default_registry
from agent.schemas import ToolCall
from tools.corpus_retrieval import CorpusIndex


class DefaultToolsTests(unittest.TestCase):
    def test_search_corpus_tool_returns_source_located_rag_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            output_dir = root / "output"
            source = data_dir / "01_annual_reports" / "云南锗业_2025年年度报告.md"
            source.parent.mkdir(parents=True)
            output_dir.mkdir()
            source.write_text(
                "# 主要会计数据\n\n2025年营业收入为1065881192.39元。\n",
                encoding="utf-8",
            )
            CorpusIndex.build(
                data_dir,
                data_dir / "corpus_index.v1.json",
                include_directories=("01_annual_reports",),
            )
            registry = build_default_registry(output_dir, data_dir=data_dir)

            result = registry.execute(
                ToolCall(
                    step_id="step-rag",
                    tool="search_corpus",
                    arguments={"query": "云南锗业2025年营业收入", "top_k": 3},
                )
            )

        self.assertEqual(result.status, "success")
        self.assertFalse(result.output["search"]["no_answer"])
        bundle = result.output["evidence_bundle"]
        self.assertEqual(bundle["status"], "complete")
        self.assertEqual(bundle["query_plan"]["metric_id"], "income.revenue")
        self.assertGreaterEqual(len(bundle["query_plan"]["routes"]), 2)
        self.assertEqual(len(result.evidence), 1)
        self.assertEqual(result.evidence[0].locator, "章节：主要会计数据")
        self.assertEqual(len(result.evidence[0].sha256), 64)
        self.assertEqual(len(result.evidence[0].content_sha256), 64)

    def test_relationship_network_tool_returns_question_specific_evidence_path(self):
        root = Path(__file__).resolve().parents[1]
        registry = build_default_registry(
            root / "logs" / "output",
            data_dir=root / "data",
        )

        result = registry.execute(
            ToolCall(
                step_id="step-network",
                tool="read_relationship_network",
                arguments={"question": "出口管制怎样影响云南锗业盈利与估值？"},
            )
        )

        self.assertEqual(result.status, "success")
        network = result.output["relationship_network"]
        edge_ids = {item["id"] for item in network["edges"]}
        self.assertIn("controls_to_ge_price", edge_ids)
        self.assertIn("company_to_valuation", edge_ids)
        self.assertLessEqual(len(network["nodes"]), 20)
        self.assertTrue(result.evidence)
        self.assertTrue(all(item.locator for item in result.evidence))

    def test_relationship_network_accepts_common_model_argument_alias(self):
        root = Path(__file__).resolve().parents[1]
        registry = build_default_registry(
            root / "logs" / "output",
            data_dir=root / "data",
        )

        result = registry.execute(
            ToolCall(
                step_id="step-network-alias",
                tool="read_relationship_network",
                arguments={"research_question": "券商评级是否存在来源风险？"},
            )
        )

        self.assertEqual(result.status, "success")
        self.assertEqual(
            result.output["relationship_network"]["question"],
            "券商评级是否存在来源风险？",
        )

    def test_snapshot_tool_exposes_page_located_segment_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "issuer_2025.pdf"
            source.write_bytes(b"controlled annual report")
            payload = {
                "reports": [
                    {
                        "year": 2025,
                        "report": {"path": str(source)},
                        "headline_fields": {
                            "net_profit_attr": {
                                "value": 20_000_000,
                                "unit": "元",
                                "source_page": 7,
                            }
                        },
                        "segments": [
                            {
                                "type": "product",
                                "name": "化合物半导体材料",
                                "revenue": 137_852_981.01,
                                "unit": "元",
                                "source_page": 20,
                            }
                        ],
                        "calc": {},
                    }
                ]
            }
            (root / "consolidated.json").write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
            registry = build_default_registry(root)

            result = registry.execute(
                ToolCall(
                    step_id="step-1",
                    tool="read_research_snapshot",
                    arguments={"year": 2025},
                )
            )

            evidence = {item.id: item for item in result.evidence}
            self.assertEqual(result.status, "success")
            self.assertIn("annual-report-2025-segments", evidence)
            self.assertEqual(evidence["annual-report-2025-segments"].locator, "第 20 页 · 分部数据")
            self.assertIn("化合物半导体材料", evidence["annual-report-2025-segments"].excerpt)

    def test_dcf_tool_exposes_calculation_and_underlying_source_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = {
                "status": "screen-grade",
                "historical_basis": {"rows": []},
                "assumption_checks": [],
                "wacc": {"value": 0.10},
                "scenarios": {"base": {"bridge": {"value_per_share": 8.5}}},
                "sensitivity": {},
                "qa": {},
                "scope": {},
                "source_ledger": [
                    {
                        "id": "SRC-RF",
                        "label": "10年期国债",
                        "url": "https://example.test/rf",
                        "classification": "fact_market_data",
                        "confidence": "high",
                    }
                ],
            }
            (root / "dcf.json").write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
            registry = build_default_registry(root)

            result = registry.execute(ToolCall(step_id="step-dcf", tool="read_dcf", arguments={}))

            evidence = {item.id: item for item in result.evidence}
            self.assertEqual(result.status, "success")
            self.assertIn("dcf-model-output", evidence)
            self.assertEqual(evidence["SRC-RF"].locator, "https://example.test/rf")

    def test_registry_exposes_non_preset_research_domains_as_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            output_dir = root / "output"
            data_dir.mkdir()
            output_dir.mkdir()
            shareholders = {
                "company": "云南锗业",
                "control": {
                    "state_controlled": False,
                    "evidence": {"path": "annual.pdf", "page": 82},
                },
                "snapshots": [],
            }
            (data_dir / "shareholders.v1.json").write_text(
                json.dumps(shareholders, ensure_ascii=False),
                encoding="utf-8",
            )
            registry = build_default_registry(output_dir, data_dir=data_dir)

            names = {item["name"] for item in registry.descriptions()}
            result = registry.execute(
                ToolCall(
                    step_id="step-shareholders",
                    tool="read_shareholders",
                    arguments={},
                )
            )

            self.assertTrue({"read_shareholders", "read_subsidiary_profit", "read_news"} <= names)
            self.assertEqual(result.status, "success")
            self.assertEqual(result.output["shareholders"]["company"], "云南锗业")
            self.assertEqual(result.evidence[0].locator, "第 82 页 · 控制权")

    def test_shareholder_tool_exposes_deterministic_pledge_risk_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            output_dir = root / "output"
            data_dir.mkdir()
            output_dir.mkdir()
            payload = {
                "company": "云南锗业",
                "share_capital": 1000,
                "control": {
                    "state_controlled": False,
                    "evidence": {"path": "annual.pdf", "page": 82},
                },
                "snapshots": [
                    {
                        "period": "2026Q1",
                        "as_of": "2026-03-31",
                        "source": {"path": "quarter.pdf", "pages": [5]},
                        "holders": [
                            {
                                "name": "控股股东",
                                "shares": 200,
                                "category": "controlling_private",
                                "pledged_shares": 80,
                            },
                            {
                                "name": "一致行动人",
                                "shares": 100,
                                "category": "concert_private",
                                "pledged_shares": 0,
                            },
                        ],
                    }
                ],
            }
            (data_dir / "shareholders.v1.json").write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
            registry = build_default_registry(output_dir, data_dir=data_dir)

            result = registry.execute(
                ToolCall(step_id="step-shareholders", tool="read_shareholders")
            )

        self.assertEqual(result.status, "success")
        self.assertIn("40.0%", result.output["summary"])
        self.assertIn("8.00%", result.output["summary"])
        self.assertEqual(result.output["summary_kind"], "inference")
        self.assertIn("平仓线", result.output["summary_falsifier"])

    def test_risk_tool_joins_financial_pe_and_corpus_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            output_dir = root / "output"
            data_dir.mkdir()
            output_dir.mkdir()
            annual = data_dir / "annual.pdf"
            annual.write_bytes(b"annual")
            report = {
                "year": 2025,
                "report": {"path": str(annual)},
                "headline_fields": {
                    "revenue": {"value": 120, "yoy": 20, "source_page": 7},
                    "net_profit_attr": {"value": 10, "yoy": -10, "source_page": 7},
                    "net_profit_deducted": {"value": -2, "yoy": -120, "source_page": 7},
                    "op_cash_flow": {"value": -5, "yoy": -130, "source_page": 7},
                },
            }
            (output_dir / "consolidated.json").write_text(
                json.dumps({"reports": [report]}), encoding="utf-8"
            )
            graph = {
                "company": "云南锗业",
                "as_of": "2026-01-01",
                "evidence": [],
                "nodes": [],
                "edges": [],
            }
            (data_dir / "research_graph.v1.json").write_text(
                json.dumps(graph, ensure_ascii=False), encoding="utf-8"
            )
            pe_rows = [
                {"date": "2025-01-01", "pe_ttm": 10},
                {"date": "2025-01-02", "pe_ttm": 20},
            ]
            (data_dir / "market_pe_history.v1.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "source": "fixture",
                        "rows": pe_rows,
                    }
                ),
                encoding="utf-8",
            )
            registry = build_default_registry(output_dir, data_dir=data_dir)

            result = registry.execute(
                ToolCall(
                    step_id="step-risk",
                    tool="read_risk_register",
                    arguments={},
                )
            )

            self.assertEqual(result.status, "success")
            self.assertIn("risk_register", result.output)
            self.assertIn(
                "annual-report-2025-op_cash_flow",
                {item.id for item in result.evidence},
            )
            self.assertIn(
                "market-pe-history",
                {item.id for item in result.evidence},
            )


if __name__ == "__main__":
    unittest.main()
