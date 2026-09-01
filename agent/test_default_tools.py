import json
import tempfile
import unittest
from pathlib import Path

from agent.default_tools import build_default_registry
from agent.schemas import ToolCall


class DefaultToolsTests(unittest.TestCase):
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
                "scenarios": {
                    "base": {"bridge": {"value_per_share": 8.5}}
                },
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

            result = registry.execute(
                ToolCall(step_id="step-dcf", tool="read_dcf", arguments={})
            )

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

            self.assertTrue(
                {"read_shareholders", "read_subsidiary_profit", "read_news"}
                <= names
            )
            self.assertEqual(result.status, "success")
            self.assertEqual(result.output["shareholders"]["company"], "云南锗业")
            self.assertEqual(result.evidence[0].locator, "第 82 页 · 控制权")


if __name__ == "__main__":
    unittest.main()
