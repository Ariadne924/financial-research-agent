"""Behaviour tests for the fundamental-analysis benchmark seam."""

import tempfile
import unittest
from pathlib import Path

from agent.fundamental_benchmark import (
    BenchmarkDeclaration,
    BenchmarkStatus,
    FundamentalBenchmark,
)
from agent.planners import OfflineDemoPlanner
from agent.research_agent import ResearchAgent
from agent.schemas import ResearchTask
from agent.tool_registry import ToolRegistry


def _declarations(profile, *, unknown_dimension: str | None = None):
    return [
        BenchmarkDeclaration(
            dimension_id=item.id,
            status=(
                BenchmarkStatus.UNKNOWN
                if item.id == unknown_dimension
                else BenchmarkStatus.SATISFIED
            ),
            reason=(
                "已检查，但当前材料不足。"
                if item.id == unknown_dimension
                else "已根据可定位材料完成检查。"
            ),
            evidence_ids=[] if item.id == unknown_dimension else ["evidence-1"],
        )
        for item in profile.dimensions
    ]


class FundamentalBenchmarkTest(unittest.TestCase):
    def test_profile_contains_real_fundamental_analysis_metric_families(self):
        benchmark = FundamentalBenchmark()

        profile = benchmark.profile_for("financials")

        dimension_ids = {item.id for item in profile.dimensions}
        metric_ids = {metric for item in profile.dimensions for metric in item.metric_ids}
        self.assertTrue(
            {
                "scope_and_source_quality",
                "business_and_industry",
                "growth_and_profitability",
                "operating_efficiency",
                "earnings_and_cash_quality",
                "balance_sheet_and_funding",
                "capital_allocation_and_returns",
                "valuation_and_expectations",
                "governance_ownership_and_conflicts",
                "risks_counterevidence_and_gaps",
            }.issubset(dimension_ids)
        )
        self.assertTrue(
            {
                "revenue_growth",
                "gross_margin",
                "roe",
                "roic",
                "cash_conversion_cycle",
                "operating_cash_flow_to_net_income",
                "interest_coverage",
                "pe",
                "dcf_implied_growth",
            }.issubset(metric_ids)
        )

    def test_unchecked_dimensions_block_completion_and_free_extension(self):
        benchmark = FundamentalBenchmark()
        profile = benchmark.profile_for("financials")

        assessment = benchmark.assess(
            profile,
            declarations=[
                BenchmarkDeclaration(
                    dimension_id=profile.dimensions[0].id,
                    status=BenchmarkStatus.SATISFIED,
                    reason="已核对报告期、合并口径和来源。",
                    evidence_ids=["evidence-1"],
                )
            ],
            available_evidence_ids={"evidence-1"},
        )

        self.assertFalse(assessment.coverage_complete)
        self.assertFalse(assessment.full_conclusion_allowed)
        self.assertFalse(assessment.free_extension_allowed)
        self.assertTrue(assessment.unchecked_dimensions)

    def test_all_dimensions_considered_enable_extension_but_unknown_keeps_partial(self):
        benchmark = FundamentalBenchmark()
        profile = benchmark.profile_for("financials")

        assessment = benchmark.assess(
            profile,
            declarations=_declarations(
                profile,
                unknown_dimension="valuation_and_expectations",
            ),
            available_evidence_ids={"evidence-1"},
        )

        self.assertTrue(assessment.coverage_complete)
        self.assertTrue(assessment.free_extension_allowed)
        self.assertFalse(assessment.full_conclusion_allowed)
        self.assertEqual(assessment.unknown_dimensions, ["valuation_and_expectations"])

    def test_duplicate_and_unexpected_declarations_are_reported_not_hidden(self):
        benchmark = FundamentalBenchmark()
        profile = benchmark.profile_for("financials")
        declarations = _declarations(profile)
        declarations.append(declarations[0].model_copy())
        declarations.append(
            BenchmarkDeclaration(
                dimension_id="made_up_dimension",
                status=BenchmarkStatus.SATISFIED,
                reason="这是一个不在基准中的伪造维度。",
                evidence_ids=["evidence-1"],
            )
        )

        assessment = benchmark.assess(
            profile,
            declarations=declarations,
            available_evidence_ids={"evidence-1"},
        )

        self.assertFalse(assessment.evidence_complete)
        self.assertEqual(
            assessment.duplicate_dimensions,
            [profile.dimensions[0].id],
        )
        self.assertEqual(assessment.unexpected_dimensions, ["made_up_dimension"])

    def test_research_agent_persists_benchmark_and_blocks_missing_dimensions(self):
        class MissingCoveragePlanner:
            execution_mode = "llm_core"
            model_calls = []

            def decide(self, _task, observations, _tools, _skills):
                benchmark = next(
                    item for item in observations if item["type"] == "benchmark_contract"
                )
                return {
                    "kind": "final",
                    "purpose": "形成结论",
                    "claims": [],
                    "benchmark_declarations": [
                        {
                            "dimension_id": benchmark["profile"]["dimensions"][0]["id"],
                            "status": "unknown",
                            "reason": "已检查但材料不足。",
                            "evidence_ids": [],
                        }
                    ],
                }

        with tempfile.TemporaryDirectory() as tmp:
            agent = ResearchAgent(
                planner=MissingCoveragePlanner(),
                tools=ToolRegistry(),
                runs_dir=Path(tmp),
                benchmark=FundamentalBenchmark(),
            )

            result = agent.run(ResearchTask(question="分析云南锗业基本面"))

            self.assertEqual(result.status, "degraded")
            self.assertEqual(result.stop_reason, "benchmark_incomplete")
            self.assertIsNotNone(result.benchmark)
            self.assertFalse(result.benchmark.coverage_complete)
            run_dir = Path(result.manifest_path).parent
            self.assertTrue((run_dir / "benchmark.json").exists())
            report = (run_dir / "final_report.md").read_text(encoding="utf-8")
            self.assertIn("基本面必查基准", report)
            self.assertIn("口径与来源质量", report)

    def test_offline_demo_exposes_unknown_benchmark_instead_of_claiming_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = ResearchAgent(
                planner=OfflineDemoPlanner(),
                tools=ToolRegistry(),
                runs_dir=Path(tmp),
                benchmark=FundamentalBenchmark(),
            )

            result = agent.run(ResearchTask(question="分析云南锗业基本面"))

            self.assertEqual(result.status, "degraded")
            self.assertEqual(result.stop_reason, "benchmark_unknown")
            self.assertTrue(result.benchmark.coverage_complete)
            self.assertFalse(result.benchmark.full_conclusion_allowed)
            self.assertEqual(
                len(result.benchmark.unknown_dimensions),
                len(result.benchmark.declarations),
            )


if __name__ == "__main__":
    unittest.main()
