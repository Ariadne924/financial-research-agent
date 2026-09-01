"""Structured DCF agent backed exclusively by deterministic calc tools."""

from __future__ import annotations

from pydantic import BaseModel, Field

from agent.agent_protocol import (
    AgentResult,
    AgentTask,
    BaseAgent,
    CalculationRef,
    ReasoningScenario,
)
from agent.calc_tools import (
    discounted_cash_flow_present_value,
    equity_value_from_enterprise,
    gordon_growth_terminal_value,
    per_share_value,
    present_value,
    sum_financial_values,
    weighted_average_cost_of_capital,
)
from agent.self_verify import verify_dcf_logic


class WaccInputs(BaseModel):
    risk_free_rate: float
    beta: float
    equity_risk_premium: float
    pre_tax_cost_of_debt: float
    tax_rate: float = Field(ge=0.0, le=1.0)
    equity_weight: float = Field(ge=0.0)
    debt_weight: float = Field(ge=0.0)


class DcfInputs(BaseModel):
    cash_flows: list[float] = Field(min_length=1)
    wacc: WaccInputs
    terminal_growth: float
    cash: float = 0.0
    debt: float = Field(default=0.0, ge=0.0)
    shares: float = Field(gt=0.0)
    unit: str = "元"
    industry_wacc_range: tuple[float, float] = (0.06, 0.15)
    long_term_gdp_growth: float = 0.03
    projected_working_capital_days: float | None = None
    historical_working_capital_days: list[float] | None = None


def _calculation(
    calculation_id: str,
    function: str,
    inputs: dict,
    answer_path: str,
    result: float,
) -> CalculationRef:
    return CalculationRef(
        calculation_id=calculation_id,
        function=f"agent.calc_tools.{function}",
        inputs=inputs,
        answer_path=answer_path,
        result=result,
    )


class DCFAgent(BaseAgent):
    """Run a transparent FCFF DCF from structured, evidence-backed inputs."""

    name = "dcf_agent"

    def declare_required_evidence(self, task: AgentTask) -> list[str]:
        return ["预测FCFF", "WACC参数", "永续增长率", "净债务与股本"]

    def execute(self, task: AgentTask) -> AgentResult:
        inputs = DcfInputs.model_validate(task.constraints)
        wacc_data = inputs.wacc.model_dump()
        wacc = weighted_average_cost_of_capital(**wacc_data)
        pv_explicit = discounted_cash_flow_present_value(inputs.cash_flows, wacc)
        terminal_value = gordon_growth_terminal_value(
            inputs.cash_flows[-1], wacc, inputs.terminal_growth
        )
        pv_terminal = present_value(terminal_value, wacc, len(inputs.cash_flows))
        enterprise_value = sum_financial_values([pv_explicit, pv_terminal])
        equity_value = equity_value_from_enterprise(
            enterprise_value, inputs.cash, inputs.debt
        )
        value_per_share = per_share_value(equity_value, inputs.shares)
        self_verification = verify_dcf_logic(
            wacc=wacc,
            industry_wacc_range=inputs.industry_wacc_range,
            terminal_growth=inputs.terminal_growth,
            long_term_gdp_growth=inputs.long_term_gdp_growth,
            projected_working_capital_days=(
                inputs.projected_working_capital_days
            ),
            historical_working_capital_days=(
                inputs.historical_working_capital_days
            ),
        )
        answer = {
            "method": "FCFF",
            "wacc": wacc,
            "pv_explicit": pv_explicit,
            "terminal_value": terminal_value,
            "pv_terminal": pv_terminal,
            "enterprise_value": enterprise_value,
            "equity_value": equity_value,
            "value_per_share": value_per_share,
            "unit": inputs.unit,
        }
        calculations = [
            _calculation("dcf-wacc", "weighted_average_cost_of_capital", wacc_data, "wacc", wacc),
            _calculation(
                "dcf-explicit-pv",
                "discounted_cash_flow_present_value",
                {"cash_flows": inputs.cash_flows, "discount_rate": wacc},
                "pv_explicit",
                pv_explicit,
            ),
            _calculation(
                "dcf-terminal",
                "gordon_growth_terminal_value",
                {
                    "final_cash_flow": inputs.cash_flows[-1],
                    "discount_rate": wacc,
                    "perpetual_growth_rate": inputs.terminal_growth,
                },
                "terminal_value",
                terminal_value,
            ),
            _calculation(
                "dcf-terminal-pv",
                "present_value",
                {
                    "cash_flow": terminal_value,
                    "discount_rate": wacc,
                    "period": len(inputs.cash_flows),
                },
                "pv_terminal",
                pv_terminal,
            ),
            _calculation(
                "dcf-enterprise",
                "sum_financial_values",
                {"values": [pv_explicit, pv_terminal]},
                "enterprise_value",
                enterprise_value,
            ),
            _calculation(
                "dcf-equity",
                "equity_value_from_enterprise",
                {
                    "enterprise_value": enterprise_value,
                    "cash": inputs.cash,
                    "debt": inputs.debt,
                },
                "equity_value",
                equity_value,
            ),
            _calculation(
                "dcf-per-share",
                "per_share_value",
                {"amount": equity_value, "shares": inputs.shares},
                "value_per_share",
                value_per_share,
            ),
        ]
        return AgentResult(
            task_id=task.task_id,
            agent_name=self.name,
            answer=answer,
            reasoning_scenario=ReasoningScenario.MULTIVARIATE,
            evidence_used=list(task.context_refs),
            calculations=calculations,
            self_verification=self_verification,
            narrative="DCF数值全部来自白名单确定性计算函数。",
        )
