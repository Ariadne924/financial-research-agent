from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.corpus_retrieval import CorpusIndex
from web.trusted_evidence import compile_workspace_bundle, evidence_rows


class TrustedEvidenceWorkspaceTests(unittest.TestCase):
    def test_workspace_rows_keep_ids_source_locations_and_routes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            annual = root / "01_annual_reports"
            annual.mkdir(parents=True)
            (annual / "云南锗业_2025年年度报告.md").write_text(
                "# 合并现金流量表\n\n2025年经营活动产生的现金流量净额为123456789元。\n",
                encoding="utf-8",
            )
            CorpusIndex.build(
                root,
                root / "corpus_index.v2.json",
                include_directories=("01_annual_reports",),
            )

            bundle = compile_workspace_bundle(root, "2025年经营现金流是多少？")
            rows = evidence_rows(bundle)

        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["证据编号"].startswith("rag-chunk-"))
        self.assertIn("合并现金流量表", rows[0]["来源定位"])
        self.assertIn("原始问题", rows[0]["检索路线"])
        self.assertIn("123456789", rows[0]["原文证据"])


if __name__ == "__main__":
    unittest.main()
