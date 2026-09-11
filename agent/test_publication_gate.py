"""End-to-end publication tests for fail-closed research answers."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent.evidence_verifier import EvidenceVerifier
from agent.research_agent import ResearchAgent
from agent.schemas import AgentDecision, Claim, ResearchTask
from agent.tool_registry import ToolRegistry, ToolSpec


class _UnsupportedFactPlanner:
    execution_mode = "test"
    model_calls = []

    def decide(self, task, observations, tools, skills):
        return AgentDecision(
            kind="final",
            purpose="提交没有证据的候选事实",
            claims=[
                Claim(
                    id="candidate-unsupported",
                    text="公司营业收入增长了百分之五十。",
                    kind="fact",
                )
            ],
        )


class _LedgerAwarePlanner:
    execution_mode = "test"
    model_calls = []

    def decide(self, task, observations, tools, skills):
        if not observations:
            return AgentDecision(
                kind="tool",
                purpose="读取已结构化财务事实",
                tool="read_profit",
            )
        fact = observations[-1]["facts"][0]
        return AgentDecision(
            kind="final",
            purpose="引用事实账本",
            claims=[
                Claim(
                    id="claim-profit",
                    text=fact["text"],
                    kind="fact",
                    fact_ids=[fact["fact_id"]],
                    evidence_ids=fact["evidence_ids"],
                )
            ],
        )


class _EvidenceOnlyPlanner:
    execution_mode = "test"
    model_calls = []

    def decide(self, task, observations, tools, skills):
        if not observations:
            return AgentDecision(kind="tool", purpose="读取证据", tool="read_evidence")
        return AgentDecision(
            kind="final",
            purpose="尝试绕过事实账本",
            claims=[
                Claim(
                    id="claim-no-ledger",
                    text="营业收入为100元。",
                    kind="fact",
                    evidence_ids=["E-ONLY"],
                )
            ],
        )


class _ConflictingFactsPlanner:
    execution_mode = "test"
    model_calls = []

    def decide(self, task, observations, tools, skills):
        if len(observations) == 0:
            return AgentDecision(kind="tool", purpose="读取来源A", tool="read_a")
        if len(observations) == 1:
            return AgentDecision(kind="tool", purpose="读取来源B", tool="read_b")
        return AgentDecision(
            kind="final",
            purpose="提交冲突事实",
            claims=[
                Claim(
                    id="claim-conflict",
                    text="营业收入为100元。",
                    kind="fact",
                    evidence_ids=["E-A"],
                    fact_ids=["FACT-SAME"],
                )
            ],
        )


class PublicationGateTests(unittest.TestCase):
    def test_unverified_candidate_is_kept_for_audit_but_never_published(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            agent = ResearchAgent(
                planner=_UnsupportedFactPlanner(),
                tools=ToolRegistry(),
                runs_dir=Path(directory),
                max_turns=1,
            )

            result = agent.run(ResearchTask(question="分析公司营业收入是否增长"))

            self.assertEqual([item.id for item in result.claims], ["candidate-unsupported"])
            self.assertEqual(result.publishable_claims, [])
            report = (Path(result.manifest_path).parent / "final_report.md").read_text(
                encoding="utf-8"
            )
            self.assertNotIn("增长了百分之五十", report)
            self.assertIn("没有通过可信性门禁", report)

    def test_verified_tool_fact_flows_through_ledger_to_publication(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            registry = ToolRegistry()
            registry.register(
                ToolSpec(name="read_profit", description="读取归母净利润"),
                lambda _arguments: {
                    "output": {"summary": "归母净利润为2014.6万元。"},
                    "evidence": [
                        {
                            "id": "EV-PROFIT",
                            "source": "2025年年度报告",
                            "locator": "第108页",
                            "excerpt": "归属于上市公司股东的净利润为2014.6万元",
                        }
                    ],
                    "facts": [
                        {
                            "fact_id": "FACT-PROFIT",
                            "text": "归母净利润为2014.6万元。",
                            "evidence_ids": ["EV-PROFIT"],
                            "evidence_label": "fact_source_reported",
                        }
                    ],
                },
            )
            agent = ResearchAgent(
                planner=_LedgerAwarePlanner(),
                tools=registry,
                runs_dir=Path(directory),
                verifier=EvidenceVerifier(require_fact_ledger=True),
                max_turns=2,
            )

            result = agent.run(ResearchTask(question="2025年归母净利润是多少"))

            self.assertEqual(result.status, "completed")
            self.assertEqual([item.fact_id for item in result.fact_ledger], ["FACT-PROFIT"])
            self.assertEqual([item.id for item in result.publishable_claims], ["claim-profit"])
            ledger_path = Path(result.manifest_path).parent / "fact_ledger.jsonl"
            self.assertTrue(ledger_path.exists())
            self.assertIn("FACT-PROFIT", ledger_path.read_text(encoding="utf-8"))

    def test_default_agent_cannot_bypass_fact_ledger_with_evidence_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            registry = ToolRegistry()
            registry.register(
                ToolSpec(name="read_evidence", description="fixture"),
                lambda _arguments: {
                    "evidence": [
                        {
                            "id": "E-ONLY",
                            "source": "annual.pdf",
                            "locator": "第7页",
                            "excerpt": "营业收入为100元",
                        }
                    ]
                },
            )
            agent = ResearchAgent(
                planner=_EvidenceOnlyPlanner(),
                tools=registry,
                runs_dir=Path(directory),
                max_turns=2,
            )

            result = agent.run(ResearchTask(question="营业收入是多少"))

        self.assertEqual(result.publishable_claims, [])
        self.assertIn("claim_without_facts", {item.code for item in result.verification.issues})

    def test_conflicting_fact_ids_are_rejected_by_append_only_ledger(self) -> None:
        def payload(evidence_id: str, text: str) -> dict:
            return {
                "evidence": [
                    {
                        "id": evidence_id,
                        "source": "annual.pdf",
                        "locator": evidence_id,
                        "excerpt": text,
                    }
                ],
                "facts": [
                    {
                        "fact_id": "FACT-SAME",
                        "text": text,
                        "evidence_ids": [evidence_id],
                        "evidence_label": "fact_source_reported",
                    }
                ],
            }

        with tempfile.TemporaryDirectory() as directory:
            registry = ToolRegistry()
            registry.register(
                ToolSpec(name="read_a", description="fixture A"),
                lambda _arguments: payload("E-A", "营业收入为100元。"),
            )
            registry.register(
                ToolSpec(name="read_b", description="fixture B"),
                lambda _arguments: payload("E-B", "营业收入为200元。"),
            )
            result = ResearchAgent(
                planner=_ConflictingFactsPlanner(),
                tools=registry,
                runs_dir=Path(directory),
                max_turns=3,
            ).run(ResearchTask(question="营业收入是多少"))

        self.assertEqual(result.publishable_claims, [])
        self.assertEqual(len(result.fact_ledger), 1)
        self.assertIn("fact_ledger_conflict", {item.code for item in result.verification.issues})


if __name__ == "__main__":
    unittest.main()
