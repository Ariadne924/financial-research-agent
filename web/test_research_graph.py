# -*- coding: utf-8 -*-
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


if __name__ == "__main__":
    unittest.main()
