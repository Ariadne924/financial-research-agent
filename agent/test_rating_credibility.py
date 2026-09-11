from __future__ import annotations

import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from agent.agent_protocol import EvidenceRef
from agent.default_tools import build_default_registry
from agent.rating_credibility import (
    AssumptionSourceKind,
    AssumptionSourceRecord,
    CoverageDimension,
    CoverageRecord,
    EntityRelationKind,
    EvidenceStatus,
    ForecastRecord,
    HoldingRecord,
    InstitutionEntity,
    RatingCredibilityQuery,
    RatingFactDataset,
    RatingRecord,
)
from agent.rating_workflow import RatingCredibilityWorkflow
from agent.schemas import ToolCall
from tools.rating_fact_store import RatingFactStore


def _evidence(source_id: str, page: int) -> EvidenceRef:
    return EvidenceRef(
        source_id=source_id,
        document="controlled.pdf",
        location=f"第 {page} 页",
        value="受控原文片段",
    )


class RatingFactStoreTests(unittest.TestCase):
    def test_alias_query_includes_affiliated_holder_without_collapsing_legal_entities(self):
        dataset = RatingFactDataset(
            entities=[
                InstitutionEntity(
                    entity_id="broker-dw",
                    canonical_name="东吴证券股份有限公司",
                    aliases=["东吴证券", "东吴"],
                ),
                InstitutionEntity(
                    entity_id="broker-dw-am",
                    canonical_name="东吴证券资产管理有限公司",
                    aliases=["东吴资管"],
                    parent_entity_id="broker-dw",
                    relation_to_parent=EntityRelationKind.SUBSIDIARY,
                ),
            ],
            holdings=[
                HoldingRecord(
                    holder_entity_id="broker-dw-am",
                    ticker="002428.SZ",
                    status=EvidenceStatus.PRESENT,
                    holding_ratio=Decimal("0.0042"),
                    as_of_date=date(2026, 3, 31),
                    evidence=_evidence("q1-shareholders", 5),
                )
            ],
            ratings=[
                RatingRecord(
                    institution_id="broker-dw",
                    ticker="002428.SZ",
                    report_date=date(2026, 6, 9),
                    rating="买入",
                    evidence=_evidence("broker-report", 1),
                )
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rating_facts.duckdb"
            RatingFactStore.build(path, dataset)

            bundle = RatingFactStore(path).collect(
                RatingCredibilityQuery(
                    institution_name="东吴证券",
                    ticker="002428.SZ",
                )
            )
            affiliate_bundle = RatingFactStore(path).collect(
                RatingCredibilityQuery(
                    institution_name="东吴资管",
                    ticker="002428.SZ",
                )
            )

        self.assertEqual(bundle.institution.entity_id, "broker-dw")
        self.assertEqual(bundle.related_entity_ids, ["broker-dw", "broker-dw-am"])
        self.assertEqual(bundle.holdings[0].holder_entity_id, "broker-dw-am")
        self.assertEqual(bundle.holdings[0].holding_ratio, Decimal("0.0042"))
        self.assertEqual(bundle.holdings[0].status, EvidenceStatus.PRESENT)
        self.assertEqual(affiliate_bundle.related_entity_ids, ["broker-dw", "broker-dw-am"])
        self.assertEqual(affiliate_bundle.ratings[0].institution_id, "broker-dw")


class RatingCredibilityWorkflowTests(unittest.TestCase):
    def test_fixed_workflow_separates_association_from_distortion_evidence(self):
        dataset = RatingFactDataset(
            entities=[
                InstitutionEntity(
                    entity_id="broker-dw",
                    canonical_name="东吴证券股份有限公司",
                    aliases=["东吴证券"],
                )
            ],
            ratings=[
                RatingRecord(
                    institution_id="broker-dw",
                    ticker="002428.SZ",
                    report_date=date(2026, 6, 9),
                    rating="买入",
                    target_price=Decimal("85.50"),
                    evidence=_evidence("broker-report", 1),
                ),
                RatingRecord(
                    institution_id="broker-dw",
                    ticker="002428.SZ",
                    report_date=date(2025, 6, 9),
                    rating="增持",
                    target_price=Decimal("30.00"),
                    evidence=_evidence("broker-history", 1),
                ),
            ],
            holdings=[
                HoldingRecord(
                    holder_entity_id="broker-dw",
                    ticker="002428.SZ",
                    status=EvidenceStatus.PRESENT,
                    holding_ratio=Decimal("0.0042"),
                    as_of_date=date(2026, 3, 31),
                    evidence=_evidence("q1-shareholders", 5),
                )
            ],
            forecasts=[
                ForecastRecord(
                    institution_id="broker-dw",
                    ticker="002428.SZ",
                    fiscal_period="2024",
                    forecast_value=Decimal("120"),
                    actual_value=Decimal("100"),
                    evidence=_evidence("forecast-2024", 2),
                ),
                ForecastRecord(
                    institution_id="broker-dw",
                    ticker="002428.SZ",
                    fiscal_period="2025",
                    forecast_value=Decimal("90"),
                    actual_value=Decimal("100"),
                    evidence=_evidence("forecast-2025", 2),
                ),
            ],
            assumptions=[
                AssumptionSourceRecord(
                    institution_id="broker-dw",
                    ticker="002428.SZ",
                    assumption_name="2026年归母净利润",
                    source_kind=AssumptionSourceKind.INSTITUTION_INDEPENDENT,
                    evidence=_evidence("broker-assumption", 13),
                )
            ],
            coverage=[
                CoverageRecord(
                    institution_id="broker-dw",
                    ticker="002428.SZ",
                    dimension=CoverageDimension.BUSINESS_INVOLVEMENT,
                    status=EvidenceStatus.CONFIRMED_ABSENT,
                    scope="已核查报告明确覆盖的承销、保荐与定增关系",
                    evidence=_evidence("broker-disclosure", 16),
                )
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rating_facts.duckdb"
            store = RatingFactStore.build(path, dataset)

            result = RatingCredibilityWorkflow(store).run(
                RatingCredibilityQuery(
                    institution_name="东吴证券",
                    ticker="002428.SZ",
                )
            )

        self.assertEqual(
            [item.stage for item in result.workflow_trace],
            [
                "resolve_entity",
                "rating",
                "holding",
                "business_involvement",
                "rating_history",
                "forecast_accuracy",
                "assumption_source",
                "assess",
                "validate",
            ],
        )
        self.assertEqual(result.holding.status, EvidenceStatus.PRESENT)
        self.assertEqual(result.business_involvement.status, EvidenceStatus.CONFIRMED_ABSENT)
        self.assertEqual(result.association_evidence.status, EvidenceStatus.PRESENT)
        self.assertEqual(result.distortion_evidence.status, EvidenceStatus.CONFIRMED_ABSENT)
        self.assertEqual(result.forecast_accuracy.mean_signed_error, Decimal("0.05"))
        self.assertEqual(result.forecast_accuracy.mean_absolute_error, Decimal("0.15"))
        self.assertTrue(result.validator_passed)
        self.assertIn("关联关系不等于评级失真", result.conclusion)


class RatingCredibilityWorkflowAndToolTests(unittest.TestCase):
    def test_natural_language_tool_runs_the_fixed_workflow_with_citations(self):
        dataset = RatingFactDataset(
            entities=[
                InstitutionEntity(
                    entity_id="broker-dw",
                    canonical_name="东吴证券股份有限公司",
                    aliases=["东吴证券"],
                )
            ],
            ratings=[
                RatingRecord(
                    institution_id="broker-dw",
                    ticker="002428.SZ",
                    report_date=date(2026, 6, 9),
                    rating="买入",
                    target_price=Decimal("85.50"),
                    evidence=_evidence("broker-report", 1),
                )
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            output_dir = root / "output"
            data_dir.mkdir()
            output_dir.mkdir()
            RatingFactStore.build(data_dir / "rating_facts.v1.duckdb", dataset)
            registry = build_default_registry(output_dir, data_dir=data_dir)

            result = registry.execute(
                ToolCall(
                    step_id="rating-check",
                    tool="assess_rating_credibility",
                    arguments={"question": "东吴证券给云南锗业的买入评级可不可信？"},
                )
            )

        self.assertEqual(result.status, "success")
        assessment = result.output["rating_credibility_assessment"]
        self.assertEqual(assessment["status"], "partial")
        self.assertEqual(len(assessment["workflow_trace"]), 9)
        self.assertIn("holding", assessment["unresolved_gaps"])
        self.assertIn("broker-report", {item.id for item in result.evidence})

    def test_missing_records_remain_unknown_and_trigger_human_review(self):
        dataset = RatingFactDataset(
            entities=[
                InstitutionEntity(
                    entity_id="broker-dw",
                    canonical_name="东吴证券股份有限公司",
                    aliases=["东吴证券"],
                )
            ],
            ratings=[
                RatingRecord(
                    institution_id="broker-dw",
                    ticker="002428.SZ",
                    report_date=date(2026, 6, 9),
                    rating="买入",
                    target_price=None,
                    evidence=_evidence("broker-report", 1),
                )
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            store = RatingFactStore.build(Path(tmp) / "rating.duckdb", dataset)

            result = RatingCredibilityWorkflow(store).run(
                RatingCredibilityQuery(
                    institution_name="东吴证券",
                    ticker="002428.SZ",
                )
            )

        self.assertEqual(result.holding.status, EvidenceStatus.UNKNOWN)
        self.assertEqual(result.business_involvement.status, EvidenceStatus.UNKNOWN)
        self.assertEqual(result.association_evidence.status, EvidenceStatus.UNKNOWN)
        self.assertIn("holding", result.unresolved_gaps)
        self.assertTrue(result.requires_human_review)
        self.assertEqual(result.status, "partial")
        self.assertTrue(result.validator_passed)
        self.assertIn("不能据此判断", result.conclusion)

    def test_unresolved_institution_returns_partial_result_instead_of_crashing(self):
        dataset = RatingFactDataset(
            entities=[
                InstitutionEntity(
                    entity_id="broker-dw",
                    canonical_name="东吴证券股份有限公司",
                    aliases=["东吴证券"],
                )
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            store = RatingFactStore.build(Path(tmp) / "rating.duckdb", dataset)

            result = RatingCredibilityWorkflow(store).run(
                RatingCredibilityQuery(
                    institution_name="不存在的机构",
                    ticker="002428.SZ",
                )
            )

        self.assertEqual(result.status, "partial")
        self.assertEqual(len(result.workflow_trace), 9)
        self.assertEqual(result.workflow_trace[0].status, EvidenceStatus.UNKNOWN)
        self.assertIn("entity_resolution", result.unresolved_gaps)
        self.assertTrue(result.requires_human_review)
        self.assertTrue(result.validator_passed)


if __name__ == "__main__":
    unittest.main()
