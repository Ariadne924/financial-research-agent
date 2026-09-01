"""Public-contract tests for configurable result confidence."""

import unittest

from agent.agent_protocol import (
    AgentResult,
    EvidenceRef,
    ReasoningScenario,
    SelfVerificationItem,
)


class ConfidenceTests(unittest.TestCase):
    def test_confidence_uses_applicable_signals_and_custom_weights(self) -> None:
        result = AgentResult(
            task_id="T-CONFIDENCE",
            agent_name="dcf_agent",
            answer={},
            reasoning_scenario=ReasoningScenario.MULTIVARIATE,
            required_evidence=["收入", "现金流"],
            evidence_used=[
                EvidenceRef(
                    source_id="S1",
                    document="年报",
                    location="收入",
                )
            ],
            self_verification=[
                SelfVerificationItem(
                    question="永续增长合理吗？",
                    passed=False,
                    reasoning="超过长期 GDP 增速。",
                )
            ],
        )

        score = result.compute_confidence(
            weights={
                "evidence_coverage": 0.5,
                "reasoning_complexity": 0.25,
                "self_verification": 0.25,
                "reconciliation": 0.0,
            },
            threshold=0.6,
        )

        self.assertAlmostEqual(score, 0.4)
        self.assertAlmostEqual(result.confidence, 0.4)
        self.assertTrue(any("建议人工复核" in item for item in result.warnings))

    def test_reconciliation_signal_is_included_when_available(self) -> None:
        result = AgentResult(
            task_id="T-RECON",
            agent_name="validator_agent",
            answer={},
            reasoning_scenario=ReasoningScenario.DIRECT_LOOKUP,
            reconciliation_checks=[
                SelfVerificationItem(
                    question="总额勾稽吗？",
                    passed=True,
                    reasoning="借贷平衡。",
                )
            ],
        )

        score = result.compute_confidence()

        self.assertEqual(score, 1.0)
        self.assertFalse(any("建议人工复核" in item for item in result.warnings))


if __name__ == "__main__":
    unittest.main()
