"""Validator feedback creates a bounded, fully logged correction loop."""

from __future__ import annotations

import unittest

from agent.agent_protocol import AgentResult, AgentTask, EvidenceRef
from agent.validator_agent import RevisionProposal, ValidatorAgent


def task_with_reference() -> AgentTask:
    return AgentTask(
        task_id="golden-financials",
        target_agent="financial_analysis_agent",
        objective="核验云南锗业2025年营业收入",
        constraints={
            "research_domain": "财务分析",
            "expected_values": {"revenue": 1_065_881_192.39},
            "tolerance": 0.01,
        },
    )


def bad_result() -> AgentResult:
    return AgentResult(
        task_id="golden-financials",
        agent_name="financial_analysis_agent",
        answer={
            "revenue": 1_065_000_000.0,
            "claims": [
                {
                    "id": "revenue-fact",
                    "text": "公司营收非常优秀，明显低估。",
                    "kind": "fact",
                    "evidence_ids": ["missing-evidence"],
                }
            ],
        },
        evidence_used=[
            EvidenceRef(
                source_id="annual-2025",
                document="云南锗业_2025年年度报告.pdf",
                location="主要财务数据",
            )
        ],
    )


class ValidatorOptimizerTests(unittest.TestCase):
    def test_evaluator_reports_numeric_provenance_citation_and_semantic_issues(self) -> None:
        report = ValidatorAgent().evaluate(task_with_reference(), bad_result())

        codes = {issue.code for issue in report.issues}
        self.assertIn("numeric_mismatch", codes)
        self.assertIn("missing_calculation_proof", codes)
        self.assertIn("missing_page_locator", codes)
        self.assertIn("claim_kind_confusion", codes)
        self.assertIn("evidence_boundary", codes)

    def test_feedback_loop_records_before_after_and_improves_pass_rate(self) -> None:
        validator = ValidatorAgent()

        def revise(_result, issues, round_number):
            corrected = AgentResult(
                task_id="golden-financials",
                agent_name="financial_analysis_agent",
                answer={"revenue": "1065881192.39"},
                evidence_used=[
                    EvidenceRef(
                        source_id="annual-2025",
                        document="云南锗业_2025年年度报告.pdf",
                        location="第 7 页 · 主要财务数据",
                        value="1065881192.39元",
                    )
                ],
                narrative="数值由受控财报提取，并由确定性字段提取工具写入。",
            )
            return RevisionProposal(
                result=corrected,
                changes=["将营业收入改为年报披露值", "补充第7页来源定位"],
                reason=f"根据第{round_number}轮的{len(issues)}项错误修正",
            )

        outcome = validator.evaluate_and_optimize(
            task_with_reference(),
            bad_result(),
            revise,
        )

        self.assertFalse(outcome.initial_report.passed)
        self.assertTrue(outcome.final_report.passed)
        self.assertEqual(outcome.status, "passed")
        self.assertEqual(len(outcome.rounds), 1)
        self.assertEqual(outcome.rounds[0].before.answer["revenue"], 1_065_000_000.0)
        self.assertEqual(outcome.rounds[0].after.answer["revenue"], "1065881192.39")
        self.assertTrue(outcome.rounds[0].changes)
        self.assertTrue(outcome.rounds[0].reason)

    def test_two_failed_revisions_stop_for_human_review(self) -> None:
        validator = ValidatorAgent(max_revision_rounds=2)

        def no_fix(result, _issues, round_number):
            return RevisionProposal(
                result=result.model_copy(deep=True),
                changes=[f"第{round_number}轮未找到可验证的新证据"],
                reason="上游无法补齐原始财报页码",
            )

        outcome = validator.evaluate_and_optimize(
            task_with_reference(),
            bad_result(),
            no_fix,
        )

        self.assertEqual(outcome.status, "需人工复核")
        self.assertFalse(outcome.final_report.passed)
        self.assertEqual(len(outcome.rounds), 2)
        self.assertIn("建议人工复核", outcome.result.warnings[-1])


if __name__ == "__main__":
    unittest.main()
