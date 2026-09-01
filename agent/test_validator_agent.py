"""Public behavior tests for numeric validation at the agent seam."""

import unittest

from agent.agent_protocol import AgentTask
from agent.validator_agent import ValidatorAgent


class ValidatorAgentTests(unittest.TestCase):
    def test_validator_distinguishes_equivalence_from_magnitude_error(self) -> None:
        task = AgentTask(
            task_id="T-VALIDATE-001",
            target_agent="validator_agent",
            objective="核验估值结果中的关键数值",
            constraints={
                "comparisons": [
                    {
                        "field": "revenue",
                        "actual": "12300万",
                        "reference": "1.23亿",
                    },
                    {
                        "field": "net_profit",
                        "actual": "12.3万",
                        "reference": "12.3亿",
                    },
                ]
            },
        )

        result = ValidatorAgent().run(task)

        self.assertEqual(result.status, "success")
        self.assertFalse(result.answer["passed"])
        self.assertEqual(result.answer["checks"][0]["status"], "match")
        self.assertEqual(result.answer["checks"][1]["status"], "unit_mismatch")
        self.assertEqual(result.answer["checks"][0]["actual_base_value"], "1.2300E+8")


if __name__ == "__main__":
    unittest.main()
