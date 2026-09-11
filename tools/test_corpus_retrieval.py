import json
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from tools.corpus_retrieval import CorpusIndex, CorpusQuery


class CorpusRetrievalTests(unittest.TestCase):
    def test_build_is_deterministic_and_preserves_source_locators(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            source = root / "07_policy" / "锗出口管制政策时间线.md"
            source.parent.mkdir(parents=True)
            source.write_text(
                "# 出口管制\n\n商务部对锗相关物项实施出口许可管理。\n",
                encoding="utf-8",
            )
            first_path = Path(tmp) / "first.json"
            second_path = Path(tmp) / "second.json"

            first = CorpusIndex.build(root, first_path, include_directories=("07_policy",))
            second = CorpusIndex.build(root, second_path, include_directories=("07_policy",))
            loaded = CorpusIndex.load(first_path, root)

        self.assertEqual(first.corpus_fingerprint, second.corpus_fingerprint)
        self.assertEqual(first.chunk_count, 1)
        chunk = loaded.fetch(loaded.chunks[0].chunk_id)
        self.assertEqual(chunk.source_path, "07_policy/锗出口管制政策时间线.md")
        self.assertEqual(chunk.locator, "章节：出口管制")
        self.assertEqual(len(chunk.document_sha256), 64)
        self.assertEqual(len(chunk.content_sha256), 64)

    def test_hybrid_search_returns_ranked_page_located_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            policy = root / "07_policy" / "锗出口管制政策时间线.md"
            annual = root / "01_annual_reports" / "云南锗业_2025年年度报告.md"
            policy.parent.mkdir(parents=True)
            annual.parent.mkdir(parents=True)
            policy.write_text(
                "# 出口许可\n\n锗相关物项出口需要向商务部申请许可证。\n",
                encoding="utf-8",
            )
            annual.write_text(
                "# 财务摘要\n\n2025年营业收入增长，归母净利润下降。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(
                root,
                index_path,
                include_directories=("01_annual_reports", "07_policy"),
            )
            index = CorpusIndex.load(index_path, root)

            result = index.search(CorpusQuery(query="商务部锗出口许可证", top_k=2))

        self.assertFalse(result.no_answer)
        self.assertEqual(result.hits[0].source_path, "07_policy/锗出口管制政策时间线.md")
        self.assertGreater(result.hits[0].hybrid_score, 0.5)
        self.assertTrue(result.hits[0].excerpt)
        self.assertTrue(result.hits[0].locator)

    def test_local_semantic_candidate_understands_financial_paraphrases_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            annual = root / "01_annual_reports"
            annual.mkdir(parents=True)
            (annual / "云南锗业_2025年年度报告.md").write_text(
                "# 利润\n\n归属于上市公司股东的净利润同比增长。\n",
                encoding="utf-8",
            )
            (annual / "云南锗业_2024年年度报告.md").write_text(
                "# 销量\n\n公司主要产品销量同比增长。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("01_annual_reports",))
            index = CorpusIndex.load(index_path, root)

            result = index.search(
                CorpusQuery(
                    query="企业赚的钱表现如何",
                    top_k=2,
                    min_score=0,
                    retrieval_profile="local_semantic_candidate",
                )
            )

        self.assertEqual(result.hits[0].source_path, "01_annual_reports/云南锗业_2025年年度报告.md")
        self.assertGreater(result.hits[0].semantic_score, 0)
        self.assertIn("local-domain-semantic", result.retrieval_method)

    def test_future_period_without_source_returns_explicit_gap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            annual = root / "01_annual_reports" / "云南锗业_2025年年度报告.md"
            annual.parent.mkdir(parents=True)
            annual.write_text("# 财务摘要\n\n2025年营业收入。\n", encoding="utf-8")
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("01_annual_reports",))
            index = CorpusIndex.load(index_path, root)

            result = index.search("云南锗业2027年第三季度实际净利润是多少？")

        self.assertTrue(result.no_answer)
        self.assertEqual(result.hits, [])
        self.assertIn("2027", result.gap_reason)

    def test_realized_half_year_question_rejects_quarter_and_forecast_announcements(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            interim = root / "02_interim_reports"
            interim.mkdir(parents=True)
            (interim / "云南锗业_2026年一季度报告.md").write_text(
                "# 实际业绩\n\n2026年第一季度归母净利润为910万元。\n",
                encoding="utf-8",
            )
            (interim / "云南锗业_2026年半年度公告.md").write_text(
                "# 业绩预告\n\n预计2026年半年度净利润增长。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("02_interim_reports",))
            index = CorpusIndex.load(index_path, root)

            result = index.search("云南锗业2026年半年度实际净利润是多少？")

        self.assertTrue(result.no_answer)
        self.assertEqual(result.hits, [])
        self.assertIn("半年度", result.gap_reason)

    def test_loading_rejects_an_index_after_source_content_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            source = root / "07_policy" / "policy.md"
            source.parent.mkdir(parents=True)
            source.write_text("# 政策\n\n原始内容。\n", encoding="utf-8")
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("07_policy",))
            source.write_text("# 政策\n\n已经改变的内容。\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "索引已过期"):
                CorpusIndex.load(index_path, root)

    def test_loading_rejects_an_index_after_ocr_sidecar_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            image = root / "09_images" / "锗价趋势.png"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"image-content")
            sidecar = image.with_suffix(".png.ocr.txt")
            sidecar.write_text("锗价 2025 年上升", encoding="utf-8")
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("09_images",))

            sidecar.write_text("已经变化的图片文字", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "索引已过期"):
                CorpusIndex.load(index_path, root)

    def test_loading_rejects_tampered_chunk_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            source = root / "07_policy" / "policy.md"
            source.parent.mkdir(parents=True)
            source.write_text("# 政策\n\n原始内容。\n", encoding="utf-8")
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("07_policy",))
            payload = json.loads(index_path.read_text(encoding="utf-8"))
            payload["chunks"][0]["text"] = "被篡改的索引内容。"
            index_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "索引内容完整性"):
                CorpusIndex.load(index_path, root)

    def test_single_q2_query_does_not_masquerade_half_year_cumulative_as_quarter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            interim = root / "02_interim_reports"
            interim.mkdir(parents=True)
            (interim / "云南锗业_2025年半年度报告.md").write_text(
                "# 合并现金流量表\n\n2025年上半年经营现金流为100万元。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("02_interim_reports",))
            index = CorpusIndex.load(index_path, root)

            result = index.search("云南锗业2025年第二季度单季度经营现金流是多少？")

        self.assertTrue(result.no_answer)
        self.assertIn("单季度", result.gap_reason)

    def test_search_indexes_spreadsheet_as_source_located_table_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            source = root / "06_price_data" / "云南锗业_锗价格.xlsx"
            source.parent.mkdir(parents=True)
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "年度价格"
            sheet.append(["期间", "锗价格（元/千克）"])
            sheet.append([2024, 1725.0])
            sheet.append([2025, 1850.5])
            workbook.save(source)
            index_path = Path(tmp) / "index.json"

            report = CorpusIndex.build(
                root,
                index_path,
                include_directories=("06_price_data",),
            )
            index = CorpusIndex.load(index_path, root)
            result = index.search("2025年锗价格是多少")
            table = index.fetch_element(result.hits[0].element_id)

        self.assertFalse(result.no_answer)
        self.assertEqual(report.indexed_document_count, 1)
        self.assertEqual(report.table_element_count, 1)
        self.assertEqual(report.text_element_count, 0)
        self.assertEqual(report.needs_ocr_document_count, 0)
        self.assertEqual(result.hits[0].modality, "table")
        self.assertEqual(result.hits[0].sheet, "年度价格")
        self.assertEqual(result.hits[0].cell_range, "A1:B3")
        self.assertEqual(result.hits[0].locator, "工作表：年度价格；单元格：A1:B3")
        self.assertIn("2025 | 1850.5", result.hits[0].excerpt)
        self.assertEqual(table.text, "期间 | 锗价格（元/千克） 2024 | 1725 2025 | 1850.5")
        self.assertEqual(table.cell_range, "A1:B3")

    def test_cross_document_search_reports_required_source_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            annual = root / "01_annual_reports" / "云南锗业_2025年年度报告.md"
            broker = root / "04_research_reports" / "云南锗业_2025年评级报告.md"
            annual.parent.mkdir(parents=True)
            broker.parent.mkdir(parents=True)
            annual.write_text(
                "# 业绩\n\n云南锗业2025年营业收入增长，归母净利润下降。\n",
                encoding="utf-8",
            )
            broker.write_text(
                "# 评级\n\n研究机构根据云南锗业盈利预测给出增持评级。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(
                root,
                index_path,
                include_directories=("01_annual_reports", "04_research_reports"),
            )
            index = CorpusIndex.load(index_path, root)

            complete = index.search(
                CorpusQuery(
                    query="云南锗业财报业绩是否支持研究机构评级",
                    top_k=4,
                    required_source_types=["annual_report", "broker_research"],
                )
            )
            partial = index.search(
                CorpusQuery(
                    query="云南锗业财报业绩是否得到监管处罚材料支持",
                    top_k=4,
                    required_source_types=["annual_report", "policy"],
                )
            )

        self.assertEqual(complete.status, "complete")
        self.assertEqual(complete.missing_source_types, [])
        self.assertEqual(
            {hit.source_type for hit in complete.hits},
            {"annual_report", "broker_research"},
        )
        self.assertEqual(partial.status, "partial")
        self.assertFalse(partial.no_answer)
        self.assertEqual(partial.missing_source_types, ["policy"])
        self.assertIn("policy", partial.gap_reason)


if __name__ == "__main__":
    unittest.main()
