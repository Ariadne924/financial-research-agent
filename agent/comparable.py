"""Structured comparable-company agent using deterministic calculations."""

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
    comparable_values_per_share,
    per_share_value,
    valuation_range,
)
from agent.self_verify import verify_comparable_logic


class ComparableInputs(BaseModel):
    """Evidence-backed inputs for a simplified P/E valuation."""

    net_profit: float
    shares: float = Field(gt=0.0)
    pe_multiples: list[float] = Field(min_length=1)
    unit: str = "元/股"
    industry_pe_range: tuple[float, float] = (0.0, 100.0)


def _calculation(
    calculation_id: str,
    function: str,
    inputs: dict,
    answer_path: str,
    result: float | list[float],
) -> CalculationRef:
    return CalculationRef(
        calculation_id=calculation_id,
        function=f"agent.calc_tools.{function}",
        inputs=inputs,
        answer_path=answer_path,
        result=result,
    )


class ComparableAgent(BaseAgent):
    """Run a transparent P/E valuation from structured peer multiples."""

    name = "comparable_agent"

    def declare_required_evidence(self, task: AgentTask) -> list[str]:
        return ["归母净利润", "加权股本", "可比公司估值倍数"]

    def execute(self, task: AgentTask) -> AgentResult:
        inputs = ComparableInputs.model_validate(task.constraints)
        eps = per_share_value(inputs.net_profit, inputs.shares)
        values = comparable_values_per_share(
            inputs.net_profit,
            inputs.shares,
            inputs.pe_multiples,
        )
        value_range = valuation_range(values)
        self_verification = verify_comparable_logic(
            net_profit=inputs.net_profit,
            pe_multiples=inputs.pe_multiples,
            industry_pe_range=inputs.industry_pe_range,
        )
        calculations = [
            _calculation(
                "comparable-eps",
                "per_share_value",
                {"amount": inputs.net_profit, "shares": inputs.shares},
                "eps",
                eps,
            ),
            _calculation(
                "comparable-values",
                "comparable_values_per_share",
                {
                    "earnings": inputs.net_profit,
                    "shares": inputs.shares,
                    "multiples": inputs.pe_multiples,
                },
                "values_per_share",
                values,
            ),
            _calculation(
                "comparable-range",
                "valuation_range",
                {"values": values},
                "valuation_range",
                value_range,
            ),
        ]
        return AgentResult(
            task_id=task.task_id,
            agent_name=self.name,
            answer={
                "method": "P/E comparable",
                "eps": eps,
                "values_per_share": values,
                "valuation_range": value_range,
                "unit": inputs.unit,
            },
            reasoning_scenario=ReasoningScenario.COMPARATIVE,
            evidence_used=list(task.context_refs),
            calculations=calculations,
            self_verification=self_verification,
            narrative="可比估值数值全部来自白名单确定性计算函数。",
        )
