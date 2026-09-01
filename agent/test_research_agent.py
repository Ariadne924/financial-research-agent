import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.planners import DeepSeekPlanner, OfflineDemoPlanner
from agent.research_agent import ResearchAgent
from agent.schemas import (
    AgentDecision,
    Claim,
    PlanStep,
    ResearchTask,
    TaskPlan,
    ToolCall,
)
from agent.tool_registry import ToolRegistry, ToolSpec


class OneStepPlanner:
    execution_mode = "test"

    def plan(self, task, tools, skills):
        return TaskPlan(
            objective=task.question,
            success_criteria=["至少形成一条有证据支撑的事实结论"],
            steps=[
                PlanStep(
                    id="step-1",
                    tool="read_snapshot",
                    purpose="读取受控研究快照",
                    arguments={},
                )
            ],
        )

    def compose(self, task, plan, tool_results, skills):
        return [
            Claim(
                id="claim-1",
                text="2025 年归母净利润为 2014.60 万元。",
                kind="fact",
                evidence_ids=[tool_results[0].evidence[0].id],
                falsifier="若年报合并利润表数值不同，则撤销该结论。",
            )
        ]


class FailingPlanner:
    execution_mode = "test"

    def plan(self, task, tools, skills):
        raise ValueError("malformed model plan")


class AdaptivePlanner:
    execution_mode = "test_agent_loop"

    def __init__(self):
        self.observation_counts = []

    def decide(self, task, observations, tools, skills):
        self.observation_counts.append(len(observations))
        if not observations:
            return AgentDecision(
                kind="tool",
                purpose="先读取受控研究快照",
                tool="read_snapshot",
            )
        evidence_id = observations[-1]["evidence"][0]["id"]
        return AgentDecision(
            kind="final",
            purpose="观察已经足以回答问题",
            claims=[
                Claim(
                    id="claim-adaptive-1",
                    text="财报披露的归母净利润为 2014.60 万元。",
                    kind="fact",
                    evidence_ids=[evidence_id],
                )
            ],
        )


class OptimizingPlanner:
    execution_mode = "test_optimizer_loop"

    def __init__(self):
        self.turn = 0

    def decide(self, task, observations, tools, skills):
        self.turn += 1
        if self.turn == 1:
            return AgentDecision(
                kind="final",
                purpose="先提交候选结论",
                claims=[
                    Claim(
                        id="claim-needs-evidence",
                        text="归母净利润有所改善。",
                        kind="fact",
                    )
                ],
            )
        if self.turn == 2:
            self.feedback_seen = observations[-1]["type"]
            return AgentDecision(
                kind="tool",
                purpose="按核验反馈补充年报证据",
                tool="read_snapshot",
            )
        evidence_id = observations[-1]["evidence"][0]["id"]
        return AgentDecision(
            kind="final",
            purpose="使用新增证据修正结论",
            claims=[
                Claim(
                    id="claim-fixed",
                    text="年报披露了归母净利润。",
                    kind="fact",
                    evidence_ids=[evidence_id],
                )
            ],
        )


class EndlessToolPlanner:
    execution_mode = "test_budget"

    def decide(self, task, observations, tools, skills):
        return AgentDecision(
            kind="tool",
            purpose="继续读取",
            tool="read_snapshot",
        )


class RoutingPlanner:
    execution_mode = "test_routing"

    def decide(self, task, observations, tools, skills):
        self.visible_tools = {item["name"] for item in tools}
        return AgentDecision(
            kind="final",
            purpose="确认路由结果",
            claims=[
                Claim(
                    id="route-opinion",
                    text="当前仅验证工具路由。",
                    kind="opinion",
                    falsifier="若可见工具集合不匹配任务，则路由失败。",
                )
            ],
        )


class ConnectionFailingPlanner:
    execution_mode = "llm_core"

    def decide(self, task, observations, tools, skills):
        raise ConnectionError("无法连接 api.deepseek.com")


class ResearchAgentTests(unittest.TestCase):
    def test_planner_retries_one_transient_transport_failure(self):
        class ChunkedEncodingError(Exception):
            pass

        planner = DeepSeekPlanner()
        valid = {
            "kind": "final",
            "purpose": "形成结论",
            "claims": [],
        }
        with patch(
            "agent.planners.llm_client.chat_json",
            side_effect=[ChunkedEncodingError("premature end"), valid],
        ) as mocked:
            decision = planner.decide(
                ResearchTask(question="核验云南锗业盈利质量"), [], [], []
            )

        self.assertEqual(decision.kind, "final")
        self.assertEqual(mocked.call_count, 2)
        self.assertEqual(
            [record.status for record in planner.model_calls],
            ["failed", "success"],
        )

    def test_final_decision_normalizes_common_claim_field_aliases(self):
        decision = AgentDecision.model_validate(
            {
                "kind": "final",
                "purpose": "形成研究结论",
                "claims": [
                    {
                        "id": "fact-revenue-2025",
                        "statement": "2025 年营业收入同比增长 38.89%。",
                        "type": "fact",
                        "evidence": ["annual-report-2025-revenue"],
                        "section": "事实基础",
                        "locator": "第 7 页",
                    }
                ],
            }
        )

        self.assertEqual(decision.claims[0].text, "2025 年营业收入同比增长 38.89%。")
        self.assertEqual(decision.claims[0].kind, "fact")
        self.assertEqual(
            decision.claims[0].evidence_ids,
            ["annual-report-2025-revenue"],
        )

    def test_plan_contract_normalizes_common_llm_scalar_variants(self):
        plan = TaskPlan.model_validate(
            {
                "objective": "核验盈利质量",
                "success_criteria": "结论绑定年报证据",
                "steps": [
                    {
                        "id": 1,
                        "tool": "read_snapshot",
                        "purpose": "读取快照",
                        "arguments": {},
                        "depends_on": [],
                    },
                    {
                        "id": 2,
                        "tool": "read_snapshot",
                        "purpose": "复核",
                        "arguments": {},
                        "depends_on": [1],
                    },
                ],
            }
        )

        self.assertEqual(plan.success_criteria, ["结论绑定年报证据"])
        self.assertEqual(plan.steps[0].id, "1")
        self.assertEqual(plan.steps[1].depends_on, ["1"])

    def test_agent_runs_plan_tools_verification_and_persists_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ToolRegistry()
            registry.register(
                ToolSpec(name="read_snapshot", description="读取已验证研究快照"),
                lambda _args: {
                    "output": {"net_profit_attr": 20_146_000},
                    "evidence": [
                        {
                            "id": "annual-report-2025-p12",
                            "source": "云南锗业 2025 年年度报告",
                            "locator": "第 12 页",
                            "excerpt": "归属于上市公司股东的净利润 20,146,000 元",
                        }
                    ],
                },
            )
            agent = ResearchAgent(planner=OneStepPlanner(), tools=registry, runs_dir=Path(tmp))

            result = agent.run(ResearchTask(question="分析公司 2025 年盈利质量"))

            self.assertEqual(result.status, "completed")
            self.assertTrue(result.verification.passed)
            self.assertEqual(result.tool_results[0].status, "success")
            self.assertIsNotNone(result.manifest_path)
            self.assertTrue(Path(result.manifest_path).exists())
            self.assertTrue((Path(result.manifest_path).parent / "tool_calls.jsonl").exists())

    def test_registry_rejects_tools_outside_allowlist(self):
        registry = ToolRegistry()

        result = registry.execute(ToolCall(step_id="step-1", tool="run_shell", arguments={}))

        self.assertEqual(result.status, "rejected")
        self.assertIn("未在允许列表", result.error)

    def test_registry_enforces_tool_risk_before_execution(self):
        registry = ToolRegistry()
        registry.register(
            ToolSpec(
                name="publish_report",
                description="发布报告",
                risk_class="high",
            ),
            lambda _args: {"output": {"published": True}},
        )
        call = ToolCall(
            step_id="step-risk",
            tool="publish_report",
            arguments={},
        )

        rejected = registry.execute(call)
        approved = registry.execute(call, approved=True)

        self.assertEqual(rejected.status, "rejected")
        self.assertIn("需要人工批准", rejected.error)
        self.assertEqual(approved.status, "success")

    def test_failed_planning_is_returned_and_persisted_instead_of_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = ResearchAgent(
                planner=FailingPlanner(),
                tools=ToolRegistry(),
                runs_dir=Path(tmp),
            )

            result = agent.run(ResearchTask(question="分析一个新的非预设研究问题"))

            self.assertEqual(result.status, "failed")
            self.assertEqual(result.stop_reason, "planner_error")
            self.assertIsNone(result.plan)
            self.assertTrue(result.events)
            self.assertEqual(result.events[-1].kind, "error")
            self.assertTrue(Path(result.manifest_path).exists())
            self.assertTrue(
                (Path(result.manifest_path).parent / "events.jsonl").exists()
            )

    def test_agent_chooses_next_action_after_observing_each_tool_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ToolRegistry()
            registry.register(
                ToolSpec(name="read_snapshot", description="读取快照"),
                lambda _args: {
                    "output": {"net_profit_attr": 20_146_000},
                    "evidence": [
                        {
                            "id": "annual-report-2025-p12",
                            "source": "云南锗业 2025 年年度报告",
                            "locator": "第 12 页",
                        }
                    ],
                },
            )
            planner = AdaptivePlanner()
            agent = ResearchAgent(
                planner=planner,
                tools=registry,
                runs_dir=Path(tmp),
            )

            result = agent.run(ResearchTask(question="判断最新盈利表现"))

            self.assertEqual(result.status, "completed")
            self.assertEqual(planner.observation_counts, [0, 1])
            self.assertEqual(len(result.tool_results), 1)
            self.assertTrue(result.verification.passed)
            self.assertEqual(result.stop_reason, "completed")
            self.assertIn("tool_result", [item.kind for item in result.events])

    def test_agent_reports_model_connection_failure_separately_from_bad_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = ResearchAgent(
                planner=ConnectionFailingPlanner(),
                tools=ToolRegistry(),
                runs_dir=Path(tmp),
            )

            result = agent.run(ResearchTask(question="分析云南锗业盈利质量"))

            self.assertEqual(result.status, "failed")
            self.assertEqual(result.stop_reason, "model_connection_error")
            self.assertEqual(
                result.verification.issues[0].code,
                "model_connection_error",
            )
            self.assertIn("DeepSeek", result.verification.issues[0].message)

    def test_verifier_feedback_drives_a_bounded_correction_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ToolRegistry()
            registry.register(
                ToolSpec(name="read_snapshot", description="读取快照"),
                lambda _args: {
                    "output": {},
                    "evidence": [
                        {
                            "id": "annual-report-profit",
                            "source": "年度报告",
                            "locator": "合并利润表",
                        }
                    ],
                },
            )
            planner = OptimizingPlanner()
            agent = ResearchAgent(
                planner=planner,
                tools=registry,
                runs_dir=Path(tmp),
                max_turns=4,
            )

            result = agent.run(ResearchTask(question="核验盈利改善是否有证据"))

            self.assertEqual(result.status, "completed")
            self.assertEqual(planner.feedback_seen, "verification_feedback")
            self.assertEqual(result.claims[0].id, "claim-fixed")
            verification_events = [
                item for item in result.events if item.kind == "verification"
            ]
            self.assertEqual(len(verification_events), 2)
            self.assertEqual(verification_events[0].status, "failed")
            self.assertEqual(verification_events[1].status, "success")

    def test_agent_stops_before_exceeding_tool_call_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ToolRegistry()
            registry.register(
                ToolSpec(name="read_snapshot", description="读取快照"),
                lambda _args: {"output": {}, "evidence": []},
            )
            agent = ResearchAgent(
                planner=EndlessToolPlanner(),
                tools=registry,
                runs_dir=Path(tmp),
                max_turns=5,
                max_tool_calls=1,
            )

            result = agent.run(ResearchTask(question="反复读取直到找到答案"))

            self.assertEqual(result.status, "degraded")
            self.assertEqual(result.stop_reason, "tool_call_limit_reached")
            self.assertEqual(len(result.tool_results), 1)
            self.assertEqual(
                result.verification.issues[0].code,
                "tool_call_limit_reached",
            )

    def test_question_route_limits_visible_tools_by_research_domain(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = ToolRegistry()
            for name in (
                "read_research_snapshot",
                "read_shareholders",
                "read_news",
                "read_dcf",
            ):
                registry.register(
                    ToolSpec(name=name, description=name),
                    lambda _args: {"output": {}, "evidence": []},
                )
            planner = RoutingPlanner()
            agent = ResearchAgent(
                planner=planner,
                tools=registry,
                runs_dir=Path(tmp),
            )

            result = agent.run(
                ResearchTask(question="分析股东质押与北向资金变动风险")
            )

            self.assertEqual(result.status, "completed")
            self.assertEqual(
                planner.visible_tools,
                {"read_research_snapshot", "read_shareholders"},
            )
            route_events = [
                item for item in result.events if item.stage == "route"
            ]
            self.assertEqual(route_events[0].detail["reasoning_scenario"], "C")

    def test_offline_planner_routes_dcf_questions_to_deterministic_tool(self):
        planner = OfflineDemoPlanner()
        tools = [
            {"name": "read_research_snapshot", "description": "研究快照"},
            {"name": "read_valuation", "description": "相对估值"},
            {"name": "read_dcf", "description": "FCFF DCF"},
        ]

        plan = planner.plan(
            ResearchTask(question="请用 DCF 和 WACC 核验现金流折现估值"),
            tools,
            [],
        )

        self.assertEqual(
            [step.tool for step in plan.steps],
            ["read_research_snapshot", "read_valuation", "read_dcf"],
        )

    def test_llm_planner_proposes_one_action_from_current_observations(self):
        planner = DeepSeekPlanner()
        captured = {}

        def fake_call(stage, system, payload, model=None):
            captured["stage"] = stage
            captured["payload"] = payload
            return {
                "kind": "tool",
                "purpose": "读取财报证据",
                "tool": "read_research_snapshot",
                "arguments": {"year": 2025},
            }

        planner._call = fake_call
        decision = planner.decide(
            ResearchTask(question="自由问题：2025 年利润来自哪里？"),
            [{"type": "previous_observation", "status": "failed"}],
            [
                {
                    "name": "read_research_snapshot",
                    "description": "读取研究快照",
                    "risk_class": "low",
                }
            ],
            [],
        )

        self.assertEqual(decision.kind, "tool")
        self.assertEqual(decision.tool, "read_research_snapshot")
        self.assertEqual(captured["stage"], "decide")
        self.assertIn("previous_observation", captured["payload"])

    def test_model_call_record_keeps_versioned_replay_inputs(self):
        planner = DeepSeekPlanner()
        response = {
            "kind": "tool",
            "purpose": "读取股东数据",
            "tool": "read_shareholders",
            "arguments": {},
        }
        with patch(
            "agent.planners.llm_client.chat_json",
            return_value=response,
        ):
            planner.decide(
                ResearchTask(question="分析股东质押风险"),
                [],
                [
                    {
                        "name": "read_shareholders",
                        "description": "读取股东数据",
                        "risk_class": "low",
                    }
                ],
                [],
            )

        record = planner.model_calls[0]
        self.assertEqual(record.prompt_version, "research-decision-v2")
        self.assertEqual(record.temperature, 0.0)
        self.assertIn("分析股东质押风险", record.request_payload)
        self.assertIn("read_shareholders", record.response_payload)

    def test_llm_planner_repairs_one_malformed_structured_decision(self):
        planner = DeepSeekPlanner()
        malformed = {"kind": "tool", "purpose": "缺少工具名"}
        repaired = {
            "kind": "tool",
            "purpose": "读取股东数据",
            "tool": "read_shareholders",
            "arguments": {},
        }
        with patch(
            "agent.planners.llm_client.chat_json",
            side_effect=[malformed, repaired],
        ):
            decision = planner.decide(
                ResearchTask(question="分析股东质押风险"),
                [],
                [
                    {
                        "name": "read_shareholders",
                        "description": "读取股东数据",
                        "risk_class": "low",
                    }
                ],
                [],
            )

        self.assertEqual(decision.tool, "read_shareholders")
        self.assertEqual(len(planner.model_calls), 2)
        self.assertEqual(
            planner.model_calls[1].prompt_version,
            "research-decision-repair-v1",
        )


if __name__ == "__main__":
    unittest.main()
