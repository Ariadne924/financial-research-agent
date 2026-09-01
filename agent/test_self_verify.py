"""Public-contract tests for valuation logic self-verification."""

import unittest

from agent.agent_protocol import AgentTask, EvidenceRef
from agent.comparable import ComparableAgent
from agent.dcf import DCFAgent
from agent.self_verify import verify_dcf_logic


def _evidence(location: str) -> EvidenceRef:
    return EvidenceRef(
        source_id=f"SRC-{location}",
        document="简化估值输入",
        location=location,
    )


class SelfVerificationTests(unittest.TestCase):
    def test_dcf_logic_flags_unsupported_terminal_growth(self) -> None:
        checks = verify_dcf_logic(
            wacc=0.10,
            industry_wacc_range=(0.08, 0.12),
            terminal_growth=0.04,
            long_term_gdp_growth=0.03,
        )

        self.assertGreaterEqual(len(checks), 2)
        self.assertLessEqual(len(checks), 4)
        self.assertFalse(checks[1].passed)
        self.assertIn("GDP", checks[1].reasoning)

    def test_valuation_agents_attach_targeted_checks(self) -> None:
        dcf_task = AgentTask(
            task_id="T-DCF-COVE",
            target_agent="dcf_agent",
            objective="执行带自验证的 DCF",
            context_refs=[
                _evidence("预测FCFF"),
                _evidence("WACC参数"),
                _evidence("永续增长率"),
                _evidence("净债务与股本"),
            ],
            constraints={
                "cash_flows": [100.0, 110.0],
                "wacc": {
                    "risk_free_rate": 0.03,
                    "beta": 1.0,
                    "equity_risk_premium": 0.06,
                    "pre_tax_cost_of_debt": 0.04,
                    "tax_rate": 0.25,
                    "equity_weight": 0.8,
                    "debt_weight": 0.2,
                },
                "terminal_growth": 0.02,
                "cash": 0.0,
                "debt": 0.0,
                "shares": 10.0,
                "industry_wacc_range": [0.07, 0.12],
                "long_term_gdp_growth": 0.03,
            },
        )
        comparable_task = AgentTask(
            task_id="T-COMP-COVE",
            target_agent="comparable_agent",
            objective="执行带自验证的可比估值",
            context_refs=[
                _evidence("归母净利润"),
                _evidence("加权股本"),
                _evidence("可比公司估值倍数"),
            ],
            constraints={
                "net_profit": 100.0,
                "shares": 10.0,
                "pe_multiples": [8.0, 10.0, 12.0],
                "industry_pe_range": [6.0, 20.0],
            },
        )

        dcf_result = DCFAgent().run(dcf_task)
        comparable_result = ComparableAgent().run(comparable_task)

        self.assertTrue(2 <= len(dcf_result.self_verification) <= 4)
        self.assertTrue(2 <= len(comparable_result.self_verification) <= 4)
        self.assertTrue(all(item.passed for item in dcf_result.self_verification))
        self.assertTrue(
            all(item.passed for item in comparable_result.self_verification)
        )


if __name__ == "__main__":
    unittest.main()
