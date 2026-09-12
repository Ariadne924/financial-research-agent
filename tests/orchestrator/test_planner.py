"""The planner routes paraphrases consistently and degrades explicitly."""

from __future__ import annotations

import unittest
from pathlib import Path

from agent.agent_protocol import AgentTask, EvidenceRef
from agent.orchestrator.planner import (
    OrchestratorPlanner,
    ResearchDomain,
    ToolAttempt,
    evaluate_routing,
)
from agent.schemas import ResearchTask
from agent.task_router import route_research_task
from tests.golden_set.schema import GoldenSet
from tools.corpus_registry import CorpusRegistry

GOLDEN_PATH = Path(__file__).parents[1] / "golden_set" / "yunnan_germanium.v1.json"
AVAILABLE_TOOLS = [
    "read_research_snapshot",
    "read_dcf",
    "read_shareholders",
    "read_news",
    "read_risk_register",
    "read_relationship_network",
    "assess_rating_credibility",
]


class OrchestratorPlannerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.planner = OrchestratorPlanner(available_tools=AVAILABLE_TOOLS)
        self.golden = GoldenSet.load(GOLDEN_PATH)

    def test_golden_paraphrases_have_separate_format_and_route_metrics(self) -> None:
        metrics = evaluate_routing(self.planner, self.golden)

        self.assertEqual(metrics.total_questions, 6)
        self.assertEqual(metrics.format_success_rate, 1.0)
        self.assertEqual(metrics.route_accuracy, 1.0)
        self.assertEqual(metrics.paraphrase_consistency, 1.0)

    def test_research_domains_are_finite_labels(self) -> None:
        questions = {
            "云南锗业2025年营收同比是多少？": ResearchDomain.FINANCIALS,
            "给002428做DCF敏感性分析。": ResearchDomain.VALUATION,
            "分析云南锗业股东质押和北向持仓。": ResearchDomain.OWNERSHIP,
            "锗价上涨如何沿产业链影响公司利润？": ResearchDomain.INDUSTRY_CHAIN,
            "检索权威媒体对云南锗业的最新报道。": ResearchDomain.NEWS,
            "识别云南锗业的盈利质量和估值风险。": ResearchDomain.RISK,
        }

        for question, expected in questions.items():
            planned = self.planner.plan_question(question)
            self.assertIsInstance(planned.task, AgentTask)
            self.assertEqual(planned.domain, expected)

    def test_registered_company_identity_is_added_without_planner_code_changes(self) -> None:
        registry = CorpusRegistry.model_validate(
            {
                "schema_version": 1,
                "issuers": [
                    {
                        "entity_id": "SSE-600000",
                        "name": "浦发银行",
                        "ticker": "600000.SH",
                        "aliases": ["浦发"],
                        "role": "research_target",
                    }
                ],
            }
        )
        planner = OrchestratorPlanner(
            available_tools=AVAILABLE_TOOLS,
            issuer_registry=registry,
        )

        planned = planner.plan_question("分析600000最新财报的经营现金流")

        self.assertEqual(planned.task.constraints["issuer"], "浦发银行")
        self.assertEqual(planned.task.constraints["ticker"], "600000.SH")

    def test_comparison_question_keeps_all_registered_issuer_identities(self) -> None:
        registry = CorpusRegistry.model_validate(
            {
                "schema_version": 1,
                "issuers": [
                    {
                        "entity_id": "SZSE-000001",
                        "name": "平安银行",
                        "ticker": "000001.SZ",
                        "aliases": [],
                        "role": "research_target",
                    },
                    {
                        "entity_id": "SSE-600000",
                        "name": "浦发银行",
                        "ticker": "600000.SH",
                        "aliases": [],
                        "role": "comparable",
                    },
                ],
            }
        )
        planner = OrchestratorPlanner(AVAILABLE_TOOLS, issuer_registry=registry)

        planned = planner.plan_question("比较平安银行与浦发银行的现金流")

        self.assertIsNone(planned.task.constraints["issuer"])
        self.assertEqual(
            planned.task.constraints["issuers"],
            [
                {
                    "entity_id": "SZSE-000001",
                    "name": "平安银行",
                    "ticker": "000001.SZ",
                },
                {
                    "entity_id": "SSE-600000",
                    "name": "浦发银行",
                    "ticker": "600000.SH",
                },
            ],
        )

    def test_next_tool_is_selected_from_required_minus_collected_evidence(self) -> None:
        planned = self.planner.plan_question("给云南锗业做DCF估值和5乘5敏感性分析")

        first = self.planner.next_action(planned, evidence_used=[])
        second = self.planner.next_action(
            planned,
            evidence_used=[
                EvidenceRef(
                    source_id="annual-2025",
                    document="云南锗业_2025年年度报告.pdf",
                    location=item,
                )
                for item in planned.required_evidence
                if item != "DCF显式假设与敏感性结果"
            ],
        )

        self.assertEqual(first.tool, "read_research_snapshot")
        self.assertEqual(second.tool, "read_dcf")
        self.assertIn("DCF显式假设与敏感性结果", second.missing_evidence)

    def test_tool_failure_retries_then_returns_structured_partial_result(self) -> None:
        planned = self.planner.plan_question("云南锗业2025年营收同比是多少？")
        action = self.planner.next_action(planned, evidence_used=[])
        calls = []

        def always_fail(tool: str, arguments: dict) -> ToolAttempt:
            calls.append((tool, arguments))
            return ToolAttempt(
                tool=tool, arguments=arguments, status="failed", error="source unavailable"
            )

        outcome = self.planner.execute_with_degradation(planned, action, always_fail)

        self.assertEqual(len(calls), 2)
        self.assertEqual(outcome.status, "partial")
        self.assertTrue(outcome.missing_evidence)
        self.assertIn("缺少", outcome.message)
        self.assertIn("无法完成", outcome.message)

    def test_live_route_exposes_the_structured_downstream_agent_task(self) -> None:
        route = route_research_task(
            ResearchTask(question="分析云南锗业股东质押风险"),
            AVAILABLE_TOOLS,
        )

        self.assertIsInstance(route.agent_task, AgentTask)
        self.assertEqual(route.agent_task.target_agent, "ownership_agent")
        self.assertEqual(route.domain, "ownership")

    def test_risk_route_uses_the_risk_register_without_stealing_ownership(self) -> None:
        risk = self.planner.plan_question("识别云南锗业的盈利质量和估值风险")
        ownership = self.planner.plan_question("分析股东质押和北向持仓风险")

        self.assertEqual(risk.domain, ResearchDomain.RISK)
        self.assertEqual(
            risk.expected_tools,
            [
                "read_research_snapshot",
                "read_relationship_network",
                "read_risk_register",
            ],
        )
        self.assertEqual(ownership.domain, ResearchDomain.OWNERSHIP)

    def test_plain_language_rating_risk_is_not_misrouted_to_general(self) -> None:
        planned = self.planner.plan_question(
            "如果高盛给出了买入评级，我能不能完全相信，这里存不存在风险？"
        )

        self.assertEqual(planned.domain, ResearchDomain.RISK)
        self.assertEqual(
            planned.expected_tools,
            [
                "read_research_snapshot",
                "read_relationship_network",
                "read_risk_register",
            ],
        )

    def test_industry_route_passes_the_question_to_relationship_network(self) -> None:
        planned = self.planner.plan_question("锗出口管制如何传导到云南锗业估值？")

        first = self.planner.next_action(planned, evidence_used=[])
        self.assertEqual(first.tool, "read_research_snapshot")
        collected = [
            EvidenceRef(
                source_id="segments",
                document="annual.pdf",
                location="公司业务结构 · 第20页",
            )
        ]
        second = self.planner.next_action(planned, evidence_used=collected)

        self.assertEqual(second.tool, "read_relationship_network")
        self.assertEqual(second.arguments["question"], planned.task.objective)

    def test_rag_answers_unclassified_queries_without_polluting_specialized_routes(self) -> None:
        planner = OrchestratorPlanner(available_tools=["read_research_snapshot", "search_corpus"])

        financial = planner.plan_question("云南锗业2025年营收同比是多少？")
        unknown = planner.plan_question("受控材料里是否提到航天激光器应用？")
        action = planner.next_action(unknown, evidence_used=[])

        self.assertEqual(
            financial.expected_tools,
            ["read_research_snapshot"],
        )
        self.assertEqual(unknown.domain, ResearchDomain.UNSUPPORTED)
        self.assertEqual(unknown.expected_tools, ["search_corpus"])
        self.assertEqual(action.tool, "search_corpus")
        self.assertEqual(action.arguments["query"], unknown.task.objective)

    def test_rating_trust_question_routes_to_mandatory_credibility_workflow(self) -> None:
        question = "东吴证券给云南锗业的买入评级可不可信？"

        planned = self.planner.plan_question(question)
        action = self.planner.next_action(planned, evidence_used=[])
        route = route_research_task(
            ResearchTask(question=question),
            AVAILABLE_TOOLS,
            planned_task=planned,
        )

        self.assertEqual(planned.domain, ResearchDomain.RATING_CREDIBILITY)
        self.assertEqual(planned.expected_tools, ["assess_rating_credibility"])
        self.assertEqual(action.tool, "assess_rating_credibility")
        self.assertEqual(action.arguments, {"question": question})
        self.assertEqual(route.domain, "rating_credibility")


if __name__ == "__main__":
    unittest.main()
