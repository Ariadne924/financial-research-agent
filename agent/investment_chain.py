"""Connected, auditable example of the valuation-agent execution chain."""

from __future__ import annotations

from agent.agent_protocol import AgentTask, EvidenceRef
from agent.calc_tools import grow_financial_value
from agent.dcf import DCFAgent
from agent.validator_agent import ValidatorAgent
from agent.valuation.sensitivity import generate_dcf_sensitivity


def _evidence(location: str, value: str) -> EvidenceRef:
    return EvidenceRef(
        source_id=f"YG-DEMO-{location}",
        document="云南锗业简化演示数据包（非实时财报）",
        location=location,
        value=value,
    )


def run_yunnan_germanium_example() -> dict:
    """Run a screen-grade 002428 example through every valuation gate.

    The figures are deliberately labelled as simplified fixture data. They
    demonstrate system connectivity and are not current investment research.
    """
    cash_flows = [1.2, 1.5, 1.8]
    terminal_growth = 0.02
    dcf_task = AgentTask(
        task_id="YG-002428-DCF-DEMO",
        target_agent="dcf_agent",
        objective="云南锗业简化 FCFF DCF 演示",
        context_refs=[
            _evidence("预测FCFF", "1.2/1.5/1.8亿元"),
            _evidence("WACC参数", "显式参数集"),
            _evidence("永续增长率", "2.0%"),
            _evidence("净债务与股本", "现金8、债务12、股本6.53"),
        ],
        constraints={
            "cash_flows": cash_flows,
            "wacc": {
                "risk_free_rate": 0.025,
                "beta": 1.1,
                "equity_risk_premium": 0.055,
                "pre_tax_cost_of_debt": 0.04,
                "tax_rate": 0.25,
                "equity_weight": 0.8,
                "debt_weight": 0.2,
            },
            "terminal_growth": terminal_growth,
            "cash": 8.0,
            "debt": 12.0,
            "shares": 6.53,
            "unit": "亿元；元/股",
            "industry_wacc_range": [0.07, 0.12],
            "long_term_gdp_growth": 0.03,
            "projected_working_capital_days": 92.0,
            "historical_working_capital_days": [85.0, 96.0, 90.0],
        },
    )
    dcf_result = DCFAgent().run(dcf_task)
    terminal_cash_flow = grow_financial_value(
        cash_flows[-1],
        terminal_growth,
    )
    sensitivity = generate_dcf_sensitivity(
        cash_flows=cash_flows,
        terminal_cash_flow=terminal_cash_flow,
        base_wacc=dcf_result.answer["wacc"],
        base_terminal_growth=terminal_growth,
        cash=8.0,
        debt=12.0,
        shares=6.53,
    )
    actual_equity = f"{dcf_result.answer['equity_value']:.2f}亿元"
    validation_task = AgentTask(
        task_id="YG-002428-VALIDATION-DEMO",
        target_agent="validator_agent",
        objective="核对 DCF 权益价值与独立粗粒度基准",
        constraints={
            "comparisons": [
                {
                    "field": "equity_value",
                    "actual": actual_equity,
                    "reference": "27亿元",
                }
            ]
        },
    )
    validation_result = ValidatorAgent().run(validation_task)
    return {
        "issuer": "云南锗业",
        "ticker": "002428",
        "grade": "screen-grade",
        "data_notice": "简化固定样例，仅验证链路，不代表实时财务事实。",
        "dcf": dcf_result.model_dump(mode="json"),
        "sensitivity": sensitivity.model_dump(mode="json"),
        "validation": validation_result.model_dump(mode="json"),
    }
