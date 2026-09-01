"""Public-contract tests for deterministic valuation agents."""

import unittest

from agent.agent_protocol import AgentTask, EvidenceRef
from agent.comparable import ComparableAgent
from agent.dcf import DCFAgent


def _evidence(location: str) -> EvidenceRef:
    return EvidenceRef(
        source_id=f"SRC-{location}",
        document="简化估值输入",
        location=location,
        value="结构化输入",
    )


class DcfAgentTests(unittest.TestCase):
    def test_dcf_agent_persists_only_calc_tool_outputs(self) -> None:
        task = AgentTask(
            task_id="T-DCF-CONTRACT",
            target_agent="dcf_agent",
            objective="执行简化 FCFF DCF",
            context_refs=[
                _evidence("预测FCFF"),
                _evidence("WACC参数"),
                _evidence("永续增长率"),
                _evidence("净债务与股本"),
            ],
            constraints={
                "cash_flows": [100.0],
                "wacc": {
                    "risk_free_rate": 0.05,
                    "beta": 1.0,
                    "equity_risk_premium": 0.05,
                    "pre_tax_cost_of_debt": 0.04,
                    "tax_rate": 0.25,
                    "equity_weight": 1.0,
                    "debt_weight": 0.0,
                },
                "terminal_growth": 0.0,
                "cash": 0.0,
                "debt": 0.0,
                "shares": 10.0,
                "unit": "亿元",
            },
        )

        result = DCFAgent().run(task)

        self.assertEqual(result.status, "success")
        self.assertAlmostEqual(result.answer["wacc"], 0.10)
        self.assertAlmostEqual(result.answer["enterprise_value"], 1000.0)
        self.assertAlmostEqual(result.answer["value_per_share"], 100.0)
        self.assertTrue(result.calculations)
        self.assertTrue(
            all(item.function.startswith("agent.calc_tools.") for item in result.calculations)
        )


class ComparableAgentTests(unittest.TestCase):
    def test_comparable_agent_persists_only_calc_tool_outputs(self) -> None:
        task = AgentTask(
            task_id="T-COMPARABLE-CONTRACT",
            target_agent="comparable_agent",
            objective="执行简化 PE 可比估值",
            context_refs=[
                _evidence("归母净利润"),
                _evidence("加权股本"),
                _evidence("可比公司估值倍数"),
            ],
            constraints={
                "net_profit": 100.0,
                "shares": 10.0,
                "pe_multiples": [8.0, 10.0, 12.0],
                "unit": "元/股",
            },
        )

        result = ComparableAgent().run(task)

        self.assertEqual(result.status, "success")
        self.assertAlmostEqual(result.answer["eps"], 10.0)
        self.assertEqual(result.answer["values_per_share"], [80.0, 100.0, 120.0])
        self.assertEqual(result.answer["valuation_range"], [80.0, 120.0])
        self.assertTrue(result.calculations)
        self.assertTrue(
            all(item.function.startswith("agent.calc_tools.") for item in result.calculations)
        )


if __name__ == "__main__":
    unittest.main()
