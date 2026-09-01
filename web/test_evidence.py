# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path

import pymupdf

from web.evidence import EvidenceError, EvidenceRef, EvidenceStore


class EvidenceStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "note.md").write_text(
            "# 研究笔记\n\n## 核心结论\n第一条证据。\n\n## 风险\n第二条证据。\n",
            encoding="utf-8",
        )
        doc = pymupdf.open()
        doc.new_page().insert_text((72, 72), "source page one")
        doc.save(self.root / "report.pdf")
        doc.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_markdown_heading_returns_exact_section_excerpt(self):
        store = EvidenceStore(self.root)
        ref = EvidenceRef("note", "note.md", locator="核心结论")

        resolved = store.resolve(ref)

        self.assertEqual(resolved.precision, "section")
        self.assertIn("第一条证据", resolved.excerpt)
        self.assertNotIn("第二条证据", resolved.excerpt)

    def test_missing_heading_degrades_to_file_level_without_fake_excerpt(self):
        store = EvidenceStore(self.root)

        resolved = store.resolve(EvidenceRef("note", "note.md", locator="不存在"))

        self.assertEqual(resolved.precision, "file")
        self.assertIsNone(resolved.excerpt)

    def test_pdf_page_is_rendered_only_when_the_page_exists(self):
        store = EvidenceStore(self.root)
        ref = EvidenceRef("pdf", "report.pdf", page=1)

        rendered = store.render_pdf_page(ref)

        self.assertGreater(len(rendered), 100)

    def test_invalid_pdf_page_has_actionable_error(self):
        store = EvidenceStore(self.root)
        with self.assertRaisesRegex(EvidenceError, "只有 1 页"):
            store.render_pdf_page(EvidenceRef("pdf", "report.pdf", page=2))

    def test_path_cannot_escape_controlled_corpus(self):
        store = EvidenceStore(self.root)
        with self.assertRaisesRegex(EvidenceError, "受控语料"):
            store.resolve(EvidenceRef("unsafe", "../secret.txt"))


if __name__ == "__main__":
    unittest.main()
