"""Contract tests for calculation provenance in structured agent results."""

import unittest

from agent.agent_protocol import (
    AgentResult,
    AgentTask,
    BaseAgent,
    CalculationRef,
    ExampleDCFAgent,
    ReasoningScenario,
)


class _AgentWithoutCalculation(BaseAgent):
    name = "unproven_agent"

    def declare_required_evidence(self, task: AgentTask) -> list[str]:
        return []

    def execute(self, task: AgentTask) -> AgentResult:
        return AgentResult(
            task_id=task.task_id,
            agent_name=self.name,
            answer={"estimated_value": 12.3},
            reasoning_scenario=ReasoningScenario.BIVARIATE,
        )


class _AgentWithCalculation(_AgentWithoutCalculation):
    name = "proven_agent"

    def execute(self, task: AgentTask) -> AgentResult:
        return AgentResult(
            task_id=task.task_id,
            agent_name=self.name,
            answer={"estimated_value": 12.3},
            reasoning_scenario=ReasoningScenario.BIVARIATE,
            calculations=[
                CalculationRef(
                    calculation_id="calc-1",
                    function="agent.calc_tools.net_margin",
                    inputs={"net_profit": 12.3, "revenue": 1.0},
                    answer_path="estimated_value",
                    result=12.3,
                )
            ],
        )


class CalculationProvenanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.task = AgentTask(
            task_id="T-PROVENANCE",
            target_agent="test",
            objective="Verify numeric calculation provenance",
        )

    def test_unproven_numeric_answer_is_downgraded(self) -> None:
        result = _AgentWithoutCalculation().run(self.task)

        self.assertEqual(result.status, "partial")
        self.assertTrue(any("数值计算证明" in warning for warning in result.warnings))

    def test_matching_calculation_proof_preserves_success(self) -> None:
        result = _AgentWithCalculation().run(self.task)

        self.assertEqual(result.status, "success")
        self.assertEqual(result.calculations[0].answer_path, "estimated_value")

    def test_example_dcf_records_each_persisted_value(self) -> None:
        task = AgentTask(
            task_id="T-DCF-001",
            target_agent="dcf_agent",
            objective="Discount the supplied cash flows",
            constraints={
                "cash_flows": [100.0, 100.0],
                "discount_rates": [0.12, 0.08],
                "unit": "亿元",
            },
        )

        result = ExampleDCFAgent().execute(task)

        self.assertAlmostEqual(result.answer["valuation_range"][0], 169.00510204081633)
        self.assertAlmostEqual(result.answer["valuation_range"][1], 178.3264746227709)
        self.assertEqual(
            {item.answer_path for item in result.calculations},
            {"valuation_range[0]", "valuation_range[1]"},
        )


if __name__ == "__main__":
    unittest.main()
