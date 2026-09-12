from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from tools.corpus_retrieval import CorpusIndex
from tools.evidence_compiler import EvidenceCompiler, EvidenceRequest


def _write_sample_registry(root: Path) -> None:
    (root / "corpus_registry.v1.json").write_text(
        '{"schema_version":1,"issuers":['
        '{"entity_id":"SZSE-002428","name":"云南锗业",'
        '"ticker":"002428.SZ","aliases":[],"role":"research_target"},'
        '{"entity_id":"SSE-600497","name":"驰宏锌锗",'
        '"ticker":"600497.SH","aliases":[],"role":"comparable"}'
        "]}",
        encoding="utf-8",
    )


class EvidenceCompilerTests(unittest.TestCase):
    def test_new_registered_company_needs_no_retrieval_code_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            reports = root / "01_annual_reports"
            reports.mkdir(parents=True)
            (root / "corpus_registry.v1.json").write_text(
                '{"schema_version":1,"issuers":['
                '{"entity_id":"SZSE-000001","name":"平安银行",'
                '"ticker":"000001.SZ","aliases":["平银"],"role":"research_target"},'
                '{"entity_id":"SSE-600000","name":"浦发银行",'
                '"ticker":"600000.SH","aliases":[],"role":"comparable"}'
                "]}",
                encoding="utf-8",
            )
            (reports / "平安银行_2025年年度报告.md").write_text(
                "# 合并现金流量表\n\n平安银行2025年经营活动现金流为100亿元。\n",
                encoding="utf-8",
            )
            (reports / "浦发银行_2025年年度报告.md").write_text(
                "# 合并现金流量表\n\n浦发银行2025年经营活动现金流为900亿元。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("01_annual_reports",))
            index = CorpusIndex.load(index_path, root)

            bundle = EvidenceCompiler(index).compile(
                EvidenceRequest(question="000001在2025年的经营现金流是多少？")
            )

        self.assertEqual(bundle.query_plan.entity_id, "SZSE-000001")
        self.assertEqual(bundle.query_plan.issuer_name, "平安银行")
        self.assertTrue(bundle.items)
        self.assertTrue(all("平安银行" in item.evidence.source for item in bundle.items))
        self.assertTrue(all(item.evidence.entity_id == "SZSE-000001" for item in bundle.items))

    def test_cross_company_question_keeps_evidence_from_both_registered_issuers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            reports = root / "01_annual_reports"
            reports.mkdir(parents=True)
            (root / "corpus_registry.v1.json").write_text(
                '{"schema_version":1,"issuers":['
                '{"entity_id":"SZSE-000001","name":"平安银行",'
                '"ticker":"000001.SZ","aliases":[],"role":"research_target"},'
                '{"entity_id":"SSE-600000","name":"浦发银行",'
                '"ticker":"600000.SH","aliases":[],"role":"comparable"}'
                "]}",
                encoding="utf-8",
            )
            (reports / "平安银行_2025年年度报告.md").write_text(
                "# 现金流量表\n\n平安银行2025年经营现金流为100亿元。\n",
                encoding="utf-8",
            )
            (reports / "浦发银行_2025年年度报告.md").write_text(
                "# 现金流量表\n\n浦发银行2025年经营现金流为900亿元。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("01_annual_reports",))
            index = CorpusIndex.load(index_path, root)

            bundle = EvidenceCompiler(index).compile(
                EvidenceRequest(
                    question="比较平安银行与浦发银行2025年的经营现金流",
                    max_evidence=6,
                )
            )

        self.assertIsNone(bundle.query_plan.entity_id)
        self.assertIsNone(bundle.query_plan.issuer_name)
        self.assertEqual(
            {item.evidence.entity_id for item in bundle.items},
            {"SZSE-000001", "SSE-600000"},
        )

    def test_compiles_multi_route_hits_into_an_extractive_evidence_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            reports = root / "01_annual_reports"
            reports.mkdir(parents=True)
            source = reports / "云南锗业_2025年年度报告.md"
            source.write_text(
                "# 合并现金流量表\n\n"
                "单位：人民币元。2025年经营活动产生的现金流量净额为123456789元，"
                "该数据为合并报表口径。\n\n"
                "# 公司治理\n\n董事会召开十次会议。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("01_annual_reports",))
            index = CorpusIndex.load(index_path, root)

            bundle = EvidenceCompiler(index).compile(
                EvidenceRequest(
                    question="云南锗业2025年的经营现金流是多少？",
                    max_evidence=3,
                )
            )

        self.assertEqual(bundle.status, "complete")
        self.assertEqual(bundle.query_plan.metric_id, "cash_flow.net_cash_from_operations")
        self.assertGreaterEqual(len(bundle.query_plan.routes), 2)
        self.assertEqual(len(bundle.items), 1)
        item = bundle.items[0]
        self.assertTrue(item.evidence.id.startswith("rag-chunk-"))
        self.assertIn("经营活动产生的现金流量净额为123456789元", item.evidence.excerpt)
        self.assertNotIn("董事会召开十次会议", item.evidence.excerpt)
        self.assertEqual(
            item.evidence.content_sha256,
            hashlib.sha256(item.evidence.excerpt.encode("utf-8")).hexdigest(),
        )
        self.assertEqual(len(item.source_content_sha256), 64)
        self.assertTrue(item.retrieval_routes)
        self.assertEqual(bundle.compression_method, "extractive-window-v1")

    def test_preserves_required_source_coverage_and_reports_missing_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            reports = root / "01_annual_reports"
            reports.mkdir(parents=True)
            (reports / "云南锗业_2025年年度报告.md").write_text(
                "# 财务数据\n\n云南锗业2025年营业收入为7.67亿元。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("01_annual_reports",))
            index = CorpusIndex.load(index_path, root)

            bundle = EvidenceCompiler(index).compile(
                EvidenceRequest(
                    question="财报数据是否支持券商评级？",
                    required_source_types=("annual_report", "broker_research"),
                )
            )

        self.assertEqual(bundle.status, "partial")
        self.assertEqual(bundle.missing_source_types, ("broker_research",))
        self.assertIn("broker_research", bundle.gap_reason)

    def test_query_plan_keeps_reporting_period_and_consolidation_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            reports = root / "02_interim_reports"
            reports.mkdir(parents=True)
            (reports / "云南锗业_2025年半年度报告.md").write_text(
                "# 母公司现金流量表\n\n母公司2025年上半年经营活动产生的现金流量净额为100万元。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("02_interim_reports",))
            index = CorpusIndex.load(index_path, root)

            bundle = EvidenceCompiler(index).compile(
                EvidenceRequest(question="母公司2025年半年度经营现金流是多少？")
            )

        self.assertEqual(bundle.query_plan.period_year, 2025)
        self.assertEqual(bundle.query_plan.period_type, "H1")
        self.assertEqual(bundle.query_plan.consolidation_scope, "parent_company")

    def test_extractive_compression_keeps_the_answer_and_its_limiting_qualifier(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            reports = root / "02_interim_reports"
            reports.mkdir(parents=True)
            irrelevant = "公司持续完善治理制度并组织董事培训。" * 24
            source_text = (
                "# 财务摘要\n\n"
                f"{irrelevant}"
                "2025年上半年经营活动产生的现金流量净额为100万元。"
                "上述数据未经审计，且仅为母公司口径。"
                "公司还披露了其他治理事项。"
            )
            (reports / "云南锗业_2025年半年度报告.md").write_text(
                source_text,
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("02_interim_reports",))
            index = CorpusIndex.load(index_path, root)

            bundle = EvidenceCompiler(index).compile(
                EvidenceRequest(question="2025年上半年经营现金流是多少？", max_evidence=1)
            )

        excerpt = bundle.items[0].evidence.excerpt
        self.assertIn("经营活动产生的现金流量净额为100万元", excerpt)
        self.assertIn("未经审计，且仅为母公司口径", excerpt)
        self.assertNotIn(irrelevant, excerpt)

    def test_named_issuer_does_not_leak_comparable_company_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            annual = root / "01_annual_reports"
            comparable = root / "05_comparable"
            annual.mkdir(parents=True)
            comparable.mkdir(parents=True)
            _write_sample_registry(root)
            (annual / "云南锗业_2025年年度报告.md").write_text(
                "# 现金流量表\n\n云南锗业2025年经营现金流为100万元。\n",
                encoding="utf-8",
            )
            (comparable / "驰宏锌锗_2025年年度报告.md").write_text(
                "# 现金流量表\n\n驰宏锌锗2025年经营现金流为900万元。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(
                root,
                index_path,
                include_directories=("01_annual_reports", "05_comparable"),
            )
            index = CorpusIndex.load(index_path, root)

            bundle = EvidenceCompiler(index).compile(
                EvidenceRequest(question="云南锗业2025年经营现金流是多少？")
            )

        self.assertEqual(bundle.query_plan.entity_id, "SZSE-002428")
        self.assertEqual(bundle.query_plan.issuer_name, "云南锗业")
        self.assertTrue(bundle.items)
        self.assertTrue(all("云南锗业" in item.evidence.source for item in bundle.items))

    def test_explicit_stock_code_is_normalized_to_the_corpus_issuer_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            reports = root / "01_annual_reports"
            reports.mkdir(parents=True)
            _write_sample_registry(root)
            (reports / "云南锗业_2025年年度报告.md").write_text(
                "# 合并现金流量表\n\n经营活动产生的现金流量净额为100万元。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("01_annual_reports",))
            index = CorpusIndex.load(index_path, root)

            bundle = EvidenceCompiler(index).compile(
                EvidenceRequest(
                    question="2025年经营现金流是多少？",
                    issuer="002428",
                )
            )

        self.assertEqual(bundle.query_plan.issuer_name, "云南锗业")
        self.assertTrue(bundle.items)

    def test_explicit_consolidated_scope_excludes_parent_company_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            reports = root / "01_annual_reports"
            reports.mkdir(parents=True)
            (reports / "云南锗业_2025年年度报告.md").write_text(
                "# 合并现金流量表\n\n经营活动产生的现金流量净额为100万元。\n\n"
                "# 母公司现金流量表\n\n经营活动产生的现金流量净额为900万元。\n",
                encoding="utf-8",
            )
            index_path = Path(tmp) / "index.json"
            CorpusIndex.build(root, index_path, include_directories=("01_annual_reports",))
            index = CorpusIndex.load(index_path, root)

            bundle = EvidenceCompiler(index).compile(
                EvidenceRequest(question="云南锗业2025年合并口径经营现金流是多少？")
            )

        self.assertTrue(bundle.items)
        self.assertTrue(all("母公司" not in item.evidence.locator for item in bundle.items))
        self.assertTrue(
            all(item.evidence.consolidation_scope == "consolidated" for item in bundle.items)
        )


if __name__ == "__main__":
    unittest.main()
