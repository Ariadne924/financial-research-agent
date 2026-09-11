"""Behavior tests for evidence identity and financial coordinates."""

import unittest

from pydantic import ValidationError

from agent.claim_builder import claims_from_tool_summaries
from agent.evidence_verifier import EvidenceVerifier
from agent.fact_ledger import FactRecord
from agent.schemas import Claim, Evidence, ToolResult


class EvidenceContractTests(unittest.TestCase):
    def test_evidence_identity_fields_cannot_be_blank(self) -> None:
        with self.assertRaises(ValidationError):
            Evidence(id=" ", source="annual.pdf", locator="第10页")

    def test_structured_financial_evidence_requires_metric_period_scope_and_unit(self) -> None:
        with self.assertRaisesRegex(ValidationError, "financial coordinates"):
            Evidence(
                id="EV-REVENUE",
                source_id="SRC-ANNUAL-2025",
                source="2025年年度报告",
                locator="第108页/合并利润表/营业收入",
                value="767000000",
            )

    def test_same_evidence_id_with_different_content_blocks_publication(self) -> None:
        evidence = [
            Evidence(
                id="EV-PROFIT",
                source="2025年年度报告",
                locator="第108页",
                excerpt="归母净利润为2014.6万元",
            ),
            Evidence(
                id="EV-PROFIT",
                source="2025年年度报告",
                locator="第108页",
                excerpt="归母净利润为3014.6万元",
            ),
        ]
        claim = Claim(
            id="claim-profit",
            text="归母净利润为2014.6万元",
            kind="fact",
            evidence_ids=["EV-PROFIT"],
        )

        report = EvidenceVerifier().verify([claim], evidence)

        self.assertFalse(report.passed)
        self.assertEqual(report.publishable_claim_ids, [])
        self.assertIn("evidence_id_conflict", {item.code for item in report.issues})

    def test_strict_gate_releases_only_exact_ledger_fact(self) -> None:
        evidence = Evidence(
            id="EV-PROFIT",
            source="2025年年度报告",
            locator="第108页",
            excerpt="归属于上市公司股东的净利润为2014.6万元",
        )
        fact = FactRecord(
            fact_id="FACT-PROFIT",
            text="归属于上市公司股东的净利润为2014.6万元。",
            evidence_ids=(evidence.id,),
            evidence_label="fact_source_reported",
        )
        exact = Claim(
            id="claim-exact",
            text=fact.text,
            kind="fact",
            evidence_ids=[evidence.id],
            fact_ids=[fact.fact_id],
        )
        rewritten = exact.model_copy(
            update={
                "id": "claim-rewritten",
                "text": "公司净利润为2014.6万元。",
            }
        )
        verifier = EvidenceVerifier(require_fact_ledger=True)

        exact_report = verifier.verify([exact], [evidence], [fact])
        rewritten_report = verifier.verify([rewritten], [evidence], [fact])

        self.assertEqual(exact_report.publishable_claim_ids, ["claim-exact"])
        self.assertEqual(rewritten_report.publishable_claim_ids, [])
        self.assertIn(
            "fact_ledger_mismatch",
            {item.code for item in rewritten_report.issues},
        )

    def test_strict_inference_must_reference_fact_ledger(self) -> None:
        claim = Claim(
            id="claim-inference",
            text="盈利质量可能改善。",
            kind="inference",
            evidence_ids=["EV-PROFIT"],
            falsifier="若经营现金流继续恶化，则该推论不成立。",
        )
        evidence = Evidence(
            id="EV-PROFIT",
            source="2025年年度报告",
            locator="第108页",
        )

        report = EvidenceVerifier(require_fact_ledger=True).verify([claim], [evidence], [])

        self.assertEqual(report.publishable_claim_ids, [])
        self.assertIn("claim_without_facts", {item.code for item in report.issues})

    def test_every_claim_kind_requires_direct_evidence_ids(self) -> None:
        claim = Claim(
            id="claim-inference",
            text="盈利质量可能改善。",
            kind="inference",
            fact_ids=["FACT-PROFIT"],
            falsifier="若经营现金流继续恶化，则该推论不成立。",
        )

        report = EvidenceVerifier().verify([claim], [])

        self.assertEqual(report.publishable_claim_ids, [])
        self.assertIn("claim_without_evidence", {item.code for item in report.issues})

    def test_fact_claim_builder_inherits_every_ledger_evidence_id(self) -> None:
        evidence = [
            Evidence(id=f"EV-{index}", source="annual.pdf", locator=f"第{index}页")
            for index in range(1, 6)
        ]
        fact = FactRecord(
            fact_id="FACT-CASH-FLOW",
            text="经营活动产生的现金流量净额为100万元。",
            evidence_ids=tuple(item.id for item in evidence),
            evidence_label="fact_source_reported",
        )
        result = ToolResult(
            step_id="step-1",
            tool="search_corpus",
            status="success",
            output={"summary": fact.text, "summary_kind": "fact"},
            evidence=evidence,
            facts=[fact],
        )

        claims = claims_from_tool_summaries([result], id_prefix="claim")

        self.assertEqual(claims[0].evidence_ids, list(fact.evidence_ids))


if __name__ == "__main__":
    unittest.main()
